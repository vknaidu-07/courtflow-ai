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
    (r"societies registration act", "AP_SOCIETIES_REG_2001"),
    (r"medical practitioners registration act", "AP_MED_REG_1968"),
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

# Known canonical Act aliases paired with valid enactment years for fake-Act / year-mismatch checks
ACT_CANONICAL_YEARS: dict[str, set[str]] = {
    "BNS_2023": {"2023"},
    "BNSS_2023": {"2023"},
    "BSA_2023": {"2023"},
    "IPC_1860": {"1860"},
    "CRPC_1973": {"1973"},
    "IEA_1872": {"1872"},
    "CPC_1908": {"1908"},
    "NI_ACT_1881": {"1881"},
    "CONTRACT_1872": {"1872"},
    "SRA_1963": {"1963"},
    "LIMITATION_1963": {"1963"},
    "TPA_1882": {"1882"},
    "REGISTRATION_1908": {"1908"},
    "STAMP_1899": {"1899"},
    "HMA_1955": {"1955"},
    "HSA_1956": {"1956"},
    "HAMA_1956": {"1956"},
    "HMGA_1956": {"1956"},
    "SMA_1954": {"1954"},
    "FAMILY_COURTS_1984": {"1984"},
    "GUARDIANS_1890": {"1890"},
    "PWDVA_2005": {"2005"},
    "DOWRY_1961": {"1961"},
    "SENIOR_CITIZENS_2007": {"2007"},
    "IBC_2016": {"2016"},
    "COMPANIES_2013": {"2013"},
    "LLP_2008": {"2008"},
    "ARBITRATION_1996": {"1996"},
    "CONSUMER_2019": {"2019"},
    "COMMERCIAL_COURTS_2015": {"2015"},
    "MEDIATION_2023": {"2023"},
    "LSA_1987": {"1987"},
    "SARFAESI_2002": {"2002"},
    "IT_ACT_2000": {"2000"},
    "DPDP_2023": {"2023"},
    "MV_ACT_1988": {"1988"},
    "POCSO_2012": {"2012"},
    "JJ_ACT_2015": {"2015"},
    "SCST_1989": {"1989"},
    "NDPS_1985": {"1985"},
    "PCA_1988": {"1988"},
    "PMLA_2002": {"2002"},
    "RTI_2005": {"2005"},
    "ADVOCATES_1961": {"1961"},
    "CONTEMPT_1971": {"1971"},
    "GENERAL_CLAUSES_1897": {"1897"},
    "CGST_2017": {"2017"},
    "APGST_2017": {"2017"},
    "POSH_2013": {"2013"},
    "LARR_2013": {"2013"},
    "RERA_2016": {"2016"},
    "BENAMI_1988": {"1988"},
    "UAPA_1967": {"1967"},
    "ARMS_1959": {"1959"},
    "NGT_2010": {"2010"},
    "EPA_1986": {"1986"},
    "WAGES_CODE_2019": {"2019"},
    "IR_CODE_2020": {"2020"},
    "SS_CODE_2020": {"2020"},
    "OSH_CODE_2020": {"2020"},
    "ID_ACT_1947": {"1947"},
    "MIN_WAGES_1948": {"1948"},
    "GRATUITY_1972": {"1972"},
    "PARTNERSHIP_1932": {"1932"},
    "SALE_OF_GOODS_1930": {"1930"},
    "EASEMENTS_1882": {"1882"},
    "INDIAN_SUCCESSION_1925": {"1925"},
    "TRUSTS_1882": {"1882"},
    "AP_COURT_FEES_1956": {"1956"},
    "AP_ROR_1971": {"1971"},
    "AP_CIVIL_COURTS_1972": {"1972"},
    "SCI_RULES_2013": {"2013"},
    "SCI_RULES_1966": {"1966"},
    "COURT_FEES_1870": {"1870"},
    "SUITS_VALUATION_1887": {"1887"},
}

