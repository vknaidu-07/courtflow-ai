import json

import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app

PASSWORD = "synthetic-secure-password"


@pytest.fixture
def setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path
    admin = Employee("SYS-ADMIN", "Synthetic admin", "System Officer", "Court A", "Administration",
                     roles=["system_administrator"], classification_ceiling="CONFIDENTIAL")
    member = Employee("MEMBER", "Synthetic member", "Junior Assistant", "Court A", "Establishment",
                      roles=["junior_assistant"])
    other = Employee("OTHER-COURT", "Synthetic member", "Junior Assistant", "Court B", "Establishment",
                     roles=["junior_assistant"])
    for employee in [admin, member, other]:
        app.state.auth_service.add_employee(employee, PASSWORD)
    admin_client, member_client = TestClient(app), TestClient(app)
    for client, employee_id in [(admin_client, "SYS-ADMIN"), (member_client, "MEMBER")]:
        assert client.post("/auth/login", json={"employee_id": employee_id, "password": PASSWORD}).status_code == 200
    return app, admin_client, member_client


def test_provision_employee_has_server_verified_court_and_no_password_output(setup):
    app, admin, _ = setup
    response = admin.post("/admin/employees", json={
        "employee_id": "NEW-MEMBER", "display_name": "Synthetic new member",
        "designation": "Junior Assistant", "primary_section": "Establishment",
        "roles": ["junior_assistant"], "password": PASSWORD,
    })
    assert response.status_code == 201, response.text
    assert response.json()["court_unit"] == "Court A"
    assert PASSWORD not in response.text
    assert PASSWORD not in json.dumps(app.state.audit_service.events, default=str)
    client = TestClient(app)
    assert client.post("/auth/login", json={"employee_id": "NEW-MEMBER", "password": PASSWORD}).status_code == 200


def test_disable_then_enable_does_not_resurrect_old_session(setup):
    app, admin, member = setup
    assert member.get("/me").status_code == 200
    assert admin.patch("/admin/employees/MEMBER", json={"status": "disabled"}).status_code == 200
    assert member.get("/me").status_code == 401
    assert admin.patch("/admin/employees/MEMBER", json={"status": "active"}).status_code == 200
    assert member.get("/me").status_code == 401
    assert member.post("/auth/login", json={"employee_id": "MEMBER", "password": PASSWORD}).status_code == 200


def test_assignment_change_revokes_session_and_me_reports_new_scope(setup):
    _, admin, member = setup
    response = admin.patch("/admin/employees/MEMBER", json={"assignments": [{
        "section": "Accounts", "effective_from": "2026-01-01",
        "effective_to": "2099-01-01", "additional_charge": True,
    }]})
    assert response.status_code == 200
    assert member.get("/me").status_code == 401
    member.post("/auth/login", json={"employee_id": "MEMBER", "password": PASSWORD})
    assert "Accounts" in member.get("/me").json()["permitted_sections"]


@pytest.mark.parametrize("change", [{"roles": ["invented"]}, {"roles": []},
    {"status": "invented"}, {"classification_ceiling": "UNKNOWN"},
    {"court_unit": "Court B"}, {"status": None},
    {"assignments": [{"section": "Accounts", "effective_from": "2026-11-22", "additional_charge": True}]},
    {"assignments": [{"section": "Accounts", "effective_from": "2026-11-22", "effective_to": "2026-11-21"}]}])
def test_invalid_identity_changes_fail_without_mutation(setup, change):
    app, admin, _ = setup
    assert admin.patch("/admin/employees/MEMBER", json=change).status_code == 422
    assert app.state.auth_service.get_employee("MEMBER").status == "active"


def test_unprivileged_and_cross_court_requests_are_denied_and_correlated(setup):
    app, admin, member = setup
    response = member.patch("/admin/employees/MEMBER", json={"roles": ["system_administrator"]})
    assert response.status_code == 403
    denied = [event for event in app.state.audit_service.events if event.get("decision") == "deny"]
    assert denied[-1]["correlation_id"] == response.headers["X-Correlation-ID"]
    assert admin.get("/admin/employees/OTHER-COURT").status_code == 403
    assert admin.patch("/admin/employees/OTHER-COURT", json={"status": "disabled"}).status_code == 403
    assert admin.patch("/admin/employees/SYS-ADMIN", json={"status": "disabled"}).status_code == 422
