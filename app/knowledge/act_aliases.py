"""Canonical Act / Rule alias normalization for exact legal provision lookup."""

from __future__ import annotations

import re

# Ordered patterns (more specific first!) mapping title/query substrings -> canonical alias
ACT_ALIAS_RULES: list[tuple[str, str]] = [
    (r"bharatiya nyaya sanhita|\bbns\b", "BNS_2023"),
    (r"bharatiya nagarik suraksha sanhita|\bbnss\b", "BNSS_2023"),
    (r"bharatiya sakshya adhiniyam|\bbsa\b", "BSA_2023"),
    (r"indian penal code|\bipc\b", "IPC_1860"),
    (r"code of criminal procedure|\bcr\.?\s*p\.?\s*c\.?\b", "CRPC_1973"),
    (r"indian evidence act|\biea\b|\bevidence act,?\s*1872\b", "IEA_1872"),
    (r"code of civil procedure|\bc\.?\s*p\.?\s*c\.?\b", "CPC_1908"),
    (r"constitution of india|\bconstitution\b", "CONSTITUTION"),
    (r"civil rules of practice", "AP_CIVIL_RULES"),
    (r"criminal rules of practice", "AP_CRIMINAL_RULES"),
    (r"andhra pradesh court[- ]?fees|ap court[- ]?fees", "AP_COURT_FEES_1956"),
    (r"pattadar pass\s*books|rights in land and pattadar", "AP_ROR_1971"),
    (r"andhra pradesh civil courts act", "AP_CIVIL_COURTS_1972"),
    (r"andhra pradesh.*registration act.*rules|ap registration rules", "AP_REG_RULES"),
    (r"writ proceedings rules", "APHC_WRIT_RULES_1977"),
    (r"appellate side rules", "APHC_APPELLATE_RULES"),
    (r"original side rules", "APHC_ORIGINAL_RULES"),
    (r"supreme court rules,?\s*2013|sc rules,?\s*2013", "SCI_RULES_2013"),
    (r"supreme court rules,?\s*1966", "SCI_RULES_1966"),
    (r"esakshya management rules", "AP_ESAKSHYA_2026"),
    (r"family court.*andhra pradesh.*rules", "AP_FAMILY_COURT_RULES"),
    (r"negotiable instruments act|\bni act\b|\bn\.?i\.? act\b", "NI_ACT_1881"),
    (r"indian contract act|\bcontract act\b", "CONTRACT_1872"),
    (r"specific relief act|\bsra\b", "SRA_1963"),
    (r"limitation act", "LIMITATION_1963"),
    (r"transfer of property act|\btpa\b|\bt\.?p\.? act\b", "TPA_1882"),
    (r"registration act,?\s*1908|\bregistration act\b", "REGISTRATION_1908"),
    (r"indian stamp act|\bstamp act\b", "STAMP_1899"),
    (r"hindu marriage act|\bhma\b", "HMA_1955"),
    (r"hindu succession act|\bhsa\b", "HSA_1956"),
    (r"hindu adoptions and maintenance|\bhama\b", "HAMA_1956"),
    (r"hindu minority and guardianship|\bhmga\b", "HMGA_1956"),
    (r"special marriage act|\bsma\b", "SMA_1954"),
    (r"family courts act", "FAMILY_COURTS_1984"),
    (r"guardians and wards act", "GUARDIANS_1890"),
    (r"domestic violence act|\bpwdva\b|\bdv act\b", "PWDVA_2005"),
    (r"dowry prohibition act", "DOWRY_1961"),
    (r"senior citizens act|maintenance and welfare of parents", "SENIOR_CITIZENS_2007"),
    (r"insolvency and bankruptcy code|\bibc\b", "IBC_2016"),
    (r"companies act,?\s*2013|\bcompanies act\b", "COMPANIES_2013"),
    (r"limited liability partnership|\bllp act\b", "LLP_2008"),
    (r"arbitration and conciliation|\barbitration act\b", "ARBITRATION_1996"),
    (r"consumer protection act|\bcpa\b", "CONSUMER_2019"),
    (r"commercial courts act", "COMMERCIAL_COURTS_2015"),
    (r"mediation act", "MEDIATION_2023"),
    (r"legal services authorities act|\blsa act\b", "LSA_1987"),
    (r"sarfaesi|securitisation and reconstruction", "SARFAESI_2002"),
    (r"information technology act|\bit act\b", "IT_ACT_2000"),
    (r"digital personal data protection|\bdpdp\b", "DPDP_2023"),
    (r"motor vehicles act|\bmv act\b|\bm\.?v\.? act\b", "MV_ACT_1988"),
    (r"protection of children from sexual offences|\bpocso\b", "POCSO_2012"),
    (r"juvenile justice|\bjj act\b", "JJ_ACT_2015"),
    (r"prevention of atrocities|\bsc/?st act\b", "SCST_1989"),
    (r"narcotic drugs and psychotropic|\bndps\b", "NDPS_1985"),
    (r"prevention of corruption|\bpc act\b", "PCA_1988"),
    (r"prevention of money[- ]laundering|\bpmla\b", "PMLA_2002"),
    (r"right to information|\brti act\b|\brti\b", "RTI_2005"),
    (r"advocates act", "ADVOCATES_1961"),
    (r"contempt of courts act", "CONTEMPT_1971"),
    (r"general clauses act", "GENERAL_CLAUSES_1897"),
    (r"central goods and services tax|\bcgst\b", "CGST_2017"),
    (r"andhra pradesh goods and services tax|\bapgst\b", "APGST_2017"),
    (r"sexual harassment of women at workplace|\bposh\b", "POSH_2013"),
    (r"land acquisition.*2013|\blarr\b|\brfctlar\b", "LARR_2013"),
    (r"real estate.*regulation|\brera\b", "RERA_2016"),
    (r"prohibition of benami|\bbenami\b", "BENAMI_1988"),
    (r"unlawful activities|\buapa\b", "UAPA_1967"),
    (r"arms act", "ARMS_1959"),
    (r"national green tribunal|\bngt\b", "NGT_2010"),
    (r"environment.*protection.*act", "EPA_1986"),
    (r"code on wages", "WAGES_CODE_2019"),
    (r"industrial relations code", "IR_CODE_2020"),
    (r"code on social security", "SS_CODE_2020"),
    (r"occupational safety.*code", "OSH_CODE_2020"),
    (r"industrial disputes act", "ID_ACT_1947"),
    (r"minimum wages act", "MIN_WAGES_1948"),
    (r"payment of gratuity", "GRATUITY_1972"),
    (r"partnership act", "PARTNERSHIP_1932"),
    (r"sale of goods act", "SALE_OF_GOODS_1930"),
    (r"indian easements act|\beasements act\b", "EASEMENTS_1882"),
    (r"indian succession act", "INDIAN_SUCCESSION_1925"),
    (r"indian trusts act", "TRUSTS_1882"),
    (r"court[- ]?fees act,?\s*1870", "COURT_FEES_1870"),
    (r"suits valuation act", "SUITS_VALUATION_1887"),
]

