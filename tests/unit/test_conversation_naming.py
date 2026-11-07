import json
import pytest
from fastapi.testclient import TestClient

from app.agent.title_generator import TitleGenerator, clean_title, heuristic_fallback_title
from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app
from app.providers.base import ChatProvider


class FailingProvider(ChatProvider):
    async def stream_chat(self, messages):
        raise RuntimeError("Provider connection failed")
        yield ""  # generator


class EchoTitleProvider(ChatProvider):
    def __init__(self, title_to_return: str):
        self.title_to_return = title_to_return

    async def stream_chat(self, messages):
        yield self.title_to_return


@pytest.fixture
def naming_setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"],
    )
    app.state.auth_service.add_employee(emp, "dev-password")
    client = TestClient(app)
    client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})
    return client, app


def test_clean_title():
    assert clean_title('  "Title: Section 138 Judgment Research." ') == "Section 138 Judgment Research"
    assert clean_title('**Monthly Attendance Report**') == "Monthly Attendance Report"
    assert clean_title('One Two Three Four Five Six Seven Eight Nine') == "One Two Three Four Five Six Seven"


def test_heuristic_fallback_examples():
    assert heuristic_fallback_title("Summarize this resume") == "Resume Summary"
    assert heuristic_fallback_title("Prepare a monthly attendance report") == "Monthly Attendance Report"
    assert heuristic_fallback_title("Compare these leave applications") == "Leave Application Comparison"
    assert heuristic_fallback_title("Find judgments under Section 138 of NI Act") == "Section 138 Judgment Research"
    assert heuristic_fallback_title("Draft an office memorandum") == "Office Memorandum Draft"
    assert heuristic_fallback_title("Analyze this salary spreadsheet") == "Salary Data Analysis"
    assert heuristic_fallback_title("Identify discrepancies in these files") == "Document Discrepancy Review"


def test_heuristic_with_attachments():
    files = [{"filename": "attendance_sheet_may.pdf"}]
    assert heuristic_fallback_title("Summarize this document", files) == "Attendance Sheet May Summary"
    assert heuristic_fallback_title("Compare these files", files) == "Attendance Sheet May Comparison"


@pytest.mark.asyncio
async def test_title_generator_greeting():
    generator = TitleGenerator(EchoTitleProvider("Anything"))
    title, status = await generator.generate_title("hello")
    assert title == "General Inquiry"
    assert status == "fallback"


@pytest.mark.asyncio
async def test_title_generator_failing_provider():
    generator = TitleGenerator(FailingProvider())
    title, status = await generator.generate_title("Draft an office memorandum")
    assert title == "Office Memorandum Draft"
    assert status == "fallback"


@pytest.mark.asyncio
async def test_title_generator_successful_provider():
    generator = TitleGenerator(EchoTitleProvider("Bail Application Scrutiny"))
    title, status = await generator.generate_title("Review this bail application for Section 439")
    assert title == "Bail Application Scrutiny"
    assert status == "generated"


def test_automatic_conversation_naming_flow(naming_setup):
    client, app = naming_setup

    # 1. Create a new conversation: initial title is "New conversation", status is pending
    conv = client.post("/conversations", json={}).json()
    assert conv["title"] == "New conversation"
    assert conv["title_status"] == "pending"
    assert conv["title_source"] == "initial"

    # 2. Send first meaningful message: "Prepare a monthly attendance report"
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Prepare a monthly attendance report", "file_ids": []},
    )
    assert res.status_code == 200

    # Verify SSE title event was yielded
    title_events = [
        json.loads(line[6:])
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "title"' in line
    ]
    assert len(title_events) == 1
    assert "Attendance" in title_events[0]["title"]

    # Check conversation in DB
    updated_conv = client.get("/conversations").json()[0]
    assert "Attendance" in updated_conv["title"]
    assert updated_conv["title_status"] in ("generated", "fallback")
    assert updated_conv["title_source"] == "ai"

    # 3. Subsequent message does not re-generate or overwrite title
    current_title = updated_conv["title"]
    res2 = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Now summarize this other file", "file_ids": []},
    )
    assert res2.status_code == 200
    title_events2 = [
        json.loads(line[6:])
        for line in res2.text.splitlines()
        if line.startswith("data: ") and '"type": "title"' in line
    ]
    assert len(title_events2) == 0

    conv_after = client.get("/conversations").json()[0]
    assert conv_after["title"] == current_title


def test_manual_rename_and_protection(naming_setup):
    client, app = naming_setup

    conv = client.post("/conversations", json={}).json()

    # Manual rename via PATCH /conversations/{id}
    patch_res = client.patch(
        f"/conversations/{conv['id']}",
        json={"title": "Official Section 138 Bench Research"},
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["title"] == "Official Section 138 Bench Research"
    assert patched["title_status"] == "manual"
    assert patched["title_source"] == "manual"

    # Send a message — AI title generation must NEVER overwrite manual title
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Summarize this resume", "file_ids": []},
    )
    assert res.status_code == 200
    title_events = [
        json.loads(line[6:])
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "title"' in line
    ]
    assert len(title_events) == 0

    conv_list = client.get("/conversations").json()
    assert conv_list[0]["title"] == "Official Section 138 Bench Research"
    assert conv_list[0]["title_source"] == "manual"


def test_conversation_search_filter(naming_setup):
    client, app = naming_setup

    c1 = client.post("/conversations", json={}).json()
    client.patch(f"/conversations/{c1['id']}", json={"title": "Leave Register May"})

    c2 = client.post("/conversations", json={}).json()
    client.patch(f"/conversations/{c2['id']}", json={"title": "Payroll Summary 2026"})

    all_convs = client.get("/conversations").json()
    assert len(all_convs) == 2

    leave_convs = client.get("/conversations?q=Leave").json()
    assert len(leave_convs) == 1
    assert leave_convs[0]["title"] == "Leave Register May"

    payroll_convs = client.get("/conversations?q=Payroll").json()
    assert len(payroll_convs) == 1
    assert payroll_convs[0]["title"] == "Payroll Summary 2026"

    none_convs = client.get("/conversations?q=NonExistent").json()
    assert len(none_convs) == 0

