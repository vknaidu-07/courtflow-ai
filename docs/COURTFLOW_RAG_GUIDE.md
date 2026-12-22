# CourtFlow AI — RAG System Operating & Deployment Guide

## 1. Quick Start (Local / Offline — Zero External Data Egress)

```powershell
cd C:\Users\kushw\OneDrive\Desktop\projects\courtflow-ai

# 1. Ingest / incrementally refresh the JUDI corpus (re-extracts full PDFs, chunks, FTS5, embeddings)
python scripts/ingest_judi.py

# 2. Run automated evaluation & latency benchmark
python scripts/evaluate_rag.py

# 3. Run unit & security tests
pytest tests/test_knowledge_rag.py -v

# 4. Run the web workspace with local Ollama (llama3.2:3b)
$env:DEMO_MODE="true"
$env:AI_PROVIDER="live"
$env:FREE_LLM_BASE_URL="http://127.0.0.1:11434/v1"
$env:FREE_LLM_API_KEY="ollama-local"
$env:FREE_LLM_MODEL="llama3.2:3b"
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> **Note:** On this host, local Ollama (`llama3.2:3b`) is live at `http://127.0.0.1:11434/v1`. Pointing `FREE_LLM_BASE_URL` to Ollama keeps **100% of court queries and document excerpts on-device**.

## 2. Production PostgreSQL / Supabase Cutover

When your PostgreSQL / Supabase database is active:
1. Apply `db/migrations/0009_knowledge_rag.sql` using `scripts/migrate.py`.
2. Ensure `pgvector` is enabled (automatically guarded inside `0009_knowledge_rag.sql`).
3. Keep `RUNTIME` connected as the non-superuser, non-`BYPASSRLS` role `courtflow_app` so `courtflow_knowledge_allowed(...)` RLS policies enforce `court_unit`, `section_scope`, `access_classification`, and `approval_status`.

## 3. Repeatable Ingestion Commands

| Command | Effect |
|---|---|
| `python scripts/ingest_judi.py` | Incremental run (skips unchanged SHA-256 + pipeline version) |
| `python scripts/ingest_judi.py --force` | Re-extract, re-chunk, and rebuild all embeddings |
| `python scripts/ingest_judi.py --doc-ids JUDI-00003,JUDI-00004` | Re-ingest specific documents only |
| `python scripts/ingest_judi.py --limit 25` | Fast smoke test on first 25 catalog entries |

## 4. API Endpoints

| Method & Path | Access | Purpose |
|---|---|---|
| `GET /knowledge/stats` | Authenticated | Corpus health, chunk counts, quarantined/OCR counts |
| `GET /knowledge/sources` | Authenticated | List authorized legal documents (no filesystem paths exposed) |
| `GET /knowledge/sources/{doc_id}` | Authenticated | Validated metadata + approval/quality status |
| `GET /knowledge/sources/{doc_id}/pdf` | Authenticated | Inline PDF viewer (`#page=N`), permission-checked & audited |
| `GET /knowledge/sources/{doc_id}/chunks` | Authenticated | Inspect document chunks & page mappings |
| `GET /knowledge/search?q=...` | Authenticated | Hybrid search (exact provision + FTS5 + dense vector RRF) |
| `POST /knowledge/ask` | Authenticated | Deterministic grounded answer + citations (no LLM latency) |
| `GET /knowledge/departments?q=...` | Authenticated | Documented AP District Judiciary section routing |
| `POST /knowledge/ingest` | Admin only | Trigger background incremental ingestion |
| `GET /knowledge/jobs` | Admin only | Inspect ingestion job status & metrics |
| `POST /knowledge/sources/{doc_id}/approve` | Admin only | Approve / quarantine / supersede a document with audit trail |
| `POST /conversations/{id}/messages` | Authenticated | SSE chat streaming `title`, `citations`, `token`, `meta`, `done` |
