from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from app.identity.models import Employee


class EmployeeRepository(Protocol):
    def get(self, employee_id: str) -> Employee | None: ...

    def save(self, employee: Employee, password_hash: str, actor_employee_id: str | None = None,
             update_password: bool = True) -> None: ...

    def get_password_hash(self, employee_id: str) -> str | None: ...


class SessionRepository(Protocol):
    def create(self, employee_id: str, token_hash: str, created_at: datetime, expires_at: datetime) -> None: ...

    def get(self, token_hash: str) -> dict[str, Any] | None: ...

    def touch(self, token_hash: str, last_seen_at: datetime) -> None: ...

    def revoke(self, token_hash: str, revoked_at: datetime) -> None: ...

    def revoke_employee(self, employee_id: str, revoked_at: datetime) -> None: ...


class AuditRepository(Protocol):
    def record(self, event_type: str, employee_id: str | None, details: dict[str, Any]) -> dict[str, Any]: ...
