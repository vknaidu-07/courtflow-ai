-- Stage 1. Apply only to an identified simulation DB first, using scripts/migrate.py.
-- Existing legacy records become private by default. Explicit section sharing is opt-in.
ALTER TABLE files ADD COLUMN court_unit text;
ALTER TABLE files ADD COLUMN access_scope text NOT NULL DEFAULT 'owner'
    CHECK (access_scope IN ('owner', 'section'));
ALTER TABLE cases ADD COLUMN court_unit text;
ALTER TABLE cases ADD COLUMN classification text NOT NULL DEFAULT 'INTERNAL'
    CHECK (classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL'));
ALTER TABLE conversations ADD COLUMN court_unit text;
ALTER TABLE conversations ADD COLUMN section text NOT NULL DEFAULT '';
ALTER TABLE section_assignments ADD CONSTRAINT additional_charge_requires_expiry
    CHECK (NOT is_additional_charge OR effective_to IS NOT NULL) NOT VALID;

UPDATE files f SET court_unit = NULLIF(e.court_unit, '') FROM employees e WHERE e.id = f.owner_employee_id;
UPDATE cases c SET court_unit = NULLIF(e.court_unit, '') FROM employees e WHERE e.id = c.owner_employee_id;
UPDATE conversations c SET court_unit = NULLIF(e.court_unit, ''),
    section = COALESCE((SELECT cs.section FROM cases cs WHERE cs.id = c.case_id), e.primary_section)
    FROM employees e WHERE e.id = c.owner_employee_id;

-- Fresh databases have not run the synthetic employee seed yet. Bootstrap all
-- reviewed role definitions before inserting their permission policies.
INSERT INTO role_definitions(code, name)
SELECT code, initcap(replace(code, '_', ' ')) FROM (VALUES
    ('system_administrator'), ('chief_administrative_officer'),
    ('senior_superintendent'), ('superintendent'), ('senior_assistant'),
    ('junior_assistant'), ('record_assistant'), ('copyist'), ('computer_staff')
) defaults(code)
ON CONFLICT (code) DO NOTHING;

-- Default capabilities match the reviewed Python role matrix. Existing configured
-- policies (including inactive ones) are preserved rather than overwritten.
INSERT INTO permission_policies(role_id, action, resource_type, max_classification)
SELECT r.id, a.action, '*', 'CONFIDENTIAL'
FROM (VALUES
    ('system_administrator', ARRAY['read','administer']),
    ('chief_administrative_officer', ARRAY['read','analyse','draft','review','administer']),
    ('senior_superintendent', ARRAY['read','analyse','draft','review']),
    ('superintendent', ARRAY['read','analyse','draft','review']),
    ('senior_assistant', ARRAY['read','analyse','draft']),
    ('junior_assistant', ARRAY['read','analyse','draft']),
    ('record_assistant', ARRAY['read','analyse','draft']),
    ('copyist', ARRAY['read','draft']),
    ('computer_staff', ARRAY['read','analyse','draft'])
) defaults(code, actions)
JOIN role_definitions r ON r.code = defaults.code
CROSS JOIN LATERAL unnest(defaults.actions) a(action)
WHERE NOT EXISTS (SELECT 1 FROM permission_policies p WHERE p.role_id = r.id
    AND p.action = a.action AND p.resource_type = '*');

CREATE FUNCTION courtflow_resource_allowed(owner_id uuid, resource_section text,
    resource_court text, resource_class text, access_scope text, requested_action text,
    resource_kind text)
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public AS $$
SELECT EXISTS (
    SELECT 1 FROM employees e
    WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid
      AND e.status = 'active' AND e.court_unit <> '' AND e.court_unit = resource_court
      AND classification_rank(resource_class) > 0
      AND classification_rank(e.classification_ceiling) >= classification_rank(resource_class)
      AND (owner_id = e.id OR (access_scope = 'section' AND requested_action IN ('read','analyse','draft')))
      AND (resource_section = e.primary_section OR EXISTS (
          SELECT 1 FROM section_assignments sa WHERE sa.employee_id = e.id
          AND sa.section = resource_section AND sa.effective_from <= current_date
          AND (NOT sa.is_additional_charge OR sa.effective_to IS NOT NULL)
          AND (sa.effective_to IS NULL OR sa.effective_to >= current_date)))
      AND EXISTS (SELECT 1 FROM employee_roles er JOIN role_definitions r ON r.id = er.role_id
          JOIN permission_policies p ON p.role_id = r.id WHERE er.employee_id = e.id
          AND r.active AND p.active AND p.conditions = '{}'::jsonb AND p.action = requested_action
          AND p.resource_type IN ('*', resource_kind)
          AND classification_rank(p.max_classification) >= classification_rank(resource_class))
);
$$;

CREATE FUNCTION courtflow_can_administer(target_court text)
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public AS $$
SELECT EXISTS (SELECT 1 FROM employees e JOIN employee_roles er ON er.employee_id = e.id
    JOIN role_definitions r ON r.id = er.role_id JOIN permission_policies p ON p.role_id = r.id
    WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid
      AND e.status = 'active' AND e.court_unit <> '' AND e.court_unit = target_court
      AND r.active AND p.active AND p.conditions = '{}'::jsonb AND p.action = 'administer' AND p.resource_type IN ('*', 'employee'));
$$;

-- Avoid a recursive employees write-policy lookup: SELECT policies stay separate
-- from administrator-only INSERT/UPDATE policies.
DROP POLICY employees_runtime ON employees;
CREATE POLICY employees_lookup ON employees FOR SELECT TO courtflow_app USING (true);
CREATE POLICY employees_admin_insert ON employees FOR INSERT TO courtflow_app
    WITH CHECK (courtflow_can_administer(court_unit) AND classification_rank(classification_ceiling) <=
        (SELECT classification_rank(e.classification_ceiling) FROM employees e
         WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid));
CREATE POLICY employees_admin_update ON employees FOR UPDATE TO courtflow_app
    USING (courtflow_can_administer(court_unit))
    WITH CHECK (courtflow_can_administer(court_unit) AND classification_rank(classification_ceiling) <=
        (SELECT classification_rank(e.classification_ceiling) FROM employees e
         WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid));

DROP POLICY credentials_runtime ON employee_credentials;
CREATE POLICY credentials_lookup ON employee_credentials FOR SELECT TO courtflow_app USING (true);
CREATE POLICY credentials_admin_insert ON employee_credentials FOR INSERT TO courtflow_app
    WITH CHECK (EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_credentials.employee_id AND courtflow_can_administer(e.court_unit)));
