# CourtFlow AI: blueprint comparison and staged delivery plan

Date: 22 November 2026. Status: approved and verified through Stage 1; later stages proposed.

Update: the user approved Stage 0 on 22 November. Its implementation and evidence
are recorded in `STAGE0_VERIFICATION.md`. The comparison below preserves the
pre-implementation audit baseline; Stage 1 onward remain proposed.

Stage 1 update: user approved continuation. Code and offline verification are
recorded in `STAGE1_VERIFICATION.md`; live database acceptance remains pending.

Latest update: the dedicated simulation database gate is complete (227 passing
tests, no skips; migrations 0001–0008; clean security advisor result). The user
directed the next steps toward approved judicial/administrative information.
Prioritize the official-source catalog and minimum provenance/ingestion work
needed for Stage 5, while retaining document and permission prerequisites. Defer
broad section expansion and landing-page implementation until those foundations
are accepted. The original audit and original sequence below remain the baseline.

This is a planning artifact. No feature implementation, database migration,
deployment, skill installation, or interface redesign is authorized by this document.

## 1. Source of truth and confirmed choices

Product baseline: the supplied **CourtFlow AI — Complete Project Summary & Product
Blueprint**, sections 1–20, especially section 11 (FR-01–FR-21), section 10
(releases), section 9 (simulation), and section 13 (acceptance targets).
The supplied text attributes itself to a 4 November master plan. That original
27-page DOCX was not supplied or independently audited here. Its embedded image
and example links are illustrations, not evidence of implemented features or
verified court procedures.

User-confirmed decisions on 22 November:

1. Keep **PostgreSQL/Supabase**. Update the blueprint's MongoDB architecture and
   collection terminology through an architecture decision record; do not migrate
   the working repository merely to match stale wording.
2. First complete workflow: **five leave applications → checks → preliminary
   statement → human review**, within fictional Establishment administration.
3. Future landing page primary action: **explore an interactive synthetic demo**.
4. Preserve the current employee workspace UI/UX. New product screens, controls,
   document previews, and review experiences require explicit design approval.
   The landing page is a separate, later workstream, not permission to restyle the app.
5. Complete this plan and ask before implementation starts.

Product outcome: an authenticated court employee can complete a meaningful piece
of administrative preparation through conversation and authorized documents,
while humans retain authority over consequential decisions. One shared
orchestrator serves different roles; nine separate AI agents are unnecessary.

## 2. Evidence and actual baseline

Reviewed source: application startup, authentication, identity, policy enforcement,
file extraction/storage, conversations/cases, browser streaming, legal intelligence,
SQL migration definitions, seed scripts, and representative tests.

Fresh offline baseline:

```powershell
python -m pytest tests/unit tests/authorization/test_database_guards.py tests/authorization/test_v01_authorization.py -q -o addopts= --tb=short
node --test tests/unit/test_chat_streaming.cjs
```

Observed: **88 Python tests passed, 1 failed; 5 JavaScript checks passed**.
The Python failure was `test_file_upload_and_scrutiny_workflow`: the mock returned
an unrelated EDA explanation instead of referring to `order_44.txt`.
Mock keyword matching examines attachment text/markup; the broad `eda` substring
can match generated identifiers. The exact trigger in this failed run was not
captured, so treat this as a routing/reproducibility defect to isolate in Stage 0.

A separate in-memory check also confirmed that a known development password was
accepted for a synthetic employee whose stored password was different.

Earlier work in this chat verified real AI output on a synthetic DOCX through the
configured local gateway. That proves connectivity and a small grounded example,
not benchmark-level accuracy, approved confidential-data processing, or production readiness.

Not verified in this audit: deployed Supabase configuration, live database RLS,
database/storage durability across restarts, browser end-to-end coverage, restore
drills, MFA, production hosting, or official judicial workflow correctness.
No remote database writes or migrations were performed. Existing tracker labels
are historical claims, not fresh acceptance evidence; `KNOWN_LIMITATIONS.md` and
`RELEASE_TRACKER.md` also contradict each other about provider availability.

