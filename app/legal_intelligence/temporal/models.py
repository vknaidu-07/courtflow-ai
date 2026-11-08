"""
CourtFlow AI — Temporal Applicability Data Models
Reference: Master Prompt v3, Section 8

Data models for temporal applicability resolution, timeline facts provenance,
rule records, and three-valued determination outcomes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class LegalDimension(str, Enum):
    SUBSTANTIVE = "substantive"
    PROCEDURAL = "procedural"
    EVIDENCE = "evidence"
    CONSTITUTIONAL = "constitutional"


class DimensionResult(str, Enum):
    RULE_FOUND = "RULE_FOUND"
    CONFLICT = "CONFLICT"
    NO_RULE = "NO_RULE"


class FactProvenance(str, Enum):
    USER_SUPPLIED = "user_supplied"
    EXTRACTED_FROM_DOCUMENT = "extracted_from_document"
    MODEL_INFERRED = "model_inferred"
    UNKNOWN = "unknown"


class ReviewStatus(str, Enum):
    REVIEWED = "reviewed"
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"


@dataclass(frozen=True)
class AuthorityReference:
    citation: str
    court: str
    bench_type: str | None = None  # "Single Judge", "Division Bench", "Full Bench", "Constitution Bench"
    year: int | None = None
    ratio_summary: str = ""
    is_binding_in_ap: bool = True
    source_tier: str = "T0"
    url_or_pdf: str | None = None


@dataclass(frozen=True)
class TemporalRuleRecord:
    rule_id: str
    dimension: LegalDimension
    old_instrument: str
    new_instrument: str
    triggering_event: str          # e.g. "date_of_alleged_offence", "date_of_fir", "date_of_evidence"
    outcome: str                   # Applicable instrument or standard, e.g. "IPC_1860", "BNSS_2023"
    conditions: dict[str, Any]     # e.g. {"offence_date": "< 2024-07-01", "fir_date": ">= 2024-07-01"}
    authority_refs: list[AuthorityReference] = field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.REVIEWED
    reviewer: str = "Senior Legal Researcher (District Judiciary Specialization)"
    reviewed_on: str = "2026-11-08"
    notes: str = ""


@dataclass
class TimelineEvent:
    event: str                     # "alleged_offence", "fir_registration", "investigation_start", "cognizance", "evidence_tendered"
    date: str                      # ISO date string YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS
    provenance: FactProvenance
    description: str = ""
    time_of_day_known: bool = False


@dataclass
class DimensionResolution:
    dimension: LegalDimension
    result: DimensionResult
    rule_ids: list[str] = field(default_factory=list)
    applicable_instrument: str | None = None
    applicable_sections: list[str] = field(default_factory=list)
    authorities: list[dict[str, Any]] = field(default_factory=list)
    reasoning_basis: str = ""
    conflicting_authorities: list[dict[str, Any]] = field(default_factory=list)
    notes: str = ""


@dataclass
class TemporalResolutionReport:
    legal_issue: str = "temporal_applicability"
    timeline: list[dict[str, Any]] = field(default_factory=list)
    dimensions: dict[str, dict[str, Any]] = field(default_factory=dict)
    savings_analysis: dict[str, Any] = field(default_factory=dict)
    missing_facts: list[str] = field(default_factory=list)
    unresolved_questions: list[str] = field(default_factory=list)
    verification_status: str = "VERIFIED"
    disclaimer: str = "Research aid — verify against official sources before reliance. Not legal advice."

    def to_dict(self) -> dict[str, Any]:
        return {
            "legal_issue": self.legal_issue,
            "timeline": self.timeline,
            "dimensions": self.dimensions,
            "savings_analysis": self.savings_analysis,
            "missing_facts": self.missing_facts,
            "unresolved_questions": self.unresolved_questions,
            "verification_status": self.verification_status,
            "disclaimer": self.disclaimer,
        }

