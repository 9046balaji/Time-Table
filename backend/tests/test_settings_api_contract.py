import pytest
from fastapi import HTTPException

from app.api.v1.configure import get_system_settings, update_system_settings
from app.core.auth import require_roles
from app.schemas.configure import SystemSettingsPayload


pytestmark = pytest.mark.no_db


class _SettingsService:
    async def get_system_settings(self):
        return {
            "profile": {"name": "Coordinator"},
            "webhooks": {"slack_webhook_url": "https://example.invalid/secret"},
            "solver_config": {"timeout_seconds": 9999},
        }

    async def save_system_settings(self, payload):
        return {**self.get_settings(), **payload}

    @staticmethod
    def get_settings():
        return {
            "profile": {"name": "Coordinator"},
            "webhooks": {"slack_webhook_url": "https://example.invalid/secret"},
            "solver_config": {"timeout_seconds": 9999},
        }


@pytest.mark.asyncio
async def test_settings_api_only_returns_profile_and_does_not_echo_legacy_secrets():
    service = _SettingsService()
    assert await get_system_settings(service=service, _actor={"role": "ADMIN"}) == {
        "profile": {"name": "Coordinator"}
    }

    result = await update_system_settings(
        payload=SystemSettingsPayload(profile={"name": "Updated Coordinator"}),
        expected_revision=None,
        service=service,
        _actor={"role": "ADMIN"},
    )
    assert result == {"profile": {"name": "Updated Coordinator"}}


def test_settings_admin_gate_rejects_faculty_and_students():
    verify_admin = require_roles(["ADMIN"])
    assert verify_admin(current_user={"role": "ADMIN"})["role"] == "ADMIN"
    assert verify_admin(current_user={"role": "SUPER_ADMIN"})["role"] == "SUPER_ADMIN"

    for role in ("FACULTY", "STUDENT"):
        with pytest.raises(HTTPException) as exc:
            verify_admin(current_user={"role": role})
        assert exc.value.status_code == 403
