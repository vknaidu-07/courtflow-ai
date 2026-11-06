from datetime import datetime, timezone
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InMemoryDatabase:
    """List-backed repository used exclusively by offline unit tests."""

    def __init__(self) -> None:
        self.collections: dict[str, list[dict[str, Any]]] = {}

    def collection(self, name: str) -> list[dict[str, Any]]:
        return self.collections.setdefault(name, [])


_database = InMemoryDatabase()


def get_database() -> InMemoryDatabase:
    return _database
