# ADR-002: Storage, Compute Budgeting & Pilot Scope Selection

**Status:** Accepted  
**Date:** 8 November 2026  
**Context:** Master Prompt v3, Section 9, 14 & Appendix A, C  

---

## 1. Context & Storage Realities

The raw datasets present substantial resource requirements:
- `overthelex`: 24.8 GB compressed Parquet (approx 80–100 GB uncompressed text).
- `vaquill` judgments: 53.6 GB Parquet (chunked, 32.5M chunks).
- `vaquill` published vectors: 463.6 GB Qdrant snapshots.
- AWS SC Judgments: Over 50,000 PDF and JSON files.

Attempting to ingest, index, and load the entire 14.6 million judgment corpus on a local workstation or district court server would require:
- > 600 GB SSD storage.
- > 64 GB RAM for dense vector indexing.
- Significant network bandwidth.

---

## 2. Decision: Pilot Scope & Phased Ingestion

We adopt a strictly budgeted pilot subset focused on the district judiciary in Andhra Pradesh:

### 2.1 Geographic & Jurisdictional Pilot Scope
1. **Supreme Court of India (Criminal & Constitutional):**
   - 1950–2025 (~15,000 relevant reasoned criminal/constitutional judgments).
   - Est. Storage: ~2.5 GB.
2. **Andhra Pradesh High Court & Telangana High Court (Shared Unified + Bifurcated):**
   - 2015–2025 (~35,000 criminal and constitutional orders/judgments).
   - Est. Storage: ~4.0 GB.
3. **Statutory Corpus:**
   - Central Criminal Codes: IPC, CrPC, IEA, BNS, BNSS, BSA, Constitution (Part III).
   - AP Civil & Criminal Rules of Practice, District Court Administration Manuals.
   - Est. Storage: < 50 MB.

### 2.2 Storage & Memory Budget for Pilot
- **Total SSD Footprint:** < 10 GB.
- **RAM Requirement:** < 4 GB working memory.
- **Index:** SQLite FTS5 / PostgreSQL `tsvector` with BM25 ranking and GIN indexing.
- **Ingestion Time:** < 30 minutes on standard developer hardware.

---

## 3. Review Gates

Full-corpus expansion (expanding to other High Courts like Delhi, Bombay, Madras) will only be triggered after the evaluation engine reports > 90% accuracy on the Stage 1 Gold Set within the pilot jurisdiction.

