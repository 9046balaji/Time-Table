import pytest
from sqlalchemy import select
from fastapi import HTTPException
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.section import Section
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch
from app.services.version_lifecycle_service import VersionLifecycleService
from app.models.institution_source_revision import InstitutionSourceRevision
from app.services.wizard_generation_provenance import add_master_data_snapshot
from app.services.timetable_output_integrity import (
    TIMETABLE_OUTPUT_SNAPSHOT_KEY,
    build_timetable_output_snapshot,
)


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


@pytest.mark.asyncio
async def test_publish_rejects_stale_source_revision_without_mutating_versions(async_db_session):
    session = async_db_session
    ay = (await session.execute(select(AcademicYear).limit(1))).scalar_one_or_none()
    if not ay:
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        session.add(ay)
        await session.flush()

    old_active = TimetableVersion(
        institution_id=1,
        academic_year_id=ay.id,
        version_label="V_SOURCE_STALE_ACTIVE",
        source="SOLVER",
        is_current=True,
        period_config_snapshot={"periods": 8},
        constraint_config_snapshot={"legacy": True},
    )
    candidate = TimetableVersion(
        institution_id=1,
        academic_year_id=ay.id,
        version_label="V_SOURCE_STALE_DRAFT",
        source="SOLVER",
        is_current=False,
        period_config_snapshot={"periods": 8},
    )
    session.add_all([old_active, candidate])
    await session.flush()
    manifest = add_master_data_snapshot(
        None,
        {"institution_id": 1, "institution_input_revision": 4},
        version_id=candidate.id,
        solver_certificate_sha256="a" * 64,
        source_revision="git:unit-test",
    )
    candidate.constraint_config_snapshot = manifest
    session.add(InstitutionSourceRevision(institution_id=1, revision=5))
    await session.commit()
    await session.refresh(candidate)
    await session.refresh(old_active)
    candidate_updated_at = candidate.updated_at
    old_updated_at = old_active.updated_at

    with pytest.raises(HTTPException) as raised:
        await VersionLifecycleService.publish_version(
            db=session,
            version_id=candidate.id,
            enforce_section_coverage=False,
            enforce_snapshots=True,
        )

    assert raised.value.status_code == 409
    assert isinstance(raised.value.detail, dict)
    assert raised.value.detail["code"] == "SOLVER_SOURCE_STALE"
    await session.refresh(candidate)
    await session.refresh(old_active)
    assert candidate.is_current is False
    assert old_active.is_current is True
    assert candidate.updated_at == candidate_updated_at
    assert old_active.updated_at == old_updated_at


@pytest.mark.asyncio
async def test_publish_rejects_changed_persisted_output_without_mutating_version(async_db_session):
    session = async_db_session
    ay = (await session.execute(select(AcademicYear).limit(1))).scalar_one_or_none()
    if not ay:
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        session.add(ay)
        await session.flush()
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=ay.id,
        version_label="V_OUTPUT_STALE",
        source="SOLVER",
        is_current=False,
        period_config_snapshot={"periods": 8},
    )
    session.add(version)
    session.add(InstitutionSourceRevision(institution_id=1, revision=0))
    await session.flush()
    version.constraint_config_snapshot = add_master_data_snapshot(
        None,
        {"institution_id": 1, "institution_input_revision": 0},
        version_id=version.id,
        solver_certificate_sha256="b" * 64,
        source_revision="git:unit-test",
    )
    entry = TimetableEntry(
        institution_id=1,
        timetable_version_id=version.id,
        section_id=1,
        subject_id=11,
        room_id=21,
        time_slot_id=31,
        entry_type="L",
    )
    session.add(entry)
    await session.flush()
    snapshot = await build_timetable_output_snapshot(
        session, institution_id=1, version_id=version.id,
    )
    version.constraint_config_snapshot = {
        **version.constraint_config_snapshot,
        TIMETABLE_OUTPUT_SNAPSHOT_KEY: snapshot,
    }
    await session.commit()
    entry.room_id = 22
    await session.commit()
    await session.refresh(version)
    unchanged_updated_at = version.updated_at

    with pytest.raises(HTTPException) as raised:
        await VersionLifecycleService.publish_version(
            db=session,
            version_id=version.id,
            enforce_section_coverage=False,
            enforce_snapshots=True,
        )

    assert raised.value.status_code == 409
    assert isinstance(raised.value.detail, dict)
    assert raised.value.detail["code"] == "TIMETABLE_OUTPUT_STALE"
    await session.refresh(version)
    assert version.is_current is False
    assert version.updated_at == unchanged_updated_at
