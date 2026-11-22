# CourtFlow AI — Release Tracker

**Current Milestone:** Stage 1 simulation database gate verified; approved knowledge is next

**Last Updated:** November 22, 2026

The table below is historical. Its ACCEPTED labels are not a fresh certification
of complete releases. Current scope, gaps and release gates are tracked in
`BLUEPRINT_GAP_ANALYSIS_AND_ROADMAP.md`; Stage 0 evidence is recorded separately
in `STAGE0_VERIFICATION.md`. In particular, live PostgreSQL/RLS has not been
revalidated by the offline regression suite.

Update: live PostgreSQL/RLS has now been verified separately on CourtFlow
Simulation: 227 total tests pass with no skips, and the security advisor is clear.
See STAGE1_VERIFICATION.md. This does not certify the complete product or production pilot.

---

| Release | Feature | Status | Dependencies | Implementation Evidence | Test Results | Known Issues / Gaps |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **V0.1** | Password Hashing (Argon2id) | **ACCEPTED** | None | `app/auth/service.py` | `tests/unit/test_auth.py` PASS | None. |
| **V0.1** | Session Management & Cookies | **ACCEPTED** | Database | `app/auth/sessions.py` | `tests/authorization` PASS | None. |
| **V0.1** | Failed-Login Exponential Backoff | **ACCEPTED** | Sessions | `app/auth/service.py` | `tests/authorization` PASS | None. |
| **V0.1** | RBAC/ABAC Policy Engine | **ACCEPTED** | Models | `app/authorization/policy_engine.py` | `tests/unit/test_authorization.py` PASS | None. |
| **V0.1** | Effective-Dated Additional Charges | **ACCEPTED** | Policy Engine | `app/authorization/policy_engine.py` | `tests/authorization` PASS | None. |
| **V0.1** | PostgreSQL Migrations (`0001`–`0004`) | **ACCEPTED** | Supabase/Postgres | `db/migrations/` | `scripts/migrate.py` PASS | None. |
| **V0.1** | Row-Level Security (RLS) | **ACCEPTED** | Postgres Role | `0002_security_indexes.sql` | `tests/authorization/test_postgres_backend.py` PASS | None. |
| **V0.1** | Append-Only Audit Triggers | **ACCEPTED** | Postgres DB | `0002_security_indexes.sql` | `tests/authorization/test_postgres_backend.py` PASS | None. |
| **V0.1** | Synthetic Test Court Seed | **ACCEPTED** | Migrations | `scripts/seed_test_court.py` | Idempotence verified; 10 synthetic accounts seeded | None. |
| **V0.1** | File Extraction Engine | **ACCEPTED** | pypdf, docx, openpyxl | `app/files/extraction.py` | Unit tests PASS for PDF, DOCX, XLSX, TXT | Scanned PDF OCR deferred to V0.3. |
| **V0.2** | OpenAI-Compatible Provider Adapter | **ACCEPTED** | httpx | `app/providers/openai_compatible.py` | Live FreeLLM streaming verified | Successfully streaming from port 31415. |
| **V0.2** | File-to-Conversation Association | **ACCEPTED** | FileService | `app/conversations/routes.py` | `test_v02_conversational_agent.py` PASS | Files linked via `file_ids` payload. |
| **V0.2** | Agent Context & Untrusted Injection | **ACCEPTED** | Orchestrator | `app/agent/orchestrator.py` | `test_v02_conversational_agent.py` PASS | Injects verified `<untrusted_document>` blocks. |
| **V0.2** | Intent Classification Router | **ACCEPTED** | Orchestrator | `app/agent/orchestrator.py` | `test_v02_conversational_agent.py` PASS | Distinguishes greetings, summaries, and approvals. |
| **V0.2** | Enhanced Composer & Attachment UI | **ACCEPTED** | Frontend | `app/frontend/scripts/app.js` | Browser test PASS | Attachment chips, remove buttons, file badges. |
| **V0.3** | Multi-Document Comparison & Scrutiny | **NOT STARTED** | V0.2 | `app/tools/document_tools.py` | Pending | To be implemented after V0.2. |
| **V0.3** | Side-by-Side Document Preview Panel | **NOT STARTED** | V0.2 | `app/frontend/` | Pending | To be implemented after V0.2. |
| **V0.4** | Judicial Knowledge & Legal Precedent | **NOT STARTED** | V0.3 | `app/knowledge/` | Pending | Legal provision picker & matching engine. |
| **V0.5** | Administrative Work Agent (Establishment) | **NOT STARTED** | V0.4 | `app/workflows/establishment.py` | Pending | Office notes, statements, leave scrutiny. |
| **V0.6** | Multi-Section Intelligence | **NOT STARTED** | V0.5 | `app/sections/` | Pending | Accounts, Nazarath, Record Room, Copyist. |
| **V0.7** | Approval-First Controlled Workflows | **NOT STARTED** | V0.6 | `app/workflows/approval.py` | Pending | Category C consequential action gates. |
| **V1.0** | Validated District Judiciary Pilot | **NOT STARTED** | V0.7 | Full system | Pending | Security audit, synthetic benchmark suite. |
