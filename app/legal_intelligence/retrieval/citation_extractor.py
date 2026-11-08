"""
CourtFlow AI — Deterministic Citation and Statute Extractor
Reference: Master Prompt v3, Section 9 (Legal retrieval)

Extracts statutory references, constitutional articles, and law report citations
from raw legal text using strict regex grammar without relying on an LLM.
All outputs are labeled with source tier T2 (machine_extracted) and character offsets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.legal_intelligence.sources.registry import SourceTier


@dataclass(frozen=True)
class ExtractedCitation:
    raw_text: str
    statute_normalized: str
    section_normalized: str
    start_offset: int
    end_offset: int
    tier: SourceTier = SourceTier.T2_MACHINE
    metadata: dict[str, Any] = None


class CitationExtractor:
    """Deterministic extractor for Indian legal citations, sections, and statutes."""

    # Patterns for Statutes & Sections
    # Examples:
    # "Section 302 of the Indian Penal Code", "Sec. 302 IPC", "u/s 302 IPC", "s. 482 Cr.P.C."
    # "Article 20(1) of the Constitution of India", "Art. 226 of the Constitution"
    # "Section 531 of the BNSS", "s. 358 BNS", "Section 170 BSA"

    STATUTE_PATTERNS = [
        # 1. Constitution of India Articles (e.g. Article 20(1), Art. 226)
        (
            r"\b(?:Article|Art\.)\s*([0-9]+[A-Za-z]*(?:\([0-9a-zA-Z]+\))*)(?:\s+(?:of\s+the\s+Constitution(?:\s+of\s+India)?|Constitution))?",
            "Constitution of India",
            "Art. {0}",
        ),
        # 2. IPC
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*)\b(?:\s+(?:of\s+(?:the\s+)?)?(?:Indian\s+Penal\s+Code|IPC|I\.P\.C\.))",
            "Indian Penal Code, 1860",
            "{0}",
        ),
        # 3. CrPC
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*)\b(?:\s+(?:of\s+(?:the\s+)?)?(?:Code\s+of\s+Criminal\s+Procedure|CrPC|Cr\.P\.C\.))",
            "Code of Criminal Procedure, 1973",
            "{0}",
        ),
        # 4. BNS
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*)\b(?:\s+(?:of\s+(?:the\s+)?)?(?:Bharatiya\s+Nyaya\s+Sanhita|BNS|B\.N\.S\.))",
            "Bharatiya Nyaya Sanhita, 2023",
            "{0}",
        ),
        # 5. BNSS
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*(?:\([0-9a-zA-Z]+\))*)(?:\s+(?:of\s+(?:the\s+)?)?(?:Bharatiya\s+Nagarik\s+Suraksha\s+Sanhita|BNSS|B\.N\.S\.S\.))",
            "Bharatiya Nagarik Suraksha Sanhita, 2023",
            "{0}",
        ),
        # 6. BSA / IEA
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*)\b(?:\s+(?:of\s+(?:the\s+)?)?(?:Bharatiya\s+Sakshya\s+Adhiniyam|BSA|B\.S\.A\.))",
            "Bharatiya Sakshya Adhiniyam, 2023",
            "{0}",
        ),
        (
            r"\b(?:Section|Sec\.|s\.|u/s)\s*([0-9]+[A-Za-z]*)\b(?:\s+(?:of\s+(?:the\s+)?)?(?:Indian\s+Evidence\s+Act|IEA|I\.E\.A\.))",
            "Indian Evidence Act, 1872",
            "{0}",
        ),
    ]

    # Precedent / Law Report Citation Patterns
    # Examples:
    # "AIR 1953 SC 394", "(2024) 4 SCC 120", "2024 INSC 450", "2024:APHC:12345"
    LAW_REPORT_PATTERNS = [
        r"\b(?:AIR\s+[0-9]{4}\s+SC\s+[0-9]+)\b",
        r"(?:(?:\([0-9]{4}\)|\[[0-9]{4}\])\s+[0-9]+\s+SCC\s+[0-9]+)\b",
        r"\b(?:[0-9]{4}\s+INSC\s+[0-9]+)\b",
        r"\b(?:[0-9]{4}:APHC:[0-9]+)\b",
        r"\b(?:[0-9]{4}:TSHC:[0-9]+)\b",
    ]

    def extract_citations(self, text: str) -> list[ExtractedCitation]:
        citations: list[ExtractedCitation] = []
        if not text:
            return citations

        for pattern, statute_name, sec_format in self.STATUTE_PATTERNS:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                sec_raw = match.group(1)
                normalized_sec = sec_format.format(sec_raw)
                citations.append(
                    ExtractedCitation(
                        raw_text=match.group(0),
                        statute_normalized=statute_name,
                        section_normalized=normalized_sec,
                        start_offset=match.start(),
                        end_offset=match.end(),
                        tier=SourceTier.T2_MACHINE,
                        metadata={"type": "statutory_provision"},
                    )
                )

        # Law reports
        for pattern in self.LAW_REPORT_PATTERNS:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                citations.append(
                    ExtractedCitation(
                        raw_text=match.group(0),
                        statute_normalized="Precedent Citation",
                        section_normalized=match.group(0),
                        start_offset=match.start(),
                        end_offset=match.end(),
                        tier=SourceTier.T2_MACHINE,
                        metadata={"type": "precedent_citation"},
                    )
                )

        # Sort by start offset
        citations.sort(key=lambda c: c.start_offset)
        return citations
