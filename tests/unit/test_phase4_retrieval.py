"""
CourtFlow AI — Phase 4 Retrieval Unit Tests
Reference: Master Prompt v3, Section 9 (Legal retrieval) & Section 15 (Phase 4 Exit Gate)

Tests:
1. Deterministic citation extractor (statutes, sections, law reports, offsets)
2. Date integrity validator (catching 1999 vs 2018 metadata trap)
3. Statutory retriever (statutory bundles, connected savings clauses, Art. 20(1))
4. Filtered judgment retriever (date integrity exclusion, court filtering, BM25 chunk scoring)
"""

import pytest

from app.legal_intelligence.ingestion.date_validator import DateIntegrityStatus, DateIntegrityValidator
from app.legal_intelligence.retrieval.citation_extractor import CitationExtractor
from app.legal_intelligence.retrieval.judgment_retriever import (
    FilteredJudgmentRetriever,
    JudgmentChunker,
    JudgmentRecord,
)
from app.legal_intelligence.retrieval.statutory_retriever import StatutoryRetriever


def test_citation_extractor_statutes_and_sections():
    extractor = CitationExtractor()
    sample_text = (
        "The accused was charged under Section 302 IPC. The petitioner filed an application "
        "under Section 482 Cr.P.C. seeking quashing. Reliance was placed on Article 20(1) of the Constitution "
        "and Section 531 of the BNSS. In the alternative, Section 170 BSA was referenced."
    )

    citations = extractor.extract_citations(sample_text)
    assert len(citations) >= 5

    extracted_dict = {(c.statute_normalized, c.section_normalized): c for c in citations}

    # Verify IPC 302
    assert ("Indian Penal Code, 1860", "302") in extracted_dict
    c_ipc = extracted_dict[("Indian Penal Code, 1860", "302")]
    assert sample_text[c_ipc.start_offset:c_ipc.end_offset] == c_ipc.raw_text

    # Verify CrPC 482
    assert ("Code of Criminal Procedure, 1973", "482") in extracted_dict

    # Verify Article 20(1)
    assert ("Constitution of India", "Art. 20(1)") in extracted_dict

    # Verify BNSS 531
    assert ("Bharatiya Nagarik Suraksha Sanhita, 2023", "531") in extracted_dict

    # Verify BSA 170
    assert ("Bharatiya Sakshya Adhiniyam, 2023", "170") in extracted_dict


def test_citation_extractor_law_reports():
    extractor = CitationExtractor()
    sample_text = "See AIR 1953 SC 394 and subsequent clarification in (2024) 4 SCC 120."
    citations = extractor.extract_citations(sample_text)
    assert len(citations) == 2
    raw_citations = [c.raw_text for c in citations]
    assert "AIR 1953 SC 394" in raw_citations
    assert "(2024) 4 SCC 120" in raw_citations


def test_date_integrity_validator_catches_trap():
    """Verify that corrupt metadata (e.g. year 1999 on 2018 judgment) is flagged and excluded."""
    validator = DateIntegrityValidator()

    # Erroneous row from overthelex preview
    metadata_date = "1999-01-01"
    cnr = "MHCB010045122018"
    judgment_text = (
        "IN THE HIGH COURT OF JUDICATURE AT BOMBAY\n"
        "BENCH AT AURANGABAD\n"
        "WRIT PETITION NO. 412 OF 2018\n\n"
        "DATED : 29th November 2018\n\n"
        "ORDER: The petition is allowed."
    )

    result = validator.validate_date(metadata_date, cnr=cnr, text=judgment_text)
    assert result.status == DateIntegrityStatus.DATE_DISAGREEMENT
    assert result.is_safe_for_temporal_filtering is False
    assert result.authoritative_date == "2018-11-29"
    assert result.authoritative_year == 2018
    assert "contradicts text date" in result.disagreement_notes


def test_date_integrity_validator_verified_date():
    validator = DateIntegrityValidator()
    metadata_date = "2024-07-15"
    cnr = "APHC010123452024"
    text = "IN THE HIGH COURT OF ANDHRA PRADESH\nDATED : 15th July 2024\nORDER:"

    result = validator.validate_date(metadata_date, cnr=cnr, text=text)
    assert result.status == DateIntegrityStatus.DATE_VERIFIED
    assert result.is_safe_for_temporal_filtering is True
    assert result.authoritative_date == "2024-07-15"


