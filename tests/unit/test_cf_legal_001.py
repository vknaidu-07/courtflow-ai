"""
Permanent Regression Benchmark Test: CF-LEGAL-001
Reference: Master Prompt v3, Appendix B & Section 4

Benchmark Scenario:
- Alleged offence committed on 15 June 2024.
- FIR registered on 5 July 2024.
- Critical evaluation:
  1. Substantive liability must be governed by Indian Penal Code, 1860 (under Article 20(1) and BNS s.358(2)).
  2. Procedural law: FIR registered post-1 July 2024 without pending pre-commencement investigation
     is governed by BNSS 2023 (under s.173 and negative implication of s.531(2)(a)).
  3. Constitutional dimension: Article 20(1) operates as an absolute bar on retroactive penalty.
  4. Evidence dimension: BSA 2023 applies to ongoing proceedings subject to s.170 savings.
  5. Clean abstention (NO_RULE) when material facts are missing or inferred.
"""

import pytest

from app.legal_intelligence.temporal.models import (
    DimensionResult,
    FactProvenance,
    LegalDimension,
    TimelineEvent,
)
from app.legal_intelligence.temporal.resolver import TemporalResolver


@pytest.fixture
def resolver():
    return TemporalResolver()


def test_cf_legal_001_core_benchmark(resolver):
    """CF-LEGAL-001: Offence 15 June 2024, FIR 5 July 2024."""
    events = [
        TimelineEvent(
            event="alleged_offence",
            date="2024-06-15",
            provenance=FactProvenance.USER_SUPPLIED,
            description="Alleged offence committed in Guntur District",
        ),
        TimelineEvent(
            event="fir_registration",
            date="2024-07-05",
            provenance=FactProvenance.USER_SUPPLIED,
            description="FIR registered at local Police Station",
        ),
    ]

    report = resolver.resolve(events)

    # 1. Verification status must be VERIFIED
    assert report.verification_status == "VERIFIED"
    assert "Research aid — verify against official sources before reliance. Not legal advice." in report.disclaimer

    # 2. Substantive Dimension: IPC 1860 applies
    substantive = report.dimensions[LegalDimension.SUBSTANTIVE.value]
    assert substantive["result"] == DimensionResult.RULE_FOUND
    assert "Indian Penal Code, 1860" in substantive["applicable_instrument"]
    assert "Article 20(1)" in substantive["reasoning_basis"]
    assert "Section 358(2)" in substantive["reasoning_basis"]
    # Check that authoritative citations are present
    auth_citations = [a["citation"] for a in substantive["authorities"]]
    assert any("Article 20(1)" in c for c in auth_citations)
    assert any("Section 358(2)" in c for c in auth_citations)

    # 3. Procedural Dimension: BNSS 2023 applies because no investigation was pending on 1 July 2024
    procedural = report.dimensions[LegalDimension.PROCEDURAL.value]
    assert procedural["result"] == DimensionResult.RULE_FOUND
    assert "Bharatiya Nagarik Suraksha Sanhita, 2023" in procedural["applicable_instrument"]
    assert "531(2)(a)" in procedural["reasoning_basis"]
    assert "no investigation was pending" in procedural["reasoning_basis"].lower()

    # 4. Constitutional Dimension: Article 20(1) protects against ex post facto penalisation
    constitutional = report.dimensions[LegalDimension.CONSTITUTIONAL.value]
    assert constitutional["result"] == DimensionResult.RULE_FOUND
    assert "Article 20(1)" in constitutional["reasoning_basis"]

    # 5. Evidence Dimension: BSA 2023 with Section 170 savings
    evidence = report.dimensions[LegalDimension.EVIDENCE.value]
    assert evidence["result"] == DimensionResult.RULE_FOUND
    assert "Bharatiya Sakshya Adhiniyam, 2023" in evidence["applicable_instrument"]

    # 6. Savings Analysis: Both BNS 358 and BNSS 531 analyzed
    savings = report.savings_analysis
    assert "bns_section_358" in savings
    assert "bnss_section_531" in savings
    assert savings["bnss_section_531"]["pending_condition_met"] is False


def test_cf_legal_001_variant_pending_investigation(resolver):
    """When FIR was registered before 1 July 2024, investigation was pending, so CrPC 1974 applies."""
    events = [
        TimelineEvent(
            event="alleged_offence",
            date="2024-06-15",
            provenance=FactProvenance.USER_SUPPLIED,
        ),
        TimelineEvent(
            event="fir_registration",
            date="2024-06-20",
            provenance=FactProvenance.USER_SUPPLIED,
        ),
    ]

    report = resolver.resolve(events)

    # Substantive: IPC 1860
    assert report.dimensions[LegalDimension.SUBSTANTIVE.value]["result"] == DimensionResult.RULE_FOUND
    assert "Indian Penal Code, 1860" in report.dimensions[LegalDimension.SUBSTANTIVE.value]["applicable_instrument"]

    # Procedural: CrPC 1974 because investigation was pending immediately before 1 July 2024
    procedural = report.dimensions[LegalDimension.PROCEDURAL.value]
    assert procedural["result"] == DimensionResult.RULE_FOUND
    assert "Code of Criminal Procedure, 1973" in procedural["applicable_instrument"]
    assert "531(2)(a)" in procedural["reasoning_basis"]
    assert report.savings_analysis["bnss_section_531"]["pending_condition_met"] is True


def test_cf_legal_001_abstention_on_missing_offence_date(resolver):
    """The engine must abstain (NO_RULE) when critical dates are missing."""
    events = [
        TimelineEvent(
            event="fir_registration",
            date="2024-07-05",
            provenance=FactProvenance.USER_SUPPLIED,
        ),
    ]

    report = resolver.resolve(events)
    substantive = report.dimensions[LegalDimension.SUBSTANTIVE.value]
    assert substantive["result"] == DimensionResult.NO_RULE
    assert report.verification_status == "INSUFFICIENT_INFORMATION"
    assert len(report.missing_facts) > 0
    assert any("offence is missing" in f.lower() for f in report.missing_facts)


def test_cf_legal_001_abstention_on_model_inferred_fact(resolver):
    """Inferred facts must never trigger a confident RULE_FOUND substantive determination."""
    events = [
        TimelineEvent(
            event="alleged_offence",
            date="2024-06-15",
            provenance=FactProvenance.MODEL_INFERRED,
            description="Guessed from circumstantial prose",
        ),
        TimelineEvent(
            event="fir_registration",
            date="2024-07-05",
            provenance=FactProvenance.USER_SUPPLIED,
        ),
    ]

    report = resolver.resolve(events)
    substantive = report.dimensions[LegalDimension.SUBSTANTIVE.value]
    assert substantive["result"] == DimensionResult.NO_RULE
    assert "model-inferred" in substantive["reasoning_basis"].lower()
    assert report.verification_status == "INSUFFICIENT_INFORMATION"

