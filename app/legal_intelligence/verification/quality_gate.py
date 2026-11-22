"""
CourtFlow AI — Deterministic Legal Verification Gate
Reference: Master Prompt v3, Section 5, 11.3 & Section 15 (Phase 5 Exit Gate)

Executes multi-stage deterministic verification on AI-generated legal research output
before presenting it to district court staff.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.sources.registry import ClaimStatus
from app.legal_intelligence.temporal.models import TemporalResolutionReport
from app.legal_intelligence.verification.contradiction_detector import ContradictionAlert, ContradictionDetector
from app.legal_intelligence.verification.quote_matcher import QuoteMatcher, QuoteVerificationResult
from app.legal_intelligence.verification.version_validator import VersionValidationCheck, VersionValidator

REQUIRED_DISCLAIMER = "Research aid — verify against official sources before reliance. Not legal advice."


@dataclass
class VerificationReport:
    overall_status: ClaimStatus
    disclaimer_present: bool
    quote_results: list[QuoteVerificationResult] = field(default_factory=list)
    version_results: list[VersionValidationCheck] = field(default_factory=list)
    contradiction_alerts: list[ContradictionAlert] = field(default_factory=list)
    passed_checks: list[str] = field(default_factory=list)
    failed_checks: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_status": self.overall_status.value,
            "disclaimer_present": self.disclaimer_present,
            "passed_checks": self.passed_checks,
            "failed_checks": self.failed_checks,
            "limitations": self.limitations,
            "quotes_verified": len([q for q in self.quote_results if q.is_exact_match]),
            "quotes_total": len(self.quote_results),
            "contradiction_alerts_count": len(self.contradiction_alerts),
        }


class LegalVerificationGate:
    """Master deterministic verification gate."""

    def __init__(self) -> None:
        self.quote_matcher = QuoteMatcher()
        self.version_validator = VersionValidator()
        self.contradiction_detector = ContradictionDetector()

    def verify_response(
        self,
        generated_text: str,
        retrieved_sources: dict[str, str], # {source_id: full_text}
        temporal_report: TemporalResolutionReport,
        event_date_iso: str | None = None,
    ) -> VerificationReport:
        passed: list[str] = []
        failed: list[str] = []
        limitations: list[str] = []

        # 1. Mandatory Disclaimer Check
        disclaimer_present = REQUIRED_DISCLAIMER.lower() in generated_text.lower()
        if disclaimer_present:
            passed.append("LEGAL_DISCLAIMER_CHECK")
        else:
            failed.append("LEGAL_DISCLAIMER_CHECK")
            limitations.append("Mandatory research-aid disclaimer was missing.")

        # 2. Quote Exact-Match Verification
        quote_results = self.quote_matcher.verify_quotes(generated_text, retrieved_sources)
        all_quotes_exact = all(q.is_exact_match for q in quote_results)
        if all_quotes_exact:
            passed.append("QUOTE_FIDELITY_CHECK")
        else:
            failed.append("QUOTE_FIDELITY_CHECK")
            for q in quote_results:
                if not q.is_exact_match:
                    limitations.append(f"Unverified or ungrounded quote detected: '{q.quote_text[:60]}...'")

        # 3. Version & Point-in-time In-Force Verification
        version_results = self.version_validator.validate_citations_against_event(
            generated_text,
            event_date_iso=event_date_iso,
            dimension_scope="substantive",
        )
        all_versions_valid = all(v.exists_in_ledger and v.is_in_force_on_date for v in version_results)
        if all_versions_valid:
            passed.append("STATUTORY_VERSION_CHECK")
        else:
            failed.append("STATUTORY_VERSION_CHECK")
            for v in version_results:
                if not v.is_in_force_on_date:
                    limitations.append(v.details)

        # 4. Contradiction & Overconfidence Detection
        contradiction_alerts = self.contradiction_detector.detect_contradictions(generated_text, temporal_report)
        critical_alerts = [a for a in contradiction_alerts if a.blocks_verification]
        if not critical_alerts:
            passed.append("CONTRADICTION_AND_OVERCONFIDENCE_CHECK")
        else:
            failed.append("CONTRADICTION_AND_OVERCONFIDENCE_CHECK")
            for a in critical_alerts:
                limitations.append(f"Contradiction alert [{a.check_name}]: {a.explanation}")

        # Compute Overall Claim Status
        if failed:
            if any(a.check_name == "OVERCONFIDENCE_ON_UNSETTLED_LAW" for a in contradiction_alerts):
                overall_status = ClaimStatus.CONFLICTING_AUTHORITIES
            else:
                overall_status = ClaimStatus.UNVERIFIED
        else:
            overall_status = ClaimStatus.VERIFIED

        return VerificationReport(
            overall_status=overall_status,
            disclaimer_present=disclaimer_present,
            quote_results=quote_results,
            version_results=version_results,
            contradiction_alerts=contradiction_alerts,
            passed_checks=passed,
            failed_checks=failed,
            limitations=limitations,
        )