CREATE POLICY credentials_admin_update ON employee_credentials FOR UPDATE TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_credentials.employee_id AND courtflow_can_administer(e.court_unit)))
    WITH CHECK (EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_credentials.employee_id AND courtflow_can_administer(e.court_unit)));

CREATE POLICY employee_roles_admin_insert ON employee_roles FOR INSERT TO courtflow_app
    WITH CHECK (EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_roles.employee_id AND courtflow_can_administer(e.court_unit))
        AND (role_id <> (SELECT id FROM role_definitions WHERE code = 'system_administrator') OR EXISTS (
            SELECT 1 FROM employee_roles actor_role JOIN role_definitions r ON r.id = actor_role.role_id
            WHERE actor_role.employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid AND r.code = 'system_administrator' AND r.active)));
CREATE POLICY employee_roles_admin_delete ON employee_roles FOR DELETE TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_roles.employee_id AND courtflow_can_administer(e.court_unit)));
CREATE POLICY assignments_admin_insert ON section_assignments FOR INSERT TO courtflow_app
    WITH CHECK (EXISTS (SELECT 1 FROM employees e WHERE e.id = section_assignments.employee_id AND courtflow_can_administer(e.court_unit)));
CREATE POLICY assignments_admin_delete ON section_assignments FOR DELETE TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = section_assignments.employee_id AND courtflow_can_administer(e.court_unit)));
GRANT DELETE ON employee_roles, section_assignments TO courtflow_app;

DROP POLICY files_owner ON files;
DROP POLICY files_section_read ON files;
CREATE POLICY files_read_scoped ON files FOR SELECT TO courtflow_app
    USING (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, access_scope, 'read', 'file'));
CREATE POLICY files_insert_scoped ON files FOR INSERT TO courtflow_app
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        AND access_scope = 'owner'
        AND courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, access_scope, 'draft', 'file'));
