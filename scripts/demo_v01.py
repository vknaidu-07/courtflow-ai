"""Run the V0.1 restricted-file acceptance scenario against a local app."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Assignment, Employee
from app.main import create_app


PASSWORD = "v01-demo-password"


def main() -> None:
    with TemporaryDirectory() as directory:
        app = create_app(InMemoryDatabase())
        app.state.file_service.storage_root = Path(directory)
        today = date.today()
        employees = [
            Employee("SIM-EMP005", "V. Prasad", "Junior Assistant", "Sri Venkateswara District Court", "Establishment", roles=["junior_assistant"]),
            Employee(
                "SIM-EMP006", "S. Madhavi", "Superintendent", "Sri Venkateswara District Court", "Accounts", roles=["superintendent"],
            ),
            Employee(
                "SIM-EMP004", "K. Anitha", "Senior Assistant", "Sri Venkateswara District Court",
                "Establishment",
                [Assignment("Accounts", today - timedelta(days=1), today + timedelta(days=30), True)],
                ["senior_assistant"],
            ),
        ]
        for employee in employees:
            app.state.auth_service.add_employee(employee, PASSWORD)
        filename = "v01-restricted-establishment.txt"
        (Path(directory) / filename).write_text(
            "SYNTHETIC — NOT AN OFFICIAL COURT RECORD\nSri Venkateswara District Court\n",
            encoding="utf-8",
        )
        app.state.file_service.files.append(
            {
                "id": "v01-restricted-establishment",
                "owner_id": "SIM-EMP005",
                "filename": filename,
                "storage_name": filename,
                "size": 72,
                "sha256": "0" * 64,
                "content_type": "text/plain",
                "section": "Establishment",
                "classification": "RESTRICTED",
                "synthetic": True,
            }
        )
        print("Employee    Designation         Active sections              Result  Audit IDs")
        print("-" * 88)
        with TestClient(app) as client:
            for employee in employees:
                response = client.post(
                    "/auth/login",
                    json={"employee_id": employee.employee_id, "password": PASSWORD},
                )
                if response.status_code != 200:
                    result = "DENIED"
                else:
                    result = "ALLOWED" if client.get(
                        "/files/v01-restricted-establishment/download"
                    ).status_code == 200 else "DENIED"
                events = [
                    event for event in app.state.audit_service.events
                    if event["employee_id"] == employee.employee_id
                    and event["event_type"] == "authorization_decision"
                ]
                audit_ids = ", ".join(event["_id"] for event in events) or "-"
                sections = ", ".join(sorted(employee.permitted_sections(today)))
                print(
                    f"{employee.employee_id:<11} {employee.designation:<20} "
                    f"{sections:<28} {result:<7} {audit_ids}"
                )
                client.post("/auth/logout")


if __name__ == "__main__":
    main()
