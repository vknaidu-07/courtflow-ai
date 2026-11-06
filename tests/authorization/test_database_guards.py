from pathlib import Path


def test_audit_events_are_append_only_for_application_role():
    migration = Path("db/migrations/0002_security_indexes.sql").read_text(encoding="utf-8")
    assert "REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM courtflow_app" in migration
    assert "CREATE TRIGGER audit_events_append_only" in migration
    assert "CREATE TRIGGER audit_events_no_truncate" in migration
    audit_columns = Path("db/migrations/0004_audit_query_columns.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS section" in audit_columns
    assert "audit_events_decision_resource" in audit_columns
