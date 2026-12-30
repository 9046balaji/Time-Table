"""Targeted V22 regression tests for draft-vs-approved isolation, idempotency, import lock guards, and LNS robustness."""

from __future__ import annotations

import copy
from datetime import time as dt_time
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models.academic_year import AcademicYear
from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.room import Room
from app.models.self_service import SelfServiceSubmission
from app.models.subject import Subject
from app.services.self_service_service import SelfServiceService
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    async with sm() as s:
        s.add(Institution(id=1, name="Alpha", short_name="ALP", domain="alpha.test", country="IN", timezone="UTC", working_days=["SUN", "MON", "TUE", "WED", "THU"], daily_periods=6, period_duration_minutes=50, morning_start=dt_time(9, 0), is_active=True))
        await s.flush()
        s.info["institution_id"] = 1
        s.add(Department(id=1, institution_id=1, code="CS", name="CS"))
        s.add(Branch(id=1, institution_id=1, dept_id=1, code="CS", name="CS"))
        s.add(AcademicYear(id=1, institution_id=1, year=2026, semester=1, label="2026 S1", is_current=True))
        s.add(Subject(id=1, institution_id=1, code="CS101", name="Algo", dept_id=1, lecture_hours=3, tutorial_hours=0, lab_hours=0, is_lab=False, gpu_required=False, slot_type="L"))
        s.add(Subject(id=2, institution_id=1, code="CS102", name="DB", dept_id=1, lecture_hours=3, tutorial_hours=0, lab_hours=0, is_lab=False, gpu_required=False, slot_type="L"))
        s.add(Faculty(id=1, institution_id=1, dept_id=1, employee_id="F1", name="Dr. One", email="one@alpha.test", designation="Prof", max_hours_per_week=16, max_daily_classes=4, relief_hours=0, availability={"SUN": [1, 2]}, subject_preferences=["CS101"]))
        s.add(Room(id=1, institution_id=1, dept_id=1, code="R-101", room_type="classroom", capacity=60, block="A", gpu_capable=False, is_available=True))
        await s.commit()
        yield s
    await engine.dispose()


@pytest.mark.asyncio
async def test_unconfirmed_draft_after_unlock_preserves_last_approved_snapshot(db_session: AsyncSession):
    fac_actor = {"email": "one@alpha.test", "role": "FACULTY", "institution_id": 1}
    admin_actor = {"email": "admin@alpha.test", "role": "INSTITUTION_ADMIN", "institution_id": 1}

    # Confirm & lock initial approved state (SUN [1,2], prefs [CS101])
    fac = await SelfServiceService.get_owned_faculty(db_session, 1, fac_actor)
    sub = await SelfServiceService._transition_confirm_lock(
        db_session, 1, fac_actor, "FACULTY", int(fac.id),
        {"faculty_id": int(fac.id), "availability": {"SUN": [1, 2]}, "subject_preferences": ["CS101"], "max_hours_per_week": 16},
    )
    assert sub.status == "LOCKED"
    approved_rev = sub.revision

    # Repeated confirm is strictly idempotent: no duplicate audit log, no revision change
    sub2 = await SelfServiceService._transition_confirm_lock(
        db_session, 1, fac_actor, "FACULTY", int(fac.id),
        {"faculty_id": int(fac.id), "availability": {"SUN": [1, 2]}, "subject_preferences": ["CS101"], "max_hours_per_week": 16},
    )
    assert sub2.revision == approved_rev
    confirm_events = (await db_session.execute(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "SELF_SERVICE_CONFIRMED_LOCKED")
    )).scalar_one()
    assert confirm_events == 1

    # Unlock -> approve -> save unconfirmed DRAFT edit
    await SelfServiceService._transition_request_unlock(db_session, 1, fac_actor, "FACULTY", int(fac.id), "Schedule change")
    await SelfServiceService.review_submission(db_session, 1, int(sub.id), "APPROVE_UNLOCK", "OK", admin_actor)
    await SelfServiceService.update_faculty_self_service(
        db_session, 1, fac_actor, {"availability": {"MON": [5]}, "subject_preferences": ["CS102"], "max_hours_per_week": 12}
    )

    # Authoritative solver override MUST still return the last APPROVED snapshot!
    overrides = await SelfServiceService.get_authoritative_faculty_overrides(db_session, 1)
    assert 1 in overrides
    assert overrides[1]["availability"] == {"SUN": [1, 2]}
    assert overrides[1]["subject_preferences"] == ["CS101"]
    assert overrides[1]["max_hours_per_week"] == 16

    # Once re-confirmed & locked, override clears (live row is now approved)
    fac_ref = await SelfServiceService.get_owned_faculty(db_session, 1, fac_actor)
    await SelfServiceService._transition_confirm_lock(
        db_session, 1, fac_actor, "FACULTY", int(fac_ref.id),
        {"faculty_id": int(fac_ref.id), "availability": {"MON": [5]}, "subject_preferences": ["CS102"], "max_hours_per_week": 12},
    )
    assert await SelfServiceService.get_authoritative_faculty_overrides(db_session, 1) == {}


@pytest.mark.asyncio
async def test_ensure_not_locked_blocks_locked_room_and_faculty(db_session: AsyncSession):
    admin_actor = {"email": "admin@alpha.test", "role": "INSTITUTION_ADMIN", "institution_id": 1}
    await SelfServiceService._transition_confirm_lock(
        db_session, 1, admin_actor, "ROOM", 1, {"room_id": 1, "code": "R-101", "capacity": 60}
    )
    with pytest.raises(HTTPException) as exc:
        await SelfServiceService.ensure_not_locked(db_session, 1, "ROOM", 1)
    assert exc.value.status_code == 409


def test_lns_simultaneous_disruptions_and_sparse_sunday_calendar_and_immutability():
    rooms = [
        {"id": 1, "code": "R-101", "room_type": "classroom", "capacity": 60},
        {"id": 2, "code": "R-102", "room_type": "classroom", "capacity": 60},
        {"id": 3, "code": "R-103", "room_type": "classroom", "capacity": 60},
        {"id": 4, "code": "R-104", "room_type": "classroom", "capacity": 60},
    ]
    time_slots = [
        {"day": d, "period": p, "is_blocked": False}
        for d in ("SUN", "MON", "TUE")
        for p in (1, 2, 3, 4)
    ]
    # Simultaneous faculty + room + section clashes
    entries = [
        {"section": "SEC-1", "subject": "S1", "subject_type": "L", "day": "SUN", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 40},
        {"section": "SEC-2", "subject": "S2", "subject_type": "L", "day": "SUN", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 40},
        {"section": "SEC-1", "subject": "S3", "subject_type": "L", "day": "SUN", "period": 1, "room": "R-102", "faculty": "Dr. B", "student_count": 40},
        {"section": "SEC-3", "subject": "S4", "subject_type": "L", "day": "MON", "period": 2, "room": "R-103", "faculty": "Dr. C", "student_count": 40},
    ]
    before_copy = copy.deepcopy(entries)
    solver = CPSATSolver(
        SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False),
    )
    res = solver.solve_local_repair(current_entries=entries, available_rooms=rooms, time_slots=time_slots)
    assert entries == before_copy  # original input never mutated
    assert res["repair_accepted"] is False
    assert res["validation_status"] == "NOT_EVALUATED"
    assert res["post_validation_hard_violations"] == 0
    assert len(res["entries"]) == len(before_copy)
    checker = ConflictChecker(operating_days=["SUN", "MON", "TUE"], max_period=4, time_slots=time_slots, allow_dynamic_calendar=True)
    assert checker.detect(res["entries"]).total_hard_violations == 0
