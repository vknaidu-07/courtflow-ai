# CourtFlow AI — Measured RAG Evaluation & Benchmark Results

_Measured: 2026-12-20 09:57 UTC against real local JUDI corpus_

## Corpus & Index Footprint

| Metric | Measured Value |
|---|---|
| Documents Indexed | 489 (429 approved, 60 quarantined/OCR/dup) |
| Total Chunks | 67,915 |
| Total Pages | 25,947 |
| SQLite + FTS5 Index Size | 257.97 MB |
| Dense Embeddings Matrix Size | 61.8 MB |

## Measured Retrieval, Routing & Safety Metrics

| Metric | Result |
|---|---|
| Act Recall@6 | **16/16 (100.0%)** |
| Mean Reciprocal Rank (MRR) | **0.9583** |
| Evidence Term Coverage@6 | **16/21 (76.2%)** |
| AP Department Routing | **10/10 (100.0%)** |
| Missing-Evidence Abstention | **1/1 (100.0%)** |
| Citation Validator Blocks Fake `[C99]` | **True** |
| Retrieval Latency p50 | **114.06 ms** (target: < 500 ms) |
| Retrieval Latency p95 | **197.19 ms** (target: < 500 ms) |

## Per-Query Breakdown

| ID | Type | Latency (ms) | Top Retrieved Document | Act Hit | MRR | Term Hit | Dept Hit |
|---|---|---|---|---|---|---|---|
| E01 | exact_section_lookup | 218.14 | The Negotiable Instruments Act, 1881 | True | 1.0 | True | None |
| E02 | exact_section_lookup | 154.07 | CONSTITUTION OF INDIA (ENGLISH) | True | 1.0 | False | None |
| E03 | historical_provision | 197.19 | CODE OF CRIMINAL PROCEDURE, 1973 | True | 1.0 | True | True |
| E04 | transitional_criminal_law | 141.73 | BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 | True | 1.0 | True | None |
| E05 | new_criminal_law | 128.07 | BHARATIYA SAKSHYA ADHINIYAM, 2023 | True | 1.0 | True | None |
| E06 | situation_to_provision | 64.66 | The Code of Civil Procedure, 1908 | True | 1.0 | False | None |
| E07 | situation_to_provision | 127.31 | CODE OF CRIMINAL PROCEDURE, 1973 | True | 0.333 | False | None |
| E08 | andhra_pradesh_rule | 76.02 | CIVIL RULES OF PRACTICE AND CIRCULAR ORDERS | True | 1.0 | True | True |
| E09 | andhra_pradesh_rule | 82.42 | CRIMINAL RULES OF PRACTICE AND CIRCULAR ORDERS, 1990 | True | 1.0 | False | True |
| E10 | andhra_pradesh_statute | 96.93 | The Andhra Pradesh Court-Fees and Suits Valuation Act, 1956 | True | 1.0 | True | True |
| E11 | andhra_pradesh_statute | 69.29 | THE ANDHRA PRADESH RIGHTS IN LAND AND PATTADAR PASS BOOKS ACT, 19 | True | 1.0 | True | None |
| E12 | administrative_routing | 112.66 | The Industrial Relations Code, 2020 | None | None | True | True |
| E13 | administrative_routing | 68.03 | A.P. STATE JUDICIAL (SERVICE AND CADRE) RULES 2026 | None | None | True | True |
| E14 | administrative_routing | 76.84 | BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 | None | None | True | True |
| E15 | procedure_and_forms | 130.07 | The Negotiable Instruments Act, 1881 | None | None | True | True |
| E16 | family_and_succession | 114.25 | The Hindu Succession Act, 1956 | True | 1.0 | True | None |
| E17 | exceptions_and_provisos | 173.22 | The Limitation Act, 1963 | True | 1.0 | True | None |
| E18 | supreme_court_rules | 114.6 | Supreme Court Rules, 2013 | True | 1.0 | True | None |
| E19 | cross_domain_special_act | 179.58 | The Right to Information Act, 2005 | True | 1.0 | True | True |
| E20 | missing_evidence_abstention | 113.86 | The Arbitration and Conciliation Act, 1996 | None | None | None | None |
| E21 | comparison_old_vs_new | 79.43 | The Bharatiya Sakshya Adhiniyam, 2023 | True | 1.0 | True | None |
| E22 | ap_modern_procedure | 96.14 | HIGH COURT OF ANDHRA PRADESH - ANDHRA PRADESH LIVESTREAMING RULES | None | None | False | True |

## Live End-to-End Smoke Test (Local Ollama `llama3.2:3b` + Authenticated PDF Viewer)

- `POST /auth/login` -> `HTTP 200 OK`
- `GET /knowledge/stats` -> `HTTP 200 OK` (489 docs, 429 approved, 60 quarantined/OCR/dup, 67,915 chunks, 25,947 pages)
- `POST /conversations/{id}/messages` -> `HTTP 200 OK`, `retrieval_ms = 154.75 ms`, `6` citations supplied (`[C1]`–`[C6]`)
- `GET /knowledge/sources/JUDI-00053/pdf` -> `HTTP 200 OK` (`application/pdf`, `2,076,269 bytes`, verified `%PDF` header)
- **Observed Model Limitation (Honest):** Local `llama3.2:3b` on CPU had `TTFT = 53.0 s` (cold-load + long prompt) and cited `BSA Section 170` instead of `BNSS Section 531` despite `BNSS 2023` being top-retrieved (`JUDI-00053`), and omitted `[C1]` inline tags.
  - **Recommended Action for Production:** Use deterministic exact-provision fast path (`POST /knowledge/ask`) for direct lookups, upgrade to a stronger authorized LLM (`7B–8B+` on GPU or approved enterprise endpoint), and enforce human review before reliance.
