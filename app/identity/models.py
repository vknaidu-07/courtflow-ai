from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Assignment:
    section: str
    effective_from: date | None = None
    effective_to: date | None = None
    additional_charge: bool = False

    def __post_init__(self) -> None:
        if not self.section.strip():
            raise ValueError("Assignment section is required")
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("Assignment end precedes its start")
        if self.additional_charge and self.effective_to is None:
            raise ValueError("Additional charge requires an expiry date")

    def active_on(self, when: date) -> bool:
        return (
            (self.effective_from is None or self.effective_from <= when)
            and (self.effective_to is None or when <= self.effective_to)
        )


@dataclass
class PermissionGrant:
    action: str
    resource_type: str
    max_classification: str = "INTERNAL"


@dataclass
class Employee:
    employee_id: str
    display_name: str
    designation: str
    court_unit: str
    primary_section: str
    assignments: list[Assignment] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    status: str = "active"
    classification_ceiling: str = "INTERNAL"
    permission_grants: list[PermissionGrant] | None = None

    def permitted_sections(self, when: date | None = None) -> set[str]:
        if when is None:
            when = date.today()
        sections = {self.primary_section}
        sections.update(a.section for a in self.assignments if a.active_on(when))
        return sections
