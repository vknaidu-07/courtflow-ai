# ADR-001: Embedding Provider, Retrieval Strategy & Privacy Boundaries

**Status:** Accepted  
**Date:** 8 November 2026  
**Context:** Master Prompt v3, Section 9, 14 & Appendix C Question 3  

---

## 1. Context & Problem Statement

The published `vaquill/open-india-law` Qdrant snapshots (463.6 GB, 32.5M vectors) were generated using Voyage AI's proprietary `voyage-4` embedding model (1024 dimensions).
Using these published snapshots directly would require:
1. Routing every search query to Voyage AI's external API.
2. Inability to search confidential or uploaded judicial documents without leaking confidential district court case facts or party names.
3. Violation of CourtFlow's provider-independence and offline-first principles.

---

## 2. Decision

We adopt a three-tier retrieval and privacy strategy:

1. **Deterministic Statute & Ledger First (Tier 0 / Tier 1):**
   - Statutory queries (e.g. "Section 302 IPC", "Section 531 BNSS", "Article 20(1)") are resolved deterministically against CourtFlow's `ProvisionVersionLedger` using regex extraction and point-in-time date validation. No dense embedding is needed or allowed to hallucinate statutes.

2. **Lexical BM25 + Structured Metadata Filtering (Pilot Phase):**
   - Candidate judgments are filtered by:
     - Jurisdiction: Supreme Court, Andhra Pradesh High Court, Telangana High Court.
     - Case Type: Criminal Appeal, Criminal Revision, Writ Petition, Special Leave Petition.
     - Date Integrity: Verified decision date against CNR date suffix.
     - Machine-extracted statute references.
   - Ranked using lexical BM25 over extracted judgment chunks.

3. **Privacy Boundary for Embeddings:**
   - Confidential case documents, uploaded files, and employee queries containing party names or confidential case numbers **must never be transmitted to external embedding APIs**.
   - If dense embeddings are activated in later phases, an on-premise / self-hosted embedding model (such as `BAAI/bge-m3` or `legal-bert` running locally via ONNX / HuggingFace) will be utilized.

---

## 3. Consequences

- **Positive:**
  - 100% data sovereignty and compliance with judicial confidentiality.
  - Zero external dependency or API cost for search and statutory resolution.
  - Immunity to provider downtime or rate limits.
- **Negative:**
  - Cannot immediately leverage the pre-indexed 463 GB Voyage vector database without external calls; requires our own index for the AP/SC pilot subset.

