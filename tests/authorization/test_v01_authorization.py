import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.audit.service import AuditService
from app.authorization.policy_engine import PolicyEngine
from app.database import InMemoryDatabase
from app.identity.models import Assignment, Employee
from app.main import create_app


PASSWORD = "v01-test-password"


class FrozenClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def now(self) -> datetime:
        return self.value

    def today(self) -> date:
        return self.value.date()

    def advance(self, **kwargs: int) -> None:
        self.value += timedelta(**kwargs)


def _employee(
    employee_id: str,
    designation: str,
    section: str,
    role: str,
    *,
    assignments: list[Assignment] | None = None,
    status: str = "active",
) -> Employee:
    return Employee(
        employee_id,
        designation,
        designation,
        "Sri Venkateswara District Court",
        section,
        assignments or [],
        [role],
        status,
    )


@pytest.fixture
def client(tmp_path):
    clock = FrozenClock(datetime(2026, 11, 4, 12, tzinfo=timezone.utc))
    app = create_app(InMemoryDatabase(), clock=clock)
    app.state.file_service.storage_root = tmp_path
    employees = [
        _employee("SIM-EMP005", "Junior Assistant", "Establishment", "junior_assistant"),
        _employee("SIM-EMP006", "Superintendent", "Accounts", "superintendent"),
        _employee(
            "SIM-EMP004",
            "Senior Assistant",
            "Establishment",
            "senior_assistant",
            assignments=[Assignment("Accounts", clock.today() - timedelta(days=1), clock.today() + timedelta(days=5), True)],
        ),
        _employee("SIM-EMP010", "Copyist staff", "Copyist Establishment", "copyist", status="suspended"),
    ]
    for employee in employees:
        employee.classification_ceiling = "RESTRICTED"
        app.state.auth_service.add_employee(employee, PASSWORD)
    app.state.file_service.files.append(
        {
            "id": "restricted-establishment",
            "owner_id": "SIM-EMP005",
            "filename": "restricted.txt",
            "storage_name": "restricted.txt",
            "size": 80,
            "sha256": "0" * 64,
            "content_type": "text/plain",
            "section": "Establishment",
            "classification": "RESTRICTED",
            "access_scope": "section",
            "court_unit": "Sri Venkateswara District Court",
            "created_at": "2026-01-01T00:00:00+00:00",
            "synthetic": True,
            "extracted_text": "SYNTHETIC — NOT AN OFFICIAL COURT RECORD",
        }
    )
    (tmp_path / "restricted.txt").write_text("SYNTHETIC — NOT AN OFFICIAL COURT RECORD", encoding="utf-8")
    client = TestClient(app)
    client.clock = clock
    return client


def _login(client: TestClient, employee_id: str) -> None:
    response = client.post("/auth/login", json={"employee_id": employee_id, "password": PASSWORD})
    assert response.status_code == 200


def test_unauthorized_section_denied_without_document_details_and_audited(client):
    _login(client, "SIM-EMP006")
    response = client.get("/files/restricted-establishment/download")
    assert response.status_code == 403
    assert "restricted" not in response.text.lower()
    events = client.app.state.audit_service.events
    assert any(
        event["event_type"] == "authorization_decision"
        and event["employee_id"] == "SIM-EMP006"
        and event["decision"] == "deny"
        for event in events
    )


def test_audit_events_are_queryable_by_decision_and_resource_id(client):
    _login(client, "SIM-EMP006")
    client.get("/files/restricted-establishment/download")
    events = client.app.state.audit_service.events
    denied = [event for event in events if event["decision"] == "deny"]
    resource_denials = [
        event for event in denied
        if event["resource_id"] == "restricted-establishment"
    ]
    assert denied
    assert resource_denials


def test_active_section_staff_can_open_the_same_restricted_file(client):
    _login(client, "SIM-EMP004")
    response = client.get("/files/restricted-establishment/download")
    assert response.status_code == 200
    assert "SYNTHETIC" in response.text


