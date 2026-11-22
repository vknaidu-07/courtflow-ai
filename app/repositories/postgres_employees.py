from __future__ import annotations

from datetime import date

from app.identity.models import Assignment, Employee, PermissionGrant
from app.repositories.postgres import PostgresDatabase


class PostgresEmployeeRepository:
    def __init__(self, database: PostgresDatabase) -> None:
        self.database = database

    def get(self, employee_id: str) -> Employee | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT employee_id, display_name, designation, court_unit,
                       primary_section, status, classification_ceiling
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
                  AND (NOT is_additional_charge OR effective_to IS NOT NULL)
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
            grants = connection.execute(
                """SELECT p.action, p.resource_type, p.max_classification
                   FROM permission_policies p JOIN role_definitions r ON r.id = p.role_id
                   JOIN employee_roles er ON er.role_id = r.id JOIN employees e ON e.id = er.employee_id
                   WHERE e.employee_id = %s AND p.active AND r.active AND p.conditions = '{}'::jsonb""",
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
            classification_ceiling=row[6],
            permission_grants=[PermissionGrant(*item) for item in grants],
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

    def save(self, employee: Employee, password_hash: str, actor_employee_id: str | None = None,
             update_password: bool = True) -> None:
        with self.database.transaction(actor_employee_id) as connection:
            row = connection.execute(
                """
                INSERT INTO employees
                    (employee_id, display_name, designation, court_unit,
                     primary_section, status, classification_ceiling, synthetic)
                VALUES (%s, %s, %s, %s, %s, %s, %s, true)
                ON CONFLICT (employee_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    designation = EXCLUDED.designation,
                    court_unit = EXCLUDED.court_unit,
                    primary_section = EXCLUDED.primary_section,
                    status = EXCLUDED.status,
                    classification_ceiling = EXCLUDED.classification_ceiling,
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
                    employee.classification_ceiling,
                ),
            ).fetchone()
            if update_password:
                connection.execute(
                    """
                    INSERT INTO employee_credentials
                    (employee_id, password_hash, password_algo)
                VALUES (%s, %s, 'argon2id')
                ON CONFLICT (employee_id) DO UPDATE SET
                    password_hash = EXCLUDED.password_hash,
                    password_changed_at = CASE WHEN employee_credentials.password_hash IS DISTINCT FROM EXCLUDED.password_hash
                        THEN now() ELSE employee_credentials.password_changed_at END
                    """,
                    (row[0], password_hash),
                )
            for role in employee.roles:
                saved = connection.execute(
                    "SELECT id FROM role_definitions WHERE code = %s AND active",
                    (role,),
                ).fetchone()
                if not saved:
                    raise ValueError("Role is unavailable in the database")
                connection.execute("INSERT INTO employee_roles (employee_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (row[0], saved[0]))
            connection.execute("""DELETE FROM employee_roles WHERE employee_id = %s
                               AND role_id NOT IN (SELECT id FROM role_definitions WHERE code = ANY(%s))""",
                               (row[0], employee.roles))
            connection.execute("DELETE FROM section_assignments WHERE employee_id = %s", (row[0],))
            for assignment in employee.assignments:
                connection.execute(
                    """INSERT INTO section_assignments
                       (employee_id, section, effective_from, effective_to, is_additional_charge, source)
                       VALUES (%s, %s, %s, %s, %s, 'identity-admin')""",
                    (row[0], assignment.section, assignment.effective_from or date.min,
                     assignment.effective_to, assignment.additional_charge),
                )
            # Identity changes and revocation commit together, including across workers.
            connection.execute("UPDATE sessions SET revoked_at = now() WHERE employee_id = %s AND revoked_at IS NULL", (row[0],))
