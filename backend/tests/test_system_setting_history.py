import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.models.institution import Institution
from app.models.system_setting import SystemSetting
from app.models.system_setting_revision import SystemSettingRevision
from app.services.configure_service import ConfigureService


@pytest.mark.asyncio
async def test_profile_revision_history_rollback_is_append_only_and_preserves_other_settings(async_db_session):
    service = ConfigureService(async_db_session)
    async_db_session.info["master_data_actor"] = "admin-1"

    await service.save_system_settings({"profile": {"name": "Initial"}})
    await service.save_system_settings({"profile": {"name": "Revised"}})
    history = await service.get_system_settings_history()
    assert history["integrity_verified"] is True
    assert [entry["revision"] for entry in reversed(history["entries"])] == [0, 1, 2]
    assert history["entries"][0]["actor_id"] == "admin-1"

    # Legacy values can coexist in storage without entering snapshots and survive rollback.
    setting_result = await async_db_session.execute(
        select(SystemSetting).where(SystemSetting.institution_id == 1, SystemSetting.key == "global_settings")
    )
    setting = setting_result.scalar_one()
    setting.value["webhooks"] = {"secret": "preserve-me"}
    await async_db_session.commit()

    result = await service.rollback_system_settings(
        target_revision=1,
        expected_revision=2,
        reason="Restore approved coordinator profile",
        actor_id="admin-2",
    )
    assert result["revision"] == 3
    assert result["profile"]["name"] == "Initial"
    latest = await service.get_system_settings_history()
    assert latest["current_revision"] == 3
    assert latest["entries"][0]["action"] == "ROLLBACK"
    assert latest["entries"][0]["source_revision"] == 1
    assert latest["entries"][0]["actor_id"] == "admin-2"

    with pytest.raises(ConflictException):
        await service.save_system_settings(
            {"profile": {"name": "Lost update"}}, expected_revision=2
        )

    current = await service.get_system_settings()
    assert current["webhooks"]["secret"] == "preserve-me"
    rows = (await async_db_session.execute(select(SystemSettingRevision))).scalars().all()
    assert len(rows) == 4


@pytest.mark.asyncio
async def test_history_and_rollback_are_tenant_scoped_and_use_revision_occ(async_db_session):
    service = ConfigureService(async_db_session)
    await service.save_system_settings({"profile": {"name": "Tenant One"}})

    async_db_session.add(Institution(
        id=2,
        name="Second Test Institution",
        short_name="SECOND",
        domain="second.test",
    ))
    await async_db_session.commit()
    async_db_session.info["institution_id"] = 2
    other = ConfigureService(async_db_session)
    assert (await other.get_system_settings_history())["entries"] == []

    with pytest.raises(ConflictException):
        await other.rollback_system_settings(
            target_revision=0,
            expected_revision=1,
            reason="Attempt cross-tenant rollback",
        )
    async_db_session.info["institution_id"] = 1
    assert (await service.get_system_settings_history())["current_revision"] == 1

    async_db_session.info["institution_id"] = 1
    with pytest.raises(ConflictException):
        await service.rollback_system_settings(
            target_revision=0,
            expected_revision=0,
            reason="Stale revision rollback",
        )
    with pytest.raises(ResourceNotFoundException):
        await service.rollback_system_settings(
            target_revision=999,
            expected_revision=1,
            reason="Unknown revision rollback",
        )


def test_settings_history_route_admin_gate():
    from fastapi import HTTPException
    from app.core.auth import require_roles

    verify_admin = require_roles(["ADMIN"])
    assert verify_admin(current_user={"role": "ADMIN"})["role"] == "ADMIN"
    with pytest.raises(HTTPException) as exc:
        verify_admin(current_user={"role": "FACULTY"})
    assert exc.value.status_code == 403
