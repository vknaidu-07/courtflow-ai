import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app
from app.providers.mock import MockProvider


@pytest.fixture
def test_setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp_est = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"]
    )
    emp_acc = Employee(
        "SIM-EMP006", "S. Madhavi", "Superintendent",
        "Sri Venkateswara District Court", "Accounts",
        roles=["superintendent"]
    )
    app.state.auth_service.add_employee(emp_est, "dev-password")
    app.state.auth_service.add_employee(emp_acc, "dev-password")

    return TestClient(app), app, tmp_path


def _login(client, emp_id):
    client.post("/auth/login", json={"employee_id": emp_id, "password": "dev-password"})


def test_v02_greeting_produces_natural_response(test_setup):
    client, app, _ = test_setup
    _login(client, "SIM-EMP005")

    conv = client.post("/conversations", json={"title": "Greeting Test"}).json()
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Hello! Good morning.", "file_ids": []},
    )
    assert res.status_code == 200

    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    response_text = "".join(tokens)
    assert "Hello" in response_text
    assert "CourtFlow AI" in response_text
    assert "I received your instruction:" not in response_text


def test_v02_document_attachment_and_summarization(test_setup):
    client, app, tmp_path = test_setup
    _login(client, "SIM-EMP005")

    # Upload a synthetic resume document
    resume_content = (
        "CANDIDATE PROFILE: S. Ramesh Kumar\n"
        "Position: Stenographer / Record Assistant\n"
        "Experience: 4 years in Civil Court Nazarath & Establishment\n"
        "Key Skills: Shorthand 120 wpm, Judicial Record Maintenance\n"
    ).encode("utf-8")

    upload_res = client.post(
        "/files",
        files={"upload": ("resume_ramesh.txt", io.BytesIO(resume_content), "text/plain")},
    )
    assert upload_res.status_code == 200
    file_id = upload_res.json()["id"]

    # Send instruction to summarize attached resume
    conv = client.post("/conversations", json={"title": "Scrutiny Test"}).json()
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Summarize this resume.", "file_ids": [file_id]},
    )
    assert res.status_code == 200

    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    response_text = "".join(tokens)
    assert "Summary of resume_ramesh.txt" in response_text or "Analysis" in response_text
    assert "I received your instruction:" not in response_text


def test_v02_cross_section_attachment_is_denied_and_audited(test_setup):
    client, app, _ = test_setup

    # Accounts employee logs in
    _login(client, "SIM-EMP006")

    # Seed an Establishment-only file owned by SIM-EMP005
    app.state.file_service.files.append({
        "id": "restricted-est-file",
        "owner_id": "SIM-EMP005",
        "filename": "confidential_transfer.txt",
        "storage_name": "confidential_transfer.txt",
        "size": 50,
        "sha256": "0" * 64,
        "content_type": "text/plain",
        "section": "Establishment",
        "classification": "RESTRICTED",
        "synthetic": True,
        "extracted_text": "Establishment Confidential Transfer Proposal",
    })

    conv = client.post("/conversations", json={"title": "Cross-Section Test"}).json()

    # Accounts employee tries to attach Establishment restricted file
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Please review this transfer file.", "file_ids": ["restricted-est-file"]},
    )
    # Denied attachments now reject the request before any model invocation.
    assert res.status_code == 403

    # Verify audit event recorded for denied attachment
    denied_events = [
        e for e in app.state.audit_service.events
        if e.get("event_type") == "file_attachment_denied"
        and e.get("employee_id") == "SIM-EMP006"
        and e.get("decision") == "deny"
    ]
    assert len(denied_events) >= 1

