"""Stage 6: Authenticated Knowledge, Hybrid Search, Source PDF Viewer & Admin Ingestion APIs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth.routes import get_current_employee
from app.authorization.policies import CLASSIFICATION_RANK
from app.errors import AuthorizationError
from app.identity.models import Employee
from app.knowledge.act_aliases import AP_DEPARTMENT_ROUTING
from app.knowledge.ingest import run_ingestion
from app.knowledge.models import KnowledgeDocument
from app.knowledge.rag_service import match_department_routing

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
logger = logging.getLogger("courtflow.rag.api")


class IngestRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=2000)
    force: bool = False
    rebuild_embeddings: bool = True
    doc_ids: list[str] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    status: str = Field(pattern="^(approved|quarantined|rejected|superseded|pending_review)$")
    notes: str = Field(default="", max_length=500)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=6, ge=1, le=12)
    conversation_context: str = Field(default="", max_length=1000)


def _is_admin(employee: Employee) -> bool:
    return "system_administrator" in employee.roles or "chief_administrative_officer" in employee.roles


def _require_admin(request: Request, employee: Employee, action_name: str = "administer") -> None:
    decision = request.app.state.policy_engine.evaluate(
        employee, action_name, resource_owner_id=employee.employee_id, resource_type="knowledge"
    )
    if not (decision.allowed or _is_admin(employee)):
        request.app.state.audit_service.record(
            "knowledge_admin_denied",
            employee.employee_id,
            {"decision": "deny", "reason": decision.reason},
        )
        raise AuthorizationError


def _can_read_doc(employee: Employee, doc: dict[str, Any], allow_unapproved: bool = False) -> bool:
    max_rank = CLASSIFICATION_RANK.get(employee.classification_ceiling, 0)
    doc_rank = CLASSIFICATION_RANK.get(doc.get("access_classification", "CONFIDENTIAL"), 99)
    if doc_rank > max_rank:
        return False
    if doc.get("court_unit", "*") != "*" and doc["court_unit"] != employee.court_unit:
        return False
    if doc.get("section_scope", "*") != "*" and doc["section_scope"] not in employee.permitted_sections():
        return False
    if not (allow_unapproved and _is_admin(employee)) and doc.get("approval_status") != "approved":
        return False
    return True


def _sanitize_doc(doc: dict[str, Any]) -> dict[str, Any]:
    out = dict(doc)
    out.pop("original_rel_path", None)  # NEVER expose local filesystem paths
    out["source_endpoint"] = f"/knowledge/sources/{out['doc_id']}/pdf"
    return out


@router.get("/stats")
def knowledge_stats(
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    store = request.app.state.knowledge_store
    stats = store.get_stats()
    return {
        "corpus_version": stats["corpus_version"],
        "documents_total": stats["documents_total"],
        "documents_approved": stats["by_approval"].get("approved", 0),
        "documents_quarantined": stats["by_approval"].get("quarantined", 0),
        "duplicates": stats["duplicates"],
        "chunks_total": stats["chunks_total"],
        "pages_total": stats["pages_total"],
        "by_quality": stats["by_quality"],
    }


@router.get("/departments")
def list_departments(
    q: str = "",
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    if q.strip():
        matches = match_department_routing(q)
        return {"query": q, "matches": matches, "note": "Administrative routing is distinct from statutory provisions."}
    return {"departments": AP_DEPARTMENT_ROUTING, "note": "Administrative routing is distinct from statutory provisions."}


@router.get("/sources")
def list_sources(
    request: Request,
    q: str = "",
    category: str = "",
    jurisdiction: str = "",
    approval_status: str = "",
    include_unapproved: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    store = request.app.state.knowledge_store
    max_rank = CLASSIFICATION_RANK.get(employee.classification_ceiling, 0)
    allow_unapp = include_unapproved and _is_admin(employee)
    docs = store.list_documents(
        query=q.strip(),
        category=category.strip(),
        jurisdiction=jurisdiction.strip(),
        approval_status=approval_status.strip(),
        include_unapproved=allow_unapp,
        max_rank=max_rank,
        court_unit=employee.court_unit,
        permitted_sections=employee.permitted_sections(),
        limit=limit,
        offset=offset,
    )
    return {
        "count": len(docs),
        "items": [_sanitize_doc(d) for d in docs],
    }


@router.get("/sources/{doc_id}")
def get_source(
    doc_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    store = request.app.state.knowledge_store
    doc = store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    if not _can_read_doc(employee, doc, allow_unapproved=True):
        request.app.state.audit_service.record(
            "knowledge_source_denied", employee.employee_id, {"doc_id": doc_id, "decision": "deny"}
        )
        raise AuthorizationError
    request.app.state.audit_service.record(
        "knowledge_source_metadata_read", employee.employee_id, {"doc_id": doc_id, "decision": "allow"}
    )
    return _sanitize_doc(doc)


@router.get("/sources/{doc_id}/chunks")
def get_source_chunks(
    doc_id: str,
    request: Request,
    limit: int = Query(default=40, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    store = request.app.state.knowledge_store
    doc = store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    if not _can_read_doc(employee, doc, allow_unapproved=True):
        raise AuthorizationError
    return {
        "doc_id": doc_id,
        "title": doc["title"],
        "chunks": store.get_doc_chunks(doc_id, limit=limit, offset=offset),
    }


@router.get("/sources/{doc_id}/pdf")
def open_source_pdf(
    doc_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
):
    """
    Authenticated source viewer endpoint. Verifies permissions again on every open,
    logs audit record, prevents path traversal, and streams original PDF inline for #page=N.
    """
    store = request.app.state.knowledge_store
    settings = request.app.state.knowledge_settings
    doc = store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    if not _can_read_doc(employee, doc, allow_unapproved=True):
        request.app.state.audit_service.record(
            "knowledge_pdf_denied", employee.employee_id, {"doc_id": doc_id, "decision": "deny"}
        )
        raise AuthorizationError

    rel_path = doc.get("original_rel_path", "")
    if not rel_path:
        raise HTTPException(status_code=404, detail="Original file path unavailable")

    root_resolved = settings.corpus_root.resolve()
    target = (root_resolved / rel_path).resolve()
    # Strict containment check — blocks any path traversal
    try:
        target.relative_to(root_resolved)
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid document location") from None

    if not target.exists() or not target.is_file():
        # Optional lazy single-PDF fetch from private HF Dataset (used on Render Free ephemeral disk)
        if settings.hf_dataset_repo:
            try:
                from huggingface_hub import hf_hub_download

                posix_rel = rel_path.replace("\\", "/").lstrip("/")
                hf_hub_download(
                    repo_id=settings.hf_dataset_repo,
                    repo_type="dataset",
                    filename=f"judi_files/{posix_rel}",
                    local_dir=str(settings.corpus_root.parent),
                    token=settings.hf_token or None,
                )
                target = (root_resolved / rel_path).resolve()
                target.relative_to(root_resolved)
            except Exception:
                logger.warning("Lazy PDF fetch failed for doc_id=%s", doc_id)
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail="Original source PDF is missing on disk")

    request.app.state.audit_service.record(
        "knowledge_pdf_opened",
        employee.employee_id,
        {"doc_id": doc_id, "decision": "allow"},
    )
    safe_dl_name = f"{doc_id}.pdf"
    return FileResponse(
        path=str(target),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_dl_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/search")
def search_knowledge(
    request: Request,
    q: str = Query(..., min_length=1, max_length=1000),
    top_k: int = Query(default=6, ge=1, le=15),
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    retriever = request.app.state.knowledge_retriever
    evidence, meta = retriever.retrieve(q, employee, top_k=top_k)
    depts = match_department_routing(q)
    return {
        "query": q,
        "meta": meta,
        "departments": depts,
        "results": [e.to_citation_dict() for e in evidence],
    }


@router.post("/ask")
def ask_knowledge_deterministic(
    payload: AskRequest,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    """Fast retrieval + structured citation pack endpoint (deterministic, zero LLM latency)."""
    from app.knowledge.rag_service import build_deterministic_exact_answer

    retriever = request.app.state.knowledge_retriever
    evidence, meta = retriever.retrieve(
        payload.question,
        employee,
        top_k=payload.top_k,
        conversation_context=payload.conversation_context,
    )
    depts = match_department_routing(payload.question)
    answer = build_deterministic_exact_answer(payload.question, evidence, depts)
    return {
        "answer": answer,
        "citations": [e.to_citation_dict() for e in evidence],
        "departments": depts,
        "meta": meta,
    }


@router.post("/ingest")
def trigger_ingestion(
    payload: IngestRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    _require_admin(request, employee, "administer")
    store = request.app.state.knowledge_store
    settings = request.app.state.knowledge_settings
    retriever = request.app.state.knowledge_retriever

    def _run() -> None:
        try:
            doc_filter = set(payload.doc_ids) if payload.doc_ids else None
            stats = run_ingestion(
                store,
                settings,
                started_by=employee.employee_id,
                limit=payload.limit,
                force=payload.force,
                rebuild_embeddings=payload.rebuild_embeddings,
                doc_ids_filter=doc_filter,
            )
            retriever.reload_embeddings()
            request.app.state.audit_service.record(
                "knowledge_ingestion_completed",
                employee.employee_id,
                {"job_id": stats.get("job_id"), "processed": stats.get("processed")},
            )
        except Exception:
            logger.exception("Background knowledge ingestion failed")

    background_tasks.add_task(_run)
    request.app.state.audit_service.record(
        "knowledge_ingestion_started", employee.employee_id, {"decision": "allow", "force": payload.force}
    )
    return {"status": "queued", "message": "Ingestion job queued in background."}


@router.get("/jobs")
def list_ingestion_jobs(
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    _require_admin(request, employee, "administer")
    return {"jobs": request.app.state.knowledge_store.list_jobs()}


@router.post("/sources/{doc_id}/approve")
def update_source_approval(
    doc_id: str,
    payload: ApprovalRequest,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict[str, Any]:
    _require_admin(request, employee, "administer")
    updated = request.app.state.knowledge_store.approve_document(
        doc_id, payload.status, employee.employee_id, payload.notes
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    request.app.state.audit_service.record(
        "knowledge_approval_changed",
        employee.employee_id,
        {"doc_id": doc_id, "new_status": payload.status, "decision": "allow"},
    )
    return _sanitize_doc(updated)
