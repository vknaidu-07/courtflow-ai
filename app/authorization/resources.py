"""Shared resource decisions for HTTP handlers; no document content in audit."""

from app.errors import AuthorizationError


def resource_decision(request, employee, record, resource_type="file", action="read"):
    owner = record.get("owner_id")
    # Legacy records may resolve court from their verified owner, never the caller.
    owner_profile = request.app.state.auth_service.get_employee(owner) if owner else None
    court = record.get("court_unit")
    if court is None:
        court = owner_profile.court_unit if owner_profile else ""
    return request.app.state.policy_engine.evaluate(
        employee, action, resource_owner_id=owner or "unavailable",
        resource_section=record.get("section"), resource_type=resource_type,
        resource_id=record.get("id"), resource_court_unit=court,
        resource_classification=record.get("classification", "INTERNAL"),
        resource_access_scope=record.get("access_scope", "owner"),
    )


def require_resource(request, employee, record, resource_type="file", action="read"):
    if not resource_decision(request, employee, record, resource_type, action).allowed:
        raise AuthorizationError
