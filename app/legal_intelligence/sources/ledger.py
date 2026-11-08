"""
CourtFlow AI — Provision Version Ledger
Reference: Master Prompt v3, Phase 2 & Section 8

Maintains point-in-time statutory provision text, commencement dates, and repeal/savings provisions
checked against official Gazettes and Acts of Parliament.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.legal_intelligence.sources.registry import SourceReference, SourceTier


@dataclass(frozen=True)
class ProvisionRecord:
    provision_id: str             # e.g. "IPC-1860-SEC-302", "BNSS-2023-SEC-531"
    act_id: str                   # e.g. "ACT-IPC-1860", "ACT-BNSS-2023"
    act_name: str                 # e.g. "Indian Penal Code, 1860"
    act_number_and_year: str      # e.g. "Act 45 of 1860"
    section_number: str           # e.g. "302", "531", "Art. 20(1)"
    section_title: str            # e.g. "Punishment for murder", "Repeal and savings"
    full_text: str                # Gazette / official primary text
    valid_from: str               # ISO datetime or date e.g. "1860-10-06T00:00:00"
    valid_until: str | None       # ISO datetime or date e.g. "2024-06-30T23:59:59" or None if ongoing
    status: str                   # "in_force", "repealed_with_savings", "prospective_in_force"
    source_tier: SourceTier       # T0_OFFICIAL
    source_ref: str               # e.g. "MHA-SO-849E-2024", "Gazette Act 46 of 2023"
    savings_clause_ref: str | None = None
    state_scope: str = "Central"  # Central or AP / State
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_in_force_on(self, target_date_iso: str) -> bool:
        """Determines if the provision was formally in force on target_date."""
        target_str = target_date_iso[:10]
        from_str = self.valid_from[:10]
        if target_str < from_str:
            return False
        if self.valid_until:
            until_str = self.valid_until[:10]
            if target_str > until_str:
                return False
        return True


class ProvisionVersionLedger:
    """In-memory and persistent catalog of verified statutory provisions across time."""

    def __init__(self) -> None:
        self._provisions: dict[str, ProvisionRecord] = {}
        self._load_seed_ledger()

    def register(self, record: ProvisionRecord) -> None:
        self._provisions[record.provision_id] = record

    def get(self, provision_id: str) -> ProvisionRecord | None:
        return self._provisions.get(provision_id)

    def search_by_act_and_section(self, act_alias: str, section_number: str) -> list[ProvisionRecord]:
        alias = act_alias.strip().upper()
        sec = section_number.strip().lower()
        results = []
        for p in self._provisions.values():
            if (alias in p.act_name.upper() or alias in p.act_id.upper()) and p.section_number.lower() == sec:
                results.append(p)
        return results

    def resolve_applicable_provision(
        self,
        act_alias: str,
        section_number: str,
        event_date_iso: str,
    ) -> ProvisionRecord | None:
        """Finds the provision that was in force on the specified event date."""
        candidates = self.search_by_act_and_section(act_alias, section_number)
        for c in candidates:
            if c.is_in_force_on(event_date_iso):
                return c
        return None

    def _load_seed_ledger(self) -> None:
        # 1. Constitution Article 20(1)
        self.register(
            ProvisionRecord(
                provision_id="CONST-ART-20-1",
                act_id="ACT-CONSTITUTION-INDIA",
                act_name="Constitution of India",
                act_number_and_year="1950",
                section_number="20(1)",
                section_title="Protection in respect of conviction for offences",
                full_text=(
                    "20. (1) No person shall be convicted of any offence except for violation "
                    "of a law in force at the time of the commission of the act charged as an offence, "
                    "nor be subjected to a penalty greater than that which might have been inflicted "
                    "under the law in force at the time of the commission of the offence."
                ),
                valid_from="1950-01-26T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="Constitution of India, Official Text",
            )
        )

        # 2. Indian Penal Code, 1860 - Section 358 (BNS Repeal of IPC)
        self.register(
            ProvisionRecord(
                provision_id="BNS-2023-SEC-358",
                act_id="ACT-BNS-2023",
                act_name="Bharatiya Nyaya Sanhita, 2023",
                act_number_and_year="Act 45 of 2023",
                section_number="358",
                section_title="Repeal and savings",
                full_text=(
                    "358. (1) The Indian Penal Code (45 of 1860) is hereby repealed.\n"
                    "(2) Notwithstanding the repeal of the Code referred to in sub-section (1), it shall not affect—\n"
                    "(a) the previous operation of the Code so repealed or anything duly done or suffered thereunder; or\n"
                    "(b) any right, privilege, obligation or liability acquired, accrued or incurred under the Code so repealed; or\n"
                    "(c) any penalty, forfeiture or punishment incurred in respect of any offence committed against the Code so repealed; or\n"
                    "(d) any investigation, legal proceeding or remedy in respect of any such penalty, forfeiture or punishment;\n"
                    "and any such investigation, legal proceeding or remedy may be instituted, continued or enforced, "
                    "and any such penalty, forfeiture or punishment may be imposed as if that Code had not been repealed.\n"
                    "(3) The mention of the particular matters in sub-section (2) shall not prejudice or affect the general application "
                    "of section 6 of the General Clauses Act, 1897 (10 of 1897) with regard to the effect of the repeal."
                ),
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-848E-2024",
            )
        )

        # 3. BNSS 2023 - Section 531 (Repeal and savings - CRITICAL)
        self.register(
            ProvisionRecord(
                provision_id="BNSS-2023-SEC-531",
                act_id="ACT-BNSS-2023",
                act_name="Bharatiya Nagarik Suraksha Sanhita, 2023",
                act_number_and_year="Act 46 of 2023",
                section_number="531",
                section_title="Repeal and savings",
                full_text=(
                    "531. (1) The Code of Criminal Procedure, 1973 (2 of 1974) is hereby repealed.\n"
                    "(2) Notwithstanding such repeal—\n"
                    "(a) if, immediately before the date on which this Sanhita comes into force, there is any appeal, "
                    "application, trial, inquiry or investigation pending, then, such appeal, application, trial, inquiry "
                    "or investigation shall be disposed of, continued, held or conducted, as the case may be, in accordance "
                    "with the provisions of the Code of Criminal Procedure, 1973, as in force immediately before such "
                    "commencement (hereinafter referred to as the old Code), as if this Sanhita had not come into force:\n"
                    "Provided that every warrant for arrest, notice or order issued or made under the old Code, shall, so far "
                    "as it is not inconsistent with the provisions of this Sanhita, have the same force and effect as if it had "
                    "been issued or made under the corresponding provisions of this Sanhita;\n"
                    "(b) all notifications published, proclamations issued, powers conferred, forms provided, local jurisdictions "
                    "defined, sentences passed and orders, rules and appointments, not being appointments as Special Magistrates, "
                    "made under the old Code and which are in force immediately before the commencement of this Sanhita, shall be "
                    "deemed, respectively, to have been published, issued, conferred, provided, defined, passed and made under the "
                    "corresponding provisions of this Sanhita;\n"
                    "(c) any sanction accorded or pending under the old Code shall be deemed to have been accorded or pending under "
                    "the corresponding provisions of this Sanhita;\n"
                    "(d) the provisions of the old Code shall continue to apply to any investigation into any offence committed "
                    "or alleged to have been committed before the commencement of this Sanhita, which is pending on such date, "
                    "as if this Sanhita had not come into force."
                ),
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-849E-2024",
                metadata={"scope": "criminal_procedure", "pending_proceedings_carveout": "531(2)(a)"},
            )
        )

        # 4. BSA 2023 - Section 170 (Repeal and savings)
        self.register(
            ProvisionRecord(
                provision_id="BSA-2023-SEC-170",
                act_id="ACT-BSA-2023",
                act_name="Bharatiya Sakshya Adhiniyam, 2023",
                act_number_and_year="Act 47 of 2023",
                section_number="170",
                section_title="Repeal and savings",
                full_text=(
                    "170. (1) The Indian Evidence Act, 1872 (1 of 1872) is hereby repealed.\n"
                    "(2) Notwithstanding such repeal of the Indian Evidence Act, 1872, such repeal shall not affect—\n"
                    "(a) the previous operation of the Act so repealed or anything duly done or suffered thereunder;\n"
                    "(b) any right, privilege, obligation or liability acquired, accrued or incurred under the Act so repealed;\n"
                    "(c) any penalty, forfeiture or punishment incurred in respect of any offence committed against the Act so repealed; or\n"
                    "(d) any investigation, legal proceeding or remedy in respect of any such penalty, forfeiture or punishment;\n"
                    "and any such investigation, legal proceeding or remedy may be instituted, continued or enforced, "
                    "and any such penalty, forfeiture or punishment may be imposed as if that Act had not been repealed."
                ),
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-850E-2024",
            )
        )

        # 5. IPC Section 302 (Murder penalty)
        self.register(
            ProvisionRecord(
                provision_id="IPC-1860-SEC-302",
                act_id="ACT-IPC-1860",
                act_name="Indian Penal Code, 1860",
                act_number_and_year="Act 45 of 1860",
                section_number="302",
                section_title="Punishment for murder",
                full_text="302. Punishment for murder.—Whoever commits murder shall be punished with death, or imprisonment for life, and shall also be liable to fine.",
                valid_from="1860-10-06T00:00:00",
                valid_until="2024-06-30T23:59:59",
                status="repealed_with_savings",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="India Code Act 45 of 1860",
                savings_clause_ref="BNS-2023-SEC-358",
            )
        )

        # 6. BNS Section 103 (Murder penalty)
        self.register(
            ProvisionRecord(
                provision_id="BNS-2023-SEC-103",
                act_id="ACT-BNS-2023",
                act_name="Bharatiya Nyaya Sanhita, 2023",
                act_number_and_year="Act 45 of 2023",
                section_number="103",
                section_title="Punishment for murder",
                full_text="103. (1) Whoever commits murder shall be punished with death or imprisonment for life, and shall also be liable to fine. (2) When a group of five or more persons acting in concert commits murder on the ground of race, caste or community, sex, place of birth, language, personal belief or any other similar ground, each member of such group shall be punished with death or with imprisonment for life, and shall also be liable to fine.",
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-848E-2024",
            )
        )

        # 7. CrPC Section 154 (FIR)
        self.register(
            ProvisionRecord(
                provision_id="CRPC-1974-SEC-154",
                act_id="ACT-CRPC-1974",
                act_name="Code of Criminal Procedure, 1973",
                act_number_and_year="Act 2 of 1974",
                section_number="154",
                section_title="Information in cognizable cases",
                full_text="154. Information in cognizable cases.—(1) Every information relating to the commission of a cognizable offence, if given orally to an officer in charge of a police station, shall be reduced to writing by him or under his direction, and be read over to the informant...",
                valid_from="1974-04-01T00:00:00",
                valid_until="2024-06-30T23:59:59",
                status="repealed_with_savings",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="India Code Act 2 of 1974",
                savings_clause_ref="BNSS-2023-SEC-531",
            )
        )

        # 8. BNSS Section 173 (Information in cognizable cases - FIR)
        self.register(
            ProvisionRecord(
                provision_id="BNSS-2023-SEC-173",
                act_id="ACT-BNSS-2023",
                act_name="Bharatiya Nagarik Suraksha Sanhita, 2023",
                act_number_and_year="Act 46 of 2023",
                section_number="173",
                section_title="Information in cognizable cases",
                full_text="173. (1) Every information relating to the commission of a cognizable offence, irrespective of the area where the offence is committed, may be given orally or by electronic communication to an officer in charge of a police station...",
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-849E-2024",
            )
        )

        # 9. CrPC Section 482 (Inherent powers)
        self.register(
            ProvisionRecord(
                provision_id="CRPC-1974-SEC-482",
                act_id="ACT-CRPC-1974",
                act_name="Code of Criminal Procedure, 1973",
                act_number_and_year="Act 2 of 1974",
                section_number="482",
                section_title="Saving of inherent powers of High Court",
                full_text="482. Saving of inherent powers of High Court.—Nothing in this Code shall be deemed to limit or affect the inherent powers of the High Court to make such orders as may be necessary to give effect to any order under this Code, or to prevent abuse of the process of any Court or otherwise to secure the ends of justice.",
                valid_from="1974-04-01T00:00:00",
                valid_until="2024-06-30T23:59:59",
                status="repealed_with_savings",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="India Code Act 2 of 1974",
                savings_clause_ref="BNSS-2023-SEC-531",
            )
        )

        # 10. BNSS Section 528 (Inherent powers of High Court)
        self.register(
            ProvisionRecord(
                provision_id="BNSS-2023-SEC-528",
                act_id="ACT-BNSS-2023",
                act_name="Bharatiya Nagarik Suraksha Sanhita, 2023",
                act_number_and_year="Act 46 of 2023",
                section_number="528",
                section_title="Saving of inherent powers of High Court",
                full_text="528. Nothing in this Sanhita shall be deemed to limit or affect the inherent powers of the High Court to make such orders as may be necessary to give effect to any order under this Sanhita, or to prevent abuse of the process of any Court or otherwise to secure the ends of justice.",
                valid_from="2024-07-01T00:00:00",
                valid_until=None,
                status="in_force",
                source_tier=SourceTier.T0_OFFICIAL,
                source_ref="MHA-SO-849E-2024",
            )
        )

