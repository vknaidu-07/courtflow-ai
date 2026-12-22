from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.audit.service import AuditService
from app.clock import Clock
from app.auth.local_store import SQLiteEmployeeRepository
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
from app.identity.admin import router as identity_admin_router
from app.audit.context import correlation_id
from uuid import uuid4
from app.logging import configure_logging
from app.cases.routes import router as cases_router
from app.cases.service import CaseService
from app.search.routes import router as search_router
from app.knowledge.config import get_rag_settings
from app.knowledge.retriever import HybridRetriever
from app.knowledge.routes import router as knowledge_router
from app.knowledge.store import SQLiteKnowledgeStore
from app.conversations.routes import router as conversations_router
from app.conversations.service import ConversationService
from app.files.routes import router as files_router
from app.files.service import FileService
from app.providers.base import ChatProvider, UnavailableProvider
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
        request_id = str(uuid4())
        token = correlation_id.set(request_id)
        try:
            response = await call_next(request)
        finally:
            correlation_id.reset(token)
        response.headers["X-Correlation-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response


import logging
from datetime import date, timedelta
from app.identity.models import Assignment, Employee


def seed_in_memory_defaults(app: FastAPI, settings) -> None:
    # Prebuilt demo accounts and demo cases intentionally removed.
    # Users register via /auth/signup or Continue with Google OAuth.
    return None


def create_app(database=None, clock: Clock | None = None, provider: ChatProvider | None = None) -> FastAPI:
    configure_logging()
    settings = get_settings()
    # Explicit database injection is the offline test seam, independent of
    # runtime AI configuration and the chosen persistence backend.
    runtime_database = database is None
    if settings.app_env == "production" and (settings.demo_mode or settings.ai_provider == "mock"):
        raise RuntimeError("Production cannot use demo storage or a mock AI provider")
    if runtime_database and settings.ai_provider == "mock" and not settings.demo_mode:
        raise RuntimeError("Mock AI requires explicit DEMO_MODE=true")
    if database is None:
        if settings.demo_mode:
            database = get_database()
        else:
            if not settings.database_url:
                raise RuntimeError("DATABASE_URL is required unless DEMO_MODE=true")
            candidate_db = None
            try:
                candidate_db = PostgresDatabase(settings.database_url)
                # Fast timeout check so remote connection issues don't block server
                with candidate_db.pool.connection(timeout=2.0) as connection:
                    candidate_db.check_runtime(connection, settings.app_env)
                database = candidate_db
            except Exception:
                if candidate_db is not None:
                    try:
                        candidate_db.close()
                    except Exception:
                        logging.getLogger("courtflow").warning("Failed to close unavailable database pool")
                raise RuntimeError("Database unavailable; startup stopped without switching storage") from None

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if runtime_database and isinstance(database, PostgresDatabase):
                database.close()
            if hasattr(app.state, "knowledge_store") and app.state.knowledge_store is not None:
                try:
                    app.state.knowledge_store.close()
                except Exception:
                    pass
            if hasattr(app.state, "employee_repository") and isinstance(app.state.employee_repository, SQLiteEmployeeRepository):
                try:
                    app.state.employee_repository.close()
                except Exception:
                    pass

    app = FastAPI(title="CourtFlow AI", lifespan=lifespan)
    app.add_middleware(SecurityHeadersMiddleware)
    app.state.settings = settings
    if isinstance(database, PostgresDatabase):
        employee_repository = PostgresEmployeeRepository(database)
        audit_repository = PostgresAuditRepository(database)
        session_repository = PostgresSessionRepository(database)
        app.state.employee_repository = employee_repository
        app.state.audit_service = AuditService(repository=audit_repository)
    else:
        if runtime_database:
            rag_dir = get_rag_settings().storage_dir
            employee_repository = SQLiteEmployeeRepository(rag_dir / "courtflow_users.sqlite")
            app.state.employee_repository = employee_repository
        else:
            employee_repository = None
        session_repository = None
        app.state.audit_service = AuditService(database)
    app.state.policy_engine = PolicyEngine(app.state.audit_service, clock)
    app.state.auth_service = AuthService(app.state.audit_service, employee_repository)
    app.state.session_service = SessionService(database, settings, session_repository, clock)

    if provider is not None:
        app.state.provider = provider
    elif not runtime_database:
        app.state.provider = MockProvider()
    elif settings.ai_provider == "mock":
        app.state.provider = MockProvider()
    elif settings.free_llm_api_key and settings.free_llm_base_url:
        app.state.provider = OpenAICompatibleProvider(
            base_url=settings.free_llm_base_url,
            api_key=settings.free_llm_api_key,
            model=settings.free_llm_model,
        )
    else:
        app.state.provider = UnavailableProvider()
    app.state.case_service = CaseService(database)
    app.state.conversation_service = ConversationService(database)
    app.state.file_service = FileService(database, Path("storage"))

    # Initialize CourtFlow AI Knowledge & RAG subsystem
    rag_settings = get_rag_settings()
    rag_store = SQLiteKnowledgeStore(rag_settings.sqlite_path)
    rag_retriever = HybridRetriever(rag_store, rag_settings)
    app.state.knowledge_settings = rag_settings
    app.state.knowledge_store = rag_store
    app.state.knowledge_retriever = rag_retriever

    if not isinstance(database, PostgresDatabase):
        seed_in_memory_defaults(app, settings)
    app.state.runtime = {
        "demo_mode": settings.demo_mode if runtime_database else False,
        "storage": "postgresql" if isinstance(database, PostgresDatabase) else "memory",
        "rag_storage": "sqlite_fts5_vector",
        "rag_corpus_version": rag_store.get_corpus_version(),
        "provider": "mock" if isinstance(app.state.provider, MockProvider) else (
            "unavailable" if isinstance(app.state.provider, UnavailableProvider) else "live"
        ),
    }

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "degraded" if app.state.runtime["provider"] == "unavailable" else "ok",
                **app.state.runtime}
    app.add_exception_handler(AuthenticationError, authentication_error_handler)
    app.add_exception_handler(AuthorizationError, authorization_error_handler)
    app.include_router(auth_router, prefix="/auth")
    app.include_router(identity_router)
    app.include_router(identity_admin_router)
    app.include_router(cases_router)
    app.include_router(conversations_router)
    app.include_router(files_router)
    app.include_router(search_router)
    app.include_router(knowledge_router)
    app.mount("/static", StaticFiles(directory="app/frontend"), name="static")
    app.mount("/", StaticFiles(directory="app/frontend", html=True), name="frontend")
    return app


app = create_app()
