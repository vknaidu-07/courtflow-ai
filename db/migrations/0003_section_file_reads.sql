CREATE POLICY files_section_read ON files
    FOR SELECT TO courtflow_app
    USING (
        section = (
            SELECT e.primary_section
            FROM employees e
            WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid
        )
        OR EXISTS (
            SELECT 1
            FROM section_assignments sa
            WHERE sa.employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid
              AND sa.section = files.section
              AND sa.effective_from <= current_date
              AND (sa.effective_to IS NULL OR sa.effective_to >= current_date)
        )
    );
