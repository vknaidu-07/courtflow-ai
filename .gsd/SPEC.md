# Attachment submission repair

Status: FINALIZED

Restore file-backed chat submissions without changing the existing UI or UX.
Preserve section authorization, supported upload formats, and unrelated local changes.

Acceptance: the application starts with an in-memory database; uploaded DOCX
paragraphs and tables reach the chat provider; streamed responses survive network
chunk boundaries; generation failures terminate cleanly and retain attachments for retry.

Runtime AI selection must honor configured credentials in development and with
in-memory persistence. Explicit test database/provider injection remains offline.
Verify real document-grounded output through the configured local AI endpoint.

## Stage 0 — approved 22 November 2026

Status: FINALIZED

Remove development-password authentication bypasses; make in-memory demo storage
explicit; fail closed on runtime database failure; distinguish live, unavailable
and explicitly selected mock providers. Return sanitized provider error events
without persisting them as successful replies. Stabilize attachment routing tests
and verify existing browser/API behavior. Preserve current UI/UX and unrelated edits.

## Stage 1 — approved continuation

Status: FINALIZED

Implement verified identity administration, authority-change session revocation,
court/classification/ownership/explicit-section-share checks, upload case validation,
and correlated authorization audit. Prepare additive SQL changes and guarded
integration tests. Never run database writes until TEST_DATABASE_URL identifies a
dedicated simulation database. Preserve the existing frontend and unrelated edits.
