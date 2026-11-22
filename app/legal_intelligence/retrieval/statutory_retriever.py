"""
CourtFlow AI — Deterministic Statutory Retriever
Reference: Master Prompt v3, Section 9.2 (Statutory first, deterministic)

Resolves queried or extracted statutory provisions against the Provision Version Ledger,
pulling connected provisions: repeal, savings, transitional, and constitutional safeguards.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.retrieval.citation_extractor import CitationExtractor, ExtractedCitation
from app.legal_intelligence.sources.ledger import ProvisionRecord, ProvisionVersionLedger
from app.legal_intelligence.sources.registry import SourceTier


@dataclass
class StatutoryBundle:
    primary_provisions: list[ProvisionRecord] = field(default_factory=list)
    connected_savings_provisions: list[ProvisionRecord] = field(default_factory=list)
    constitutional_provisions: list[ProvisionRecord] = field(default_factory=list)
    source_tier: SourceTier = SourceTier.T0_OFFICIAL
    notes: list[str] = field(default_factory=list)

    def all_provisions(self) -> list[ProvisionRecord]:
        return self.primary_provisions + self.connected_savings_provisions + self.constitutional_provisions


class StatutoryRetriever:
    """Statutory-first deterministic retriever."""

    # Explicit mapping between old and new criminal code sections
    CODE_CORRESPONDENCE = {
        ("IPC", "302"): ("BNS", "103"),
        ("BNS", "103"): ("IPC", "302"),
        ("CRPC", "154"): ("BNSS", "173"),
        ("BNSS", "173"): ("CRPC", "154"),
        ("CRPC", "482"): ("BNSS", "528"),
        ("BNSS", "528"): ("CRPC", "482"),
    }

    def __init__(self, ledger: ProvisionVersionLedger | None = None) -> None:
        self.ledger = ledger or ProvisionVersionLedger()
        self.extractor = CitationExtractor()

    def retrieve_for_query(
        self,
        query_text: str,
        target_event_date_iso: str | None = None,
    ) -> StatutoryBundle:
        bundle = StatutoryBundle()
        extracted_citations = self.extractor.extract_citations(query_text)

        retrieved_ids = set()

        for cit in extracted_citations:
            act_alias = self._get_act_alias(cit.statute_normalized)
            sec_num = cit.section_normalized.replace("Art.", "").strip()

            # Search in ledger
            matches = self.ledger.search_by_act_and_section(act_alias, sec_num)
            for m in matches:
                if m.provision_id not in retrieved_ids:
                    bundle.primary_provisions.append(m)
                    retrieved_ids.add(m.provision_id)

                    # Pull connected savings provisions if applicable
                    self._pull_connected_provisions(m, bundle, retrieved_ids)

        # If temporal context is detected or any criminal statute is referenced, ensure savings & Art 20(1) are attached
        if self._is_criminal_transition_context(query_text, bundle):
            self._ensure_constitutional_and_savings(bundle, retrieved_ids)

        return bundle

    def _get_act_alias(self, statute_normalized: str) -> str:
        s = statute_normalized.upper()
        if "PENAL" in s or "IPC" in s:
            return "IPC"
        if "NYAYA" in s or "BNS" in s:
            return "BNS"
        if "PROCEDURE" in s or "CRPC" in s:
            return "CRPC"
        if "SURAKSHA" in s or "BNSS" in s:
            return "BNSS"
        if "EVIDENCE" in s or "IEA" in s:
            return "IEA"
        if "SAKSHYA" in s or "BSA" in s:
            return "BSA"
        if "CONSTITUTION" in s:
            return "CONSTITUTION"
        return statute_normalized

    def _pull_connected_provisions(
        self,
        record: ProvisionRecord,
        bundle: StatutoryBundle,
        retrieved_ids: set[str],
    ) -> None:
        # Check if provision links to a savings clause
        if record.savings_clause_ref and record.savings_clause_ref not in retrieved_ids:
            savings_p = self.ledger.get(record.savings_clause_ref)
            if savings_p:
                bundle.connected_savings_provisions.append(savings_p)
                retrieved_ids.add(savings_p.provision_id)

        # Check correspondence mapping
        act_key = "IPC" if "IPC" in record.act_id else ("BNS" if "BNS" in record.act_id else ("CRPC" if "CRPC" in record.act_id else "BNSS"))
        corresp = self.CODE_CORRESPONDENCE.get((act_key, record.section_number))
        if corresp:
            c_act, c_sec = corresp
            c_matches = self.ledger.search_by_act_and_section(c_act, c_sec)
            for cm in c_matches:
                if cm.provision_id not in retrieved_ids:
                    bundle.primary_provisions.append(cm)
                    retrieved_ids.add(cm.provision_id)

    def _is_criminal_transition_context(self, query: str, bundle: StatutoryBundle) -> bool:
        q = query.lower()
        transition_terms = ["transition", "repeal", "savings", "fir", "commencement", "july", "2024", "retrospective", "ex post facto"]
        if any(t in q for t in transition_terms):
            return True
        for p in bundle.primary_provisions:
            if p.act_id in {"ACT-IPC-1860", "ACT-BNS-2023", "ACT-CRPC-1974", "ACT-BNSS-2023", "ACT-IEA-1872", "ACT-BSA-2023"}:
                return True
        return False

    def _ensure_constitutional_and_savings(self, bundle: StatutoryBundle, retrieved_ids: set[str]) -> None:
        # 1. Constitution Article 20(1)
        art20 = self.ledger.get("CONST-ART-20-1")
        if art20 and art20.provision_id not in retrieved_ids:
            bundle.constitutional_provisions.append(art20)
            retrieved_ids.add(art20.provision_id)

        # 2. BNSS Section 531 (Savings)
        bnss531 = self.ledger.get("BNSS-2023-SEC-531")
        if bnss531 and bnss531.provision_id not in retrieved_ids:
            bundle.connected_savings_provisions.append(bnss531)
            retrieved_ids.add(bnss531.provision_id)

        # 3. BNS Section 358 (Savings)
        bns358 = self.ledger.get("BNS-2023-SEC-358")
        if bns358 and bns358.provision_id not in retrieved_ids:
            bundle.connected_savings_provisions.append(bns358)
            retrieved_ids.add(bns358.provision_id)

