from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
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
@router.post("/upload")
async def upload_file(
    request: Request,
    upload: UploadFile | None = File(None),
    file: UploadFile | None = File(None),
    case_id: str | None = Form(None),
    employee: Employee = Depends(get_current_employee),
) -> dict:
    target = upload or file
    if target is None:
        raise HTTPException(status_code=400, detail="No file provided")
    actual_case_id = case_id or request.query_params.get("case_id")
    try:
        return await request.app.state.file_service.save(employee, target, case_id=actual_case_id)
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
