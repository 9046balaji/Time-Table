"""Focused tests for canonical shift_profile_id migration, schema FKs, and service bindings."""

from datetime import time
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift, SectionProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig
from app.models.section import Section
from app.schemas.multi_campus import PeriodConfigSlotInput, SectionProfileUpsert
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService


def test_alembic_single_head_is_canonical_shift_profile_fk():
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(alembic_cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert "20261214_shift_profile_fk" in {rev.revision for rev in script.walk_revisions()}


def test_isolated_sqlite_schema_has_shift_profile_id_fks():
    # Ensure all ORM models are registered on Base.metadata before create_all.
    import app.models  # noqa: F401

    engine = sa.create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        inspector = sa.inspect(engine)
        for table_name in ("section_profiles", "institution_period_config", "time_slots"):
            col_names = {col["name"] for col in inspector.get_columns(table_name)}
            assert "shift_profile_id" in col_names

            fks = inspector.get_foreign_keys(table_name)
            assert any(
                fk["referred_table"] == "calendar_shifts"
                and fk["constrained_columns"] == ["institution_id", "shift_profile_id"]
                and fk["referred_columns"] == ["institution_id", "id"]
                for fk in fks
            ), f"Expected composite shift_profile_id FK on {table_name}, got {fks}"
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_upsert_section_profile_and_period_slot_populate_shift_profile_id_and_reject_invalid_shifts(
    async_db_session: AsyncSession,
):
    inst1 = await async_db_session.get(Institution, 1)
    if inst1 is None:
        inst1 = Institution(
            id=1,
            short_name="T1",
            name="Tenant One",
            working_days=["MON", "TUE", "WED", "THU", "FRI"],
            daily_periods=6,
            is_active=True,
        )
        async_db_session.add(inst1)

    inst2 = await async_db_session.get(Institution, 2)
    if inst2 is None:
        inst2 = Institution(
            id=2,
            short_name="T2",
            name="Tenant Two",
            working_days=["MON", "TUE", "WED", "THU", "FRI"],
            daily_periods=6,
            is_active=True,
        )
        async_db_session.add(inst2)
    await async_db_session.flush()

    async_db_session.info["institution_id"] = 1
    ay1 = AcademicYear(
        institution_id=1,
        year=2026,
        semester=1,
        label="2026-27 Sem I",
        is_current=True,
    )
    dept1 = Department(institution_id=1, code="CSE", name="Computer Science")
    async_db_session.add_all([ay1, dept1])
    await async_db_session.flush()

    branch1 = Branch(institution_id=1, dept_id=dept1.id, code="CSE", name="CSE")
    async_db_session.add(branch1)
    await async_db_session.flush()

    sec1 = Section(
        institution_id=1,
        name="I-CSE-A",
        branch_id=branch1.id,
        academic_year_id=ay1.id,
        year_level=1,
        label="A",
        strength=60,
    )
    shift_t1 = CalendarShift(
        institution_id=1,
        academic_year_id=ay1.id,
        code="MORNING",
        name="Morning Shift",
        start_time=time(8, 0),
        end_time=time(13, 0),
        is_default=True,
        is_active=True,
    )
    async_db_session.add_all([sec1, shift_t1])
    await async_db_session.flush()

    async_db_session.info["institution_id"] = 2
    shift_t2 = CalendarShift(
        institution_id=2,
        academic_year_id=None,
        code="EVENING",
        name="Evening Shift",
        start_time=time(14, 0),
        end_time=time(19, 0),
        is_default=True,
        is_active=True,
    )
    async_db_session.add(shift_t2)
    await async_db_session.commit()

    async_db_session.info["institution_id"] = 1
    svc_t1 = MultiCampusTimeGridService(async_db_session, institution_id=1)

    # Valid tenant shift populates shift_profile_id on SectionProfile.
    await svc_t1.upsert_section_profile(
        SectionProfileUpsert(section_id=sec1.id, shift_code="MORNING")
    )
    prof = (
        await async_db_session.execute(
            select(SectionProfile).where(
                SectionProfile.institution_id == 1,
                SectionProfile.section_id == sec1.id,
            )
        )
    ).scalar_one()
    assert prof.shift_profile_id == shift_t1.id

    # Cross-tenant and unknown shifts are rejected for upsert_section_profile.
    with pytest.raises(ConflictException):
        await svc_t1.upsert_section_profile(
            SectionProfileUpsert(section_id=sec1.id, shift_code="EVENING")
        )
    with pytest.raises(ConflictException):
        await svc_t1.upsert_section_profile(
            SectionProfileUpsert(section_id=sec1.id, shift_code="UNKNOWN")
        )

    # Valid tenant shift populates shift_profile_id on InstitutionPeriodConfig.
    resp = await svc_t1.upsert_period_slot(
        PeriodConfigSlotInput(
            academic_year_id=ay1.id,
            shift_id="MORNING",
            day="MON",
            period=1,
            start_time=time(8, 0),
            end_time=time(8, 50),
        )
    )
    cfg_row = (
        await async_db_session.execute(
            select(InstitutionPeriodConfig).where(
                InstitutionPeriodConfig.id == resp.id,
            )
        )
    ).scalar_one()
    assert cfg_row.shift_profile_id == shift_t1.id

    # Cross-tenant and unknown shifts are rejected for upsert_period_slot.
    with pytest.raises(ConflictException):
        await svc_t1.upsert_period_slot(
            PeriodConfigSlotInput(
                academic_year_id=ay1.id,
                shift_id="EVENING",
                day="MON",
                period=2,
                start_time=time(9, 0),
                end_time=time(9, 50),
            )
        )
    with pytest.raises(ConflictException):
        await svc_t1.upsert_period_slot(
            PeriodConfigSlotInput(
                academic_year_id=ay1.id,
                shift_id="UNKNOWN",
                day="MON",
                period=2,
                start_time=time(9, 0),
                end_time=time(9, 50),
            )
        )
