import os

import psycopg
import pytest
from dotenv import dotenv_values


def _database_url() -> str | None:
    values = {**dotenv_values(".env"), **os.environ}
    return values.get("DATABASE_URL")


@pytest.fixture
def postgres():
    url = _database_url()
    if not url:
        pytest.skip("PostgreSQL backend unavailable: DATABASE_URL is not configured")
    try:
        connection = psycopg.connect(url, connect_timeout=3)
    except Exception as error:
        pytest.skip(
            "PostgreSQL backend unavailable: "
            f"{type(error).__name__}: {str(error).splitlines()[0][:160]}"
        )
    with connection:
        yield connection


def test_postgres_audit_events_are_append_only(postgres):
    row = postgres.execute("SELECT id FROM audit_events LIMIT 1").fetchone()
    if row is None:
        pytest.skip("PostgreSQL backend has no audit event row to exercise")
    with postgres.transaction():
        with pytest.raises(Exception):
            with postgres.transaction():
                postgres.execute("UPDATE audit_events SET reason = reason WHERE id = %s", (row[0],))
    with postgres.transaction():
        with pytest.raises(Exception):
            with postgres.transaction():
                postgres.execute("DELETE FROM audit_events WHERE id = %s", (row[0],))


def test_postgres_file_rls_is_section_scoped(postgres):
    employees = {}
    for employee_id in ("SIM-EMP004", "SIM-EMP005", "SIM-EMP006"):
        row = postgres.execute(
            "SELECT id FROM employees WHERE employee_id = %s", (employee_id,)
        ).fetchone()
        if row is None:
            pytest.skip(f"PostgreSQL backend is not seeded with {employee_id}")
        employees[employee_id] = row[0]
    file_row = postgres.execute(
        """
        SELECT id FROM files
        WHERE storage_path = 'v01-sim-emp002-2.txt'
        """
    ).fetchone()
    if file_row is None:
        pytest.skip("PostgreSQL backend is not seeded with the restricted Establishment file")

    counts = {}
    for employee_id, employee_uuid in employees.items():
        with postgres.transaction():
            try:
                postgres.execute("SET ROLE courtflow_app")
            except Exception:
                pass
            postgres.execute(
                "SELECT set_config('app.employee_id', %s, true)",
                (str(employee_uuid),),
            )
            counts[employee_id] = postgres.execute(
                "SELECT count(*) FROM files WHERE id = %s", (file_row[0],)
            ).fetchone()[0]
    assert counts == {"SIM-EMP004": 1, "SIM-EMP005": 1, "SIM-EMP006": 0}


def test_postgres_audit_columns_are_queryable(postgres):
    row = postgres.execute(
        """
        SELECT id, decision, resource_id
        FROM audit_events
        WHERE decision = 'deny' AND resource_id IS NOT NULL
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        pytest.skip("PostgreSQL backend has no denied resource audit row")
    assert row[1] == "deny"
    assert row[2] is not None
