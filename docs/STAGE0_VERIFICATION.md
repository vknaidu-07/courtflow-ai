# Stage 0 stabilization evidence

Date: 22 November 2026. Scope: approved Stage 0 only.
Status: implementation complete; automated/API verification passed, browser
login and live-response rendering verified. Browser file-picker automation was
inconclusive; do not interpret the screenshot as a browser upload test.

## Changes

- Removed all special-case development password acceptance after hash failure.
- Added explicit `DEMO_MODE` and `AI_PROVIDER` configuration. Local ignored `.env`
  now explicitly selects demo memory storage and retains the configured real AI.
- Runtime database failure stops startup without silently switching storage.
  Failed pools and runtime-owned pools are closed; production rejects demo/mock modes.
- Missing AI credentials select an unavailable provider rather than canned replies.
- Added `/health` reporting safe storage/provider mode, without credentials.
- Provider HTTP, connection, timeout, malformed, empty and incomplete-stream failures
  produce safe error codes/events; failed replies are not persisted as success.
- Mock intent routing ignores attachment identifiers/document instructions and
  uses a whole-word EDA check, addressing the random-ID routing failure.
- Added a separate opt-in live synthetic DOCX smoke script and updated runtime docs.
- No employee workspace HTML, CSS or frontend JavaScript was changed in Stage 0.
  Earlier worktree edits and unrelated legal-intelligence changes were preserved.

## Reproduction and regression

Before removal: the new authentication regression run reported four failures:
all four known development passwords were accepted against a different stored
password. After removal: all six authentication tests passed.

```powershell
python -m pytest tests/unit tests/authorization/test_database_guards.py tests/authorization/test_v01_authorization.py -q -o addopts= --tb=short
```

Result: **120 passed**, one existing PyMuPDF `fitz` deprecation warning.
This includes offline policy/API tests; it does not exercise a live PostgreSQL database.

```powershell
node --test tests/unit/test_chat_streaming.cjs
```

Result: **5 passed**. Split JSON/UTF-8 frames, error events and attachment retention
after network/generation/interruption failures are covered.

```powershell
python -m scripts.verify_runtime --live
```

Final result: exit 0. Runtime health:

```json
{"status":"ok","demo_mode":true,"storage":"memory","provider":"live"}
```

The running API accepted a synthetic employee login and DOCX upload, and the real
AI returned BFS, 137 mazes, 129 solved, 2.7 seconds and no diagonal movement. The
stream ended successfully. The smoke conversation was soft-deleted and its
session logged out; only synthetic uploaded data remains in demo storage.

During setup, a first smoke attempt lost its session during development reload.
A later attempt verified the answer but exposed a Windows console encoding error
in the smoke script's final status line. That output issue was corrected; the
final run passed without either failure.

## Browser evidence

Using the existing in-app browser at `http://127.0.0.1:8000/`:

- Synthetic employee login succeeded with verified Junior Assistant/Establishment context.
- File-picker automation stalled; no browser upload success is claimed.
- The long automation interruption expired the idle session; the server rejected
  the stale submission. The existing composer preserved the instruction and unlocked.
- After refresh/login, a synthetic five-fact request produced the five correct
  points in the existing UI and returned the button to Send instruction.
- Screenshot: `storage/stage0-browser-verification.jpg`. This captures a
  text-based synthetic request. The DOCX upload path is verified separately by
  the real HTTP smoke script and offline extraction tests.

## Remaining boundaries

- Memory-mode history/sessions/metadata disappear on server restart. This is now
  explicit, not a silent fallback. Durable PostgreSQL and live RLS validation are Stage 1.
- No remote DB migrations, production deployment, frontend redesign or landing
  page implementation occurred. Existing baseline modifications remain uncommitted.
- OCR, persistent document follow-up context, approved administrative templates,
  versioned outputs and formal approval workflows remain scheduled in the roadmap.
