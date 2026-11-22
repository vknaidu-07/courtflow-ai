from datetime import date

from fastapi import APIRouter, Depends, Request

from app.auth.routes import get_current_employee
from app.errors import AuthorizationError
from app.identity.models import Employee
from app.identity.schemas import AssignmentResponse, ProfileResponse

router = APIRouter()


@router.get("/me", response_model=ProfileResponse)
def get_me(
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> ProfileResponse:
    decision = request.app.state.policy_engine.evaluate(
        employee, "read", resource_owner_id=employee.employee_id
    )
    if not decision.allowed:
        raise AuthorizationError
    today = request.app.state.policy_engine.clock.today()
    return ProfileResponse(
        employee_id=employee.employee_id,
        display_name=employee.display_name,
        designation=employee.designation,
        court_unit=employee.court_unit,
        primary_section=employee.primary_section,
        assignments=[
            AssignmentResponse(
                section=a.section,
                additional_charge=a.additional_charge,
                effective_from=a.effective_from.isoformat() if a.effective_from else None,
                effective_to=a.effective_to.isoformat() if a.effective_to else None,
            )
            for a in employee.assignments
        ],
        permitted_sections=sorted(employee.permitted_sections(today)),
        roles=employee.roles,
        classification_ceiling=employee.classification_ceiling,
    )
