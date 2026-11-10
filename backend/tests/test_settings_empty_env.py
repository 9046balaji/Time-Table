import pytest

from app.core.config import Settings


pytestmark = pytest.mark.no_db


def test_empty_allowed_origins_environment_uses_default(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "")

    settings = Settings(_env_file=None)

    assert "http://localhost" in settings.ALLOWED_ORIGINS
    assert "https://timetable.vignan.ac.in" in settings.ALLOWED_ORIGINS


def test_allowed_origins_environment_still_accepts_json(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", '["https://example.test"]')

    settings = Settings(_env_file=None)

    assert settings.ALLOWED_ORIGINS == ["https://example.test"]
