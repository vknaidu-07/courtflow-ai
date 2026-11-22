# Stage 1 verification record

Date: 22 November 2026. Status: code/offline verification complete; **live database
migration and RLS verification pending the dedicated simulation connection**.

No migration was applied to a hosted database. The configured Supabase project
is inactive, TEST_DATABASE_URL is unset, and the user chose to provide a dedicated
simulation test URL. Do not mark Stage 1 or V0.1 fully accepted yet.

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

## Database work remaining

1. Provide the dedicated simulation TEST_DATABASE_URL in ignored `.env`. Tests
   require a least-privilege non-superuser/non-BYPASSRLS runtime connection.
2. Identify matching migration credentials for that same disposable simulation
   database. Do not reuse the inactive project's migration URL implicitly.
3. Inspect the target and marker, apply reviewed migrations through the existing
   runner, and seed canonical synthetic accounts in that identified environment.
4. Run the four PostgreSQL tests, compare runtime decisions against RLS for court,
   clearance, dated assignments and explicit sharing, and inspect security advisors.
5. Record results and resolve any SQL/policy issues before declaring Stage 1 complete
   or advancing to Stage 2. Migration 0007 has not been executed or SQL-parser validated.

The current local demo remains running. Workspace UI/UX, production deployment
and unrelated worktree changes are preserved. No commits have bundled the existing
unrelated changes.