# Curated Indian legal concept -> canonical provision(s) & query-expansion hints
# Each entry: (regex_triggers, new_law_provisions, old_law_provisions, expansion_terms)
# Provisions are tuples of (act_alias, section_or_article_number)
LEGAL_CONCEPT_CROSSWALK: list[tuple[str, list[tuple[str, str]], list[tuple[str, str]], list[str]]] = [
    (
        r"\b(?:plaint\s+rejected|rejection\s+of\s+plaint|reject\s+(?:a|the)\s+plaint|no\s+cause\s+of\s+action|barred\s+by\s+law|order\s*(?:7|vii)\s*rule\s*11)\b",
        [("CPC_1908", "11")],
        [("CPC_1908", "11")],
        ["rejection of plaint", "cause of action", "barred by any law", "ORDER VII"],
    ),
    (
        r"\b(?:murder|homicide\s+amounting\s+to\s+murder|punishment\s+for\s+murder)\b",
        [("BNS_2023", "103"), ("BNS_2023", "101")],
        [("IPC_1860", "302"), ("IPC_1860", "300")],
        ["murder", "punishment for murder", "death", "imprisonment for life"],
    ),
    (
        r"\b(?:anticipatory\s+bail|pre[- ]?arrest\s+bail)\b",
        [("BNSS_2023", "482")],
        [("CRPC_1973", "438")],
        ["direction for grant of bail", "apprehending arrest"],
    ),
    (
        r"\b(?:electronic\s+(?:record|evidence|message)|digital\s+evidence|65b\s+certificate|whatsapp|call\s+recording|phone\s+recording|audio\s+recording|video\s+recording|screenshot|sms\s+as\s+proof|email\s+as\s+proof|recording\s+someone)\b",
        [("BSA_2023", "63")],
        [("IEA_1872", "65B")],
        ["admissibility of electronic records", "electronic record", "certificate"],
    ),
    (
        r"\b(?:cheque\s+bounce|dishonou?r\s+of\s+cheque|bounced\s+cheque)\b",
        [("NI_ACT_1881", "138")],
        [("NI_ACT_1881", "138")],
        ["dishonour of cheque", "insufficiency of funds"],
    ),
    (
        r"\b(?:repeal\s+and\s+savings|pending\s+trial.*july\s+2024|savings\s+clause)\b",
        [("BNSS_2023", "531"), ("BNS_2023", "358")],
        [("CRPC_1973", "484")],
        ["repeal and savings", "pending"],
    ),
    (
        r"\b(?:condonation\s+of\s+delay|sufficient\s+cause.*limitation|extension\s+of\s+prescribed\s+period|time\s+limit\s+(?:missed|expired).*appeal|delay\s+in\s+filing\s+(?:an\s+)?appeal)\b",
        [("LIMITATION_1963", "5")],
        [("LIMITATION_1963", "5")],
        ["extension of prescribed period", "sufficient cause", "limitation"],
    ),
    (
        r"\b(?:copies\s+of\s+government\s+(?:office\s+)?records|request\s+for\s+obtaining\s+information|public\s+information\s+officer|thirty\s+days.*information|right\s+to\s+information)\b",
        [("RTI_2005", "6"), ("RTI_2005", "7")],
        [("RTI_2005", "6"), ("RTI_2005", "7")],
        ["request for obtaining information", "public information officer", "thirty days"],
    ),
    (
        r"\b(?:settle\s+(?:a\s+|business\s+)?dispute\s+(?:privately\s+)?outside\s+court|neutral\s+(?:person|third\s+party)|arbitration\s+agreement|refer\s+to\s+arbitration)\b",
        [("ARBITRATION_1996", "7"), ("CPC_1908", "89")],
        [("ARBITRATION_1996", "7"), ("CPC_1908", "89")],
        ["arbitration agreement", "settlement of disputes outside the court"],
    ),
    (
        r"\b(?:temporary\s+injunction|ad[- ]?interim\s+injunction|order\s*(?:39|xxxix))\b",
        [("CPC_1908", "1"), ("CPC_1908", "2")],
        [("CPC_1908", "1"), ("CPC_1908", "2")],
        ["temporary injunctions", "ORDER XXXIX"],
    ),
    (
        r"\b(?:cruelty\s+by\s+husband|498a|dowry\s+harassment)\b",
        [("BNS_2023", "85")],
        [("IPC_1860", "498A")],
        ["husband or relative of husband", "cruelty"],
    ),
    (
        r"\b(?:cheating\s+and\s+dishonestly|ipc\s*420|bns\s*318)\b",
        [("BNS_2023", "318")],
        [("IPC_1860", "420")],
        ["cheating", "dishonestly inducing delivery of property"],
    ),
]

COMPILED_CONCEPT_CROSSWALK = [
    (re.compile(pat, re.IGNORECASE), new_p, old_p, terms)
    for pat, new_p, old_p, terms in LEGAL_CONCEPT_CROSSWALK
]

