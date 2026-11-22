from contextvars import ContextVar

correlation_id: ContextVar[str | None] = ContextVar("audit_correlation_id", default=None)
