"""Authenticated identity administration. No frontend or public self-enrollment."""

from dataclasses import replace
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app.auth.routes import get_current_employee
from app.authorization.policies import CLASSIFICATION_RANK, ROLE_ACTIONS
from app.errors import AuthorizationError
from app.identity.models import Assignment, Employee

router = APIRouter(prefix="/admin/employees", tags=["identity administration"])


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    section: str = Field(min_length=1, max_length=100)
    effective_from: date
    effective_to: date | None = None
    additional_charge: bool = False

    @model_validator(mode="after")
    def valid_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("Assignment end precedes its start")
        if self.additional_charge and self.effective_to is None:
            raise ValueError("Additional charge requires an expiry date")
        return self


class EmployeeChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str | None = Field(default=None, min_length=1, max_length=150)
    designation: str | None = Field(default=None, min_length=1, max_length=100)
    primary_section: str | None = Field(default=None, min_length=1, max_length=100)
    status: str | None = None
    classification_ceiling: str | None = None
    roles: list[str] | None = None
    assignments: list[AssignmentInput] | None = None

    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value is not None and value not in {"active", "disabled", "suspended"}:
            raise ValueError("Unknown account status")
        return value

    @field_validator("classification_ceiling")
    @classmethod
    def valid_ceiling(cls, value):
        if value is not None and value not in CLASSIFICATION_RANK:
            raise ValueError("Unknown classification")
        return value

    @field_validator("roles")
    @classmethod
    def valid_roles(cls, value):
        if value is not None and (not value or len(value) != len(set(value)) or any(role not in ROLE_ACTIONS for role in value)):
            raise ValueError("Provide unique known roles")
        return value


class EmployeeCreate(EmployeeChange):
    employee_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    display_name: str = Field(min_length=1, max_length=150)
    designation: str = Field(min_length=1, max_length=100)
    primary_section: str = Field(min_length=1, max_length=100)
    roles: list[str]
    password: SecretStr = Field(min_length=12)


def _authorize(request, actor, target=None):
    court = target.court_unit if target else actor.court_unit
    decision = request.app.state.policy_engine.evaluate(
        actor, "administer", resource_court_unit=court,
        resource_type="employee", resource_id=target.employee_id if target else None,
    )
    if not decision.allowed:
        raise AuthorizationError


def _target(request, actor, employee_id):
    _authorize(request, actor)
    target = request.app.state.auth_service.get_employee(employee_id)
    if not target:
        raise AuthorizationError
    _authorize(request, actor, target)
    return target


def _validate_grant(request, actor, target):
    decision = request.app.state.policy_engine.evaluate(actor, "administer",
        resource_court_unit=target.court_unit, resource_classification=target.classification_ceiling,
        resource_type="employee", resource_id=target.employee_id)
    if not decision.allowed:
        raise AuthorizationError
    if "system_administrator" in target.roles and "system_administrator" not in actor.roles:
        request.app.state.audit_service.record("identity_grant_denied", actor.employee_id,
            {"action": "administer", "decision": "deny", "resource_type": "employee",
             "resource_id": target.employee_id, "reason": "administrator role cannot be delegated by this actor"})
        raise AuthorizationError


def _profile(employee):
    return {"employee_id": employee.employee_id, "display_name": employee.display_name,
            "designation": employee.designation, "court_unit": employee.court_unit,
            "primary_section": employee.primary_section, "status": employee.status,
            "classification_ceiling": employee.classification_ceiling,
            "roles": employee.roles, "assignments": employee.assignments}


@router.post("", status_code=201)
def create_employee(payload: EmployeeCreate, request: Request,
                    actor: Employee = Depends(get_current_employee)):
    _authorize(request, actor)
    existing = request.app.state.auth_service.get_employee(payload.employee_id)
    if existing:
        _authorize(request, actor, existing)
        raise HTTPException(409, "Employee already exists")
    employee = Employee(
        payload.employee_id, payload.display_name, payload.designation,
        actor.court_unit, payload.primary_section,
        assignments=[Assignment(**item.model_dump()) for item in payload.assignments or []],
        roles=payload.roles, status=payload.status or "active",
        classification_ceiling=payload.classification_ceiling or "INTERNAL",
    )
    _validate_grant(request, actor, employee)
    request.app.state.auth_service.save_employee(employee, payload.password.get_secret_value(), actor.employee_id)
    request.app.state.audit_service.record("employee_created", actor.employee_id,
        {"decision": "allow", "action": "administer", "resource_type": "employee",
         "resource_id": employee.employee_id, "court_unit": employee.court_unit})
    return _profile(employee)


@router.get("/{employee_id}")
def get_employee(employee_id: str, request: Request,
                 actor: Employee = Depends(get_current_employee)):
    return _profile(_target(request, actor, employee_id))


@router.patch("/{employee_id}")
def change_employee(employee_id: str, payload: EmployeeChange, request: Request,
                    actor: Employee = Depends(get_current_employee)):
    target = _target(request, actor, employee_id)
    changes = payload.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise HTTPException(422, "Identity fields cannot be null")
    if not changes:
        return _profile(target)
    if employee_id == actor.employee_id and set(changes) & {"status", "roles", "primary_section", "classification_ceiling", "assignments"}:
        raise HTTPException(422, "Use another authorized administrator to change your own authority")
    if "assignments" in changes:
        changes["assignments"] = [Assignment(**item) for item in changes["assignments"]]
    updated = replace(target, **changes)
    _validate_grant(request, actor, updated)
    request.app.state.auth_service.save_employee(updated, actor_employee_id=actor.employee_id)
    request.app.state.session_service.revoke_employee(employee_id)
    request.app.state.audit_service.record("employee_changed", actor.employee_id,
        {"decision": "allow", "action": "administer", "resource_type": "employee",
         "resource_id": employee_id, "changed_fields": sorted(changes), "sessions_revoked": True})
    return _profile(updated)


@router.post("/{employee_id}/revoke-sessions")
def revoke_employee_sessions(employee_id: str, request: Request,
                             actor: Employee = Depends(get_current_employee)):
    _target(request, actor, employee_id)
    request.app.state.session_service.revoke_employee(employee_id)
    request.app.state.audit_service.record("employee_sessions_revoked", actor.employee_id,
        {"decision": "allow", "action": "administer", "resource_type": "employee", "resource_id": employee_id})
    return {"status": "revoked"}
