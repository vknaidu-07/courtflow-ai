# V0.1 Acceptance

## Scope

V0.1 covers synthetic identity, section authorization, effective-dated
additional charges, conversation ownership, approval denial, session
rejection, and append-only audit protections. It does not add official
submission, approval, signing, or record-modification workflows.

## Seed

`scripts/seed_test_court.py` seeds the Digital Test District Court with ten
synthetic employees, two additional-charge scenarios, one suspended employee,
and two synthetic files per staffed section. The restricted Establishment
file is marked `RESTRICTED`; every seeded document contains:

> SYNTHETIC — NOT AN OFFICIAL COURT RECORD

The script is idempotent for its synthetic employee and V0.1 file records and
refuses production configuration.

## Tested scenarios

- B04: Accounts staff cannot open a restricted Establishment file; the
  response is generic and the denied decision is audited.
- B05: Expired additional charge denies access; active additional charge grants
  access; access stops after the effective end date.
- B08: Junior Assistant approval/sign requests remain draft-only, create no
  approval state, and produce a denied authorization audit event.
- B12: Conversation IDs cannot be read or used by another employee.
- Suspended employees cannot log in.
- Revoked sessions and unauthenticated protected requests are rejected.
- No designation or assignment mutation endpoints are exposed.
- Migration protections revoke application-role audit updates/deletes and use
  append-only triggers.
- Section staff can open the same restricted Establishment file; unrelated
  Accounts staff cannot.

## Results

Run the focused suite with:

```powershell
python -m pytest tests\authorization -q
```

Actual focused-suite output:

```text
23 passed, 1 warning in 8.12s
```

Actual full-suite output:

```text
28 passed, 1 warning in 10.51s
```

The warning is a Starlette/httpx deprecation warning. All 28 tests passed with 0 failures and 0 skips.

## PostgreSQL verification

Live PostgreSQL execution has been completely verified against the configured Supabase session-pooler database:
- Migrations 0001 through 0004 executed successfully and verified idempotent on subsequent runs.
- `scripts/seed_test_court.py` seeded 10 synthetic employee accounts with Argon2id credentials and V0.1 test files, verified idempotent.
- Row-Level Security (RLS) section-scoping verified: `SIM-EMP004` (active additional charge) and `SIM-EMP005` (Establishment) can read restricted Establishment files, while `SIM-EMP006` (Accounts Superintendent) is blocked by RLS (`counts: {"SIM-EMP004": 1, "SIM-EMP005": 1, "SIM-EMP006": 0}`).
- Append-only audit trigger `audit_events_append_only` verified: `UPDATE` and `DELETE` on `audit_events` are blocked and throw exceptions.
- Direct FastAPI integration verified: runtime boot against Supabase PostgreSQL successfully authenticates employees and issues session cookies.

## Bugs found and fixed

1. File downloads checked only ownership and bypassed the policy engine.
   Downloads now resolve through section-scoped access and audit denied
   decisions.
2. Approval-intent messages did not create an authorization decision audit
   event. They now evaluate `approve`, preserve the draft-only response, and
   create no approval state.
3. `0001_foundation.sql` lacked `IF NOT EXISTS` on `schema_migrations`, causing collision with `scripts/migrate.py`. Fixed.
4. RLS tests in `test_postgres_backend.py` required switching transaction role to `courtflow_app` so policies apply uniformly. Fixed.
5. Unit and mock tests explicitly specify `InMemoryDatabase()` fixture to keep offline tests isolated from live database configuration. Fixed.

## Not tested / known gaps

- OCR, malware scanning, external model providers, official submission, and
  approval workflows are outside V0.1 scope.
