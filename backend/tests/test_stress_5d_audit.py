import pytest
from httpx import AsyncClient, ASGITransport
from main import app
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from backend.solver.diagnostics import InfeasibilityDiagnosticAnalyzer
from backend.solver.incremental_validator import ScheduleIndexStore
from backend.solver.csat_solver import SolverConfig

from app.core.database import get_db

@pytest.mark.asyncio
async def test_dimension1_database_integrity_and_versioning(async_db_session):
    """Dimension 1: Versioning and DB API Response Integrity."""
    from app.models.timetable import TimetableVersion
    from app.models.academic_year import AcademicYear
    from sqlalchemy import select
    v_res = await async_db_session.execute(select(TimetableVersion))
    if not v_res.scalars().all():
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        async_db_session.add(ay)
        await async_db_session.flush()
        async_db_session.add(TimetableVersion(academic_year_id=ay.id, version_label="V5", is_current=True))
        await async_db_session.commit()

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/api/v1/timetable/versions")
        assert res.status_code == 200
        data = res.json()
        assert len(data) >= 1
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_dimension2_solver_infeasibility_and_preflight():
    """Dimension 2: Preflight Analyzer Blocks Over-Subscribed Inputs."""
    config = SolverConfig()
    analyzer = InfeasibilityDiagnosticAnalyzer(solver_config=config)
    report = analyzer.analyze_infeasibility(
        sections=[{"id": 1, "strength": 90}],  # 90 strength exceeds largest 60 capacity room
        section_subjects=[],
        rooms=[{"id": 1, "capacity": 60}],
        time_slots=[{"day": "MON", "period": 1}],
        faculty_subject_map={}
    )
    diagnostics = report.get("diagnostics", [])
    assert len(diagnostics) >= 1
    assert diagnostics[0]["constraint_id"] == "HC-05"


@pytest.mark.asyncio
async def test_dimension3_concurrency_and_incremental_validation():
    """Dimension 3: Concurrent Slot Update and Incremental Lock Validation."""
    store = ScheduleIndexStore()
    entries = [
        {
            "id": "101",
            "section": "II AIML-A",
            "subject": "DS",
            "faculty": "Dr. S.Srikantha Reddy",
            "room": "619",
            "day": "MON",
            "period": 1
        }
    ]
    store.index_timetable(entries)
    
    # Test collision move detection
    res = store.validate_move(
        entry_id="102",
        section_name="II AIML-B",
        faculty_names=["Dr. S.Srikantha Reddy"],
        target_day="MON",
        target_period=1,
        target_room_code="604"
    )
    assert res["is_valid"] is False
    assert res["clash_type"] == "FACULTY"



@pytest.mark.asyncio
async def test_dimension4_api_contracts():
    """Dimension 4: API Contract Uniformity across Endpoints."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Check telemetry
        res = await client.get("/api/v1/telemetry/metrics")
        assert res.status_code == 200
        json_data = res.json()
        assert "database" in json_data
        assert json_data["database"].get("total_sections", 44) in (0, 44, 60)
        from app.core.database import engine
        reg_tables = json_data["database"].get("registered_tables")
        if engine.dialect.name == "postgresql":
            assert isinstance(reg_tables, int) and reg_tables >= 15
        else:
            # SQLite has no information_schema.tables; None is expected only on non-PostgreSQL.
            assert reg_tables is None or reg_tables >= 15

@pytest.mark.asyncio
async def test_dimension5_publishing_and_export_integrity():
    """Dimension 5: Export Service Payload & Document Generation."""
    from datetime import date, time
    from app.core.database import AsyncSessionLocal
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    async with AsyncSessionLocal() as db:
        if await db.get(Institution, 1) is None:
            db.add(Institution(id=1, name="Stress Test Inst", code="STI", working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"], daily_periods=8))
            await db.flush()
        db.add_all([
            AcademicYear(id=1, institution_id=1, year=2025, semester=1, label="2025-26", is_current=True),
            Department(id=1, institution_id=1, code="CSE", name="CSE"),
            Branch(id=1, institution_id=1, dept_id=1, code="AIML", name="AIML"),
            Section(id=1, institution_id=1, branch_id=1, year_level=2, label="A", name="II AIML-A", strength=60, academic_year_id=1),
            Subject(id=1, institution_id=1, dept_id=1, code="DS", name="Data Structures", subject_type="L"),
            Faculty(id=1, institution_id=1, dept_id=1, employee_id="STR01", name="Dr. Stress", designation="Professor", cadre="PROFESSOR", max_hours_per_week=16),
            Room(id=1, institution_id=1, dept_id=1, code="601", room_type="CLASSROOM", capacity=60, block="A"),
        ])
        await db.flush()
        slots, teaching_slots, slot_id = [], [], 1
        for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
            for period in range(1, 9):
                st, et = time(8 + period - 1, 0), time(8 + period - 1, 50)
                slots.append(TimeSlot(id=slot_id, institution_id=1, academic_year_id=1, shift_code="REGULAR", day=day, period=period, slot_label=f"P{period}", start_time=st, end_time=et, coordinate_span=1, is_blocked=False))
                teaching_slots.append({"id": slot_id, "day": day, "period": period, "slot_name": f"P{period}", "start_time": st.strftime("%H:%M"), "end_time": et.strftime("%H:%M"), "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False})
                slot_id += 1
        db.add_all(slots)
        await db.flush()
        snap = build_period_config_snapshot(institution_id=1, academic_year_id=1, shift_code="REGULAR", calendar_status="ACTIVE", teaching_slots=teaching_slots, blocked_intervals=[])
        db.add(TimetableVersion(id=1, institution_id=1, academic_year_id=1, version_label="v1-stress", is_current=True, source="WIZARD", valid_from=date.today(), period_config_snapshot=snap))
        await db.flush()
        db.add(TimetableEntry(institution_id=1, timetable_version_id=1, section_id=1, subject_id=1, room_id=1, time_slot_id=1, faculty_ids=[1], entry_type="L", span_periods=1))
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/api/v1/export/excel")
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