# Curated statutory cross-reference clusters (P2): ensure multi-statute doctrines
# assemble all pillar sections instead of crowding out secondary Acts with chunks from one PDF.
STATUTORY_CROSSREF_CLUSTERS: list[dict[str, object]] = [
    {
        "name": "agreement_to_sell_and_specific_performance",
        "trigger": re.compile(
            r"\b(?:agreement\s+to\s+sell|agreement\s+of\s+sale|contract\s+for\s+sale|part\s+performance|specific\s+performance)\b",
            re.IGNORECASE,
        ),
        "provisions": [
            ("TPA_1882", "54"),
            ("TPA_1882", "53A"),
            ("TPA_1882", "3"),
            ("REGISTRATION_1908", "17"),
            ("REGISTRATION_1908", "49"),
            ("SRA_1963", "16"),
            ("SRA_1963", "19"),
        ],
        "pillar_acts": ["TPA_1882", "REGISTRATION_1908", "SRA_1963"],
    },
    {
        "name": "electronic_evidence_admissibility",
        "trigger": re.compile(
            r"\b(?:electronic\s+(?:record|evidence)|digital\s+evidence|65b\s+certificate|whatsapp|call\s+recording|audio\s+recording|video\s+recording)\b",
            re.IGNORECASE,
        ),
        "provisions": [("BSA_2023", "63"), ("IEA_1872", "65B")],
        "pillar_acts": ["BSA_2023", "IEA_1872"],
    },
    {
        "name": "cheque_dishonour_bundle",
        "trigger": re.compile(r"\b(?:cheque\s+bounce|dishonou?r\s+of\s+cheque|section\s+138\b.*\bni)\b", re.IGNORECASE),
        "provisions": [("NI_ACT_1881", "138"), ("NI_ACT_1881", "139"), ("NI_ACT_1881", "142")],
        "pillar_acts": ["NI_ACT_1881"],
    },
    {
        "name": "rejection_of_plaint_and_limitation",
        "trigger": re.compile(r"\b(?:rejection\s+of\s+plaint|plaint\s+rejected|order\s*(?:7|vii)\s*rule\s*11)\b", re.IGNORECASE),
        "provisions": [("CPC_1908", "11"), ("LIMITATION_1963", "3")],
        "pillar_acts": ["CPC_1908", "LIMITATION_1963"],
    },
    {
        "name": "criminal_transition_savings",
        "trigger": re.compile(r"\b(?:repeal\s+and\s+savings|pending\s+trial.*july\s+2024|transition.*(?:bns|bnss|bsa|ipc|crpc))\b", re.IGNORECASE),
        "provisions": [("BNSS_2023", "531"), ("BNS_2023", "358")],
        "pillar_acts": ["BNSS_2023", "BNS_2023"],
    },
]


def match_crossref_clusters(query: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Return complementary (act_alias, section) provisions and pillar Acts for a query."""
    provs: list[tuple[str, str]] = []
    pillars: list[str] = []
    seen_p: set[tuple[str, str]] = set()
    seen_a: set[str] = set()
    for cl in STATUTORY_CROSSREF_CLUSTERS:
        trig = cl["trigger"]  # type: ignore[assignment]
        if not trig.search(query or ""):  # type: ignore[attr-defined]
            continue
        for pair in cl["provisions"]:  # type: ignore[attr-defined]
            if pair not in seen_p:
                seen_p.add(pair)
                provs.append(pair)
        for act_a in cl["pillar_acts"]:  # type: ignore[attr-defined]
            if act_a not in seen_a:
                seen_a.add(act_a)
                pillars.append(act_a)
    return provs, pillars


# Detect capitalized "<Proper Name> ... Act [YYYY]" phrases for unknown/fictional-Act abstention
NAMED_ACT_YEAR_RE = re.compile(
    r"\b([A-Z][A-Za-z]+(?:\s+(?:(?:and|of|the|for|to|in|on)\s+)?[A-Z][A-Za-z]+){0,6}\s+(?:Act|Code|Sanhita|Adhiniyam|Regulations|Rules|Statute))(?:\s*,?\s*((?:18|19|20)\d{2}))?\b"
)


def extract_named_act_mentions(query: str) -> list[tuple[str, str]]:
    """Return list of (act_phrase, year_str_or_empty) explicitly capitalized in the query."""
    if not query:
        return []
    out: list[tuple[str, str]] = []
    for m in NAMED_ACT_YEAR_RE.finditer(query):
        phrase = m.group(1).strip()
        year = (m.group(2) or "").strip()
        # Strip leading question/preposition words mistakenly capitalized at start of sentence
        phrase = re.sub(r"^(?:Under|The|Per|From|Compare|Between|According\s+to|What|Which|In|Of|For)\s+", "", phrase, flags=re.IGNORECASE).strip()
        if phrase:
            out.append((phrase, year))
    return out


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
