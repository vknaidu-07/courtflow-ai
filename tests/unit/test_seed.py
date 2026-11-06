import pytest

from scripts.seed_simulation import seed


def test_seed_refuses_non_simulation(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(RuntimeError, match="APP_ENV=simulation"):
        seed()
