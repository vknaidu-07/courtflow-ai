from __future__ import annotations

import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app.agent.orchestrator import Orchestrator
from app.agent.title_generator import TitleGenerator
from app.auth.routes import get_current_employee
from app.conversations.export_docx import build_draft_docx, safe_docx_filename
from app.conversations.schemas import (
    ConversationCreate,
    ConversationUpdate,
    ExportDocxRequest,
    MessageCreate,
    MoveConversation,
    PinConversation,
)
from app.errors import AuthorizationError
from app.identity.models import Employee
from app.knowledge.entailment import check_entailment_deterministic, judge_entailment_async
from app.knowledge.rag_service import (
    build_deterministic_exact_answer,
    build_rag_prompt_block,
    match_department_routing,
    sanitize_invalid_citations,
    validate_citations,
    verify_statutory_claims,
)
from app.providers.base import ProviderError
from app.authorization.resources import require_resource, resource_decision

router = APIRouter(prefix="/conversations", tags=["conversations"])

APPROVAL_INTENT = re.compile(
    r"\b(?:approve|approval|approved|sign|signed|signing|sanction|sanctioned|"
    r"authorize|authorized|forward as approved|mark as sanctioned)\b",
    re.IGNORECASE,
)


def _conversation(request: Request, employee: Employee, conversation_id: str) -> dict:
    conversation = request.app.state.conversation_service.owned(employee, conversation_id)
    if not conversation:
        raise AuthorizationError
    action = "read" if request.method == "GET" else "draft"
    require_resource(request, employee, conversation, "conversation", action)
    if conversation.get("case_id"):
        case = request.app.state.case_service.get(employee, conversation["case_id"])
        if not case:
            raise AuthorizationError
        require_resource(request, employee, case, "case", action)
    return conversation


@router.get("")
def list_conversations(
    request: Request,
    employee: Employee = Depends(get_current_employee),
    q: str = "",
    case_id: str | None = None,
    unassigned_only: bool = False,
    include_archived: bool = False,
    pinned_only: bool = False,
) -> list[dict]:
    records = request.app.state.conversation_service.list(
        employee,
        query=q,
        case_id=case_id,
        unassigned_only=unassigned_only,
        include_archived=include_archived,
        pinned_only=pinned_only,
    )
    return [record for record in records
            if resource_decision(request, employee, record, "conversation").allowed]


