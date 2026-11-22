# Stage 1 identity and resource access contract

Status: implemented and tested offline and on the dedicated CourtFlow Simulation
PostgreSQL database. Migrations 0007–0008 are applied; all four live database tests
pass and the security advisor reports no findings. No frontend redesign.

## Identity

Authenticated profiles are loaded from the trusted repository, never from claims
in conversation or uploaded documents. Court, designation, primary section,
roles, classification ceiling and dated assignments form the verified context.
Profile responses and model context use the same policy clock for assignment dates.
Additional charges require an expiry date. Date boundaries are inclusive.

The seven action names remain read, analyse, draft, review, submit, approve and
administer. Offline roles use `ROLE_ACTIONS`. PostgreSQL profiles load effective
grants from active role definitions and permission policies. An empty persisted
grant set denies access; it never falls back to role-name defaults. Unsupported
nonempty policy conditions are excluded until an explicit evaluator supports them.
No current role is granted submit/approve; those workflows remain Stage 8.

`system_administrator` permits read/administer and does not implicitly authorize
document drafting or access to every court document. Existing CAO capabilities
remain explicit in the role matrix. Administrator scope stays within the actor's
court and cannot grant classification clearance above the actor's ceiling.

## Resource decisions

All applicable checks must pass: active account, permitted action, court match,
classification clearance, current section assignment and ownership/sharing scope.
Unknown classifications and access scopes are denied.

Files default to `access_scope=owner`. Same-section membership alone does not grant
another employee access. A trusted `access_scope=section` permits read/analysis/draft
use only when court, classification, role and section checks still pass. No upload
form field or model instruction can change that scope. A future sharing UI/API
requires its own authorized implementation.

Legacy records without court metadata may resolve it from a verified owner in the
local backend. SQL migration 0007 backfills court metadata from employee records;
unresolvable court context is not readable under the prepared policies.

Upload-to-case validation happens before reading/writing bytes. The case must be
owned, accessible and in an assigned section; the file inherits that section.
Denied/missing attachments reject the message before user-message persistence or
model use, rather than silently omitting the document. Search/list endpoints filter
resource scope, and conversations in a case recheck the case's access.

## Identity administration

The existing interface is unchanged. Authenticated backend endpoints:

| Endpoint | Purpose |
|---|---|
| `POST /admin/employees` | Provision a same-court employee with known roles and a hashed password |
| `GET /admin/employees/{id}` | Read a same-court profile as an authorized administrator |
| `PATCH /admin/employees/{id}` | Update profile/status/roles/clearance/dated assignments |
| `POST /admin/employees/{id}/revoke-sessions` | Revoke the employee's active sessions |

Ordinary employees cannot use these endpoints or edit their own verified identity
through `/me`. Courts cannot be changed through the profile payload. Self-changes
to an administrator's authority require another administrator. Only an existing
system administrator may delegate that role. Invalid dates, unknown roles, null
identity fields and missing additional-charge expiry dates are rejected.

Profile changes revoke current sessions. Re-enabling an account does not revive
old sessions. Persistent session records are refreshed for every request, so a
revocation by another worker is not defeated by a local cache. PostgreSQL identity
saves revoke sessions in the same transaction. Profile-only saves do not overwrite
credentials, including a concurrent password reset.

The privileged local operator CLI is restricted to a database marked simulation
and synthetic target accounts. It accepts passwords through protected prompts,
not command arguments; it records operator changes and revokes affected sessions.
It is a simulation setup tool, not a production administration interface.

## Audit and database boundaries

Each request receives a server-generated `X-Correlation-ID`; authorization and
identity events carry it. Audits contain decision/resource metadata and changed
field names, not passwords or document contents. SQL append-only audit enforcement
must still be demonstrated against the supplied test database.

Runtime database preflight rejects superuser/BYPASSRLS roles, mismatched environment
markers and a database missing migration 0007. Migration preflight checks existing
markers before any metadata/DDL write. Integration tests use only TEST_DATABASE_URL,
never silently DATABASE_URL, and require a simulation marker, a non-bypass role
and the Stage 1 migration. Their test changes are rolled back.

Migration 0007 enforces private file defaults, scoped read/write RLS, constrained
identity administration and case-link validation. Existing unbounded additional
charges are excluded from access checks; their new expiry constraint is NOT VALID
for legacy rows until those rows are reviewed. SQL execution, policy behavior and
security advisors were checked separately from offline tests. See STAGE1_VERIFICATION.md.

The FastAPI server is the trusted identity boundary for the custom session model.
Database credentials and the employee-context setting must remain server-only.
Lookup/session tables remain service-facing; this is not a browser Data API policy.
Tool-specific semantic authorization, shared review tasks, MFA/recovery, official
approvals and production security assessment remain later roadmap work.

References: [Supabase RLS guidance](https://supabase.com/docs/guides/database/postgres/row-level-security)
and the repository's blueprint requirement matrix in BLUEPRINT_GAP_ANALYSIS_AND_ROADMAP.md.