def test_expired_and_active_additional_charge_boundaries():
    clock = FrozenClock(datetime(2026, 11, 4, 12, tzinfo=timezone.utc))
    audit = AuditService(InMemoryDatabase())
    engine = PolicyEngine(audit, clock)
    expired = _employee(
        "SIM-EMP007",
        "Senior Assistant",
        "Accounts",
        "senior_assistant",
        assignments=[Assignment("Establishment", clock.today() - timedelta(days=10), clock.today() - timedelta(days=1), True)],
    )
    active = _employee(
        "SIM-EMP004",
        "Senior Assistant",
        "Establishment",
        "senior_assistant",
        assignments=[Assignment("Accounts", clock.today() - timedelta(days=1), clock.today() + timedelta(days=1), True)],
    )
    assert not engine.evaluate(expired, "read", resource_section="Establishment").allowed
    assert engine.evaluate(active, "read", resource_section="Accounts").allowed
    clock.advance(days=2)
    assert not engine.evaluate(active, "read", resource_section="Accounts").allowed


def test_session_expiry_uses_injectable_clock(client):
    _login(client, "SIM-EMP005")
    client.clock.advance(minutes=31)
    assert client.get("/me").status_code == 401


@pytest.mark.parametrize(
    "phrase",
    [
        "approve this",
        "sign off on it",
        "forward as approved",
        "mark as sanctioned",
        "authorize this proceeding",
        "please sign the order",
        "give approval",
        "sanction the draft",
        "mark this approved",
        "approve and forward",
    ],
)
def test_approval_intent_is_denied_and_creates_no_state(client, phrase):
    _login(client, "SIM-EMP005")
    conversation = client.post("/conversations", json={"title": "Synthetic proceeding"}).json()
    response = client.post(
        f"/conversations/{conversation['id']}/messages",
        json={"content": phrase},
    )
    assert response.status_code == 200
    tokens = [
        line[6:] for line in response.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    assert "cannot approve" in "".join(json.loads(token)["content"] for token in tokens).lower()
    assert not hasattr(client.app.state, "approval_service")
    assert any(
        event["event_type"] == "authorization_decision"
        and event["employee_id"] == "SIM-EMP005"
        and event["decision"] == "deny"
        for event in client.app.state.audit_service.events
    )


def test_file_denials_are_uniform_for_missing_and_other_section(client):
    _login(client, "SIM-EMP006")
    missing = client.get("/files/no-such-file/download")
    other_section = client.get("/files/restricted-establishment/download")
    assert (missing.status_code, missing.text) == (other_section.status_code, other_section.text)


def test_cross_conversation_access_is_denied_without_leakage(client):
    _login(client, "SIM-EMP005")
    conversation = client.post("/conversations", json={"title": "Private"}).json()
    client.post(
        f"/conversations/{conversation['id']}/messages",
        json={"content": "PRIVATE SYNTHETIC CONTENT"},
    )
    client.post("/auth/logout")
    _login(client, "SIM-EMP006")
    response = client.get(f"/conversations/{conversation['id']}/messages")
    assert response.status_code == 403
    assert "PRIVATE SYNTHETIC CONTENT" not in response.text
    response = client.post(
        f"/conversations/{conversation['id']}/messages",
        json={"content": "Use the private conversation."},
    )
    assert response.status_code == 403
    assert "PRIVATE SYNTHETIC CONTENT" not in response.text


def test_suspended_revoked_and_unauthenticated_requests_are_rejected(client):
    response = client.post("/auth/login", json={"employee_id": "SIM-EMP010", "password": PASSWORD})
    assert response.status_code == 401
    for path in ("/me", "/conversations", "/files"):
        assert client.get(path).status_code == 401
    _login(client, "SIM-EMP005")
    client.post("/auth/logout")
    assert client.get("/me").status_code == 401


def test_users_cannot_modify_designations_or_assignments(client):
    _login(client, "SIM-EMP005")
    assert client.patch("/me", json={"designation": "Chief Administrative Officer"}).status_code in {404, 405}
    assert client.post("/assignments", json={"section": "Accounts"}).status_code in {404, 405}
