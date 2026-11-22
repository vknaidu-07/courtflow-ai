from datetime import datetime
from typing import Any
from uuid import uuid4

from app.database import InMemoryDatabase, utc_now
from app.repositories.protocols import AuditRepository
from app.audit.context import correlation_id


class AuditService:
    def __init__(
        self,
        database: InMemoryDatabase | None = None,
        repository: AuditRepository | None = None,
    ) -> None:
        self.events = database.collection("audit_events") if database is not None else []
        self.repository = repository

    def record(self, event_type: str, employee_id: str | None, details: dict[str, Any]) -> dict[str, Any]:
        details = dict(details)
        details.setdefault("correlation_id", correlation_id.get())
        decision = details.get("decision")
        if decision is None and "allowed" in details:
            decision = "allow" if details["allowed"] else "deny"
        if self.repository is not None:
            return self.repository.record(event_type, employee_id, details)
        event = {
            "_id": str(uuid4()),
            "id": None,
            "event_type": event_type,
            "employee_id": employee_id,
            "actor_employee_id": employee_id,
            "action": details.get("action"),
            "decision": decision,
            "reason": details.get("reason"),
            "resource_type": details.get("resource_type"),
            "resource_id": details.get("resource_id"),
            "section": details.get("section"),
            "correlation_id": details.get("correlation_id"),
            "details": details,
            "created_at": utc_now(),
        }
        event["id"] = event["_id"]
        self.events.append(event)
        return event
