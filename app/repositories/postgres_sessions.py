from __future__ import annotations

from datetime import datetime
from typing import Any

from app.repositories.postgres import PostgresDatabase


class PostgresSessionRepository:
    def __init__(self, database: PostgresDatabase) -> None:
        self.database = database

    def create(self, employee_id: str, token_hash: str, created_at: datetime, expires_at: datetime) -> None:
        with self.database.transaction(employee_id) as connection:
            connection.execute(
                """
                INSERT INTO sessions (employee_id, token_hash, created_at, last_seen_at, expires_at)
                SELECT id, %s, %s, %s, %s FROM employees WHERE employee_id = %s
                """,
                (token_hash, created_at, created_at, expires_at, employee_id),
            )

    def get(self, token_hash: str) -> dict[str, Any] | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT e.employee_id, s.created_at, s.last_seen_at,
                       s.expires_at, s.revoked_at
                FROM sessions s
                JOIN employees e ON e.id = s.employee_id
                WHERE s.token_hash = %s
                """,
                (token_hash,),
            ).fetchone()
        if row is None:
            return None
        return {
            "employee_id": row[0],
            "created_at": row[1],
            "last_seen_at": row[2],
            "expires_at": row[3],
            "revoked_at": row[4],
        }

    def touch(self, token_hash: str, last_seen_at: datetime) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE sessions SET last_seen_at = %s WHERE token_hash = %s AND revoked_at IS NULL",
                (last_seen_at, token_hash),
            )

    def revoke(self, token_hash: str, revoked_at: datetime) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE sessions SET revoked_at = %s WHERE token_hash = %s",
                (revoked_at, token_hash),
            )

    def revoke_employee(self, employee_id: str, revoked_at: datetime) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """UPDATE sessions s SET revoked_at = %s FROM employees e
                   WHERE s.employee_id = e.id AND e.employee_id = %s AND s.revoked_at IS NULL""",
                (revoked_at, employee_id),
            )
