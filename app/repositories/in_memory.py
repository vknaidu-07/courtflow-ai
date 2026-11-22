from __future__ import annotations

from typing import Any

from app.database import InMemoryDatabase
from app.identity.models import Employee


class InMemoryEmployeeRepository:
    def __init__(self, database: InMemoryDatabase) -> None:
        self.database = database

    def get(self, employee_id: str) -> Employee | None:
        record = self.database.collection("employee_records")
        for item in record:
            if item["employee"].employee_id == employee_id:
                return item["employee"]
        return None

    def save(self, employee: Employee, password_hash: str, actor_employee_id: str | None = None,
             update_password: bool = True) -> None:
        if not update_password:
            password_hash = self.get_password_hash(employee.employee_id) or password_hash
        records = self.database.collection("employee_records")
        records[:] = [item for item in records if item["employee"].employee_id != employee.employee_id]
        records.append({"employee": employee, "password_hash": password_hash})

    def get_password_hash(self, employee_id: str) -> str | None:
        employee = self.get(employee_id)
        if employee is None:
            return None
        return next(
            item["password_hash"]
            for item in self.database.collection("employee_records")
            if item["employee"].employee_id == employee_id
        )


class InMemoryAuditRepository:
    def __init__(self, database: InMemoryDatabase) -> None:
        self.database = database

    def record(self, event_type: str, employee_id: str | None, details: dict[str, Any]) -> dict[str, Any]:
        from app.database import utc_now
        from uuid import uuid4

        event = {
            "_id": str(uuid4()),
            "event_type": event_type,
            "employee_id": employee_id,
            "details": details,
            "created_at": utc_now(),
        }
        self.database.collection("audit_events").append(event)
        return event
