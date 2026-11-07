from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.auth.routes import get_current_employee
from app.errors import AuthorizationError
from app.identity.models import Employee

router = APIRouter(prefix="/files", tags=["files"])


@router.get("")
def list_files(
    request: Request,
    employee: Employee = Depends(get_current_employee),
    case_id: str | None = None,
) -> list[dict]:
    return request.app.state.file_service.list(employee, case_id=case_id)


@router.post("")
async def upload_file(
    request: Request,
    upload: UploadFile = File(...),
    case_id: str | None = None,
    employee: Employee = Depends(get_current_employee),
) -> dict:
    try:
        return await request.app.state.file_service.save(employee, upload, case_id=case_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/{file_id}/download")
def download_file(file_id: str, request: Request, employee: Employee = Depends(get_current_employee)) -> FileResponse:
    record = request.app.state.file_service.get(file_id, employee.employee_id)
    if not record:
        request.app.state.policy_engine.evaluate(
            employee,
            "read",
            resource_owner_id=f"unavailable:{file_id}",
            resource_type="file",
            resource_id=file_id,
        )
        raise AuthorizationError
    decision = request.app.state.policy_engine.evaluate(
        employee,
        "read",
        resource_section=record.get("section"),
        resource_type="file",
        resource_id=record.get("id"),
    )
    if not decision.allowed:
        raise AuthorizationError
    return FileResponse(
        request.app.state.file_service.storage_root / record["storage_name"],
        media_type=record["content_type"],
        filename=record["filename"],
    )