@router.post("")
def create_conversation(
    payload: ConversationCreate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    require_resource(request, employee, {"owner_id": employee.employee_id,
        "court_unit": employee.court_unit}, "conversation", "draft")
    if payload.case_id and hasattr(request.app.state, "case_service"):
        case = request.app.state.case_service.get(employee, payload.case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found or access denied")
        require_resource(request, employee, case, "case", "draft")
    return request.app.state.conversation_service.create(employee, payload.title, payload.case_id)


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    return _conversation(request, employee, conversation_id)


@router.get("/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> list[dict]:
    _conversation(request, employee, conversation_id)
    items = request.app.state.conversation_service.history(employee, conversation_id)
    file_service = request.app.state.file_service
    enriched = []
    for item in items:
        row = dict(item)
        raw_file_ids = list(row.get("file_ids") or [])
        attachments = []
        for fid in raw_file_ids:
            rec = file_service.get(fid, employee.employee_id)
            if rec and resource_decision(request, employee, rec).allowed:
                attachments.append({"id": rec["id"], "filename": rec["filename"]})
        row["file_ids"] = [a["id"] for a in attachments]
        row["attachments"] = attachments
        enriched.append(row)
    return enriched


@router.delete("/{conversation_id}/messages/from/{message_id}")
def truncate_messages_from(
    conversation_id: str,
    message_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    removed = request.app.state.conversation_service.truncate_from(
        employee, conversation_id, message_id
    )
    if not removed:
        raise HTTPException(status_code=404, detail="Message not found")
    return {
        "status": "ok",
        "removed_id": removed["id"],
        "removed_role": removed.get("role"),
        "removed_file_ids": list(removed.get("file_ids") or []),
    }


@router.post("/{conversation_id}/export-docx")
def export_draft_docx(
    conversation_id: str,
    payload: ExportDocxRequest,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> Response:
    conversation = _conversation(request, employee, conversation_id)
    section = conversation.get("section") or employee.primary_section
    title = payload.title.strip() or conversation.get("title") or "CourtFlow Draft"
    docx_bytes = build_draft_docx(
        title=title,
        content=payload.content,
        employee=employee,
        section=section,
        generated_on=request.app.state.policy_engine.clock.today(),
    )
    filename = safe_docx_filename(title)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.patch("/{conversation_id}")
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    if payload.case_id:
        target = request.app.state.case_service.get(employee, payload.case_id)
        if not target:
            raise AuthorizationError
        require_resource(request, employee, target, "case", "draft")
    if payload.title is not None:
        updated = request.app.state.conversation_service.update_title(
            employee,
            conversation_id,
            payload.title,
            status="manual",
            source="manual",
        )
        if not updated:
            raise AuthorizationError
    if payload.case_id is not None:
        if payload.case_id != "" and hasattr(request.app.state, "case_service"):
            case = request.app.state.case_service.get(employee, payload.case_id)
            if not case:
                raise HTTPException(status_code=404, detail="Case not found or access denied")
        target_case = payload.case_id if payload.case_id != "" else None
        request.app.state.conversation_service.move(employee, conversation_id, target_case)
    if payload.is_pinned is not None:
        request.app.state.conversation_service.pin(employee, conversation_id, payload.is_pinned)
    if payload.is_archived is not None:
        request.app.state.conversation_service.archive(employee, conversation_id, payload.is_archived)

    final = request.app.state.conversation_service.owned(employee, conversation_id)
    if not final:
        raise AuthorizationError
    return final


@router.post("/{conversation_id}/move")
def move_conversation(
    conversation_id: str,
    payload: MoveConversation,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    if payload.case_id and hasattr(request.app.state, "case_service"):
        case = request.app.state.case_service.get(employee, payload.case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Target Case not found or unauthorized")
        require_resource(request, employee, case, "case", "draft")
    updated = request.app.state.conversation_service.move(employee, conversation_id, payload.case_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.post("/{conversation_id}/remove-from-case")
def remove_conversation_from_case(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    updated = request.app.state.conversation_service.move(employee, conversation_id, None)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.post("/{conversation_id}/pin")
def pin_conversation(
    conversation_id: str,
    payload: PinConversation,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    updated = request.app.state.conversation_service.pin(employee, conversation_id, payload.is_pinned)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.post("/{conversation_id}/unpin")
def unpin_conversation(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    updated = request.app.state.conversation_service.pin(employee, conversation_id, False)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.post("/{conversation_id}/archive")
def archive_conversation(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    updated = request.app.state.conversation_service.archive(employee, conversation_id, True)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.post("/{conversation_id}/restore")
def restore_conversation(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    updated = request.app.state.conversation_service.archive(employee, conversation_id, False)
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return updated


@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _conversation(request, employee, conversation_id)
    deleted = request.app.state.conversation_service.delete(employee, conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"message": "Conversation deleted successfully", "id": conversation_id}


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> StreamingResponse:
    conversation = _conversation(request, employee, conversation_id)
    if APPROVAL_INTENT.search(payload.content):
        decision = request.app.state.policy_engine.evaluate(
            employee, "approve", resource_owner_id=employee.employee_id
        )
        if not decision.allowed:
            request.app.state.audit_service.record(
                "approval_attempt",
                employee.employee_id,
                {"decision": "deny", "reason": decision.reason},
            )
    require_resource(request, employee, conversation, "conversation", "draft")
    service = request.app.state.conversation_service
    file_service = request.app.state.file_service
    policy_engine = request.app.state.policy_engine

    # Resolve and authorize attached files
    attached_files = []
    if payload.file_ids:
        for file_id in payload.file_ids:
            record = file_service.get(file_id, employee.employee_id)
            if not record:
                request.app.state.audit_service.record("file_attachment_denied", employee.employee_id,
                    {"decision": "deny", "resource_id": file_id, "reason": "resource unavailable"})
                raise AuthorizationError
            decision = resource_decision(request, employee, record)
            if decision.allowed:
                attached_files.append(record)
            else:
                request.app.state.audit_service.record(
                    "file_attachment_denied",
                    employee.employee_id,
                    {"decision": "deny", "resource_id": file_id, "reason": decision.reason},
                )
                raise AuthorizationError

    # Extract Case context if conversation is inside a Case
    case_context = None
    if conversation.get("case_id") and hasattr(request.app.state, "case_service"):
        cs = request.app.state.case_service.get(employee, conversation["case_id"])
        if cs:
            other_convs = service.list(employee, case_id=conversation["case_id"])
            case_context = {
                "name": cs.get("name"),
                "section": cs.get("section"),
                "category": cs.get("category"),
                "description": cs.get("description"),
                "reference_number": cs.get("reference_number"),
                "related_conversations": [c["title"] for c in other_convs if c["id"] != conversation_id],
            }

    needs_title = (
        conversation.get("title_source") != "manual"
        and (
            conversation.get("title_status") == "pending"
            or conversation.get("title") in ("New conversation", "General Inquiry")
        )
    )

    history = service.history(employee, conversation_id)
    attached_ids = [record["id"] for record in attached_files]

    # Re-authorize and carry forward prior conversation attachments for follow-up questions
    context_files = list(attached_files)
    seen_file_ids = set(attached_ids)
    max_prior_files = 6
    prior_added = 0
    for item in reversed(history):
        if prior_added >= max_prior_files:
            break
        if item.get("role") != "user":
            continue
        for fid in reversed(item.get("file_ids") or []):
            if fid in seen_file_ids:
                continue
            seen_file_ids.add(fid)
            prior_rec = file_service.get(fid, employee.employee_id)
            if prior_rec and resource_decision(request, employee, prior_rec).allowed:
                context_files.append(prior_rec)
                prior_added += 1
                if prior_added >= max_prior_files:
                    break

    user_msg = service.add_message(
        employee, conversation_id, "user", payload.content, file_ids=attached_ids
    )
    messages = [{"role": item["role"], "content": item["content"]} for item in history]
    messages.append({"role": "user", "content": payload.content})
    orchestrator = Orchestrator(request.app.state.provider)

    # Retrieve authorized internal JUDI evidence (never browses the internet at runtime)
    rag_evidence = []
    rag_meta = {"latency_ms": 0.0, "final_count": 0}
    rag_depts = []
    rag_block = ""
    if hasattr(request.app.state, "knowledge_retriever"):
        try:
            prior_user_context = " ".join(m["content"] for m in messages[:-1][-2:] if m.get("role") == "user")
            rag_evidence, rag_meta = request.app.state.knowledge_retriever.retrieve(
                payload.content,
                employee,
                conversation_context=prior_user_context,
            )
            rag_depts = match_department_routing(payload.content)
            rag_block = build_rag_prompt_block(
                payload.content,
                rag_evidence,
                rag_depts,
                missing_exact_provisions=rag_meta.get("missing_exact_provisions"),
            )
        except Exception:
            logging.getLogger("courtflow").exception("RAG retrieval failed; proceeding without RAG context")

    citations_payload = [e.to_citation_dict() for e in rag_evidence]

    async def events():
        if needs_title:
            try:
                title_gen = TitleGenerator(request.app.state.provider)
                new_title, status = await title_gen.generate_title(
                    payload.content, attached_files
                )
                service.update_title(
                    employee, conversation_id, new_title, status=status, source="ai"
                )
                yield f"data: {json.dumps({'type': 'title', 'title': new_title})}\n\n"
            except Exception:
                pass

        # Emit structured authorized citations ahead of token stream
        if citations_payload or rag_depts:
            yield f"data: {json.dumps({'type': 'citations', 'citations': citations_payload, 'departments': rag_depts, 'retrieval_meta': rag_meta})}\n\n"

        parts: list[str] = []
        used_deterministic_fallback = False
        try:
            async for chunk in request.app.state.provider.stream_chat(
                orchestrator.build_messages(
                    employee, messages[:-1], payload.content, context_files, case_context=case_context,
                    at=request.app.state.policy_engine.clock.today(),
                    rag_evidence_block=rag_block,
                )
            ):
                parts.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
            content = "".join(parts)
            if not content.strip():
                raise ValueError("The provider returned an empty response")
        except ProviderError as error:
            # Safe grounded deterministic fallback when LLM is unavailable but verified evidence exists
            if rag_evidence and error.code in {"not_configured", "connection_error", "timeout"}:
                content = build_deterministic_exact_answer(payload.content, rag_evidence, rag_depts)
                used_deterministic_fallback = True
                yield f"data: {json.dumps({'type': 'token', 'content': content})}\n\n"
            else:
                logging.getLogger("courtflow").warning("Chat generation failed: %s", error.code)
                yield f"data: {json.dumps({'type': 'error', 'code': error.code, 'message': str(error)})}\n\n"
                return
        except Exception:
            logging.getLogger("courtflow").exception("Chat generation failed")
            error = {"type": "error", "message": "Could not generate a response. Please try again."}
            yield f"data: {json.dumps(error)}\n\n"
            return

        # Stage 5: Validate emitted [C#] citations AND statutory provision numbers against retrieved evidence
        val = validate_citations(content, rag_evidence)
        if not val["all_valid"] and val["invalid_ids"]:
            content = sanitize_invalid_citations(content, val["invalid_ids"])
        prov_check = verify_statutory_claims(content, rag_evidence) if rag_evidence else {
            "cited_provisions": [], "verified": [], "unverified": [], "all_verified": True,
        }
        entailment_res = {"judge_mode": "none", "judge_status": "skipped", "total_claims": 0, "faithfulness_score": 1.0, "all_supported": True, "flagged_claims": []}
        if rag_evidence and not used_deterministic_fallback:
            k_settings = getattr(request.app.state, "knowledge_settings", None)
            if k_settings and getattr(k_settings, "entailment_judge_enabled", False):
                entailment_res = await judge_entailment_async(
                    payload.content,
                    content,
                    rag_evidence,
                    request.app.state.provider,
                    max_claims=getattr(k_settings, "entailment_max_claims", 12),
                )
            else:
                entailment_res = check_entailment_deterministic(content, rag_evidence)
        if rag_evidence and prov_check["unverified"]:
            unv = ", ".join(prov_check["unverified"][:5])
            content = (
                f"{content}\n\n"
                f"> **Verification note:** The following referenced provision(s) did not appear verbatim in the retrieved JUDI excerpts and should be verified directly before reliance: **{unv}**."
            )
        elif rag_evidence and entailment_res.get("judge_mode") == "llm_judge" and entailment_res.get("contradicted", 0) > 0:
            content = (
                f"{content}\n\n"
                f"> **Verification note:** Our entailment check flagged **{entailment_res['contradicted']}** claim(s) that may conflict with the cited JUDI excerpts; please review the attached sources directly."
            )
        if hasattr(request.app.state, "knowledge_store") and citations_payload:
            try:
                request.app.state.knowledge_store.save_citations(
                    conversation_id, "", citations_payload, set(val["valid_ids"])
                )
            except Exception:
                logging.getLogger("courtflow").warning("Could not persist citation references")

        assistant_msg = service.add_message(employee, conversation_id, "assistant", content)
        yield f"data: {json.dumps({'type': 'meta', 'user_message_id': user_msg['id'], 'assistant_message_id': assistant_msg['id'], 'citation_validation': {'referenced': val['referenced_ids'], 'valid': val['valid_ids'], 'invalid': val['invalid_ids'], 'all_valid': val['all_valid']}, 'provision_verification': prov_check, 'entailment': {'mode': entailment_res['judge_mode'], 'status': entailment_res['judge_status'], 'total_claims': entailment_res['total_claims'], 'faithfulness_score': entailment_res['faithfulness_score'], 'all_supported': entailment_res['all_supported'], 'flagged_count': len(entailment_res.get('flagged_claims', []))}, 'deterministic_fallback': used_deterministic_fallback, 'retrieval_ms': rag_meta.get('latency_ms', 0.0)})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
