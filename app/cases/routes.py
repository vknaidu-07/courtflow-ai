from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.auth.routes import get_current_employee
from app.cases.schemas import CaseCreate, CaseUpdate
from app.errors import AuthorizationError
from app.identity.models import Employee
from app.authorization.resources import require_resource, resource_decision

router = APIRouter(prefix="/cases", tags=["cases"])


class PinPayload(BaseModel):
    is_pinned: bool = True


def _case(request, employee, case_id, action="read"):
    record = request.app.state.case_service.get(employee, case_id)
    if not record:
        raise HTTPException(status_code=404, detail="Case not found")
    require_resource(request, employee, record, "case", action)
    return record


@router.post("")
def create_case(
    payload: CaseCreate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    require_resource(request, employee, {"owner_id": employee.employee_id,
        "court_unit": employee.court_unit, "section": payload.section}, "case", "draft")
    return request.app.state.case_service.create(employee, payload)


@router.get("")
def list_cases(
    request: Request,
    employee: Employee = Depends(get_current_employee),
    include_archived: bool = False,
    q: str = "",
) -> list[dict]:
    return [record for record in request.app.state.case_service.list(employee, include_archived, q)
            if resource_decision(request, employee, record, "case").allowed]


@router.get("/{case_id}")
def get_case(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    case = request.app.state.case_service.get(employee, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    require_resource(request, employee, case, "case")
    return case


@router.patch("/{case_id}")
def update_case(
    case_id: str,
    payload: CaseUpdate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    record = _case(request, employee, case_id, "draft")
    if payload.section is not None:
        require_resource(request, employee, {**record, "section": payload.section}, "case", "draft")
    updated = request.app.state.case_service.update(employee, case_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Case not found")
    return updated


@router.post("/{case_id}/pin")
def pin_case(
    case_id: str,
    payload: PinPayload,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _case(request, employee, case_id, "draft")
    updated = request.app.state.case_service.pin(employee, case_id, payload.is_pinned)
    if not updated:
        raise HTTPException(status_code=404, detail="Case not found")
    return updated


@router.post("/{case_id}/archive")
def archive_case(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _case(request, employee, case_id, "draft")
    updated = request.app.state.case_service.archive(employee, case_id, True)
    if not updated:
        raise HTTPException(status_code=404, detail="Case not found")
    return updated


@router.post("/{case_id}/restore")
def restore_case(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _case(request, employee, case_id, "draft")
    updated = request.app.state.case_service.archive(employee, case_id, False)
    if not updated:
        raise HTTPException(status_code=404, detail="Case not found")
    return updated


@router.delete("/{case_id}")
def delete_case(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    _case(request, employee, case_id, "draft")
    deleted = request.app.state.case_service.delete(employee, case_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Case not found")
    return {"message": "Case deleted successfully", "id": case_id}


@router.get("/{case_id}/conversations")
def get_case_conversations(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> list[dict]:
    case = request.app.state.case_service.get(employee, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    require_resource(request, employee, case, "case")
    return request.app.state.conversation_service.list(employee, case_id=case_id)


@router.get("/{case_id}/documents")
def get_case_documents(
    case_id: str,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> list[dict]:
    case = request.app.state.case_service.get(employee, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    # Return all files attached to this case or its conversations
    require_resource(request, employee, case, "case")
    return [record for record in request.app.state.file_service.list(employee, case_id=case_id)
            if resource_decision(request, employee, record).allowed]

