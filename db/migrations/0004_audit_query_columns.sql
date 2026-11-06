ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS section text;

CREATE INDEX IF NOT EXISTS audit_events_decision_resource
    ON audit_events (decision, resource_id);
