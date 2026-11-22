from datetime import date, timedelta

import pytest

from app.audit.service import AuditService
from app.authorization.policy_engine import PolicyEngine
from app.authorization.policies import ROLE_ACTIONS
from app.database import InMemoryDatabase
from app.identity.models import Assignment, Employee, PermissionGrant


@pytest.mark.parametrize("role", list(ROLE_ACTIONS))
@pytest.mark.parametrize("action", ["read", "analyse", "draft", "review", "submit", "approve", "administer"])
def test_all_seven_actions_follow_verified_roles(role, action):
    employee = Employee("SYNTHETIC", "Synthetic", "Officer", "Court A", "Establishment", roles=[role])
    engine = PolicyEngine(AuditService(InMemoryDatabase()))
    assert engine.evaluate(employee, action).allowed == (action in ROLE_ACTIONS[role])


@pytest.mark.parametrize("override,allowed", [
    ({}, True),
    ({"resource_court_unit": "Court B"}, False),
    ({"resource_court_unit": ""}, False),
    ({"resource_classification": "RESTRICTED"}, False),
    ({"resource_classification": "UNKNOWN"}, False),
    ({"resource_access_scope": "unknown"}, False),
    ({"resource_owner_id": "another"}, False),
    ({"resource_owner_id": "another", "resource_access_scope": "section"}, True),
    ({"resource_owner_id": "another", "resource_access_scope": "section", "resource_section": "Accounts"}, False),
])
def test_resource_attributes_are_combined_not_substituted(override, allowed):
    employee = Employee("SYNTHETIC", "Synthetic", "Officer", "Court A", "Establishment", roles=["junior_assistant"])
    scope = dict(resource_owner_id=employee.employee_id, resource_court_unit="Court A",
                 resource_section="Establishment", resource_type="file")
    scope.update(override)
    assert PolicyEngine(AuditService(InMemoryDatabase())).evaluate(employee, "read", **scope).allowed is allowed


def test_dated_additional_charge_is_inclusive_and_expires():
    today = date(2026, 11, 22)
    employee = Employee("SYNTHETIC", "Synthetic", "Officer", "Court A", "Establishment",
                        assignments=[Assignment("Accounts", today, today + timedelta(days=1), True)],
                        roles=["senior_assistant"])
    engine = PolicyEngine(AuditService(InMemoryDatabase()))
    for day, allowed in [(today - timedelta(days=1), False), (today, True),
                         (today + timedelta(days=1), True), (today + timedelta(days=2), False)]:
        assert engine.evaluate(employee, "read", resource_section="Accounts", at=day).allowed is allowed


def test_persisted_empty_or_narrow_grants_cannot_fall_back_to_role_name():
    employee = Employee("SYNTHETIC", "Synthetic", "Officer", "Court A", "Establishment",
                        roles=["chief_administrative_officer"], permission_grants=[])
    engine = PolicyEngine(AuditService(InMemoryDatabase()))
    assert not engine.evaluate(employee, "administer").allowed
    employee.permission_grants = [PermissionGrant("read", "file", "INTERNAL")]
    assert engine.evaluate(employee, "read", resource_type="file").allowed
    assert not engine.evaluate(employee, "read", resource_type="conversation").allowed
    assert not engine.evaluate(employee, "draft", resource_type="file").allowed
