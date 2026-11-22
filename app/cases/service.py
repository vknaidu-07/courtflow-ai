from __future__ import annotations

from datetime import date, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from app.cases.schemas import CaseCreate, CaseUpdate
from app.database import InMemoryDatabase, utc_now
from app.identity.models import Employee
from app.repositories.postgres import PostgresDatabase


def _is_valid_uuid(val: str | None) -> bool:
    if not val:
        return False
    try:
        UUID(str(val))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


class CaseService:
    def __init__(self, database: InMemoryDatabase) -> None:
        self.database = database
        if isinstance(database, PostgresDatabase):
            self.cases = []
        else:
            self.cases = database.collection("cases")

    def create(self, employee: Employee, payload: CaseCreate) -> dict:
        # Validate that employee has access to this section
        permitted = employee.permitted_sections() or set()
        section = payload.section.strip() if payload.section else ""
        if (not section or section not in permitted) and permitted:
            # Fall back to primary section if invalid
            section = employee.primary_section or next(iter(permitted), "Administration")
        if not section:
            section = employee.primary_section or "Administration"

        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO cases
                        (owner_employee_id, name, description, category, section,
                         reference_number, priority, status, is_pinned, is_archived,
                         is_deleted, created_at, updated_at, last_activity_at, court_unit)
                    SELECT id, %s, %s, %s, %s, %s, %s, %s, false, false, false, now(), now(), now(), court_unit
                    FROM employees WHERE employee_id = %s
                    RETURNING id, name, description, category, section, reference_number,
                              priority, status, is_pinned, is_archived, is_deleted,
                              created_at, updated_at, last_activity_at
                    """,
                    (
                        payload.name[:150],
                        payload.description[:1000],
                        payload.category[:100],
                        section,
                        payload.reference_number[:100] if payload.reference_number else None,
                        payload.priority,
                        payload.status,
                        employee.employee_id,
                    ),
                ).fetchone()
            if not row:
                raise HTTPException(status_code=400, detail="Employee not found or unauthorized to create case")
            return {
                "id": str(row[0]),
                "owner_id": employee.employee_id,
                "name": row[1],
                "description": row[2],
                "category": row[3],
                "section": row[4],
                "reference_number": row[5],
                "priority": row[6],
                "status": row[7],
                "is_pinned": row[8],
                "is_archived": row[9],
                "is_deleted": row[10],
                "created_at": row[11],
                "updated_at": row[12],
                "last_activity_at": row[13],
                "conversation_count": 0,
                "file_count": 0,
            }

        case = {
            "id": str(uuid4()),
            "owner_id": employee.employee_id,
            "court_unit": employee.court_unit,
            "classification": "INTERNAL",
            "name": payload.name[:150],
            "description": payload.description[:1000],
            "category": payload.category[:100],
            "section": section,
            "reference_number": payload.reference_number[:100] if payload.reference_number else None,
            "priority": payload.priority,
            "status": payload.status,
            "is_pinned": False,
            "is_archived": False,
            "is_deleted": False,
            "deleted_at": None,
            "created_at": now,
            "updated_at": now,
            "last_activity_at": now,
            "conversation_count": 0,
            "file_count": 0,
        }
        self.cases.append(case)
        return case

    def list(
        self,
        employee: Employee,
        include_archived: bool = False,
        query: str = "",
    ) -> list[dict]:
        clean_q = query.strip().lower()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                query_sql = """
                    SELECT c.id, c.name, c.description, c.category, c.section,
                           c.reference_number, c.priority, c.status, c.is_pinned,
                           c.is_archived, c.is_deleted, c.created_at, c.updated_at,
                           c.last_activity_at,
                           (SELECT count(*) FROM conversations cv WHERE cv.case_id = c.id AND NOT cv.is_deleted) AS conv_count,
                           (SELECT count(*) FROM files f WHERE f.case_id = c.id) AS file_count
                    FROM cases c
                    JOIN employees e ON e.id = c.owner_employee_id
                    WHERE e.employee_id = %s
                      AND NOT c.is_deleted
                      AND (%s OR NOT c.is_archived)
                      AND (%s = '' OR (c.name ILIKE %s OR c.description ILIKE %s OR c.category ILIKE %s OR COALESCE(c.reference_number, '') ILIKE %s))
                    ORDER BY c.is_pinned DESC, c.last_activity_at DESC, c.updated_at DESC
                """
                like_term = f"%{clean_q}%"
                rows = connection.execute(
                    query_sql,
                    (
                        employee.employee_id,
                        include_archived,
                        clean_q,
                        like_term,
                        like_term,
                        like_term,
                        like_term,
                    ),
                ).fetchall()
            return [
                {
                    "id": str(r[0]),
                    "owner_id": employee.employee_id,
                    "name": r[1],
                    "description": r[2],
                    "category": r[3],
                    "section": r[4],
                    "reference_number": r[5],
                    "priority": r[6],
                    "status": r[7],
                    "is_pinned": r[8],
                    "is_archived": r[9],
                    "is_deleted": r[10],
                    "created_at": r[11],
                    "updated_at": r[12],
                    "last_activity_at": r[13],
                    "conversation_count": r[14],
                    "file_count": r[15],
                }
                for r in rows
            ]

        conversations = self.database.collection("conversations")
        files = self.database.collection("files")
        results = []
        for c in self.cases:
            if c["owner_id"] != employee.employee_id or c.get("is_deleted", False):
                continue
            if not include_archived and c.get("is_archived", False):
                continue
            if clean_q:
                combined = f"{c['name']} {c.get('description', '')} {c.get('category', '')} {c.get('reference_number', '')}".lower()
                if clean_q not in combined:
                    continue
            conv_count = sum(
                1 for cv in conversations
                if cv.get("case_id") == c["id"] and not cv.get("is_deleted", False)
            )
            file_count = sum(1 for f in files if f.get("case_id") == c["id"])
            item = dict(c)
            item["conversation_count"] = conv_count
            item["file_count"] = file_count
            results.append(item)
        results.sort(key=lambda x: (not x.get("is_pinned", False), str(x.get("last_activity_at", ""))), reverse=True)
        return results

    def get(self, employee: Employee, case_id: str) -> dict | None:
        if not _is_valid_uuid(case_id):
            return None
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    SELECT c.id, c.name, c.description, c.category, c.section,
                           c.reference_number, c.priority, c.status, c.is_pinned,
                           c.is_archived, c.is_deleted, c.created_at, c.updated_at,
                           c.last_activity_at,
                           (SELECT count(*) FROM conversations cv WHERE cv.case_id = c.id AND NOT COALESCE(cv.is_deleted, false)) AS conv_count,
                           (SELECT count(*) FROM files f WHERE f.case_id = c.id) AS file_count
                    FROM cases c
                    JOIN employees e ON e.id = c.owner_employee_id
                    WHERE c.id = %s::uuid AND e.employee_id = %s AND NOT COALESCE(c.is_deleted, false)
                    """,
                    (case_id, employee.employee_id),
                ).fetchone()
            if not row:
                return None
            return {
                "id": str(row[0]),
                "owner_id": employee.employee_id,
                "name": row[1],
                "description": row[2],
                "category": row[3],
                "section": row[4],
                "reference_number": row[5],
                "priority": row[6],
                "status": row[7],
                "is_pinned": row[8],
                "is_archived": row[9],
                "is_deleted": row[10],
                "created_at": row[11],
                "updated_at": row[12],
                "last_activity_at": row[13],
                "conversation_count": row[14],
                "file_count": row[15],
            }

        case = next(
            (c for c in self.cases if c["id"] == case_id and c["owner_id"] == employee.employee_id and not c.get("is_deleted", False)),
            None,
        )
        if not case:
            return None
        conversations = self.database.collection("conversations")
        files = self.database.collection("files")
        item = dict(case)
        item["conversation_count"] = sum(
            1 for cv in conversations if cv.get("case_id") == case_id and not cv.get("is_deleted", False)
        )
        item["file_count"] = sum(1 for f in files if f.get("case_id") == case_id)
        return item

    def update(self, employee: Employee, case_id: str, payload: CaseUpdate) -> dict | None:
        if not _is_valid_uuid(case_id):
            return None
        case = self.get(employee, case_id)
        if not case:
            return None

        updates: list[str] = []
        params: list[object] = []

        if payload.name is not None:
            updates.append("name = %s")
            params.append(payload.name[:150])
        if payload.description is not None:
            updates.append("description = %s")
            params.append(payload.description[:1000])
        if payload.category is not None:
            updates.append("category = %s")
            params.append(payload.category[:100])
        if payload.section is not None:
            permitted = employee.permitted_sections()
            sec = payload.section.strip()
            if sec in permitted or not permitted:
                updates.append("section = %s")
                params.append(sec)
        if payload.reference_number is not None:
            updates.append("reference_number = %s")
            params.append(payload.reference_number[:100] if payload.reference_number else None)
        if payload.priority is not None:
            updates.append("priority = %s")
            params.append(payload.priority)
        if payload.status is not None:
            updates.append("status = %s")
            params.append(payload.status)
        if payload.is_pinned is not None:
            updates.append("is_pinned = %s")
            params.append(payload.is_pinned)
        if payload.is_archived is not None:
            updates.append("is_archived = %s")
            params.append(payload.is_archived)

        if not updates:
            return case

        updates.append("updated_at = now()")

        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                set_clause = ", ".join(updates)
                params.extend([case_id, employee.employee_id])
                connection.execute(
                    f"""
                    UPDATE cases c
                    SET {set_clause}
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    params,
                )
            return self.get(employee, case_id)

        target = next((c for c in self.cases if c["id"] == case_id and c["owner_id"] == employee.employee_id), None)
        if not target:
            return None
        if payload.name is not None: target["name"] = payload.name[:150]
        if payload.description is not None: target["description"] = payload.description[:1000]
        if payload.category is not None: target["category"] = payload.category[:100]
        if payload.section is not None: target["section"] = payload.section
        if payload.reference_number is not None: target["reference_number"] = payload.reference_number
        if payload.priority is not None: target["priority"] = payload.priority
        if payload.status is not None: target["status"] = payload.status
        if payload.is_pinned is not None: target["is_pinned"] = payload.is_pinned
        if payload.is_archived is not None: target["is_archived"] = payload.is_archived
        target["updated_at"] = utc_now()
        return self.get(employee, case_id)

    def pin(self, employee: Employee, case_id: str, is_pinned: bool) -> dict | None:
        return self.update(employee, case_id, CaseUpdate(is_pinned=is_pinned))

    def archive(self, employee: Employee, case_id: str, is_archived: bool) -> dict | None:
        status = "archived" if is_archived else "active"
        return self.update(employee, case_id, CaseUpdate(is_archived=is_archived, status=status))

    def delete(self, employee: Employee, case_id: str) -> dict | None:
        if not _is_valid_uuid(case_id):
            return None
        case = self.get(employee, case_id)
        if not case:
            return None

        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                # Soft delete case
                connection.execute(
                    """
                    UPDATE cases c
                    SET is_deleted = true, deleted_at = now(), updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (case_id, employee.employee_id),
                )
                # Detach conversations safely to Unassigned
                connection.execute(
                    """
                    UPDATE conversations c
                    SET case_id = NULL, updated_at = now()
                    FROM employees e
                    WHERE c.case_id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (case_id, employee.employee_id),
                )
            case["is_deleted"] = True
            case["deleted_at"] = now
            return case

        target = next((c for c in self.cases if c["id"] == case_id and c["owner_id"] == employee.employee_id), None)
        if target:
            target["is_deleted"] = True
            target["deleted_at"] = now
            target["updated_at"] = now
            # Detach conversations in memory
            conversations = self.database.collection("conversations")
            for cv in conversations:
                if cv.get("case_id") == case_id:
                    cv["case_id"] = None
                    cv["updated_at"] = now
        return target

    def touch_activity(self, employee: Employee, case_id: str) -> None:
        if not _is_valid_uuid(case_id):
            return
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                connection.execute(
                    """
                    UPDATE cases c
                    SET last_activity_at = now(), updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (case_id, employee.employee_id),
                )
        else:
            target = next((c for c in self.cases if c["id"] == case_id and c["owner_id"] == employee.employee_id), None)
            if target:
                target["last_activity_at"] = utc_now()
                target["updated_at"] = utc_now()

