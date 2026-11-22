"""P12 regression for tenant-isolated system settings reads and writes."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.institution import Institution
from app.models.system_setting import SystemSetting
from app.services.configure_service import ConfigureService


async def test_system_settings_read_write_are_isolated_a_b_a(async_test_engine, monkeypatch):
    """A→B→A through one process must retain independent tenant settings."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    monkeypatch.setattr(ConfigureService, "_SETTINGS_CACHE_BY_TENANT", {})
    sessions = async_sessionmaker(async_test_engine, expire_on_commit=False, class_=AsyncSession)
    async with sessions() as db:
        db.info["institution_id"] = 1
        db.add(Institution(
            id=2,
            name="Synthetic Meridian Technical Institute",
            short_name="MERIDIAN_TEST",
            domain="meridian.invalid",
            timezone="Asia/Kathmandu",
            working_days=["MON", "TUE", "WED", "THU", "FRI"],
            daily_periods=6,
            period_duration_minutes=45,
        ))
        await db.commit()

        service = ConfigureService(db)
        db.info["institution_id"] = 1
        tenant_a_written = await service.save_system_settings({
            "profile": {"name": "Existing tenant A coordinator"},
            "solver_config": {"timeout_seconds": 73},
            "theme": {"watermark_text": "TENANT_A_ONLY"},
        })
        assert tenant_a_written["profile"]["name"] == "Existing tenant A coordinator"

        db.info["institution_id"] = 2
        tenant_b_written = await service.save_system_settings({
            "profile": {"name": "Meridian synthetic coordinator"},
            "solver_config": {"timeout_seconds": 19},
            "theme": {"watermark_text": "MERIDIAN_ONLY"},
        })
        assert tenant_b_written["profile"]["name"] == "Meridian synthetic coordinator"

        tenant_b_read = await service.get_system_settings()
        assert tenant_b_read["profile"]["name"] == "Meridian synthetic coordinator"
        assert tenant_b_read["solver_config"]["timeout_seconds"] == 19
        assert tenant_b_read["theme"]["watermark_text"] == "MERIDIAN_ONLY"
        tenant_b_read["profile"]["name"] = "Mutated response copy"
        assert ConfigureService._DEFAULT_SETTINGS["profile"]["name"] == "Timetable Coordinator"

        db.info["institution_id"] = 1
        tenant_a_read = await service.get_system_settings()
        assert tenant_a_read["profile"]["name"] == "Existing tenant A coordinator"
        assert tenant_a_read["solver_config"]["timeout_seconds"] == 73
        assert tenant_a_read["theme"]["watermark_text"] == "TENANT_A_ONLY"

        rows = (await db.execute(select(SystemSetting).where(
            SystemSetting.institution_id.in_([1, 2]),
            SystemSetting.key == "global_settings",
        ))).scalars().all()
        by_tenant = {int(row.institution_id): row.value for row in rows}
        assert set(by_tenant) == {1, 2}
        assert by_tenant[1]["profile"]["name"] == "Existing tenant A coordinator"
        assert by_tenant[2]["profile"]["name"] == "Meridian synthetic coordinator"
        assert set(ConfigureService._SETTINGS_CACHE_BY_TENANT) == {1, 2}
        assert ConfigureService._SETTINGS_CACHE_BY_TENANT[1]["profile"]["name"] == "Existing tenant A coordinator"
        assert ConfigureService._SETTINGS_CACHE_BY_TENANT[2]["profile"]["name"] == "Meridian synthetic coordinator"
