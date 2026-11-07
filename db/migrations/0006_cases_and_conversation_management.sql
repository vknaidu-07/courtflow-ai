-- Migration 0006: Cases and Conversation Management
-- Adds cases table, links conversations and files to cases, and adds state flags for pinning, archiving, and deletion.

CREATE TABLE IF NOT EXISTS cases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    name text NOT NULL CHECK (name <> ''),
    description text NOT NULL DEFAULT '',
    category text NOT NULL DEFAULT '',
    section text NOT NULL CHECK (section <> ''),
    reference_number text,
    priority text NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'completed', 'archived')),
    is_pinned boolean NOT NULL DEFAULT false,
    is_archived boolean NOT NULL DEFAULT false,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    last_activity_at timestamptz NOT NULL DEFAULT now()
);

-- Extend conversations with case association and management flags
ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS case_id uuid REFERENCES cases(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS is_pinned boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS is_archived boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS is_deleted boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS deleted_at timestamptz,
    ADD COLUMN IF NOT EXISTS last_message_at timestamptz;

-- Extend files with optional case association
ALTER TABLE files
    ADD COLUMN IF NOT EXISTS case_id uuid REFERENCES cases(id) ON DELETE SET NULL;

-- Indexes for efficient hierarchy and status querying
CREATE INDEX IF NOT EXISTS cases_owner_state
    ON cases (owner_employee_id, is_deleted, is_archived, is_pinned, updated_at DESC);

CREATE INDEX IF NOT EXISTS cases_section_lookup
    ON cases (section, status);

CREATE INDEX IF NOT EXISTS conversations_case_lookup
    ON conversations (case_id, owner_employee_id, is_deleted);

CREATE INDEX IF NOT EXISTS conversations_state_flags
    ON conversations (owner_employee_id, is_pinned, is_archived, is_deleted, updated_at DESC);

-- Grants for application runtime
GRANT SELECT, INSERT, UPDATE, DELETE ON cases TO courtflow_app;

-- Row Level Security for cases table
ALTER TABLE cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE cases FORCE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'cases' AND policyname = 'cases_owner'
    ) THEN
        CREATE POLICY cases_owner ON cases FOR ALL TO courtflow_app
            USING (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid)
            WITH CHECK (owner_employee_id = NULLIF(current_setting('app.employee_id', true), '')::uuid);
    END IF;
END
$$;

