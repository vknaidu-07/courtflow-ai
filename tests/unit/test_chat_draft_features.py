import io
import json

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app
from app.providers.base import ChatProvider


class CapturingProvider(ChatProvider):
    def __init__(self):
        self.requests = []

    async def stream_chat(self, messages):
        self.requests.append(messages)
        yield "Draft response with verified points."


@pytest.fixture
def client_app(tmp_path):
    provider = CapturingProvider()
    app = create_app(InMemoryDatabase(), provider=provider)
    app.state.file_service.storage_root = tmp_path
    emp = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"],
    )
    app.state.auth_service.add_employee(emp, "dev-password")
    with TestClient(app) as client:
        login = client.post(
            "/auth/login",
            json={"employee_id": "SIM-EMP005", "password": "dev-password"},
        )
        assert login.status_code == 200
        yield client, app, provider


def _sse_events(response):
    assert response.status_code == 200
    return [
        json.loads(line[6:])
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]


def test_attachment_persists_across_followup_messages(client_app):
    client, _, provider = client_app
    upload = client.post(
        "/files/upload",
        files={"file": ("leave_memo.txt", b"Earned leave balance: 18 days. Ref: ROC-44/2026.", "text/plain")},
    )
    assert upload.status_code == 200
    file_rec = upload.json()

    conv = client.post("/conversations", json={"title": "Leave memo"}).json()

    first = _sse_events(
        client.post(
            f"/conversations/{conv['id']}/messages",
            json={"content": "Summarise this memo.", "file_ids": [file_rec["id"]]},
        )
    )
    assert first[-1] == {"type": "done"}
    meta_event = next(e for e in first if e["type"] == "meta")
    assert meta_event["user_message_id"]
    assert meta_event["assistant_message_id"]

    # Follow-up WITHOUT re-sending file_ids
    second = _sse_events(
        client.post(
            f"/conversations/{conv['id']}/messages",
            json={"content": "What was the ROC reference number?", "file_ids": []},
        )
    )
    assert second[-1] == {"type": "done"}
    followup_prompt = provider.requests[-1][-1]["content"]
    assert "ROC-44/2026" in followup_prompt
    assert "leave_memo.txt" in followup_prompt

    # History exposes persisted attachment metadata
    msgs = client.get(f"/conversations/{conv['id']}/messages").json()
    assert len(msgs) == 4
    assert msgs[0]["file_ids"] == [file_rec["id"]]
    assert msgs[0]["attachments"] == [{"id": file_rec["id"], "filename": "leave_memo.txt"}]
    assert msgs[2]["file_ids"] == []


def test_truncate_messages_from_supports_edit_and_regenerate(client_app):
    client, _, _ = client_app
    conv = client.post("/conversations", json={"title": "Edit flow"}).json()

    ev1 = _sse_events(
        client.post(
            f"/conversations/{conv['id']}/messages",
            json={"content": "First prompt", "file_ids": []},
        )
    )
    meta1 = next(e for e in ev1 if e["type"] == "meta")

    _sse_events(
        client.post(
            f"/conversations/{conv['id']}/messages",
            json={"content": "Second prompt", "file_ids": []},
        )
    )
    assert len(client.get(f"/conversations/{conv['id']}/messages").json()) == 4

    resp = client.delete(f"/conversations/{conv['id']}/messages/from/{meta1['assistant_message_id']}")
    assert resp.status_code == 200
    assert resp.json()["removed_id"] == meta1["assistant_message_id"]

    remaining = client.get(f"/conversations/{conv['id']}/messages").json()
    assert len(remaining) == 1
    assert remaining[0]["content"] == "First prompt"

    missing = client.delete(f"/conversations/{conv['id']}/messages/from/nonexistent-id")
    assert missing.status_code == 404


def test_export_draft_docx_generates_valid_word_file(client_app):
    client, _, _ = client_app
    conv = client.post("/conversations", json={"title": "Office Note Draft"}).json()
    md = (
        "## Subject\n"
        "Working draft for **Earned Leave** scrutiny.\n\n"
        "- Verify leave balance\n"
        "- Confirm service register entry\n\n"
        "| Item | Status |\n"
        "| --- | --- |\n"
        "| Application | Received |\n"
        "| Date | Missing |\n"
    )
    resp = client.post(
        f"/conversations/{conv['id']}/export-docx",
        json={"title": "Office Note Draft", "content": md},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert "Office_Note_Draft.docx" in resp.headers["content-disposition"]

    doc = Document(io.BytesIO(resp.content))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "WORKING DRAFT" in all_text
    assert "Office Note Draft" in all_text
    assert "Earned Leave" in all_text
    assert "Verify leave balance" in all_text
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(1, 1).text == "Received"
    assert doc.tables[0].cell(2, 1).text == "Missing"
