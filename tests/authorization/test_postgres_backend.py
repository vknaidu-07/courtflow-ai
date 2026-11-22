import os

import psycopg
import pytest
from uuid import uuid4
from dotenv import dotenv_values


def _database_url() -> str | None:
    values = {**dotenv_values(".env"), **os.environ}
    return values.get("TEST_DATABASE_URL")


@pytest.fixture
def postgres():
    url = _database_url()
    if not url:
        pytest.skip("Dedicated simulation TEST_DATABASE_URL is not configured")
    try:
        connection = psycopg.connect(url, connect_timeout=3)
    except Exception:
        pytest.fail("Dedicated test database is configured but unavailable")
    try:
        marker = connection.execute("SELECT environment FROM environment_marker WHERE id = true").fetchone()
        if marker != ("simulation",):
            pytest.fail("Refusing tests: database is not marked simulation")
        role = connection.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
        if role is None or any(role):
            pytest.fail("TEST_DATABASE_URL must use a non-superuser, non-BYPASSRLS runtime role")
        migration = connection.execute("SELECT 1 FROM schema_migrations WHERE version = '0007_identity_resource_boundaries'").fetchone()
        if migration is None:
            pytest.fail("Stage 1 migration 0007 has not been applied to the simulation database")
        yield connection
    finally:
        connection.rollback()
        connection.close()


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
            postgres.execute(
                "SELECT set_config('app.employee_id', %s, true)",
                (str(employee_uuid),),
            )
            counts[employee_id] = postgres.execute(
                "SELECT count(*) FROM files WHERE id = %s", (file_row[0],)
            ).fetchone()[0]
    # Legacy files become private; section membership alone no longer grants access.
    assert counts == {"SIM-EMP004": 0, "SIM-EMP005": 0, "SIM-EMP006": 0}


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


def test_real_file_policies_require_explicit_sharing(postgres):
    actors = {}
    for employee_id in ["SIM-EMP004", "SIM-EMP005", "SIM-EMP006"]:
        row = postgres.execute("SELECT id, court_unit, primary_section FROM employees WHERE employee_id = %s", (employee_id,)).fetchone()
        assert row, "Seed canonical simulation employees before running Stage 1 RLS tests"
        actors[employee_id] = row
    owner = actors["SIM-EMP005"]

    def act(employee_id):
        postgres.execute("SELECT set_config('app.employee_id', %s, true)", (str(actors[employee_id][0]),))

    file_id = uuid4()
    act("SIM-EMP005")
    postgres.execute("""INSERT INTO files(id, owner_employee_id, section, court_unit,
        storage_backend, storage_path, original_filename, content_type, size_bytes, sha256, synthetic)
        VALUES (%s, %s, %s, %s, 'local', %s, 'synthetic.txt', 'text/plain', 1, %s, true)""",
        (file_id, owner[0], owner[2], owner[1], f"stage1-synthetic-{file_id}", "0" * 64))

    def count():
        return postgres.execute("SELECT count(*) FROM files WHERE id = %s", (file_id,)).fetchone()[0]

    assert count() == 1
    act("SIM-EMP004")
    assert count() == 0
    act("SIM-EMP005")
    postgres.execute("UPDATE files SET access_scope = 'section' WHERE id = %s", (file_id,))
    act("SIM-EMP004")
    assert count() == 1
    act("SIM-EMP006")
    assert count() == 0
    # Fixture always rolls back; no synthetic row is committed.
