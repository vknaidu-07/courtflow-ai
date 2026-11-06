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
