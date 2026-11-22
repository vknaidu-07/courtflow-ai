"""
CourtFlow AI — Statutory Version Validator
Reference: Master Prompt v3, Section 11.3 (Verification gates)

Verifies that all acts and sections cited in a legal output exist in the version ledger
and were legally in force on the relevant event date.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.legal_intelligence.retrieval.citation_extractor import CitationExtractor, ExtractedCitation
from app.legal_intelligence.sources.ledger import ProvisionRecord, ProvisionVersionLedger
from app.legal_intelligence.sources.registry import ClaimStatus


@dataclass(frozen=True)
class VersionValidationCheck:
    citation: ExtractedCitation
    exists_in_ledger: bool
    is_in_force_on_date: bool
    status: ClaimStatus
    details: str = ""


class VersionValidator:
    """Validates that cited legal provisions exist and match temporal validity."""

    def __init__(self, ledger: ProvisionVersionLedger | None = None) -> None:
        self.ledger = ledger or ProvisionVersionLedger()
        self.extractor = CitationExtractor()

    def validate_citations_against_event(
        self,
        text: str,
        event_date_iso: str | None,
        dimension_scope: str = "substantive",
    ) -> list[VersionValidationCheck]:
        results: list[VersionValidationCheck] = []
        citations = self.extractor.extract_citations(text)

        for cit in citations:
            if cit.statute_normalized == "Precedent Citation":
                continue

            sec_clean = cit.section_normalized.replace("Art.", "").strip()
            records = self.ledger.search_by_act_and_section(cit.statute_normalized, sec_clean)

            if not records:
                results.append(
                    VersionValidationCheck(
                        citation=cit,
                        exists_in_ledger=False,
                        is_in_force_on_date=False,
                        status=ClaimStatus.UNVERIFIED,
                        details=f"Provision {cit.raw_text} not found in verified ledger.",
                    )
                )
                continue

            # If an event date is provided and we are evaluating substantive validity
            in_force = True
            details = "Valid point-in-time statutory provision."
            status = ClaimStatus.VERIFIED

            if event_date_iso and dimension_scope == "substantive":
                # Check if any matching record was in force on the date
                date_matches = [r for r in records if r.is_in_force_on(event_date_iso)]
                if not date_matches:
                    in_force = False
                    status = ClaimStatus.UNVERIFIED
                    rec = records[0]
                    details = (
                        f"CRITICAL ANACHRONISM: {rec.act_name} Section {rec.section_number} was not in force on {event_date_iso[:10]}. "
                        f"Enacted/valid from {rec.valid_from[:10]} to {rec.valid_until[:10] if rec.valid_until else 'ongoing'}. "
                        "Violates Article 20(1) non-retroactivity."
                    )

            results.append(
                VersionValidationCheck(
                    citation=cit,
                    exists_in_ledger=True,
                    is_in_force_on_date=in_force,
                    status=status,
                    details=details,
                )
            )

        return results

