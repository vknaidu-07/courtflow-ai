"""Authoritative State Amendment Overlay & Foreign-State Block Detector (P1).

Supplements Central Bare Acts (e.g. IndiaCode PDFs) that omit Andhra Pradesh State Amendments
or embed unrelated state amendments (e.g. Karnataka, Maharashtra, Tamil Nadu).
Every entry is explicitly labeled as a curated statutory-amendment note — never fabricated case law.
"""

from __future__ import annotations

import re

# Regex matching embedded *other-state* amendment headers inside Central IndiaCode PDFs
OTHER_STATE_AMENDMENT_RE = re.compile(
    r"\b(?:Karnataka|Maharashtra|Tamil\s+Nadu|Uttar\s+Pradesh|West\s+Bengal|Kerala|Gujarat|"
    r"Rajasthan|Madhya\s+Pradesh|Punjab|Haryana|Bihar|Odisha|Orissa|Assam|Himachal\s+Pradesh|"
    r"Jammu\s+and\s+Kashmir|Goa|Pondicherry|Puducherry|Delhi|Tripura|Meghalaya|Manipur)\b"
    r".{0,45}\b(?:Amendment\s+of\s+section|State\s+Amendment|Inserted\s+by|Substituted\s+by|"
    r"In\s+section\s+\d+|After\s+section\s+\d+)",
    re.IGNORECASE | re.DOTALL,
)

# Curated AP State Amendment overlay notes keyed by canonical act_alias
AP_STATE_AMENDMENTS: dict[str, list[dict[str, str]]] = {
    "REGISTRATION_1908": [
        {
            "provision": "Section 17(1)(g) (AP State Amendment)",
            "amending_act": "Andhra Pradesh Act 4 of 1999 (w.e.f. 01.04.1999)",
            "summary": (
                "Inserts clause (g) into Section 17(1) of the Registration Act, 1908 in Andhra Pradesh, "
                "making instruments of agreement of sale of immovable property of the value of Rs. 100 and upwards "
                "compulsorily registrable. Note: Section 49 Proviso was NOT overridden by AP Act 4 of 1999, "
                "so an unregistered agreement of sale remains admissible as evidence of a contract in a suit "
                "for specific performance (though it cannot be invoked for part performance under Section 53A TPA). "
                "The Central IndiaCode PDF (JUDI-00104) omits this AP State Amendment."
            ),
            "verification_status": "Verified secondary legal overlay (verify official AP Gazette before official reliance)",
        },
    ],
    "AP_APARTMENTS_1987": [
        {
            "provision": "Section 2 (1993 AP Amendment) & Scope Boundary",
            "amending_act": "A.P. Apartments (Promotion of Construction and Ownership) (Amendment) Act, 1993",
            "summary": (
                "Substituted Section 2 so the Act applies to covered apartment properties and owners must execute "
                "and register the Declaration. Scope strictly covers multi-apartment buildings (5+ apartments, "
                "or 2+ buildings with 2+ apartments each) intended for residence/office/trade/business — NOT raw "
                "agricultural land unless lawfully converted for non-agricultural use. "
                "The local PDF (JUDI-00234) contains the unamended 1987 text of Section 2."
            ),
            "verification_status": "Verified secondary legal overlay (verify official AP Gazette before official reliance)",
        },
    ],
}

# Specialized statute scope boundaries (doc_id / act_alias -> scope tags)
DOC_SCOPE_RULES: dict[str, set[str]] = {
    "JUDI-00234": {"apartments_urban"},
    "SCI_RULES_2013": {"court_supreme"},
    "SCI_RULES_1966": {"court_supreme"},
    "APHC_WRIT_RULES_1977": {"court_high"},
    "APHC_APPELLATE_RULES": {"court_high"},
    "APHC_ORIGINAL_RULES": {"court_high"},
}


def get_ap_amendment_notes(act_aliases: list[str], doc_ids: list[str] | None = None) -> list[dict[str, str]]:
    """Return applicable curated AP State Amendment overlay notes for retrieved Central/AP Acts."""
    seen: set[str] = set()
    notes: list[dict[str, str]] = []
    keys = list(act_aliases)
    if doc_ids and "JUDI-00234" in doc_ids:
        keys.append("AP_APARTMENTS_1987")
    for k in keys:
        for note in AP_STATE_AMENDMENTS.get(k, []):
            nid = note["provision"]
            if nid not in seen:
                seen.add(nid)
                notes.append({"act_alias": k, **note})
    return notes


def detect_query_scopes(query: str) -> dict[str, bool]:
    ql = (query or "").lower()
    return {
        "mentions_agricultural": any(w in ql for w in ("agricultural land", "agriculture land", "farmland", "farm land", "paddy", "acre", "dry land", "wet land", "pattadar", "ryot")),
        "mentions_apartments": any(w in ql for w in ("apartment", "apartments", "flat ", "flats", "builder", "promoter", "condominium", "multi-storey", "multistorey")),
        "mentions_supreme_court": any(w in ql for w in ("supreme court", "slp", "special leave petition", "article 136", "constitution bench", "apex court")),
        "mentions_district_court": any(w in ql for w in ("district court", "trial court", "junior civil judge", "senior civil judge", "sub-court", "plaint", "written statement", "original suit", "munsif")),
        "mentions_commercial_dispute": any(w in ql for w in ("commercial court", "commercial dispute", "specified value")),
    }


def is_other_state_amendment_chunk(content: str, title: str = "") -> bool:
    """Detect chunks that primarily carry an unrelated State Amendment (e.g. Karnataka inside Central Reg Act)."""
    if "andhra pradesh" in (title or "").lower():
        return False
    return bool(OTHER_STATE_AMENDMENT_RE.search((content or "")[:700]))
