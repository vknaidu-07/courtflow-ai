---
status: resolved
trigger: "Attached DOCX submission shows Could not send instruction: Failed to fetch"
updated: 2026-11-22
---

## Evidence
- Initial upload regression run failed at import: create_app seeded demo cases
  before app.state.case_service existed (AttributeError).
- Startup demo cases also omitted owner_id, causing case listing/search to fail.
- Browser stream reader parsed each transport chunk independently and discarded
  incomplete JSON; it also cleared pending files without restoring them on failure.
- Exceptions inside the streaming generator were unhandled after response headers.

## Resolution
- Follow-up root cause: real AI was enabled only with PostgreSQL. Development
  mode selected MockProvider even with valid AI credentials. Runtime provider
  selection now honors those credentials independently of persistence.
- Initialize all application services before demo seeding; supply demo case owners.
- Buffer complete SSE frames and preserve streaming UTF-8 decoding across chunks.
- Return explicit generation errors and detect interrupted streams.
- Retain the instruction and attachments after failure; release the sending state.
- No HTML, CSS, layout, or control changes.

## Verification
- Live AI synthetic DOCX test: five document facts extracted correctly; no canned
  memorandum. Configured AI endpoint and chat request both returned HTTP 200.
- Provider-selection regression tests cover runtime configuration, offline
  database injection, and explicit provider priority.
- python -m pytest tests/unit -q --tb=short: exit 0, full unit suite passed.
- Focused upload and chat suite: 9 passed, exit 0.
- node --test tests/unit/test_chat_streaming.cjs: 5 passed, exit 0.
- node --check app/frontend/scripts/app.js: exit 0.
- DOCX API test confirms paragraph/table values reach a recording provider and
  the response ends with a done event. Tests use a synthetic report, not the
  user's original file, and do not contact the external AI provider.
- Windows sandbox blocks asyncio's local socket pair; Python API tests passed
  outside the sandbox. Initial blocked test processes were stopped.
- Existing unrelated changes remain. Repository-wide whitespace checking reports
  pre-existing blank EOF lines in unrelated legal-intelligence files.
