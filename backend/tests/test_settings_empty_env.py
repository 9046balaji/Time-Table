import pytest
from pydantic import ValidationError

from app.core.config import Settings


pytestmark = pytest.mark.no_db
TEST_SECRET_KEY = "test-only-settings-secret-key-long-enough-123456"


@pytest.fixture(autouse=True)
def provide_test_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)


def test_empty_allowed_origins_environment_uses_default(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "")

    settings = Settings(_env_file=None)

    assert "http://localhost" in settings.ALLOWED_ORIGINS
    assert "https://timetable.vignan.ac.in" in settings.ALLOWED_ORIGINS


def test_allowed_origins_environment_still_accepts_json(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", '["https://example.test"]')

    settings = Settings(_env_file=None)

    assert settings.ALLOWED_ORIGINS == ["https://example.test"]


def test_secret_key_is_required(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
