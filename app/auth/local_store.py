"""Persistent local SQLite employee repository for non-PostgreSQL deployments."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.identity.models import Employee


class SQLiteEmployeeRepository:
    """Stores signed-up local and Google OAuth employee accounts persistently across restarts."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS local_employees (
                employee_id TEXT PRIMARY KEY,
                email TEXT UNIQUE,
                display_name TEXT NOT NULL,
                designation TEXT NOT NULL DEFAULT 'Junior Assistant',
                court_unit TEXT NOT NULL DEFAULT 'Andhra Pradesh District Court',
                primary_section TEXT NOT NULL DEFAULT 'Establishment',
                roles_json TEXT NOT NULL DEFAULT '["junior_assistant"]',
                classification_ceiling TEXT NOT NULL DEFAULT 'INTERNAL',
                status TEXT NOT NULL DEFAULT 'active',
                password_hash TEXT,
                auth_provider TEXT NOT NULL DEFAULT 'local',
                google_sub TEXT UNIQUE,
                created_at TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_employee(row: sqlite3.Row) -> Employee:
        roles = json.loads(row["roles_json"] or '["junior_assistant"]')
        return Employee(
            employee_id=str(row["employee_id"]),
            display_name=str(row["display_name"]),
            designation=str(row["designation"]),
            court_unit=str(row["court_unit"]),
            primary_section=str(row["primary_section"]),
            roles=roles,
            classification_ceiling=str(row["classification_ceiling"]),
            status=str(row["status"]),
        )

    def get(self, employee_id: str) -> Employee | None:
        key = (employee_id or "").strip()
        if not key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM local_employees WHERE lower(employee_id)=lower(?) OR lower(email)=lower(?)",
                (key, key),
            ).fetchone()
            return self._row_to_employee(row) if row else None

    def get_by_email(self, email: str) -> Employee | None:
        em = (email or "").strip().lower()
        if not em:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM local_employees WHERE lower(email)=?", (em,)
            ).fetchone()
            return self._row_to_employee(row) if row else None

    def get_by_google_sub(self, sub: str) -> Employee | None:
        if not sub:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM local_employees WHERE google_sub=?", (sub,)
            ).fetchone()
            return self._row_to_employee(row) if row else None

    def get_password_hash(self, employee_id: str) -> str | None:
        key = (employee_id or "").strip()
        if not key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT password_hash FROM local_employees WHERE lower(employee_id)=lower(?) OR lower(email)=lower(?)",
                (key, key),
            ).fetchone()
            if not row or not row["password_hash"]:
                return None
            return str(row["password_hash"])

    def save(
        self,
        employee: Employee,
        password_hash: str | None = None,
        actor_employee_id: str | None = None,
        update_password: bool = True,
        *,
        email: str | None = None,
        auth_provider: str = "local",
        google_sub: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        em = email.strip().lower() if email else None
        roles_json = json.dumps(list(employee.roles))
        with self._lock:
            existing = self._conn.execute(
                "SELECT employee_id, password_hash, email, google_sub FROM local_employees WHERE employee_id=?",
                (employee.employee_id,),
            ).fetchone()
            if existing:
                pw = password_hash if update_password else existing["password_hash"]
                self._conn.execute(
                    """
                    UPDATE local_employees SET
                        email=COALESCE(?, email),
                        display_name=?, designation=?, court_unit=?,
                        primary_section=?, roles_json=?, classification_ceiling=?,
                        status=?, password_hash=?, google_sub=COALESCE(?, google_sub)
                    WHERE employee_id=?
                    """,
                    (
                        em, employee.display_name, employee.designation,
                        employee.court_unit, employee.primary_section, roles_json,
                        employee.classification_ceiling, employee.status, pw,
                        google_sub, employee.employee_id,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO local_employees (
                        employee_id, email, display_name, designation, court_unit,
                        primary_section, roles_json, classification_ceiling, status,
                        password_hash, auth_provider, google_sub, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        employee.employee_id, em, employee.display_name, employee.designation,
                        employee.court_unit, employee.primary_section, roles_json,
                        employee.classification_ceiling, employee.status, password_hash,
                        auth_provider, google_sub, now,
                    ),
                )
            self._conn.commit()
