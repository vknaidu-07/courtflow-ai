import importlib

from app.config import Settings
from app.database import InMemoryDatabase
from app.providers.mock import MockProvider
from app.providers.openai_compatible import OpenAICompatibleProvider


def configure(monkeypatch):
    main = importlib.import_module("app.main")
    settings = Settings(
        _env_file=None, APP_ENV="development", DEMO_MODE=True, FREE_LLM_API_KEY="synthetic-key",
        FREE_LLM_BASE_URL="http://localhost:31415/v1", FREE_LLM_MODEL="auto",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_database", InMemoryDatabase)
    return main


def test_runtime_uses_configured_ai_with_in_memory_persistence(monkeypatch):
    main = configure(monkeypatch)
    app = main.create_app()
    assert isinstance(app.state.provider, OpenAICompatibleProvider)
    assert app.state.provider.model == "auto"


def test_explicit_offline_database_does_not_contact_configured_ai(monkeypatch):
    main = configure(monkeypatch)
    assert isinstance(main.create_app(InMemoryDatabase()).state.provider, MockProvider)


def test_explicit_provider_has_priority(monkeypatch):
    main = configure(monkeypatch)
    provider = MockProvider()
    assert main.create_app(provider=provider).state.provider is provider
