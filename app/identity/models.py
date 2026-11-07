from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Assignment:
    section: str
    effective_from: date | None = None
    effective_to: date | None = None
    additional_charge: bool = False

    def active_on(self, when: date) -> bool:
        return (
            (self.effective_from is None or self.effective_from <= when)
            and (self.effective_to is None or when <= self.effective_to)
        )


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

    def permitted_sections(self, when: date | None = None) -> set[str]:
        if when is None:
            when = date.today()
        sections = {self.primary_section}
        sections.update(a.section for a in self.assignments if a.active_on(when))
        return sections
