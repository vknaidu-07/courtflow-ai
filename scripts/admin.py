import argparse
import getpass
import os
import secrets
import sys
from datetime import date

import psycopg
from argon2 import PasswordHasher
from app.authorization.policies import ROLE_ACTIONS


def require_simulation(connection):
    if os.getenv("APP_ENV") != "simulation":
        raise RuntimeError("Local operator CLI is restricted to APP_ENV=simulation")
    marker = connection.execute("SELECT environment FROM environment_marker WHERE id = true").fetchone()
    if marker != ("simulation",):
        raise RuntimeError("Local operator CLI requires a simulation database marker")


def _connection():
    url = os.getenv("MIGRATION_DATABASE_URL")
    if not url:
        raise RuntimeError("MIGRATION_DATABASE_URL is required")
    return psycopg.connect(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="CourtFlow local simulation administration")
    parser.add_argument("--local-operator", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create-employee")
    create.add_argument("employee_id")
    create.add_argument("display_name")
    create.add_argument("section")
    create.add_argument("--court", required=True)
    create.add_argument("--designation", required=True)
    create.add_argument("--role", choices=sorted(ROLE_ACTIONS), required=True)
    disable = subparsers.add_parser("disable")
    disable.add_argument("employee_id")
    enable = subparsers.add_parser("enable")
    enable.add_argument("employee_id")
    reset = subparsers.add_parser("reset-password")
    reset.add_argument("employee_id")
    revoke = subparsers.add_parser("revoke-sessions")
    revoke.add_argument("employee_id")
    assign = subparsers.add_parser("grant-assignment")
    assign.add_argument("employee_id")
    assign.add_argument("section")
    assign.add_argument("--effective-from", type=date.fromisoformat, default=date.today())
    assign.add_argument("--effective-to", type=date.fromisoformat)
    assign.add_argument("--additional-charge", action="store_true")
    subparsers.add_parser("list-employees")
    args = parser.parse_args()
    if not args.local_operator:
        raise SystemExit("admin CLI requires --local-operator until authenticated admin commands are available")

    with _connection() as connection, connection.transaction():
        require_simulation(connection)
        if args.command != "create-employee" and args.command != "list-employees":
            target = connection.execute("SELECT synthetic FROM employees WHERE employee_id = %s", (args.employee_id,)).fetchone()
            if target != (True,):
                raise RuntimeError("Local operator commands require an existing synthetic employee")
        if args.command == "list-employees":
            for row in connection.execute(
                "SELECT employee_id, display_name, status FROM employees ORDER BY employee_id"
            ):
                print(f"{row[0]}: {row[1]} ({row[2]})")
            return
        if args.command == "create-employee":
            password = getpass.getpass("Password: ")
            if len(password) < 12:
                raise RuntimeError("Use at least 12 characters")
            employee = connection.execute(
                """
                INSERT INTO employees (employee_id, display_name, primary_section, court_unit, designation, synthetic)
                VALUES (%s, %s, %s, %s, %s, true) RETURNING id
                """,
                (args.employee_id, args.display_name, args.section, args.court, args.designation),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO employee_credentials (employee_id, password_hash, password_algo) VALUES (%s, %s, 'argon2id')",
                (employee, PasswordHasher().hash(password)),
            )
            role = connection.execute("SELECT id FROM role_definitions WHERE code = %s AND active", (args.role,)).fetchone()
            if not role:
                raise RuntimeError("Requested role is unavailable")
            connection.execute("INSERT INTO employee_roles(employee_id, role_id) VALUES (%s, %s)", (employee, role[0]))
        elif args.command in {"disable", "enable"}:
            status = "disabled" if args.command == "disable" else "active"
            connection.execute(
                "UPDATE employees SET status = %s, disabled_at = CASE WHEN %s = 'disabled' THEN now() END WHERE employee_id = %s",
                (status, status, args.employee_id),
            )
        elif args.command == "reset-password":
            entered_password = getpass.getpass("New password (blank to generate): ")
            password = entered_password or secrets.token_urlsafe(20)
            if len(password) < 12:
                raise RuntimeError("Use at least 12 characters")
            connection.execute(
                """
                UPDATE employee_credentials c SET password_hash = %s, password_changed_at = now()
                FROM employees e WHERE c.employee_id = e.id AND e.employee_id = %s
                """,
                (PasswordHasher().hash(password), args.employee_id),
            )
            if not entered_password:
                print(f"Generated password for {args.employee_id}: {password}")
        elif args.command == "revoke-sessions":
            connection.execute(
                "UPDATE sessions s SET revoked_at = now() FROM employees e WHERE s.employee_id = e.id AND e.employee_id = %s",
                (args.employee_id,),
            )
        elif args.command == "grant-assignment":
            if args.effective_to and args.effective_to < args.effective_from:
                raise RuntimeError("Assignment end precedes start")
            if args.additional_charge and args.effective_to is None:
                raise RuntimeError("Additional charge requires --effective-to")
            connection.execute(
                """
                INSERT INTO section_assignments (employee_id, section, effective_from, effective_to, is_additional_charge, source)
                SELECT id, %s, %s, %s, %s, 'admin-cli' FROM employees WHERE employee_id = %s
                """,
                (args.section, args.effective_from, args.effective_to, args.additional_charge, args.employee_id),
            )
        connection.execute("""UPDATE sessions s SET revoked_at = now() FROM employees e
                           WHERE s.employee_id = e.id AND e.employee_id = %s AND s.revoked_at IS NULL""", (args.employee_id,))
        connection.execute("""INSERT INTO audit_events(event_type, action, decision, reason, details)
                           VALUES ('local_operator_identity_change', 'administer', 'allow', 'simulation operator', %s::jsonb)""",
                           ('{"command":"' + args.command + '"}',))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
