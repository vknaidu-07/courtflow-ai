"""
CourtFlow AI — Phase 8 Orchestrator Integration & Legal Routing Tests
Reference: Master Prompt v3, Section 15 (Phase 8 Exit Gate: End-to-end test; existing chat unchanged)

Tests:
1. Existing routine chat behavior unchanged (greetings, administrative notes, resume scrutiny)
2. Complex legal research routing (CF-LEGAL-001 scenario)
3. Deterministic injection of verified T0 provisions and Article 20(1)
4. Presence of mandatory visible legal research-aid disclaimer
5. End-to-end verification through LegalVerificationGate
"""

import json
import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.legal_intelligence.reasoning.router import LegalReasoningRouter
from app.legal_intelligence.sources.registry import ClaimStatus
from app.legal_intelligence.verification.quality_gate import LegalVerificationGate, REQUIRED_DISCLAIMER
from app.main import create_app


@pytest.fixture
def client_setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"]
    )
    app.state.auth_service.add_employee(emp, "dev-password")
    client = TestClient(app)
    client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})
    return client, app


def test_routine_chat_behavior_unchanged(client_setup):
    """Exit gate requirement: Existing chat behavior unchanged for routine administrative tasks."""
    client, app = client_setup

    # 1. Greeting
    conv = client.post("/conversations", json={"title": "General Greeting"}).json()
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Good morning! How are you today?", "file_ids": []},
    )
    assert res.status_code == 200
    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    greeting_text = "".join(tokens)
    assert "CourtFlow AI" in greeting_text
    # Routine chat must NOT be polluted with legal research disclaimers
    assert REQUIRED_DISCLAIMER not in greeting_text

    # 2. Administrative office note
    conv2 = client.post("/conversations", json={"title": "Memo Request"}).json()
    res2 = client.post(
        f"/conversations/{conv2['id']}/messages",
        json={"content": "Please draft an office note for establishment review.", "file_ids": []},
    )
    assert res2.status_code == 200
    tokens2 = [
        json.loads(line[6:])["content"]
        for line in res2.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    note_text = "".join(tokens2)
    assert "OFFICE MEMORANDUM" in note_text
    assert REQUIRED_DISCLAIMER not in note_text


def test_legal_query_routing_and_disclaimer(client_setup):
    """Exit gate requirement: Legal queries route through deterministic baseline and enforce disclaimer."""
    client, app = client_setup

    conv = client.post("/conversations", json={"title": "Transition Scrutiny"}).json()
    query = (
        "Alleged offence occurred on 15 June 2024. FIR was registered on 5 July 2024. "
        "Which law applies across IPC/BNS and CrPC/BNSS?"
    )
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": query, "file_ids": []},
    )
    assert res.status_code == 200
    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    legal_response = "".join(tokens)

    # 1. Substantive liability must identify IPC 1860 and Article 20(1)
    assert "Indian Penal Code, 1860" in legal_response
    assert "Article 20(1)" in legal_response
    assert "358(2)" in legal_response

    # 2. Procedural law must identify BNSS 2023 and Section 531(2)(a)
    assert "Bharatiya Nagarik Suraksha Sanhita, 2023" in legal_response
    assert "531(2)(a)" in legal_response

    # 3. Mandatory research-aid disclaimer must be visibly attached
    assert REQUIRED_DISCLAIMER in legal_response

    # 4. End-to-end verification gate
    gate = LegalVerificationGate()
    router = LegalReasoningRouter()
    report, bundle, _ = router.prepare_legal_guidance(query)
    sources = {p.provision_id: p.full_text for p in bundle.all_provisions()}

    verification = gate.verify_response(
        legal_response,
        sources,
        report,
        event_date_iso="2024-06-15",
    )
    assert verification.overall_status == ClaimStatus.VERIFIED
    assert verification.disclaimer_present is True
