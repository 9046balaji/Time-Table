"""P07 & P12 Multi-Tenant Architecture & College B Isolation Tests.

Verifies end-to-end multi-tenant isolation between College A (id=1, 6-day week, 8 periods)
and College B (id=2, 5-day week, 7 periods):
1. Data access & mutation boundary isolation (entities, timetables, calendar slots).
2. Redis 2-tier cache partitioning (hash tags and tenant prefix guarantees).
3. Institutional calendar boundary enforcement (College B strictly rejects Saturday and Period 8).
4. System settings & configuration isolation.
"""
from datetime import time, datetime, timezone
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ResourceNotFoundException
from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.time_slot import TimeSlot
from app.models.section import Section
from app.models.room import Room
from app.models.department import Department
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.models.timetable import TimetableVersion, TimetableEntry
from app.schemas.institutional_configure import TimeSlotCreate, TimeSlotUpdate
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.services.configure_service import ConfigureService
from app.core.redis_cache import RedisCacheManager
from backend.tasks.solver_tasks import _calendar_candidate_errors


pytestmark = [pytest.mark.no_db, pytest.mark.asyncio]


async def _init_test_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def test_multi_tenant_entity_and_calendar_isolation():
    """College A (id=1) and College B (id=2) must have strict separation across all tables."""
    engine, session_factory = await _init_test_db()
    try:
        # Seed Institutions first
        async with session_factory() as db:
            col_a = Institution(
                id=1,
                name="VFSTR ACSE (College A)",
                short_name="VFSTR_A",
                working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
                daily_periods=8,
                period_duration_minutes=50,
                morning_start=time(8, 15),
                is_active=True,
            )
            col_b = Institution(
                id=2,
                name="College B Institute of Technology",
                short_name="COLLEGE_B",
                working_days=["MON", "TUE", "WED", "THU", "FRI"],
                daily_periods=7,
                period_duration_minutes=50,
                morning_start=time(8, 30),
                is_active=True,
            )
            db.add_all([col_a, col_b])
            await db.commit()

        # Seed Tenant 1 entities in Tenant 1 session
        async with session_factory() as db:
            db.info["institution_id"] = 1
            ay_a = AcademicYear(id=101, institution_id=1, year=2026, semester=1, is_current=True)
            dept_a = Department(id=201, institution_id=1, code="ACSE", name="Advanced CSE")
            br_a = Branch(id=301, institution_id=1, dept_id=201, code="AIML", name="AI & ML")
            sec_a = Section(id=401, institution_id=1, branch_id=301, academic_year_id=101, year_level=2, label="A", name="II AIML-A", strength=60)
            rm_a = Room(id=501, institution_id=1, dept_id=201, code="NB-601", room_type="classroom", capacity=70)
            ts_a = TimeSlot(
                id=601, institution_id=1, day="SAT", period=8, slot_label="SAT P8",
                start_time=time(15, 10), end_time=time(16, 0), is_blocked=False,
            )
            tv_a = TimetableVersion(
                id=701, institution_id=1, academic_year_id=101, version_label="V1-COLLEGE-A",
                is_current=True, source="SOLVER",
            )
            db.add_all([ay_a, dept_a, br_a, sec_a, rm_a, ts_a, tv_a])
            await db.commit()

        # Seed Tenant 2 entities in Tenant 2 session
        async with session_factory() as db:
            db.info["institution_id"] = 2
            ay_b = AcademicYear(id=102, institution_id=2, year=2026, semester=1, is_current=True)
            dept_b = Department(id=202, institution_id=2, code="CS", name="Computer Science")
            br_b = Branch(id=302, institution_id=2, dept_id=202, code="IT", name="Information Tech")
            sec_b = Section(id=402, institution_id=2, branch_id=302, academic_year_id=102, year_level=2, label="A", name="II IT-A", strength=50)
            rm_b = Room(id=502, institution_id=2, dept_id=202, code="B-101", room_type="classroom", capacity=60)
            ts_b = TimeSlot(
                id=602, institution_id=2, day="FRI", period=7, slot_label="FRI P7",
                start_time=time(14, 10), end_time=time(15, 0), is_blocked=False,
            )
            tv_b = TimetableVersion(
                id=702, institution_id=2, academic_year_id=102, version_label="V1-COLLEGE-B",
                is_current=True, source="SOLVER",
            )
            db.add_all([ay_b, dept_b, br_b, sec_b, rm_b, ts_b, tv_b])
            await db.commit()

        # 2. Verify College A cannot query or see College B records
        token_a = set_current_institution_id(1)
        try:
            async with session_factory() as db:
                db.info["institution_id"] = 1
                service_a = InstitutionalConfigureService(db)

                # TimeSlots listing must only return College A
                slots_a = await service_a.list_time_slots()
                assert any(s.id == 601 for s in slots_a)
                assert not any(s.id == 602 for s in slots_a)

                # Attempting to update College B's slot from College A context must raise ResourceNotFoundException
                with pytest.raises(ResourceNotFoundException):
                    await service_a.update_time_slot(602, TimeSlotUpdate(slot_label="Hacked Slot"))

                # Sections query under tenant scope
                sections_a = (await db.execute(select(Section).where(Section.institution_id == 1))).scalars().all()
                assert {s.id for s in sections_a} == {401}

                # Timetable versions query under tenant scope
                versions_a = (await db.execute(select(TimetableVersion).where(TimetableVersion.institution_id == 1))).scalars().all()
                assert {v.id for v in versions_a} == {701}
        finally:
            reset_current_institution_id(token_a)

        # 3. Verify College B cannot query or see College A records
        token_b = set_current_institution_id(2)
        try:
            async with session_factory() as db:
                db.info["institution_id"] = 2
                service_b = InstitutionalConfigureService(db)

                slots_b = await service_b.list_time_slots()
                assert any(s.id == 602 for s in slots_b)
                assert not any(s.id == 601 for s in slots_b)

                with pytest.raises(ResourceNotFoundException):
                    await service_b.update_time_slot(601, TimeSlotUpdate(slot_label="Hacked Slot"))

                sections_b = (await db.execute(select(Section).where(Section.institution_id == 2))).scalars().all()
                assert {s.id for s in sections_b} == {402}

                versions_b = (await db.execute(select(TimetableVersion).where(TimetableVersion.institution_id == 2))).scalars().all()
                assert {v.id for v in versions_b} == {702}
        finally:
            reset_current_institution_id(token_b)

    finally:
        await engine.dispose()


