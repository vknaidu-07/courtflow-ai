# CourtFlow AI — Master Implementation Plan

**System:** Judicial Workflow Intelligence Platform  
**Target Environment:** Sri Venkateswara District Court (Synthetic Digital Test Institution)  
**Architecture:** Python 3.12 + FastAPI + PostgreSQL (Supabase RLS) + Vanilla JS/CSS  
**Status:** V0.1 Accepted; V0.2 In Progress  

---

## 1. Architectural Principles & Invariants

1. **Conversation-First Working Surface**: The conversational thread is the primary canvas; employees instruct in natural language without memorizing technical commands.
2. **Unified Adaptive Agent**: A single central orchestrator serves multiple judicial sections, dynamically adapting system context and available tools to the authenticated employee's verified designation and permitted sections.
3. **Approval-First Autonomy**:
   - **Category A (Read-only analysis)**: Summaries, comparisons, extractions, searches proceed directly.
   - **Category B (Draft preparation)**: Letters, office notes, memoranda are clearly watermarked as working drafts.
   - **Category C (Consequential actions)**: Official submission, dispatch, record alteration, or statutory actions strictly require explicit human review and an authenticated approver.
4. **Strict Permission Boundaries**: Deny-by-default RBAC and ABAC. RLS in PostgreSQL and policy evaluation in Python block cross-section file access and unauthorized approvals.
5. **Traceability & Source Provenance**: Every extracted fact, figure, and drafted reference must cite its underlying source (file, page, section, sheet). Missing data is flagged, never hallucinated.
6. **Provider Independence**: AI capabilities are isolated behind a provider-neutral interface with rate limiting, retries, streaming, and graceful error reporting.

---

## 2. Release Roadmap: V0.1 through V1.0

```mermaid
flowchart TD
    V01["V0.1: Foundation & Identity (ACCEPTED)"] --> V02["V0.2: Conversational AI Workspace (IN PROGRESS)"]
    V02 --> V03["V0.3: Document Intelligence Engine"]
    V03 --> V04["V0.4: Judicial Knowledge & Legal Precedent"]
    V04 --> V05["V0.5: Administrative Work Agent (Establishment)"]
    V05 --> V06["V0.6: Multi-Section Intelligence"]
    V06 --> V07["V0.7: Approval & Controlled Workflows"]
    V07 --> V10["V1.0: Validated District Judiciary Pilot"]
```

---

### Release Milestones

#### V0.1 — Foundation and Identity (ACCEPTED)
- **Scope**: Argon2id password hashing, secure session management, brute-force backoff, RBAC/ABAC policy engine, effective-dated additional charges, PostgreSQL RLS migrations `0001`–`0004`, append-only audit triggers, and synthetic test court seed (10 employees).
- **Verification Evidence**: 28/28 unit and authorization tests passing; live Supabase RLS and trigger mutation rejection verified.

#### V0.2 — Conversational AI Workspace (ACTIVE)
- **Objective**: Fix the generic disclaimer defect, bridge document attachments into the AI agent, and provide real LLM responses with intent routing and SSE streaming.
- **Scope**:
  1. **Provider Adapter**: Implement `OpenAICompatibleProvider` supporting FreeLLMAPI / OpenAI / Gemini endpoints with streaming, timeout handling, and fallback error reporting.
  2. **File-to-Conversation Bridge**: Update `MessageCreate` schema and UI composer to associate uploaded file IDs with conversational messages.
  3. **Agent Orchestrator**: Build dynamic context builder that injects untrusted document text boundaries (`<document name="...">...</document>`) into prompt context.
  4. **Intent Classifier**: Categorize requests (greetings, document summaries, field extraction, administrative drafting, general Q&A, approval attempts).
  5. **Internal Tools Foundation**: Implement `read_uploaded_file`, `summarize_document`, and `extract_document_fields`.
  6. **UI Refinement**: Show attachment chips in composer, upload progress, retry actions, and message formatting.