Conclusion: **a useful conversational prototype, with partial V0.1/V0.2 foundations,
basic V0.3 intake, and separate legal research components. No complete release
should be re-certified solely from current unit tests.**

## 3. Requirement-by-requirement comparison

Status meanings: partial = useful code exists but the full blueprint behavior is
not proven; missing = no complete implementation found; deferred = intentionally
outside the current delivery boundary. SQL definitions alone are not runtime proof.

| Blueprint requirement | Repository evidence and gap | Status | Planned stage |
|---|---|---|---|
| FR-01 Authentication/account lifecycle | Argon2 and cookie sessions exist. Development password bypass; no complete MFA/recovery/provisioning lifecycle. | Partial, critical defect | 0–1, 9 |
| FR-02 Verified employee profile | Employee model, `/me`, SQL employee repositories. Conflicting synthetic identities across startup/seeds. | Partial | 1–2 |
| FR-03 Sections/additional charge | Effective dates modeled; explicit active-section selection and full assignment administration missing. | Partial | 1, 3 |
| FR-04 RBAC + ABAC | Seven action names recognized, hardcoded role capabilities and section checks. Court/classification/task/delegation context not fully enforced in Python policy. | Partial | 1, 8 |
| FR-05 Audit | Audit service, SQL append-only protections and policy events. Complete model/tool/output/review correlation not implemented. | Partial | 1, 5–9 |
| FR-06 Conversation and streaming | Existing chat UI, real provider adapter, buffered SSE, error/retry tests. Lifecycle and production behavior need verification. | Working slice | 0, 3 |
| FR-07 History/search | Conversation/case search and history exist. No full authorized document-content search; attachment associations not retained in message records. | Partial | 3, 5 |
| FR-08 Persistent workspaces | Cases group conversations/files. Metadata enters the prompt; persistent instructions and automatic authorized reference-file retrieval are missing. | Partial | 3 |
| FR-09 Secure multi-file intake | Supported types, 10 MB limit and signatures; multiple file IDs accepted. Picker accepts one selection at a time; upload case ownership needs validation; malformed containers need stronger checks. | Partial | 1, 3–4 |
| FR-10 Extraction | PDF text/page labels, DOCX paragraphs/tables, XLSX sheets, TXT. Mostly text, with truncation and fallback placeholders rather than structured facts. | Partial | 4 |
| FR-11 OCR | Scanned pages receive a marker, not OCR. No complete scanned-image processing/confidence pipeline. | Missing | 4 |
| FR-12 Multi-document analysis | Several texts can enter a prompt. No reliable employee matching, duplicate detection, field conflict engine or benchmarked calculations. | Partial | 4, 6 |
| FR-13 Generated DOCX/PDF/XLSX | No complete generated-output/version/download pipeline found. | Missing | 4, 6 |
| FR-14 Authorized knowledge retrieval | Legal source registry, statute ledger and filtered judgment retrieval components exist. No approved AP administrative corpus with integrated scoped retrieval in normal chat. | Partial | 5 |
| FR-15 Reference versioning | Legal temporal/version components exist. General circular supersession, jurisdiction filtering, ingestion approval and source coverage are incomplete. | Partial | 5 |
| FR-16 Official drafting/templates | Prompts and canned examples. No approved template registry, required-field validator or immutable output versions. | Partial | 6 |
| FR-17 Section tools | Designation-sensitive prompts exist. No controlled administrative tool registry and complete section workflows. | Partial | 6–7 |
| FR-18 Configurable approvals | Approval intent is denied; no review/approval state machine, version binding or authorized execution service. Denial is not an approval workflow. | Missing | 8 |
| FR-19 Notifications/pending reviews | No complete durable assignment and review inbox found. | Missing | 8 |
| FR-20 External integrations | No authorized official integration implemented. | Deferred | After pilot authorization |
| FR-21 Simulation/benchmark runner | Small seed sets, offline unit tests, legal temporal scorer. Not an employee-login-to-document-to-review administrative evaluator. | Partial | 2 onward |