COMPILED_ACT_RULES = [(re.compile(pat, re.IGNORECASE), alias) for pat, alias in ACT_ALIAS_RULES]

# Historical <-> New Criminal Law correspondence map for transition awareness
CRIMINAL_TRANSITION_PAIRS: list[dict[str, str]] = [
    {"old_act": "IPC_1860", "new_act": "BNS_2023", "effective_date": "2024-07-01", "note": "Substantive offences committed before 01-07-2024 remain governed by IPC 1860 (Art. 20(1) Constitution & BNS s.358). Note BNS s.106(2) deferred per MHA S.O. 850(E)."},
    {"old_act": "CRPC_1973", "new_act": "BNSS_2023", "effective_date": "2024-07-01", "note": "Savings under BNSS s.531(2)(a): pending trials/investigations/appeals immediately before 01-07-2024 continue under CrPC 1973; fresh proceedings on/after 01-07-2024 follow BNSS 2023."},
    {"old_act": "IEA_1872", "new_act": "BSA_2023", "effective_date": "2024-07-01", "note": "BSA 2023 governs admissibility/evidence in fresh proceedings from 01-07-2024; electronic records governed by s.63 BSA (successor to s.65B IEA)."},
]


def detect_act_alias(text: str) -> str:
    if not text:
        return ""
    for pat, alias in COMPILED_ACT_RULES:
        if pat.search(text):
            return alias
    return ""


