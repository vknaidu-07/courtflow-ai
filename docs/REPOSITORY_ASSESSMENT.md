# CourtFlow AI Repository Assessment

## Scope and evidence

This is a read-only inspection of the workspace at
`C:\Users\kushw\OneDrive\Desktop\projects\judi`. The inspected source,
configuration, tests, and documentation are the evidence for this report.
There are no SQL migration files, schema files, Supabase policy files,
frontend package files, or Git metadata in the workspace. No Supabase
introspection was performed and no database was written.

The existing unit suite was run: **5 tests passed**. The installed
`supabase` Python package is version 2.34.0. That package version is an
environment observation; the manifest declares `supabase>=2.0`.

## Executive status

The application is a working local FastAPI prototype with a static
Vanilla JS/CSS client, custom in-memory authentication, policy checks,
local file uploads, and a deterministic streaming mock provider. It is not
yet a Supabase-backed application.

The Supabase work currently consists of:

- configuration fields for `SUPABASE_URL`,
  `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, and `DATABASE_URL` in
  `app/config.py`;
- the `supabase` dependency in `pyproject.toml`;
- an unused `get_supabase_client()` helper in `app/supabase.py`.

`app/main.py` still obtains `get_database()` from `app/database.py`, which
returns a process-global `InMemoryDatabase`. The configured Supabase values
are therefore not part of application data flow.

## Current architecture and data flow

1. `app.main:create_app` loads settings, creates the in-memory database,
   constructs services, registers routes, and serves `app/frontend` as
   static content.
2. The browser calls relative FastAPI endpoints. It does not import a
   Supabase SDK or query Supabase directly.
3. Login posts an Employee ID and password to `/auth/login`. A custom
   service checks an in-memory employee map and sets an HttpOnly
   `courtflow_session` cookie.
4. The session service stores only a SHA-256 token hash in process memory and
   enforces absolute expiry, idle expiry, revocation, and a per-process
   exponential failed-login backoff.
5. Protected routes resolve the session, look up the employee in the same
   in-memory auth map, and use owner checks or the policy engine.
6. Conversation records, messages, audit events, and file metadata are
   appended to in-memory lists. Uploaded originals are written to the local
   `storage` directory.
7. Conversation responses are streamed as SSE from the deterministic
   `MockProvider`. The orchestrator supplies verified employee context and
   instructs the provider to produce drafts only.

The browser never directly reaches a Supabase table or storage bucket in the
current code. The only browser data path is same-origin HTTP to FastAPI.

## Supabase usage and secret boundary

| Variable name | Defined in | Current use | Frontend reachable? |
|---|---|---|---|
| `SUPABASE_URL` | `.env.example`, `.env`, `app/config.py` | Read by the unused Python client helper | No |
| `SUPABASE_PUBLISHABLE_KEY` | `.env.example`, `.env`, `app/config.py` | Passed to the unused Python client helper | No |
| `SUPABASE_SECRET_KEY` | `.env.example`, `.env`, `app/config.py` | Loaded into settings but never used | No |
| `DATABASE_URL` | `.env.example`, `.env`, `app/config.py` | Loaded into settings but never used | No |

No Supabase JavaScript client, `@supabase/ssr`, Next.js app, or browser
environment variable exists. No `service_role` variable or literal was found
in source. The helper uses the publishable key, not a service-role key, and
the helper is not called by application startup.

The local `.env` contains populated sensitive configuration variables. Their
values are intentionally not reproduced here. `.gitignore` excludes `.env`,
but this workspace is not a Git repository, so whether those values were
committed elsewhere cannot be verified. If the secret key or database
credential was ever committed, rotate it immediately and remove it from
repository history.

## MongoDB status

| Item | Classification | Evidence |
|---|---|---|
| `pymongo` dependency | Dead/legacy configuration | Declared in `pyproject.toml`; no import found |
| `MONGODB_URI` and `MONGODB_DATABASE` | Needing migration/removal | Loaded by `app/config.py`; no connection is created |
| `InMemoryDatabase` | Still used | `app/database.py` is used by startup and services |
| Mongo-like collection API | Needing migration | Services call `database.collection(...)`; it is only a list-backed abstraction |
| Mongo-specific models/queries | Not present | No Mongo models or query implementation found |

The code comments and README still describe MongoDB, while the actual runtime
is in-memory. Supabase/Postgres migration should replace the repository
boundary rather than add a second unused persistence path.

## Tables, schema, RLS, and storage verification

No SQL, migration, schema dump, policy definition, or Supabase project
introspection result is available in the workspace. Therefore the following
cannot be verified:

- whether any table exists;
- whether RLS is enabled;
- whether policies exist or are deny-by-default;
- whether any table is publicly readable or writable;
- indexes, constraints, triggers, retention, or append-only enforcement;
- Storage buckets, bucket visibility, object policies, or signed URL use.

The exact artifacts needed to complete this verification are:

1. a schema/migration SQL export, including `ALTER TABLE ... ENABLE ROW LEVEL
   SECURITY` statements;
2. the SQL or dashboard export for every RLS policy;
3. a table/column/constraint/index dump for the Supabase Postgres project;
4. a Storage bucket listing with public/private flags and object policies;
5. Supabase Auth configuration/export if Auth is enabled;
6. confirmation of whether the database credential has ever been committed.

## Authentication and authorization

Authentication is custom, not Supabase Auth:

- Employee IDs are keys in an in-memory map.
- Passwords are accepted by the seed/service API and stored as Argon2 hashes
  using `argon2-cffi`'s `PasswordHasher`.
- Sessions are random bearer values in an HttpOnly SameSite cookie; only a
  SHA-256 hash is retained in memory.
- Logout marks the in-memory session revoked.
- Unknown, disabled, and incorrect credentials return the same authentication
  failure path.
- Failed-login backoff is per process and is not durable or shared across
  workers.

There is no administrator-only provisioning endpoint. `scripts/seed_simulation.py`
creates twelve synthetic employees and refuses to run unless
`APP_ENV=simulation`; it prints generated passwords once when no seed password
is configured. Because the database is process-local, running the seed script
as a separate process does not populate the subsequently started server.

The policy engine is backend-enforced for the routes that call it and checks
active status, known role actions, resource ownership, and date-aware section
assignments. It does not yet enforce a persisted role/policy model,
classification, workspace scope, or all resource actions. Denials are
audited in memory. The model is not the authority.

## Files and storage

There is no Supabase Storage integration. Files are stored under the local
`storage` directory, which is ignored by `.gitignore`, and metadata is held
in memory. Downloads are served by FastAPI after an owner check.

Current validation supports `.txt`, `.pdf`, `.docx`, and `.xlsx`, imposes a
10 MB read limit, checks basic file signatures, sanitizes the filename,
extracts basic text, stores a SHA-256 digest, and rejects empty extraction.
Original bytes are not overwritten. There is no malware scanning, OCR,
comparison, immutable database record, section-level file authorization,
Supabase bucket policy, signed URL, retention policy, or file deletion
workflow.

## AI/provider integration

Only `MockProvider` exists. It streams deterministic word chunks through the
`ChatProvider.stream_chat` interface, and the conversation route exposes
those chunks as SSE. The provider does not call an external model, use an API
key, invoke tools, or persist model execution telemetry.

The orchestrator builds a system message with employee ID, designation, and
permitted sections, limits prior history to twenty messages, marks user and
document text untrusted, and requires drafts. No FreeLLMAPI adapter exists;
its authentication, streaming, tool calling, retries, timeouts, moderation,
and failure behavior are therefore unverified and not working in this
workspace. The requested “one orchestrator with internal tools” is only a
provider wrapper today; no internal tool registry is present.

The route records the assistant message only after streaming completes, so a
disconnect can leave a user message without a completed assistant record.

## Frontend

The frontend is a static Vanilla JS/CSS application with one login view and
one conversation workspace view. It has design tokens in
`app/frontend/styles/tokens.css`, responsive layout rules, a simulation
badge, conversation list, login/logout, conversation creation/history,
relative API calls, file upload, and streamed message rendering.

Known incomplete or broken behavior:

- the login flow depends on employees being loaded into the same server
  process, which the current standalone seed command does not do;
- the conversation search input has no event handler;
- uploaded files are not associated with a conversation or included in
  orchestrator context;
- the SSE parser does not preserve partial lines across network chunks;
- send/stream errors are not presented as a durable user-facing error and
  the optimistic assistant message can remain incomplete;
- there are no frontend/browser tests;
- there are no approval, review, submission, official-record, workspace,
  sharing, document comparison, OCR, or generated-file pages.

## Tests and startup

The application starts with:

```powershell
python -m uvicorn app.main:app --reload
```

The unit suite runs with:

```powershell
python -m pytest tests\unit -q
```

The current run passed 5 tests, covering password hashing/authentication,
assignment authorization, disabled-account rejection/security headers, and
the simulation seed guard. This is not coverage of persistence, RLS,
multi-worker sessions, provider integration, browser behavior, or file
security.

Environment names found in code or `.env.example` are:
`APP_ENV`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`,
`SUPABASE_SECRET_KEY`, `DATABASE_URL`, `MONGODB_URI`, `MONGODB_DATABASE`,
`SESSION_TTL_MINUTES`, `SESSION_IDLE_TIMEOUT_MINUTES`, `COOKIE_SECURE`, and
`SEED_DEV_PASSWORD`.

