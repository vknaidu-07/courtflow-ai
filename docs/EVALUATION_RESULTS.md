# CourtFlow AI — Measured RAG Evaluation & Benchmark Results

_Measured: 2026-12-24 16:58 UTC against real local JUDI corpus_

## Corpus & Index Footprint

| Metric | Measured Value |
|---|---|
| Documents Indexed | 489 (429 approved, 60 quarantined/OCR/dup) |
| Total Chunks | 67,915 |
| Total Pages | 25,947 |
| SQLite + FTS5 Index Size | 258.19 MB |
| Embedding Backend | `onnx-bge-small-en-v1.5-int8` |
| Reranker Backend | `onnx-ms-marco-MiniLM-L-6-v2-int8` |
| Dense Embeddings Matrix Size | 49.74 MB |

## Measured Retrieval, Routing & Safety Metrics

| Metric | Result |
|---|---|
| Act Recall@6 | **16/16 (100.0%)** |
| Mean Reciprocal Rank (MRR) | **1.0** |
| Evidence Term Coverage@6 | **21/21 (100.0%)** |
| AP Department Routing | **10/10 (100.0%)** |
| Missing-Evidence Abstention | **1/1 (100.0%)** |
| Citation Validator Blocks Fake `[C99]` | **True** |
| Retrieval Latency p50 | **402.33 ms** (target: < 500 ms) |
| Retrieval Latency p95 | **741.05 ms** (target: < 500 ms) |

## Per-Query Breakdown

| ID | Type | Latency (ms) | Top Retrieved Document | Act Hit | MRR | Term Hit | Dept Hit |
|---|---|---|---|---|---|---|---|
| E01 | exact_section_lookup | 293.56 | The Negotiable Instruments Act, 1881 | True | 1.0 | True | None |
| E02 | exact_section_lookup | 641.48 | CONSTITUTION OF INDIA (ENGLISH) | True | 1.0 | True | None |
| E03 | historical_provision | 399.31 | CODE OF CRIMINAL PROCEDURE, 1973 | True | 1.0 | True | True |
| E04 | transitional_criminal_law | 483.96 | BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 | True | 1.0 | True | None |
| E05 | new_criminal_law | 350.6 | BHARATIYA SAKSHYA ADHINIYAM, 2023 | True | 1.0 | True | None |
| E06 | situation_to_provision | 282.88 | The Code of Civil Procedure, 1908 | True | 1.0 | True | None |
| E07 | situation_to_provision | 405.35 | BHARATIYA NYAYA SANHITA, 2023 | True | 1.0 | True | None |
| E08 | andhra_pradesh_rule | 749.57 | CIVIL RULES OF PRACTICE AND CIRCULAR ORDERS | True | 1.0 | True | True |
| E09 | andhra_pradesh_rule | 728.0 | CRIMINAL RULES OF PRACTICE AND CIRCULAR ORDERS, 1990 | True | 1.0 | True | True |
| E10 | andhra_pradesh_statute | 741.05 | The Andhra Pradesh Court-Fees and Suits Valuation Act, 1956 | True | 1.0 | True | True |
| E11 | andhra_pradesh_statute | 617.29 | THE ANDHRA PRADESH RIGHTS IN LAND AND PATTADAR PASS BOOKS ACT, 19 | True | 1.0 | True | None |
| E12 | administrative_routing | 364.77 | The Indian Stamp Act, 1899 | None | None | True | True |
| E13 | administrative_routing | 339.93 | A.P. STATE JUDICIAL (SERVICE AND CADRE) RULES 2026 | None | None | True | True |
| E14 | administrative_routing | 263.42 | eCourts Innovations in Phase II | None | None | True | True |
| E15 | procedure_and_forms | 354.28 | The Negotiable Instruments Act, 1881 | None | None | True | True |
| E16 | family_and_succession | 492.72 | The Hindu Succession Act, 1956 | True | 1.0 | True | None |
| E17 | exceptions_and_provisos | 462.71 | The Limitation Act, 1963 | True | 1.0 | True | None |
| E18 | supreme_court_rules | 540.57 | Supreme Court Rules, 2013 | True | 1.0 | True | None |
| E19 | cross_domain_special_act | 476.49 | The Right to Information Act, 2005 | True | 1.0 | True | True |
| E20 | missing_evidence_abstention | 1.12 | NONE | None | None | None | None |
| E21 | comparison_old_vs_new | 382.5 | INDIAN EVIDENCE ACT, 1872 | True | 1.0 | True | None |
| E22 | ap_modern_procedure | 242.13 | HIGH COURT OF ANDHRA PRADESH - ANDHRA PRADESH LIVESTREAMING RULES | None | None | True | True |