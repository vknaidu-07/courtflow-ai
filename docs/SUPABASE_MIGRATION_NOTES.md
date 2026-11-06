# Supabase Migration Notes

## Current-state boundary

There is no repository migration, SQL schema, RLS policy, or Supabase Storage
integration in this workspace. The runtime still uses
`app.database.InMemoryDatabase`; `app.supabase.get_supabase_client()` is
unused. The schema below is a proposal mapped from the planned collection
names and the fields visible in the current Python services. It is not an
executed migration and must be reviewed against the actual Supabase project
export before implementation.

## Proposed Postgres schema

Use UUID primary keys for database entities, UTC `timestamptz` columns,
foreign keys, explicit check constraints, and `created_at`/`updated_at`
timestamps where mutable records exist. Keep Employee IDs as a separate
unique business key. Prefer soft state transitions over destructive deletes
for identity, files, conversations, and audit-linked records.

| Planned collection | Proposed table and important columns | Current code / difference |
|---|---|---|
| `employees` | `id uuid pk`, `employee_id text unique`, `display_name`, `designation`, `court_unit`, `primary_section`, `status`, `classification_ceiling`, timestamps | Current `Employee` is a dataclass in `identity/models.py`; credentials and records are in memory |
| `role_definitions` | `id uuid pk`, `code text unique`, `name`, `description`, `active` | Current `ROLE_ACTIONS` is a Python dictionary |
| `permission_policies` | `id uuid pk`, `role_id`, `action`, `resource_type`, `classification_max`, `conditions jsonb`, `active` | No current table; policy actions are role-to-action only |
| `section_assignments` | `id uuid pk`, `employee_id`, `section`, `additional_charge`, `effective_from`, `effective_to`, `source`, `created_by` | Current `Assignment` has section, dates, and additional-charge flag |
| `sessions` | `id uuid pk`, `employee_id`, `token_hash`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`, `ip_hash`, `user_agent_hash` | Current sessions are a process-local dictionary keyed by SHA-256 token hash |
| `conversations` | `id uuid pk`, `owner_employee_id`, `workspace_id`, `title`, `archived`, `classification`, timestamps | Current records have UUID string, owner, title, archived, timestamps |
| `messages` | `id uuid pk`, `conversation_id`, `owner_employee_id`, `role`, `content`, `sequence_no`, `created_at`, `completion_status` | Current records have conversation, owner, role, content, created time; no sequence/status |
| `files` | `id uuid pk`, `owner_employee_id`, `workspace_id`, `section`, `storage_bucket`, `storage_path`, `original_filename`, `content_type`, `size_bytes`, `sha256`, `extracted_text`, `classification`, `synthetic`, timestamps | Current metadata is in memory and bytes are in local `storage`; no workspace/section/classification |
| `workspaces` | `id uuid pk`, `owner_employee_id`, `name`, `section`, `classification`, `archived`, timestamps | No current implementation |
| `audit_events` | `id uuid pk`, `event_type`, `actor_employee_id`, `resource_type`, `resource_id`, `action`, `decision`, `details jsonb`, `created_at` | Current append-only intent is an in-memory list with event type, employee, details, and timestamp |
| `model_executions` | `id uuid pk`, `conversation_id`, `message_id`, `provider`, `model`, `input_hash`, `output_hash`, `input_tokens`, `output_tokens`, `status`, `error_code`, timestamps | No current implementation; provider usage is always zero in the base helper |
| `tool_executions` | `id uuid pk`, `model_execution_id`, `tool_name`, `input jsonb`, `output jsonb`, `authorized`, `status`, timestamps | No current tool registry or execution record |

Additional tables are likely required:

- `employee_credentials` with one Argon2id password hash per employee,
  `password_changed_at`, `disabled_at`, `failed_attempt_count`,
  `locked_until`, `must_change_password`, and password-reset audit fields;
- `employee_roles` linking employees to role definitions;
- `workspace_members` if workspaces are shared;
- `classifications` or a constrained classification enum;
- an optional `auth_identities` table if Supabase Auth is selected.

Do not store raw passwords, session bearer values, provider secrets, or
database credentials in any table.

## Indexes and invariants

At minimum, add unique indexes on `employees.employee_id`,
`role_definitions.code`, and `(conversation_id, sequence_no)`. Add indexes on
`section_assignments(employee_id, section, effective_from, effective_to)`,
`sessions(token_hash)`, `sessions(employee_id, revoked_at, expires_at)`,
`conversations(owner_employee_id, archived, updated_at)`,
`messages(conversation_id, sequence_no)`,
`files(owner_employee_id, section, created_at)`, and
`audit_events(created_at, event_type, actor_employee_id)`.

Use foreign keys with intentional delete behavior. Enforce valid date ranges,
non-negative file sizes, allowed message roles, allowed statuses, and
classification ordering. Make audit rows append-only with database
privileges and a trigger or restricted write path that rejects
updates/deletes.

## Architecture options and recommendation

### Option A: FastAPI gatekeeper with a restricted server-side database role

The browser calls only FastAPI. FastAPI authenticates the request, evaluates
RBAC/ABAC, queries Postgres and Storage, and calls the AI provider. A
FastAPI uses a least-privilege server-side database role for ordinary
application requests; the browser receives no table credentials. RLS remains
enabled and deny-by-default, and the database role is not granted a bypass
that would make RLS ineffective.

Benefits: one policy authority, no browser data bypass, simple audit
correlation, and a clean boundary for provider secrets. Costs: FastAPI must
implement all authorization and all data paths, and it becomes the primary
availability bottleneck.

### Option B: FastAPI gatekeeper with a restricted database role

FastAPI uses a least-privilege database role or publishable-key client with
server-managed user context, while RLS enforces row scope. Benefits include
defense in depth and smaller blast radius. Costs include more complex JWT or
request-context propagation and a greater risk of policy drift between
backend checks and RLS.

### Option C: Browser Supabase client

The browser uses a publishable key and Supabase Auth/RLS directly. This can
reduce API plumbing for simple CRUD, but conflicts with the stated
FastAPI-only gatekeeper preference and makes AI/tool authorization,
classification, approval workflows, and audit correlation harder to
centralize.

The selected direction is FastAPI as the only gatekeeper, browser never
querying tables, a restricted server-side database role for normal requests,
and RLS enabled deny-by-default. The current code conflicts because it has no
server-side database integration at all and currently has no durable database.
If a service-role key is later required for narrowly scoped administrative
operations, isolate it in a separate privileged client and code path; never
use it for ordinary requests, expose it to the frontend, or store it in
committed files. A Supabase service-role client generally bypasses RLS, so it
must not be described as RLS enforcement for those operations.

## Authentication recommendation

### Supabase Auth with Employee-ID mapping

Supabase Auth provides password lifecycle, token issuance, revocation
primitives, and operational tooling. Because the product uses Employee IDs,
provisioning would create an Auth identity with a non-public email alias or
admin-controlled mapping, then link it to `employees.employee_id`. Self
registration must be disabled. FastAPI would validate the Auth session and
still load the employee and policy context.

Trade-offs: less custom credential code, but email-oriented semantics do not
match Employee IDs directly; mapping and administrator provisioning are
additional concepts; session revocation and account disablement must be
carefully synchronized with employee status and policy checks.

### Custom Employee-ID credentials

Keep the current Argon2id approach, move credential hashes and lifecycle
state into durable tables, and issue opaque server-side sessions with hashed
tokens. Administrators alone create, reset, disable, and revoke accounts.
Add a shared rate limiter, login audit events, session listing/revocation,
password policy, and worker-safe transactions.

Trade-offs: exact Employee-ID UX and full control over provisioning, but the
team owns password reset, recovery, abuse controls, rotation, and session
operations. This is the closer short-term evolution of the current code.

Either option must preserve no self-registration, administrator-only
provisioning, immediate disablement, generic login errors, Argon2id or a
managed equivalent, and durable rate limiting. A decision is required before
schema implementation.

## RBAC and ABAC

The backend policy engine should be the authoritative decision point for
actions such as read, analyse, draft, review, administer, approve, and
submit. It should combine:

- active employee status and assigned roles;
- role-to-action permissions;
- section assignments and effective dates, including additional charge;
- resource owner and workspace membership;
- classification clearance and resource classification;
- explicit approval state and prohibited AI actions.

Every service and future orchestrator tool should call the same policy
engine, with deny-by-default for unknown actions, missing context, inactive
records, and unavailable policy data. The model must receive a reduced,
verified context and must never decide authorization.

RLS requires a reliable database identity mapping. If custom Employee-ID
sessions are retained, FastAPI must establish a trusted request identity for
the restricted database role, or use a narrowly scoped security-definer
function with carefully validated inputs; `auth.uid()` is not automatically
available for a custom cookie session. If Supabase Auth is selected, map
`auth.uid()` to `employees.id` through an explicit identity relation.

RLS should provide defense in depth for row scope: employee-owned
conversations/files, workspace membership, section assignments, active
employee state, and audit visibility. RLS should not be the only place that
implements complex approval or tool authorization because FastAPI must
produce explicit, explainable decisions and audit records. Keep policy
logic testable in Python and make RLS predicates narrow and auditable.

## Storage design

Use private Supabase Storage buckets, not public buckets. Store immutable
originals under a generated path containing employee/workspace/section scope
and a UUID; never use the client filename as the storage identity. Keep
metadata and SHA-256 digest in `files`, and create a new derived object for
each extracted text, comparison, or draft artifact.

FastAPI should validate size, extension, MIME/signature, archive structure,
and extraction result before upload; perform malware scanning in the
deployment environment; and record the scanner result. Serve only short-lived
signed URLs after backend authorization, or stream through FastAPI when
policy context must remain server-side. Storage policies should deny direct
anonymous access. Preserve originals, record retention/deletion policy, and
scope every object by owner, workspace, section, and classification.

## Audit and execution logging

Audit events should be append-only and capture authentication outcomes,
authorization decisions, provisioning, session revocation, file access,
conversation access, provider calls, tool calls, drafts, and approval
transitions. Store actor, action, resource, decision, reason, request
correlation ID, timestamps, and safe structured details. Do not log
passwords, bearer tokens, provider keys, database URLs, or raw sensitive
document content.

`model_executions` and `tool_executions` should link to the conversation and
audit correlation ID, record status and bounded usage/error metadata, and
never allow a model result to mutate official records. Message sequence
allocation, assistant completion state, and execution records should be
transactional or protected with explicit idempotency keys so retries cannot
create duplicates or leave inconsistent completion state. Add the indexes
listed above and consider time partitioning only after measured volume
requires it.

Keep large or sensitive extracted content out of the primary `files` row
when possible. A `file_extractions` or `file_revisions` table/object should
hold versioned extracted text and derivation metadata, while `files` retains
the immutable original metadata and digest.

## Mongo-to-Postgres migration and seed plan

1. Freeze the current synthetic seed contract and export the proposed
   Postgres schema, constraints, RLS, policies, Storage configuration, and
   indexes for review.
2. Create a repository interface matching the services, then implement a
   Postgres/Supabase adapter behind it. Keep the in-memory adapter for unit
   tests.
3. Create idempotent staging tables or use deterministic Employee IDs and
   UUID mappings. Never migrate production or real personal data.
4. Seed `role_definitions`, policies, synthetic employees, roles,
   assignments, and credentials using upserts. Seed the active, expired, and
   disabled assignment/account cases already represented by
   `seed_simulation.py`.
5. Seed only synthetic conversations/files if fixtures are explicitly
   needed; do not upload real documents. Preserve SHA-256 values and mark
   every record synthetic.
6. Refuse the seed command unless `APP_ENV=simulation`; require an explicit
   reset flag for destructive test cleanup; make normal runs safe to repeat.
7. Verify row counts, uniqueness, effective-date behavior, disabled-account
   behavior, owner isolation, RLS denial, signed URL expiry, and audit
   append-only behavior in an isolated Supabase project.
8. Cut over behind a configuration flag, compare read results, then remove
   Mongo settings and dependency only after the Postgres path is proven.
9. Define rollback before cutover: retain a verified backup, record migration
   checksums and row-count comparisons, test restore, and document the feature
   flag reversal and any dual-read discrepancy handling.

The existing standalone seed script cannot populate a later server process
because it writes only to process memory. The migration must solve that
durability issue rather than preserve the current script behavior unchanged.

## Information required before implementation

Please provide or export:

1. Supabase schema SQL, including all tables, constraints, indexes,
   extensions, triggers, and RLS enablement;
2. every RLS policy definition;
3. Storage buckets and object policies;
4. Supabase Auth decision/configuration, if enabled;
5. confirmation that any database or secret key in local configuration has
   been rotated if it was exposed or committed;
6. the desired classification levels and administrator roles;
7. the desired Employee-ID provisioning and password-reset workflow.
