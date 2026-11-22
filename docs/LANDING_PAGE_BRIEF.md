# CourtFlow AI: future landing page brief

Date: 22 November 2026. Status: PROPOSED — NO DESIGN OR BUILD STARTED.
Depends on the core acceptance stages in `BLUEPRINT_GAP_ANALYSIS_AND_ROADMAP.md`.

## Purpose and audience

Explain CourtFlow to court administrative staff, supervisors and potential pilot
reviewers, using a concrete synthetic Establishment task. The user confirmed that
the primary action should be **explore an interactive synthetic demo**.

This page will be a separate public presentation of the product. It does not
replace or restyle the existing employee workspace. Its URL and relationship to
login must be approved before routing changes. Initial assumption: a separate
`/about/` route; the existing `/` workspace remains intact until another mapping
is explicitly chosen.

Do not imply official government affiliation, approval, judicial decision-making,
or production readiness. The fictional Sri Venkateswara District Court must be
identified as a synthetic environment. The blueprint's target metrics are not
achievements and must not be advertised as achieved.

## Skills and how they will be used

1. **Supplied landing-page-design skill:** page structure, focused CTA, concrete
   copy, typography/spacing tokens, deliberate motion and complete interaction states.
   Local source:
   `C:/Users/kushw/Downloads/ai-design-skills-main (1)/ai-design-skills-main/skills/landing-page-design/SKILL.md`.
   Upstream: https://github.com/elayadesign/ai-design-skills/blob/main/skills/landing-page-design/SKILL.md
2. **Vercel Labs web-design-guidelines:** later accessibility and interface review,
   using the skill's bundled, pinned guidelines. Discovered and reviewed the skill
   entry; no installation or audit has been performed.
   https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines
3. **Existing verification practices:** browser evidence, mobile/keyboard checks,
   and a tested synthetic-demo path before declaring completion.

No new framework is justified just by these skills. Use the current HTML/CSS/JS
stack unless an explicit design requirement proves otherwise. Review any skill
before use and preserve the user's instructions as higher priority. Do not apply
the supplied skill's broad dashboard scope to the protected employee workspace.

## 1. Page outline

1. Compact navigation: product, workflow, safeguards, FAQ; one primary demo CTA.
2. Hero: product statement, concise explanation and an interactive product scene.
3. A concrete problem: five applications, scattered details, repeated checking.
4. Three practical benefits: inspect evidence, find conflicts, prepare a reviewable draft.
5. Interactive workflow demonstration, with clearly marked synthetic records.
6. A restrained two-line statement: AI preparation and human authority.
7. What changes by role: Junior Assistant, Senior Assistant, Superintendent.
8. Safeguards and product status: authorized access, sources, draft status, human review.
9. FAQ and final demo CTA; privacy/terms/contact and status details in the footer.

Avoid a wall of feature cards. Use a few composed document and conversation scenes
that explain the actual work. Public feature claims must match accepted stages.
If a feature is still planned, label it planned or omit it from the live page.

## 2. Hero copy

Eyebrow: **CourtFlow AI · Judicial workflow intelligence**

Headline:

**From court documents**  
**to work ready for review.**

Subheadline:

Prepare statements, examine discrepancies and draft administrative documents in
one conversation, with assistance shaped by verified responsibilities.

Primary CTA: **Explore the synthetic demo**

Proof/status line:

**A fictional court environment. Human review remains central.**

Hero visual: a polished representation of the existing conversation-first product
showing five synthetic leave applications, one detected discrepancy and a draft
statement. Actual screenshots can be used only after the feature works and the
capture contains no confidential data. Mark illustrative visuals as previews.

## 3. Benefits

- **Keep the evidence connected.** Trace extracted details and findings to their
  source documents and locations.
- **See what needs attention.** Identify missing fields, overlapping dates and
  conflicting records before preparing a statement.
- **Prepare work for review.** Produce a structured draft that a responsible
  employee can inspect, correct and route.
- **Work within verified responsibilities.** Tailor available information and
  actions to the authenticated employee's authorized context.

These describe intended validated behavior. Each becomes public product copy only
after its corresponding stage passes. No invented time savings or accuracy figures.

## 4. How it works

1. **Bring the documents together.** Add the authorized applications and state the task.
2. **Inspect the findings.** Check extracted details, source references and flagged issues.
3. **Review the draft.** Correct the preliminary statement and proceed through the authorized review process.

## Interactive demonstration specification

Use one coherent story matching the first accepted workflow, rather than several
unrelated animations. Every interaction must change something useful.

