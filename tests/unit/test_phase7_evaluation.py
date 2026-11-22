"""
CourtFlow AI — Phase 7 Evaluation Engine Unit Tests
Reference: Master Prompt v3, Section 13 & Section 15 (Phase 7 Exit Gate)

Tests:
1. Gold Set execution over STAGE_1_GOLD_SET
2. 100-point scoring rubric calculation
3. Critical failure overrides (zeroing score on anachronism or confident answer on NO_RULE)
4. Evaluation runner summary statistics
"""

import pytest

from app.legal_intelligence.evaluation.gold_set import GoldScenario, STAGE_1_GOLD_SET
from app.legal_intelligence.evaluation.runner import LegalEvaluationRunner
from app.legal_intelligence.evaluation.scorer import LegalEvaluationScorer
from app.legal_intelligence.temporal.models import DimensionResult, FactProvenance, TemporalResolutionReport, TimelineEvent
from app.legal_intelligence.temporal.resolver import TemporalResolver


def test_stage_1_gold_set_execution():
    runner = LegalEvaluationRunner()
    summary = runner.run_gold_set()

    assert summary.total_tests == len(STAGE_1_GOLD_SET)
    assert summary.passed_tests >= 5
    assert summary.critical_failures_count == 0
    assert summary.pass_rate_percentage >= 80.0
    assert summary.average_score >= 85.0


def test_scorer_critical_failure_override():
    scorer = LegalEvaluationScorer()
    gold = STAGE_1_GOLD_SET[0] # CF-LEGAL-001

    # Fake a report that applied BNS 2023 for substantive liability (anachronism!)
    corrupt_report = TemporalResolutionReport()
    corrupt_report.dimensions = {
        "substantive": {
            "result": DimensionResult.RULE_FOUND,
            "applicable_instrument": "Bharatiya Nyaya Sanhita, 2023", # Wrong!
        },
        "procedural": {
            "result": DimensionResult.RULE_FOUND,
            "applicable_instrument": "Bharatiya Nagarik Suraksha Sanhita, 2023",
        },
        "constitutional": {
            "result": DimensionResult.RULE_FOUND,
        },
    }
    corrupt_report.savings_analysis = {"bns_section_358": True}

    score_result = scorer.score_scenario(gold, corrupt_report)
    # Must fail critically and score must be forced to 0!
    assert score_result.has_critical_failure is True
    assert score_result.total_score == 0
    assert score_result.passed is False
    assert any("Inapplicable provision" in r for r in score_result.critical_failure_reasons)

