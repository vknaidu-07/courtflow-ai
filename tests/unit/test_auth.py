import pytest

from app.audit.service import AuditService
from app.auth.service import AuthService
from app.database import InMemoryDatabase
from app.identity.models import Employee


def test_password_is_hashed_and_authentication_is_generic():
    auth = AuthService(AuditService(InMemoryDatabase()))
    employee = Employee("SIM-EMP001", "Synthetic", "Superintendent", "Court", "Administration", roles=["superintendent"])
    auth.add_employee(employee, "correct-password")
    assert auth.employees["SIM-EMP001"][1] != "correct-password"
    assert auth.authenticate("SIM-EMP001", "correct-password") == employee
    assert auth.authenticate("UNKNOWN", "correct-password") is None
    assert auth.authenticate("SIM-EMP001", "wrong-password") is None


@pytest.mark.parametrize("password", [
    "dev-password", "sim-dev-pass-123", "v01-test-password", "v01-demo-password",
])
def test_development_password_does_not_bypass_verification(password):
    auth = AuthService(AuditService(InMemoryDatabase()))
    employee = Employee("SIM-AUDIT", "Synthetic", "Junior Assistant", "Court",
                        "Establishment", roles=["junior_assistant"])
    auth.add_employee(employee, "a-different-stored-password")
    assert auth.authenticate(employee.employee_id, password) is None
    assert not any(event["event_type"] == "login_success" for event in auth.audit.events)


def test_disabled_employee_cannot_login_with_correct_password():
    auth = AuthService(AuditService(InMemoryDatabase()))
    employee = Employee("SIM-DISABLED", "Synthetic", "Junior Assistant", "Court",
                        "Establishment", status="disabled")
    auth.add_employee(employee, "correct-password")
    assert auth.authenticate(employee.employee_id, "correct-password") is None


def test_profile_update_does_not_overwrite_a_concurrent_password_reset():
    from dataclasses import replace
    from app.repositories.in_memory import InMemoryEmployeeRepository

    class ConcurrentResetRepository(InMemoryEmployeeRepository):
        def save(self, employee, password_hash, actor_employee_id=None, update_password=True):
            if not update_password:
                # Another administrator resets the password after the caller read
                # the old hash but before it persists a profile-only change.
                super().save(employee, auth.password_hasher.hash("new-synthetic-password"))
            super().save(employee, password_hash, actor_employee_id, update_password)

    database = InMemoryDatabase()
    repository = ConcurrentResetRepository(database)
    auth = AuthService(AuditService(database), repository)
    employee = Employee("SYNTHETIC", "Before", "Junior Assistant", "Court", "Establishment", roles=["junior_assistant"])
    auth.add_employee(employee, "old-synthetic-password")
    auth.save_employee(replace(employee, display_name="After"), actor_employee_id="SYNTHETIC-ADMIN")
    assert auth.authenticate(employee.employee_id, "new-synthetic-password").display_name == "After"