- **Acceptance Criteria**:
  - Greeting gets a natural, brief response (no disclaimer).
  - "Summarize this resume" with an attached DOCX extracts and summarizes the actual resume contents.
  - Asking follow-up questions retains document context without re-uploading.
  - Approval attempts by junior staff are intercepted, denied, and audited.

#### V0.3 — Document Intelligence Engine
- **Scope**: Multi-file processing, structured field extraction (dates, employee IDs, monetary amounts), document comparison, duplicate application detection, spreadsheet table parsing and formula validation, split-pane document preview panel with source page references, and export to DOCX/PDF.
- **Acceptance Criteria**: Side-by-side comparison of 3+ files identifies real discrepancies; source citations link directly to specific pages or rows; original documents remain immutable.

#### V0.4 — Judicial Knowledge & Legal Precedent
- **Scope**: Andhra Pradesh Acts, codes, civil/criminal court rules, circulars, and judgments index. Provision picker supporting multi-Act, multi-section queries with **ALL-selected-provisions** matching rule. AP High Court first, followed by Supreme Court of India.
- **Acceptance Criteria**: Unsupported legal citations are strictly rejected; retrieved citations display case title, court, date, and verified extracted passages.

#### V0.5 — Administrative Work Agent (Establishment)
- **Scope**: First end-to-end section workflow centered on Establishment: leave application scrutiny, attendance statements, increment checking, transfer proposals, draft office notes, and preliminary reports with missing-information alerts.
- **Acceptance Criteria**: Synthetic clerk uploads 5 leave applications; agent flags missing enclosures, detects duplicate dates, prepares a structured statement, drafts an office note, and queues it for review.

#### V0.6 — Multi-Section Intelligence
- **Scope**: Expansion to Accounts, Nazarath, Sessions, Central Record Room, Copyist, Statistics, and General Correspondence. Section-specific toolsets, terminology, and workflows. Active section switching for additional-charge employees.
- **Acceptance Criteria**: Cross-section file reads remain strictly isolated; additional-charge employees can switch active section context; section tools execute within permission scope.

#### V0.7 — Approval & Workflow Intelligence
- **Scope**: Controlled workflow engine with multi-stage review assignments, approval requests, approver identity verification, action previews, immutable audit logs, and approval invalidation on draft modification.
- **Acceptance Criteria**: Approval cannot be granted by chat or unauthorized roles; approving an action logs tamper-evident audit records; modified drafts require re-authorization.

#### V1.0 — Validated District Judiciary Pilot
- **Scope**: End-to-end security audit, data protection controls, backup/restoration validation, deployment guides, user training manuals, synthetic benchmark scoring across all 20 difficult test cases.
- **Acceptance Criteria**: 100% blocked unauthorized access, 0 approval bypasses, ≥95% structured extraction accuracy, and formal authorization verification before production readiness.

---

## 3. Immediate Action Plan (V0.2 Implementation Steps)

1. **Step 1: Configuration & Settings**: Add `free_llm_api_key`, `free_llm_base_url`, `free_llm_model` to `app/config.py`.
2. **Step 2: Provider Adapter**: Implement `app/providers/openai_compatible.py` with async SSE streaming and error reporting.
3. **Step 3: Conversation Schemas & Services**: Update `MessageCreate` to accept `file_ids: list[str] = []`; update `app/conversations/service.py` to link files to messages.
4. **Step 4: Orchestrator Context Injection**: Update `app/agent/orchestrator.py` to fetch document text for attached files, format it into untrusted delimiters, and route user intent.
5. **Step 5: Frontend Experience**: Enhance `app/frontend/scripts/app.js` and `index.html` to track attached files, display chips, send `file_ids`, and render markdown responses.
6. **Step 6: Automated Verification**: Add tests verifying:
   - Greeting responds naturally.
   - Document summarization reflects real extracted text.
   - Follow-up retains document context.
   - Provider errors surface gracefully.

