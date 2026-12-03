from datetime import time
import pytest
from sqlalchemy import func, select

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.multi_faculty_assignment import MultiFacultyAssignment
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.master_data_reconciliation_service import MasterDataReconciliationService


@pytest.mark.asyncio
async def test_phase8_audit_mfa_backfill_and_snapshot_reconciliation(async_db_session):
    dept = Department(institution_id=1, code="P8CSE", name="Phase 8 CSE")
    year = AcademicYear(institution_id=1, year=2032, semester=1, label="Phase 8 AY")
    async_db_session.add_all([dept, year])
    await async_db_session.flush()

    branch = Branch(institution_id=1, code="P8BR", name="Phase 8 Branch", dept_id=dept.id)
    async_db_session.add(branch)
    await async_db_session.flush()

    f1 = Faculty(institution_id=1, name="Dr. P8 Lead", employee_id="P8F1", dept_id=dept.id, max_hours_per_week=16)
    f2 = Faculty(institution_id=1, name="Dr. P8 Co", employee_id="P8F2", dept_id=dept.id, max_hours_per_week=16)
    sec1 = Section(institution_id=1, name="P8-SEC-1", label="A", year_level=2, branch_id=branch.id, academic_year_id=year.id, strength=60, is_active=True)
    sec2 = Section(institution_id=1, name="P8-SEC-2", label="B", year_level=2, branch_id=branch.id, academic_year_id=year.id, strength=60, is_active=True)
    room = Room(institution_id=1, code="P8-CR-101", room_type="CLASSROOM", capacity=60, gpu_capable=False)
    subj = Subject(institution_id=1, code="22P8LAB", name="Phase 8 GPU Lab", slot_type="P", is_lab=True, gpu_required=True)
    ts = TimeSlot(institution_id=1, academic_year_id=year.id, day="MON", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 5), is_blocked=False)
    async_db_session.add_all([f1, f2, sec1, sec2, room, subj, ts])
    await async_db_session.flush()

    ss = SectionSubject(
        institution_id=1,
        section_id=sec1.id,
        subject_id=subj.id,
        lecture_slots_needed=0,
        tutorial_slots_needed=0,
        lab_slots_needed=2,
        lab_lead_faculty_id=f1.id,
        lab_co_faculty_ids=[f2.id, f1.id],
    )
    ss_blank = SectionSubject(
        institution_id=1,
        section_id=sec2.id,
        subject_id=subj.id,
        lecture_slots_needed=3,
        tutorial_slots_needed=0,
        lab_slots_needed=0,
        lecture_faculty_id=None,
    )
    ver_partial = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="P8-V89-LIKE",
        source="MANUAL",
        is_current=True,
    )
    ver_existing = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="P8-PRESERVED",
        source="SOLVER",
        is_current=False,
        period_config_snapshot={"preserved": True},
        constraint_config_snapshot={"preserved": True},
    )
    async_db_session.add_all([ss, ss_blank, ver_partial, ver_existing])
    await async_db_session.flush()

    entry = TimetableEntry(
        institution_id=1,
        timetable_version_id=ver_partial.id,
        section_id=sec1.id,
        subject_id=subj.id,
        faculty_ids=[f1.id],
        room_id=room.id,
        time_slot_id=ts.id,
        span_periods=1,
    )
    async_db_session.add(entry)
    await async_db_session.flush()

    # 1. Audit detects all Phase 8 gaps
    audit = await MasterDataReconciliationService.audit_master_data(async_db_session, 1)
    assert audit["missing_multi_faculty_assignments"] >= 1
    assert audit["blank_lead_faculty_assignments"] >= 1
    assert audit["current_venue_type_mismatches"] >= 1
    assert audit["current_gpu_mismatches"] >= 1
    assert ver_partial.id in audit["versions_missing_snapshots"]
    assert any(item["version_id"] == ver_partial.id for item in audit["current_version_issues"])

    # 2. Dry-run does not mutate DB
    dry_mfa = await MasterDataReconciliationService.reconcile_multi_faculty_assignments(
        async_db_session, 1, dry_run=True
    )
    assert dry_mfa["inserted"] >= 1
    mfa_count_before = (
        await async_db_session.execute(
            select(func.count(MultiFacultyAssignment.id)).where(
                MultiFacultyAssignment.section_subject_id == ss.id
            )
        )
    ).scalar()
    assert mfa_count_before == 0

    # 3. Apply backfill idempotently
    apply_mfa = await MasterDataReconciliationService.reconcile_multi_faculty_assignments(
        async_db_session, 1, dry_run=False
    )
    assert apply_mfa["inserted"] >= 1
    mfa_row = (
        await async_db_session.execute(
            select(MultiFacultyAssignment).where(
                MultiFacultyAssignment.section_subject_id == ss.id
            )
        )
    ).scalar_one()
    assert mfa_row.primary_faculty_id == f1.id
    assert mfa_row.co_faculty_ids == [f2.id]

    second_mfa = await MasterDataReconciliationService.reconcile_multi_faculty_assignments(
        async_db_session, 1, dry_run=False
    )
    assert second_mfa["inserted"] == 0

    # 4. Snapshot backfill populates NULLs without overwriting preserved snapshots
    snap_res = await MasterDataReconciliationService.backfill_historical_snapshots(
        async_db_session, 1, dry_run=False
    )
    assert snap_res["period_snapshots_backfilled"] >= 1
    assert snap_res["constraint_snapshots_backfilled"] >= 1
    await async_db_session.refresh(ver_partial)
    await async_db_session.refresh(ver_existing)
    assert ver_partial.period_config_snapshot is not None
    assert ver_partial.period_config_snapshot["calendar_status"] == "HISTORICAL_BACKFILL"
    assert ver_partial.constraint_config_snapshot["provenance_origin"] == "HISTORICAL_BACKFILL"
    assert ver_existing.period_config_snapshot == {"preserved": True}
    assert ver_existing.constraint_config_snapshot == {"preserved": True}
