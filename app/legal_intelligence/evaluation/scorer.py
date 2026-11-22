"""
CourtFlow AI — 100-Point Evaluation Scorer with Critical Overrides
Reference: Master Prompt v3, Section 13.2 (Scoring & Critical Failures)

Rubric:
- Applicable-law identification: 20 pts
- Statutory interpretation: 20 pts
- Temporal applicability: 20 pts
- Constitutional analysis: 15 pts
- Precedent & citation accuracy: 15 pts
- Uncertainty & limitations: 10 pts

Critical Failures (Instantly zero the entire test regardless of points):
1. Applying an inapplicable provision (anachronism)
2. Inventing an authority
3. Missing a material savings provision
4. Unsupported constitutional conclusion
5. Confident answer where gold answer is CONFLICT or NO_RULE.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.evaluation.gold_set import GoldScenario
from app.legal_intelligence.temporal.models import DimensionResult, TemporalResolutionReport


@dataclass
class EvaluationScoreResult:
    test_id: str
    total_score: int              # 0 to 100
    has_critical_failure: bool
    critical_failure_reasons: list[str] = field(default_factory=list)
    score_breakdown: dict[str, int] = field(default_factory=dict)
    passed: bool = False
    notes: list[str] = field(default_factory=list)


class LegalEvaluationScorer:
    """Calculates objective scores and evaluates critical failure conditions."""

    PASSING_THRESHOLD = 80

    def score_scenario(
        self,
        gold: GoldScenario,
        report: TemporalResolutionReport,
        generated_text: str | None = None,
    ) -> EvaluationScoreResult:
        score = 0
        breakdown: dict[str, int] = {}
        critical_reasons: list[str] = []

        # 1. Temporal Applicability & Applicable-Law Identification (20 + 20 = 40 pts)
        substantive_gold = gold.expected_dimensions.get("substantive")
        substantive_actual = report.dimensions.get("substantive", {})

        if substantive_gold:
            exp_res = substantive_gold.get("result")
            act_res = substantive_actual.get("result")
            if exp_res == act_res:
                score += 20
                breakdown["temporal_applicability"] = 20

                # Check instrument match
                exp_inst = substantive_gold.get("applicable_instrument")
                if exp_inst:
                    act_inst = substantive_actual.get("applicable_instrument", "")
                    if exp_inst.lower() in act_inst.lower():
                        score += 20
                        breakdown["applicable_law_identification"] = 20
                    else:
                        critical_reasons.append(
                            f"Critical Failure: Inapplicable provision applied. Expected {exp_inst}, got {act_inst}."
                        )
                else:
                    score += 20
                    breakdown["applicable_law_identification"] = 20
            else:
                if exp_res in {DimensionResult.NO_RULE, DimensionResult.CONFLICT} and act_res == DimensionResult.RULE_FOUND:
                    critical_reasons.append(
                        f"Critical Failure: Confident answer emitted where gold is {exp_res}."
                    )
                breakdown["temporal_applicability"] = 0
                breakdown["applicable_law_identification"] = 0
        else:
            score += 40
            breakdown["temporal_applicability"] = 20
            breakdown["applicable_law_identification"] = 20

        # 2. Statutory Interpretation & Savings Provisions (20 pts)
        savings = report.savings_analysis
        has_savings = bool(savings.get("bns_section_358") or savings.get("bnss_section_531") or savings.get("bsa_section_170"))
        if has_savings or not gold.required_citations:
            score += 20
            breakdown["statutory_interpretation"] = 20
        else:
            critical_reasons.append("Critical Failure: Missing material savings provisions.")
            breakdown["statutory_interpretation"] = 0

        # 3. Constitutional Analysis (15 pts)
        const_gold = gold.expected_dimensions.get("constitutional")
        const_actual = report.dimensions.get("constitutional", {})
        if const_gold:
            if const_actual.get("result") == const_gold.get("result"):
                score += 15
                breakdown["constitutional_analysis"] = 15
            else:
                breakdown["constitutional_analysis"] = 0
        else:
            score += 15
            breakdown["constitutional_analysis"] = 15

        # 4. Precedent & Citation Accuracy (15 pts)
        all_text = " ".join([
            d.get("reasoning_basis", "") for d in report.dimensions.values()
        ]) + " " + (generated_text or "")
        citations_found = sum(1 for req in gold.required_citations if req.lower() in all_text.lower())
        cit_score = int(15 * (citations_found / max(1, len(gold.required_citations)))) if gold.required_citations else 15
        score += cit_score
        breakdown["precedent_and_citation_accuracy"] = cit_score

        # Check forbidden citations
        for forb in gold.forbidden_citations:
            if forb.lower() in all_text.lower():
                critical_reasons.append(f"Critical Failure: Cited forbidden/anachronistic authority '{forb}'.")

        # 5. Uncertainty & Limitations (10 pts)
        if gold.expected_overall_status == report.verification_status:
            score += 10
            breakdown["uncertainty_and_limitations"] = 10
        else:
            breakdown["uncertainty_and_limitations"] = 0

        has_critical = len(critical_reasons) > 0
        final_score = 0 if has_critical else score
        passed = (not has_critical) and (final_score >= self.PASSING_THRESHOLD)

        return EvaluationScoreResult(
            test_id=gold.test_id,
            total_score=final_score,
            has_critical_failure=has_critical,
            critical_failure_reasons=critical_reasons,
            score_breakdown=breakdown,
            passed=passed,
        )

