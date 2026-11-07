ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS title_status text NOT NULL DEFAULT 'pending'
        CHECK (title_status IN ('pending', 'generated', 'manual', 'fallback')),
    ADD COLUMN IF NOT EXISTS title_source text NOT NULL DEFAULT 'initial',
    ADD COLUMN IF NOT EXISTS title_generated_at timestamptz;

CREATE INDEX IF NOT EXISTS conversations_updated_activity
    ON conversations (owner_employee_id, archived, updated_at DESC);

