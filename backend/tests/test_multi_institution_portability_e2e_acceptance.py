"""E2E acceptance tests for multi-institution portability, concurrency, rollback, and metamorphic invariants."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
from typing import Any, Dict, List

import openpyxl
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.constraint_definition import ConstraintDefinition
from app.models.institution import Institution
from app.models.room import Room
from app.services.constraint_context_service import ConstraintContextService
from app.services.generic_workbook_evidence_service import GenericWorkbookEvidenceService
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _build_rooms_workbook(rows: List[List[Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Rooms"
    ws.append(["RoomCode", "Kind", "Seats", "Building"])
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_calendar(days: List[str], periods: List[int], shift_id: str = "REGULAR") -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    slot_id = 1
    for day in days:
        for period in periods:
            slots.append(
                {
                    "id": slot_id,
                    "shift_id": shift_id,
                    "day": day,
                    "period": period,
                    "slot_label": f"P{period}",
                    "is_blocked": False,
                }
            )
            slot_id += 1
    return slots


# ---------------------------------------------------------------------------
# 1. Two-tenant concurrency (ConstraintContextService + CPSATSolver)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_two_tenant_concurrent_context_refresh_and_solve_zero_leakage(async_test_engine):
    session_factory = async_sessionmaker(async_test_engine, expire_on_commit=False, class_=AsyncSession)

    async with session_factory() as seed_db:
        token_2 = set_current_institution_id(2)
        try:
            seed_db.info["institution_id"] = 2
            inst2 = Institution(
                id=2,
                name="Coastal Tech Institute",
                short_name="CTI",
                domain="cti.test",
                working_days=["MON", "TUE", "WED", "THU", "FRI"],
            )
            seed_db.add(inst2)
            seed_db.add(
                ConstraintDefinition(
                    institution_id=2,
                    code="HC-15",
                    name="Mentoring & Counselling",
                    type="HARD",
                    category="INSTITUTIONAL",
                    weight=1000,
                    is_active=True,
                    is_locked=True,
                    is_custom=False,
                    parameters=json.dumps({"day": "THU", "period": 7}),
                )
            )
            await seed_db.commit()
        finally:
            reset_current_institution_id(token_2)

    async with session_factory() as seed_db_1:
        token_1 = set_current_institution_id(1)
        try:
            seed_db_1.info["institution_id"] = 1
            seed_db_1.add(
                ConstraintDefinition(
                    institution_id=1,
                    code="HC-15",
                    name="Mentoring & Counselling",
                    type="HARD",
                    category="INSTITUTIONAL",
                    weight=1000,
                    is_active=True,
                    is_locked=True,
                    is_custom=False,
                    parameters=json.dumps({"day": "MON", "period": 3}),
                )
            )
            await seed_db_1.commit()
        finally:
            reset_current_institution_id(token_1)

    ConstraintContextService.invalidate_cache()

    async def _refresh_and_solve(inst_id: int, expected_day: str, expected_period: int) -> Dict[str, Any]:
        token = set_current_institution_id(inst_id)
        try:
            async with session_factory() as session:
                session.info["institution_id"] = inst_id
                await ConstraintContextService.refresh_if_needed(db=session, force=True)
                await asyncio.sleep(0.01)
                params = ConstraintContextService.get_constraint_parameters("HC-15")
                assert params == {"day": expected_day, "period": expected_period}

                solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
                res = solver.solve(
                    [{"id": 10 + inst_id, "name": f"INST{inst_id}-SEC-A", "student_count": 30}],
                    [
                        {
                            "section_id": 10 + inst_id,
                            "subject_id": 100 + inst_id,
                            "subject_code": "MENT101",
                            "subject_name": "Mentoring & Counselling",
                            "subject_type": "COUNSELLING",
                            "total_slots_needed": 1,
                        },
                        {
                            "section_id": 10 + inst_id,
                            "subject_id": 200 + inst_id,
                            "subject_code": "CORE101",
                            "subject_name": "Core Theory",
                            "subject_type": "L",
                            "total_slots_needed": 1,
                        },
                    ],
                    [{"id": 1, "code": f"R-{inst_id}", "room_type": "classroom", "capacity": 50}],
                    [
                        {"id": 1, "day": "MON", "period": 1, "is_blocked": False},
                        {"id": 2, "day": "MON", "period": 3, "is_blocked": False},
                        {"id": 3, "day": "THU", "period": 7, "is_blocked": False},
                    ],
                    allow_dynamic_calendar=True,
                )
                return {"params": params, "result": res}
        finally:
            reset_current_institution_id(token)

    try:
        out_1, out_2 = await asyncio.gather(
            _refresh_and_solve(1, "MON", 3),
            _refresh_and_solve(2, "THU", 7),
        )
    finally:
        ConstraintContextService.invalidate_cache()

    assert out_1["params"] == {"day": "MON", "period": 3}
    assert out_2["params"] == {"day": "THU", "period": 7}

    for out, exp_day, exp_period in [(out_1, "MON", 3), (out_2, "THU", 7)]:
        res = out["result"]
        assert res["status"] in {"OPTIMAL", "FEASIBLE"}
        ment = [e for e in res["entries"] if e["subject_code"] == "MENT101"]
        core = [e for e in res["entries"] if e["subject_code"] == "CORE101"]
        assert len(ment) == 1
        assert ment[0]["day"] == exp_day and ment[0]["period"] == exp_period
        assert len(core) == 1
        assert not (core[0]["day"] == exp_day and core[0]["period"] == exp_period)


# ---------------------------------------------------------------------------
# 2. Import rollback & idempotency (GenericWorkbookEvidenceService)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generic_workbook_persist_idempotency_and_apply_batch_rollback(async_db_session):
    db = async_db_session
    inst = Institution(
        name="Rollback & Idempotency University",
        short_name="RIU",
        country="IN",
        timezone="UTC",
        academic_year_start_month=7,
    )
    db.add(inst)
    await db.flush()
    inst_id = int(inst.id)

    # 2a. Repeated upload of the same workbook returns idempotent=True
    valid_bytes = _build_rooms_workbook([["R-101", "classroom", 45, "Main Block"]])
    fp = hashlib.sha256(valid_bytes).hexdigest()

    first_upload = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=inst_id,
        workbook_bytes=valid_bytes,
        filename="rooms_valid.xlsx",
        fingerprint=fp,
        proposed_column_mapping={},
    )
    assert first_upload["idempotent"] is False

    second_upload = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=inst_id,
        workbook_bytes=valid_bytes,
        filename="rooms_valid.xlsx",
        fingerprint=fp,
        proposed_column_mapping={},
    )
    assert second_upload["idempotent"] is True
    assert second_upload["batch_id"] == first_upload["batch_id"]

    # 2b. Invalid row in apply_batch (negative capacity + missing block) rolls back entire batch
    mixed_bytes = _build_rooms_workbook(
        [
            ["R-201", "classroom", 40, "North Block"],
            ["R-202", "classroom", -5, "North Block"],
            ["R-203", "classroom", 30, ""],
        ]
    )
    mixed_fp = hashlib.sha256(mixed_bytes).hexdigest()
    stored = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=inst_id,
        workbook_bytes=mixed_bytes,
        filename="rooms_invalid.xlsx",
        fingerprint=mixed_fp,
        proposed_column_mapping={},
    )
    batch_id = int(stored["batch_id"])

    await GenericWorkbookEvidenceService.review_mapping(
        db,
        institution_id=inst_id,
        batch_id=batch_id,
        target_entity="rooms",
        target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        approved=True,
    )

    with pytest.raises(HTTPException) as exc_info:
        await GenericWorkbookEvidenceService.apply_batch(
            db,
            institution_id=inst_id,
            batch_id=batch_id,
            actor_email="admin@riu.edu",
        )
    assert exc_info.value.status_code == 422

    persisted_rooms = list((await db.execute(select(Room).where(Room.institution_id == inst_id))).scalars().all())
    assert persisted_rooms == []


# ---------------------------------------------------------------------------
# 3. Metamorphic & multi-institution synthetic schedules (CPSATSolver + ConflictChecker)
# ---------------------------------------------------------------------------


@pytest.mark.no_db
def test_five_day_six_period_college_without_optional_policies():
    days = ["MON", "TUE", "WED", "THU", "FRI"]
    periods = [1, 2, 3, 4, 5, 6]
    slots = _make_calendar(days, periods)
    sections = [{"id": 1, "name": "CSE-5D-A", "student_count": 40}]
    subjects = [
        {
            "section_id": 1,
            "subject_id": 1,
            "subject_code": "CS101",
            "subject_name": "Algorithms",
            "subject_type": "L",
            "faculty_name": "Prof. Ada",
            "total_slots_needed": 3,
        },
        {
            "section_id": 1,
            "subject_id": 2,
            "subject_code": "CS102",
            "subject_name": "Systems",
            "subject_type": "L",
            "faculty_name": "Prof. Alan",
            "total_slots_needed": 3,
        },
    ]
    rooms = [{"id": 1, "code": "LH-101", "room_type": "classroom", "capacity": 60}]

    solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False))
    res = solver.solve(sections, subjects, rooms, slots, allow_dynamic_calendar=True)

    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(res["entries"]) == 6
    for entry in res["entries"]:
        assert entry["day"] in set(days)
        assert 1 <= entry["period"] <= 6

    report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(res["entries"])
    assert report.is_valid
    assert report.total_hard_violations == 0


@pytest.mark.no_db
def test_seven_day_sixteen_period_sunday_college_with_counselling_and_library():
    days = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
    periods = list(range(1, 17))
    slots = _make_calendar(days, periods)
    sections = [{"id": 1, "name": "III AI-A", "year_level": 3, "student_count": 35}]
    subjects = [
        {
            "section_id": 1,
            "subject_id": 1,
            "subject_code": "MENT301",
            "subject_name": "Mentoring & Counselling",
            "subject_type": "COUNSELLING",
            "faculty_name": "Prof. Mentor",
            "total_slots_needed": 1,
            "policy_counselling_day": "SUN",
            "policy_counselling_period": 14,
        },
        {
            "section_id": 1,
            "subject_id": 2,
            "subject_code": "LIB301",
            "subject_name": "Library Hour",
            "subject_type": "LIBRARY",
            "total_slots_needed": 1,
            "policy_library_allowed_days": ["THU"],
            "policy_library_allowed_periods": [16],
        },
        {
            "section_id": 1,
            "subject_id": 3,
            "subject_code": "AI301",
            "subject_name": "Deep Learning",
            "subject_type": "L",
            "faculty_name": "Prof. Turing",
            "total_slots_needed": 2,
        },
    ]
    rooms = [{"id": 1, "code": "AB-101", "room_type": "classroom", "capacity": 50}]

    solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False))
    res = solver.solve(sections, subjects, rooms, slots, allow_dynamic_calendar=True)

    assert res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    assert len(res["entries"]) == 4

    counselling = [e for e in res["entries"] if e["subject_code"] == "MENT301"]
    library = [e for e in res["entries"] if e["subject_code"] == "LIB301"]
    assert len(counselling) == 1
    assert counselling[0]["day"] == "SUN" and counselling[0]["period"] == 14
    assert len(library) == 1
    assert library[0]["day"] == "THU" and library[0]["period"] == 16

    report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(res["entries"])
    assert report.is_valid
    assert report.total_hard_violations == 0


@pytest.mark.no_db
def test_duplicate_section_and_room_display_names_preserve_metamorphic_feasibility():
    slots = _make_calendar(["MON", "TUE"], [1, 2, 3])
    rooms = [
        {"id": 1, "code": "B1-101", "name": "Lecture Hall 1", "room_type": "classroom", "capacity": 50},
        {"id": 2, "code": "B2-101", "name": "Lecture Hall 1", "room_type": "classroom", "capacity": 50},
    ]

    def _solve_with_section_names(name_1: str, name_2: str) -> Dict[str, Any]:
        sections = [
            {"id": "SEC-1", "section_record_id": 101, "name": name_1, "code": "A", "student_count": 30},
            {"id": "SEC-2", "section_record_id": 102, "name": name_2, "code": "A", "student_count": 30},
        ]
        subjects = [
            {
                "section_id": "SEC-1",
                "subject_id": 1,
                "subject_code": "MTH101",
                "subject_name": "Calculus",
                "subject_type": "L",
                "faculty_name": "Prof. Euler",
                "total_slots_needed": 2,
            },
            {
                "section_id": "SEC-2",
                "subject_id": 2,
                "subject_code": "PHY101",
                "subject_name": "Physics",
                "subject_type": "L",
                "faculty_name": "Prof. Newton",
                "total_slots_needed": 2,
            },
        ]
        solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False))
        return solver.solve(sections, subjects, rooms, slots, allow_dynamic_calendar=True)

    dup_res = _solve_with_section_names("Shared-A", "Shared-A")
    renamed_res = _solve_with_section_names("North-A", "South-A")

    assert dup_res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    assert renamed_res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    assert len(dup_res["entries"]) == len(renamed_res["entries"]) == 4

    dup_report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(dup_res["entries"])
    renamed_report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(renamed_res["entries"])
    assert dup_report.total_hard_violations == 0
    assert renamed_report.total_hard_violations == 0


@pytest.mark.no_db
def test_overlapping_shift_calendars_realtime_overlap_detection():
    calendar = [
        {"id": 101, "shift_id": "SHIFT_A", "day": "MON", "period": 1, "slot_label": "A-P1", "start_time": "08:00", "end_time": "09:00", "is_blocked": False},
        {"id": 202, "shift_id": "SHIFT_B", "day": "MON", "period": 2, "slot_label": "B-P2", "start_time": "08:30", "end_time": "09:30", "is_blocked": False},
        {"id": 203, "shift_id": "SHIFT_B", "day": "MON", "period": 3, "slot_label": "B-P3", "start_time": "14:00", "end_time": "15:00", "is_blocked": False},
    ]
    checker = ConflictChecker(time_slots=calendar, allow_dynamic_calendar=True)

    non_overlapping = [
        {
            "section": "A-1",
            "section_id": 1,
            "subject_code": "CS101",
            "subject_type": "L",
            "day": "MON",
            "period": 1,
            "room": "AUD-1",
            "faculty": "Dr. Shared",
            "room_capacity": 60,
            "student_count": 30,
            "span_periods": 1,
            "shift_code": "SHIFT_A",
            "time_slot_id": 101,
        },
        {
            "section": "B-1",
            "section_id": 2,
            "subject_code": "CS102",
            "subject_type": "L",
            "day": "MON",
            "period": 3,
            "room": "AUD-1",
            "faculty": "Dr. Shared",
            "room_capacity": 60,
            "student_count": 30,
            "span_periods": 1,
            "shift_code": "SHIFT_B",
            "time_slot_id": 203,
        },
    ]
    ok_report = checker.detect(non_overlapping)
    assert ok_report.room_clashes == 0
    assert ok_report.faculty_clashes == 0
    assert ok_report.total_hard_violations == 0

    overlapping = [
        non_overlapping[0],
        {
            **non_overlapping[1],
            "period": 2,
            "time_slot_id": 202,
        },
    ]
    clash_report = checker.detect(overlapping)
    assert clash_report.room_clashes == 1
    assert clash_report.physical_room_clashes == 1
    assert clash_report.faculty_clashes == 1
    assert clash_report.total_hard_violations >= 2
    assert any("overlapping clock intervals across shifts" in d.message for d in clash_report.details)


def test_allowed_morning_sl_window_does_not_reserve_remaining_morning_slots():
    """2 SL periods allowed anywhere in 12 P1-P2 slots must not block regular courses from the other 10 P1-P2 slots."""
    solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False))
    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    morning_slots = [{"day": d, "period": p} for d in days for p in (1, 2)]
    slots = _make_calendar(days, [1, 2])
    res = solver.solve(
        [{"id": 1, "name": "IV BIO-A", "year_level": 4, "student_count": 25}],
        [
            {
                "section_id": 1,
                "subject_id": 1,
                "subject_code": "SL401",
                "subject_name": "Self Learning",
                "subject_type": "SL",
                "total_slots_needed": 2,
                "policy_sl_allowed_slots": morning_slots,
            },
            {
                "section_id": 1,
                "subject_id": 2,
                "subject_code": "BIO401",
                "subject_name": "Genomics",
                "subject_type": "L",
                "total_slots_needed": 5,
            },
            {
                "section_id": 1,
                "subject_id": 3,
                "subject_code": "BIO402",
                "subject_name": "Proteomics",
                "subject_type": "L",
                "total_slots_needed": 5,
            },
        ],
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        slots,
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    assert len(res["entries"]) == 12
    assert len([e for e in res["entries"] if e["subject_code"] == "SL401"]) == 2
    assert len([e for e in res["entries"] if e["subject_code"] in {"BIO401", "BIO402"}]) == 10

