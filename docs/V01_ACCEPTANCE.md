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
20 passed, 3 skipped, 1 warning in 7.55s
```

Actual full-suite output:

```text
25 passed, 3 skipped, 1 warning in 7.81s
```

The warning is a Starlette/httpx deprecation warning. The three PostgreSQL
tests were explicit skips, each reporting that the configured host
`db.isuiyjdxdkerrfcphomg.supabase.co` could not resolve.

## PostgreSQL verification

Docker and local PostgreSQL binaries were not available. The configured
PostgreSQL connection was attempted without exposing credentials, but failed
with:

```text
OperationalError: failed to resolve host 'db.isuiyjdxdkerrfcphomg.supabase.co': [Errno 11001] getaddrinfo failed
```

Consequently, migrations 0001-0004 could not be applied to a live database,
the seed could not be run twice for live idempotence verification, and the
live RLS/audit mutation checks could not execute. The seed's production guard
was independently verified:

```text
RuntimeError: seed_test_court.py refuses APP_ENV=production
```

## Bugs found and fixed

1. File downloads checked only ownership and bypassed the policy engine.
   Downloads now resolve through section-scoped access and audit denied
   decisions.
2. Approval-intent messages did not create an authorization decision audit
   event. They now evaluate `approve`, preserve the draft-only response, and
   create no approval state.

## Not tested / known gaps

- Live PostgreSQL execution, seed idempotence, RLS policy evaluation, audit
  UPDATE/DELETE rejection, and queryable audit columns remain unverified until
  a reachable disposable PostgreSQL instance is provided.
- OCR, malware scanning, external model providers, official submission, and
  approval workflows are outside V0.1 scope.
