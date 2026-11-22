from __future__ import annotations

import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.agent.orchestrator import Orchestrator
from app.agent.title_generator import TitleGenerator
from app.auth.routes import get_current_employee
from app.conversations.schemas import (
    ConversationCreate,
    ConversationUpdate,
    MessageCreate,
    MoveConversation,
    PinConversation,
)
from app.errors import AuthorizationError
from app.identity.models import Employee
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
    return request.app.state.conversation_service.history(employee, conversation_id)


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
    service.add_message(employee, conversation_id, "user", payload.content)
    messages = [{"role": item["role"], "content": item["content"]} for item in history]
    messages.append({"role": "user", "content": payload.content})
    orchestrator = Orchestrator(request.app.state.provider)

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

        parts: list[str] = []
        try:
            async for chunk in request.app.state.provider.stream_chat(
                orchestrator.build_messages(
                    employee, messages[:-1], payload.content, attached_files, case_context=case_context,
                    at=request.app.state.policy_engine.clock.today(),
                )
            ):
                parts.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
            content = "".join(parts)
            if not content.strip():
                raise ValueError("The provider returned an empty response")
            service.add_message(employee, conversation_id, "assistant", content)
        except ProviderError as error:
            logging.getLogger("courtflow").warning("Chat generation failed: %s", error.code)
            yield f"data: {json.dumps({'type': 'error', 'code': error.code, 'message': str(error)})}\n\n"
            return
        except Exception:
            logging.getLogger("courtflow").exception("Chat generation failed")
            error = {"type": "error", "message": "Could not generate a response. Please try again."}
            yield f"data: {json.dumps(error)}\n\n"
            return
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