## Security findings

| Rank | Severity | Finding | Impact |
|---:|---|---|---|
| 1 | Critical | A local `.env` contains populated secret/database configuration; commit status cannot be verified because Git metadata is absent | Credentials must be rotated if exposed or committed; values must never enter frontend code |
| 2 | Critical | All identity, sessions, conversations, files, and audit events are process-local | Restart, multiple workers, or horizontal scaling breaks authentication, isolation, durability, and auditability |
| 3 | Critical | Supabase/Postgres has no verified schema or RLS policy set | Once connected, accidental table exposure cannot be ruled out; current evidence cannot establish protection |
| 4 | High | No production provider exists and no provider secret boundary is wired | AI functionality is mock-only; adding a browser provider key would violate the gatekeeper requirement |
| 5 | High | Seeded credentials and employee provisioning are not durable administrator-controlled records | Accounts cannot be safely provisioned, revoked, or audited across processes |
| 6 | High | Authorization is not consistently applied to every resource action and has no persisted classification/workspace scope | Cross-section or cross-classification access could be introduced during migration |
| 7 | High | Local file handling lacks malware scanning, durable immutable metadata, signed delivery, and section-level policy | Sensitive documents would not meet production storage requirements |
| 8 | Medium | Login backoff and sessions are per-process; no shared rate limiter or CSRF strategy is present | Abuse controls and revocation are unreliable in a deployed topology |
| 9 | Medium | Frontend streaming/error handling is incomplete and untested | Users can see incomplete or stale draft state |

