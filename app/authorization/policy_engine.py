from dataclasses import dataclass
from datetime import date

from app.identity.models import Employee
from app.clock import Clock, SystemClock

from app.audit.service import AuditService
from app.authorization.policies import ROLE_ACTIONS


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
        at: date | None = None,
    ) -> PolicyDecision:
        today = at or self.clock.today()
        if employee.status != "active":
            decision = PolicyDecision(False, "account is not active")
        elif action not in {"read", "analyse", "draft", "review", "submit", "approve", "administer"}:
            decision = PolicyDecision(False, "unknown action")
        elif not any(action in ROLE_ACTIONS.get(role, set()) for role in employee.roles):
            decision = PolicyDecision(False, "role does not permit action")
        elif resource_owner_id and resource_owner_id != employee.employee_id:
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
            },
        )
        return decision