| Interaction | Visitor sees | Boundary |
|---|---|---|
| Open the demo | Five synthetic applications and a plain-language task | No real credentials or user uploads |
| Select an application | Its extracted fields and document/page reference | Fictional records visibly marked |
| Inspect a discrepancy | Two conflicting source values, neither silently chosen | Distinguish a finding from a final decision |
| Switch demonstration role | Different task framing and permitted review options | An illustration of roles, never a grant of real permissions |
| Prepare the example statement | Structured draft using the five applications | Precomputed sample unless a separately isolated demo backend is approved |
| Show human review | Review responsibility and unresolved issues | No simulated button portrayed as statutory approval |
| Reset | Original sample state | Clear and repeatable |

Default implementation: a lightweight, deterministic, labeled synthetic walkthrough.
It avoids live model cost, visitor prompt injection, state pollution and misleading
permission changes. If a live public AI demo is later requested, it needs isolated
accounts/storage, fixed inputs, rate limits and an approved data-processing boundary.

Optional motion: documents gather into a statement; the active source receives
subtle emphasis; findings appear as the visitor advances. Motion supports the task
sequence. No auto-playing decorative courtroom spectacle or scroll hijacking.

## 5. FAQ draft

**What is CourtFlow AI?**  
A conversational assistant for preparing and reviewing District Judiciary
administrative work, using documents and verified employee context.

**Does it make judicial decisions?**  
No. Judicial and statutory decisions remain with authorized people.

**Is the demonstration using real court records?**  
No. It uses fictional employees and documents marked as synthetic.

**Can every employee view every document?**  
Access is intended to follow verified assignments and resource permissions. The
demo illustrates those boundaries; the live product must enforce them on the server.

**What happens when documents disagree?**  
The workflow flags conflicting values and their sources for human verification.
It should not silently decide which employee record is correct.

**Does a generated draft count as approval?**  
No. Drafts and authenticated approval decisions are separate. Official actions
require the authorized workflow and applicable human authority.

**Can I upload confidential documents to the public demo?**  
No. The planned public demonstration uses supplied synthetic examples only.

**Is this an officially deployed court system?**  
Do not claim that. State the actual accepted development or pilot status at publication.

## 6. SEO and publication

Keep previews and staging `noindex`. Public indexing is optional after the product
status and copy are approved. Do not use actual court imagery or government
branding in a way that suggests endorsement.

Proposed public title: **CourtFlow AI | Judicial workflow intelligence**.

Proposed description: **Explore how CourtFlow AI helps prepare administrative
statements and drafts through conversation, document evidence and human review.**

Add social metadata and a branded preview only after final assets are ready.
Provide accurate privacy/terms content. Do not invent policy promises, retention
periods or guarantees. No analytics/cookies are required just to build this page.

## 7. Layout and visual recommendation

Use **classic hero plus sections**, with an interactive product scene. The
visitor should understand the workflow quickly and then inspect the detail.

Direction: the blueprint's **Judicial Editorial Luxury** interpreted as warm
ivory surfaces, ink text, restrained burgundy and muted brass accents, generous
spacing and document-centered composition. No purple/violet theme.

Use one primary typeface from the supplied skill, provisionally **Manrope**, with
clear named text styles and restrained weights. Resolve layout values through a
small token system. Use flat surfaces, a controlled type scale, careful alignment
and generous readable text widths. Do not import the employee app's CSS into the page.

Use a consistent icon family for the landing page only. Do not replace the app's
existing icons as a side effect. Use gentle transform/opacity transitions and
`IntersectionObserver`; show all content immediately under reduced-motion preferences.

Two-line benefit statement:

**AI does the preparation.**  
**Humans retain the authority.**

Its scroll reveal must preserve readability and keyboard access, with a static
final state for reduced motion. Motion is optional when it harms accessibility.

## Acceptance and approval sequence

1. Approve this outline/copy/interaction brief after core product acceptance.
2. Review the hero and one demo state before expanding to the remaining sections.
3. Build section by section in isolated files; verify desktop and 390px layouts.
4. Test keyboard navigation, visible focus, contrast, reduced motion, link targets,
   loading/empty/error states where applicable, reset behavior and workspace navigation.
5. Check that public statements match actual accepted capabilities and evidence.
6. Review final browser captures and interaction results before any publication.

No fabricated testimonials, customer logos, adoption statistics, official seals,
government approval claims, pricing, or achievement badges. Use actual product
evidence and a clearly explained synthetic demonstration as the proof.
