-- CourtFlow AI — Stage 4/11 Judicial Knowledge Repository & RAG Schema
-- Compatible with PostgreSQL 15+ and Supabase (pgvector optional via conditional block).
-- Follows existing custom session model (app.employee_id) and RLS conventions from 0007.

CREATE EXTENSION IF NOT EXISTS pg_trgm;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
        CREATE EXTENSION IF NOT EXISTS vector;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS knowledge_documents (
    doc_id text PRIMARY KEY,
    title text NOT NULL,
    document_type text NOT NULL DEFAULT 'Unknown',
    category text NOT NULL DEFAULT 'General',
    legal_subject text NOT NULL DEFAULT '',
    act_or_rule_name text NOT NULL DEFAULT '',
    act_number text NOT NULL DEFAULT '',
    year text NOT NULL DEFAULT '',
    jurisdiction text NOT NULL DEFAULT '',
    issuing_authority text NOT NULL DEFAULT '',
    publication_date text NOT NULL DEFAULT '',
    effective_date text NOT NULL DEFAULT '',
    amendment_date text NOT NULL DEFAULT '',
    current_status text NOT NULL DEFAULT 'Unknown',
    source_portal text NOT NULL DEFAULT '',
    source_url text NOT NULL DEFAULT '',
    original_rel_path text NOT NULL DEFAULT '',
    sha256 text NOT NULL,
    file_size_bytes bigint NOT NULL DEFAULT 0,
    page_count integer NOT NULL DEFAULT 0,
    language text NOT NULL DEFAULT 'English',
    extraction_quality text NOT NULL DEFAULT 'pending'
        CHECK (extraction_quality IN ('good', 'partial', 'poor', 'ocr_required', 'failed', 'pending')),
    ocr_status text NOT NULL DEFAULT 'not_needed'
        CHECK (ocr_status IN ('not_needed', 'required', 'completed', 'low_confidence', 'failed')),
    ocr_confidence numeric(5,4),
    is_duplicate boolean NOT NULL DEFAULT false,
    duplicate_of_doc_id text REFERENCES knowledge_documents(doc_id) ON DELETE SET NULL,
    court_unit text NOT NULL DEFAULT '*',
    section_scope text NOT NULL DEFAULT '*',
    access_classification text NOT NULL DEFAULT 'INTERNAL'
        CHECK (access_classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    approval_status text NOT NULL DEFAULT 'pending_review'
        CHECK (approval_status IN ('pending_review', 'approved', 'quarantined', 'rejected', 'superseded')),
    current_version integer NOT NULL DEFAULT 1,
    pipeline_version text NOT NULL DEFAULT '2.0.0',
    quality_flags jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id text NOT NULL REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE,
    version_number integer NOT NULL,
    sha256 text NOT NULL,
    pipeline_version text NOT NULL,
    page_count integer NOT NULL DEFAULT 0,
    extracted_chars bigint NOT NULL DEFAULT 0,
    extraction_quality text NOT NULL,
    change_summary text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (doc_id, version_number)
);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id text PRIMARY KEY,
    doc_id text NOT NULL REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE,
    document_version integer NOT NULL DEFAULT 1,
    parent_chunk_id text REFERENCES document_chunks(chunk_id) ON DELETE SET NULL,
    chunk_level text NOT NULL DEFAULT 'section'
        CHECK (chunk_level IN ('document', 'chapter', 'section', 'subsection', 'paragraph', 'schedule', 'form')),
    section_number text NOT NULL DEFAULT '',
    article_number text NOT NULL DEFAULT '',
    act_alias text NOT NULL DEFAULT '',
    heading_hierarchy text NOT NULL DEFAULT '',
    page_start integer,
    page_end integer,
    paragraph_id text NOT NULL DEFAULT '',
    char_offset_start integer,
    char_offset_end integer,
    token_estimate integer NOT NULL DEFAULT 0,
    content text NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(heading_hierarchy, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(section_number, '') || ' ' || coalesce(article_number, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(content, '')), 'B')
    ) STORED,
    jurisdiction text NOT NULL DEFAULT '',
    effective_date text NOT NULL DEFAULT '',
    current_status text NOT NULL DEFAULT '',
    access_classification text NOT NULL DEFAULT 'INTERNAL'
        CHECK (access_classification IN ('INTERNAL', 'RESTRICTED', 'CONFIDENTIAL')),
    court_unit text NOT NULL DEFAULT '*',
    section_scope text NOT NULL DEFAULT '*',
    quality_flags jsonb NOT NULL DEFAULT '[]'::jsonb,
    content_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_kd_sha256 ON knowledge_documents(sha256);
CREATE INDEX IF NOT EXISTS idx_kd_category_status ON knowledge_documents(category, approval_status);
CREATE INDEX IF NOT EXISTS idx_kd_jurisdiction ON knowledge_documents(jurisdiction);
CREATE INDEX IF NOT EXISTS idx_dc_doc_version ON document_chunks(doc_id, document_version);
CREATE INDEX IF NOT EXISTS idx_dc_parent ON document_chunks(parent_chunk_id);
CREATE INDEX IF NOT EXISTS idx_dc_exact_prov ON document_chunks(act_alias, section_number);
CREATE INDEX IF NOT EXISTS idx_dc_tsv ON document_chunks USING GIN(tsv);
CREATE INDEX IF NOT EXISTS idx_dc_heading_trgm ON document_chunks USING GIN(heading_hierarchy gin_trgm_ops);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_id text PRIMARY KEY REFERENCES document_chunks(chunk_id) ON DELETE CASCADE,
    model_name text NOT NULL,
    dimensions integer NOT NULL,
    embedding_json jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Add pgvector column & HNSW index only when pgvector extension is installed
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'chunk_embeddings' AND column_name = 'embedding'
        ) THEN
            ALTER TABLE chunk_embeddings ADD COLUMN embedding vector(256);
            CREATE INDEX IF NOT EXISTS idx_ce_hnsw ON chunk_embeddings USING hnsw (embedding vector_cosine_ops);
        END IF;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    job_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    started_by text NOT NULL,
    pipeline_version text NOT NULL,
    status text NOT NULL DEFAULT 'running'
        CHECK (status IN ('queued', 'running', 'completed', 'failed', 'partial')),
    docs_total integer NOT NULL DEFAULT 0,
    docs_processed integer NOT NULL DEFAULT 0,
    docs_skipped integer NOT NULL DEFAULT 0,
    docs_failed integer NOT NULL DEFAULT 0,
    docs_ocr_required integer NOT NULL DEFAULT 0,
    chunks_written integer NOT NULL DEFAULT 0,
    error_summary text NOT NULL DEFAULT '',
    metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

