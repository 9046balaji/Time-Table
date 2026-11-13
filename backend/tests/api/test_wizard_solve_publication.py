import pytest
from sqlalchemy import select, func
from app.models.department import Department
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.models.section import Section
from app.models.timetable import TimetableVersion


@pytest.mark.asyncio
async def test_partial_sections_do_not_demote_active_version(async_db_session):
    """
    Verify that generating a partial timetable (e.g. 2 sections out of 10)
    never demotes the current published timetable and leaves the new partial version as draft.
    """
    session = async_db_session
    
    # 1. Setup baseline academic structure
    ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
    session.add(ay)
    await session.flush()

    dept = Department(code="ACSE", name="Advanced CSE")
    session.add(dept)
    await session.flush()

    branch = Branch(code="CSE", name="Computer Science", dept_id=dept.id)
    session.add(branch)
    await session.flush()

    # Create baseline active version
    v_active = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_ACTIVE_FULL",
        source="SOLVER",
        is_current=True,
        notes="Full baseline schedule with all sections"
    )
    session.add(v_active)
    await session.flush()

    # Create 10 active sections
    for i in range(1, 11):
        sec = Section(
            name=f"SEC_TEST_{i}",
            label=f"SEC_{i}",
            year_level=2,
            branch_id=branch.id,
            academic_year_id=ay.id,
            is_active=True
        )
        session.add(sec)
    await session.flush()
    await session.commit()

    # Now verify the wizard solve publication gate logic
    from app.api.v1.wizard_solve import _determine_version_publication_status

    # Case A: Partial solve with only 2 sections out of 10
    is_current_partial, should_demote_existing = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=2,
        publish_if_complete=True
    )
    assert is_current_partial is False, "Partial solve must NEVER be marked current"
    assert should_demote_existing is False, "Partial solve must NEVER demote existing active timetable"

    # Case B: Full solve with all 10 sections but publish_if_complete=False
    is_current_draft, should_demote_draft = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=10,
        publish_if_complete=False
    )
    assert is_current_draft is False, "Full solve without publish flag must remain a draft"
    assert should_demote_draft is False, "Draft solve must not demote existing active timetable"

    # Case C: Full solve with all 10 sections and publish_if_complete=True
    is_current_pub, should_demote_pub = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=10,
        publish_if_complete=True
    )
    assert is_current_pub is True, "Complete solve with publish flag must be marked current"
    assert should_demote_pub is True, "Publishing complete solve must demote prior version"


@pytest.mark.asyncio
async def test_wizard_solve_creates_draft_without_replacing_published_schedule(async_db_session):
    """
    Test full sequence:
    1. Active version exists with 10 sections.
    2. Partial solve generated for 2 sections.
    3. Active version stays current.
    4. New partial version created as draft (is_current=False).
    """
    session = async_db_session
    ay = AcademicYear(year=2026, semester=2, label="2026-27 Sem II", is_current=True)
    session.add(ay)
    await session.flush()

    dept = Department(code="ACSE2", name="Advanced CSE 2")
    session.add(dept)
    await session.flush()

    branch = Branch(code="CSE2", name="Computer Science 2", dept_id=dept.id)
    session.add(branch)
    await session.flush()

    for i in range(1, 11):
        sec = Section(
            name=f"SEC_SEQ_{i}",
            label=f"SEQ_{i}",
            year_level=2,
            branch_id=branch.id,
            academic_year_id=ay.id,
            is_active=True
        )
        session.add(sec)
    await session.flush()

    v_published = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_PUBLISHED_FULL",
        source="SOLVER",
        is_current=True,
        notes="Full 10-section baseline schedule"
    )
    session.add(v_published)
    await session.flush()
    await session.commit()

    from app.api.v1.wizard_solve import _determine_version_publication_status
    from sqlalchemy import update

    # Simulate generating partial solve for 2 sections
    partial_secs_count = 2
    is_current_val, should_demote = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=partial_secs_count,
        publish_if_complete=True
    )

    if should_demote:
        await session.execute(update(TimetableVersion).values(is_current=False))

    v_new_partial = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V_PARTIAL_DRAFT",
        source="WIZARD",
        is_current=is_current_val,
        notes="Draft Scoped Solve: Partial 2 sections scheduled"
    )
    session.add(v_new_partial)
    await session.commit()

    # Verify both versions in database
    await session.refresh(v_published)
    await session.refresh(v_new_partial)

    assert v_published.is_current is True, "Previously published schedule MUST remain current!"
    assert v_new_partial.is_current is False, "Partial schedule MUST be draft (is_current=False)!"
    assert "Draft Scoped Solve" in v_new_partial.notes
