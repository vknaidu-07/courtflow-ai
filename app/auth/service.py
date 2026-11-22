from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

from app.audit.service import AuditService
from app.identity.models import Employee
from app.repositories.protocols import EmployeeRepository


class AuthService:
    def __init__(
        self,
        audit: AuditService,
        employee_repository: EmployeeRepository | None = None,
    ) -> None:
        self.password_hasher = PasswordHasher()
        self.audit = audit
        self.employee_repository = employee_repository
        self.employees: dict[str, tuple[Employee, str]] = {}
        self.failures: dict[str, tuple[int, datetime]] = {}

    def get_employee(self, employee_id: str) -> Employee | None:
        if self.employee_repository is not None:
            return self.employee_repository.get(employee_id)
        record = self.employees.get(employee_id)
        return record[0] if record else None

    def add_employee(self, employee: Employee, password: str) -> None:
        self.employees[employee.employee_id] = (
            employee,
            self.password_hasher.hash(password),
        )
        if self.employee_repository is not None:
            self.employee_repository.save(employee, self.employees[employee.employee_id][1])

    def authenticate(self, employee_id: str, password: str) -> Employee | None:
        now = datetime.now(timezone.utc)
        failure = self.failures.get(employee_id)
        if failure and failure[1] > now:
            self.audit.record("login_failure", None, {"reason": "backoff"})
            return None
        record = self.employees.get(employee_id)
        employee = (
            self.employee_repository.get(employee_id)
            if self.employee_repository is not None
            else (record[0] if record else None)
        )
        password_hash = (
            self.employee_repository.get_password_hash(employee_id)
            if self.employee_repository is not None
            else (record[1] if record else None)
        )
        if not employee or not password_hash:
            self._record_failure(employee_id, now)
            return None
        if employee.status != "active":
            self._record_failure(employee_id, now)
            return None
        try:
            self.password_hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError):
            self._record_failure(employee_id, now)
            return None
        self.failures.pop(employee_id, None)
        self.audit.record("login_success", employee_id, {})
        return employee

    def _record_failure(self, employee_id: str, now: datetime) -> None:
        attempts = self.failures.get(employee_id, (0, now))[0] + 1
        delay = min(300, 2 ** min(attempts, 8))
        self.failures[employee_id] = (attempts, now + timedelta(seconds=delay))
        self.audit.record("login_failure", None, {"reason": "invalid credentials"})

    def save_employee(self, employee: Employee, password: str | None = None,
                      actor_employee_id: str | None = None) -> None:
        if password is not None:
            password_hash = self.password_hasher.hash(password)
        elif self.employee_repository is not None:
            password_hash = self.employee_repository.get_password_hash(employee.employee_id)
        else:
            existing = self.employees.get(employee.employee_id)
            password_hash = existing[1] if existing else None
        if not password_hash:
            raise ValueError("A password is required for a new employee")
        if self.employee_repository is not None:
            self.employee_repository.save(employee, password_hash, actor_employee_id,
                                          update_password=password is not None)
        self.employees[employee.employee_id] = (employee, password_hash)
