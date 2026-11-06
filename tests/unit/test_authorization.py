from datetime import date, timedelta

from app.audit.service import AuditService
from app.authorization.policy_engine import PolicyEngine
from app.database import InMemoryDatabase
from app.identity.models import Assignment, Employee


def test_active_additional_charge_grants_section_access():
    employee = Employee(
        "SIM-EMP003", "M. Ravi Teja", "Superintendent", "Court", "Establishment",
        [Assignment("Accounts", date.today() - timedelta(days=1), date.today() + timedelta(days=1), True)],
        ["superintendent"],
    )
    decision = PolicyEngine(AuditService(InMemoryDatabase())).evaluate(
        employee, "read", resource_section="Accounts"
    )
    assert decision.allowed


def test_expired_additional_charge_denies_section_access():
    employee = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant", "Court", "Establishment",
        [Assignment("Record Room", date.today() - timedelta(days=5), date.today() - timedelta(days=1), True)],
        ["junior_assistant"],
    )
    decision = PolicyEngine(AuditService(InMemoryDatabase())).evaluate(
        employee, "read", resource_section="Record Room"
    )
    assert not decision.allowed
