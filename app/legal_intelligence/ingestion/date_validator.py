"""
CourtFlow AI — Date Integrity Validator
Reference: Master Prompt v3, Section 9.5 & Appendix A (Date integrity critical checks)

Cross-validates decision_date against the CNR year/suffix and dates parsed from
judgment text to trap corrupt date metadata (e.g. 1999 metadata on 2018 judgments).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class DateIntegrityStatus(str, Enum):
    DATE_VERIFIED = "DATE_VERIFIED"
    DATE_DISAGREEMENT = "DATE_DISAGREEMENT"
    DATE_UNVERIFIED = "DATE_UNVERIFIED"


@dataclass(frozen=True)
class DateValidationResult:
    status: DateIntegrityStatus
    authoritative_date: str | None
    authoritative_year: int | None
    metadata_date: str | None
    cnr_year: int | None
    text_date: str | None
    disagreement_notes: str = ""
    is_safe_for_temporal_filtering: bool = False


class DateIntegrityValidator:
    """Validates judgment decision dates across metadata, CNR identifiers, and text."""

    MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
        "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
        "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    }

    # Common judicial date patterns:
    # "DATED: 29th November 2018", "Dated this the 15th day of June, 2024"
    # "Pronounced on : 12.08.2023", "Judgment reserved on ... delivered on 05-07-2024"
    TEXT_DATE_PATTERNS = [
        # "DATED: 29th November 2018" or "29 November 2018"
        r"(?:dated|pronounced\s+on|delivered\s+on|order\s+dated)?\s*:?\s*([0-9]{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+([12][0-9]{3})\b",
        # "15.06.2024" or "15-06-2024" or "15/06/2024"
        r"\b([0-9]{1,2})[\.\-/]([0-9]{1,2})[\.\-/]([12][0-9]{3})\b",
    ]

    def extract_cnr_year(self, cnr: str | None) -> int | None:
        if not cnr or len(cnr.strip()) < 14:
            return None
        cleaned = cnr.strip().upper()
        # Look for 4-digit year at the end of CNR (e.g. APHC010123452024)
        match = re.search(r"([12][0-9]{3})$", cleaned)
        if match:
            return int(match.group(1))
        return None

    def extract_text_date(self, text: str | None) -> tuple[str | None, int | None]:
        if not text:
            return None, None

        # Search the first 2500 characters (header) and last 1500 characters (order/signature)
        header_sample = text[:2500]
        footer_sample = text[-1500:] if len(text) > 2500 else ""
        sample = header_sample + "\n" + footer_sample

        for pattern in self.TEXT_DATE_PATTERNS:
            for match in re.finditer(pattern, sample, flags=re.IGNORECASE):
                groups = match.groups()
                if len(groups) == 3:
                    p1, p2, p3 = groups
                    year = int(p3)
                    if 1950 <= year <= 2030:
                        month_str = p2.lower()
                        if month_str in self.MONTHS:
                            month = self.MONTHS[month_str]
                            day = int(p1)
                            return f"{year:04d}-{month:02d}-{day:02d}", year
                        elif p1.isdigit() and p2.isdigit():
                            day = int(p1)
                            month = int(p2)
                            if 1 <= month <= 12 and 1 <= day <= 31:
                                return f"{year:04d}-{month:02d}-{day:02d}", year
        return None, None

    def validate_date(
        self,
        metadata_date: str | None,
        cnr: str | None = None,
        text: str | None = None,
    ) -> DateValidationResult:
        meta_year: int | None = None
        clean_meta_date: str | None = None
        if metadata_date:
            m = re.search(r"([12][0-9]{3})", metadata_date)
            if m:
                meta_year = int(m.group(1))
                clean_meta_date = metadata_date[:10]

        cnr_year = self.extract_cnr_year(cnr)
        text_date, text_year = self.extract_text_date(text)

        # Disagreement detection rule:
        # If metadata_year exists and (cnr_year or text_year) exists, check if they diverge by >= 1 year
        disagreements = []
        if meta_year and text_year and abs(meta_year - text_year) > 0:
            disagreements.append(f"Metadata year {meta_year} contradicts text date {text_date}")
        if meta_year and cnr_year and abs(meta_year - cnr_year) > 1: # CNR may be registration year
            disagreements.append(f"Metadata year {meta_year} sharply deviates from CNR year {cnr_year}")

        if disagreements:
            # Authoritative resolution: text_date > cnr_year > metadata
            auth_date = text_date or clean_meta_date
            auth_year = text_year or cnr_year or meta_year
            return DateValidationResult(
                status=DateIntegrityStatus.DATE_DISAGREEMENT,
                authoritative_date=auth_date,
                authoritative_year=auth_year,
                metadata_date=clean_meta_date,
                cnr_year=cnr_year,
                text_date=text_date,
                disagreement_notes="; ".join(disagreements),
                is_safe_for_temporal_filtering=False,
            )

        if text_date:
            return DateValidationResult(
                status=DateIntegrityStatus.DATE_VERIFIED,
                authoritative_date=text_date,
                authoritative_year=text_year,
                metadata_date=clean_meta_date,
                cnr_year=cnr_year,
                text_date=text_date,
                is_safe_for_temporal_filtering=True,
            )

        if clean_meta_date:
            return DateValidationResult(
                status=DateIntegrityStatus.DATE_VERIFIED,
                authoritative_date=clean_meta_date,
                authoritative_year=meta_year,
                metadata_date=clean_meta_date,
                cnr_year=cnr_year,
                text_date=None,
                is_safe_for_temporal_filtering=True,
            )

        return DateValidationResult(
            status=DateIntegrityStatus.DATE_UNVERIFIED,
            authoritative_date=None,
            authoritative_year=None,
            metadata_date=None,
            cnr_year=cnr_year,
            text_date=None,
            disagreement_notes="No verifiable date found in metadata, CNR, or judgment text.",
            is_safe_for_temporal_filtering=False,
        )

