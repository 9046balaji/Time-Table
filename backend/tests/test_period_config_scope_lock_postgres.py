"""PostgreSQL-only acceptance for empty-calendar advisory lock contention.

This test requires a dedicated synthetic database exposed on loopback port
16433. It is intentionally separate from the routed master-data harness,
which restores a database clone.
"""
from __future__ import annotations

import asyncio
import os
from datetime import time
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import reset_current_institution_id, set_current_institution_id
from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.base import BaseModel
from app.models.campus import CalendarShift
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig
from app.models.time_slot import TimeSlot
from app.schemas.multi_campus import PeriodConfigSlotInput
from app.schemas.institutional_configure import TimeSlotCreate
from app.services import institutional_configure_service as institutional_service_module
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.services.period_config_scope_lock import lock_period_config_scope
from app.services import seed_service as seed_service_module
from app.services.configure_service import ConfigureService
from app.services.seed_service import SeedService


DATABASE_URL = os.getenv("PERIOD_CONFIG_TEST_POSTGRES_URL") or os.getenv("MASTER_TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(not DATABASE_URL, reason="Synthetic isolated PostgreSQL URL not supplied"),
]


async def _assert_isolated_postgres_target(url: str) -> None:
    parsed = make_url(url)
    master_port = int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
    is_dedicated = (
        parsed.host in {"127.0.0.1", "localhost"}
        and parsed.port == 16433
        and parsed.database == "period_config_test"
        and parsed.username == "period_lock_test"
    )
    is_disposable_master = (
        parsed.host in {"127.0.0.1", "localhost"}
        and parsed.port == master_port
        and parsed.database == "master_test"
        and parsed.username == "codex"
    )
    assert parsed.drivername == "postgresql+asyncpg" and (is_dedicated or is_disposable_master), (
        "Only the dedicated synthetic period-config or disposable master database is allowed."
    )
    if is_disposable_master:
        from pathlib import Path
        from alembic import command
        from alembic.config import Config
        from app.core.config import settings

        settings.DATABASE_URL = url
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        await asyncio.to_thread(command.upgrade, config, "head")


