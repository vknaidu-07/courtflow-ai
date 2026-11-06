"""Seed the synthetic V0.1 Digital Test District Court."""

from __future__ import annotations

import os
import secrets
from datetime import date, timedelta
from pathlib import Path

import psycopg
from argon2 import PasswordHasher


COURT = "Sri Venkateswara District Court"
MARKER = "SYNTHETIC — NOT AN OFFICIAL COURT RECORD"
STORAGE_ROOT = Path("storage")

EMPLOYEES = [
    ("SIM-EMP001", "R. Suresh Kumar", "Chief Administrative Officer", "Administration", "chief_administrative_officer", "active"),
    ("SIM-EMP002", "P. Lakshmi", "Senior Superintendent", "Establishment", "senior_superintendent", "active"),
    ("SIM-EMP003", "M. Ravi Teja", "Superintendent", "Establishment", "superintendent", "active"),
    ("SIM-EMP004", "K. Anitha", "Senior Assistant", "Establishment", "senior_assistant", "active"),
    ("SIM-EMP005", "V. Prasad", "Junior Assistant", "Establishment", "junior_assistant", "active"),
    ("SIM-EMP006", "S. Madhavi", "Superintendent", "Accounts", "superintendent", "active"),
    ("SIM-EMP007", "G. Ramesh", "Senior Assistant", "Accounts", "senior_assistant", "active"),
    ("SIM-EMP008", "T. Naveen", "Superintendent", "Nazarath", "superintendent", "active"),
    ("SIM-EMP009", "J. Sandhya", "Record Assistant", "Record Room", "record_assistant", "active"),
    ("SIM-EMP010", "N. Kiran", "Copyist staff", "Copyist Establishment", "copyist", "suspended"),
]

SECTIONS = [
    ("Administration", "SIM-EMP001"),
    ("Establishment", "SIM-EMP002"),
    ("Accounts", "SIM-EMP006"),
    ("Nazarath", "SIM-EMP008"),
    ("Record Room", "SIM-EMP009"),
    ("Copyist Establishment", "SIM-EMP010"),
]


def _passwords() -> tuple[str, bool]:
    password = os.getenv("SEED_DEV_PASSWORD")
    return (password or secrets.token_urlsafe(16), password is not None)


def seed() -> dict[str, str]:
    app_env = os.getenv("APP_ENV")
    if app_env == "production":
        raise RuntimeError("seed_test_court.py refuses APP_ENV=production")
    if app_env not in {"simulation", "development"}:
        raise RuntimeError("seed_test_court.py requires APP_ENV=simulation or development")
    database_url = os.getenv("MIGRATION_DATABASE_URL")
    if not database_url:
        raise RuntimeError("MIGRATION_DATABASE_URL is required")

    password, shared = _passwords()
    passwords = {employee[0]: password for employee in EMPLOYEES}
    hasher = PasswordHasher()
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            marker = connection.execute(
                "SELECT environment FROM environment_marker WHERE id = true"
            ).fetchone()
            if not marker or marker[0] == "production":
                raise RuntimeError("database environment marker is production or missing")
            role_ids: dict[str, str] = {}
            for employee in EMPLOYEES:
                role = employee[4]
                role_ids[role] = connection.execute(
                    """
                    INSERT INTO role_definitions (code, name)
                    VALUES (%s, %s)
                    ON CONFLICT (code) DO UPDATE SET active = true
                    RETURNING id
                    """,
                    (role, role.replace("_", " ").title()),
                ).fetchone()[0]

            employee_ids: dict[str, str] = {}
            for employee_id, name, designation, section, role, status in EMPLOYEES:
                employee_uuid = connection.execute(
                    """
                    INSERT INTO employees
                        (employee_id, display_name, designation, court_unit,
                         primary_section, status, disabled_at, synthetic)
                    VALUES (%s, %s, %s, %s, %s, %s,
                            CASE WHEN %s <> 'active' THEN now() END, true)
                    ON CONFLICT (employee_id) DO UPDATE SET
                        display_name = EXCLUDED.display_name,
                        designation = EXCLUDED.designation,
                        court_unit = EXCLUDED.court_unit,
                        primary_section = EXCLUDED.primary_section,
                        status = EXCLUDED.status,
                        disabled_at = EXCLUDED.disabled_at,
                        synthetic = true,
                        updated_at = now()
                    RETURNING id
                    """,
                    (employee_id, name, designation, COURT, section, status, status),
                ).fetchone()[0]
                employee_ids[employee_id] = str(employee_uuid)
                connection.execute(
                    """
                    INSERT INTO employee_credentials
                        (employee_id, password_hash, password_algo, password_changed_at)
                    VALUES (%s, %s, 'argon2id', now())
                    ON CONFLICT (employee_id) DO UPDATE SET
                        password_hash = EXCLUDED.password_hash,
                        password_changed_at = now()
                    """,
                    (employee_uuid, hasher.hash(passwords[employee_id])),
                )
                connection.execute("DELETE FROM employee_roles WHERE employee_id = %s", (employee_uuid,))
                connection.execute(
                    "INSERT INTO employee_roles (employee_id, role_id) VALUES (%s, %s)",
                    (employee_uuid, role_ids[role]),
                )
                connection.execute("DELETE FROM section_assignments WHERE employee_id = %s", (employee_uuid,))

            today = date.today()
            connection.execute(
                """
                INSERT INTO section_assignments
                    (employee_id, section, is_additional_charge,
                     effective_from, effective_to, source)
                VALUES (%s, 'Establishment', true, %s, %s, 'v01-test-seed')
                """,
                (employee_ids["SIM-EMP007"], today - timedelta(days=90), today - timedelta(days=1)),
            )
            connection.execute(
                """
                INSERT INTO section_assignments
                    (employee_id, section, is_additional_charge,
                     effective_from, effective_to, source)
                VALUES (%s, 'Accounts', true, %s, %s, 'v01-test-seed')
                """,
                (employee_ids["SIM-EMP004"], today - timedelta(days=1), today + timedelta(days=30)),
            )

            connection.execute(
                """
                DELETE FROM files
                WHERE synthetic AND storage_backend = 'local'
                  AND storage_path LIKE 'v01-%'
                """
            )
            for section, owner_id in SECTIONS:
                for index in (1, 2):
                    restricted = section == "Establishment" and index == 2
                    storage_name = f"v01-{owner_id.lower()}-{index}.txt"
                    content = (
                        f"{MARKER}\n"
                        f"Court: {COURT}\n"
                        f"Section: {section}\n"
                        f"Synthetic test document {index}.\n"
                    ).encode("utf-8")
                    (STORAGE_ROOT / storage_name).write_bytes(content)
                    connection.execute(
                        """
                        INSERT INTO files
                            (owner_employee_id, section, storage_backend, storage_path,
                             original_filename, content_type, size_bytes, sha256,
                             classification, synthetic)
                        VALUES (%s, %s, 'local', %s, %s, 'text/plain', %s,
                                encode(digest(%s, 'sha256'), 'hex'), %s, true)
                        """,
                        (
                            employee_ids[owner_id],
                            section,
                            storage_name,
                            f"v01-{section.lower().replace(' ', '-')}-{index}.txt",
                            len(content),
                            content,
                            "RESTRICTED" if restricted else "INTERNAL",
                        ),
                    )

    if not shared:
        print("Generated passwords are shown once; store them securely.")
        for employee_id, employee_password in passwords.items():
            print(f"{employee_id}: {employee_password}")
    return passwords


if __name__ == "__main__":
    seed()
