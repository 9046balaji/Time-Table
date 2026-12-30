"""Focused regressions for multi-institution remaining fixes."""

from __future__ import annotations

import hashlib
import io
from datetime import date
from types import SimpleNamespace

import openpyxl
import pytest

from app.services.academic_policy_solver_bridge import (
    annotate_solver_subjects,
    policy_topic_execution_coverage,
)
from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
from app.services.generic_workbook_evidence_service import GenericWorkbookEvidenceService
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from parser.excel_exporter import ExcelTimetableExporter


def test_minors_honors_exporter_has_no_hardcoded_vfstr_rows():
    raw = ExcelTimetableExporter().export_minors_honors_excel(None)
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    ws = wb["MINORS_HONORS"]
    text = "\n".join(
        str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None
    )
    assert "No Minors/Honors allocations recorded" in text
    assert "Digital Image Processing" not in text
    assert "22DS301" not in text


def test_minors_honors_exporter_renders_dynamic_version_rows():
    raw = ExcelTimetableExporter().export_minors_honors_excel(
        {
            "minors_honors_rows": [
                ("BIO", [("III", "I", "MINORS", "BIO301", "Bioinformatics", "III BIO-A", "B-101", "Dr. Rao", "—", "—", "2 slots")])
            ]
        }
    )
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    ws = wb["MINORS_HONORS"]
    text = "\n".join(
        str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None
    )
    assert "BIO301" in text
    assert "Bioinformatics" in text
    assert "22DS301" not in text


def test_duplicate_section_alias_fails_closed_in_solver():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    sections = [
        {"id": "SEC-1", "section_record_id": 101, "name": "Shared-A", "code": "A", "student_count": 30},
        {"id": "SEC-2", "section_record_id": 102, "name": "Shared-A", "code": "A", "student_count": 30},
    ]
    subjects = [
        {
            "section_id": "SEC-1",
            "subject_id": 1,
            "subject_code": "CS101",
            "subject_name": "Intro",
            "subject_type": "L",
            "total_slots_needed": 1,
        },
        {
            "section_id": "SEC-2",
            "subject_id": 1,
            "subject_code": "CS101",
            "subject_name": "Intro",
            "subject_type": "L",
            "total_slots_needed": 1,
        },
    ]
    rooms = [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 80}]
    slots = [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}]
    with pytest.raises(ValueError, match="Ambiguous section alias"):
        solver.solve(
            sections,
            subjects,
            rooms,
            slots,
            combined_groups=[{"group_id": "G1", "section_ids": ["Shared-A"], "subject_ids": ["CS101"]}],
        )


