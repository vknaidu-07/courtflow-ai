from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.audit.service import AuditService
from app.clock import Clock
from app.auth.routes import router as auth_router
from app.auth.service import AuthService
from app.auth.sessions import SessionService
from app.authorization.policy_engine import PolicyEngine
from app.config import get_settings
from app.database import get_database
from app.errors import (
    AuthenticationError,
    AuthorizationError,
    authentication_error_handler,
    authorization_error_handler,
)
from app.identity.routes import router as identity_router
from app.logging import configure_logging
from app.cases.routes import router as cases_router
from app.cases.service import CaseService
from app.search.routes import router as search_router
from app.conversations.routes import router as conversations_router
from app.conversations.service import ConversationService
from app.files.routes import router as files_router
from app.files.service import FileService
from app.providers.base import ChatProvider
from app.providers.mock import MockProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from app.repositories.postgres import PostgresDatabase
from app.repositories.postgres_audit import PostgresAuditRepository
from app.repositories.postgres_employees import PostgresEmployeeRepository
from app.repositories.postgres_sessions import PostgresSessionRepository


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response


def create_app(database=None, clock: Clock | None = None, provider: ChatProvider | None = None) -> FastAPI:
    configure_logging()
    settings = get_settings()
    if database is None:
        if settings.app_env in {"simulation", "production"}:
            if not settings.database_url:
                raise RuntimeError("DATABASE_URL is required for APP_ENV simulation or production")
            database = PostgresDatabase(settings.database_url)
        else:
            database = get_database()
    app = FastAPI(title="CourtFlow AI")
    app.add_middleware(SecurityHeadersMiddleware)
    app.state.settings = settings
    if isinstance(database, PostgresDatabase):
        employee_repository = PostgresEmployeeRepository(database)
        audit_repository = PostgresAuditRepository(database)
        session_repository = PostgresSessionRepository(database)
        app.state.employee_repository = employee_repository
        app.state.audit_service = AuditService(repository=audit_repository)
    else:
        employee_repository = None
        session_repository = None
        app.state.audit_service = AuditService(database)
    app.state.policy_engine = PolicyEngine(app.state.audit_service, clock)
    app.state.auth_service = AuthService(app.state.audit_service, employee_repository)
    app.state.session_service = SessionService(database, settings, session_repository, clock)
    if provider is not None:
        app.state.provider = provider
    elif (
        isinstance(database, PostgresDatabase)
        and settings.free_llm_api_key
        and settings.free_llm_base_url
    ):
        app.state.provider = OpenAICompatibleProvider(
            base_url=settings.free_llm_base_url,
            api_key=settings.free_llm_api_key,
            model=settings.free_llm_model,
        )
    else:
        app.state.provider = MockProvider()
    app.state.case_service = CaseService(database)
    app.state.conversation_service = ConversationService(database)
    app.state.file_service = FileService(database, Path("storage"))
    app.add_exception_handler(AuthenticationError, authentication_error_handler)
    app.add_exception_handler(AuthorizationError, authorization_error_handler)
    app.include_router(auth_router, prefix="/auth")
    app.include_router(identity_router)
    app.include_router(cases_router)
    app.include_router(conversations_router)
    app.include_router(files_router)
    app.include_router(search_router)
    app.mount("/static", StaticFiles(directory="app/frontend"), name="static")
    app.mount("/", StaticFiles(directory="app/frontend", html=True), name="frontend")
    return app


app = create_app()
