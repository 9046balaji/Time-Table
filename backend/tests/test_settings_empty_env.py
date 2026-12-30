import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.configure import SystemSettingsPayload


pytestmark = pytest.mark.no_db
TEST_SECRET_KEY = "test-only-settings-secret-key-long-enough-123456"


@pytest.fixture(autouse=True)
def provide_test_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)


def test_empty_allowed_origins_environment_uses_default(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "")

    settings = Settings(_env_file=None)

    assert "http://localhost" in settings.ALLOWED_ORIGINS
    assert "http://localhost:3000" in settings.ALLOWED_ORIGINS
    assert all("vignan" not in origin.lower() for origin in settings.ALLOWED_ORIGINS)


def test_allowed_origins_environment_still_accepts_json(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", '["https://example.test"]')

    settings = Settings(_env_file=None)

    assert settings.ALLOWED_ORIGINS == ["https://example.test"]


def test_secret_key_is_required(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("unsupported", [
    {"academic_policies": {"max_daily_classes": 9}},
    {"solver_config": {"timeout_seconds": 9999}},
    {"soft_constraint_weights": {"SC-01": 100}},
    {"webhooks": {"slack_webhook_url": "https://example.test/hook"}},
    {"whatsapp": {"auto_cascade_timeout_mins": 3}},
    {"exam": {"morning_shift": "08:00-10:00"}},
    {"maintenance": {"blackout": []}},
    {"theme": {"watermark_text": "Tenant override"}},
])
def test_settings_endpoint_payload_rejects_policy_and_unwired_categories(unsupported):
    with pytest.raises(ValidationError):
        SystemSettingsPayload.model_validate(unsupported)


def test_coordinator_profile_payload_rejects_unknown_fields_and_oversized_values():
    with pytest.raises(ValidationError):
        SystemSettingsPayload.model_validate({"profile": {"role": "ADMIN"}})
    with pytest.raises(ValidationError):
        SystemSettingsPayload.model_validate({"profile": {"name": "x" * 121}})
