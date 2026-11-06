from fastapi import APIRouter, Depends, Request, Response

from app.auth.schemas import LoginRequest
from app.errors import AuthenticationError
from app.identity.models import Employee

router = APIRouter()
SESSION_COOKIE = "courtflow_session"


def get_current_employee(request: Request) -> Employee:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AuthenticationError
    session = request.app.state.session_service.resolve(token)
    if not session:
        raise AuthenticationError
    employee = request.app.state.auth_service.get_employee(session.employee_id)
    if not employee or employee.status != "active":
        raise AuthenticationError
    return employee


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, str]:
    employee = request.app.state.auth_service.authenticate(payload.employee_id, payload.password)
    if not employee:
        raise AuthenticationError
    token = request.app.state.session_service.create(employee.employee_id)
    settings = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_minutes * 60,
    )
    return {"status": "authenticated"}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        request.app.state.session_service.revoke(token)
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "logged_out"}
