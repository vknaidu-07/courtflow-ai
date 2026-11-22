from dataclasses import dataclass
from datetime import date

from app.identity.models import Employee
from app.clock import Clock, SystemClock

from app.audit.service import AuditService
from app.authorization.policies import CLASSIFICATION_RANK, ROLE_ACTIONS


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str


class PolicyEngine:
    def __init__(self, audit: AuditService, clock: Clock | None = None) -> None:
        self.audit = audit
        self.clock = clock or SystemClock()

    def evaluate(
        self,
        employee: Employee,
        action: str,
        *,
        resource_owner_id: str | None = None,
        resource_section: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        resource_court_unit: str | None = None,
        resource_classification: str = "INTERNAL",
        resource_access_scope: str = "owner",
        at: date | None = None,
    ) -> PolicyDecision:
        today = at or self.clock.today()
        if employee.status != "active":
            decision = PolicyDecision(False, "account is not active")
        elif action not in {"read", "analyse", "draft", "review", "submit", "approve", "administer"}:
            decision = PolicyDecision(False, "unknown action")
        elif not self._role_permits(employee, action, resource_type, resource_classification):
            decision = PolicyDecision(False, "role does not permit action")
        elif resource_court_unit is not None and (not resource_court_unit or resource_court_unit != employee.court_unit):
            decision = PolicyDecision(False, "court is not assigned")
        elif resource_classification not in CLASSIFICATION_RANK or employee.classification_ceiling not in CLASSIFICATION_RANK:
            decision = PolicyDecision(False, "unknown classification")
        elif CLASSIFICATION_RANK[resource_classification] > CLASSIFICATION_RANK[employee.classification_ceiling]:
            decision = PolicyDecision(False, "classification exceeds clearance")
        elif resource_access_scope not in {"owner", "section"}:
            decision = PolicyDecision(False, "unknown access scope")
        elif resource_owner_id and resource_owner_id != employee.employee_id and not (
            resource_access_scope == "section" and resource_section
            and action in {"read", "analyse", "draft"}
        ):
            decision = PolicyDecision(False, "resource belongs to another employee")
        elif resource_section and resource_section not in employee.permitted_sections(today):
            decision = PolicyDecision(False, "section is not assigned")
        else:
            decision = PolicyDecision(True, "policy permits action")
        self.audit.record(
            "authorization_decision",
            employee.employee_id,
            {
                "action": action,
                "allowed": decision.allowed,
                "decision": "allow" if decision.allowed else "deny",
                "reason": decision.reason,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "section": resource_section,
                "court_unit": resource_court_unit,
                "classification": resource_classification,
                "access_scope": resource_access_scope,
            },
        )
        return decision

    @staticmethod
    def _role_permits(employee, action, resource_type, classification):
        if employee.permission_grants is None:
            return any(action in ROLE_ACTIONS.get(role, set()) for role in employee.roles)
        # An empty persisted grant list means deny, not fallback to hardcoded roles.
        return any(grant.action == action and grant.resource_type in {"*", resource_type}
                   and CLASSIFICATION_RANK.get(grant.max_classification, 0) >= CLASSIFICATION_RANK.get(classification, 99)
                   for grant in employee.permission_grants)
