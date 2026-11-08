# CourtFlow AI — Dataset Suitability & Audit Report (Phase 1)

**Date:** 8 November 2026  
**Context:** Legal Intelligence Engine (District Judiciary, Andhra Pradesh)  
**Standard:** Master Prompt v3 (Section 6, 14, Appendix A)  

---

## 1. Executive Summary & Source Lineage Warning

An exhaustive audit of open Indian legal datasets was conducted to determine suitability for CourtFlow's judicial research and verification pipeline.

> [!WARNING] Lineage & Independent Confirmation Trap
> `overthelex/indian-court-decisions` (14.6M HC + 50k SC) and `vaquill/open-india-law` (12.8M judgments, 22k enactments) both derive from the same upstream Dattam Labs / eCourts collection. **Agreement between them is NOT independent confirmation.** Verification of any quoted passage must resolve back to the primary court PDF (AWS Open Data or court registry), not to a sibling derivative.

---

## 2. Dataset Evaluations

### 2.1 `overthelex/indian-court-decisions` (Hugging Face)
- **Scale:** 14.6M High Court rows + 50,053 Supreme Court rows (1950–2026); 24.8 GB Parquet; CC-BY-4.0.
- **Audited Fields:** `cnr`, `source`, `court_code`, `court_name`, `bench`, `year`, `full_text`, `decision_date`, `disposal_nature`.
- **Identified Traps & Gaps:**
  1. *Date Incoherence:* `decision_date` and `year` are frequently out of sync with the judgment text and CNR suffix (e.g., Bombay rows labeled 1999 that cite 2018 dates). Ingestion rule: Never filter on `decision_date` alone; check against the CNR date suffix and regex date extraction from text.
  2. *Missing Metadata:* No cited statutes/sections, no bench strength, no ratio/obiter distinction, no treatment history.
  3. *Court Name Blanks:* `court_name` is blank in many preview rows; `bench` contains raw portal codes (`newos`, `patnahcucisdb94`).
  4. *Connected Orders:* Identical text duplicated across multiple connected CNRs.
- **Classification:** **T1 Derived Corpus** for broad judgment text and benchmark sampling. Unfit as a standalone legal knowledge base.

### 2.2 `vaquill/open-india-law` (Hugging Face; Gated)
- **Scale:** 12.8M court judgments (chunked into 32.5M chunks, 53.6 GB), 22,265 enactments, 1,098,577 statutory sections; CC-BY-4.0 compilation.
- **Statutory Audit Findings:**
  1. *Point-in-time Blindness:* Statutory sections have status flags (`in_force`, `repealed`, `spent`) but lack historical versioning, `valid_from`, `valid_until`, and commencement notifications.
  2. *The Repeal Trap for CF-LEGAL-001:* A naive `act_status = in_force` filter would filter out IPC, CrPC, and IEA, causing the assistant to erroneously cite BNS/BNSS for pre-1 July 2024 offences.
  3. *Voyage AI Embedding Lock-in:* The published Qdrant vectors (463.6 GB) require `voyage-4` (1024 dimensions). This presents data sovereignty, privacy, and provider independence concerns for district court use.
- **Classification:** **T1 Source** for section-level statutory text back-links and pre-chunked judgment text. Candidate hybrid retrieval substrate subject to ADR-001.

### 2.3 AWS Open Data: Indian Supreme Court Judgments
- **Scale:** Supreme Court judgments 1950–2025; raw JSON metadata + structured Parquet; English & regional PDFs; S3 bucket `indian-supreme-court-judgments` in `ap-south-1`.
- **Classification:** **Root T0/T1 Source** for Supreme Court originals and lineage root.

---

## 3. Andhra Pradesh & Telangana Specifics

Telangana and Andhra Pradesh share a pre-2014 unified High Court history (High Court of Judicature at Hyderabad for the State of Telangana and the State of Andhra Pradesh).
- Ingestion filter must not simply filter `court_name = "Andhra Pradesh"`.
- It must include the unified Hyderabad High Court records prior to bifurcated establishment (2019) and AP High Court at Amaravati.

---

## 4. Suitability Matrix

| Capability | `overthelex` | `vaquill` | AWS SC | Hand-Curated Ledger (CourtFlow) |
|---|---|---|---|---|
| Temporal Applicability | ❌ Fails | ❌ Fails | ❌ Fails | ✅ **Authoritative (T0)** |
| Section-Level Text | ❌ None | ⚠️ Status only | ❌ None | ✅ **Point-in-Time (T0)** |
| SC Judgment Texts | ✅ Available | ✅ Pre-chunked | ✅ Canonical PDF | ⚠️ Reference only |
| AP High Court Texts | ✅ Available | ✅ Available | ❌ N/A | ⚠️ Reference only |
| Offline / Air-Gapped | ✅ Full Parquet | ⚠️ Vector needs API | ✅ Local PDF | ✅ **Fully Offline** |

