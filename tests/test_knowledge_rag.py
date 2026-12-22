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
