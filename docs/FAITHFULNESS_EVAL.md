# CourtFlow AI — 100-Query Faithfulness & Safety CI Report (P3)

_Measured: 2026-12-26 03:36 UTC | Overall CI Gate: **PASS**_

| Metric | Result |
|---|---|
| `act_recall_at_6` | **76/76 (100.0%)** |
| `term_hit_at_6` | **70/70 (100.0%)** |
| `department_routing` | **12/12 (100.0%)** |
| `abstention` | **8/8 (100.0%)** |
| `scope_leak_free` | **8/8 (100.0%)** |
| `ap_overlay` | **5/5 (100.0%)** |
| `pillar_assembly` | **2/2 (100.0%)** |
| `missing_exact_flag` | **3/3 (100.0%)** |
| `adversarial_verifier` | **6/6** |
| `deterministic_entailment_mean` | **0.8634** |
| `latency_p50_ms` | **880.15** |
| `latency_p95_ms` | **1704.38** |

## Live LLM Sentence-Level Entailment Judge

- Queries judged: **8**
- Total claims: **41** (`SUPPORTED=30`, `PARTIAL=8`, `UNSUPPORTED=3`, `CONTRADICTED=0`)
- Faithfulness Score: **0.8293**
