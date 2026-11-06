# Database migrations

Migrations are ordered by their numeric filename and are applied by
`python scripts\migrate.py`. The command requires `MIGRATION_DATABASE_URL` and
an `APP_ENV` of `simulation`, `development`, or `production`; it never runs
from application startup.

Each applied SQL file is recorded in `schema_migrations` with a SHA-256
checksum. The runner refuses to continue if an already-applied file changes.
Do not edit applied migrations. Create the next numbered migration instead.

Gate 1 deliberately has no automatic rollback. Before applying to a
non-simulation database, take a backup or snapshot. For a throwaway simulation
database, the reviewed rollback is:

```sql
DROP TABLE IF EXISTS file_extractions, files, messages, conversations,
    audit_events, login_attempts, sessions, section_assignments,
    permission_policies, employee_roles, role_definitions,
    employee_credentials, employees, environment_marker, schema_migrations
    CASCADE;
DROP FUNCTION IF EXISTS prevent_audit_mutation();
DROP FUNCTION IF EXISTS classification_rank(text);
```

Run the rollback only in reverse migration order, after confirming the target
is disposable. It removes all CourtFlow tables and synthetic data.