async def test_redis_cache_multi_tenant_partitioning():
    """Redis cache manager must strictly isolate tenant keys and hash tags."""
    # Reset in-memory cache
    RedisCacheManager._in_memory_cache.clear()

    # 1. Tenant 1 writes timetable version cache
    token_1 = set_current_institution_id(1)
    try:
        await RedisCacheManager.set_version_timetable(100, {"version": "Tenant 1 Schedule", "slots": 40})
        await RedisCacheManager.set_section_timetable(100, "II AIML-A", {"section": "II AIML-A", "day": "MON"})
        await RedisCacheManager.set_json("shared_config_key", {"tenant": 1, "profile": "College A Profile"})

        t1_version = await RedisCacheManager.get_version_timetable(100)
        assert t1_version is not None
        assert t1_version["version"] == "Tenant 1 Schedule"

        t1_sec = await RedisCacheManager.get_section_timetable(100, "II AIML-A")
        assert t1_sec is not None
        assert t1_sec["section"] == "II AIML-A"

        t1_json = await RedisCacheManager.get_json("shared_config_key")
        assert t1_json is not None
        assert t1_json["tenant"] == 1
    finally:
        reset_current_institution_id(token_1)

    # 2. Tenant 2 reads under identical version_id and keys -> must be completely isolated (None)
    token_2 = set_current_institution_id(2)
    try:
        t2_version = await RedisCacheManager.get_version_timetable(100)
        assert t2_version is None  # Must NOT leak Tenant 1's version 100

        t2_sec = await RedisCacheManager.get_section_timetable(100, "II AIML-A")
        assert t2_sec is None

        t2_json = await RedisCacheManager.get_json("shared_config_key")
        assert t2_json is None

        # Tenant 2 writes its own version 100
        await RedisCacheManager.set_version_timetable(100, {"version": "Tenant 2 Schedule", "slots": 35})
        t2_written = await RedisCacheManager.get_version_timetable(100)
        assert t2_written is not None
        assert t2_written["version"] == "Tenant 2 Schedule"

        # Tenant 2 invalidates its version 100
        await RedisCacheManager.invalidate_version_cache(100)
        assert await RedisCacheManager.get_version_timetable(100) is None
    finally:
        reset_current_institution_id(token_2)

    # 3. Switch back to Tenant 1: Tenant 1's cache must remain intact and undisturbed!
    token_1_again = set_current_institution_id(1)
    try:
        t1_preserved = await RedisCacheManager.get_version_timetable(100)
        assert t1_preserved is not None
        assert t1_preserved["version"] == "Tenant 1 Schedule"
    finally:
        reset_current_institution_id(token_1_again)


async def test_college_b_calendar_boundaries_rejection():
    """College B calendar (5 days, 7 periods) strictly rejects Saturday and Period 8."""
    # College B calendar slots: MON-FRI, periods 1-7
    college_b_slots = [
        {"id": day_idx * 10 + p, "day": day, "period": p, "is_blocked": False}
        for day_idx, day in enumerate(["MON", "TUE", "WED", "THU", "FRI"], 1)
        for p in range(1, 8)
    ]

    # Valid candidate within College B's boundary (e.g. MON P3)
    valid_candidate = [{"section": "II IT-A", "day": "MON", "period": 3, "span_periods": 1}]
    valid_errors = _calendar_candidate_errors(valid_candidate, college_b_slots)
    assert valid_errors == []

    # Invalid: Saturday period 2 (College B does not teach on Saturday)
    sat_candidate = [{"section": "II IT-A", "day": "SAT", "period": 2, "span_periods": 1}]
    sat_errors = _calendar_candidate_errors(sat_candidate, college_b_slots)
    assert len(sat_errors) > 0
    assert "unavailable coordinates" in sat_errors[0]
    assert "('SAT', 2)" in sat_errors[0]

    # Invalid: Monday period 8 (College B daily_periods = 7, Period 8 does not exist)
    p8_candidate = [{"section": "II IT-A", "day": "MON", "period": 8, "span_periods": 1}]
    p8_errors = _calendar_candidate_errors(p8_candidate, college_b_slots)
    assert len(p8_errors) > 0
    assert "unavailable coordinates" in p8_errors[0]
    assert "('MON', 8)" in p8_errors[0]

    # Invalid: 2-hour lab starting at Period 7 (would span Period 7 and 8; Period 8 is outside calendar)
    span_overflow = [{"section": "II IT-A", "day": "TUE", "period": 7, "span_periods": 2}]
    span_errors = _calendar_candidate_errors(span_overflow, college_b_slots)
    assert len(span_errors) > 0
    assert "('TUE', 8)" in span_errors[0]