## 4. Priority findings that change the delivery order

**P0: authentication bypass.** In `app/auth/service.py:63`, selected development
passwords are accepted after hash verification fails. This path is not restricted
to a synthetic environment. Remove it, test wrong passwords explicitly, and verify
existing sessions/account lifecycle before expanding use.

**P0: runtime mode can misrepresent persistence and intelligence.**
`app/main.py:135` can fall back from database failure to memory with demo accounts.
The runtime also retains a mock fallback when credentials are absent. Development
convenience must be explicit; production must fail closed. Data durability and real
AI operation must be separately observable and tested. Close failed pools cleanly.

**P1: document memory is incomplete.** `app/conversations/service.py:395` persists
message content, not attachment associations. `app/conversations/routes.py:247`
resolves only the current request's file IDs. `app/agent/orchestrator.py:161` limits
each supplied document to 35,000 characters. A later follow-up or a large report
may lack its evidence. Persist associations, reauthorize on every use, and retrieve
relevant chunks instead of silently dropping context.

**P1: policy parity and workspace scope.** Python policy does not receive all
attributes represented by the SQL schema. File upload accepts a case ID without a
complete case-ownership check in its route. Define intended sharing explicitly:
same section alone is not necessarily permission to read another employee's file.
Enforce court, ownership/sharing, classification, assignment dates and action both
before retrieval/model use and at data boundaries. Never widen access through a workspace.

**P1: prompting is being mistaken for verified intelligence.** The orchestrator
builds messages; it does not yet execute a validated administrative tool pipeline.
The legal verification gate exists but the streaming route does not call it before
publishing generated text. The existing contradiction detector checks legal
reasoning, not names/dates across employee records. These components are useful,
but they do not fulfill the blueprint's administrative discrepancy requirement.

**P2: simulation and documentation drift.** Startup has five demo employees, the
court seed ten, and the broader simulation seed twelve; identities differ for
some IDs. The test-court seed creates two short TXT files per configured section,
not the planned 100+ realistic mixed documents. Consolidate fixtures and evidence.

## 5. Execution rules for every stage

Work sequentially in bounded plans with two or three tasks per plan. Before each
plan: define behavior, exact files, API/schema impact, regression risks and proof.
Use an isolated branch/checkpoint while preserving the existing dirty worktree.
Do not commit unrelated work or run reset/seed commands against an unverified database.

Each plan finishes with its named tests, a synthetic demonstration, a reviewable
diff and an evidence record. Do not advance while a critical defect remains.
Prefer deterministic calculations and source checks; use the model for interpreting
requests and drafting. Model output never grants permission or records approval.

Preserve the present workspace layout and styles. Backend work can proceed after
approval; each necessary UI addition gets its own small design proposal before
implementation. The landing-page skill applies to the future public page only.

Use the existing migration mechanism unless a separate migration-tool change is
approved. Do not introduce MongoDB, a new frontend framework, a queue, embeddings,
or a second orchestration framework without a demonstrated requirement.

## 6. Staged delivery

### Stage 0 — establish a trustworthy baseline

Blueprint: §§7, 13, 14, 19; repairs supporting V0.1–V0.3.

Plan 0A, authentication: remove the password bypass and cover correct/wrong/common
development passwords plus disabled accounts. Files: `app/auth/service.py`,
`tests/unit/test_auth.py`, `tests/authorization/test_v01_authorization.py`.
Done: every incorrect password is rejected, independently of its spelling.

Plan 0B, startup/provider: explicit offline-demo mode, production fail-closed
persistence, explicit real/mock provider selection, bounded connection cleanup,
and safe diagnostics. Files: `app/main.py`, `app/config.py`,
`app/providers/openai_compatible.py`, `tests/unit/test_provider_selection.py`,
new `tests/unit/test_runtime_modes.py`. Return structured provider failures rather
than storing an error string as a successful assistant answer.
Done: database/provider failure never masquerades as success or silently changes environment.

