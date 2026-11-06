# Security notes

The browser talks only to FastAPI. The server uses the restricted
`courtflow_app` role for ordinary requests; privileged migration credentials
are never loaded by the application. Supabase `anon` and `authenticated`
roles receive no table access.

Every application table enables and forces row-level security. Owner-scoped
policies use the trusted transaction-local `app.employee_id` set after
FastAPI authenticates a session. An unset identity matches no owner rows.
RLS is defense in depth: Python remains the authoritative policy engine for
status, roles, sections, classifications, and action decisions. RLS does not
protect against privileged roles such as `service_role` or `postgres`, so the
running server must never use those roles.

Audit events are append-only through database privileges and triggers.
Session and login-backoff state is durable and stores only token or identity
hashes. The schema and integration security checks still require execution
against an isolated Supabase/Postgres project; no remote database was
contacted as part of this change.
