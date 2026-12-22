# CourtFlow AI — Stage 1 Architecture & Corpus Gap Assessment

**Workspace:** `C:\Users\kushw\OneDrive\Desktop\projects\courtflow-ai` (copied cleanly from `judi`; original untouched)
**Corpus:** `C:\Users\kushw\Desktop\judi files`

## 1. Existing Application Assessment

| Layer | Existing Implementation | Reuse Strategy |
|---|---|---|
| Backend | Python 3.12 + FastAPI (`app/main.py`) | Mount `app/knowledge/routes.py`; hook into `POST /conversations/{id}/messages` |
| Auth & Sessions | Custom session cookie + `get_current_employee` (`app/auth/`) | Reuse directly for all `/knowledge/*` and PDF source endpoints |
| Authorization | `PolicyEngine` + `ROLE_ACTIONS` + `CLASSIFICATION_RANK` + `resource_decision` | Enforce on retrieval queries, source metadata, PDF streaming, and admin ingestion |
| Audit | `AuditService` (`app/audit/service.py`) | Log source access, denied access, ingestion runs, and approval changes |
| Legal Intelligence | `LegalReasoningRouter` + `TemporalResolver` (BNS/IPC/BNSS/CrPC/BSA/IEA) | Reuse for temporal applicability and mandatory transition rules |
| AI Providers | `ChatProvider`, `OpenAICompatibleProvider`, `MockProvider` | Reuse! Default local endpoint works with live **Ollama (`llama3.2:3b`)** |
| Database | `PostgresDatabase` (psycopg v3 pool + `app.employee_id` RLS) + `InMemoryDatabase` | Add `db/migrations/0009_knowledge_rag.sql` for Postgres/pgvector **plus** local SQLite FTS5 + NumPy vector store for offline/local runtime while remote Supabase pooler is unreachable |
| Frontend | Vanilla HTML/CSS/JS with offline `lucide`, `marked`, `purify`, dark/light tokens | Minimal native additions: clickable citation chips, PDF source viewer modal, Legal Library drawer |

### Observed Runtime Environment (Honest Check)
- Remote Supabase PostgreSQL (`DATABASE_URL`) returned `OperationalError: ENOTFOUND tenant/user courtflow_app.rwlorggkggwrhnuchumx` (paused/unreachable).
- Local **Ollama** is live at `http://localhost:11434` with **`llama3.2:3b`**.
- `tesseract` / `pytesseract` is **not installed** on this host; OCR pipeline detects scanned PDFs cleanly, records OCR status/queue, and exposes a pluggable hook for when Tesseract is installed.
- `scikit-learn`, `numpy`, `scipy`, `pymupdf` (`fitz`), `psycopg`, `fastapi`, `httpx`, `pytest` are installed.

## 2. JUDI Corpus Quality Audit (Verified on Disk)

| Metric | Measured Value | Action Taken |
|---|---|---|
| Catalog entries (`JUDI_Master_Index.csv`) | **489** PDFs | All 489 validated against disk |
| Missing files on disk | **0** | 100% present |
| Partially extracted (`extraction_truncated=True`) | **28** | Previous extractor capped at 200 pages — Stage 2 re-extracts **all pages directly from original PDFs** with no cap |
| Flagged for OCR (`needs_ocr=True`) | **55** | Kept out of reliable text index unless OCR succeeds; clearly flagged as `ocr_required` for review |
| Exact SHA-256 duplicates | **3** | Primary version indexed; duplicate copies recorded with `is_duplicate=True` and linked to primary `doc_id` |
| Languages | English (431), Unknown/scanned (53), Telugu/Bilingual (2), Hindi/Bilingual (3) | Subword char n-gram TF-IDF + FTS preserves cross-script searchability where text is extractable |

## 3. Target Two-Phase Architecture

- **Offline Ingestion (`scripts/ingest_judi.py`):** Catalog validation -> Direct PyMuPDF page-level extraction (fixing all 28 truncated PDFs) -> Quality checks & encoding checks -> Structure-aware legal chunking (Act/Chapter/Section/Article/Subsection/Proviso/Schedule/Rule/Paragraph with parent-child links) -> Local dense embeddings (TF-IDF + TruncatedSVD 256-dim L2-normalized, zero external data egress; optional Ollama embeddings) -> SQLite FTS5 + exact provision index + NumPy vector matrix (and drop-in `0009_knowledge_rag.sql` for PostgreSQL/pgvector).
- **Online Query Flow:** Auth -> Query understanding (exact provision regex + Act alias normalization + temporal/department detection) -> Permission-filtered retrieval -> Hybrid RRF (Exact + BM25 FTS + Dense Vector) -> Reranking + parent-context expansion -> Authorization-scoped LRU TTL cache -> Grounded generation (Ollama / configured endpoint / Mock) inside `<untrusted_legal_source>` delimiters -> Citation ID validation -> SSE stream (`citations`, `token`, `meta`, `done`) + authenticated PDF viewer at `/knowledge/sources/{doc_id}/pdf#page=N`.

## 4. Key Gaps Addressed
1. **No runtime web browsing** — strictly internal JUDI corpus only.
2. **28 truncated large statutes fixed** (Constitution 402p, Companies Act 369p, CPC 347p, BNSS 282p, CrPC 263p, Stamp Act 356p, Puttaswamy Aadhaar 1,448p).
3. **55 scanned PDFs quarantined** from silent unreliable indexing and exposed via `review_status` & quality warnings.
4. **Administrative department routing separated from statutory provisions** via documented court section registry.
5. **Custom session + RLS integration** in both app layer and `0009_knowledge_rag.sql`.