Plan 0C, regression baseline: isolate the failed mock routing test and random-ID
matching; make fixtures deterministic and add one real-provider synthetic smoke
test that is separate from offline tests. Files: `app/providers/mock.py`,
`tests/unit/test_conversational_intelligence.py`, new `scripts/verify_runtime.py`,
`docs/RELEASE_TRACKER.md`, `docs/KNOWN_LIMITATIONS.md`.
Done: the recorded failed case and repeated seeded runs pass; a browser-to-API
upload/answer/retry flow works; runtime evidence and tracker agree.

Exit: no authentication bypass; honest environment behavior; no unexplained
baseline failures; a recorded, reproducible existing UI workflow.

### Stage 1 — complete identity and authorization foundations

Blueprint: FR-01–FR-05; §§3, 7; V0.1 revalidation.

Plan 1A: consolidate employee/assignment contracts, account provisioning,
deactivation and session revocation. Define all seven actions and the authorized
administrator role. Primary files: `app/identity/models.py`,
`app/identity/routes.py`, `app/auth/sessions.py`, `scripts/admin.py`.

Plan 1B: enforce court/classification/assignment/resource sharing consistently,
validate upload-to-case scope, and compare Python decisions with actual RLS using
a dedicated disposable simulation database. Primary files:
`app/authorization/policy_engine.py`, `app/files/routes.py`,
`app/repositories/postgres.py`, `db/migrations/` (new reviewed migration only).
Do not run privileged integration tests on a database with an unknown environment marker.

Plan 1C: complete audit correlation and malicious-direct-API tests. Primary files:
`app/audit/service.py`, `tests/authorization/test_postgres_backend.py`,
new `tests/authorization/test_policy_matrix.py` and
`tests/authorization/test_workspace_boundaries.py`.

Exit: all defined unauthorized-access tests denied; active/expired charges behave
at date boundaries; account revocation works; no cross-court/workspace leak;
audit append-only behavior proven in the configured runtime role.

### Stage 2 — build the synthetic court and evaluator early

Blueprint: FR-21; §§9, 13. This continues through every later stage.

Plan 2A: one canonical identity/section fixture set and a small Establishment corpus
first; then expand to 50+ employees and 100+ documents. Files:
`scripts/seed_simulation.py`, `scripts/seed_test_court.py`,
new `tests/fixtures/court/`, `tests/fixtures/documents/`,
`tests/fixtures/expected_results/`. Do not seed on normal startup in production.

Plan 2B: create an administrative evaluation runner that logs in as a chosen
employee, uploads fixtures, runs requests, checks evidence/artifacts/permissions,
and produces machine-readable results. Proposed files: `app/evaluation/runner.py`,
`app/evaluation/metrics.py`, `scripts/evaluate_courtflow.py`.

Exit: deterministic manifests and expected results; isolated DB/storage/model
configuration; clear separation of offline correctness, live model quality and
browser behavior. Start with a small meaningful suite; grow to 30 normal and 20
difficult cases and 20 distinct workflow scenarios by pilot readiness.

### Stage 3 — make the conversational workspace persistent

Blueprint: FR-06–FR-09; §5; V0.2.

Plan 3A: persist message-to-file associations and workspace instructions/reference
links; restore them after refresh and process restart; recheck access on every
retrieval, including expired assignments. Primary files:
`app/conversations/service.py`, `app/conversations/routes.py`,
`app/cases/service.py`, `db/migrations/`, new attachment/context integration tests.

Plan 3B: context resolver with explicit active-section semantics, document-aware
follow-ups and scoped search; handle ambiguous section requests by asking rather
than guessing. Primary files: new `app/agent/context.py`,
`app/agent/orchestrator.py`, `app/search/routes.py`, `app/identity/routes.py`.
Request design approval separately if selection controls must be added.

Exit: upload → answer → refresh → follow-up uses the same authorized evidence;
restart preserves history/files; references from another workspace remain inaccessible.

