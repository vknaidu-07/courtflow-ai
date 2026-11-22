"""
CourtFlow AI — Legal Task Router and Context Builder
Reference: Master Prompt v3, Section 11 & Section 15 (Phase 8 Orchestrator Integration)

Routes complex legal research questions through deterministic temporal determination
and statutory retrieval before synthesis, while leaving routine administrative chat unchanged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.legal_intelligence.retrieval.citation_extractor import CitationExtractor
from app.legal_intelligence.retrieval.statutory_retriever import StatutoryBundle, StatutoryRetriever
from app.legal_intelligence.temporal.models import FactProvenance, TemporalResolutionReport, TimelineEvent
from app.legal_intelligence.temporal.resolver import TemporalResolver
from app.legal_intelligence.verification.quality_gate import LegalVerificationGate, VerificationReport, REQUIRED_DISCLAIMER


class LegalReasoningRouter:
    """Specialized router that coordinates legal intelligence for complex queries."""

    LEGAL_KEYWORDS = [
        r"\b(?:ipc|bns|crpc|bnss|bsa|iea)\b",
        r"\b(?:indian\s+penal\s+code|bharatiya\s+nyaya\s+sanhita|code\s+of\s+criminal\s+procedure|bharatiya\s+nagarik\s+suraksha|bharatiya\s+sakshya)\b",
        r"\b(?:article\s+20\(1\)|art\.\s*20\(1\)|ex\s+post\s+facto|retrospective|prospective)\b",
        r"\b(?:repeal\s+and\s+savings|section\s+531|section\s+358|section\s+170)\b",
        r"\b(?:fir\s+registered|alleged\s+offence|offence\s+committed|crime\s+committed)\b",
        r"\b(?:temporal\s+applicability|applicable\s+law|which\s+law\s+applies)\b",
    ]

    MONTH_MAP = {
        "january": "01", "february": "02", "march": "03", "april": "04", "may": "05", "june": "06",
        "july": "07", "august": "08", "september": "09", "october": "10", "november": "11", "december": "12",
        "jan": "01", "feb": "02", "mar": "03", "apr": "04", "jun": "06", "jul": "07", "aug": "08",
        "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    }

    def __init__(self) -> None:
        self.resolver = TemporalResolver()
        self.retriever = StatutoryRetriever()
        self.gate = LegalVerificationGate()
        self.extractor = CitationExtractor()

    def is_legal_query(self, instruction: str) -> bool:
        if not instruction:
            return False
        text_lower = instruction.lower()
        return any(re.search(pat, text_lower) for pat in self.LEGAL_KEYWORDS)

    def extract_timeline_events(self, text: str) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []

        # Find dates in text
        # e.g., "15 June 2024", "15th June 2024", "05-07-2024", "2024-06-15"
        date_pattern = r"\b([0-9]{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+([12][0-9]{3})\b|\b([12][0-9]{3})[\-/]([0-9]{1,2})[\-/]([0-9]{1,2})\b|\b([0-9]{1,2})[\-/]([0-9]{1,2})[\-/]([12][0-9]{3})\b"

        offence_date: str | None = None
        fir_date: str | None = None

        lines = text.splitlines()
        full_text = " ".join(lines)

        # Look specifically for offence vs FIR context
        offence_match = re.search(r"(?:offence|offense|incident|crime|incident\s+occurred|alleged\s+act)[^0-9A-Za-z]*([0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+[12][0-9]{3}|[0-9]{1,2}[\-/][0-9]{1,2}[\-/][12][0-9]{3}|[12][0-9]{3}[\-/][0-9]{1,2}[\-/][0-9]{1,2})", full_text, flags=re.IGNORECASE)
        fir_match = re.search(r"(?:fir|report|crime\s+no|registered|registration)[^0-9A-Za-z]*([0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+[12][0-9]{3}|[0-9]{1,2}[\-/][0-9]{1,2}[\-/][12][0-9]{3}|[12][0-9]{3}[\-/][0-9]{1,2}[\-/][0-9]{1,2})", full_text, flags=re.IGNORECASE)

        if offence_match:
            offence_date = self._normalize_date(offence_match.group(1))
        if fir_match:
            fir_date = self._normalize_date(fir_match.group(1))

        # Fallback: find all dates sequentially
        if not offence_date or not fir_date:
            all_dates = []
            for m in re.finditer(date_pattern, full_text):
                norm = self._normalize_date(m.group(0))
                if norm and norm not in all_dates:
                    all_dates.append(norm)

            if len(all_dates) >= 2:
                if not offence_date:
                    offence_date = min(all_dates)
                if not fir_date:
                    fir_date = max(all_dates)

        if offence_date:
            events.append(
                TimelineEvent(
                    event="alleged_offence",
                    date=offence_date,
                    provenance=FactProvenance.USER_SUPPLIED,
                    description=f"Alleged offence date identified from user instruction ({offence_date})",
                )
            )
        if fir_date:
            events.append(
                TimelineEvent(
                    event="fir_registration",
                    date=fir_date,
                    provenance=FactProvenance.USER_SUPPLIED,
                    description=f"FIR registration date identified from user instruction ({fir_date})",
                )
            )

        return events

    def _normalize_date(self, date_str: str) -> str | None:
        if not date_str:
            return None
        cleaned = re.sub(r"(st|nd|rd|th)", "", date_str.strip())
        parts = cleaned.split()
        if len(parts) == 3:
            day, month_str, year = parts
            m = self.MONTH_MAP.get(month_str.lower())
            if m:
                return f"{int(year):04d}-{m}-{int(day):02d}"

        m_num = re.match(r"([0-9]{1,2})[\-/]([0-9]{1,2})[\-/]([12][0-9]{3})", cleaned)
        if m_num:
            d, m, y = m_num.groups()
            return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"

        m_iso = re.match(r"([12][0-9]{3})[\-/]([0-9]{1,2})[\-/]([0-9]{1,2})", cleaned)
        if m_iso:
            y, m, d = m_iso.groups()
            return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
        return None

    def prepare_legal_guidance(self, instruction: str) -> tuple[TemporalResolutionReport, StatutoryBundle, str]:
        timeline_events = self.extract_timeline_events(instruction)
        temporal_report = self.resolver.resolve(timeline_events)
        statutory_bundle = self.retriever.retrieve_for_query(instruction)

        # Build prompt injection
        substantive = temporal_report.dimensions.get("substantive", {})
        procedural = temporal_report.dimensions.get("procedural", {})
        constitutional = temporal_report.dimensions.get("constitutional", {})
        evidence = temporal_report.dimensions.get("evidence", {})

        statutory_lines = []
        for p in statutory_bundle.all_provisions():
            statutory_lines.append(f"- [{p.act_name} Section {p.section_number}] ({p.status}): {p.section_title}\n  Text: {p.full_text}")

        guidance = (
            "\n================ DETERMINISTIC LEGAL RESEARCH BASELINE (VERIFIED T0) ================\n"
            f"LEGAL ISSUE: Temporal Applicability / Transition Analysis\n"
            f"VERIFICATION STATUS: {temporal_report.verification_status}\n\n"
            "MANDATORY APPLICABILITY DETERMINATION (Pre-Computed):\n"
            f"1. SUBSTANTIVE DIMENSION: {substantive.get('result')}\n"
            f"   - Applicable Instrument: {substantive.get('applicable_instrument')}\n"
            f"   - Rationale: {substantive.get('reasoning_basis')}\n"
            f"2. PROCEDURAL DIMENSION: {procedural.get('result')}\n"
            f"   - Applicable Instrument: {procedural.get('applicable_instrument')}\n"
            f"   - Rationale: {procedural.get('reasoning_basis')}\n"
            f"3. CONSTITUTIONAL DIMENSION: {constitutional.get('result')}\n"
            f"   - Safeguard: {constitutional.get('reasoning_basis')}\n"
            f"4. EVIDENCE DIMENSION: {evidence.get('result')}\n"
            f"   - Applicable Instrument: {evidence.get('applicable_instrument')}\n\n"
            "VERIFIED STATUTORY PROVISIONS IN FORCE:\n"
            + "\n".join(statutory_lines)
            + "\n\n"
            "RESPONSE INSTRUCTIONS FOR THIS LEGAL QUERY:\n"
            "1. Sequence: Address Legal Question -> Material Facts & Timeline -> Substantive Law (Article 20(1) & BNS s.358) -> "
            "Procedural Law (BNSS s.531(2)(a) and pending status) -> Evidentiary Law -> Relevant Authorities -> Conclusion & Limits.\n"
            "2. Critical Rule: Never apply BNS 2023 substantive charges to pre-1 July 2024 offences. Substantive liability is governed by IPC 1860.\n"
            "3. Critical Rule: Address BNSS Section 531(2)(a) savings: if no investigation was pending on 1 July 2024, FIR and investigation follow BNSS 2023.\n"
            f"4. MANDATORY RESEARCH-AID LABEL: Every legal output must conclude with the exact text:\n"
            f"   \"{REQUIRED_DISCLAIMER}\"\n"
            "====================================================================================\n"
        )

        return temporal_report, statutory_bundle, guidance

