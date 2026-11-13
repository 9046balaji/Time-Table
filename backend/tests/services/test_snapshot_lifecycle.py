import pytest
from sqlalchemy import select
from fastapi import HTTPException
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.section import Section
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch
from app.services.version_lifecycle_service import VersionLifecycleService


@pytest.mark.asyncio
async def test_publish_version_requires_complete_section_coverage(async_db_session):
    """
    Publishing a version with only a subset of sections must fail when enforce_section_coverage=True.
    """
    session = async_db_session
    ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
    session.add(ay)
    await session.flush()

    dept = Department(code="ACSE_SNAP", name="Advanced CSE Snap")
    session.add(dept)
    await session.flush()

    branch = Branch(code="CSE_SNAP", name="Computer Science Snap", dept_id=dept.id)
    session.add(branch)
    await session.flush()

    # Create 5 active sections
    sections = []
    for i in range(1, 6):
        sec = Section(
            name=f"SEC_COV_{i}",
            label=f"COV_{i}",
            year_level=2,
            branch_id=branch.id,
            academic_year_id=ay.id,
            is_active=True
        )
        session.add(sec)
        sections.append(sec)
    await session.flush()

    # Create draft version covering only 2 of the 5 sections
    v_draft = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_DRAFT_INCOMPLETE",
        source="WIZARD",
        is_current=False
    )
    session.add(v_draft)
    await session.flush()

    # Add entries for only 2 sections
    for sec in sections[:2]:
        entry = TimetableEntry(
            timetable_version_id=v_draft.id,
            section_id=sec.id,
            time_slot_id=1,
            entry_type="L"
        )
        session.add(entry)
    await session.flush()
    await session.commit()

    # Attempt to publish incomplete version
    with pytest.raises(HTTPException) as exc_info:
        await VersionLifecycleService.publish_version(
            db=session,
            version_id=v_draft.id,
            period_config_snapshot={"periods": 8},
            constraint_config_snapshot={"hc": 15},
            enforce_section_coverage=True
        )
    assert exc_info.value.status_code == 400
    assert "coverage" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_publish_version_requires_configuration_snapshots(async_db_session):
    """
    Publishing a version without configuration snapshots must fail when enforce_snapshots=True.
    """
    session = async_db_session
    ay = (await session.execute(select(AcademicYear).limit(1))).scalar_one_or_none()
    if not ay:
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        session.add(ay)
        await session.flush()

    v_draft = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_DRAFT_NO_SNAP",
        source="SOLVER",
        is_current=False
    )
    session.add(v_draft)
    await session.flush()
    await session.commit()

    with pytest.raises(HTTPException) as exc_info:
        await VersionLifecycleService.publish_version(
            db=session,
            version_id=v_draft.id,
            period_config_snapshot=None,
            constraint_config_snapshot=None,
            enforce_section_coverage=False,
            enforce_snapshots=True
        )
    assert exc_info.value.status_code == 400
    assert "snapshot" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_publish_version_succeeds_and_promotes_cleanly(async_db_session):
    """
    Publishing a complete version with snapshots atomically demotes previous active versions,
    sets is_current=True, and persists immutable snapshots.
    """
    session = async_db_session
    ay = (await session.execute(select(AcademicYear).limit(1))).scalar_one_or_none()
    if not ay:
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        session.add(ay)
        await session.flush()

    # Existing active version
    v_old = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_PREV_ACTIVE",
        source="SOLVER",
        is_current=True
    )
    session.add(v_old)

    # New complete version
    v_new = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_NEW_COMPLETE",
        source="SOLVER",
        is_current=False
    )
    session.add(v_new)
    await session.flush()
    await session.commit()

    result = await VersionLifecycleService.publish_version(
        db=session,
        version_id=v_new.id,
        period_config_snapshot={"daily_periods": 8, "lunch": "12:40-13:40"},
        constraint_config_snapshot={"hard_constraints": 15, "soft_constraints": 12},
        enforce_section_coverage=False,
        enforce_snapshots=True
    )

    await session.refresh(v_old)
    await session.refresh(v_new)

    assert v_old.is_current is False, "Previous active version must be demoted"
    assert v_new.is_current is True, "Target version must be promoted to is_current=True"
    assert v_new.period_config_snapshot == {"daily_periods": 8, "lunch": "12:40-13:40"}
    assert v_new.constraint_config_snapshot == {"hard_constraints": 15, "soft_constraints": 12}
    assert result["is_current"] is True