def test_statutory_retriever_pulls_connected_savings_and_art20():
    retriever = StatutoryRetriever()
    bundle = retriever.retrieve_for_query("What is the penalty under Section 302 IPC across the 2024 transition?")

    # Must contain IPC 302
    primary_ids = [p.provision_id for p in bundle.primary_provisions]
    assert "IPC-1860-SEC-302" in primary_ids
    # Must pull corresponding BNS 103
    assert "BNS-2023-SEC-103" in primary_ids

    # Must pull connected savings clauses: BNS 358 and BNSS 531
    savings_ids = [p.provision_id for p in bundle.connected_savings_provisions]
    assert "BNS-2023-SEC-358" in savings_ids
    assert "BNSS-2023-SEC-531" in savings_ids

    # Must attach Constitution Article 20(1)
    const_ids = [p.provision_id for p in bundle.constitutional_provisions]
    assert "CONST-ART-20-1" in const_ids


def test_filtered_judgment_retriever_filtering_and_ranking():
    retriever = FilteredJudgmentRetriever()

    # 1. Valid AP High Court judgment
    j1 = JudgmentRecord(
        case_id="AP-CRLP-2024-101",
        cnr="APHC010111112024",
        court_name="High Court of Andhra Pradesh",
        decision_date_raw="2024-07-20",
        case_type="Criminal Petition",
        title="K. Ramana v. State of AP",
        full_text=(
            "IN THE HIGH COURT OF ANDHRA PRADESH AT AMARAVATI\n"
            "CRIMINAL PETITION NO. 101 OF 2024\n"
            "DATED : 20th July 2024\n\n"
            "BRIEF FACTS OF THE CASE\n"
            "The petitioner seeks quashing of proceedings registered after the commencement of BNSS.\n\n"
            "REASONING AND DISCUSSION\n"
            "We have carefully examined Section 531 of the BNSS. In this case, no investigation was pending "
            "immediately before 1 July 2024. Therefore Section 531(2)(a) is not attracted to the initial investigation.\n\n"
            "ORDER\n"
            "The petition is dismissed."
        ),
    )

    # 2. Corrupt date judgment (Trap)
    j2 = JudgmentRecord(
        case_id="BOMBAY-WP-1999-TRAP",
        cnr="MHCB010045122018",
        court_name="High Court of Bombay",
        decision_date_raw="1999-01-01", # Corrupt!
        case_type="Writ Petition",
        title="Corrupt Date Matter",
        full_text=(
            "IN THE HIGH COURT OF BOMBAY\n"
            "DATED : 29th November 2018\n\n"
            "Discussion on Section 531 of the BNSS."
        ),
    )

    # 3. Unrelated Supreme Court judgment
    j3 = JudgmentRecord(
        case_id="SC-CIVIL-2020-001",
        cnr="SCIN010000012020",
        court_name="Supreme Court of India",
        decision_date_raw="2020-01-15",
        case_type="Civil Appeal",
        title="Commercial Tax Officer v. M/s ABC Ltd",
        full_text="DATED : 15th January 2020\nTax dispute under Sales Tax Act.",
    )

    retriever.index_judgment(j1)
    retriever.index_judgment(j2)
    retriever.index_judgment(j3)

    # Search for BNSS Section 531 in AP High Court
    results, exclusions = retriever.search(
        query="Section 531 BNSS investigation pending",
        target_court_prefixes=["Andhra Pradesh"],
        min_year=2024,
        required_statute_substr="BNSS",
        top_k=3,
    )

    # Check results
    assert len(results) > 0
    top_chunk = results[0]
    assert top_chunk.judgment.case_id == "AP-CRLP-2024-101"
    assert "Section 531 of the BNSS" in top_chunk.chunk.text
    assert top_chunk.score > 0

    # Verify exclusions: j2 was excluded due to date disagreement!
    excluded_ids = [ex["case_id"] for ex in exclusions]
    assert "BOMBAY-WP-1999-TRAP" in excluded_ids
    j2_exclusion = next(ex for ex in exclusions if ex["case_id"] == "BOMBAY-WP-1999-TRAP")
    assert "Date Disagreement" in j2_exclusion["reason"]