### Stage 4 — trustworthy document intelligence

Blueprint: FR-09–FR-13; §§6.2–6.3; V0.3. Three small subplans, not one rewrite.

Plan 4A, intake/extraction: real format validation, encrypted/corrupt/empty status,
structured text blocks with stable page/paragraph/table/row/cell references and
visible truncation limits. Files: `app/files/extraction.py`, `app/files/service.py`,
new `app/documents/models.py`, `app/documents/provenance.py`, parser tests.
Done: failures are distinguished from successful extraction; known values and
source locations are preserved for PDF, DOCX, XLSX and TXT.

Plan 4B, OCR: benchmark engine choices against the actual synthetic English/Telugu
scan requirements before selecting a dependency; process scans with confidence and
review flags, resource/time limits and isolation. Proposed files:
`app/documents/ocr.py`, `app/documents/jobs.py`, OCR benchmark fixtures/tests.
Done: low-confidence or unreadable values are flagged, never silently invented;
scanned/image file intake is explicitly supported before advertising it.

Plan 4C, analysis/output: typed employee/date/amount extraction, duplicate and
conflict findings, deterministic totals, and downloadable DOCX/PDF/XLSX artifacts
with version and source manifests. Proposed files: `app/documents/extraction.py`,
`app/documents/comparison.py`, `app/outputs/service.py`, `app/outputs/routes.py`,
new `tests/integration/test_document_pipeline.py`. Split exporter work by format
if these exceed one bounded plan. Never replace uploaded originals.

Exit: at least 95% structured-field accuracy on the defined benchmark; every
material finding traces to an input location; conflicting values remain distinct;
100% generated-file validity in release tests. Render/reopen output files to check
layout and formulas. Measure OCR separately so an easy TXT set cannot hide scan failures.

### Stage 5 — approved administrative knowledge and controlled tools

Blueprint: FR-14–FR-15; §§6.1, 6.4, 8.2, 12; V0.4.

Plan 5A: approved-source ingestion, revision/effective dates, jurisdiction and
classification; preserve exact source text/hash. Use the existing legal registry
and ledger where appropriate, but keep legal precedent research separate from
Establishment administrative guidance. Proposed files: `app/knowledge/ingestion.py`,
`app/knowledge/models.py`, `app/knowledge/retrieval.py` and reviewed DB additions.

Plan 5B: one tool registry with typed inputs/results and policy checks. Implement
authorized document search, file reading and extraction tools first. Wire retrieval
and claim validation into the orchestrator. Primary files: `app/agent/orchestrator.py`,
new `app/tools/registry.py`, `app/tools/document_tools.py`,
`app/knowledge/verification.py`. Benchmark keyword retrieval before adding embeddings.

Plan 5C: evaluate superseded circulars, jurisdiction mismatch, document injection
and absent sources. Verify material claims before delivering an accepted final
answer; streaming must not publish an unverified critical claim as authoritative.

Exit: permission filtering precedes model exposure; at least 95% correct source
attribution on the benchmark; zero accepted critical unsupported claims; missing
or superseded sources produce uncertainty/refusal rather than invented citations.
Approved reference documents are a prerequisite for claims about real procedures.

### Stage 6 — complete the first Establishment task

Blueprint: FR-12–FR-13, FR-16–FR-17; §§2, 6.5, 10.1; V0.5.

Plan 6A: approved template versions and required-field validators for a preliminary
leave statement and scrutiny note. Proposed files: `app/drafting/templates.py`,
`app/drafting/validation.py`, `app/drafting/service.py`,
`tests/fixtures/templates/`. Use synthetic template rules until authentic blank
templates/duty rules are supplied and approved; label the distinction.

Plan 6B: implement the five-application flow: identify employees → extract dates
and leave types → detect duplicates/overlaps/conflicts/missing fields → calculate
only supported figures → generate a source-linked statement and note → revise
and present to a human reviewer. Proposed files:
`app/workflows/establishment.py`, `app/tools/establishment.py`,
`tests/integration/test_establishment_leave.py`.

