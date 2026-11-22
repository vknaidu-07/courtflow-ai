import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.config import Settings
from app.clock import Clock, SystemClock
from app.database import InMemoryDatabase
from app.repositories.protocols import SessionRepository


@dataclass
class Session:
    token_hash: str
    employee_id: str
    expires_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None = None


def _hash_token(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SessionService:
    def __init__(
        self,
        database: InMemoryDatabase | None,
        settings: Settings,
        repository: SessionRepository | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.sessions: dict[str, Session] = {}
        self.settings = settings
        self.repository = repository
        self.clock = clock or SystemClock()

    def create(self, employee_id: str) -> str:
        raw = secrets.token_urlsafe(32)
        now = self.clock.now()
        token_hash = _hash_token(raw)
        session = Session(
            token_hash,
            employee_id,
            now + timedelta(minutes=self.settings.session_ttl_minutes),
            now,
        )
        self.sessions[token_hash] = session
        if self.repository is not None:
            self.repository.create(employee_id, token_hash, now, session.expires_at)
        return raw

    def resolve(self, raw: str) -> Session | None:
        token_hash = _hash_token(raw)
        session = self.sessions.get(token_hash)
        # Refresh persisted state on every request so another worker's revocation
        # cannot be defeated by this process's session cache.
        if self.repository is not None:
            record = self.repository.get(token_hash)
            session = None
            if record is not None:
                session = Session(
                    token_hash,
                    record["employee_id"],
                    record["expires_at"],
                    record["last_seen_at"],
                    record["revoked_at"],
                )
        if not session or session.revoked_at:
            return None
        now = self.clock.now()
        if now >= session.expires_at or now - session.last_seen_at > timedelta(
            minutes=self.settings.session_idle_timeout_minutes
        ):
            return None
        session.last_seen_at = now
        if self.repository is not None:
            self.repository.touch(token_hash, now)
        return session

    def revoke(self, raw: str) -> None:
        token_hash = _hash_token(raw)
        session = self.sessions.get(token_hash)
        now = self.clock.now()
        if self.repository is not None:
            self.repository.revoke(token_hash, now)
        if session:
            session.revoked_at = now

    def revoke_employee(self, employee_id: str) -> None:
        now = self.clock.now()
        if self.repository is not None:
            self.repository.revoke_employee(employee_id, now)
        for session in self.sessions.values():
            if session.employee_id == employee_id:
                session.revoked_at = now
