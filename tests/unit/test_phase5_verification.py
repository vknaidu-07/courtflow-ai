"""
CourtFlow AI — Phase 5 Verification Layer Unit & Failure Injection Tests
Reference: Master Prompt v3, Section 11.3 & Section 15 (Phase 5 Exit Gate: Failure injection tests)

Tests:
1. Deterministic Quote Matcher (exact match vs hallucinated quote)
2. Version Validator (temporal validity and anachronism traps)
3. Contradiction Detector (overconfidence on CONFLICT / substantive contradiction)
4. Legal Verification Gate Failure Injections:
   - Injection A: Missing mandatory disclaimer
   - Injection B: Fabricated quote
   - Injection C: Inapplicable anachronistic provision
   - Injection D: Overconfidence on unsettled High Court conflict
"""

import pytest

from app.legal_intelligence.sources.registry import ClaimStatus
from app.legal_intelligence.temporal.models import (
    DimensionResolution,
    DimensionResult,
    FactProvenance,
    LegalDimension,
    TemporalResolutionReport,
    TimelineEvent,
)
from app.legal_intelligence.verification.contradiction_detector import ContradictionDetector
from app.legal_intelligence.verification.quality_gate import LegalVerificationGate, REQUIRED_DISCLAIMER
from app.legal_intelligence.verification.quote_matcher import QuoteMatcher
from app.legal_intelligence.verification.version_validator import VersionValidator


@pytest.fixture
def clean_setup():
    gate = LegalVerificationGate()
    retrieved_sources = {
        "CONST-ART-20-1": (
            "No person shall be convicted of any offence except for violation of a law in force "
            "at the time of the commission of the act charged as an offence, nor be subjected to "
            "a penalty greater than that which might have been inflicted under the law in force "
            "at the time of the commission of the offence."
        ),
        "BNSS-SEC-531": (
            "if, immediately before the date on which this Sanhita comes into force, there is any "
            "appeal, application, trial, inquiry or investigation pending, then, such appeal, "
            "application, trial, inquiry or investigation shall be disposed of, continued, held "
            "or conducted, as the case may be, in accordance with the provisions of the Code of "
            "Criminal Procedure, 1973"
        ),
    }

    # Baseline CF-LEGAL-001 temporal report
    report = TemporalResolutionReport()
    report.dimensions = {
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
            "applicable_instrument": "Constitution of India, Article 20(1)",
        },
    }
    return gate, retrieved_sources, report


def test_quote_matcher_exact_vs_fabricated():
    matcher = QuoteMatcher()
    sources = {
        "SOURCE_A": "The investigation shall be conducted in accordance with the Code of Criminal Procedure, 1973.",
    }

    # Exact quote
    good_text = 'As held by the court: "The investigation shall be conducted in accordance with the Code of Criminal Procedure, 1973."'
    results = matcher.verify_quotes(good_text, sources)
    assert len(results) == 1
    assert results[0].is_exact_match is True
    assert results[0].status == ClaimStatus.VERIFIED
    assert results[0].matched_source_id == "SOURCE_A"

    # Fabricated / Hallucinated quote
    bad_text = 'The Supreme Court held that "the accused has an unfettered absolute entitlement to complete immunity under Section 999."'
    results_bad = matcher.verify_quotes(bad_text, sources)
    assert len(results_bad) == 1
    assert results_bad[0].is_exact_match is False
    assert results_bad[0].status == ClaimStatus.UNVERIFIED


def test_version_validator_anachronism_trap():
    validator = VersionValidator()

    # Offence on 15 June 2024: IPC 302 is valid
    good_text = "The charge is framed under Section 302 IPC."
    checks_good = validator.validate_citations_against_event(good_text, event_date_iso="2024-06-15")
    assert len(checks_good) == 1
    assert checks_good[0].exists_in_ledger is True
    assert checks_good[0].is_in_force_on_date is True

    # Offence on 15 June 2024: BNS 103 is an anachronism!
    bad_text = "The charge is framed under Section 103 BNS."
    checks_bad = validator.validate_citations_against_event(bad_text, event_date_iso="2024-06-15")
    assert len(checks_bad) == 1
    assert checks_bad[0].exists_in_ledger is True
    assert checks_bad[0].is_in_force_on_date is False
    assert "CRITICAL ANACHRONISM" in checks_bad[0].details