@pytest.mark.asyncio
async def test_transaction_scope_lock_serializes_empty_calendar_writers():
    assert DATABASE_URL is not None
    await _assert_isolated_postgres_target(DATABASE_URL)

    engine = create_async_engine(DATABASE_URL, pool_size=3, max_overflow=0)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    institution_id = 90817263
    academic_year_id = 90817264
    shift_code = "SYNTHETIC_LOCK_ACCEPTANCE"
    first = sessions()
    second = sessions()
    waiter: asyncio.Task[None] | None = None
    try:
        await first.begin()
        await lock_period_config_scope(
            first, institution_id, academic_year_id, shift_code
        )

        await second.begin()
        waiter = asyncio.create_task(
            lock_period_config_scope(
                second, institution_id, academic_year_id, shift_code
            )
        )
        completed, _ = await asyncio.wait({waiter}, timeout=0.2)
        assert not completed, "A second transaction bypassed the scope lock."

        await first.commit()
        await asyncio.wait_for(waiter, timeout=5)
        await second.commit()

        async with sessions() as probe:
            async with probe.begin():
                resource_key = (
                    f"period-config-scope:{institution_id}:"
                    f"{academic_year_id}:{shift_code}"
                )
                released = await probe.scalar(
                    text(
                        "SELECT pg_try_advisory_xact_lock("
                        "hashtextextended(:resource_key, 0))"
                    ),
                    {"resource_key": resource_key},
                )
                assert released is True, "The transaction-scoped lock was not released."
    finally:
        if waiter is not None and not waiter.done():
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        if first.in_transaction():
            await first.rollback()
        if second.in_transaction():
            await second.rollback()
        await first.close()
        await second.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_seed_and_editor_share_global_break_scope_lock(monkeypatch):
    """An explicit PostgreSQL seed cannot race an editor-created global break."""
    assert DATABASE_URL is not None
    await _assert_isolated_postgres_target(DATABASE_URL)

    engine = create_async_engine(DATABASE_URL, pool_size=3, max_overflow=0)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    run_token = uuid4().hex[:10].upper()
    tenant_id = 1_000_000_000 + int(run_token[:7], 16)
    tables = [Institution.__table__, AcademicYear.__table__, TimeSlot.__table__]
    seed_lock_acquired = asyncio.Event()
    editor_lock_attempted = asyncio.Event()
    release_seed = asyncio.Event()
    real_lock = lock_period_config_scope

    async def seed_lock(db, institution_id, academic_year_id, shift_code):
        await real_lock(db, institution_id, academic_year_id, shift_code)
        seed_lock_acquired.set()
        await release_seed.wait()

    async def editor_lock(db, institution_id, academic_year_id, shift_code):
        editor_lock_attempted.set()
        await real_lock(db, institution_id, academic_year_id, shift_code)

    async def no_cache_invalidation(*_args, **_kwargs):
        return None

    monkeypatch.setattr(seed_service_module, "lock_period_config_scope", seed_lock)
    monkeypatch.setattr(institutional_service_module, "lock_period_config_scope", editor_lock)
    monkeypatch.setattr(ConfigureService, "_invalidate_entity_caches", staticmethod(no_cache_invalidation))

    async with engine.begin() as connection:
        await connection.run_sync(
            lambda sync_connection: BaseModel.metadata.create_all(
                sync_connection, tables=tables
            )
        )

    setup_token = set_current_institution_id(tenant_id)
    try:
        async with sessions() as setup:
            setup.add(Institution(
                id=tenant_id,
                name=f"Synthetic break lock {run_token}",
                short_name=f"BRK_{run_token}",
                working_days=["MON"],
                daily_periods=8,
                period_duration_minutes=50,
                morning_start=time(8, 15),
                is_active=True,
            ))
            await setup.commit()
    finally:
        reset_current_institution_id(setup_token)

    seed_session = sessions()
    seed_task: asyncio.Task[dict[tuple[str, int], int]] | None = None
    editor_task: asyncio.Task[Exception | str] | None = None
    seed_token = set_current_institution_id(tenant_id)
    try:
        await seed_session.begin()

        async def seed_calendar():
            return await SeedService._ensure_default_time_slots(seed_session, tenant_id)

        seed_task = asyncio.create_task(seed_calendar())
        await asyncio.wait_for(seed_lock_acquired.wait(), timeout=5)

        async def create_overlapping_break():
            async with sessions() as editor:
                token = set_current_institution_id(tenant_id)
                try:
                    return await InstitutionalConfigureService(editor).create_time_slot(
                        TimeSlotCreate(
                            academic_year_id=None,
                            shift_code="REGULAR",
                            day="MON",
                            period=None,
                            slot_label="SYNTHETIC OVERLAP",
                            start_time="10:00",
                            end_time="10:05",
                            is_blocked=True,
                        )
                    )
                except ConflictException as exc:
                    await editor.rollback()
                    return exc
                finally:
                    reset_current_institution_id(token)

        editor_task = asyncio.create_task(create_overlapping_break())
        await asyncio.wait_for(editor_lock_attempted.wait(), timeout=5)
        await asyncio.sleep(0.1)
        assert editor_task is not None
        assert not editor_task.done(), "The editor passed the seed's tenant/year/shift transaction lock."

        release_seed.set()
        slot_map = await asyncio.wait_for(seed_task, timeout=10)
        assert len(slot_map) == 48
        await seed_session.commit()
        editor_outcome = await asyncio.wait_for(editor_task, timeout=10)
        assert isinstance(editor_outcome, ConflictException)
        assert "overlaps" in str(editor_outcome).lower() or "already exists" in str(editor_outcome).lower()
    finally:
        release_seed.set()
        if seed_task is not None and not seed_task.done():
            seed_task.cancel()
            await asyncio.gather(seed_task, return_exceptions=True)
        if editor_task is not None and not editor_task.done():
            editor_task.cancel()
            await asyncio.gather(editor_task, return_exceptions=True)
        if seed_session.in_transaction():
            await seed_session.rollback()
        await seed_session.close()
        reset_current_institution_id(seed_token)

    async with sessions() as verify:
        breaks = list((await verify.execute(select(TimeSlot).where(
            TimeSlot.institution_id == tenant_id,
            TimeSlot.academic_year_id.is_(None),
            TimeSlot.shift_code == "REGULAR",
            TimeSlot.day == "MON",
            TimeSlot.period.is_(None),
        ))).scalars().all())
        assert len(breaks) == 2
        assert {row.slot_label for row in breaks} == {"TEA BREAK", "LUNCH BREAK"}

    await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_calendar_service_serializes_overlapping_writes_per_tenant():
    assert DATABASE_URL is not None
    await _assert_isolated_postgres_target(DATABASE_URL)

    engine = create_async_engine(DATABASE_URL, pool_size=4, max_overflow=0)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    run_token = uuid4().hex[:12].upper()
    tenant_a = 100_000_000 + int(run_token[:6], 16)
    tenant_b = 200_000_000 + int(run_token[6:], 16)
    year_number = 2198
    shift_a_code = f"LA_{run_token}"
    shift_b_code = f"LB_{run_token}"
    tables = [
        Institution.__table__,
        AcademicYear.__table__,
        CalendarShift.__table__,
        InstitutionPeriodConfig.__table__,
    ]
    try:
        async with engine.begin() as connection:
            await connection.run_sync(
                lambda sync_connection: BaseModel.metadata.create_all(
                    sync_connection, tables=tables
                )
            )

        tenant_token = set_current_institution_id(tenant_a)
        try:
            async with sessions() as session:
                session.add(
                    Institution(
                        id=tenant_a,
                        name=f"Synthetic lock tenant A {run_token}",
                        short_name=f"LOCKA_{run_token}",
                        domain=f"lock-a-{run_token.lower()}.synthetic.invalid",
                    )
                )
                await session.flush()
                session.add_all(
                    [
                        AcademicYear(
                            institution_id=tenant_a,
                            year=year_number,
                            semester=1,
                            label=f"A-{run_token}",
                        ),
                        CalendarShift(
                            institution_id=tenant_a,
                            academic_year_id=None,
                            code=shift_a_code,
                            name=f"Synthetic shift A {run_token}",
                            is_active=True,
                        ),
                    ]
                )
                await session.commit()
                year_a_id = (
                    await session.execute(
                        text("SELECT id FROM academic_years WHERE institution_id = :tenant"),
                        {"tenant": tenant_a},
                    )
                ).scalar_one()
        finally:
            reset_current_institution_id(tenant_token)

        tenant_token = set_current_institution_id(tenant_b)
        try:
            async with sessions() as session:
                session.add(
                    Institution(
                        id=tenant_b,
                        name=f"Synthetic lock tenant B {run_token}",
                        short_name=f"LOCKB_{run_token}",
                        domain=f"lock-b-{run_token.lower()}.synthetic.invalid",
                    )
                )
                await session.flush()
                session.add_all(
                    [
                        AcademicYear(
                            institution_id=tenant_b,
                            year=year_number,
                            semester=1,
                            label=f"B-{run_token}",
                        ),
                        CalendarShift(
                            institution_id=tenant_b,
                            academic_year_id=None,
                            code=shift_b_code,
                            name=f"Synthetic shift B {run_token}",
                            is_active=True,
                        ),
                    ]
                )
                await session.commit()
        finally:
            reset_current_institution_id(tenant_token)

        async def save_slot(period: int, start_hour: int, start_minute: int):
            async with sessions() as session:
                service = MultiCampusTimeGridService(session, institution_id=tenant_a)
                payload = PeriodConfigSlotInput(
                    academic_year_id=year_a_id,
                    shift_id=shift_a_code,
                    day="MON",
                    period=period,
                    slot_label=f"Synthetic P{period}",
                    start_time=f"{start_hour:02d}:{start_minute:02d}",
                    end_time="09:00",
                )
                try:
                    return await service.upsert_period_slot(payload)
                except ConflictException as exc:
                    await session.rollback()
                    return exc

        tenant_token = set_current_institution_id(tenant_a)
        try:
            outcomes = await asyncio.gather(
                save_slot(1, 8, 0),
                save_slot(2, 8, 30),
            )
        finally:
            reset_current_institution_id(tenant_token)
        saved = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
        conflicts = [outcome for outcome in outcomes if isinstance(outcome, ConflictException)]
        assert len(saved) == 1, f"Expected one committed synthetic slot; outcomes={outcomes!r}"
        assert len(conflicts) == 1
        assert "overlaps existing slot" in str(conflicts[0])

        async with sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT institution_id, academic_year_id, shift_id, day, period "
                        "FROM institution_period_config "
                        "WHERE institution_id = :tenant_id "
                        "AND academic_year_id = :year_id AND shift_id = :shift_id"
                    ),
                    {
                        "tenant_id": tenant_a,
                        "year_id": year_a_id,
                        "shift_id": shift_a_code,
                    },
                )
            ).all()
            assert len(rows) == 1
            assert tuple(rows[0]) == (
                tenant_a,
                year_a_id,
                shift_a_code,
                "MON",
                1 if saved[0].period == 1 else 2,
            )

            other_tenant = MultiCampusTimeGridService(session, institution_id=tenant_b)
            with pytest.raises(ConflictException, match="does not exist in this institution"):
                await other_tenant.upsert_period_slot(
                    PeriodConfigSlotInput(
                        academic_year_id=year_a_id,
                        shift_id=shift_a_code,
                        day="TUE",
                        period=1,
                        slot_label="Cross-tenant attempt",
                        start_time="10:00",
                        end_time="10:50",
                    )
                )
            await session.rollback()
    finally:
        await engine.dispose()
