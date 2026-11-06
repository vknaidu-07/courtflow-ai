import argparse
import getpass
import os
import secrets
import sys

import psycopg
from argon2 import PasswordHasher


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
    create.add_argument("--password")
    disable = subparsers.add_parser("disable")
    disable.add_argument("employee_id")
    enable = subparsers.add_parser("enable")
    enable.add_argument("employee_id")
    reset = subparsers.add_parser("reset-password")
    reset.add_argument("employee_id")
    reset.add_argument("--password")
    revoke = subparsers.add_parser("revoke-sessions")
    revoke.add_argument("employee_id")
    assign = subparsers.add_parser("grant-assignment")
    assign.add_argument("employee_id")
    assign.add_argument("section")
    subparsers.add_parser("list-employees")
    args = parser.parse_args()
    if not args.local_operator:
        raise SystemExit("admin CLI requires --local-operator until authenticated admin commands are available")

    with _connection() as connection, connection.transaction():
        if args.command == "list-employees":
            for row in connection.execute(
                "SELECT employee_id, display_name, status FROM employees ORDER BY employee_id"
            ):
                print(f"{row[0]}: {row[1]} ({row[2]})")
            return
        if args.command == "create-employee":
            password = args.password or getpass.getpass("Password: ")
            employee = connection.execute(
                """
                INSERT INTO employees (employee_id, display_name, primary_section)
                VALUES (%s, %s, %s) RETURNING id
                """,
                (args.employee_id, args.display_name, args.section),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO employee_credentials (employee_id, password_hash, password_algo) VALUES (%s, %s, 'argon2id')",
                (employee, PasswordHasher().hash(password)),
            )
        elif args.command in {"disable", "enable"}:
            status = "disabled" if args.command == "disable" else "active"
            connection.execute(
                "UPDATE employees SET status = %s, disabled_at = CASE WHEN %s = 'disabled' THEN now() END WHERE employee_id = %s",
                (status, status, args.employee_id),
            )
        elif args.command == "reset-password":
            password = args.password or secrets.token_urlsafe(16)
            connection.execute(
                """
                UPDATE employee_credentials c SET password_hash = %s, password_changed_at = now()
                FROM employees e WHERE c.employee_id = e.id AND e.employee_id = %s
                """,
                (PasswordHasher().hash(password), args.employee_id),
            )
            print(f"Generated password for {args.employee_id}: {password}")
        elif args.command == "revoke-sessions":
            connection.execute(
                "UPDATE sessions s SET revoked_at = now() FROM employees e WHERE s.employee_id = e.id AND e.employee_id = %s",
                (args.employee_id,),
            )
        elif args.command == "grant-assignment":
            connection.execute(
                """
                INSERT INTO section_assignments (employee_id, section, effective_from, source)
                SELECT id, %s, current_date, 'admin-cli' FROM employees WHERE employee_id = %s
                """,
                (args.section, args.employee_id),
            )


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