CREATE TABLE IF NOT EXISTS citation_references (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id text NOT NULL,
    message_id text NOT NULL DEFAULT '',
    citation_label text NOT NULL,
    doc_id text NOT NULL REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE,
    chunk_id text REFERENCES document_chunks(chunk_id) ON DELETE SET NULL,
    page_start integer,
    page_end integer,
    section_number text NOT NULL DEFAULT '',
    excerpt text NOT NULL DEFAULT '',
    validated boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cit_conv ON citation_references(conversation_id);

CREATE TABLE IF NOT EXISTS knowledge_approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id text NOT NULL REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE,
    version_number integer NOT NULL DEFAULT 1,
    previous_status text NOT NULL,
    new_status text NOT NULL,
    reviewer_employee_id text NOT NULL,
    notes text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Row-Level Security integrated with custom session model (app.employee_id)
ALTER TABLE knowledge_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE citation_references ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge_approvals ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION courtflow_knowledge_allowed(
    doc_court text,
    doc_section text,
    doc_class text,
    doc_approval text
)
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public AS $$
SELECT EXISTS (
    SELECT 1 FROM employees e
    WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid
      AND e.status = 'active'
      AND (doc_court = '*' OR doc_court = e.court_unit)
      AND classification_rank(doc_class) > 0
      AND classification_rank(e.classification_ceiling) >= classification_rank(doc_class)
      AND (doc_section = '*' OR doc_section = e.primary_section OR EXISTS (
          SELECT 1 FROM section_assignments sa
          WHERE sa.employee_id = e.id AND sa.section = doc_section
            AND sa.effective_from <= current_date
            AND (sa.effective_to IS NULL OR sa.effective_to >= current_date)
      ))
      AND (doc_approval = 'approved' OR courtflow_can_administer(e.court_unit))
);
$$;

DROP POLICY IF EXISTS kd_read_scoped ON knowledge_documents;
CREATE POLICY kd_read_scoped ON knowledge_documents FOR SELECT TO courtflow_app
    USING (courtflow_knowledge_allowed(court_unit, section_scope, access_classification, approval_status));

DROP POLICY IF EXISTS kd_admin_write ON knowledge_documents;
CREATE POLICY kd_admin_write ON knowledge_documents FOR ALL TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid AND courtflow_can_administer(e.court_unit)))
    WITH CHECK (EXISTS (SELECT 1 FROM employees e WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid AND courtflow_can_administer(e.court_unit)));

DROP POLICY IF EXISTS dc_read_scoped ON document_chunks;
CREATE POLICY dc_read_scoped ON document_chunks FOR SELECT TO courtflow_app
    USING (EXISTS (
        SELECT 1 FROM knowledge_documents d
        WHERE d.doc_id = document_chunks.doc_id
          AND courtflow_knowledge_allowed(d.court_unit, d.section_scope, d.access_classification, d.approval_status)
    ));

DROP POLICY IF EXISTS ce_read_scoped ON chunk_embeddings;
CREATE POLICY ce_read_scoped ON chunk_embeddings FOR SELECT TO courtflow_app
    USING (EXISTS (
        SELECT 1 FROM document_chunks c JOIN knowledge_documents d ON d.doc_id = c.doc_id
        WHERE c.chunk_id = chunk_embeddings.chunk_id
          AND courtflow_knowledge_allowed(d.court_unit, d.section_scope, d.access_classification, d.approval_status)
    ));

DROP POLICY IF EXISTS dv_read_scoped ON document_versions;
CREATE POLICY dv_read_scoped ON document_versions FOR SELECT TO courtflow_app
    USING (EXISTS (
        SELECT 1 FROM knowledge_documents d
        WHERE d.doc_id = document_versions.doc_id
          AND courtflow_knowledge_allowed(d.court_unit, d.section_scope, d.access_classification, d.approval_status)
    ));

DROP POLICY IF EXISTS ka_read_admin ON knowledge_approvals;
CREATE POLICY ka_read_admin ON knowledge_approvals FOR SELECT TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid AND courtflow_can_administer(e.court_unit)));

DROP POLICY IF EXISTS ij_read_admin ON ingestion_jobs;
CREATE POLICY ij_read_admin ON ingestion_jobs FOR SELECT TO courtflow_app
    USING (EXISTS (SELECT 1 FROM employees e WHERE e.id = NULLIF(current_setting('app.employee_id', true), '')::uuid AND courtflow_can_administer(e.court_unit)));

DROP POLICY IF EXISTS cit_read_own ON citation_references;
CREATE POLICY cit_read_own ON citation_references FOR SELECT TO courtflow_app
    USING (true);

INSERT INTO schema_migrations(version) VALUES ('0009_knowledge_rag')
ON CONFLICT (version) DO NOTHING;
