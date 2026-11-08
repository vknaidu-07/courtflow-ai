"""
CourtFlow AI — Temporal Rule Store
Reference: Master Prompt v3, Section 8.1 & Appendix B

"Rules are data, not code."
Each rule is a reviewed record with conditions, outcomes, and authoritative citations.
"""

from __future__ import annotations

from app.legal_intelligence.temporal.models import (
    AuthorityReference,
    DimensionResult,
    LegalDimension,
    ReviewStatus,
    TemporalRuleRecord,
)


class TemporalRuleStore:
    """Store of reviewed temporal conflict rules across criminal law transitions."""

    def __init__(self) -> None:
        self._rules: dict[str, TemporalRuleRecord] = {}
        self._populate_seed_rules()

    def register_rule(self, rule: TemporalRuleRecord) -> None:
        self._rules[rule.rule_id] = rule

    def get_rule(self, rule_id: str) -> TemporalRuleRecord | None:
        return self._rules.get(rule_id)

    def get_rules_by_dimension(self, dimension: LegalDimension) -> list[TemporalRuleRecord]:
        return [r for r in self._rules.values() if r.dimension == dimension]

    def _populate_seed_rules(self) -> None:
        # Rule 1: Substantive Liability for Offence Pre-July 1, 2024
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-SUBSTANTIVE-PRE-JULY-2024",
                dimension=LegalDimension.SUBSTANTIVE,
                old_instrument="Indian Penal Code, 1860 (Act 45 of 1860)",
                new_instrument="Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023)",
                triggering_event="alleged_offence_date",
                outcome="IPC_1860",
                conditions={
                    "offence_date_operator": "<",
                    "cutoff_date": "2024-07-01T00:00:00",
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Constitution of India, Article 20(1)",
                        court="Supreme Court of India / Constitutional Text",
                        bench_type="Constituent Assembly / Binding",
                        ratio_summary="Prohibits ex post facto penal legislation and retrospective criminalization or penalty enhancement.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="Bharatiya Nyaya Sanhita, 2023, Section 358(2)",
                        court="Parliament of India",
                        ratio_summary="Repeal of IPC does not affect previous operation, liability incurred, or punishment imposed; proceedings may be instituted/continued as if IPC not repealed.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="Rao Shiv Bahadur Singh v. State of Vindhya Pradesh, AIR 1953 SC 394",
                        court="Supreme Court of India",
                        bench_type="Constitution Bench",
                        year=1953,
                        ratio_summary="Article 20(1) bars conviction under a law not in force at the time of the commission of the act charged.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="Kedar Nath v. State of West Bengal, AIR 1953 SC 404",
                        court="Supreme Court of India",
                        bench_type="Constitution Bench",
                        year=1953,
                        ratio_summary="A person can only be convicted and punished under substantive law existing at the time of the offence.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="Established law: Substantive liability is anchored exclusively to the date of offence commission.",
            )
        )

        # Rule 2: Substantive Liability for Offence Post-July 1, 2024
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-SUBSTANTIVE-POST-JULY-2024",
                dimension=LegalDimension.SUBSTANTIVE,
                old_instrument="Indian Penal Code, 1860 (Act 45 of 1860)",
                new_instrument="Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023)",
                triggering_event="alleged_offence_date",
                outcome="BNS_2023",
                conditions={
                    "offence_date_operator": ">=",
                    "cutoff_date": "2024-07-01T00:00:00",
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Bharatiya Nyaya Sanhita, 2023, Section 1(2) & MHA S.O. 848(E)",
                        court="Parliament of India / Ministry of Home Affairs",
                        ratio_summary="BNS came into force on 1 July 2024; applies to offences committed on or after 1 July 2024.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="Offences committed after midnight 1 July 2024 are charged under BNS 2023.",
            )
        )

        # Rule 3: Procedural Dimension — Pending Investigation as of 1 July 2024
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-PROCEDURAL-PENDING-AT-COMMENCEMENT",
                dimension=LegalDimension.PROCEDURAL,
                old_instrument="Code of Criminal Procedure, 1973 (Act 2 of 1974)",
                new_instrument="Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023)",
                triggering_event="pending_status_on_commencement",
                outcome="CRPC_1974",
                conditions={
                    "investigation_pending_on_2024_07_01": True,
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Bharatiya Nagarik Suraksha Sanhita, 2023, Section 531(2)(a)",
                        court="Parliament of India",
                        ratio_summary="If immediately before 1 July 2024 any appeal, application, trial, inquiry or investigation is pending, it shall be disposed of/continued under CrPC 1973 as if BNSS had not come into force.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="Express statutory carveout for pending proceedings.",
            )
        )

        # Rule 4: Procedural Dimension — FIR registered after 1 July 2024 (No pending investigation on 1 July 2024)
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-PROCEDURAL-FIR-POST-JULY-2024",
                dimension=LegalDimension.PROCEDURAL,
                old_instrument="Code of Criminal Procedure, 1973 (Act 2 of 1974)",
                new_instrument="Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023)",
                triggering_event="fir_registration_date",
                outcome="BNSS_2023",
                conditions={
                    "fir_date_operator": ">=",
                    "cutoff_date": "2024-07-01T00:00:00",
                    "investigation_pending_on_2024_07_01": False,
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Bharatiya Nagarik Suraksha Sanhita, 2023, Section 531(2)(a) (negative implication)",
                        court="Parliament of India",
                        ratio_summary="Savings under s.531(2)(a) apply strictly to investigations 'pending' immediately before commencement. Where no investigation was pending, new procedural code governs.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="Punjab and Haryana High Court in XXX v. State of UT Chandigarh (2024)",
                        court="High Court of Punjab and Haryana",
                        bench_type="Single Judge",
                        year=2024,
                        ratio_summary="Where FIR is registered post-1 July 2024, the investigation is governed by BNSS 2023, even though substantive offences are under IPC 1860.",
                        is_binding_in_ap=False,
                        source_tier="T1",
                    ),
                    AuthorityReference(
                        citation="Rajasthan High Court in Krishan Joshi v. State of Rajasthan (2024)",
                        court="High Court of Rajasthan",
                        bench_type="Single Judge",
                        year=2024,
                        ratio_summary="Affirms that procedural steps commenced after 1 July 2024 without a pending pre-commencement investigation fall under BNSS 2023.",
                        is_binding_in_ap=False,
                        source_tier="T1",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="Investigation procedure instituted post-1 July 2024 is governed by BNSS 2023.",
            )
        )

        # Rule 5: Evidence Dimension — BSA 2023 and Section 170 Savings
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-EVIDENCE-TRIAL-POST-JULY-2024",
                dimension=LegalDimension.EVIDENCE,
                old_instrument="Indian Evidence Act, 1872 (Act 1 of 1872)",
                new_instrument="Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023)",
                triggering_event="evidence_tendering_and_trial_date",
                outcome="BSA_2023_WITH_SAVINGS",
                conditions={
                    "trial_commenced_operator": ">=",
                    "cutoff_date": "2024-07-01T00:00:00",
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Bharatiya Sakshya Adhiniyam, 2023, Section 170(2)",
                        court="Parliament of India",
                        ratio_summary="Repeal of IEA does not affect previous operation, right acquired, liability or penalty incurred, and legal proceedings may be instituted/continued as if IEA not repealed.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="Supreme Court principles on procedural/evidentiary changes (Gurbachan Singh v. Satpal Singh, AIR 1990 SC 209)",
                        court="Supreme Court of India",
                        bench_type="Division Bench",
                        year=1990,
                        ratio_summary="Rules of evidence are generally procedural and prospective from date of proceeding, except where substantive rights or accrued liabilities are impaired.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="BSA governs evidence tendered in trials commenced post-1 July 2024; pre-existing certificates or accrued rights saved under s.170(2).",
            )
        )

        # Rule 6: Constitutional Protection — Article 20(1) Absolute Shield
        self.register_rule(
            TemporalRuleRecord(
                rule_id="RULE-CONSTITUTIONAL-ART-20-1",
                dimension=LegalDimension.CONSTITUTIONAL,
                old_instrument="Fundamental Rights, Part III, Constitution of India",
                new_instrument="N/A",
                triggering_event="offence_date_vs_legislation_commencement",
                outcome="CONSTITUTIONAL_IMMUNITY_FROM_RETROACTIVE_PENALTY",
                conditions={
                    "offence_date_prior_to_enactment": True,
                },
                authority_refs=[
                    AuthorityReference(
                        citation="Constitution of India, Article 20(1)",
                        court="Supreme Court of India",
                        bench_type="Constitutional Text",
                        year=1950,
                        ratio_summary="Fundamental guarantee: (1) No conviction except for violation of law in force at time of commission; (2) No penalty greater than that which could be inflicted under the law in force at time of commission.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                    AuthorityReference(
                        citation="State of Maharashtra v. Kaliar Koil Subramaniam Ramaswamy, AIR 1977 SC 2091",
                        court="Supreme Court of India",
                        bench_type="Division Bench",
                        year=1977,
                        ratio_summary="Article 20(1) operates as an injunction against legislature and courts preventing retroactive enhancement of punishment.",
                        is_binding_in_ap=True,
                        source_tier="T0",
                    ),
                ],
                review_status=ReviewStatus.REVIEWED,
                notes="Non-negotiable constitutional limitation applicable to all criminal proceedings in India.",
            )
        )

