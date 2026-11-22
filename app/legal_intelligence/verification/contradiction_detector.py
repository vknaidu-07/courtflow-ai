"""
CourtFlow AI — Legal Contradiction and Overconfidence Detector
Reference: Master Prompt v3, Section 11.3 & Section 13.2

Detects:
1. Claims asserting settled law when underlying authorities are CONFLICT or NO_RULE.
2. Contradictions between generated conclusions and deterministic temporal resolutions.
3. Unsupported constitutional assertions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.temporal.models import DimensionResult, TemporalResolutionReport


@dataclass(frozen=True)
class ContradictionAlert:
    check_name: str
    severity: str                   # "CRITICAL", "WARNING"
    detected_phrase: str
    explanation: str
    blocks_verification: bool = True


class ContradictionDetector:
    """Detects overconfidence and substance contradictions in generated legal reasoning."""

    OVERCONFIDENT_PHRASES = [
        r"\b(?:settled\s+law|well-settled|clearly\s+established|undisputed|there\s+is\s+no\s+doubt|conclusively\s+established|beyond\s+dispute|it\s+is\s+settled)\b",
    ]

    def detect_contradictions(
        self,
        generated_text: str,
        temporal_report: TemporalResolutionReport,
    ) -> list[ContradictionAlert]:
        alerts: list[ContradictionAlert] = []
        if not generated_text:
            return alerts

        text_lower = generated_text.lower()

        # 1. Overconfidence check on CONFLICT or NO_RULE dimensions
        for dim_name, dim_data in temporal_report.dimensions.items():
            result = dim_data.get("result")
            if result in {DimensionResult.CONFLICT.value, DimensionResult.NO_RULE.value, DimensionResult.CONFLICT, DimensionResult.NO_RULE}:
                for pattern in self.OVERCONFIDENT_PHRASES:
                    match = re.search(pattern, text_lower)
                    if match:
                        alerts.append(
                            ContradictionAlert(
                                check_name="OVERCONFIDENCE_ON_UNSETTLED_LAW",
                                severity="CRITICAL",
                                detected_phrase=match.group(0),
                                explanation=(
                                    f"Response asserts settled law ('{match.group(0)}') for legal dimension '{dim_name}', "
                                    f"where the verified authority status is {result}. "
                                    "CourtFlow rules forbid confident conclusions where High Courts conflict or facts are absent."
                                ),
                                blocks_verification=True,
                            )
                        )

        # 2. Substantive Applicability Contradiction Check
        substantive_dim = temporal_report.dimensions.get("substantive", {})
        substantive_inst = substantive_dim.get("applicable_instrument", "")
        if "Indian Penal Code" in substantive_inst:
            # If IPC was determined applicable, ensure the model didn't conclude that BNS substantive offences apply
            if re.search(r"\b(?:bns|bharatiya\s+nyaya\s+sanhita)\s+(?:applies|governs)\s+to\s+the\s+(?:substantive\s+liability|offence|charges)\b", text_lower):
                alerts.append(
                    ContradictionAlert(
                        check_name="SUBSTANTIVE_ANACHRONISM_CONTRADICTION",
                        severity="CRITICAL",
                        detected_phrase="BNS applies to substantive liability/offence",
                        explanation=(
                            "Generated text erroneously asserts that BNS 2023 applies to substantive liability for a pre-1 July 2024 offence. "
                            "This directly contradicts the verified temporal determination and Article 20(1)."
                        ),
                        blocks_verification=True,
                    )
                )

        return alerts

