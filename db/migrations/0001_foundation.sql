CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version text PRIMARY KEY,
    checksum text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE environment_marker (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    environment text NOT NULL CHECK (environment IN ('simulation', 'development', 'production')),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE employees (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id text NOT NULL UNIQUE CHECK (employee_id <> ''),
    display_name text NOT NULL,
    designation text NOT NULL DEFAULT '',
    court_unit text NOT NULL DEFAULT '',
    primary_section text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled', 'suspended')),
    disabled_at timestamptz,
    disabled_reason text,
    classification_ceiling text NOT NULL DEFAULT 'INTERNAL'
        CHECK (classification_ceiling IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    synthetic boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE employee_credentials (
    employee_id uuid PRIMARY KEY REFERENCES employees(id) ON DELETE CASCADE,
    password_hash text NOT NULL,
    password_algo text NOT NULL DEFAULT 'argon2id',
    password_changed_at timestamptz,
    must_change_password boolean NOT NULL DEFAULT false,
    last_reset_by uuid REFERENCES employees(id) ON DELETE SET NULL,
    last_reset_at timestamptz
);

CREATE TABLE role_definitions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE CHECK (code <> ''),
    name text NOT NULL,
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE employee_roles (
    employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    role_id uuid NOT NULL REFERENCES role_definitions(id) ON DELETE RESTRICT,
    PRIMARY KEY (employee_id, role_id)
);

CREATE TABLE permission_policies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    role_id uuid NOT NULL REFERENCES role_definitions(id) ON DELETE CASCADE,
    action text NOT NULL CHECK (action IN ('read', 'analyse', 'draft', 'review', 'submit', 'approve', 'administer')),
    resource_type text NOT NULL CHECK (resource_type <> ''),
    max_classification text NOT NULL DEFAULT 'INTERNAL'
        CHECK (max_classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    conditions jsonb NOT NULL DEFAULT '{}'::jsonb,
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE section_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    section text NOT NULL CHECK (section <> ''),
    is_additional_charge boolean NOT NULL DEFAULT false,
    effective_from date NOT NULL,
    effective_to date,
    source text NOT NULL DEFAULT 'system',
    created_by uuid REFERENCES employees(id) ON DELETE SET NULL,
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);

CREATE TABLE sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    ip_hash text,
    user_agent_hash text,
    CHECK (expires_at > created_at)
);

CREATE TABLE login_attempts (
    key text PRIMARY KEY,
    failure_count integer NOT NULL DEFAULT 0 CHECK (failure_count >= 0),
    locked_until timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type text NOT NULL,
    actor_employee_id uuid REFERENCES employees(id) ON DELETE SET NULL,
    resource_type text,
    resource_id uuid,
    action text,
    decision text CHECK (decision IS NULL OR decision IN ('allow', 'deny', 'error')),
    reason text,
    correlation_id text,
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    title text NOT NULL DEFAULT '',
    archived boolean NOT NULL DEFAULT false,
    classification text NOT NULL DEFAULT 'INTERNAL'
        CHECK (classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    owner_employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    role text NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
    content text NOT NULL,
    sequence_no integer NOT NULL CHECK (sequence_no >= 0),
    client_message_id text,
    completion_status text NOT NULL DEFAULT 'streaming'
        CHECK (completion_status IN ('streaming', 'complete', 'interrupted', 'failed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, sequence_no),
    UNIQUE (conversation_id, client_message_id)
);

CREATE TABLE files (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    section text NOT NULL DEFAULT '',
    storage_backend text NOT NULL DEFAULT 'local',
    storage_path text NOT NULL,
    original_filename text NOT NULL,
    content_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    classification text NOT NULL DEFAULT 'INTERNAL'
        CHECK (classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    synthetic boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (storage_backend, storage_path)
);

CREATE TABLE file_extractions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    file_id uuid NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    extractor_version text NOT NULL,
    status text NOT NULL CHECK (status IN ('pending', 'complete', 'failed')),
    text text,
    page_or_sheet_count integer CHECK (page_or_sheet_count IS NULL OR page_or_sheet_count >= 0),
    warnings jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
