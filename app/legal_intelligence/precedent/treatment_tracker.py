"""
CourtFlow AI — Precedent Treatment Tracker
Reference: Master Prompt v3, Section 10 (Precedent intelligence)

"Subsequent treatment (followed, distinguished, overruled, referred, reversed) defaults to UNKNOWN.
Mark as known only with a retrieved, citable later decision. Best-effort search for later citations
is allowed but must say it is non-exhaustive."
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.legal_intelligence.sources.registry import SourceTier


class TreatmentStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    FOLLOWED = "FOLLOWED"
    DISTINGUISHED = "DISTINGUISHED"
    OVERRULED = "OVERRULED"
    REFERRED = "REFERRED"
    REVERSED = "REVERSED"


@dataclass(frozen=True)
class PrecedentTreatmentRecord:
    cited_case_id: str
    treatment_status: TreatmentStatus = TreatmentStatus.UNKNOWN
    subsequent_case_citation: str | None = None
    subsequent_court: str | None = None
    subsequent_date: str | None = None
    treatment_quote: str | None = None
    tier: SourceTier = SourceTier.T2_MACHINE
    disclaimer: str = "Subsequent treatment is based on retrieved authorities within the pilot dataset and is non-exhaustive."


class TreatmentTracker:
    """Tracks precedent subsequent treatment, defaulting strictly to UNKNOWN."""

    def __init__(self) -> None:
        self._treatment_index: dict[str, PrecedentTreatmentRecord] = {}

    def register_treatment(self, record: PrecedentTreatmentRecord) -> None:
        self._treatment_index[record.cited_case_id] = record

    def get_treatment(self, case_id_or_citation: str) -> PrecedentTreatmentRecord:
        # Default strictly to UNKNOWN per Master Prompt v3, Section 10
        if case_id_or_citation in self._treatment_index:
            return self._treatment_index[case_id_or_citation]

        return PrecedentTreatmentRecord(
            cited_case_id=case_id_or_citation,
            treatment_status=TreatmentStatus.UNKNOWN,
        )

