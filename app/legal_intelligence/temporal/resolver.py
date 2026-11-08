"""
CourtFlow AI — Deterministic Temporal Applicability Resolver
Reference: Master Prompt v3, Section 8 (Temporal applicability engine) & Appendix B (CF-LEGAL-001)

Executes an explicit applicability-determination step BEFORE synthesis.
Evaluates four legal dimensions with three-valued outcomes:
  - RULE_FOUND
  - CONFLICT
  - NO_RULE
"""

from __future__ import annotations

from typing import Any

from app.legal_intelligence.sources.ledger import ProvisionVersionLedger
from app.legal_intelligence.sources.registry import SourceRegistry
from app.legal_intelligence.temporal.models import (
    DimensionResolution,
    DimensionResult,
    FactProvenance,
    LegalDimension,
    TemporalResolutionReport,
    TimelineEvent,
)
from app.legal_intelligence.temporal.rule_store import TemporalRuleStore

COMMENCEMENT_CUTOFF = "2024-07-01T00:00:00"


class TemporalResolver:
    """Deterministic legal engine that resolves applicable law across temporal transitions."""

    def __init__(
        self,
        rule_store: TemporalRuleStore | None = None,
        ledger: ProvisionVersionLedger | None = None,
        registry: SourceRegistry | None = None,
    ) -> None:
        self.rule_store = rule_store or TemporalRuleStore()
        self.ledger = ledger or ProvisionVersionLedger()
        self.registry = registry or SourceRegistry()

    def resolve(self, timeline_events: list[TimelineEvent]) -> TemporalResolutionReport:
        report = TemporalResolutionReport()

        # Record timeline with provenance
        events_by_type: dict[str, TimelineEvent] = {}
        for ev in timeline_events:
            events_by_type[ev.event] = ev
            report.timeline.append({
                "event": ev.event,
                "date": ev.date,
                "provenance": ev.provenance.value,
                "description": ev.description,
            })

        offence_ev = events_by_type.get("alleged_offence")
        fir_ev = events_by_type.get("fir_registration")

        # 1. Check for missing material facts
        if not offence_ev or not offence_ev.date:
            report.missing_facts.append("Date of alleged offence is missing or unknown.")
        if not fir_ev or not fir_ev.date:
            report.missing_facts.append("Date of FIR registration is missing or unknown.")

        # 2. Substantive Dimension
        substantive_res = self._resolve_substantive(offence_ev)
        report.dimensions[LegalDimension.SUBSTANTIVE.value] = substantive_res.__dict__

        # 3. Constitutional Dimension
        constitutional_res = self._resolve_constitutional(offence_ev)
        report.dimensions[LegalDimension.CONSTITUTIONAL.value] = constitutional_res.__dict__

        # 4. Procedural Dimension
        procedural_res = self._resolve_procedural(offence_ev, fir_ev)
        report.dimensions[LegalDimension.PROCEDURAL.value] = procedural_res.__dict__

        # 5. Evidence Dimension
        evidence_res = self._resolve_evidence(offence_ev, fir_ev)
        report.dimensions[LegalDimension.EVIDENCE.value] = evidence_res.__dict__

        # 6. Savings Analysis
        report.savings_analysis = self._generate_savings_analysis(offence_ev, fir_ev)

        # 7. Overall Verification Status
        all_results = [
            substantive_res.result,
            constitutional_res.result,
            procedural_res.result,
            evidence_res.result,
        ]
        if DimensionResult.NO_RULE in all_results or report.missing_facts:
            report.verification_status = "INSUFFICIENT_INFORMATION"
        elif DimensionResult.CONFLICT in all_results:
            report.verification_status = "CONFLICTING_AUTHORITIES"
        else:
            report.verification_status = "VERIFIED"

        return report

    def _resolve_substantive(self, offence_ev: TimelineEvent | None) -> DimensionResolution:
        if not offence_ev or not offence_ev.date:
            return DimensionResolution(
                dimension=LegalDimension.SUBSTANTIVE,
                result=DimensionResult.NO_RULE,
                reasoning_basis="Cannot determine substantive criminal law without the date of alleged offence commission.",
                notes="Substantive liability requires verified commission date.",
            )

        if offence_ev.provenance == FactProvenance.MODEL_INFERRED:
            return DimensionResolution(
                dimension=LegalDimension.SUBSTANTIVE,
                result=DimensionResult.NO_RULE,
                reasoning_basis="Alleged offence date is model-inferred without primary factual verification.",
                notes="Factual provenance constraint: Inferred facts cannot ground a conclusive substantive determination.",
            )

        offence_date = offence_ev.date[:10]
        cutoff_date = COMMENCEMENT_CUTOFF[:10]

        if offence_date < cutoff_date:
            rule = self.rule_store.get_rule("RULE-SUBSTANTIVE-PRE-JULY-2024")
            auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]
            return DimensionResolution(
                dimension=LegalDimension.SUBSTANTIVE,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                applicable_instrument="Indian Penal Code, 1860 (Act 45 of 1860)",
                applicable_sections=["IPC Sections as applicable to the charged conduct"],
                authorities=auth_dicts,
                reasoning_basis=(
                    f"The alleged offence occurred on {offence_date}, prior to the 1 July 2024 commencement "
                    "of the Bharatiya Nyaya Sanhita, 2023. Under Article 20(1) of the Constitution of India and "
                    "Section 358(2) of the BNS 2023, substantive liability and penalties are strictly governed "
                    "by the Indian Penal Code, 1860. The BNS cannot apply retrospectively to create liability "
                    "or enhance punishment."
                ),
                notes="Strictly anchored to commission date under Article 20(1).",
            )
        else:
            rule = self.rule_store.get_rule("RULE-SUBSTANTIVE-POST-JULY-2024")
            auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]
            return DimensionResolution(
                dimension=LegalDimension.SUBSTANTIVE,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                applicable_instrument="Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023)",
                applicable_sections=["BNS Sections corresponding to charged conduct"],
                authorities=auth_dicts,
                reasoning_basis=(
                    f"The alleged offence occurred on {offence_date}, on or after 1 July 2024. "
                    "The Bharatiya Nyaya Sanhita, 2023 governs substantive liability."
                ),
            )

    def _resolve_constitutional(self, offence_ev: TimelineEvent | None) -> DimensionResolution:
        rule = self.rule_store.get_rule("RULE-CONSTITUTIONAL-ART-20-1")
        auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]
        if not offence_ev or not offence_ev.date:
            return DimensionResolution(
                dimension=LegalDimension.CONSTITUTIONAL,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                authorities=auth_dicts,
                reasoning_basis=(
                    "Article 20(1) of the Constitution of India imposes an absolute constitutional bar against "
                    "ex post facto penal laws: no person can be convicted except under the law in force at the "
                    "time of the commission of the act, nor subjected to a greater penalty."
                ),
            )

        offence_date = offence_ev.date[:10]
        if offence_date < COMMENCEMENT_CUTOFF[:10]:
            return DimensionResolution(
                dimension=LegalDimension.CONSTITUTIONAL,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                authorities=auth_dicts,
                reasoning_basis=(
                    f"Because the alleged offence occurred on {offence_date} (prior to 1 July 2024), "
                    "Article 20(1) operates as an unyielding constitutional injunction against subjecting "
                    "the accused to any new offence or higher penalty introduced by the Bharatiya Nyaya Sanhita, 2023."
                ),
            )
        return DimensionResolution(
            dimension=LegalDimension.CONSTITUTIONAL,
            result=DimensionResult.RULE_FOUND,
            rule_ids=[rule.rule_id] if rule else [],
            authorities=auth_dicts,
            reasoning_basis="Conduct on or after 1 July 2024 is tested against the BNS 2023 without violating Article 20(1).",
        )

    def _resolve_procedural(
        self,
        offence_ev: TimelineEvent | None,
        fir_ev: TimelineEvent | None,
    ) -> DimensionResolution:
        if not fir_ev or not fir_ev.date:
            return DimensionResolution(
                dimension=LegalDimension.PROCEDURAL,
                result=DimensionResult.NO_RULE,
                reasoning_basis="FIR registration date and pending status are required to resolve procedural law.",
                notes="Missing FIR registration timeline.",
            )

        fir_date = fir_ev.date[:10]
        cutoff_date = COMMENCEMENT_CUTOFF[:10]

        if fir_date < cutoff_date:
            # FIR was registered before 1 July 2024 -> Investigation was pending as of 1 July 2024
            rule = self.rule_store.get_rule("RULE-PROCEDURAL-PENDING-AT-COMMENCEMENT")
            auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]
            return DimensionResolution(
                dimension=LegalDimension.PROCEDURAL,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                applicable_instrument="Code of Criminal Procedure, 1973 (Act 2 of 1974)",
                applicable_sections=["CrPC 1973 per BNSS Section 531(2)(a) savings"],
                authorities=auth_dicts,
                reasoning_basis=(
                    f"The FIR was registered on {fir_date}. The investigation was pending immediately before "
                    "the commencement of the BNSS on 1 July 2024. Under Section 531(2)(a) of the BNSS 2023, "
                    "pending investigations, inquiries, trials, and appeals continue to be conducted in accordance "
                    "with the Code of Criminal Procedure, 1973 as if BNSS had not come into force."
                ),
            )
        else:
            # FIR was registered ON OR AFTER 1 July 2024
            # Section 531(2)(a) savings only applies if an investigation was ALREADY pending immediately before 1 July 2024!
            rule = self.rule_store.get_rule("RULE-PROCEDURAL-FIR-POST-JULY-2024")
            auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]
            return DimensionResolution(
                dimension=LegalDimension.PROCEDURAL,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                applicable_instrument="Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023)",
                applicable_sections=["BNSS Section 173 (FIR registration)", "BNSS Chapter XII (Investigation)"],
                authorities=auth_dicts,
                reasoning_basis=(
                    f"The FIR was registered on {fir_date} (after 1 July 2024). Because no investigation was "
                    "pending immediately before the commencement date, the savings clause in BNSS Section 531(2)(a) "
                    "is not attracted to the initiation of the investigation. Therefore, the procedural steps of "
                    "FIR registration and subsequent investigation are governed by the Bharatiya Nagarik Suraksha "
                    "Sanhita, 2023 (e.g. Section 173 for FIR, Section 176 for procedure)."
                ),
                notes=(
                    "Important judicial nuance: While the investigation procedure follows BNSS 2023, various High Courts "
                    "have addressed procedural applications (e.g. bail or petitions under s. 482 CrPC / s. 528 BNSS) "
                    "with specific jurisdictional directives."
                ),
            )

    def _resolve_evidence(
        self,
        offence_ev: TimelineEvent | None,
        fir_ev: TimelineEvent | None,
    ) -> DimensionResolution:
        rule = self.rule_store.get_rule("RULE-EVIDENCE-TRIAL-POST-JULY-2024")
        auth_dicts = [a.__dict__ for a in (rule.authority_refs if rule else [])]

        if fir_ev and fir_ev.date and fir_ev.date[:10] >= COMMENCEMENT_CUTOFF[:10]:
            return DimensionResolution(
                dimension=LegalDimension.EVIDENCE,
                result=DimensionResult.RULE_FOUND,
                rule_ids=[rule.rule_id] if rule else [],
                applicable_instrument="Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023)",
                applicable_sections=["BSA 2023 subject to Section 170(2) savings"],
                authorities=auth_dicts,
                reasoning_basis=(
                    "For proceedings initiated after 1 July 2024, evidentiary procedures and tender of evidence "
                    "are governed by the Bharatiya Sakshya Adhiniyam, 2023. However, under Section 170(2) of BSA, "
                    "rights acquired or liabilities incurred under the repealed Indian Evidence Act, 1872 are saved."
                ),
                notes="Evidence law transition governed by BSA 2023 s.170(2) and procedural prospectivity principles.",
            )

        return DimensionResolution(
            dimension=LegalDimension.EVIDENCE,
            result=DimensionResult.RULE_FOUND,
            rule_ids=[rule.rule_id] if rule else [],
            applicable_instrument="Indian Evidence Act, 1872 (for pending trials) / BSA 2023",
            authorities=auth_dicts,
            reasoning_basis="Evidence law follows the status of proceedings and trial date per BSA Section 170.",
        )

    def _generate_savings_analysis(
        self,
        offence_ev: TimelineEvent | None,
        fir_ev: TimelineEvent | None,
    ) -> dict[str, Any]:
        analysis: dict[str, Any] = {
            "bns_section_358": {
                "provision": "BNS Section 358(2)",
                "effect": "Saves previous operation of IPC 1860, accrued liabilities, penalties incurred; allows proceedings to be instituted as if IPC not repealed.",
                "applicable_here": bool(offence_ev and offence_ev.date and offence_ev.date[:10] < COMMENCEMENT_CUTOFF[:10]),
            },
            "bnss_section_531": {
                "provision": "BNSS Section 531(2)(a)",
                "effect": "Expressly continues CrPC 1973 for appeals, applications, trials, inquiries, or investigations PENDING immediately before 1 July 2024.",
                "applicable_here": bool(fir_ev and fir_ev.date and fir_ev.date[:10] < COMMENCEMENT_CUTOFF[:10]),
                "pending_condition_met": bool(fir_ev and fir_ev.date and fir_ev.date[:10] < COMMENCEMENT_CUTOFF[:10]),
            },
            "bsa_section_170": {
                "provision": "BSA Section 170(2)",
                "effect": "Saves previous operation of IEA 1872, accrued rights and liabilities.",
                "applicable_here": True,
            },
        }
        return analysis

