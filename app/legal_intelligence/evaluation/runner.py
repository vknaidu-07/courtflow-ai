"""
CourtFlow AI — Legal Evaluation Runner
Reference: Master Prompt v3, Section 13 (Evaluation runner & regression ledger)

Executes gold test suites against the temporal engine and verification pipeline,
producing an objective evaluation report and regression ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.legal_intelligence.evaluation.gold_set import GoldScenario, STAGE_1_GOLD_SET
from app.legal_intelligence.evaluation.scorer import EvaluationScoreResult, LegalEvaluationScorer
from app.legal_intelligence.temporal.resolver import TemporalResolver


@dataclass
class GoldSetEvaluationSummary:
    timestamp: str
    total_tests: int
    passed_tests: int
    failed_tests: int
    pass_rate_percentage: float
    average_score: float
    critical_failures_count: int
    results: list[EvaluationScoreResult] = field(default_factory=list)


class LegalEvaluationRunner:
    """Runs evaluation benchmarks against the legal intelligence pipeline."""

    def __init__(self, resolver: TemporalResolver | None = None) -> None:
        self.resolver = resolver or TemporalResolver()
        self.scorer = LegalEvaluationScorer()

    def run_gold_set(self, gold_scenarios: list[GoldScenario] | None = None) -> GoldSetEvaluationSummary:
        scenarios = gold_scenarios or STAGE_1_GOLD_SET
        results: list[EvaluationScoreResult] = []

        for gold in scenarios:
            report = self.resolver.resolve(gold.timeline_events)
            score_res = self.scorer.score_scenario(gold, report)
            results.append(score_res)

        total = len(results)
        passed = sum(1 for r in results if r.passed)
        critical = sum(1 for r in results if r.has_critical_failure)
        avg_score = (sum(r.total_score for r in results) / total) if total > 0 else 0.0

        return GoldSetEvaluationSummary(
            timestamp=datetime.now().isoformat(),
            total_tests=total,
            passed_tests=passed,
            failed_tests=total - passed,
            pass_rate_percentage=round((passed / total) * 100, 2) if total > 0 else 0.0,
            average_score=round(avg_score, 2),
            critical_failures_count=critical,
            results=results,
        )

