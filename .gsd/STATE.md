# Attachment repair — 2026-11-22

## Stage 1 — code implemented, database verification pending

User approved continuation. Added scoped identity administration, dated authority
validation, cross-worker session revocation, private file defaults and explicit
sharing/court/clearance checks, case-upload validation and audit correlation.
Migration 0007 is prepared, not applied. Runtime/migration/test preflights fail
closed on privileged roles or wrong environment. Existing UI is untouched.

Final suite: 223 passed, 4 live PostgreSQL tests skipped; 5 JS checks passed.
Local real-AI DOCX and synthetic identity lifecycle HTTP checks passed. See
docs/STAGE1_VERIFICATION.md and docs/PERMISSION_MODEL.md.

User will provide a dedicated simulation TEST_DATABASE_URL. It remains unset;
the currently configured Supabase project is inactive and was not modified.
Matching migration credentials must identify the same simulation target. Do not
apply migration 0007 to the old target or mark Stage 1 complete without live proof.

## Stage 0 — approved and implemented

Removed development-password bypass; explicit demo/mock configuration; runtime
database fail-closed and pool cleanup; safe provider errors; deterministic mock
document routing; health diagnostics and opt-in live synthetic smoke script.
120 offline Python tests and 5 frontend checks pass. Live DOCX API smoke passes.
Browser login/response rendering verified; browser file-picker automation remained
inconclusive. Screenshot and full evidence: docs/STAGE0_VERIFICATION.md.
UI/UX unchanged. No production or live database changes. Stage 1 has not started.

Completed startup/service ordering and demo ownership corrections, buffered chat
stream handling, generation error events, and attachment retention after failure.
Preserved the existing interface and unrelated worktree changes.

Verification: full unit suite and five frontend checks pass. See DEBUG.md.
Follow-up: runtime AI was incorrectly conditional on PostgreSQL, causing canned
mock answers in development despite configured credentials. Selection now honors
runtime credentials with either persistence backend; explicit test injection stays
offline. A live synthetic DOCX request through the configured AI service correctly
returned BFS, 137 mazes, 129 solved, 2.7 seconds, and no diagonal movement.
The backend reloaded successfully and GET / returned 200. The user's original
report was not used in verification.
