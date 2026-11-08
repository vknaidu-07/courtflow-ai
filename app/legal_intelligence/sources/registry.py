"""
CourtFlow AI — Source Registry and Source Tiers
Reference: Master Prompt v3, Section 5 (Evidence Model) & Section 6 (Data Sources)

Source Tiers:
- T0: Official primary text (Gazette notifications, India Code pages, original court judgment PDFs)
- T1: Derived open data (overthelex, vaquill, AWS open data)
- T2: Machine-extracted metadata (extracted sections, extracted citations, bench strength)
- T3: Model knowledge / secondary commentary (unsourced leads only; never grounds verified claims)

Claim Status Taxonomy:
- VERIFIED: T0 text matches exactly
- PARTIALLY_VERIFIED: T1 match confirmed or reliable secondary confirmation
- UNVERIFIED: Sourced from untrusted or unvalidated machine extraction
- CONFLICTING_AUTHORITIES: Authorities disagree (e.g. conflicting High Court rulings)
- INSUFFICIENT_INFORMATION: Missing material facts or legal authorities
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class SourceTier(str, Enum):
    T0_OFFICIAL = "T0"  # Gazette, India Code, Court official PDF
    T1_DERIVED = "T1"   # Open data compilations (overthelex, vaquill, AWS)
    T2_MACHINE = "T2"   # Machine-extracted regex, heuristic metadata
    T3_COMMENTARY = "T3" # Model memory, secondary commentary, web articles


class ClaimStatus(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTING_AUTHORITIES = "CONFLICTING_AUTHORITIES"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"


@dataclass(frozen=True)
class SourceReference:
    source_id: str
    tier: SourceTier
    title: str
    citation: str | None = None
    url_or_path: str | None = None
    gazette_ref: str | None = None
    original_pdf_url: str | None = None
    is_authoritative: bool = False
    notes: str = ""

    def may_ground_verified_claim(self) -> bool:
        """Only T0 primary texts may ground a VERIFIED claim without external verification."""
        return self.tier == SourceTier.T0_OFFICIAL


class SourceRegistry:
    """Registry of known authoritative primary and derived legal sources."""

    def __init__(self) -> None:
        self._sources: dict[str, SourceReference] = {}
        self._register_default_sources()

    def register(self, source: SourceReference) -> None:
        self._sources[source.source_id] = source

    def get(self, source_id: str) -> SourceReference | None:
        return self._sources.get(source_id)

    def _register_default_sources(self) -> None:
        # Gazette commencement notifications for new criminal codes
        self.register(
            SourceReference(
                source_id="MHA-SO-848E-2024",
                tier=SourceTier.T0_OFFICIAL,
                title="Ministry of Home Affairs Notification S.O. 848(E) - BNS 2023 Commencement",
                citation="Gazette of India, Extraordinary, Part II-Sec. 3(ii), No. 848(E)",
                gazette_ref="S.O. 848(E) dated 23-02-2024",
                is_authoritative=True,
                notes="Appoints 1st day of July 2024 as commencement date for Bharatiya Nyaya Sanhita, 2023 (except s.106(2)).",
            )
        )
        self.register(
            SourceReference(
                source_id="MHA-SO-849E-2024",
                tier=SourceTier.T0_OFFICIAL,
                title="Ministry of Home Affairs Notification S.O. 849(E) - BNSS 2023 Commencement",
                citation="Gazette of India, Extraordinary, Part II-Sec. 3(ii), No. 849(E)",
                gazette_ref="S.O. 849(E) dated 23-02-2024",
                is_authoritative=True,
                notes="Appoints 1st day of July 2024 as commencement date for Bharatiya Nagarik Suraksha Sanhita, 2023.",
            )
        )
        self.register(
            SourceReference(
                source_id="MHA-SO-850E-2024",
                tier=SourceTier.T0_OFFICIAL,
                title="Ministry of Home Affairs Notification S.O. 850(E) - BSA 2023 Commencement",
                citation="Gazette of India, Extraordinary, Part II-Sec. 3(ii), No. 850(E)",
                gazette_ref="S.O. 850(E) dated 23-02-2024",
                is_authoritative=True,
                notes="Appoints 1st day of July 2024 as commencement date for Bharatiya Sakshya Adhiniyam, 2023.",
            )
        )
        # Constitutional text
        self.register(
            SourceReference(
                source_id="CONST-ART-20-1",
                tier=SourceTier.T0_OFFICIAL,
                title="Constitution of India — Article 20(1) (Protection in respect of conviction for offences)",
                citation="Constitution of India, Art. 20(1)",
                is_authoritative=True,
                notes="Bar on ex post facto penal legislation and imposition of greater penalty than applicable at time of commission.",
            )
        )
        # Primary Acts
        self.register(
            SourceReference(
                source_id="ACT-IPC-1860",
                tier=SourceTier.T0_OFFICIAL,
                title="Indian Penal Code, 1860 (Act No. 45 of 1860)",
                citation="Act 45 of 1860",
                is_authoritative=True,
                notes="Substantive criminal code in force up to 30 June 2024 midnight; remains applicable for pre-July 1 2024 offences.",
            )
        )
        self.register(
            SourceReference(
                source_id="ACT-BNS-2023",
                tier=SourceTier.T0_OFFICIAL,
                title="Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023)",
                citation="Act 45 of 2023",
                is_authoritative=True,
                notes="Substantive criminal code in force from 1 July 2024 midnight (except s.106(2)). Repeals IPC subject to Section 358.",
            )
        )
        self.register(
            SourceReference(
                source_id="ACT-CRPC-1974",
                tier=SourceTier.T0_OFFICIAL,
                title="Code of Criminal Procedure, 1973 (Act No. 2 of 1974)",
                citation="Act 2 of 1974",
                is_authoritative=True,
                notes="Procedural criminal code in force up to 30 June 2024 midnight; governs pending proceedings per BNSS s.531(2)(a).",
            )
        )
        self.register(
            SourceReference(
                source_id="ACT-BNSS-2023",
                tier=SourceTier.T0_OFFICIAL,
                title="Bharatiya Nagarik Suraksha Sanhita, 2023 (Act No. 46 of 2023)",
                citation="Act 46 of 2023",
                is_authoritative=True,
                notes="Procedural criminal code in force from 1 July 2024 midnight. Contains repeal and savings under Section 531.",
            )
        )
        self.register(
            SourceReference(
                source_id="ACT-IEA-1872",
                tier=SourceTier.T0_OFFICIAL,
                title="Indian Evidence Act, 1872 (Act No. 1 of 1872)",
                citation="Act 1 of 1872",
                is_authoritative=True,
                notes="Evidence law in force up to 30 June 2024 midnight; repealed by BSA 2023 s.170.",
            )
        )
        self.register(
            SourceReference(
                source_id="ACT-BSA-2023",
                tier=SourceTier.T0_OFFICIAL,
                title="Bharatiya Sakshya Adhiniyam, 2023 (Act No. 47 of 2023)",
                citation="Act 47 of 2023",
                is_authoritative=True,
                notes="Evidence law in force from 1 July 2024 midnight. Repeal and savings under Section 170.",
            )
        )

