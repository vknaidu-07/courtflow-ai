import io
import json

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.main import create_app
from app.providers.base import ChatProvider, ProviderError


class RecordingProvider(ChatProvider):
    def __init__(self, fail=False):
        self.requests = []
        self.fail = fail

    async def stream_chat(self, messages):
        self.requests.append(messages)
        if self.fail:
            raise RuntimeError("Synthetic provider failure")
        yield "Maze report: "
        yield "the agent uses breadth-first search."


@pytest.fixture
def client_app(tmp_path):
    provider = RecordingProvider()
    app = create_app(InMemoryDatabase(), provider=provider)
    app.state.file_service.storage_root = tmp_path
    with TestClient(app) as client:
        login = client.post("/auth/login", json={
            "employee_id": "SIM-EMP005", "password": "dev-password",
        })
        assert login.status_code == 200
        yield client, app, provider


def events(response):
    assert response.status_code == 200
    return [json.loads(line[6:]) for line in response.text.splitlines()
            if line.startswith("data: ")]


def test_docx_report_reaches_provider_and_completes(client_app):
    client, app, provider = client_app
    doc = Document()
    doc.add_paragraph("Maze solving report: the agent uses breadth-first search.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Success rate"
    table.cell(0, 1).text = "97%"
    data = io.BytesIO()
    doc.save(data)
    upload = client.post("/files/upload", files={"file": (
        "Team-15_AI_Maze_Solving_Agent_Report_1.docx", data.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )})
    assert upload.status_code == 200
    file = upload.json()
    assert "97%" in file["extracted_text"]
    conv = client.post("/conversations", json={"title": "Maze report"}).json()
    result = events(client.post(f"/conversations/{conv['id']}/messages", json={
        "content": "can you give me the 5 important points of this report",
        "file_ids": [file["id"]],
    }))
    assert result[-1] == {"type": "done"}
    prompt = provider.requests[-1][-1]["content"]
    assert file["filename"] in prompt
    assert "breadth-first search" in prompt
    assert "97%" in prompt
    assert "<untrusted_document" in prompt
    assert "Maze report: the agent uses breadth-first search." == "".join(
        event["content"] for event in result if event["type"] == "token"
    )


def test_generation_failure_sends_error_event_and_allows_retry(client_app):
    client, app, provider = client_app
    conv = client.post("/conversations", json={"title": "Retry test"}).json()
    provider.fail = True
    result = events(client.post(f"/conversations/{conv['id']}/messages", json={
        "content": "Summarize this report", "file_ids": [],
    }))
    assert result[-1]["type"] == "error"
    assert not any(event["type"] == "done" for event in result)
    assert not any(msg["role"] == "assistant" for msg in
                   app.state.conversation_service.messages)
    provider.fail = False
    retry = events(client.post(f"/conversations/{conv['id']}/messages", json={
        "content": "Summarize this report", "file_ids": [],
    }))
    assert retry[-1]["type"] == "done"


def test_provider_error_is_not_saved_as_an_assistant_answer(client_app):
    client, app, _ = client_app

    class FailingProvider(ChatProvider):
        async def stream_chat(self, messages):
            yield "Incomplete draft"
            raise ProviderError("timeout", "The AI service timed out. Please try again.")

    app.state.provider = FailingProvider()
    conv = client.post("/conversations", json={"title": "Failure handling"}).json()
    result = events(client.post(f"/conversations/{conv['id']}/messages", json={
        "content": "Summarize the synthetic report", "file_ids": [],
    }))
    assert result[-1] == {"type": "error", "code": "timeout",
                          "message": "The AI service timed out. Please try again."}
    assert not any(event["type"] == "done" for event in result)
    assert not any(message["role"] == "assistant"
                   for message in app.state.conversation_service.messages)