## Requirements gap

| Product requirement | Current state |
|---|---|
| Conversation-first UI | Partial: static conversation UI and SSE mock work locally |
| One orchestrator with internal tools | Partial: orchestrator exists; no tool registry |
| Backend RBAC + ABAC, deny by default | Partial: in-memory role/section/owner checks; no persisted policy/RLS defense in depth |
| Administrator-provisioned designation/assignments | Partial: hard-coded synthetic seed only; no admin workflow |
| Approval-first | Partial: mock prompt says drafts only; no approval/submission workflow |
| AI never signs/approves/submits/modifies records | No prohibited action is implemented; must remain enforced in future tools |
| Originals never overwritten | Local upload writes immutable-named originals; no durable storage policy |
| Drafts clearly marked | Yes in UI and mock response |
| Synthetic data only | Seed data is synthetic; deployment/data controls are not verified |
| Evolve existing code | Recommended; preserve service boundaries and replace persistence behind them |

## Retain versus refactor

Retain the FastAPI-only gatekeeper shape, static same-origin frontend,
service boundaries, policy-engine concept, Argon2 approach, secure-cookie
intent, file signature checks, extraction limits, synthetic seed guard,
provider interface, mock provider, and draft labeling.

Refactor the repository boundary to Postgres/Supabase, move identity and
sessions to durable records, add administrator provisioning, formalize
RBAC/ABAC and classification, add RLS defense in depth, add private Storage,
implement provider adapters and execution telemetry, repair frontend streaming
and errors, and add integration/browser/security tests.
