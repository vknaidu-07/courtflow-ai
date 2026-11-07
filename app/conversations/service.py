from __future__ import annotations

from datetime import datetime
from uuid import uuid4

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

    def create(self, employee: Employee, title: str = "New conversation") -> dict:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO conversations (owner_employee_id, title)
                    SELECT id, %s FROM employees WHERE employee_id = %s
                    RETURNING id, title, archived, created_at, updated_at,
                              title_status, title_source, title_generated_at
                    """,
                    (title[:120], employee.employee_id),
                ).fetchone()
            return {
                "id": str(row[0]), "owner_id": employee.employee_id, "title": row[1],
                "archived": row[2], "created_at": row[3], "updated_at": row[4],
                "title_status": row[5], "title_source": row[6], "title_generated_at": row[7],
            }
        conversation = {
            "id": str(uuid4()),
            "owner_id": employee.employee_id,
            "title": title[:120],
            "archived": False,
            "title_status": "pending",
            "title_source": "initial",
            "title_generated_at": None,
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        self.conversations.append(conversation)
        return conversation

    def owned(self, employee: Employee, conversation_id: str) -> dict | None:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    SELECT c.id, c.title, c.archived, c.created_at, c.updated_at,
                           c.title_status, c.title_source, c.title_generated_at
                    FROM conversations c
                    JOIN employees e ON e.id = c.owner_employee_id
                    WHERE c.id = %s AND e.employee_id = %s
                    """,
                    (conversation_id, employee.employee_id),
                ).fetchone()
            if row is None:
                return None
            return {
                "id": str(row[0]), "owner_id": employee.employee_id, "title": row[1],
                "archived": row[2], "created_at": row[3], "updated_at": row[4],
                "title_status": row[5], "title_source": row[6], "title_generated_at": row[7],
            }
        return next(
            (
                item for item in self.conversations
                if item["id"] == conversation_id and item["owner_id"] == employee.employee_id
            ),
            None,
        )

    def list(self, employee: Employee, query: str = "") -> list[dict]:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                rows = connection.execute(
                    """
                    SELECT c.id, c.title, c.archived, c.created_at, c.updated_at,
                           c.title_status, c.title_source, c.title_generated_at
                    FROM conversations c
                    JOIN employees e ON e.id = c.owner_employee_id
                    WHERE e.employee_id = %s AND NOT c.archived
                      AND (%s = '' OR c.title ILIKE %s)
                    ORDER BY c.updated_at DESC
                    """,
                    (employee.employee_id, query, f"%{query}%"),
                ).fetchall()
            return [
                {"id": str(row[0]), "owner_id": employee.employee_id, "title": row[1],
                 "archived": row[2], "created_at": row[3], "updated_at": row[4],
                 "title_status": row[5], "title_source": row[6], "title_generated_at": row[7]}
                for row in rows
            ]
        lowered = query.lower()
        return [
            item for item in self.conversations
            if item["owner_id"] == employee.employee_id
            and not item["archived"]
            and (not lowered or lowered in item["title"].lower())
        ]

    def history(self, employee: Employee, conversation_id: str) -> list[dict]:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                rows = connection.execute(
                    """
                    SELECT m.id, m.role, m.content, m.created_at, m.sequence_no,
                           m.completion_status, m.client_message_id
                    FROM messages m
                    JOIN employees e ON e.id = m.owner_employee_id
                    WHERE m.conversation_id = %s AND e.employee_id = %s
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

    def add_message(self, employee: Employee, conversation_id: str, role: str, content: str) -> dict:
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO messages
                        (conversation_id, owner_employee_id, role, content, sequence_no,
                         completion_status)
                    SELECT %s, e.id, %s, %s,
                           COALESCE((SELECT max(sequence_no) + 1
                                     FROM messages WHERE conversation_id = %s), 0),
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
                    "UPDATE conversations SET updated_at = NOW() WHERE id = %s",
                    (conversation_id,),
                )
            return {
                "id": str(row[0]), "conversation_id": conversation_id,
                "owner_id": employee.employee_id, "role": role, "content": content,
                "created_at": row[2], "sequence_no": row[1],
                "completion_status": row[3],
            }
        message = {
            "id": str(uuid4()),
            "conversation_id": conversation_id,
            "owner_id": employee.employee_id,
            "role": role,
            "content": content,
            "created_at": utc_now(),
        }
        self.messages.append(message)
        for c in self.conversations:
            if c["id"] == conversation_id:
                c["updated_at"] = utc_now()
        return message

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
                    WHERE c.id = %s
                      AND c.owner_employee_id = e.id
                      AND e.employee_id = %s
                      AND (c.title_source <> 'manual' OR %s = 'manual')
                    RETURNING c.id, c.title, c.archived, c.created_at, c.updated_at,
                              c.title_status, c.title_source, c.title_generated_at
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
            return conv
        conv["title"] = title_clean
        conv["title_status"] = status
        conv["title_source"] = source
        conv["title_generated_at"] = utc_now()
        conv["updated_at"] = utc_now()
        return conv
