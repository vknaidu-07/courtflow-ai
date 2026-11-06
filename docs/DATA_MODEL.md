# CourtFlow data model

The database schema is defined by the ordered SQL files in
[`db/migrations`](../db/migrations). The FastAPI server uses `DATABASE_URL`
with the least-privilege `courtflow_app` role. Migration, seed, and
administrative commands use `MIGRATION_DATABASE_URL` only.

The first milestone stores identity, credentials, roles, policies,
effective-dated section assignments, sessions, login backoff, audit events,
conversations, messages, file metadata, and extraction versions. File bytes
remain behind the local `FileStorage` boundary. Workspaces, model executions,
tool executions, chunks, workflows, and approvals are intentionally deferred.

Employee IDs are unique business identifiers; database entities use UUID
primary keys. Classification is ordered `INTERNAL < RESTRICTED <
CONFIDENTIAL`. Passwords and bearer tokens are never stored in plaintext.
