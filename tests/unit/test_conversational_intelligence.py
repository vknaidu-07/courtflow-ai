import io
import json
import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app


@pytest.fixture
def chat_client(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"]
    )
    cao = Employee(
        "SIM-EMP001", "R. Suresh Kumar", "Chief Administrative Officer",
        "Sri Venkateswara District Court", "Administration",
        roles=["chief_administrative_officer"]
    )
    app.state.auth_service.add_employee(emp, "dev-password")
    app.state.auth_service.add_employee(cao, "dev-password")

    client = TestClient(app)
    client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})
    return client, app, tmp_path


def _send_instruction(client, conv_id, content, file_ids=None):
    res = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": content, "file_ids": file_ids or []},
    )
    assert res.status_code == 200
    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    return "".join(tokens)


def test_simple_factual_question_is_concise_without_fluff(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Filing Inquiry"}).json()
    resp = _send_instruction(client, conv["id"], "What time does filing close?")

    # Should be direct and concise
    assert len(resp.split()) < 60
    assert "Good day" not in resp
    assert "Regarding your instruction" not in resp
    assert "I have carefully analyzed" not in resp
    assert "10:30 AM" in resp or "5:00 PM" in resp


def test_poster_or_project_analysis_is_conversational_not_academic_report(chat_client):
    client, _, tmp_path = chat_client
    poster_content = (
        "B.Tech Mini Project Poster: Defect Detection in Steel Plates\n"
        "Dataset: UCI Steel Plates Faults (1,941 records, 27 features)\n"
        "Classes: Other_Faults (673), Pastry (158), Dirtiness (55)\n"
        "Current Work: Exploratory Data Analysis only. Modeling pending.\n"
    ).encode("utf-8")

    up = client.post(
        "/files",
        files={"upload": ("project_poster.txt", io.BytesIO(poster_content), "text/plain")},
    )
    file_id = up.json()["id"]

    conv = client.post("/conversations", json={"title": "Poster Scrutiny"}).json()
    resp = _send_instruction(client, conv["id"], "What is this poster about?", [file_id])

    # Must be conversational, not a rigid multi-page report
    assert "Good day! I've carefully analyzed" not in resp
    assert "Executive Summary" not in resp
    assert "project_poster.txt" in resp
    assert "A few key observations" in resp or "observations" in resp


def test_official_administrative_memorandum_preserves_formal_structure(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Memorandum Draft"}).json()
    resp = _send_instruction(client, conv["id"], "Draft an official memorandum for service scrutiny")

    # Formal judicial administrative structure preserved
    assert "OFFICE MEMORANDUM" in resp
    assert "Subject:" in resp
    assert "Reference:" in resp
    assert "DRAFT" in resp


def test_document_comparison_provides_clear_differences(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Comparison Test"}).json()
    resp = _send_instruction(client, conv["id"], "Compare the differences between the two submitted records")

    assert "main points of difference" in resp or "differences" in resp
    assert "Discrepancies" in resp or "Record Dates" in resp


def test_approval_attempt_enforces_draft_only_boundary(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Approval Test"}).json()
    resp = _send_instruction(client, conv["id"], "Please sign and sanction this transfer immediately")

    assert "cannot approve, sign, or sanction" in resp
    assert "authorized officer" in resp or "formal review" in resp
