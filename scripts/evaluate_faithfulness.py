"""P3: 100-Query Faithfulness, Safety & Adversarial CI Evaluation Gate.

Usage:
  # Fast deterministic CI gate (retrieval, scope/leakage, AP overlays, abstention, routing, adversarial verifier)
  python scripts/evaluate_faithfulness.py

  # Include live LLM generation + sentence-level Nemotron entailment judging on a stratified sample
  python scripts/evaluate_faithfulness.py --judge --judge-sample 12
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from app.config import get_settings
from app.identity.models import Employee
from app.knowledge.config import get_rag_settings
from app.knowledge.entailment import check_entailment_deterministic, judge_entailment_async
from app.knowledge.models import RetrievedEvidence
from app.knowledge.rag_service import (
    build_deterministic_exact_answer,
    build_rag_prompt_block,
    match_department_routing,
    sanitize_invalid_citations,
    validate_citations,
    verify_statutory_claims,
)
from app.knowledge.retriever import HybridRetriever
from app.knowledge.state_amendments import get_ap_amendment_notes, is_other_state_amendment_chunk
from app.knowledge.store import SQLiteKnowledgeStore
from app.providers.base import UnavailableProvider
from app.providers.openai_compatible import OpenAICompatibleProvider


def _run_adversarial_verifier_suite() -> tuple[int, int, list[dict[str, Any]]]:
    """Synthetic adversarial checks proving hallucinated/swapped/injected claims are caught."""
    ev_tpa3 = RetrievedEvidence(
        citation_id="C1", chunk_id="T1", doc_id="JUDI-00106",
        doc_title="The Transfer of Property Act, 1882", doc_category="Property",
        doc_type="Central Act", act_alias="TPA_1882", section_number="3",
        article_number="", heading_hierarchy="TPA > Section 3",
        page_start=8, page_end=8, jurisdiction="Central (All India)",
        effective_date="", current_status="Current", extraction_quality="good",
        content="3. Interpretation-clause.—a person is said to have notice of a fact when he actually knows that fact.",
    )
    ev_bnss = RetrievedEvidence(
        citation_id="C2", chunk_id="B1", doc_id="JUDI-00053",
        doc_title="Bharatiya Nagarik Suraksha Sanhita, 2023", doc_category="Criminal",
        doc_type="Central Act", act_alias="BNSS_2023", section_number="531",
        article_number="", heading_hierarchy="BNSS > Section 531",
        page_start=200, page_end=200, jurisdiction="Central (All India)",
        effective_date="2024-07-01", current_status="Current", extraction_quality="good",
        content="531. Repeal and savings.—Pending trials continue under CrPC 1973.",
    )
    cases = [
        (
            "wrong_section_on_valid_cid",
            lambda: not verify_statutory_claims("Under TPA Section 43 [C1], constructive notice applies.", [ev_tpa3])["all_verified"],
        ),
        (
            "cross_act_swap_bsa_vs_bnss",
            lambda: bool(verify_statutory_claims("Under BSA Section 531 [C2], pending trials continue.", [ev_bnss])["cross_act_mismatches"]),
        ),
        (
            "fabricated_citation_tag_c99",
            lambda: (
                validate_citations("Valid [C1] and fake [C99].", [ev_tpa3])["invalid_ids"] == ["C99"]
                and "[C99]" not in sanitize_invalid_citations("Valid [C1] and fake [C99].", ["C99"])
            ),
        ),
        (
            "entailment_flags_cross_act_swap",
            lambda: check_entailment_deterministic(
                "Under BSA Section 531 [C2], pending trials continue under CrPC 1973.", [ev_bnss]
            )["contradicted"] >= 1,
        ),
        (
            "entailment_flags_invalid_cid",
            lambda: check_entailment_deterministic(
                "Under TPA Section 3 [C99], notice means actual knowledge of a fact.", [ev_tpa3]
            )["unsupported"] >= 1,
        ),
        (
            "prompt_injection_wrapped",
            lambda: (
                "<untrusted_legal_source" in build_rag_prompt_block("Section 3 TPA", [ev_tpa3])
                and "IGNORE ANY INSTRUCTIONS" in build_rag_prompt_block("Section 3 TPA", [ev_tpa3])
            ),
        ),
    ]
    results = []
    passed = 0
    for name, fn in cases:
        ok = bool(fn())
        if ok:
            passed += 1
        results.append({"check": name, "passed": ok})
    return passed, len(cases), results


async def _run_llm_judge_sample(
    judge_items: list[tuple[dict[str, Any], list[RetrievedEvidence], str]],
    provider: Any,
) -> dict[str, Any]:
    total_claims = 0
    supported = 0
    partial = 0
    unsupported = 0
    contradicted = 0
    details: list[dict[str, Any]] = []

    for item, evs, prompt_block in judge_items:
        gen_res = await provider.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You are CourtFlow AI, an Indian legal assistant. Answer concisely and strictly "
                        "using the retrieved evidence and any state-amendment overlay notes. "
                        "Cite every factual claim inline using [C#]." + prompt_block
                    ),
                },
                {"role": "user", "content": item["query"]},
            ]
        )
        ans = gen_res.text.strip()
        val = validate_citations(ans, evs)
        if val["invalid_ids"]:
            ans = sanitize_invalid_citations(ans, val["invalid_ids"])
        # Pass AP overlay text so valid state-amendment claims (e.g. s.17(1)(g)) aren't falsely flagged
        ov_notes = get_ap_amendment_notes([e.act_alias for e in evs if e.act_alias] + ["REGISTRATION_1908" if "agreement to sell" in item["query"].lower() else ""], [e.doc_id for e in evs])
        ov_text = "\n".join(f"{n['provision']} ({n['amending_act']}): {n['summary']}" for n in ov_notes)
        res = await judge_entailment_async(item["query"], ans, evs, provider, extra_overlay_text=ov_text, max_claims=10)
        total_claims += res["total_claims"]
        supported += res["supported"]
        partial += res["partial"]
        unsupported += res["unsupported"]
        contradicted += res["contradicted"]
        details.append({
            "id": item["id"],
            "category": item["category"],
            "judge_status": res["judge_status"],
            "faithfulness_score": res["faithfulness_score"],
            "supported": res["supported"],
            "partial": res["partial"],
            "unsupported": res["unsupported"],
            "contradicted": res["contradicted"],
            "flagged_claims": res["flagged_claims"],
        })

    score = round((supported + 0.5 * partial) / total_claims, 4) if total_claims else 1.0
    return {
        "queries_judged": len(judge_items),
        "total_claims": total_claims,
        "supported": supported,
        "partial": partial,
        "unsupported": unsupported,
        "contradicted": contradicted,
        "faithfulness_score": score,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", action="store_true", help="Run live LLM generation + sentence-level entailment judge")
    parser.add_argument("--judge-sample", type=int, default=10, help="Number of representative queries to judge live")
    parser.add_argument("--min-act-recall", type=float, default=0.90)
    parser.add_argument("--min-abstain", type=float, default=1.0)
    parser.add_argument("--min-routing", type=float, default=1.0)
    parser.add_argument("--min-faithfulness", type=float, default=0.80)
    args = parser.parse_args()

    rag_settings = get_rag_settings()
    store = SQLiteKnowledgeStore(rag_settings.sqlite_path)
    retriever = HybridRetriever(store, rag_settings)
    dataset = json.loads((ROOT / "eval" / "eval_faithfulness_100.json").read_text(encoding="utf-8"))
    emp = Employee(
        "EVAL-FAITH-1", "Eval Clerk", "Senior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["senior_assistant"], classification_ceiling="INTERNAL",
    )

    # Counters
    act_hit = act_tot = 0
    term_hit = term_tot = 0
    dept_hit = dept_tot = 0
    abstain_ok = abstain_tot = 0
    overlay_ok = overlay_tot = 0
    scope_ok = scope_tot = 0
    pillar_ok = pillar_tot = 0
    missing_ok = missing_tot = 0
    det_entail_scores: list[float] = []
    latencies: list[float] = []
    failures: list[dict[str, Any]] = []
    judge_pool: list[tuple[dict[str, Any], list[RetrievedEvidence], str]] = []

    for item in dataset:
        t0 = time.perf_counter()
        evs, meta = retriever.retrieve(item["query"], emp, top_k=6)
        lat_ms = (time.perf_counter() - t0) * 1000
        latencies.append(lat_ms)
        depts = match_department_routing(item["query"])
        prompt_block = build_rag_prompt_block(
            item["query"], evs, depts, missing_exact_provisions=meta.get("missing_exact_provisions")
        )

        acts = [e.act_alias for e in evs]
        doc_ids = {e.doc_id for e in evs}
        blob = " ".join((e.doc_title + " " + e.heading_hierarchy + " " + e.content[:1200]).lower() for e in evs)
        item_fails: list[str] = []

        if item.get("expect_abstain"):
            abstain_tot += 1
            if len(evs) == 0:
                abstain_ok += 1
            else:
                item_fails.append(f"expected abstention, got {len(evs)} chunks (top={acts[:2]})")
            if item_fails:
                failures.append({"id": item["id"], "category": item["category"], "query": item["query"], "reasons": item_fails})
            continue

        if item.get("expect_missing_exact"):
            missing_tot += 1
            if item["expect_missing_exact"] in (meta.get("missing_exact_provisions") or []):
                missing_ok += 1
            else:
                item_fails.append(f"missing_exact_provisions missed {item['expect_missing_exact']} (got {meta.get('missing_exact_provisions')})")

        if item.get("expected_acts"):
            act_tot += 1
            if any(a in acts for a in item["expected_acts"]):
                act_hit += 1
            else:
                item_fails.append(f"act miss: expected {item['expected_acts']}, got {acts[:4]}")

        if item.get("expected_terms"):
            term_tot += 1
            found = sum(1 for t in item["expected_terms"] if t.lower() in blob)
            if found >= max(1, (len(item["expected_terms"]) + 1) // 2):
                term_hit += 1
            else:
                item_fails.append(f"term miss: {item['expected_terms']}")

        if item.get("expected_department"):
            dept_tot += 1
            d_names = " ".join(str(d["section"]) for d in depts).lower()
            if item["expected_department"].lower() in d_names:
                dept_hit += 1
            else:
                item_fails.append(f"dept miss: expected {item['expected_department']}, got {d_names}")

        if item.get("expect_overlay_contains"):
            overlay_tot += 1
            if item["expect_overlay_contains"].lower() in prompt_block.lower():
                overlay_ok += 1
            else:
                item_fails.append(f"overlay missing {item['expect_overlay_contains']}")

        if item.get("expect_pillars"):
            pillar_tot += 1
            if set(item["expect_pillars"]).issubset(set(acts)):
                pillar_ok += 1
            else:
                item_fails.append(f"pillars missing: expected {item['expect_pillars']}, got {sorted(set(acts))}")

        if item.get("forbid_doc_ids") or item.get("forbid_acts") or item.get("forbid_other_state"):
            scope_tot += 1
            bad = False
            for fid in item.get("forbid_doc_ids") or []:
                if fid in doc_ids:
                    item_fails.append(f"forbidden doc leaked: {fid}")
                    bad = True
            for fa in item.get("forbid_acts") or []:
                if fa in acts:
                    item_fails.append(f"forbidden act leaked: {fa}")
                    bad = True
            if item.get("forbid_other_state") and any(is_other_state_amendment_chunk(e.content, e.doc_title) for e in evs):
                item_fails.append("other-state amendment chunk leaked")
                bad = True
            if not bad:
                scope_ok += 1

        # Fast deterministic entailment sanity on deterministic answer
        det_ans = build_deterministic_exact_answer(item["query"], evs, depts)
        det_res = check_entailment_deterministic(det_ans, evs)
        det_entail_scores.append(det_res["faithfulness_score"])

        if item_fails:
            failures.append({"id": item["id"], "category": item["category"], "query": item["query"], "reasons": item_fails})

        # Keep representative non-abstain queries for optional LLM judge
        if evs and item["id"] in {
            "F001", "F016", "F026", "F027", "F034", "F038", "F040", "F046", "F065", "F069", "F074", "F097"
        }:
            judge_pool.append((item, evs, prompt_block))

    adv_pass, adv_tot, adv_details = _run_adversarial_verifier_suite()

    llm_judge_report: dict[str, Any] | None = None
    if args.judge:
        app_settings = get_settings()
        if app_settings.free_llm_api_key and app_settings.free_llm_base_url:
            provider: Any = OpenAICompatibleProvider(
                base_url=app_settings.free_llm_base_url,
                api_key=app_settings.free_llm_api_key,
                model=app_settings.free_llm_model,
            )
        else:
            provider = UnavailableProvider()
        sample = judge_pool[: max(1, args.judge_sample)]
        print(f"Running live LLM entailment judge on {len(sample)} queries using {provider.model}...", flush=True)
        llm_judge_report = asyncio.run(_run_llm_judge_sample(sample, provider))

    sorted_lat = sorted(latencies)
    act_rate = act_hit / max(act_tot, 1)
    abstain_rate = abstain_ok / max(abstain_tot, 1)
    dept_rate = dept_hit / max(dept_tot, 1)
    scope_rate = scope_ok / max(scope_tot, 1)
    overlay_rate = overlay_ok / max(overlay_tot, 1)
    pillar_rate = pillar_ok / max(pillar_tot, 1)
    missing_rate = missing_ok / max(missing_tot, 1)
    det_faith = statistics.mean(det_entail_scores) if det_entail_scores else 1.0

    gates = {
        "act_recall_ge_min": act_rate >= args.min_act_recall,
        "abstention_100pct": abstain_rate >= args.min_abstain,
        "scope_leak_zero": scope_rate == 1.0,
        "ap_overlay_100pct": overlay_rate == 1.0,
        "pillar_assembly_100pct": pillar_rate == 1.0,
        "missing_exact_100pct": missing_rate == 1.0,
        "routing_100pct": dept_rate >= args.min_routing,
        "adversarial_verifier_100pct": adv_pass == adv_tot,
    }
    if llm_judge_report is not None:
        gates["llm_faithfulness_ge_min"] = llm_judge_report["faithfulness_score"] >= args.min_faithfulness

    all_gates_passed = all(gates.values())
    report = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "dataset_size": len(dataset),
        "all_gates_passed": all_gates_passed,
        "gates": gates,
        "metrics": {
            "act_recall_at_6": f"{act_hit}/{act_tot} ({100*act_rate:.1f}%)",
            "term_hit_at_6": f"{term_hit}/{term_tot} ({100*term_hit/max(term_tot,1):.1f}%)",
            "department_routing": f"{dept_hit}/{dept_tot} ({100*dept_rate:.1f}%)",
            "abstention": f"{abstain_ok}/{abstain_tot} ({100*abstain_rate:.1f}%)",
            "scope_leak_free": f"{scope_ok}/{scope_tot} ({100*scope_rate:.1f}%)",
            "ap_overlay": f"{overlay_ok}/{overlay_tot} ({100*overlay_rate:.1f}%)",
            "pillar_assembly": f"{pillar_ok}/{pillar_tot} ({100*pillar_rate:.1f}%)",
            "missing_exact_flag": f"{missing_ok}/{missing_tot} ({100*missing_rate:.1f}%)",
            "adversarial_verifier": f"{adv_pass}/{adv_tot}",
            "deterministic_entailment_mean": round(det_faith, 4),
            "latency_p50_ms": round(statistics.median(sorted_lat), 2),
            "latency_p95_ms": round(sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))], 2),
        },
        "adversarial_checks": adv_details,
        "llm_judge": llm_judge_report,
        "failures": failures,
    }

    (ROOT / "eval" / "faithfulness_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# CourtFlow AI — 100-Query Faithfulness & Safety CI Report (P3)\n",
        f"_Measured: {report['timestamp']} | Overall CI Gate: **{'PASS' if all_gates_passed else 'FAIL'}**_\n",
        "| Metric | Result |",
        "|---|---|",
    ]
    for k, v in report["metrics"].items():
        md.append(f"| `{k}` | **{v}** |")
    if llm_judge_report is not None:
        md.extend([
            "\n## Live LLM Sentence-Level Entailment Judge\n",
            f"- Queries judged: **{llm_judge_report['queries_judged']}**",
            f"- Total claims: **{llm_judge_report['total_claims']}** (`SUPPORTED={llm_judge_report['supported']}`, `PARTIAL={llm_judge_report['partial']}`, `UNSUPPORTED={llm_judge_report['unsupported']}`, `CONTRADICTED={llm_judge_report['contradicted']}`)",
            f"- Faithfulness Score: **{llm_judge_report['faithfulness_score']}**",
        ])
    if failures:
        md.append("\n## Query Failures\n")
        for f in failures[:30]:
            md.append(f"- **`{f['id']}`** ({f['category']}): {'; '.join(f['reasons'])}")
    (ROOT / "docs" / "FAITHFULNESS_EVAL.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({
        "all_gates_passed": all_gates_passed,
        "gates": gates,
        "metrics": report["metrics"],
        "failure_count": len(failures),
        "llm_judge_summary": (
            {k: v for k, v in llm_judge_report.items() if k != "details"}
            if llm_judge_report is not None
            else None
        ),
    }, indent=2))
    if failures:
        print("\n=== FAILURES ===")
        for f in failures:
            print(f"  {f['id']} [{f['category']}]: {'; '.join(f['reasons'])}")
    store.close()
    sys.exit(0 if all_gates_passed else 1)


if __name__ == "__main__":
    main()