CREATE POLICY files_update_scoped ON files FOR UPDATE TO courtflow_app
    USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        AND courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, access_scope, 'draft', 'file'))
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        AND courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, access_scope, 'draft', 'file'));

DROP POLICY extractions_owner ON file_extractions;
CREATE POLICY extractions_scoped_read ON file_extractions FOR SELECT TO courtflow_app
    USING (EXISTS (SELECT 1 FROM files f WHERE f.id = file_extractions.file_id));
CREATE POLICY extractions_scoped_insert ON file_extractions FOR INSERT TO courtflow_app
    WITH CHECK (EXISTS (SELECT 1 FROM files f WHERE f.id = file_extractions.file_id
        AND f.owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid));

DROP POLICY cases_owner ON cases;
CREATE POLICY cases_read_scoped ON cases FOR SELECT TO courtflow_app
    USING (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'read', 'case'));
CREATE POLICY cases_insert_scoped ON cases FOR INSERT TO courtflow_app
    WITH CHECK (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'draft', 'case'));
CREATE POLICY cases_update_scoped ON cases FOR UPDATE TO courtflow_app
    USING (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'draft', 'case'))
    WITH CHECK (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'draft', 'case'));
CREATE POLICY cases_delete_scoped ON cases FOR DELETE TO courtflow_app
    USING (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'draft', 'case'));
DROP POLICY conversations_owner ON conversations;
CREATE POLICY conversations_scoped ON conversations FOR ALL TO courtflow_app
    USING (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'read', 'conversation'))
    WITH CHECK (courtflow_resource_allowed(owner_employee_id, section, court_unit, classification, 'owner', 'draft', 'conversation'));
DROP POLICY messages_owner ON messages;
CREATE POLICY messages_scoped ON messages FOR ALL TO courtflow_app
    USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        AND EXISTS (SELECT 1 FROM conversations c WHERE c.id = messages.conversation_id))
    WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        AND EXISTS (SELECT 1 FROM conversations c WHERE c.id = messages.conversation_id
            AND c.owner_employee_id = messages.owner_employee_id
            AND courtflow_resource_allowed(c.owner_employee_id, c.section, c.court_unit, c.classification, 'owner', 'draft', 'conversation')));

-- A file/conversation cannot be attached to a different owner's, court's or
-- section's case, even through a direct database write by the runtime role.
CREATE FUNCTION courtflow_check_case_link() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE cs cases%ROWTYPE;
BEGIN
    IF NEW.case_id IS NOT NULL THEN
        SELECT * INTO cs FROM cases WHERE id = NEW.case_id AND NOT is_deleted;
        IF NOT FOUND OR cs.owner_employee_id <> NEW.owner_employee_id OR cs.court_unit IS DISTINCT FROM NEW.court_unit THEN
            RAISE EXCEPTION 'Case scope denied' USING ERRCODE = '42501';
        END IF;
        IF TG_TABLE_NAME = 'conversations' THEN NEW.section := cs.section;
        ELSIF NEW.section <> cs.section THEN
            RAISE EXCEPTION 'Case section denied' USING ERRCODE = '42501';
        END IF;
    ELSIF TG_TABLE_NAME = 'conversations' THEN
        SELECT primary_section INTO NEW.section FROM employees WHERE id = NEW.owner_employee_id;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER files_case_scope BEFORE INSERT OR UPDATE ON files
    FOR EACH ROW EXECUTE FUNCTION courtflow_check_case_link();
CREATE TRIGGER conversations_case_scope BEFORE INSERT OR UPDATE OF case_id, owner_employee_id, court_unit ON conversations
    FOR EACH ROW EXECUTE FUNCTION courtflow_check_case_link();

REVOKE ALL ON FUNCTION courtflow_resource_allowed(uuid,text,text,text,text,text,text),
    courtflow_can_administer(text), courtflow_check_case_link() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION classification_rank(text),
    courtflow_resource_allowed(uuid,text,text,text,text,text,text),
    courtflow_can_administer(text), courtflow_check_case_link() TO courtflow_app;
CREATE INDEX files_scope_lookup ON files(court_unit, section, access_scope, classification);
