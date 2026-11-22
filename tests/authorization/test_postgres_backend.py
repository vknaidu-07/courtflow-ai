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
        actor = connection.execute("SELECT id FROM employees WHERE employee_id = 'SIM-EMP005'").fetchone()
        assert actor, "Seed the canonical synthetic test court first"
        connection.execute("SELECT set_config('app.employee_id', %s, true)", (str(actor[0]),))
        yield connection
    finally:
        connection.rollback()
        connection.close()


def test_postgres_audit_events_are_append_only(postgres):
    event_id = uuid4()
    postgres.execute("""INSERT INTO audit_events(id, event_type, actor_employee_id)
        VALUES (%s, 'synthetic_immutability_test', NULLIF(current_setting('app.employee_id', true), '')::uuid)""", (event_id,))
    with postgres.transaction():
        with pytest.raises(Exception):
            with postgres.transaction():
                postgres.execute("UPDATE audit_events SET reason = reason WHERE id = %s", (event_id,))
    with postgres.transaction():
        with pytest.raises(Exception):
            with postgres.transaction():
                postgres.execute("DELETE FROM audit_events WHERE id = %s", (event_id,))


def test_postgres_resource_scope_checks_court_clearance_and_expiry(postgres):
    owner = postgres.execute("SELECT id, court_unit, primary_section FROM employees WHERE employee_id = 'SIM-EMP005'").fetchone()
    assert owner

    def allowed(section, court, classification):
        return postgres.execute("SELECT courtflow_resource_allowed(%s, %s, %s, %s, 'owner', 'read', 'file')",
                                (owner[0], section, court, classification)).fetchone()[0]

    assert allowed(owner[2], owner[1], 'INTERNAL')
    assert not allowed(owner[2], 'Different synthetic court', 'INTERNAL')
    assert not allowed(owner[2], owner[1], 'CONFIDENTIAL')
    assert not allowed('Accounts', owner[1], 'INTERNAL')
    admin = postgres.execute("SELECT id FROM employees WHERE employee_id = 'SIM-EMP001'").fetchone()
    postgres.execute("SELECT set_config('app.employee_id', %s, true)", (str(admin[0]),))
    postgres.execute("""INSERT INTO section_assignments(employee_id, section, effective_from, effective_to, is_additional_charge)
        VALUES (%s, 'Accounts', current_date - 1, current_date + 1, true),
               (%s, 'Nazarath', current_date - 3, current_date - 1, true)""", (owner[0], owner[0]))
    postgres.execute("SELECT set_config('app.employee_id', %s, true)", (str(owner[0]),))
    assert allowed('Accounts', owner[1], 'INTERNAL')
    assert not allowed('Nazarath', owner[1], 'INTERNAL')


def test_postgres_audit_columns_are_queryable(postgres):
    event_id, resource_id = uuid4(), uuid4()
    postgres.execute("""INSERT INTO audit_events(id, event_type, actor_employee_id, decision, resource_id, correlation_id)
        VALUES (%s, 'synthetic_denial_test', NULLIF(current_setting('app.employee_id', true), '')::uuid, 'deny', %s, 'synthetic-correlation')""",
        (event_id, resource_id))
    row = postgres.execute(
        """
        SELECT id, decision, resource_id
        FROM audit_events
        WHERE id = %s
        """, (event_id,),
    ).fetchone()
    assert row is not None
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
