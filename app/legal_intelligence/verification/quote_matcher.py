"""
CourtFlow AI — Deterministic Quote Matcher
Reference: Master Prompt v3, Section 5.3 & Section 11.3 (Verification gates)

"Every quotation must be an exact substring of retrieved text and carry its source ID and location."
Failure to match marks the quote as UNVERIFIED/FABRICATED and blocks the overall VERIFIED status.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.legal_intelligence.sources.registry import ClaimStatus


@dataclass(frozen=True)
class QuoteVerificationResult:
    quote_text: str
    is_exact_match: bool
    matched_source_id: str | None
    matched_offset: int | None
    status: ClaimStatus
    failure_reason: str | None = None


class QuoteMatcher:
    """Verifies that quotes in generated responses are faithful exact substrings of retrieved text."""

    QUOTE_PATTERN = r'["“]([^"”]{15,})["”]'

    def extract_quotes(self, text: str) -> list[str]:
        if not text:
            return []
        matches = re.findall(self.QUOTE_PATTERN, text)
        return [m.strip() for m in matches if len(m.strip()) >= 15]

    def verify_quotes(
        self,
        generated_text: str,
        retrieved_sources: dict[str, str], # {source_id: full_source_text}
    ) -> list[QuoteVerificationResult]:
        results: list[QuoteVerificationResult] = []
        quotes = self.extract_quotes(generated_text)

        for quote in quotes:
            clean_quote = " ".join(quote.split())
            matched_source_id: str | None = None
            matched_offset: int | None = None

            for source_id, source_text in retrieved_sources.items():
                clean_source = " ".join(source_text.split())
                pos = clean_source.find(clean_quote)
                if pos != -1:
                    matched_source_id = source_id
                    matched_offset = pos
                    break

            if matched_source_id is not None:
                results.append(
                    QuoteVerificationResult(
                        quote_text=quote,
                        is_exact_match=True,
                        matched_source_id=matched_source_id,
                        matched_offset=matched_offset,
                        status=ClaimStatus.VERIFIED,
                    )
                )
            else:
                results.append(
                    QuoteVerificationResult(
                        quote_text=quote,
                        is_exact_match=False,
                        matched_source_id=None,
                        matched_offset=None,
                        status=ClaimStatus.UNVERIFIED,
                        failure_reason="Quote is not an exact substring of any retrieved and authorized source text.",
                    )
                )

        return results

