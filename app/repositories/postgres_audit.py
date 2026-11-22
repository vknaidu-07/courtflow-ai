from __future__ import annotations

from typing import Any
from uuid import uuid4
from uuid import UUID

from app.repositories.postgres import PostgresDatabase


class PostgresAuditRepository:
    def __init__(self, database: PostgresDatabase) -> None:
        self.database = database

    def record(self, event_type: str, employee_id: str | None, details: dict[str, Any]) -> dict[str, Any]:
        event_id = str(uuid4())
        resource_id = details.get("resource_id")
        try:
            resource_id = str(UUID(resource_id)) if resource_id else None
        except (ValueError, AttributeError):
            resource_id = None
        decision = details.get("decision")
        if decision is None and "allowed" in details:
            decision = "allow" if details["allowed"] else "deny"
        with self.database.transaction(employee_id) as connection:
            connection.execute(
                """
                INSERT INTO audit_events
                    (id, event_type, actor_employee_id, resource_type, resource_id,
                     action, decision, reason, section, correlation_id, details)
                VALUES (
                    %s,
                    %s,
                    (SELECT id FROM employees WHERE employee_id = %s),
                    %s, %s, %s, %s, %s, %s, %s,
                    %s::jsonb
                )
                """,
                (
                    event_id,
                    event_type,
                    employee_id,
                    details.get("resource_type"),
                    resource_id,
                    details.get("action"),
                    decision,
                    details.get("reason"),
                    details.get("section"),
                    details.get("correlation_id"),
                    _json(details),
                ),
            )
        return {
            "id": event_id,
            "_id": event_id,
            "event_type": event_type,
            "employee_id": employee_id,
            "actor_employee_id": employee_id,
            "resource_type": details.get("resource_type"),
            "resource_id": resource_id,
            "action": details.get("action"),
            "decision": decision,
            "reason": details.get("reason"),
            "section": details.get("section"),
            "correlation_id": details.get("correlation_id"),
            "details": details,
        }


def _json(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value, separators=(",", ":"), default=str)
