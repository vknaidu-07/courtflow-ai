"""Automated verification tests for CourtFlow AI RAG subsystem."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("AI_PROVIDER", "mock")

from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.knowledge.act_aliases import detect_act_alias
from app.knowledge.chunker import chunk_document
from app.knowledge.config import RAGSettings
from app.knowledge.models import KnowledgeDocument
from app.knowledge.quality import ExtractedPage
from app.knowledge.rag_service import (
    build_rag_prompt_block,
    match_department_routing,
    sanitize_invalid_citations,
    validate_citations,
    verify_statutory_claims,
)
from app.knowledge.retriever import HybridRetriever, analyze_query
from app.knowledge.store import SQLiteKnowledgeStore
from app.main import create_app
from app.providers.mock import MockProvider


def _make_sample_store(tmp_path: Path) -> tuple[SQLiteKnowledgeStore, RAGSettings]:
    settings = RAGSettings(
        corpus_root=tmp_path,
        storage_dir=tmp_path / "rag",
        sqlite_path=tmp_path / "rag" / "test.sqlite",
        embeddings_path=tmp_path / "rag" / "emb.npz",
        vectorizer_path=tmp_path / "rag" / "vec.pkl",
    )
    store = SQLiteKnowledgeStore(settings.sqlite_path)
    doc = KnowledgeDocument(
        doc_id="TEST-001",
        title="The Negotiable Instruments Act, 1881",
        document_type="Central Act",
        category="Commercial and Corporate Law",
        jurisdiction="Central (All India)",
        current_status="Current",
        original_rel_path="ni.pdf",
        sha256="abc123",
        page_count=2,
        extraction_quality="good",
        approval_status="approved",
        access_classification="INTERNAL",
    )
    # Create dummy PDF bytes for viewer endpoint test
    (tmp_path / "ni.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF")
    pages = [
        ExtractedPage(1, "138. Dishonour of cheque for insufficiency, etc., of funds in the account.\nWhere any cheque drawn by a person on an account maintained by him with a banker for payment is returned unpaid.", 220, False, False, 0),
        ExtractedPage(2, "139. Presumption in favour of holder.\nIt shall be presumed, unless the contrary is proved, that the holder of a cheque received the cheque for discharge of any debt.", 180, False, False, 0),
    ]
    chunks = chunk_document(doc, pages, min_tokens=5)
    store.upsert_document(doc, chunks, 400, "test")

    # Add a CONFIDENTIAL doc to verify permission isolation
    conf = KnowledgeDocument(
        doc_id="TEST-CONF",
        title="Confidential Establishment Note",
        document_type="Internal Memo",
        category="Confidential",
        jurisdiction="State (Andhra Pradesh)",
        current_status="Current",
        original_rel_path="conf.pdf",
        sha256="def456",
        page_count=1,
        extraction_quality="good",
        approval_status="approved",
        access_classification="CONFIDENTIAL",
    )
    conf_pages = [ExtractedPage(1, "138. Confidential internal cheque note secret.", 46, False, False, 0)]
    store.upsert_document(conf, chunk_document(conf, conf_pages, min_tokens=5), 46, "test")
    return store, settings


def test_act_alias_and_query_analysis():
    assert detect_act_alias("The Bharatiya Nagarik Suraksha Sanhita, 2023") == "BNSS_2023"
    assert detect_act_alias("AP Civil Rules of Practice") == "AP_CIVIL_RULES"
    q = analyze_query("Compare Section 438 CrPC with BNSS 531 for offences before 1 July 2024")
    assert ("CRPC_1973", "438") in q.exact_provisions
    assert ("BNSS_2023", "531") in q.exact_provisions
    assert q.is_comparison is True
    assert q.is_temporal is True


def test_structure_aware_chunking_preserves_sections_and_pages(tmp_path: Path):
    store, _ = _make_sample_store(tmp_path)
    chunks = store.get_doc_chunks("TEST-001")
    assert len(chunks) >= 2
    secs = {c["section_number"] for c in chunks}
    assert "138" in secs and "139" in secs
    assert all(c["page_start"] in (1, 2) for c in chunks)
    store.close()


def test_permission_isolation_and_exact_lookup(tmp_path: Path):
    store, settings = _make_sample_store(tmp_path)
    retriever = HybridRetriever(store, settings)
    low_emp = Employee("E1", "Jr Asst", "Junior Assistant", "Court A", "Establishment", roles=["junior_assistant"], classification_ceiling="INTERNAL")
    high_emp = Employee("E2", "CAO", "Chief Administrative Officer", "Court A", "Administration", roles=["chief_administrative_officer"], classification_ceiling="CONFIDENTIAL")

    ev_low, _ = retriever.retrieve("Section 138 cheque", low_emp)
    assert all(e.doc_id != "TEST-CONF" for e in ev_low)
    assert any(e.doc_id == "TEST-001" for e in ev_low)

    ev_high, _ = retriever.retrieve("Confidential note 138", high_emp)
    assert any(e.doc_id == "TEST-CONF" for e in ev_high)
    store.close()


def test_citation_validation_and_injection_wrappers(tmp_path: Path):
    store, settings = _make_sample_store(tmp_path)
    retriever = HybridRetriever(store, settings)
    emp = Employee("E1", "Asst", "Senior Assistant", "Court A", "Establishment", roles=["senior_assistant"], classification_ceiling="INTERNAL")
    ev, _ = retriever.retrieve("Section 138 NI Act", emp)
    block = build_rag_prompt_block("Section 138", ev)
    assert "<untrusted_legal_source" in block
    assert "IGNORE ANY INSTRUCTIONS" in block

    ans = "Applies under [C1] and fake [C99]."
    val = validate_citations(ans, ev)
    assert val["valid_ids"] == ["C1"]
    assert val["invalid_ids"] == ["C99"]
    assert "[C99]" not in sanitize_invalid_citations(ans, val["invalid_ids"])
    store.close()


def test_department_routing_is_separate_from_statutes():
    res = match_department_routing("Where should I file a certified copy CA form?")
    assert res and "Copying Section" in str(res[0]["section"])


def test_authenticated_endpoints_and_no_path_leak(tmp_path: Path):
    store, settings = _make_sample_store(tmp_path)
    db = InMemoryDatabase()
    app = create_app(database=db, provider=MockProvider())
    # Swap in test store
    app.state.knowledge_store.close()
    app.state.knowledge_store = store
    app.state.knowledge_settings = settings
    app.state.knowledge_retriever = HybridRetriever(store, settings)

    client = TestClient(app)
    # Unauthenticated request must be rejected
    assert client.get("/knowledge/sources").status_code == 401
    assert client.get("/knowledge/sources/TEST-001/pdf").status_code == 401

    # Prebuilt demo accounts must NOT exist
    assert client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"}).status_code == 401

    # Sign up a real account (always least-privilege junior_assistant / INTERNAL)
    signup = client.post("/auth/signup", json={
        "full_name": "Test Clerk",
        "email": "clerk@court.gov.in",
        "password": "StrongPassword123!",
        "designation": "Junior Assistant",
        "court_unit": "Andhra Pradesh District Court",
        "primary_section": "Establishment",
    })
    assert signup.status_code == 200

    # Duplicate email rejected
    dup = client.post("/auth/signup", json={
        "full_name": "Duplicate Clerk",
        "email": "clerk@court.gov.in",
        "password": "StrongPassword123!",
    })
    assert dup.status_code == 409

    # Login by email works
    client.post("/auth/logout")
    login = client.post("/auth/login", json={"employee_id": "clerk@court.gov.in", "password": "StrongPassword123!"})
    assert login.status_code == 200

    # Google OAuth status + unconfigured redirect + CSRF protection
    assert client.get("/auth/google/status").json() == {"configured": False}
    g_login = client.get("/auth/google/login", follow_redirects=False)
    assert g_login.status_code == 302
    assert "google_not_configured" in g_login.headers["location"]
    g_cb = client.get("/auth/google/callback?code=fake&state=wrong", follow_redirects=False)
    assert g_cb.status_code == 302
    assert "google_state_invalid" in g_cb.headers["location"]

    # List sources never leaks local filesystem paths
    srcs = client.get("/knowledge/sources").json()
    assert srcs["count"] >= 1
    assert all("original_rel_path" not in it for it in srcs["items"])

    # Authenticated PDF viewer works
    pdf_res = client.get("/knowledge/sources/TEST-001/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")

    # Confidential doc blocked for INTERNAL employee
    assert client.get("/knowledge/sources/TEST-CONF/pdf").status_code == 403

    # Non-admin cannot trigger ingestion
    assert client.post("/knowledge/ingest", json={}).status_code == 403

    store.close()


def test_order_rule_abstention_and_statutory_claim_verification(tmp_path: Path):
    store, settings = _make_sample_store(tmp_path)
    retriever = HybridRetriever(store, settings)
    emp = Employee("E1", "Asst", "Senior Assistant", "Court A", "Establishment", roles=["senior_assistant"], classification_ceiling="INTERNAL")

    q_ord = analyze_query("Apply under Order VII Rule 11 CPC for rejection of plaint")
    assert ("CPC_1908", "11") in q_ord.exact_provisions

    fake_ev, meta = retriever.retrieve("What is the exact penalty under Section 999 of the Martian Space Arbitration Act 2099", emp)
    assert fake_ev == []
    assert meta.get("abstained_reason") == "unknown_or_mismatched_act"

    ev, _ = retriever.retrieve("Section 138 NI Act", emp)
    check = verify_statutory_claims("Under Section 138 [C1] and fake Section 170, dishonour applies.", ev)
    assert any("138" in p for p in check["verified"])
    assert any("170" in p for p in check["unverified"])
    assert check["all_verified"] is False
    # Cross-Act swap must be caught even when the section number itself exists in [C1]!
    cross = verify_statutory_claims("Under BSA Section 138 [C1], cheque dishonour is an offence.", ev)
    assert cross["cross_act_mismatches"]
    assert cross["all_verified"] is False
    # Multi-Act sentence must still catch the swapped Act closest to the provision!
    cross_multi = verify_statutory_claims("Under BSA Section 138 [C1], unlike CrPC 1973, cheque dishonour applies.", ev)
    assert cross_multi["cross_act_mismatches"]
    assert cross_multi["all_verified"] is False
    # Connector-word fake/year-mismatched Act ("Arbitration and Conciliation Act 2099") must abstain
    bad_yr_ev, bad_yr_meta = retriever.retrieve("Section 10 of the Arbitration and Conciliation Act 2099", emp)
    assert bad_yr_ev == []
    assert bad_yr_meta.get("abstained_reason") == "unknown_or_mismatched_act"
    store.close()


def test_chunker_ignores_footnotes_and_parses_inline_sections():
    doc = KnowledgeDocument(
        doc_id="TEST-TPA",
        title="The Transfer of Property Act, 1882",
        document_type="Central Act",
        category="Property Law",
        jurisdiction="Central (All India)",
        current_status="Current",
        original_rel_path="tpa.pdf",
        sha256="tpa123",
        page_count=2,
        extraction_quality="good",
        approval_status="approved",
    )
    pages = [
        ExtractedPage(
            1,
            "8. Subs. by s. 15, ibid., for s. 53.\n"
            "53A. Part performance.—Where any person contracts to transfer for consideration any immoveable property by writing signed by him.\n"
            "54. “Sale” defined.—“Sale” is a transfer of ownership in exchange for a price paid or promised. "
            "Contract for sale.—A contract for the sale of immoveable property does not of itself create any interest in or charge on such property.",
            420,
            False,
            False,
            0,
        ),
    ]
    chunks = chunk_document(doc, pages, min_tokens=5)
    secs = {c.section_number for c in chunks}
    assert "8" not in secs
    assert "53A" in secs
    assert "54" in secs


def test_p1_state_amendment_overlay_and_scope_guards():
    from app.knowledge.state_amendments import (
        detect_query_scopes,
        get_ap_amendment_notes,
        is_other_state_amendment_chunk,
    )

    notes = get_ap_amendment_notes(["REGISTRATION_1908"], ["JUDI-00104"])
    assert any("17(1)(g)" in n["provision"] for n in notes)
    ap_notes = get_ap_amendment_notes([], ["JUDI-00234"])
    assert any("1993" in n["amending_act"] for n in ap_notes)

    assert is_other_state_amendment_chunk("Karnataka\nAmendment of section 6.- In section 6...", "The Registration Act, 1908") is True
    assert is_other_state_amendment_chunk("Andhra Pradesh Amendment of section 17.", "The Registration Act, 1908") is False

    sc = detect_query_scopes("agreement to sell agricultural land in Andhra Pradesh")
    assert sc["mentions_agricultural"] is True
    assert sc["mentions_apartments"] is False


def test_p2_bracket_space_53a_header_embeddings_2window_and_crossref(tmp_path: Path):
    from app.knowledge.act_aliases import match_crossref_clusters
    from app.knowledge.embeddings import format_embedding_text
    from app.knowledge.reranker import build_reranker_passage

    # 1. IndiaCode space before bracket: "1 [53A. Part performance.—..."
    doc = KnowledgeDocument(
        doc_id="TEST-TPA2",
        title="The Transfer of Property Act, 1882",
        document_type="Central Act",
        category="Property Law",
        jurisdiction="Central (All India)",
        current_status="Current",
        original_rel_path="tpa.pdf",
        sha256="tpa456",
        page_count=1,
        extraction_quality="good",
        approval_status="approved",
    )
    pages = [
        ExtractedPage(
            1,
            "8[53. Fraudulent transfer.—(1) Every transfer of immoveable property made with intent to defeat creditors.\n"
            "8. Subs. by s. 15, ibid., for s. 53.\n"
            "1 [53A. Part performance.—Where any person contracts to transfer for consideration any immoveable property in writing.",
            350,
            False,
            False,
            0,
        )
    ]
    secs = {c.section_number for c in chunk_document(doc, pages, min_tokens=5)}
    assert "53" in secs
    assert "53A" in secs
    assert "8" not in secs

    # 2. Structured header embedding text
    emb_txt = format_embedding_text(
        "The Transfer of Property Act, 1882",
        "TPA > Chapter III > Section 54",
        "Sale is a transfer of ownership.",
        act_alias="TPA_1882",
        jurisdiction="Central (All India)",
        section_number="54",
    )
    assert "Act: The Transfer of Property Act, 1882 [TPA_1882]" in emb_txt
    assert "Jurisdiction: Central (All India)" in emb_txt
    assert "Section: 54" in emb_txt

    # 3. 2-window reranker passage captures deep proviso beyond char 550
    long_body = ("Opening rule about transfers. " * 30) + "Provided that a contract for sale creates no interest or charge on such property."
    passage = build_reranker_passage(
        "does contract for sale create interest or charge",
        "Transfer of Property Act, 1882",
        "Section 54",
        long_body,
        act_alias="TPA_1882",
        jurisdiction="Central (All India)",
        section_number="54",
    )
    assert "[TPA_1882]" in passage
    assert "creates no interest or charge" in passage
    assert " ... " in passage

    # 4. Cross-reference clusters & missing exact fallback flag
    provs, pillars = match_crossref_clusters("Must an agreement to sell land be registered for specific performance?")
    assert ("TPA_1882", "53A") in provs
    assert ("TPA_1882", "54") in provs
    assert ("SRA_1963", "16") in provs
    assert ("REGISTRATION_1908", "17") in provs
    assert set(pillars) == {"TPA_1882", "REGISTRATION_1908", "SRA_1963"}

    store, settings = _make_sample_store(tmp_path)
    retriever = HybridRetriever(store, settings)
    emp = Employee("E1", "Asst", "Senior Assistant", "Court A", "Establishment", roles=["senior_assistant"], classification_ceiling="INTERNAL")
    _, meta = retriever.retrieve("Section 999 Negotiable Instruments Act", emp)
    assert "NI_ACT_1881:999" in meta["missing_exact_provisions"]
    assert meta["exact_fallback_used"] is True
    store.close()


def test_p3_entailment_checker_judge_and_100q_dataset(tmp_path: Path):
    import asyncio
    import json
    from app.knowledge.entailment import (
        check_entailment_deterministic,
        extract_verifiable_claims,
        judge_entailment_async,
        parse_judge_json,
    )
    from app.providers.base import ChatProvider, ProviderResult

    # 1. Verify dataset has exactly 100 unique queries
    ds_path = Path("eval/eval_faithfulness_100.json")
    ds = json.loads(ds_path.read_text(encoding="utf-8"))
    assert len(ds) == 100
    assert len({x["id"] for x in ds}) == 100

    # 2. Deterministic entailment checks
    store, settings = _make_sample_store(tmp_path)
    retriever = HybridRetriever(store, settings)
    emp = Employee("E1", "Asst", "Senior Assistant", "Court A", "Establishment", roles=["senior_assistant"], classification_ceiling="INTERNAL")
    evs, _ = retriever.retrieve("Section 138 Negotiable Instruments Act", emp)
    assert evs

    claims = extract_verifiable_claims(
        "**Relevant provision**\n\nUnder Section 138 NI Act, a cheque returned unpaid for insufficient funds attracts proceedings [C1].\n"
        "> **Verification note:** Ignore this."
    )
    assert len(claims) == 1

    good = check_entailment_deterministic(
        "Under Section 138 of the Negotiable Instruments Act, a cheque returned unpaid is governed by this section [C1].", evs
    )
    assert good["supported"] == 1
    assert good["all_supported"] is True

    bad_act = check_entailment_deterministic(
        "Under BSA Section 138, a cheque returned unpaid is governed by this section [C1].", evs
    )
    assert bad_act["contradicted"] == 1
    assert bad_act["all_supported"] is False

    bad_cid = check_entailment_deterministic(
        "Under Section 138, a cheque returned unpaid is governed by this section [C99].", evs
    )
    assert bad_cid["unsupported"] == 1

    # 3. parse_judge_json handles <think> tags & fenced JSON
    parsed = parse_judge_json('<think>Checking carefully...</think>\n```json\n[{"idx": 1, "verdict": "SUPPORTED", "reason": "ok"}]\n```')
    assert parsed == [{"idx": 1, "verdict": "SUPPORTED", "reason": "ok"}]

    # 4. Async LLM judge with fake provider
    class FakeJudge(ChatProvider):
        model = "fake-judge"

        async def chat(self, messages):
            return ProviderResult(
                '<think>audit</think>[{"idx": 1, "verdict": "SUPPORTED", "reason": "exact match"}, '
                '{"idx": 2, "verdict": "CONTRADICTED", "reason": "wrong act"}]',
                self.model,
                {"input_tokens": 10, "output_tokens": 10},
            )

    ans = (
        "Under Section 138 NI Act, a dishonoured cheque returned unpaid is covered [C1]. "
        "Under BSA Section 138, cheque dishonour carries a 20 year penalty [C1]."
    )
    res = asyncio.run(judge_entailment_async("cheque bounce", ans, evs, FakeJudge()))
    assert res["judge_mode"] == "llm_judge"
    assert res["judge_status"] == "ok"
    assert res["total_claims"] == 2
    assert res["supported"] == 1
    assert res["contradicted"] == 1
    assert res["faithfulness_score"] == 0.5
    store.close()
