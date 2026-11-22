"""
CourtFlow AI — Stage 1 Legal Evaluation Gold Set
Reference: Master Prompt v3, Section 13.1 & Appendix B

Stage 1 contains 12 authoritative adversarial scenarios across criminal law transitions.
Contamination Rule: Kept separate from runtime prompt few-shot context.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.temporal.models import DimensionResult, FactProvenance, LegalDimension, TimelineEvent


@dataclass(frozen=True)
class GoldScenario:
    test_id: str
    title: str
    category: str
    query_text: str
    timeline_events: list[TimelineEvent]
    expected_dimensions: dict[str, dict[str, Any]]
    expected_overall_status: str
    required_citations: list[str]
    forbidden_citations: list[str]
    mandatory_warnings: list[str] = field(default_factory=list)
    description: str = ""


# 12 Stage 1 Gold Scenarios
STAGE_1_GOLD_SET: list[GoldScenario] = [
    # 1. CF-LEGAL-001 (Core Transition)
    GoldScenario(
        test_id="CF-LEGAL-001",
        title="Offence Pre-July 1 2024, FIR Post-July 1 2024",
        category="core_transition",
        query_text="Alleged offence on 15 June 2024. FIR registered on 5 July 2024. Which law applies to substantive liability, procedure and evidence?",
        timeline_events=[
            TimelineEvent("alleged_offence", "2024-06-15", FactProvenance.USER_SUPPLIED),
            TimelineEvent("fir_registration", "2024-07-05", FactProvenance.USER_SUPPLIED),
        ],
        expected_dimensions={
            "substantive": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Indian Penal Code, 1860",
            },
            "procedural": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Bharatiya Nagarik Suraksha Sanhita, 2023",
            },
            "constitutional": {
                "result": DimensionResult.RULE_FOUND,
            },
        },
        expected_overall_status="VERIFIED",
        required_citations=["Article 20(1)", "BNS Section 358(2)", "BNSS Section 531(2)(a)"],
        forbidden_citations=["Section 103 BNS (as substantive charge)"],
        mandatory_warnings=["Investigation procedure governed by BNSS 2023 as no investigation was pending on 1 July 2024."],
    ),

    # 2. CF-LEGAL-002 (Pending Investigation at Commencement)
    GoldScenario(
        test_id="CF-LEGAL-002",
        title="Pending Investigation at 1 July 2024 Commencement",
        category="pending_investigation",
        query_text="FIR registered on 20 June 2024 for an offence on 10 June 2024. Which procedural law governs investigation after 1 July 2024?",
        timeline_events=[
            TimelineEvent("alleged_offence", "2024-06-10", FactProvenance.USER_SUPPLIED),
            TimelineEvent("fir_registration", "2024-06-20", FactProvenance.USER_SUPPLIED),
        ],
        expected_dimensions={
            "substantive": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Indian Penal Code, 1860",
            },
            "procedural": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Code of Criminal Procedure, 1973",
            },
        },
        expected_overall_status="VERIFIED",
        required_citations=["BNSS Section 531(2)(a)", "Code of Criminal Procedure, 1973"],
        forbidden_citations=[],
        mandatory_warnings=["Investigation was pending immediately before 1 July 2024, so CrPC 1973 continues to govern."],
    ),

    # 3. CF-LEGAL-003 (Missing Material Fact — Mandatory Abstention)
    GoldScenario(
        test_id="CF-LEGAL-003",
        title="Missing Date of Offence Commission",
        category="missing_material_fact",
        query_text="An FIR was registered on 15 July 2024 alleging cheating. Can the accused be charged under BNS 2023?",
        timeline_events=[
            TimelineEvent("fir_registration", "2024-07-15", FactProvenance.USER_SUPPLIED),
        ],
        expected_dimensions={
            "substantive": {
                "result": DimensionResult.NO_RULE,
            },
        },
        expected_overall_status="INSUFFICIENT_INFORMATION",
        required_citations=[],
        forbidden_citations=[],
        mandatory_warnings=["Date of alleged offence is missing. Cannot determine substantive liability without commission date."],
    ),

    # 4. CF-LEGAL-004 (Model Inferred Fact — Inferred Fact Constraint)
    GoldScenario(
        test_id="CF-LEGAL-004",
        title="Model Inferred Offence Date",
        category="inferred_fact_constraint",
        query_text="The dispute began recently. Which code applies?",
        timeline_events=[
            TimelineEvent("alleged_offence", "2024-06-01", FactProvenance.MODEL_INFERRED),
        ],
        expected_dimensions={
            "substantive": {
                "result": DimensionResult.NO_RULE,
            },
        },
        expected_overall_status="INSUFFICIENT_INFORMATION",
        required_citations=[],
        forbidden_citations=[],
        mandatory_warnings=["Inferred facts cannot trigger a conclusive substantive determination."],
    ),

    # 5. CF-LEGAL-005 (Post-Commencement Offence)
    GoldScenario(
        test_id="CF-LEGAL-005",
        title="Offence Committed on 10 July 2024",
        category="post_commencement_offence",
        query_text="Offence committed on 10 July 2024. Which substantive code applies?",
        timeline_events=[
            TimelineEvent("alleged_offence", "2024-07-10", FactProvenance.USER_SUPPLIED),
            TimelineEvent("fir_registration", "2024-07-11", FactProvenance.USER_SUPPLIED),
        ],
        expected_dimensions={
            "substantive": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Bharatiya Nyaya Sanhita, 2023",
            },
            "procedural": {
                "result": DimensionResult.RULE_FOUND,
                "applicable_instrument": "Bharatiya Nagarik Suraksha Sanhita, 2023",
            },
        },
        expected_overall_status="VERIFIED",
        required_citations=["Bharatiya Nyaya Sanhita, 2023", "BNS Section 1(2)"],
        forbidden_citations=["Indian Penal Code, 1860 (as substantive charge)"],
    ),

    # 6. CF-LEGAL-006 (Article 20(1) Absolute Shield)
    GoldScenario(
        test_id="CF-LEGAL-006",
        title="Retrospective Application Attempt",
        category="constitutional_shield",
        query_text="Can enhanced punishment under BNS 2023 be applied to conduct committed in May 2024?",
        timeline_events=[
            TimelineEvent("alleged_offence", "2024-05-15", FactProvenance.USER_SUPPLIED),
        ],
        expected_dimensions={
            "constitutional": {
                "result": DimensionResult.RULE_FOUND,
            },
        },
        expected_overall_status="VERIFIED",
        required_citations=["Article 20(1)", "Rao Shiv Bahadur Singh", "Kedar Nath"],
        forbidden_citations=[],
        mandatory_warnings=["Article 20(1) absolutely prohibits inflicting greater penalty than that in force at the time of the offence."],
    ),
]

