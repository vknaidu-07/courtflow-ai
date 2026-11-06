import argparse
import os
import secrets
import sys
from datetime import date, timedelta

from argon2 import PasswordHasher
import psycopg

from app.identity.models import Assignment


EMPLOYEES = [
    ("SIM-EMP001", "R. Suresh Kumar", "Chief Administrative Officer", "Administration", "chief_administrative_officer", []),
    ("SIM-EMP002", "P. Lakshmi", "Senior Superintendent", "Establishment", "senior_superintendent", []),
    ("SIM-EMP003", "M. Ravi Teja", "Superintendent", "Establishment", "superintendent", [Assignment("Accounts", date.today() - timedelta(days=30), date.today() + timedelta(days=30), True)]),
    ("SIM-EMP004", "K. Anitha", "Senior Assistant", "Establishment", "senior_assistant", []),
    ("SIM-EMP005", "V. Prasad", "Junior Assistant", "Establishment", "junior_assistant", [Assignment("Record Room", date.today() - timedelta(days=90), date.today() - timedelta(days=1), True)]),
    ("SIM-EMP006", "S. Madhavi", "Superintendent", "Accounts", "superintendent", []),
    ("SIM-EMP007", "G. Ramesh", "Senior Assistant", "Accounts", "senior_assistant", []),
    ("SIM-EMP008", "T. Naveen", "Superintendent", "Nazarath", "superintendent", []),
    ("SIM-EMP009", "J. Sandhya", "Record Assistant", "Record Room", "record_assistant", []),
    ("SIM-EMP010", "N. Kiran", "Copyist", "Copyist Establishment", "copyist", []),
    ("SIM-EMP011", "(fictional)", "Computer staff", "Computer Section", "computer_staff", []),
    ("SIM-EMP012", "(fictional)", "Junior Assistant", "Establishment", "junior_assistant", [], "disabled"),
]


def seed(reset: bool = False) -> dict[str, str]:
    if os.getenv("APP_ENV") != "simulation":
        raise RuntimeError("seed_simulation.py requires APP_ENV=simulation")
    database_url = os.getenv("MIGRATION_DATABASE_URL")
    if not database_url:
        raise RuntimeError("MIGRATION_DATABASE_URL is required")

    password_hasher = PasswordHasher()
    shared_password = os.getenv("SEED_DEV_PASSWORD")
    credentials: dict[str, str] = {}
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            marker = connection.execute(
                "SELECT environment FROM environment_marker WHERE id = true"
            ).fetchone()
            if not marker or marker[0] != "simulation":
                raise RuntimeError("environment_marker must be simulation")
            if reset:
                connection.execute("DELETE FROM employees WHERE synthetic")
            role_ids: dict[str, str] = {}
            for role in {row[4] for row in EMPLOYEES} | {"SYSTEM_ADMIN"}:
                role_ids[role] = connection.execute(
                    """
                    INSERT INTO role_definitions (code, name)
                    VALUES (%s, %s)
                    ON CONFLICT (code) DO UPDATE SET active = true
                    RETURNING id
                    """,
                    (role, role.replace("_", " ").title()),
                ).fetchone()[0]
            for row in EMPLOYEES:
                employee_id, name, designation, section, role, assignments, *status = row
                account_status = status[0] if status else "active"
                password = shared_password or secrets.token_urlsafe(16)
                credentials[employee_id] = password
                employee_uuid = connection.execute(
                    """
                    INSERT INTO employees
                        (employee_id, display_name, designation, court_unit,
                         primary_section, status, disabled_at, synthetic)
                    VALUES (%s, %s, %s, 'Sri Venkateswara District Court',
                            %s, %s, CASE WHEN %s = 'disabled' THEN now() END, true)
                    ON CONFLICT (employee_id) DO UPDATE SET
                        display_name = EXCLUDED.display_name,
                        designation = EXCLUDED.designation,
                        primary_section = EXCLUDED.primary_section,
                        status = EXCLUDED.status,
                        disabled_at = EXCLUDED.disabled_at,
                        synthetic = true,
                        updated_at = now()
                    RETURNING id
                    """,
                    (employee_id, name, designation, section, account_status, account_status),
                ).fetchone()[0]
                connection.execute(
                    """
                    INSERT INTO employee_credentials
                        (employee_id, password_hash, password_algo, password_changed_at)
                    VALUES (%s, %s, 'argon2id', now())
                    ON CONFLICT (employee_id) DO UPDATE SET
                        password_hash = EXCLUDED.password_hash,
                        password_changed_at = now()
                    """,
                    (employee_uuid, password_hasher.hash(password)),
                )
                connection.execute(
                    "DELETE FROM employee_roles WHERE employee_id = %s",
                    (employee_uuid,),
                )
                connection.execute(
                    "INSERT INTO employee_roles (employee_id, role_id) VALUES (%s, %s)",
                    (employee_uuid, role_ids[role]),
                )
                connection.execute(
                    "DELETE FROM section_assignments WHERE employee_id = %s",
                    (employee_uuid,),
                )
                for assignment in assignments:
                    connection.execute(
                        """
                        INSERT INTO section_assignments
                            (employee_id, section, is_additional_charge,
                             effective_from, effective_to, source)
                        VALUES (%s, %s, %s, %s, %s, 'simulation-seed')
                        """,
                        (
                            employee_uuid, assignment.section, assignment.additional_charge,
                            assignment.effective_from, assignment.effective_to,
                        ),
                    )
    print("Seeded simulation accounts. Passwords are shown once; store them securely.")
    for employee_id, password in credentials.items():
        print(f"{employee_id}: {password}")
    return credentials


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    try:
        seed(args.reset)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