def detect_all_act_aliases(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for pat, alias in COMPILED_ACT_RULES:
        if pat.search(text) and alias not in seen:
            seen.add(alias)
            found.append(alias)
    return found


# Documented AP District Judiciary administrative section routing (strictly separate from statutory provisions!)
AP_DEPARTMENT_ROUTING: list[dict[str, object]] = [
    {
        "section": "Central Filing / Scrutiny Section (Filing Counter)",
        "handles": ["fresh plaint", "original suit", "os filing", "petition filing", "vakalatnama", "court fee", "court fees", "suits valuation", "caveat", "efiling scrutiny", "limitation check", "check slip", "checklist", "check-list", "cheque bounce", "return and representation", "numbering of cases", "filing"],
        "role": "Receives, scrutinizes, verifies court fees/valuation/limitation/checklists, and registers fresh civil and criminal filings.",
        "governing_references": ["AP Civil Rules of Practice", "AP Court-Fees and Suits Valuation Act, 1956", "eFiling User Manual"],
        "authority_note": "Administrative distribution may vary slightly by District Court standing orders; verify with the Principal District Court Superintendent.",
    },
    {
        "section": "Criminal Section / Bench Clerk (Criminal)",
        "handles": ["fir", "remand", "bail application", "anticipatory bail", "chargesheet", "final report", "calendar case", "sessions case", "warrant", "nbw", "summons criminal", "proclamation", "attachment criminal", "bnss", "crpc", "bns", "ipc", "498a", "138 ni"],
        "role": "Manages criminal case dockets, remand extensions, bail registers, warrants/summons, chargesheet scrutiny, and trial listings.",
        "governing_references": ["Criminal Rules of Practice and Circular Orders, 1990", "BNSS, 2023", "CrPC, 1973 (transitional)"],
        "authority_note": "Verify Sessions vs Magistrate jurisdiction and District Standing Orders.",
    },
    {
        "section": "Civil Section / Bench Clerk (Civil)",
        "handles": ["injunction", "temporary injunction", "execution petition", "ep filing", "written statement", "interlocutory application", "ia ", "attachment before judgment", "commissioner", "decree drafting", "appeal suit", "civil revision"],
        "role": "Maintains civil suit diaries, interlocutory applications, decree preparation, and Execution Petition (EP) registers.",
        "governing_references": ["AP Civil Rules of Practice", "Code of Civil Procedure, 1908", "APHC Execution Petition Guidelines"],
        "authority_note": "Administrative practice follows High Court Circulars and local District Court distribution.",
    },
    {
        "section": "Copying Section (Copyist Establishment)",
        "handles": ["certified copy", "copy application", "ca form", "c.a.", "copying stamp", "judgment copy", "order copy", "urgent copy", "third party copy"],
        "role": "Receives Copy Applications (C.A.), calculates copyist charges/stamps, prepares and certifies copies of judgments, orders, and records.",
        "governing_references": ["AP Civil Rules of Practice", "Criminal Rules of Practice, 1990", "Copy Application Form"],
        "authority_note": "Third-party copy applications require judicial permission as per APHC Rules.",
    },
    {
        "section": "Process Server / Nazarat (Central Nazarat)",
        "handles": ["process fee", "service of summons", "notice service", "bailable warrant", "execution warrant", "delivery warrant", "ameen", "bailiff", "nstep", "batta"],
        "role": "Issues and serves civil/criminal summons, notices, warrants, and court-directed executions through Bailiffs/Process Servers and NSTEP.",
        "governing_references": ["Order V CPC", "Process Fee Form", "NSTEP User Manual"],
        "authority_note": "District Central Nazarat coordinates outstation process service.",
    },
    {
        "section": "Record Room (Central Record Room)",
        "handles": ["disposed record", "old record", "consignment", "inspection of file", "destruction of records", "weeding", "record assistant", "archive", "call for records"],
        "role": "Archives disposed case files, handles record inspection requests, destruction schedules, and record transmission to appellate courts.",
        "governing_references": ["AP Civil Rules of Practice", "Inspection Form", "Standing Orders Revised 2004"],
        "authority_note": "Follow retention period rules before any destruction proposal.",
    },
    {
        "section": "Establishment Section",
        "handles": ["leave", "service register", "promotion", "roster", "transfer", "posting", "recruitment", "disciplinary", "departmental inquiry", "increment", "seniority", "ministerial staff", "staff welfare", "apjmsr"],
        "role": "Handles employee service records, leave, transfers, promotions, rosters, recruitment, and disciplinary administration.",
        "governing_references": ["AP Judicial Ministerial Service Rules", "AP State Judicial (Service and Cadre) Rules, 2026"],
        "authority_note": "Final sanction/approval always rests with the Principal District Judge / Chief Administrative Officer.",
    },
    {
        "section": "Accounts Section",
        "handles": ["salary", "payroll", "bill", "voucher", "budget", "tada", "ta/da", "gpf", "pension", "court deposit", "ccd", "civil court deposit", "fine remittance", "challan", "treasury", "audit", "refund", "epay"],
        "role": "Manages judicial salaries, treasury bills, budgets, fine remittances, Civil Court Deposits (CCD), refunds, ePay reconciliation, and audit.",
        "governing_references": ["AP Civil Rules of Practice (Accounts/CCD)", "ePay User Manual"],
        "authority_note": "Disbursements and refunds require Superintendent scrutiny and Presiding Officer sanction.",
    },
    {
        "section": "Computer / eCourts Section",
        "handles": ["cis", "ecourts", "njdg", "efiling", "video conferencing", "vc link", "esakshya", "server", "uploading order", "cause list", "digital signature", "fast", "faster", "case status"],
        "role": "Operates CIS 3.0, eFiling, eSakshya, NJDG synchronization, VC hearings, daily cause-list uploads, and IT support.",
        "governing_references": ["CIS 3.0 Case Management Manual", "eFiling Services 3.0 Manual", "AP eSakshya Management Rules, 2026", "APHC VC SOP"],
        "authority_note": "Coordinate with High Court CPC (Central Project Coordinator) for statewide outages.",
    },
    {
        "section": "RTI / Public Information Section",
        "handles": ["rti", "right to information", "pio", "public information officer", "first appeal rti", "section 4(1)(b)", "information fee"],
        "role": "Handles RTI applications under Section 6, maintains Section 4(1)(b) proactive disclosures, and tracks statutory response deadlines.",
        "governing_references": ["Right to Information Act, 2005", "AP High Court RTI Rules, 2005", "Manual of Judicial Department"],
        "authority_note": "Judicial records are primarily governed by Rules of Practice certified-copy procedures rather than RTI where applicable.",
    },
]
