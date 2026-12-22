import secrets
import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.auth.schemas import LoginRequest, SignupRequest
from app.errors import AuthenticationError
from app.identity.models import Employee

router = APIRouter()
SESSION_COOKIE = "courtflow_session"
GOOGLE_STATE_COOKIE = "courtflow_google_oauth_state"

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def _set_session_cookie(request: Request, response: Response, employee_id: str) -> None:
    token = request.app.state.session_service.create(employee_id)
    settings = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_minutes * 60,
    )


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
    auth = request.app.state.auth_service
    identifier = payload.employee_id.strip()
    # Resolve email or employee_id cleanly (works for SQLite/Postgres AND in-memory test mode)
    resolved = auth.get_employee(identifier)
    if resolved is None and hasattr(auth, "_email_index"):
        eid = auth._email_index.get(identifier.lower())
        if eid:
            resolved = auth.get_employee(eid)
    auth_key = resolved.employee_id if resolved else identifier
    employee = auth.authenticate(auth_key, payload.password)
    if not employee:
        raise AuthenticationError
    _set_session_cookie(request, response, employee.employee_id)
    return {"status": "authenticated"}


@router.post("/signup")
def signup(payload: SignupRequest, request: Request, response: Response) -> dict[str, str]:
    auth = request.app.state.auth_service
    email = payload.email.strip().lower()
    repo = auth.employee_repository

    # Check duplicates by email or employee_id (repo + in-memory index)
    if not hasattr(auth, "_email_index"):
        auth._email_index = {}
    if auth.get_employee(email) is not None or email in auth._email_index:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if repo is not None and hasattr(repo, "get_by_email") and repo.get_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    emp_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    # Self-signup always receives safe least-privilege defaults (never admin/CAO!)
    employee = Employee(
        employee_id=emp_id,
        display_name=payload.full_name.strip(),
        designation=payload.designation.strip() or "Junior Assistant",
        court_unit=payload.court_unit.strip() or "Andhra Pradesh District Court",
        primary_section=payload.primary_section.strip() or "Establishment",
        roles=["junior_assistant"],
        classification_ceiling="INTERNAL",
    )
    pw_hash = auth.password_hasher.hash(payload.password)
    if repo is not None and hasattr(repo, "save"):
        try:
            repo.save(employee, pw_hash, email=email, auth_provider="local")
        except TypeError:
            repo.save(employee, pw_hash)
    auth.employees[employee.employee_id] = (employee, pw_hash)
    auth._email_index[email] = employee.employee_id
    request.app.state.audit_service.record(
        "signup_success", employee.employee_id, {"provider": "local"}
    )
    _set_session_cookie(request, response, employee.employee_id)
    return {"status": "authenticated", "employee_id": employee.employee_id}


@router.get("/google/status")
def google_status(request: Request) -> dict[str, bool]:
    settings = request.app.state.settings
    configured = bool(settings.google_client_id and settings.google_client_secret)
    return {"configured": configured}


@router.get("/google/login")
def google_login(request: Request):
    settings = request.app.state.settings
    if not (settings.google_client_id and settings.google_client_secret):
        return RedirectResponse(url="/?auth_error=google_not_configured", status_code=302)

    state = secrets.token_urlsafe(32)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    resp = RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=302)
    resp.set_cookie(
        GOOGLE_STATE_COOKIE,
        state,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=600,
    )
    return resp


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
):
    settings = request.app.state.settings
    expected_state = request.cookies.get(GOOGLE_STATE_COOKIE, "")
    if error:
        resp = RedirectResponse(url="/?auth_error=google_cancelled", status_code=302)
        resp.delete_cookie(GOOGLE_STATE_COOKIE)
        return resp
    if not code or not state or not expected_state or not secrets.compare_digest(state, expected_state):
        resp = RedirectResponse(url="/?auth_error=google_state_invalid", status_code=302)
        resp.delete_cookie(GOOGLE_STATE_COOKIE)
        return resp
    if not (settings.google_client_id and settings.google_client_secret):
        return RedirectResponse(url="/?auth_error=google_not_configured", status_code=302)

    try:
        tok_res = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15.0,
        )
        if tok_res.status_code != 200:
            raise ValueError("Token exchange failed")
        access_token = tok_res.json().get("access_token")
        if not access_token:
            raise ValueError("Missing access token")
        ui_res = httpx.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15.0,
        )
        if ui_res.status_code != 200:
            raise ValueError("Userinfo lookup failed")
        profile = ui_res.json()
        email = (profile.get("email") or "").strip().lower()
        sub = (profile.get("sub") or "").strip()
        name = (profile.get("name") or email.split("@")[0] or "Google User").strip()
        if not email or not sub or not profile.get("email_verified"):
            raise ValueError("Google account email not verified")
    except Exception:
        request.app.state.audit_service.record("google_login_failure", None, {"reason": "oauth_exchange_failed"})
        resp = RedirectResponse(url="/?auth_error=google_failed", status_code=302)
        resp.delete_cookie(GOOGLE_STATE_COOKIE)
        return resp

    auth = request.app.state.auth_service
    repo = auth.employee_repository
    employee = None
    if repo is not None and hasattr(repo, "get_by_google_sub"):
        employee = repo.get_by_google_sub(sub) or repo.get_by_email(email)
    if employee is None:
        employee = auth.get_employee(email)
    if employee is None:
        emp_id = f"GOOG-{uuid.uuid4().hex[:8].upper()}"
        employee = Employee(
            employee_id=emp_id,
            display_name=name[:120],
            designation="Junior Assistant",
            court_unit="Andhra Pradesh District Court",
            primary_section="Establishment",
            roles=["junior_assistant"],
            classification_ceiling="INTERNAL",
        )
        if repo is not None and hasattr(repo, "save"):
            try:
                repo.save(employee, None, email=email, auth_provider="google", google_sub=sub)
            except TypeError:
                repo.save(employee, "")
        auth.employees[employee.employee_id] = (employee, "")
        request.app.state.audit_service.record(
            "signup_success", employee.employee_id, {"provider": "google"}
        )
    else:
        auth.employees.setdefault(employee.employee_id, (employee, ""))
        request.app.state.audit_service.record(
            "login_success", employee.employee_id, {"provider": "google"}
        )

    resp = RedirectResponse(url="/", status_code=302)
    resp.delete_cookie(GOOGLE_STATE_COOKIE)
    _set_session_cookie(request, response=resp, employee_id=employee.employee_id)
    return resp


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        request.app.state.session_service.revoke(token)
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "logged_out"}
