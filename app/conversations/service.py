from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from app.database import InMemoryDatabase, utc_now
from app.identity.models import Employee
from app.repositories.postgres import PostgresDatabase


class ConversationService:
    def __init__(self, database: InMemoryDatabase) -> None:
        self.database = database
        if isinstance(database, PostgresDatabase):
            self.conversations = []
            self.messages = []
            return
        self.conversations = database.collection("conversations")
        self.messages = database.collection("messages")

    def create(
        self,
        employee: Employee,
        title: str = "New conversation",
        case_id: str | None = None,
    ) -> dict:
        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO conversations
                        (owner_employee_id, title, case_id, is_pinned, is_archived,
                         is_deleted, created_at, updated_at, title_status, title_source, court_unit, section)
                    SELECT id, %s, %s, false, false, false, now(), now(), 'pending', 'initial', court_unit, primary_section
                    FROM employees WHERE employee_id = %s
                    RETURNING id, title, archived, created_at, updated_at,
                              title_status, title_source, title_generated_at,
                              case_id, is_pinned, is_archived, is_deleted
                    """,
                    (title[:120], case_id, employee.employee_id),
                ).fetchone()
                # Update case activity if case_id present
                if case_id:
                    connection.execute(
                        "UPDATE cases SET last_activity_at = now(), updated_at = now() WHERE id = %s",
                        (case_id,),
                    )
            return {
                "id": str(row[0]),
                "owner_id": employee.employee_id,
                "title": row[1],
                "archived": row[2],
                "created_at": row[3],
                "updated_at": row[4],
                "title_status": row[5],
                "title_source": row[6],
                "title_generated_at": row[7],
                "case_id": str(row[8]) if row[8] else None,
                "is_pinned": row[9],
                "is_archived": row[10],
                "is_deleted": row[11],
                "is_manually_renamed": row[6] == "manual",
            }

        conversation = {
            "id": str(uuid4()),
            "owner_id": employee.employee_id,
            "court_unit": employee.court_unit,
            "classification": "INTERNAL",
            "section": next((case["section"] for case in self.database.collection("cases")
                             if case["id"] == case_id), employee.primary_section),
            "title": title[:120],
            "case_id": case_id,
            "archived": False,
            "is_pinned": False,
            "is_archived": False,
            "is_deleted": False,
            "deleted_at": None,
            "title_status": "pending",
            "title_source": "initial",
            "is_manually_renamed": False,
            "title_generated_at": None,
            "created_at": now,
            "updated_at": now,
        }
        self.conversations.append(conversation)
        if case_id:
            cases = self.database.collection("cases")
            for cs in cases:
                if cs["id"] == case_id:
                    cs["last_activity_at"] = now
                    cs["updated_at"] = now
        return conversation

    def owned(self, employee: Employee, conversation_id: str) -> dict | None:
        if isinstance(self.database, PostgresDatabase):
            try:
                UUID(conversation_id)
            except (ValueError, TypeError, AttributeError):
                return None
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    SELECT c.id, c.title, c.archived, c.created_at, c.updated_at,
                           c.title_status, c.title_source, c.title_generated_at,
                           c.case_id, c.is_pinned, c.is_archived, c.is_deleted,
                           cs.name AS case_name, c.court_unit, c.section, c.classification
                    FROM conversations c
                    JOIN employees e ON e.id = c.owner_employee_id
                    LEFT JOIN cases cs ON cs.id = c.case_id
                    WHERE c.id = %s::uuid AND e.employee_id = %s AND NOT COALESCE(c.is_deleted, false)
                    """,
                    (conversation_id, employee.employee_id),
                ).fetchone()
            if row is None:
                return None
            return {
                "id": str(row[0]),
                "owner_id": employee.employee_id,
                "title": row[1],
                "archived": row[2],
                "created_at": row[3],
                "updated_at": row[4],
                "title_status": row[5],
                "title_source": row[6],
                "title_generated_at": row[7],
                "case_id": str(row[8]) if row[8] else None,
                "is_pinned": row[9],
                "is_archived": row[10],
                "is_deleted": row[11],
                "case_name": row[12],
                "court_unit": row[13], "section": row[14], "classification": row[15],
                "is_manually_renamed": row[6] == "manual",
            }

        conv = next(
            (
                item for item in self.conversations
                if item["id"] == conversation_id
                and item["owner_id"] == employee.employee_id
                and not item.get("is_deleted", False)
            ),
            None,
        )
        if not conv:
            return None
        res = dict(conv)
        res["is_manually_renamed"] = conv.get("title_source") == "manual"
        if conv.get("case_id"):
            cases = self.database.collection("cases")
            cs = next((c for c in cases if c["id"] == conv["case_id"]), None)
            res["case_name"] = cs["name"] if cs else None
        else:
            res["case_name"] = None
        return res

    def list(
        self,
        employee: Employee,
        query: str = "",
        case_id: str | None = None,
        unassigned_only: bool = False,
        include_archived: bool = False,
        pinned_only: bool = False,
    ) -> list[dict]:
        clean_q = query.strip().lower()
        clean_case_id = case_id.strip() if (case_id and case_id.strip()) else None
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                sql = """
                    SELECT c.id, c.title, c.archived, c.created_at, c.updated_at,
                           c.title_status, c.title_source, c.title_generated_at,
                           c.case_id, c.is_pinned, c.is_archived, c.is_deleted,
                           cs.name AS case_name
                    FROM conversations c
                    JOIN employees e ON e.id = c.owner_employee_id
                    LEFT JOIN cases cs ON cs.id = c.case_id
                    WHERE e.employee_id = %s
                      AND NOT COALESCE(c.is_deleted, false)
                      AND (%s::boolean OR NOT (COALESCE(c.is_archived, false) OR COALESCE(c.archived, false)))
                      AND (NOT %s::boolean OR (c.case_id IS NULL))
                      AND (%s::uuid IS NULL OR c.case_id = %s::uuid)
                      AND (NOT %s::boolean OR COALESCE(c.is_pinned, false) = true)
                      AND (%s::text = '' OR (c.title ILIKE %s OR EXISTS (
                          SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.content ILIKE %s
                      )))
                    ORDER BY COALESCE(c.is_pinned, false) DESC, COALESCE(c.last_message_at, c.updated_at) DESC
                """
                like_term = f"%{clean_q}%"
                rows = connection.execute(
                    sql,
                    (
                        employee.employee_id,
                        include_archived,
                        unassigned_only,
                        clean_case_id,
                        clean_case_id,
                        pinned_only,
                        clean_q,
                        like_term,
                        like_term,
                    ),
                ).fetchall()
            return [
                {
                    "id": str(row[0]),
                    "owner_id": employee.employee_id,
                    "title": row[1],
                    "archived": row[2],
                    "created_at": row[3],
                    "updated_at": row[4],
                    "title_status": row[5],
                    "title_source": row[6],
                    "title_generated_at": row[7],
                    "case_id": str(row[8]) if row[8] else None,
                    "is_pinned": row[9],
                    "is_archived": row[10],
                    "is_deleted": row[11],
                    "case_name": row[12],
                    "is_manually_renamed": row[6] == "manual",
                }
                for row in rows
            ]

        results = []
        cases = self.database.collection("cases")
        for item in self.conversations:
            if item["owner_id"] != employee.employee_id or item.get("is_deleted", False):
                continue
            if not include_archived and (item.get("is_archived", False) or item.get("archived", False)):
                continue
            if unassigned_only and item.get("case_id"):
                continue
            if case_id is not None and item.get("case_id") != case_id:
                continue
            if pinned_only and not item.get("is_pinned", False):
                continue
            if clean_q:
                title_matches = clean_q in item.get("title", "").lower()
                msg_matches = any(
                    clean_q in m.get("content", "").lower()
                    for m in self.messages
                    if m.get("conversation_id") == item["id"]
                )
                if not (title_matches or msg_matches):
                    continue

            conv = dict(item)
            conv["is_manually_renamed"] = conv.get("title_source") == "manual"
            if conv.get("case_id"):
                cs = next((c for c in cases if c["id"] == conv["case_id"]), None)
                conv["case_name"] = cs["name"] if cs else None
            else:
                conv["case_name"] = None
            results.append(conv)

        results.sort(
            key=lambda x: (not x.get("is_pinned", False), str(x.get("last_message_at") or x.get("updated_at", ""))),
            reverse=True,
        )
        return results

    def move(self, employee: Employee, conversation_id: str, case_id: str | None) -> dict | None:
        now = utc_now()
        clean_case_id = case_id.strip() if (case_id and case_id.strip()) else None
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                connection.execute(
                    """
                    UPDATE conversations c
                    SET case_id = %s::uuid, updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (clean_case_id, conversation_id, employee.employee_id),
                )
                if clean_case_id:
                    connection.execute(
                        "UPDATE cases SET last_activity_at = now(), updated_at = now() WHERE id = %s::uuid",
                        (clean_case_id,),
                    )
            return self.owned(employee, conversation_id)

        conv = next(
            (c for c in self.conversations if c["id"] == conversation_id and c["owner_id"] == employee.employee_id),
            None,
        )
        if not conv:
            return None
        conv["case_id"] = clean_case_id
        conv["section"] = next((case["section"] for case in self.database.collection("cases")
                                if case["id"] == clean_case_id), employee.primary_section)
        conv["updated_at"] = now
        if clean_case_id:
            cases = self.database.collection("cases")
            for cs in cases:
                if cs["id"] == clean_case_id:
                    cs["last_activity_at"] = now
                    cs["updated_at"] = now
        return self.owned(employee, conversation_id)

    def pin(self, employee: Employee, conversation_id: str, is_pinned: bool) -> dict | None:
        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                connection.execute(
                    """
                    UPDATE conversations c
                    SET is_pinned = %s, updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (is_pinned, conversation_id, employee.employee_id),
                )
            return self.owned(employee, conversation_id)

        conv = next(
            (c for c in self.conversations if c["id"] == conversation_id and c["owner_id"] == employee.employee_id),
            None,
        )
        if not conv:
            return None
        conv["is_pinned"] = is_pinned
        conv["updated_at"] = now
        return self.owned(employee, conversation_id)

    def archive(self, employee: Employee, conversation_id: str, is_archived: bool) -> dict | None:
        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                connection.execute(
                    """
                    UPDATE conversations c
                    SET is_archived = %s, archived = %s, updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (is_archived, is_archived, conversation_id, employee.employee_id),
                )
            return self.owned(employee, conversation_id)

        conv = next(
            (c for c in self.conversations if c["id"] == conversation_id and c["owner_id"] == employee.employee_id),
            None,
        )
        if not conv:
            return None
        conv["is_archived"] = is_archived
        conv["archived"] = is_archived
        conv["updated_at"] = now
        return self.owned(employee, conversation_id)

    def delete(self, employee: Employee, conversation_id: str) -> dict | None:
        now = utc_now()
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                connection.execute(
                    """
                    UPDATE conversations c
                    SET is_deleted = true, deleted_at = now(), updated_at = now()
                    FROM employees e
                    WHERE c.id = %s::uuid AND c.owner_employee_id = e.id AND e.employee_id = %s
                    """,
                    (conversation_id, employee.employee_id),
                )
            return {"id": conversation_id, "is_deleted": True}

        conv = next(
            (c for c in self.conversations if c["id"] == conversation_id and c["owner_id"] == employee.employee_id),
            None,
        )
        if not conv:
            return None
        conv["is_deleted"] = True
        conv["deleted_at"] = now
        conv["updated_at"] = now
        return {"id": conversation_id, "is_deleted": True}

    def history(self, employee: Employee, conversation_id: str) -> list[dict]:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                rows = connection.execute(
                    """
                    SELECT m.id, m.role, m.content, m.created_at, m.sequence_no,
                           m.completion_status, m.client_message_id
                    FROM messages m
                    JOIN employees e ON e.id = m.owner_employee_id
                    WHERE m.conversation_id = %s::uuid AND e.employee_id = %s
                    ORDER BY m.sequence_no
                    """,
                    (conversation_id, employee.employee_id),
                ).fetchall()
            return [
                {"id": str(row[0]), "conversation_id": conversation_id,
                 "owner_id": employee.employee_id, "role": row[1], "content": row[2],
                 "created_at": row[3], "sequence_no": row[4],
                 "completion_status": row[5], "client_message_id": row[6]}
                for row in rows
            ]
        return [
            item for item in self.messages
            if item["conversation_id"] == conversation_id and item["owner_id"] == employee.employee_id
        ]

    def add_message(
        self,
        employee: Employee,
        conversation_id: str,
        role: str,
        content: str,
        file_ids: list[str] | None = None,
    ) -> dict:
        now = utc_now()
        stored_file_ids = list(dict.fromkeys(fid for fid in (file_ids or []) if fid))
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO messages
                        (conversation_id, owner_employee_id, role, content, sequence_no,
                         completion_status)
                    SELECT %s::uuid, e.id, %s, %s,
                           COALESCE((SELECT max(sequence_no) + 1
                                     FROM messages WHERE conversation_id = %s::uuid), 0),
                           CASE WHEN %s = 'assistant' THEN 'complete' ELSE 'complete' END
                    FROM employees e
                    WHERE e.employee_id = %s
                    RETURNING id, sequence_no, created_at, completion_status
                    """,
                    (
                        conversation_id, role, content, conversation_id, role,
                        employee.employee_id,
                    ),
                ).fetchone()
                connection.execute(
                    """
                    UPDATE conversations c
                    SET updated_at = now(), last_message_at = now()
                    WHERE c.id = %s::uuid
                    """,
                    (conversation_id,),
                )
                # If conversation belongs to a case, touch the case
                connection.execute(
                    """
                    UPDATE cases cs
                    SET last_activity_at = now(), updated_at = now()
                    FROM conversations c
                    WHERE c.id = %s::uuid AND cs.id = c.case_id
                    """,
                    (conversation_id,),
                )
            return {
                "id": str(row[0]), "conversation_id": conversation_id,
                "owner_id": employee.employee_id, "role": role, "content": content,
                "created_at": row[2], "sequence_no": row[1],
                "completion_status": row[3], "file_ids": stored_file_ids,
            }
        message = {
            "id": str(uuid4()),
            "conversation_id": conversation_id,
            "owner_id": employee.employee_id,
            "role": role,
            "content": content,
            "file_ids": stored_file_ids,
            "created_at": now,
        }
        self.messages.append(message)
        conv = next((c for c in self.conversations if c["id"] == conversation_id), None)
        if conv:
            conv["updated_at"] = now
            conv["last_message_at"] = now
            if conv.get("case_id"):
                cases = self.database.collection("cases")
                for cs in cases:
                    if cs["id"] == conv["case_id"]:
                        cs["last_activity_at"] = now
                        cs["updated_at"] = now
        return message

    def truncate_from(
        self, employee: Employee, conversation_id: str, message_id: str
    ) -> dict | None:
        """Remove message_id and any subsequent messages in the conversation."""
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                target = connection.execute(
                    """
                    SELECT m.id, m.role, m.content, m.sequence_no
                    FROM messages m
                    JOIN employees e ON e.id = m.owner_employee_id
                    WHERE m.conversation_id = %s::uuid
                      AND m.id = %s::uuid
                      AND e.employee_id = %s
                    """,
                    (conversation_id, message_id, employee.employee_id),
                ).fetchone()
                if target is None:
                    return None
                connection.execute(
                    """
                    DELETE FROM messages m
                    USING employees e
                    WHERE m.owner_employee_id = e.id
                      AND e.employee_id = %s
                      AND m.conversation_id = %s::uuid
                      AND m.sequence_no >= %s
                    """,
                    (employee.employee_id, conversation_id, target[3]),
                )
            return {
                "id": str(target[0]),
                "role": target[1],
                "content": target[2],
                "file_ids": [],
            }

        conv_indices = [
            idx for idx, m in enumerate(self.messages)
            if m["conversation_id"] == conversation_id and m["owner_id"] == employee.employee_id
        ]
        target_pos = next(
            (pos for pos, idx in enumerate(conv_indices) if self.messages[idx]["id"] == message_id),
            None,
        )
        if target_pos is None:
            return None
        target_msg = dict(self.messages[conv_indices[target_pos]])
        remove_indices = set(conv_indices[target_pos:])
        self.messages[:] = [m for idx, m in enumerate(self.messages) if idx not in remove_indices]
        return target_msg

    def update_title(
        self,
        employee: Employee,
        conversation_id: str,
        title: str,
        status: str = "generated",
        source: str = "ai",
    ) -> dict | None:
        title_clean = title.strip()[:120]
        if not title_clean:
            return None
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    UPDATE conversations c
                    SET title = %s,
                        title_status = %s,
                        title_source = %s,
                        title_generated_at = NOW(),
                        updated_at = NOW()
                    FROM employees e
                    WHERE c.id = %s::uuid
                      AND c.owner_employee_id = e.id
                      AND e.employee_id = %s
                      AND (c.title_source <> 'manual' OR %s = 'manual')
                    RETURNING c.id, c.title, c.archived, c.created_at, c.updated_at,
                              c.title_status, c.title_source, c.title_generated_at,
                              c.case_id, c.is_pinned, c.is_archived, c.is_deleted
                    """,
                    (
                        title_clean,
                        status,
                        source,
                        conversation_id,
                        employee.employee_id,
                        source,
                    ),
                ).fetchone()
            if row is None:
                return self.owned(employee, conversation_id)
            return {
                "id": str(row[0]), "owner_id": employee.employee_id, "title": row[1],
                "archived": row[2], "created_at": row[3], "updated_at": row[4],
                "title_status": row[5], "title_source": row[6], "title_generated_at": row[7],
                "case_id": str(row[8]) if row[8] else None,
                "is_pinned": row[9], "is_archived": row[10], "is_deleted": row[11],
            }
        conv = next(
            (
                c for c in self.conversations
                if c["id"] == conversation_id and c["owner_id"] == employee.employee_id
            ),
            None,
        )
        if not conv:
            return None
        if conv.get("title_source") == "manual" and source != "manual":
            return self.owned(employee, conversation_id)
        conv["title"] = title_clean
        conv["title_status"] = status
        conv["title_source"] = source
        conv["title_generated_at"] = utc_now()
        conv["updated_at"] = utc_now()
        return self.owned(employee, conversation_id)
