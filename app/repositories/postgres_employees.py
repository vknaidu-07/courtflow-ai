from __future__ import annotations

from datetime import date

from app.identity.models import Assignment, Employee
from app.repositories.postgres import PostgresDatabase


class PostgresEmployeeRepository:
    def __init__(self, database: PostgresDatabase) -> None:
        self.database = database

    def get(self, employee_id: str) -> Employee | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT employee_id, display_name, designation, court_unit,
                       primary_section, status
                FROM employees
                WHERE employee_id = %s
                """,
                (employee_id,),
            ).fetchone()
            if row is None:
                return None
            assignments = connection.execute(
                """
                SELECT section, effective_from, effective_to, is_additional_charge
                FROM section_assignments
                WHERE employee_id = (SELECT id FROM employees WHERE employee_id = %s)
                """,
                (employee_id,),
            ).fetchall()
            roles = connection.execute(
                """
                SELECT r.code
                FROM employee_roles er
                JOIN employees e ON e.id = er.employee_id
                JOIN role_definitions r ON r.id = er.role_id
                WHERE e.employee_id = %s AND r.active
                """,
                (employee_id,),
            ).fetchall()
        return Employee(
            employee_id=row[0],
            display_name=row[1],
            designation=row[2],
            court_unit=row[3],
            primary_section=row[4],
            assignments=[
                Assignment(
                    section=item[0],
                    effective_from=item[1],
                    effective_to=item[2],
                    additional_charge=item[3],
                )
                for item in assignments
            ],
            roles=[item[0] for item in roles],
            status=row[5],
        )

    def get_password_hash(self, employee_id: str) -> str | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT c.password_hash
                FROM employee_credentials c
                JOIN employees e ON e.id = c.employee_id
                WHERE e.employee_id = %s
                """,
                (employee_id,),
            ).fetchone()
        return row[0] if row else None

    def save(self, employee: Employee, password_hash: str) -> None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                INSERT INTO employees
                    (employee_id, display_name, designation, court_unit,
                     primary_section, status, synthetic)
                VALUES (%s, %s, %s, %s, %s, %s, true)
                ON CONFLICT (employee_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    designation = EXCLUDED.designation,
                    court_unit = EXCLUDED.court_unit,
                    primary_section = EXCLUDED.primary_section,
                    status = EXCLUDED.status,
                    updated_at = now()
                RETURNING id
                """,
                (
                    employee.employee_id,
                    employee.display_name,
                    employee.designation,
                    employee.court_unit,
                    employee.primary_section,
                    employee.status,
                ),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO employee_credentials
                    (employee_id, password_hash, password_algo)
                VALUES (%s, %s, 'argon2id')
                ON CONFLICT (employee_id) DO UPDATE SET
                    password_hash = EXCLUDED.password_hash,
                    password_changed_at = now()
                """,
                (row[0], password_hash),
            )
