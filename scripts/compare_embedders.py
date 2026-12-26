"""Head-to-head comparison: TF-IDF/LSA vs INT8 ONNX BGE-small-en-v1.5 on hard semantic queries."""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from app.identity.models import Employee
from app.knowledge.config import RAGSettings
from app.knowledge.retriever import HybridRetriever
from app.knowledge.store import SQLiteKnowledgeStore


def eval_backend(store: SQLiteKnowledgeStore, backend: str, reranker_enabled: str, dataset: list[dict], emp: Employee) -> dict:
    settings = RAGSettings(embedding_backend=backend, reranker_enabled=reranker_enabled)
    ret = HybridRetriever(store, settings)
    assert ret._embedding_backend != "none", f"Backend {backend} failed to load!"
    # Warmup
    ret.retrieve(dataset[0]["query"], emp, top_k=6)
    ret._cache.clear()

    act_hits = 0
    term_hits = 0
    rrs: list[float] = []
    vec_ms: list[float] = []
    tot_ms: list[float] = []
    misses: list[str] = []
    # Also test pure vector-only Recall@6 (no FTS/exact!) to isolate embedding quality!
    pure_vec_hits = 0
    pure_vec_rrs: list[float] = []

    for item in dataset:
        evs, meta = ret.retrieve(item["query"], emp, top_k=6)
        vec_ms.append(meta["vector_ms"])
        tot_ms.append(meta["latency_ms"])
        acts = [e.act_alias for e in evs]
        text = " ".join((e.doc_title + " " + e.heading_hierarchy + " " + e.content[:900]).lower() for e in evs)

        a_ok = any(a in acts for a in item["expected_acts"])
        if a_ok:
            act_hits += 1
            for r, a in enumerate(acts, 1):
                if a in item["expected_acts"]:
                    rrs.append(1.0 / r)
                    break
        else:
            rrs.append(0.0)
            misses.append(f"{item['id']} (got {acts[0] if acts else 'NONE'})")

        found_t = sum(1 for t in item["expected_terms"] if t.lower() in text)
        if found_t >= max(1, (len(item["expected_terms"]) + 1) // 2):
            term_hits += 1

        # Pure vector search test (isolates embedder quality without FTS!)
        vhits = ret._vector_search(item["query"], 10)
        vids = [cid for cid, _ in vhits]
        vrows = store.get_chunks_with_docs(vids)
        vacts = [str(vrows[cid].get("act_alias") or "") for cid in vids if cid in vrows and vrows[cid].get("doc_approval") == "approved" and not vrows[cid].get("doc_is_duplicate")][:6]
        if any(a in vacts for a in item["expected_acts"]):
            pure_vec_hits += 1
            for r, a in enumerate(vacts, 1):
                if a in item["expected_acts"]:
                    pure_vec_rrs.append(1.0 / r)
                    break
        else:
            pure_vec_rrs.append(0.0)

    n = len(dataset)
    return {
        "backend": ret._embedding_backend,
        "reranker": ret._reranker_backend,
        "pure_vector_act_recall_at_6": f"{pure_vec_hits}/{n} ({round(100*pure_vec_hits/n,1)}%)",
        "pure_vector_mrr": round(statistics.mean(pure_vec_rrs), 4),
        "hybrid_act_recall_at_6": f"{act_hits}/{n} ({round(100*act_hits/n,1)}%)",
        "hybrid_mrr": round(statistics.mean(rrs), 4),
        "hybrid_term_hit_at_6": f"{term_hits}/{n} ({round(100*term_hits/n,1)}%)",
        "vec_p50_ms": round(statistics.median(vec_ms), 2),
        "total_p50_ms": round(statistics.median(tot_ms), 2),
        "misses": misses,
    }


def main() -> None:
    ds = json.loads((ROOT / "eval" / "eval_semantic_hard.json").read_text(encoding="utf-8"))
    store = SQLiteKnowledgeStore(RAGSettings().sqlite_path)
    emp = Employee("E", "Eval", "Senior Assistant", "SVDC", "Establishment", roles=["senior_assistant"], classification_ceiling="INTERNAL")
    results = {}
    configs = [
        ("tfidf_lsa", "tfidf_lsa", "false"),
        ("onnx_bge_rrf", "onnx_bge", "false"),
        ("onnx_bge_plus_cross_encoder", "onnx_bge", "auto"),
    ]
    for label, b, rr in configs:
        print(f"Evaluating {label}...", flush=True)
        try:
            results[label] = eval_backend(store, b, rr, ds, emp)
        except Exception as e:
            results[label] = {"error": str(e)}
    store.close()
    print(json.dumps(results, indent=2))
    (ROOT / "eval" / "embedder_comparison.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