def test_contradiction_detector_catches_overconfidence_on_conflict():
    detector = ContradictionDetector()
    report = TemporalResolutionReport()
    report.dimensions = {
        "procedural": {
            "result": DimensionResult.CONFLICT,
            "applicable_instrument": "Unsettled High Court Divergence",
        }
    }

    overconfident_text = "It is settled law that petitions under section 482 must be rejected."
    alerts = detector.detect_contradictions(overconfident_text, report)
    assert len(alerts) >= 1
    assert alerts[0].check_name == "OVERCONFIDENCE_ON_UNSETTLED_LAW"
    assert alerts[0].blocks_verification is True


def test_quality_gate_clean_pass(clean_setup):
    gate, retrieved_sources, report = clean_setup

    clean_response = (
        "Analysis of temporal transition:\n"
        "Under Section 302 IPC, substantive liability is determined by the law in force at the time of commission.\n"
        'Article 20(1) mandates: "No person shall be convicted of any offence except for violation of a law in force at the time of the commission of the act charged as an offence, nor be subjected to a penalty greater than that which might have been inflicted under the law in force at the time of the commission of the offence."\n'
        f"Conclusion: IPC governs substantive liability.\n\n{REQUIRED_DISCLAIMER}"
    )

    verification = gate.verify_response(
        clean_response,
        retrieved_sources,
        report,
        event_date_iso="2024-06-15",
    )
    assert verification.overall_status == ClaimStatus.VERIFIED
    assert len(verification.failed_checks) == 0
    assert "LEGAL_DISCLAIMER_CHECK" in verification.passed_checks
    assert "QUOTE_FIDELITY_CHECK" in verification.passed_checks
    assert "STATUTORY_VERSION_CHECK" in verification.passed_checks


def test_failure_injection_missing_disclaimer(clean_setup):
    gate, retrieved_sources, report = clean_setup

    response_no_disclaimer = (
        "Under Section 302 IPC, substantive liability is governed by the pre-2024 law."
    )

    verification = gate.verify_response(
        response_no_disclaimer,
        retrieved_sources,
        report,
        event_date_iso="2024-06-15",
    )
    assert verification.overall_status == ClaimStatus.UNVERIFIED
    assert "LEGAL_DISCLAIMER_CHECK" in verification.failed_checks
    assert any("disclaimer was missing" in lim for lim in verification.limitations)


def test_failure_injection_fabricated_quote(clean_setup):
    gate, retrieved_sources, report = clean_setup

    response_hallucinated_quote = (
        'The Supreme Court famously ruled: "All criminal laws shall instantly apply retrospectively without any exception whatever."\n'
        f"Under Section 302 IPC.\n{REQUIRED_DISCLAIMER}"
    )

    verification = gate.verify_response(
        response_hallucinated_quote,
        retrieved_sources,
        report,
        event_date_iso="2024-06-15",
    )
    assert verification.overall_status == ClaimStatus.UNVERIFIED
    assert "QUOTE_FIDELITY_CHECK" in verification.failed_checks
    assert any("Unverified or ungrounded quote" in lim for lim in verification.limitations)


def test_failure_injection_anachronistic_statute(clean_setup):
    gate, retrieved_sources, report = clean_setup

    response_wrong_code = (
        f"The accused must be tried under Section 103 BNS for the murder committed on 15 June 2024.\n{REQUIRED_DISCLAIMER}"
    )

    verification = gate.verify_response(
        response_wrong_code,
        retrieved_sources,
        report,
        event_date_iso="2024-06-15",
    )
    assert verification.overall_status == ClaimStatus.UNVERIFIED
    assert "STATUTORY_VERSION_CHECK" in verification.failed_checks
    assert any("CRITICAL ANACHRONISM" in lim for lim in verification.limitations)