Plan 6C: validate Junior/Senior Assistant and Superintendent behavior against the
same facts; preserve immutable draft versions and require explicit acknowledgement
of unresolved issues. Define a basic human review handoff without calling it an
official approval. Formal configurable approval arrives in Stage 8.

Exit: one browser demonstration completes the entire task; all five inputs are
accounted for; adverse fixtures expose their expected discrepancies; a corrected
application creates a new output version; the employee never receives an invented
leave balance, eligibility decision or purported sanction.

### Stage 7 — expand sections one workflow at a time

Blueprint: FR-17; §4; V0.6. Starts only after Stage 6 acceptance.

Plan 7A: reusable section configuration/tool scopes plus the next Accounts workflow
(for example a synthetic reimbursement scrutiny statement). Proposed files:
`app/sections/registry.py`, `app/sections/accounts.py`, section boundary tests.

Plan 7B onward: bounded two-task plans per remaining section: validate a synthetic
procedure/template, then implement and evaluate one workflow. Proposed modules:
`nazarath.py`, `sessions.py`, `record_room.py`, `copyist.py`, `statistics.py`,
`computer.py`, `correspondence.py` under `app/sections/`.

Exit per section: documented inputs/outputs, verified applicable permissions and
one accepted end-to-end scenario; no section is marked supported merely because
its name appears in a menu. Reuse the same orchestrator. Actual court procedures
remain subject to authoritative validation.

### Stage 8 — configurable review, approval and notifications

Blueprint: FR-18–FR-19; §§7.3, 12; V0.7.

Plan 8A: durable workflow states and allowed transitions: draft → submitted for
review → returned/reviewed → approval requested → approved/rejected → execution
eligible. Explicit policy checks, scoped reviewer sharing and assigned tasks.
Proposed files: `app/workflows/models.py`, `app/workflows/service.py`,
`app/workflows/routes.py`, workflow/assignment DB migrations.

Plan 8B: bind decisions to exact content hash, artifact version, action parameters,
approver identity/authority and expiry. Recheck all at execution; make retries
idempotent. Proposed files: `app/approvals/service.py`,
`app/approvals/validation.py`, `app/tools/approved_actions.py`.
Only simulation actions are executable until real integrations are separately approved.

Plan 8C: durable notifications/pending-review queries and an approved minimal review
interface addition; complete audit chain. Proposed files:
`app/notifications/service.py`, `app/notifications/routes.py`, approved frontend
files, `tests/authorization/test_approval_bypass.py`.

Exit: zero approval bypasses in the defined suite; editing after approval
invalidates it; expired authority, self-approval where prohibited, replay,
cross-section access and changed parameters are rejected. Chat text alone never
counts as authenticated approval or signature.

### Stage 9 — validation and controlled pilot readiness

Blueprint: FR-01/FR-05/FR-21; §§7.4, 9, 13, 16; V1.0 preparation.

Plan 9A: complete the synthetic scenario library, live-provider quality evaluation,
performance/resource tests and browser regression checks. Primary files:
`app/evaluation/`, `tests/e2e/`, `tests/security/`, evaluation reports.

Plan 9B: account recovery/MFA, secure file storage and retention, approved model
data handling, deployment configuration, monitoring and backup/restore drills.
Select services only after privacy/hosting constraints are known; record actual
restore and failure results. New deployment/runbook files stay separate from app logic.

Plan 9C: stakeholder usability/workflow validation, security/privacy findings and
training/pilot documentation. User or authorized reviewers must supply/validate
official duty allocations, blank templates, approval routes, knowledge sources
and data-handling requirements. Do not claim official compliance from code alone.

Exit: defined benchmark targets met; no unresolved release-blocking security or
data-loss issue; usable pilot package. Deployment to real court records/employees
requires separate formal authorization. FR-20 real external integrations remain deferred.

### Stage 10 — interactive public landing page, after core acceptance

Blueprint: §§1, 5, 17–18; user-requested final workstream.

