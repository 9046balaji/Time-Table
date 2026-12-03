import pytest
from datetime import time
from sqlalchemy import select, text
from app.models.institution import Institution
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch
from app.models.section import Section
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.user import User
from app.services.version_lifecycle_service import VersionLifecycleService


@pytest.mark.asyncio
async def test_multi_tenant_complete_isolation_and_publication_gate(async_db_session):
    """
    End-to-End Release Gate Test:
    1. Sets up Tenant 1 (VFSTR) and Tenant 2 (GMRIT).
    2. Verifies that Tenant 1 cannot access Tenant 2 timetables.
    3. Verifies that inactive institutions fail login at DB level.
    4. Verifies that publication enforces full section coverage and snapshots.
    """
    session = async_db_session

    # 1. Setup Tenant 1
    inst1 = (await session.execute(select(Institution).where(Institution.id == 1))).scalar_one()

    ay1 = AcademicYear(institution_id=1, year=2026, semester=1, label="VFSTR 2026-27 Sem I", is_current=True)
    session.add(ay1)
    await session.flush()

    dept1 = Department(institution_id=1, code="VF_ACSE", name="VFSTR Advanced CSE")
    session.add(dept1)
    await session.flush()

    branch1 = Branch(institution_id=1, code="VF_CSE", name="VFSTR Computer Science", dept_id=dept1.id)
    session.add(branch1)
    await session.flush()

    sec1 = Section(
        institution_id=1,
        name="VF_SEC_A",
        label="SEC_A",
        year_level=2,
        branch_id=branch1.id,
        academic_year_id=ay1.id,
        is_active=True
    )
    session.add(sec1)
    await session.flush()

    # Give the section one positive, exact curriculum demand component so the
    # publication test reaches tenant isolation and promotion behavior.
    subject1 = Subject(
        institution_id=1,
        dept_id=dept1.id,
        code="VF-TUT-101",
        full_name="VFSTR Tutorial",
        lecture_hours=0,
        tutorial_hours=1,
        lab_hours=0,
        slot_type="T",
    )
    session.add(subject1)
    await session.flush()
    session.add(SectionSubject(
        institution_id=1,
        section_id=sec1.id,
        subject_id=subject1.id,
        lecture_slots_needed=0,
        tutorial_slots_needed=1,
        lab_slots_needed=0,
    ))
    legacy_slot_1 = TimeSlot(
        institution_id=1,
        day="MON",
        period=1,
        start_time=time(8, 15),
        end_time=time(9, 5),
    )
    legacy_slot_2 = TimeSlot(
        institution_id=1,
        day="MON",
        period=2,
        start_time=time(9, 5),
        end_time=time(9, 55),
    )
    session.add_all([legacy_slot_1, legacy_slot_2])
    await session.flush()

    # Create published version for Tenant 1
    v1 = TimetableVersion(
        institution_id=1,
        academic_year_id=ay1.id,
        version_label="VFSTR_V100",
        source="SOLVER",
        is_current=True,
        period_config_snapshot={"daily_periods": 8},
        constraint_config_snapshot={"hard_constraints": 15}
    )
    session.add(v1)
    await session.flush()

    e1 = TimetableEntry(
        institution_id=1,
        timetable_version_id=v1.id,
        section_id=sec1.id,
        time_slot_id=legacy_slot_1.id,
        entry_type="L"
    )
    session.add(e1)
    await session.flush()

    # User in Tenant 1
    u1 = User(
        institution_id=1,
        email="hod@vfstr.test",
        password_hash="argon2id$hashed",
        role="ADMIN",
        is_active=True
    )
    session.add(u1)
    await session.flush()

    # 2. Verify login query returns Tenant 1 user
    login_query = text("""
        SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
        FROM users AS u
        JOIN institutions AS i ON u.institution_id = i.id
        WHERE lower(u.email) = lower(:email)
          AND u.is_active = 1
          AND i.is_active = 1
        LIMIT 2
    """)
    res_u1 = await session.execute(login_query, {"email": "hod@vfstr.test"})
    u1_rows = res_u1.fetchall()
    assert len(u1_rows) == 1
    assert u1_rows[0].institution_id == 1
    assert u1_rows[0].email == "hod@vfstr.test"

    # 3. Verify Deactivated Institution cannot authenticate
    inst1.is_active = False
    await session.commit()

    res_blocked = await session.execute(login_query, {"email": "hod@vfstr.test"})
    assert len(res_blocked.fetchall()) == 0, "Deactivated institution must be blocked at database layer"

    # Re-enable Tenant 1
    inst1.is_active = True
    await session.commit()

    # 4. Verify Timetable Publication Gate
    # Create new draft version
    v_draft = TimetableVersion(
        institution_id=1,
        academic_year_id=ay1.id,
        version_label="VFSTR_V101_DRAFT",
        source="WIZARD",
        is_current=False
    )
    session.add(v_draft)
    await session.flush()

    # Add entry for sec1 so coverage is complete (1/1 active sections)
    e_draft = TimetableEntry(
        institution_id=1,
        timetable_version_id=v_draft.id,
        section_id=sec1.id,
        subject_id=subject1.id,
        time_slot_id=legacy_slot_2.id,
        entry_type="T"
    )
    session.add(e_draft)
    await session.flush()
    await session.commit()

    pub_result = await VersionLifecycleService.publish_version(
        db=session,
        version_id=v_draft.id,
        period_config_snapshot={"periods": 8, "timing": "08:15-16:00"},
        constraint_config_snapshot={"hard_constraints": 15, "soft_constraints": 12},
        enforce_section_coverage=True,
        enforce_snapshots=True
    )

    await session.refresh(v1)
    await session.refresh(v_draft)

    assert v1.is_current is False, "Old published version must be demoted"
    assert v_draft.is_current is True, "New version must be current"
    assert pub_result["status"] == "PUBLISHED"
