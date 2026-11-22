# Stage 1 verification record

Date: 22 November 2026. Status: **Stage 1 verified for the defined simulation scope**.

The dedicated **CourtFlow Simulation** project is now migrated and verified. The
older inactive projects were not modified. This certifies the tested simulation
foundation, not production readiness or the full product blueprint.

## Database gate completed

- Validated both connections against the same fresh, empty simulation project.
  Corrected only the host/project/port placeholders in TEST_DATABASE_URL, preserving
  the supplied password. Credentials remain in ignored `.env`.
- Verified `courtflow_app` has neither superuser nor BYPASSRLS privileges.
- Corrected migration 0007's fresh-database role bootstrap before its first
  application; applied migrations 0001–0008 through the checked-in migration runner.
- Seeded ten canonical synthetic accounts and marked test documents. Additional
  lifecycle-test account remains disabled; test uploads contain synthetic data only.
- Changed the four PostgreSQL tests to create their own rollback-only fixtures
  rather than skipping when audit rows were absent or correctly hidden by RLS.
- Full final suite: **227 passed, zero skipped**, one existing fitz warning.
- Supabase security advisors initially flagged mutable search paths on two
  existing functions. Additive migration 0008 fixed these; the final advisor result
  was an empty findings list. Applied migrations were not edited afterward.
- Verified real PostgreSQL login, DOCX extraction and a grounded real-AI answer.
  A new application instance restored the existing session, two-message history
  and downloadable file. Verified durable identity provisioning, disabling,
  re-enabling and rejection of the old token.
- Updated the local runtime to APP_ENV=simulation, DEMO_MODE=false and the
  least-privilege database connection, then restarted it. `/health` reports
  `storage=postgresql`, `provider=live`, `status=ok`; localhost login and `/me` passed.

One initial pooled connection attempt hit a transient DNS failure and correctly
stopped startup without falling back to memory. Direct/pooled connection checks
then passed, followed by the complete application and restart checks.

The earlier results below are retained as the implementation history.

## Implemented

- Scoped authenticated identity administration, validated roles/clearance/dates,
  account deactivation/reactivation and session revocation.
- Persistent session refresh across workers; identity-save revocation in the SQL
  transaction; profile updates preserve concurrent credential changes.
- Court/classification/ownership/explicit-sharing checks for files and workspaces;
  validation before case uploads are saved; rejected attachment requests stop
  before model exposure; consistent policy-date context and bounded additional charge.
- Server-generated audit correlation, metadata-only identity audit events,
  simulation-only operator tooling and safer migration/runtime preflights.
- Additive migration 0007 and guarded rollback-only PostgreSQL tests prepared.

## Automated results

```powershell
python -m pytest tests/unit tests/authorization -q -o addopts= --tb=short
```

Final result: **223 passed, 4 skipped**, one existing `fitz` deprecation warning.
All four skips are live PostgreSQL tests because TEST_DATABASE_URL is unset.
No skipped database test counts as passing RLS evidence.

Coverage includes the seven-action/role matrix, court and classification denial,
private versus explicitly shared files, cross-court identity denial, invalid identity
payloads, pre-write case validation, expired assignments, old-session rejection
after re-enable, cross-worker revocation, password-reset concurrency, correlation
IDs, and rejection of unsafe database roles/environments.

```powershell
node --test tests/unit/test_chat_streaming.cjs
```

Result: **5 passed**. Existing streaming/error/retry behavior remains covered.

`python -m py_compile scripts/admin.py scripts/migrate.py app/identity/admin.py`
and scoped `git diff --check` passed.

## Running local API evidence

`python -m scripts.verify_runtime --live` passed against localhost:8000 with:

```json
{"status":"ok","demo_mode":true,"storage":"memory","provider":"live"}
```

A synthetic DOCX produced the correct BFS/137/129/2.7/no-diagonal answer and a
successful completion event from the real configured AI service.

A separate local HTTP lifecycle check provisioned a random synthetic employee,
logged in, disabled the account, re-enabled it, confirmed its old session remained
invalid and confirmed a new login succeeded. The test employee was left disabled
and both test sessions logged out. No real employee records were used.

An initial live smoke overlapped development-server reload and received 401 after
login. Once reload completed, the full run passed. Demo metadata/session loss on
process restart remains an explicit known limitation until durable storage is enabled.

These local HTTP checks preceded the final profile-only credential-preservation
adjustment; the final automated run includes and passes that concurrency safeguard.
No new browser automation was needed; no frontend files were edited during Stage 1.

## Initial database work list — completed

Dedicated test/migration connections, target inspection, migration application,
synthetic seeding, four live PostgreSQL tests and the security advisor check are
complete. Migration 0007 and 0008 have executed successfully on PostgreSQL.

The application is running on persistent simulation storage with its existing
UI/UX. Production deployment, backup/restore, MFA/recovery, official workflow
validation and approved judicial/administrative knowledge ingestion remain outside
this gate. Next priority is a reviewed official-source catalog and document
provenance for knowledge ingestion, ahead of broad section expansion.

Advisor remediation reference:
https://supabase.com/docs/guides/observability/advisors?lint=0011_function_search_path_mutable
