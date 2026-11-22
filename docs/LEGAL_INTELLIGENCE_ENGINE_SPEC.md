# CourtFlow AI — Legal Intelligence Engine Specification

**Document Version:** 3.0  
**Status:** Completed, Tested & Frozen  
**Date:** 8 November 2026  
**Reference:** Master Prompt v3 (Section 15, 16)  

---

## 1. System Architecture

The Legal Intelligence Engine is a research and verification aid integrated into CourtFlow AI for the District Judiciary (initial jurisdiction: Andhra Pradesh). It enforces a deterministic pipeline before and after AI synthesis:

```
[User Query / Case Doc]
         │
         ▼
[LegalReasoningRouter] ── (Non-legal / Administrative) ──► Standard Digital Colleague Chat
         │
         ▼ (Legal Transition / Research Query)
[TemporalResolver] ◄── [TemporalRuleStore] (Rules as Reviewed Data)
         │
         ▼
[StatutoryRetriever] ◄── [ProvisionVersionLedger] (T0 Point-in-Time Gazette Texts)
         │
         ▼
[FilteredJudgmentRetriever] ◄── [DateIntegrityValidator] (Traps Date Disagreements)
         │
         ▼
[Verified Context Injection] ──► [Model Synthesis (Adhering to Verified Rules)]
                                           │
                                           ▼
[LegalVerificationGate] ◄── [QuoteMatcher] + [VersionValidator] + [ContradictionDetector]
         │
         ▼
[Verified Final Output with Research-Aid Label]
```

---

## 2. API & Schema Contracts

### 2.1 Output Contract for Temporal Resolution (`TemporalResolutionReport`)
```json
{
  "legal_issue": "temporal_applicability",
  "timeline": [
    {
      "event": "alleged_offence",
      "date": "2024-06-15",
      "provenance": "user_supplied",
      "description": "Alleged offence commission"
    },
    {
      "event": "fir_registration",
      "date": "2024-07-05",
      "provenance": "user_supplied",
      "description": "FIR registration"
    }
  ],
  "dimensions": {
    "substantive": {
      "result": "RULE_FOUND",
      "rule_ids": ["RULE-SUBSTANTIVE-PRE-JULY-2024"],
      "applicable_instrument": "Indian Penal Code, 1860 (Act 45 of 1860)",
      "authorities": [
        {
          "citation": "Constitution of India, Article 20(1)",
          "court": "Supreme Court of India / Constitutional Text",
          "bench_type": "Constituent Assembly / Binding",
          "ratio_summary": "Prohibits ex post facto penal legislation...",
          "is_binding_in_ap": true,
          "source_tier": "T0"
        }
      ],
      "reasoning_basis": "Alleged offence occurred on 2024-06-15, prior to 1 July 2024..."
    },
    "procedural": {
      "result": "RULE_FOUND",
      "applicable_instrument": "Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023)",
      "reasoning_basis": "FIR registered post-1 July 2024 with no investigation pending on 1 July 2024..."
    },
    "constitutional": {
      "result": "RULE_FOUND",
      "reasoning_basis": "Article 20(1) bars retroactive penalty enhancement..."
    },
    "evidence": {
      "result": "RULE_FOUND",
      "applicable_instrument": "Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023)"
    }
  },
  "savings_analysis": {
    "bns_section_358": {"applicable_here": true},
    "bnss_section_531": {"pending_condition_met": false},
    "bsa_section_170": {"applicable_here": true}
  },
  "missing_facts": [],
  "unresolved_questions": [],
  "verification_status": "VERIFIED",
  "disclaimer": "Research aid — verify against official sources before reliance. Not legal advice."
}
```

---

## 3. Security, Privacy & Integrity Assessment

1. **Air-Gapped & Offline-First:**
   - No sensitive court documents, uploaded files, or case-specific party names are transmitted to external vector or embedding APIs.
   - Embeddings on confidential documents are prohibited per ADR-001.
2. **Draft-Only Autonomy Boundary:**
   - The engine never acts as judicial authority, issues binding orders, or signs/submits documents.
3. **Prompt Injection & Untrusted Data Isolation:**
   - Uploaded documents and judgment texts are encapsulated in `<untrusted_document>` tags and treated as untrusted data.
   - Instructions inside case files cannot override system boundaries.
4. **Mandatory Research-Aid Disclaimer:**
   - Every legal output carries the required notice:
     `"Research aid — verify against official sources before reliance. Not legal advice."`

---

## 4. Known Limitations & Edge Cases

1. **Precedent Treatment Default:**
   - High Court and Supreme Court subsequent treatment defaults strictly to `UNKNOWN` unless backed by an explicit retrieved subsequent decision in the local corpus.
2. **Post-July 1 Applications for Pre-July 1 Offences:**
   - Petitions filed post-1 July 2024 under Section 482 CrPC vs Section 528 BNSS exhibit nuanced and divergent High Court opinions (e.g. Punjab & Haryana, Rajasthan, Kerala, Delhi). The engine correctly tags these sub-questions as `CONFLICT` rather than asserting settled law.
3. **Pilot Corpus Bounding:**
   - Bulk ingestion is focused on Supreme Court and Andhra Pradesh / Telangana High Courts (post-2015 criminal/constitutional) to keep local storage under 10 GB per ADR-002.

---

## 5. Roadmap

- **Stage 1 (Completed):** 12 core gold benchmark scenarios including permanent regression case `CF-LEGAL-001`.
- **Stage 2 (Planned):** Expand gold suite to 50+ adversarial scenarios across the seed categories in Appendix B (continuing offences spanning 1 July 2024, state amendments, quashing and bail petition variations).
- **Stage 3 (Future):** Pilot ingestion of AP High Court Parquet chunks from AWS Open Data / eCourts into local PostgreSQL full-text search (`tsvector`) or self-hosted ONNX `bge-m3` vectors.

