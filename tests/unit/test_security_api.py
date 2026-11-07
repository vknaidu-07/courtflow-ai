from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app


def test_disabled_account_cannot_login_and_security_headers_are_set():
    app = create_app(InMemoryDatabase())
    app.state.auth_service.add_employee(
        Employee("SIM-DISABLED", "Synthetic", "Assistant", "Court", "Establishment", roles=["junior_assistant"], status="disabled"),
        "password",
    )
    response = TestClient(app).post(
        "/auth/login", json={"employee_id": "SIM-DISABLED", "password": "password"}
    )
    assert response.status_code == 401
    assert response.headers["X-Frame-Options"] == "DENY"
