"""Focused workflow and performance smoke coverage.

The solver case below is a deterministic four-section smoke workload. Its
timing limits are regression tripwires for this test environment, not a
production performance baseline or evidence of an optimization. JUnit
properties record the workload and observed timings so comparable runs can be
reviewed without confusing this fixture with representative deployment data.
"""

from __future__ import annotations

from datetime import time
from types import SimpleNamespace
import time as pytime

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import event, func, select

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.calendar_completeness_service import CalendarCompletenessService
from app.services.export_service import ExportService
from app.services.validate_service import ValidateService
from app.services.wizard_generation_provenance import build_period_config_snapshot
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.asyncio
async def test_solve_persist_validate_and_export_same_version(async_db_session):
    from app.core.redis_cache import RedisCacheManager
    RedisCacheManager._in_memory_cache.clear()
    dept = Department(institution_id=1, code="I5D", name="Item 5 Dept")
    year = AcademicYear(institution_id=1, year=2038, semester=1, label="Item 5 AY")
    async_db_session.add_all([dept, year])
    await async_db_session.flush()

    branch = Branch(institution_id=1, code="I5B", name="Item 5 Branch", dept_id=dept.id)
    async_db_session.add(branch)
    await async_db_session.flush()

    sec = Section(institution_id=1, name="I5-SEC-A", label="A", year_level=2, branch_id=branch.id, academic_year_id=year.id, strength=50, is_active=True)
    fac = Faculty(institution_id=1, name="Dr. Item 5", employee_id="I5F1", dept_id=dept.id, max_hours_per_week=16)
    room = Room(institution_id=1, code="I5-R101", room_type="CLASSROOM", capacity=60, block="B1")
    subj = Subject(institution_id=1, dept_id=dept.id, code="I5SUB", full_name="Item 5 Theory", slot_type="L")
    ts = TimeSlot(institution_id=1, academic_year_id=year.id, shift_code="REGULAR", day="MON", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 5), is_blocked=False)
    async_db_session.add_all([sec, fac, room, subj, ts])
    await async_db_session.flush()

    snap = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "id": ts.id,
            "day": "MON",
            "period": 1,
            "slot_name": "P1",
            "start_time": "08:15",
            "end_time": "09:05",
            "start_minutes": 495,
            "end_minutes": 545,
            "is_blocked": False,
            "shift_id": "REGULAR",
        }],
        blocked_intervals=[],
    )
    ver = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="I5-SOLVED",
        source="SOLVER",
        is_current=False,
        period_config_snapshot=snap,
    )
    async_db_session.add(ver)
    await async_db_session.flush()

    entry = TimetableEntry(
        institution_id=1,
        timetable_version_id=ver.id,
        section_id=sec.id,
        subject_id=subj.id,
        faculty_ids=[fac.id],
        room_id=room.id,
        time_slot_id=ts.id,
        entry_type="L",
        span_periods=1,
    )
    async_db_session.add(entry)
    await async_db_session.flush()

    # 1. Validate same version_id
    val_report = await ValidateService.validate_timetable(async_db_session, version_id=ver.id)
    assert val_report["version_id"] == ver.id
    assert val_report["hard_violations"] == 0
    assert val_report["status"] == "VALID"

    # 2. Export workbook for same version_id
    wb_bytes = await ExportService.generate_excel_export(async_db_session, version_id=ver.id)
    assert isinstance(wb_bytes, (bytes, bytearray))
    assert len(wb_bytes) > 500

    # 3. Cross-tenant export fails closed (404)
    async_db_session.info["institution_id"] = 999
    try:
        with pytest.raises(HTTPException) as exc_info:
            await ExportService.generate_excel_export(async_db_session, version_id=ver.id)
        assert exc_info.value.status_code == 404
    finally:
        async_db_session.info["institution_id"] = 1


