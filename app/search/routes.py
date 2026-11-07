from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from app.auth.routes import get_current_employee
from app.identity.models import Employee

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def unified_search(
    request: Request,
    q: str = "",
    case_id: str | None = None,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    clean_q = q.strip()
    if not clean_q:
        return {"cases": [], "conversations": []}

    cases = []
    if not case_id and hasattr(request.app.state, "case_service"):
        cases = request.app.state.case_service.list(employee, query=clean_q)

    conversations = request.app.state.conversation_service.list(
        employee,
        query=clean_q,
        case_id=case_id,
        include_archived=False,
    )

    return {
        "query": clean_q,
        "cases": cases,
        "conversations": conversations,
    }