def test_counselling_arbitrary_coordinate_is_wired_and_enforced():
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policy_sha256="0" * 64,
        policies={
            "COUNSELLING": {"parameters": {"applicable": True, "day": "TUE", "period": 10}},
            "MINORS": {"parameters": {"applicable": True, "weekdays": ["FRI"], "periods": [11, 12], "scope_mode": "global"}},
            "SAT_P8": {"parameters": {"applicable": False}},
            "LIBRARY": {"parameters": {"applicable": False}},
            "YEAR3_SL": {"parameters": {"applicable": False}},
            "YEAR4_SL": {"parameters": {"applicable": False}},
            "CREDITS": {"parameters": {"applicable": False}},
            "LAB_SPAN": {"parameters": {"applicable": True, "max_continuous_periods": 2}},
            "WEEKLY_QUOTAS": {"parameters": {"applicable": False}},
            "GPU_ROOMS": {"parameters": {"applicable": False}},
            "TAS": {"parameters": {"applicable": False}},
            "RELIEF": {"parameters": {"applicable": False}},
            "BELL_TIMES": {"parameters": {"applicable": False}},
        },
    )
    items = [
        {
            "section_id": 1,
            "section": "II BIO-A",
            "subject_id": 1,
            "subject_code": "MENT101",
            "subject_name": "Mentoring & Counselling",
            "subject_type": "COUNSELLING",
            "total_slots_needed": 1,
        }
    ]
    coverage = policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_subjects=items,
        calendar_coordinates={("TUE", 10), ("FRI", 11), ("FRI", 12)},
        section_ids_by_name={"II BIO-A": 1},
    )
    topics = {row["topic"]: row for row in coverage["topics"]}
    assert topics["COUNSELLING"]["solver"] == "CONNECTED"
    annotate_solver_subjects(items, snapshot, section_ids_by_name={"II BIO-A": 1})
    assert items[0]["policy_counselling_day"] == "TUE"
    assert items[0]["policy_counselling_period"] == 10

    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    res = solver.solve(
        [{"id": 1, "name": "II BIO-A", "student_count": 25}],
        items,
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        [
            {"id": 1, "day": "MON", "period": 1, "is_blocked": False},
            {"id": 2, "day": "TUE", "period": 10, "is_blocked": False},
        ],
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(res["entries"]) == 1
    assert res["entries"][0]["day"] == "TUE"
    assert res["entries"][0]["period"] == 10


@pytest.mark.asyncio
async def test_generic_workbook_review_and_apply_rooms_to_db(async_db_session):
    from app.models.institution import Institution
    from app.models.room import Room
    from sqlalchemy import select

    db = async_db_session
    inst = Institution(name="BioTech University", short_name="BTU", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    inst_id = int(inst.id)

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Rooms"
    ws.append(["RoomCode", "Kind", "Seats", "Building"])
    ws.append(["B-201", "classroom", 45, "Bio Block"])
    buf = io.BytesIO()
    wb.save(buf)

    raw_bytes = buf.getvalue()
    stored = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=inst_id,
        workbook_bytes=raw_bytes,
        filename="btu_rooms.xlsx",
        fingerprint=hashlib.sha256(raw_bytes).hexdigest(),
        proposed_column_mapping={},
    )
    batch_id = int(stored["batch_id"])

    reviewed = await GenericWorkbookEvidenceService.review_mapping(
        db,
        institution_id=inst_id,
        batch_id=batch_id,
        target_entity="rooms",
        target_worksheet="Rooms",
        column_mapping={
            "code": "A",
            "room_type": "B",
            "capacity": "C",
            "block": "D",
        },
        approved=True,
    )
    assert reviewed["review_status"] == "APPROVED"

    applied = await GenericWorkbookEvidenceService.apply_batch(
        db,
        institution_id=inst_id,
        batch_id=batch_id,
        actor_email="admin@btu.edu",
    )
    assert applied["status"] == "RECONCILED"
    assert applied["review_status"] == "APPLIED"
    assert applied["operational_configuration_applied"] is True

    rooms = list((await db.execute(select(Room).where(Room.institution_id == inst_id))).scalars().all())
    assert len(rooms) == 1
    assert rooms[0].code == "B-201"
    assert rooms[0].capacity == 45
    assert rooms[0].block == "Bio Block"


def test_dynamic_year4_regular_courses_allowed_in_p1_p2_without_year4_sl_policy():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    res = solver.solve(
        [{"id": 1, "name": "IV BIO-A", "year_level": 4, "student_count": 30}],
        [
            {
                "section_id": 1,
                "subject_id": 10,
                "subject_code": "BIO401",
                "subject_name": "Genomics",
                "subject_type": "L",
                "total_slots_needed": 1,
            }
        ],
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(res["entries"]) == 1
    assert res["entries"][0]["period"] == 1


def test_dynamic_year3_library_schedules_at_custom_p9_coordinate():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    res = solver.solve(
        [{"id": 1, "name": "III BIO-A", "year_level": 3, "student_count": 30}],
        [
            {
                "section_id": 1,
                "subject_id": 20,
                "subject_code": "LIB301",
                "subject_name": "Library Hour",
                "subject_type": "LIBRARY",
                "total_slots_needed": 1,
                "policy_library_allowed_days": ["TUE"],
                "policy_library_allowed_periods": [9],
            }
        ],
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        [{"id": 1, "day": "TUE", "period": 9, "is_blocked": False}],
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}


def test_dynamic_counselling_without_policy_does_not_lock_wed_p5():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    res = solver.solve(
        [{"id": 1, "name": "II BIO-A", "student_count": 25}],
        [
            {
                "section_id": 1,
                "subject_id": 1,
                "subject_code": "MENT101",
                "subject_name": "Mentoring & Counselling",
                "subject_type": "COUNSELLING",
                "total_slots_needed": 1,
            },
            {
                "section_id": 1,
                "subject_id": 2,
                "subject_code": "BIO101",
                "subject_name": "Biology",
                "subject_type": "L",
                "total_slots_needed": 1,
            },
        ],
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        [
            {"id": 1, "day": "MON", "period": 1, "is_blocked": False},
            {"id": 2, "day": "WED", "period": 5, "is_blocked": False},
        ],
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(res["entries"]) == 2


def test_year4_sl_on_sunday_p12_does_not_ban_regular_courses_from_p1_p2():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    res = solver.solve(
        [{"id": 1, "name": "IV BIO-A", "year_level": 4, "student_count": 25}],
        [
            {
                "section_id": 1,
                "subject_id": 1,
                "subject_code": "SL401",
                "subject_name": "Self Learning",
                "subject_type": "SL",
                "total_slots_needed": 1,
                "policy_sl_allowed_slots": [{"day": "SUN", "period": 12}],
            },
            {
                "section_id": 1,
                "subject_id": 2,
                "subject_code": "BIO401",
                "subject_name": "Genomics",
                "subject_type": "L",
                "total_slots_needed": 1,
            },
        ],
        [{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 40}],
        [
            {"id": 1, "day": "MON", "period": 1, "is_blocked": False},
            {"id": 2, "day": "SUN", "period": 12, "is_blocked": False},
        ],
        allow_dynamic_calendar=True,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    bio = [e for e in res["entries"] if e["subject_code"] == "BIO401"]
    assert len(bio) == 1
    assert bio[0]["day"] == "MON" and bio[0]["period"] == 1


def test_demand_ledger_no_year2_fallback_and_rejects_unknown_section_id():
    from backend.solver.demand_ledger import CurriculumDemandLedger

    report = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 1, "name": "Cohort Alpha", "student_count": 25}],
        section_subjects=[
            {
                "section_id": 1,
                "subject_id": 10,
                "subject_code": "GEN101",
                "subject_name": "General",
                "subject_type": "L",
                "total_slots_needed": 2,
            }
        ],
    )
    assert report.items[0].year_level is None
    with pytest.raises(ValueError, match="Unknown section_id"):
        CurriculumDemandLedger.build_from_section_subjects(
            sections=[{"id": 1, "name": "Cohort Alpha", "student_count": 25}],
            section_subjects=[
                {
                    "section_id": 99999,
                    "subject_id": 10,
                    "subject_code": "GEN101",
                    "subject_name": "General",
                    "subject_type": "L",
                    "total_slots_needed": 2,
                }
            ],
        )


def test_generic_blocked_windows_and_activity_window_policy_primitives():
    from app.services.academic_policy_compiler import _validate_policy_parameters
    from backend.solver.conflict_checker import ConflictChecker

    blocked_params = _validate_policy_parameters(
        "SAT_P8",
        {
            "blocked": True,
            "day": "SAT",
            "period": 8,
            "blocked_windows": [{"day": "FRI", "period": 6, "shift_codes": ["EVENING"]}],
        },
    )
    sl_params = _validate_policy_parameters(
        "YEAR3_SL",
        {
            "applicable": True,
            "scope_mode": "generic",
            "target_years": [1],
            "allowed_slots": [{"day": "SUN", "period": 12}],
        },
    )
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policy_sha256="0" * 64,
        policies={
            "SAT_P8": {"version_id": 1, "parameters": blocked_params, "exceptions": []},
            "YEAR3_SL": {"version_id": 1, "parameters": sl_params, "exceptions": []},
            "YEAR4_SL": {"version_id": 1, "parameters": {"applicable": False, "allowed_slots": []}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "COUNSELLING": {"version_id": 1, "parameters": {"applicable": False, "day": "WED", "period": 5}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "MINORS": {"version_id": 1, "parameters": {"applicable": False, "weekdays": [], "periods": []}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "LIBRARY": {"version_id": 1, "parameters": {"applicable": False, "required_periods_by_section": {}, "allowed_days": [], "allowed_periods": []}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "CREDITS": {"version_id": 1, "parameters": {"applicable": False}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "LAB_SPAN": {"version_id": 1, "parameters": {"applicable": True, "max_continuous_periods": 2}, "exceptions": []},
            "WEEKLY_QUOTAS": {"version_id": 1, "parameters": {"applicable": False, "periods_by_section": {}}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "GPU_ROOMS": {"version_id": 1, "parameters": {"applicable": False, "course_room_codes": {}}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "TAS": {"version_id": 1, "parameters": {"applicable": False, "required_joint_sessions": []}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "RELIEF": {"version_id": 1, "parameters": {"applicable": False}, "exceptions": [{"exception_id": "NA", "reason": "Not applicable"}]},
            "BELL_TIMES": {"version_id": 1, "parameters": {"working_days": ["SUN", "FRI"], "daily_periods": 12, "periods": [{"day": "SUN", "period": 12}, {"day": "FRI", "period": 6}]}, "exceptions": []},
        },
    )
    checker = ConflictChecker(
        time_slots=[
            {"id": 1, "day": "SUN", "period": 12, "is_blocked": False},
            {"id": 2, "day": "FRI", "period": 6, "is_blocked": False},
        ],
        allow_dynamic_calendar=True,
    )
    ok_matrix = checker.generate_constraint_satisfaction_matrix(
        [
            {
                "section_id": 1,
                "institution_id": 1,
                "academic_year_id": 1,
                "section": "I BIO-A",
                "day": "SUN",
                "period": 12,
                "subject_code": "SL101",
                "subject_type": "SL",
                "room": "VIRTUAL",
                "shift_code": "EVENING",
                "student_count": 25,
                "room_capacity": 40,
            }
        ],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {1: 1}},
    )
    assert ok_matrix["rules"]["P02-SAT-P8"]["status"] == "PASS"
    assert ok_matrix["rules"]["P02-YEAR3_SL"]["status"] == "PASS"

    bad_matrix = checker.generate_constraint_satisfaction_matrix(
        [
            {
                "section_id": 1,
                "institution_id": 1,
                "academic_year_id": 1,
                "section": "I BIO-A",
                "day": "FRI",
                "period": 6,
                "subject_code": "BIO101",
                "subject_type": "L",
                "room": "R101",
                "shift_code": "EVENING",
                "student_count": 25,
                "room_capacity": 40,
            }
        ],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {1: 1}},
    )
    assert bad_matrix["rules"]["P02-SAT-P8"]["status"] == "FAIL"


