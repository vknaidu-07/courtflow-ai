"""
CourtFlow AI — Precedent Authority & Hierarchy Classifier
Reference: Master Prompt v3, Section 10 (Precedent intelligence)

Classifies authority level relative to the Andhra Pradesh District Judiciary:
- Supreme Court: BINDING_APEX (Hierarchy: Constitution Bench > Full Bench > Division Bench > Single Judge)
- AP High Court (including Hyderabad unified bench): BINDING_STATE_HIGH_COURT
- Other High Courts: PERSUASIVE_OTHER_HIGH_COURT
- Bench strength derived from judges list only as machine_extracted; defaults to UNKNOWN.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.legal_intelligence.sources.registry import SourceTier


class AuthorityLevel(str, Enum):
    BINDING_APEX = "BINDING_APEX"
    BINDING_STATE_HIGH_COURT = "BINDING_STATE_HIGH_COURT"
    PERSUASIVE_OTHER_HIGH_COURT = "PERSUASIVE_OTHER_HIGH_COURT"
    SUBORDINATE_OR_TRIBUNAL = "SUBORDINATE_OR_TRIBUNAL"


class BenchStrength(str, Enum):
    CONSTITUTION_BENCH = "Constitution Bench (5+ Judges)"
    FULL_BENCH = "Full Bench (3-4 Judges)"
    DIVISION_BENCH = "Division Bench (2 Judges)"
    SINGLE_JUDGE = "Single Judge (1 Judge)"
    UNKNOWN = "UNKNOWN (Cannot be established from metadata)"


@dataclass(frozen=True)
class PrecedentAuthorityProfile:
    court_normalized: str
    authority_level: AuthorityLevel
    is_binding_in_ap: bool
    bench_strength: BenchStrength
    judges_count: int | None
    tier: SourceTier = SourceTier.T2_MACHINE
    hierarchy_note: str = ""


class AuthorityHierarchyClassifier:
    """Classifies court hierarchy and bench strength for Andhra Pradesh judicial research."""

    AP_HIGH_COURT_NAMES = {
        "HIGH COURT OF ANDHRA PRADESH",
        "ANDHRA PRADESH HIGH COURT",
        "HIGH COURT AT AMARAVATI",
        "HIGH COURT OF JUDICATURE AT HYDERABAD", # Shared pre-2019 unified
    }

    def classify_precedent(
        self,
        court_name: str,
        judges_list: list[str] | None = None,
    ) -> PrecedentAuthorityProfile:
        court_clean = (court_name or "").strip().upper()

        # 1. Supreme Court
        if "SUPREME COURT" in court_clean or "INSC" in court_clean:
            bench_str, count = self._determine_bench(judges_list)
            return PrecedentAuthorityProfile(
                court_normalized="Supreme Court of India",
                authority_level=AuthorityLevel.BINDING_APEX,
                is_binding_in_ap=True,
                bench_strength=bench_str,
                judges_count=count,
                hierarchy_note="Apex Court: Binding on all courts and tribunals in India under Article 141 of the Constitution.",
            )

        # 2. Andhra Pradesh High Court (Territorial Binding)
        if any(ap_court in court_clean for ap_court in self.AP_HIGH_COURT_NAMES):
            bench_str, count = self._determine_bench(judges_list)
            return PrecedentAuthorityProfile(
                court_normalized="High Court of Andhra Pradesh",
                authority_level=AuthorityLevel.BINDING_STATE_HIGH_COURT,
                is_binding_in_ap=True,
                bench_strength=bench_str,
                judges_count=count,
                hierarchy_note="Territorial High Court: Binding on all District Courts and Subordinate Courts in Andhra Pradesh.",
            )

        # 3. Other High Courts (Persuasive Only)
        if "HIGH COURT" in court_clean:
            bench_str, count = self._determine_bench(judges_list)
            return PrecedentAuthorityProfile(
                court_normalized=court_name.strip(),
                authority_level=AuthorityLevel.PERSUASIVE_OTHER_HIGH_COURT,
                is_binding_in_ap=False,
                bench_strength=bench_str,
                judges_count=count,
                hierarchy_note=(
                    "Persuasive Authority: High Court outside Andhra Pradesh territorial jurisdiction. "
                    "Holds persuasive value; cannot override binding Supreme Court or AP High Court precedents."
                ),
            )

        # 4. Tribunals / Subordinate
        bench_str, count = self._determine_bench(judges_list)
        return PrecedentAuthorityProfile(
            court_normalized=court_name.strip() or "Tribunal / Subordinate Court",
            authority_level=AuthorityLevel.SUBORDINATE_OR_TRIBUNAL,
            is_binding_in_ap=False,
            bench_strength=bench_str,
            judges_count=count,
            hierarchy_note="Subordinate authority or specialized tribunal.",
        )

    def _determine_bench(self, judges: list[str] | None) -> tuple[BenchStrength, int | None]:
        if not judges or not any(j.strip() for j in judges):
            return BenchStrength.UNKNOWN, None

        valid_judges = [j.strip() for j in judges if j.strip()]
        count = len(valid_judges)

        if count >= 5:
            return BenchStrength.CONSTITUTION_BENCH, count
        elif count in {3, 4}:
            return BenchStrength.FULL_BENCH, count
        elif count == 2:
            return BenchStrength.DIVISION_BENCH, count
        elif count == 1:
            return BenchStrength.SINGLE_JUDGE, count
        return BenchStrength.UNKNOWN, count

