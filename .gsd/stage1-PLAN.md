# Stage 1 identity and resource authorization

Approved: user continuation after Stage 0, 22 November 2026.

1A: verified identity/profile validation, scoped administrator APIs and durable
session revocation when account status, roles or assignments change. Verify wrong
actor, cross-court, expired and re-enabled-session behavior.

1B: centralized resource decisions for court, classification, owner and explicitly
section-shared files; validate case ownership before writing upload bytes; persist
scope metadata in both backends and prepare reviewed additive RLS migration.

1C: request audit correlation and boundary matrices; require TEST_DATABASE_URL,
simulation marker and actual non-bypass runtime role in PostgreSQL integration
tests. Run offline regressions while the user supplies the test database.

No frontend modifications. No hosted project creation or migration application to
the currently inactive configured project. Do not label Stage 1 complete without
live migration/RLS evidence. Preserve all earlier worktree modifications.
