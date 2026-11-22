from pydantic import BaseModel


class AssignmentResponse(BaseModel):
    section: str
    additional_charge: bool
    effective_from: str | None
    effective_to: str | None


class ProfileResponse(BaseModel):
    employee_id: str
    display_name: str
    designation: str
    court_unit: str
    primary_section: str
    assignments: list[AssignmentResponse]
    permitted_sections: list[str]
    roles: list[str]
    classification_ceiling: str = "INTERNAL"