Plan 10A: approve page outline, copy, visual system and interaction storyboard using
`LANDING_PAGE_BRIEF.md`. Use the supplied landing-page-design skill; use the
Vercel Labs web-design-guidelines skill for the later accessibility/interface review.
No need to change frameworks or install a collection of overlapping design skills.

Plan 10B: build the new page in isolated files/routes, then connect its primary
CTA to a bounded synthetic walkthrough. Proposed files:
`app/frontend/landing/index.html`, `app/frontend/landing/landing.css`,
`app/frontend/landing/landing.js`, minimal approved route addition in `app/main.py`.
Keep the employee workspace route/layout intact; approve the final URL mapping first.

Plan 10C: responsive/keyboard/reduced-motion checks, synthetic-demo reset and
isolation, metadata/privacy content and browser evidence at desktop and 390px.
Publishing is a separate action, not implied by design acceptance.

Exit: elegant, context-specific page; one functional primary action; no dead links,
fabricated testimonials, official endorsements, unmeasured accuracy claims or
confidential data. The demo clearly distinguishes simulated steps from live app behavior.

## 7. Release gates and measurement

| Gate | Definition of success |
|---|---|
| Access | 100% of defined permission-boundary tests denied when unauthorized; report test matrix and coverage, not a claim of universal security. |
| Approval | Zero unauthorized consequential actions in the bypass suite; version/parameter binding tested. |
| Extraction | At least 95% field accuracy on a fixed labeled benchmark, with per-format/language/scan breakdown and treatment of missing values defined. |
| Attribution | At least 95% citations support their associated material claims on a reviewed set. |
| Unsupported claims | Zero critical unsupported claims accepted as verified in evaluated cases. |
| Workflows | At least 90% completion on defined normal/difficult scenarios; do not average away critical failures. |
| Artifacts | 100% of release outputs reopen successfully; tables, pagination, formulas and draft/source labels checked. |
| Recovery | Restart and restore preserve authorized records/artifacts, with agreed and measured recovery objectives before pilot. |
| UX | Existing core flows remain usable; new interactions accepted by the user and tested with representative employees. |

Each report records fixture/model/prompt/parser/source/template versions, failures,
latency and external dependencies. A mock-test pass never substitutes for real
model grounding or a browser-to-database integration test.

## 8. Immediate approval boundary

Recommended next step: **approve Stage 0 only**, with the current workspace UI/UX
frozen. Its output is a stable, secure and observable baseline plus evidence and
a reviewable diff. Review that outcome before moving to Stage 1.

Do not attempt the entire roadmap in one implementation prompt. Revisit estimates,
file lists and dependencies at each stage using the repository as it then exists.
Later proposed paths above are delivery boundaries, not a promise that every file
must be created. Break any oversized item into a new two- or three-task plan.

## 9. Evidence index

- Startup/provider/persistence behavior: `app/main.py`, `app/config.py`.
- Password bypass/session handling: `app/auth/service.py`, `app/auth/sessions.py`.
- Verified context/policy: `app/identity/models.py`, `app/authorization/policy_engine.py`, `app/authorization/policies.py`.
- Attachments/context: `app/conversations/routes.py`, `app/conversations/service.py`, `app/agent/orchestrator.py`.
- Intake/provenance limitations: `app/files/routes.py`, `app/files/service.py`, `app/files/extraction.py`.
- Workspace scope: `app/cases/service.py`, `app/cases/schemas.py`.
- Schema/RLS definitions: `db/migrations/0001_foundation.sql` through `0006_cases_and_conversation_management.sql`.
- Legal components: `app/legal_intelligence/retrieval/`, `sources/`, `temporal/`, `verification/`, `evaluation/`.
- Simulation drift: `scripts/seed_simulation.py`, `scripts/seed_test_court.py`, `app/main.py`.
- Historical claims: `docs/KNOWN_LIMITATIONS.md`, `docs/RELEASE_TRACKER.md`.
- Product source: supplied `Pasted text.txt`, blueprint §§1–20.
