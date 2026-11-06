CREATE INDEX section_assignments_lookup
    ON section_assignments (employee_id, section, effective_from, effective_to);
CREATE INDEX sessions_employee_state
    ON sessions (employee_id, revoked_at, expires_at);
CREATE INDEX conversations_owner_state
    ON conversations (owner_employee_id, archived, updated_at);
CREATE INDEX messages_conversation_sequence
    ON messages (conversation_id, sequence_no);
CREATE INDEX files_owner_section_created
    ON files (owner_employee_id, section, created_at);
CREATE INDEX audit_events_timeline
    ON audit_events (created_at, event_type, actor_employee_id);
CREATE INDEX file_extractions_file_created
    ON file_extractions (file_id, created_at);

CREATE OR REPLACE FUNCTION classification_rank(value text)
RETURNS integer
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE value
        WHEN 'INTERNAL' THEN 1
        WHEN 'RESTRICTED' THEN 2
        WHEN 'CONFIDENTIAL' THEN 3
        ELSE 0
    END
$$;

CREATE OR REPLACE FUNCTION prevent_audit_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$;

CREATE TRIGGER audit_events_append_only
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();
CREATE TRIGGER audit_events_no_truncate
BEFORE TRUNCATE ON audit_events
FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_mutation();

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'courtflow_app') THEN
        CREATE ROLE courtflow_app LOGIN NOSUPERUSER NOBYPASSRLS;
    END IF;
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated, PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated, PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated, PUBLIC;
GRANT USAGE ON SCHEMA public TO courtflow_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO courtflow_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO courtflow_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM courtflow_app;
GRANT INSERT, SELECT ON audit_events TO courtflow_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;

DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'schema_migrations', 'environment_marker', 'employees',
        'employee_credentials', 'role_definitions', 'employee_roles',
        'permission_policies', 'section_assignments', 'sessions',
        'login_attempts', 'audit_events', 'conversations', 'messages',
        'files', 'file_extractions'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    END LOOP;
END
$$;

CREATE POLICY employees_runtime ON employees
    FOR ALL TO courtflow_app
    USING (true)
    WITH CHECK (true);
CREATE POLICY credentials_runtime ON employee_credentials
    FOR ALL TO courtflow_app
    USING (true)
    WITH CHECK (true);
CREATE POLICY roles_runtime ON role_definitions FOR SELECT TO courtflow_app USING (true);
CREATE POLICY employee_roles_runtime ON employee_roles FOR SELECT TO courtflow_app
    USING (true);
CREATE POLICY policies_runtime ON permission_policies FOR SELECT TO courtflow_app USING (true);
CREATE POLICY assignments_runtime ON section_assignments FOR SELECT TO courtflow_app
    USING (true);
CREATE POLICY sessions_runtime ON sessions FOR ALL TO courtflow_app
    USING (true)
    WITH CHECK (true);
CREATE POLICY login_attempts_runtime ON login_attempts FOR ALL TO courtflow_app USING (true) WITH CHECK (true);
CREATE POLICY conversations_owner ON conversations FOR ALL TO courtflow_app
    USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid)
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
CREATE POLICY messages_owner ON messages FOR ALL TO courtflow_app
    USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid)
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
CREATE POLICY files_owner ON files FOR ALL TO courtflow_app
    USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid)
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
CREATE POLICY extractions_owner ON file_extractions FOR ALL TO courtflow_app
    USING (EXISTS (
        SELECT 1 FROM files
        WHERE files.id = file_extractions.file_id
        AND files.owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
    ))
    WITH CHECK (EXISTS (
        SELECT 1 FROM files
        WHERE files.id = file_extractions.file_id
        AND files.owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
    ));
CREATE POLICY audit_insert_runtime ON audit_events FOR INSERT TO courtflow_app
    WITH CHECK (actor_employee_id IS NULL OR actor_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
CREATE POLICY audit_select_runtime ON audit_events FOR SELECT TO courtflow_app
    USING (actor_employee_id IS NULL OR actor_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
CREATE POLICY marker_runtime ON environment_marker FOR SELECT TO courtflow_app USING (true);
CREATE POLICY migrations_runtime ON schema_migrations FOR SELECT TO courtflow_app USING (true);