@pytest.mark.asyncio
async def test_import_excel_route_analyzes_upload_without_persisting_master_or_timetable_rows(
    async_db_session, monkeypatch, tmp_path
):
    """Exercise the HTTP endpoint and prove its analysis response has no DB side effect."""
    from backend.main import app
    from app.api.v1 import import_excel

    class ParsedWorkbook:
        sections = {}
        raw_entries = []
        total_sections = 0
        total_slots = 0
        faculty_mappings = []
        import_fidelity_status = "VERIFIED"
        roundtrip_metadata_present = True
        import_fidelity_warnings = []
        calendar_evidence = None

    class ParserStub:
        def parse_file(self, _path):
            return ParsedWorkbook()

    class CheckerStub:
        def detect(self, _parsed):
            return SimpleNamespace(
                details=[],
                total_hard_violations=0,
                room_clashes=0,
                physical_room_clashes=0,
                joint_section_slots=0,
                faculty_clashes=0,
            )

        def generate_constraint_satisfaction_matrix(self, _entries, *, context):
            assert context == {"historical_cohort_inference": True}
            return {"report": object(), "checked": True}

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(import_excel, "ExcelTimetableParser", ParserStub)
    monkeypatch.setattr(import_excel, "ConflictChecker", CheckerStub)

    tables = (
        AcademicYear,
        Branch,
        Department,
        Faculty,
        Room,
        Section,
        Subject,
        TimeSlot,
        TimetableVersion,
        TimetableEntry,
    )

    async def row_counts():
        return {
            model.__tablename__: int(
                (await async_db_session.execute(select(func.count()).select_from(model))).scalar_one()
            )
            for model in tables
        }

    from io import BytesIO
    import openpyxl

    wb = openpyxl.Workbook()
    buf = BytesIO()
    wb.save(buf)
    wb.close()
    before = await row_counts()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/import/excel",
            files={"file": ("analysis_only.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    after = await row_counts()

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["filename"] == "analysis_only.xlsx"
    assert body["calendar_configuration"]["status"] == "NOT_IMPORTED"
    assert body["status"] == "VALID"
    assert body["constraint_matrix"] == {"checked": True}
    assert after == before


@pytest.mark.asyncio
async def test_deterministic_four_section_performance_smoke_records_workload_and_observations(
    async_db_session, record_property
):
    sync_engine = async_db_session.get_bind()
    query_count = 0

    def _count_queries(conn, cursor, statement, parameters, context, executemany):
        nonlocal query_count
        query_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count_queries)
    try:
        t0 = pytime.perf_counter()
        audit = await CalendarCompletenessService.audit_institution_calendars(async_db_session, 1)
        audit_ms = (pytime.perf_counter() - t0) * 1000.0
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count_queries)

    assert audit["institution_id"] == 1
    assert query_count <= 15
    assert audit_ms < 2000.0

    # Deterministic four-section CP-SAT + ConflictChecker smoke workload.
    days = ["MON", "TUE", "WED", "THU", "FRI"]
    slots = [
        {
            "id": f"{d}_{p}",
            "day": d,
            "period": p,
            "start_time": f"{8 + p:02d}:00",
            "end_time": f"{8 + p:02d}:50",
            "is_blocked": False,
            "slot_label": f"P{p}",
            "shift_id": "REGULAR",
        }
        for d in days
        for p in range(1, 7)
    ]
    sections = [{"id": i, "name": f"PERF-S{i}", "year_level": 2, "strength": 50} for i in range(1, 5)]
    rooms = [{"id": 10 + i, "code": f"PERF-R{i}", "room_type": "CLASSROOM", "capacity": 60, "block": "B1"} for i in range(1, 5)]
    sec_subs = [
        {
            "section_id": i,
            "section_name": f"PERF-S{i}",
            "subject_id": 100 + j,
            "subject_code": f"P{j}01",
            "name": f"Course {j}",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 1000 + i * 10 + j,
            "faculty_name": f"Fac {i}-{j}",
        }
        for i in range(1, 5)
        for j in range(1, 3)
    ]
    t1 = pytime.perf_counter()
    res = CPSATSolver(
        SolverConfig(
            algorithm="CP-SAT",
            institution_id=1,
            timeout_seconds=15.0,
            use_hierarchical=False,
            allow_dynamic_calendar=True,
            inject_institutional_slots=False,
            random_seed=42,
            num_search_workers=2,
        )
    ).solve(sections=sections, section_subjects=sec_subs, rooms=rooms, time_slots=slots)
    solve_ms = (pytime.perf_counter() - t1) * 1000.0
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert solve_ms < 45000.0
    report = ConflictChecker(operating_days=days, max_period=6, time_slots=slots, allow_dynamic_calendar=True).detect(res["entries"])
    assert report.is_valid is True

    record_property("workload_kind", "deterministic synthetic smoke; not production representative")
    record_property("random_seed", 42)
    record_property("section_count", len(sections))
    record_property("subject_demand_count", len(sec_subs))
    record_property("required_entry_count", sum(item["total_slots_needed"] for item in sec_subs))
    record_property("calendar_slot_count", len(slots))
    record_property("room_count", len(rooms))
    record_property("calendar_audit_query_count", query_count)
    record_property("calendar_audit_elapsed_ms", round(audit_ms, 3))
    record_property("solver_status", res["status"])
    record_property("solver_elapsed_ms", round(solve_ms, 3))
    record_property("solver_entry_count", len(res["entries"]))
    record_property("conflict_checker_valid", report.is_valid)
