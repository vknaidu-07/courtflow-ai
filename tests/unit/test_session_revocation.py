from datetime import datetime, timezone

from app.auth.sessions import SessionService
from app.config import Settings
from app.database import InMemoryDatabase


class SharedSessions:
    def __init__(self):
        self.records = {}

    def create(self, employee_id, token_hash, created_at, expires_at):
        self.records[token_hash] = dict(employee_id=employee_id, last_seen_at=created_at,
                                       expires_at=expires_at, revoked_at=None)

    def get(self, token_hash):
        return self.records.get(token_hash)

    def touch(self, token_hash, when):
        self.records[token_hash]["last_seen_at"] = when

    def revoke(self, token_hash, when):
        self.records[token_hash]["revoked_at"] = when

    def revoke_employee(self, employee_id, when):
        for record in self.records.values():
            if record["employee_id"] == employee_id:
                record["revoked_at"] = when


def test_revocation_in_another_worker_invalidates_cached_token():
    repository = SharedSessions()
    settings = Settings(_env_file=None, APP_ENV="development")
    first = SessionService(InMemoryDatabase(), settings, repository)
    second = SessionService(InMemoryDatabase(), settings, repository)
    token = first.create("SYNTHETIC")
    assert first.resolve(token) is not None
    second.revoke_employee("SYNTHETIC")
    assert first.resolve(token) is None


def test_deleted_persisted_session_does_not_survive_in_cache():
    repository = SharedSessions()
    settings = Settings(_env_file=None, APP_ENV="development")
    service = SessionService(InMemoryDatabase(), settings, repository)
    token = service.create("SYNTHETIC")
    repository.records.clear()
    assert service.resolve(token) is None
