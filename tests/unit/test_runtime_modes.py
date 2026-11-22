import importlib
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import InMemoryDatabase
from app.providers.base import UnavailableProvider
from app.providers.mock import MockProvider


def configure(monkeypatch, **overrides):
    values = dict(APP_ENV="development", DEMO_MODE=False, AI_PROVIDER="live",
                  DATABASE_URL=None, FREE_LLM_API_KEY=None, FREE_LLM_BASE_URL=None)
    values.update(overrides)
    settings = Settings(_env_file=None, **values)
    main = importlib.import_module("app.main")
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_database", InMemoryDatabase)
    return main


def test_runtime_requires_database_or_explicit_demo(monkeypatch):
    main = configure(monkeypatch)
    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        main.create_app()


@pytest.mark.parametrize("app_env", ["development", "simulation", "production"])
def test_database_outage_closes_pool_and_never_falls_back(monkeypatch, app_env):
    main = configure(monkeypatch, APP_ENV=app_env,
                     DATABASE_URL="postgresql://synthetic:secret@localhost/synthetic")
    closed = []

    class FailedDatabase:
        def __init__(self, url):
            self.pool = self

        @contextmanager
        def connection(self, timeout):
            assert timeout == 2.0
            raise RuntimeError("sensitive-connection-details")
            yield

        def close(self):
            closed.append(True)

    monkeypatch.setattr(main, "PostgresDatabase", FailedDatabase)
    monkeypatch.setattr(main, "get_database", lambda: pytest.fail("Silent fallback used"))
    with pytest.raises(RuntimeError, match="startup stopped") as error:
        main.create_app()
    assert "sensitive" not in str(error.value)
    assert closed == [True]


@pytest.mark.parametrize("mode", [{"DEMO_MODE": True}, {"AI_PROVIDER": "mock"}])
def test_production_refuses_demo_or_mock(monkeypatch, mode):
    main = configure(monkeypatch, APP_ENV="production",
                     DATABASE_URL="postgresql://localhost/synthetic", **mode)
    with pytest.raises(RuntimeError, match="Production cannot"):
        main.create_app()


def test_mock_requires_explicit_demo(monkeypatch):
    main = configure(monkeypatch, AI_PROVIDER="mock")
    with pytest.raises(RuntimeError, match="Mock AI requires"):
        main.create_app()


def test_demo_can_explicitly_select_mock_and_reports_it(monkeypatch):
    main = configure(monkeypatch, DEMO_MODE=True, AI_PROVIDER="mock")
    app = main.create_app()
    assert isinstance(app.state.provider, MockProvider)
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "status": "ok", "demo_mode": True, "storage": "memory", "provider": "mock",
        }


def test_missing_credentials_never_silently_select_mock(monkeypatch):
    main = configure(monkeypatch, DEMO_MODE=True)
    app = main.create_app()
    assert isinstance(app.state.provider, UnavailableProvider)
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "degraded"


@pytest.mark.asyncio
async def test_runtime_owned_pool_closes_on_shutdown(monkeypatch):
    main = configure(monkeypatch, DATABASE_URL="postgresql://localhost/synthetic")
    closed = []

    class OwnedDatabase(InMemoryDatabase):
        def __init__(self, url):
            super().__init__()
            self.pool = self

        @contextmanager
        def connection(self, timeout):
            yield

        def close(self):
            closed.append(True)

        def check_runtime(self, connection, environment):
            assert environment == "development"

    monkeypatch.setattr(main, "PostgresDatabase", OwnedDatabase)
    # Repository constructors do not need a real connection for this lifecycle test.
    app = main.create_app()
    async with app.router.lifespan_context(app):
        assert closed == []
    assert closed == [True]
