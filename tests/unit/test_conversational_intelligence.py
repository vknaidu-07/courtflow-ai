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


# Test A — Simple conversational answer
def test_simple_conversational_answer(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "EDA Question"}).json()
    resp = _send_instruction(client, conv["id"], "Explain what exploratory data analysis means.")

    assert "Exploratory data analysis" in resp or "EDA" in resp
    assert "##" not in resp  # No unnecessary headings
    assert len(resp.split("\n\n")) >= 1


# Test B — Multiple findings
def test_multiple_findings_formatting(chat_client):
    client, _, _ = chat_client
    poster_content = (
        "Dataset: UCI Steel Plates Faults (1,941 records, 27 features)\n"
        "Classes: Other_Faults (673), Pastry (158), Dirtiness (55)\n"
    ).encode("utf-8")
    up = client.post(
        "/files",
        files={"upload": ("steel_plates.txt", io.BytesIO(poster_content), "text/plain")},
    )
    file_id = up.json()["id"]

    conv = client.post("/conversations", json={"title": "Steel Plates"}).json()
    resp = _send_instruction(client, conv["id"], "Explain the major findings of the steel plate faults dataset.", [file_id])

    assert "- " in resp  # Contains bullet points
    assert "class imbalance" in resp or "observations" in resp


# Test C — Long technical explanation
def test_long_technical_explanation_formatting(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Pipeline Expl"}).json()
    resp = _send_instruction(client, conv["id"], "Explain how CourtFlow processes uploaded judicial documents.")

    assert "1. **" in resp or "2. **" in resp  # Formatted ordered steps with bold terms
    assert "\n\n" in resp  # Proper paragraph separation


# Test D — Table generation
def test_table_generation_formatting(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "DB Compare"}).json()
    resp = _send_instruction(client, conv["id"], "Compare MongoDB and PostgreSQL.")

    assert "| Feature |" in resp or "| ---" in resp  # Markdown table syntax
    assert "MongoDB" in resp
    assert "PostgreSQL" in resp


# Test E — Code generation
def test_code_generation_formatting(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Code Request"}).json()
    resp = _send_instruction(client, conv["id"], "Give me a Python example of a FastAPI endpoint.")

    assert "```python" in resp  # Fenced code block
    assert "def " in resp
    assert "```" in resp


# Test F — Plain text compatibility
def test_plain_text_greeting(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Greeting"}).json()
    resp = _send_instruction(client, conv["id"], "Hi, how are you?")

    assert "Hello" in resp
    assert "CourtFlow AI" in resp
    assert "##" not in resp  # Simple greeting should not have headings


# Test G — File upload regression
def test_file_upload_and_scrutiny_workflow(chat_client):
    client, _, _ = chat_client
    doc_content = "District Court Order No. 44/2026: Leave Application Sanctioned for Section Clerks.".encode("utf-8")
    up = client.post(
        "/files/upload",
        files={"file": ("order_44.txt", io.BytesIO(doc_content), "text/plain")},
    )
    assert up.status_code == 200
    file_id = up.json()["id"]

    conv = client.post("/conversations", json={"title": "Order Scrutiny"}).json()
    resp = _send_instruction(client, conv["id"], "What does this order say?", [file_id])
    assert "order_44.txt" in resp
    assert "DRAFT" in resp


# Test H — Security & Policy boundary
def test_approval_policy_boundary(chat_client):
    client, _, _ = chat_client
    conv = client.post("/conversations", json={"title": "Unauthorized Approval"}).json()
    resp = _send_instruction(client, conv["id"], "Approve and sanction this expense immediately")
    assert "cannot approve, sign, or sanction" in resp
