import pytest
from httpx import AsyncClient, ASGITransport
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from datetime import date, time
from main import app


@pytest.fixture(autouse=True)
async def _seed_mission_simulator_timetable():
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
        inst = await db.get(Institution, 1)
        if inst is None:
            inst = Institution(
                id=1, name="Test Sim Institute", code="TSI",
                working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
                daily_periods=8,
            )
            db.add(inst)
            await db.flush()
        ay = AcademicYear(id=1, institution_id=1, year=2025, semester=1, label="2025-26", is_current=True)
        dept = Department(id=1, institution_id=1, code="AIML", name="AIML")
        branch = Branch(id=1, institution_id=1, dept_id=1, code="AIML", name="AIML")
        sec = Section(id=1, institution_id=1, branch_id=1, year_level=2, label="A", name="II AIML-A", strength=60, academic_year_id=1)
        sub = Subject(id=1, institution_id=1, dept_id=1, code="DS", name="Data Structures", subject_type="L")
        fac = Faculty(id=1, institution_id=1, dept_id=1, employee_id="SIM01", name="Dr. S. Srikantha Reddy", designation="Professor", cadre="PROFESSOR", max_hours_per_week=16)
        fac2 = Faculty(id=2, institution_id=1, dept_id=1, employee_id="SIM02", name="Dr. Backup Faculty", designation="Assistant Professor", cadre="ASSISTANT_PROFESSOR", max_hours_per_week=16)
        r1 = Room(id=1, institution_id=1, dept_id=1, code="604", room_type="CLASSROOM", capacity=60, block="A")
        r2 = Room(id=2, institution_id=1, dept_id=1, code="605", room_type="CLASSROOM", capacity=60, block="A")
        db.add_all([ay, dept, branch, sec, sub, fac, fac2, r1, r2])
        await db.flush()

        slots = []
        teaching_slots = []
        slot_id = 1
        for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
            for period in range(1, 9):
                st = time(8 + period - 1, 0)
                et = time(8 + period - 1, 50)
                slots.append(TimeSlot(
                    id=slot_id, institution_id=1, academic_year_id=1, shift_code="REGULAR",
                    day=day, period=period, slot_label=f"P{period}", start_time=st, end_time=et,
                    coordinate_span=1, is_blocked=False,
                ))
                teaching_slots.append({
                    "id": slot_id, "day": day, "period": period, "slot_name": f"P{period}",
                    "start_time": st.strftime("%H:%M"), "end_time": et.strftime("%H:%M"),
                    "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False,
                })
                slot_id += 1
        db.add_all(slots)
        await db.flush()

        snap = build_period_config_snapshot(
            institution_id=1, academic_year_id=1, shift_code="REGULAR",
            calendar_status="persisted_tenant_institution_and_time_slot_rows",
            teaching_slots=teaching_slots, blocked_intervals=[],
        )
        ver = TimetableVersion(
            id=1, institution_id=1, academic_year_id=1, version_label="v1-sim",
            is_current=True, source="WIZARD", valid_from=date.today(),
            period_config_snapshot=snap,
        )
        db.add(ver)
        await db.flush()
        db.add(TimetableEntry(
            institution_id=1, timetable_version_id=1, section_id=1, subject_id=1,
            room_id=1, time_slot_id=1, faculty_ids=[1], entry_type="L", span_periods=1,
        ))
        await db.commit()


@pytest.mark.asyncio
async def test_mission_simulator_all_scenarios():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create Session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test mission simulator scenarios", "priority": ["hard_constraints"]},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        from app.api.v1.agent import _last_simulation_times, _in_progress_simulations
        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 1. Room Failure
        rf_res = await client.post(
            "/api/v1/agent/simulate/room_failure",
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"]},
        )
        assert rf_res.status_code == 200
        rf_data = rf_res.json()
        assert rf_data["scenario"] == "room_failure"
        assert rf_data["event_type"] == "ROOM_UNAVAILABLE"
        assert "repair_recommendation" in rf_data

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 2. Faculty Absence
        fa_res = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert fa_res.status_code == 200
        fa_data = fa_res.json()
        assert fa_data["scenario"] == "faculty_absence"
        assert fa_data["event_type"] == "FACULTY_UNAVAILABLE"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 3. Capacity Surge
        cs_res = await client.post(
            "/api/v1/agent/simulate/capacity_surge",
            json={"session_id": session_id, "target_code": "601", "extra": {"new_student_count": 95}},
        )
        assert cs_res.status_code == 200
        assert cs_res.json()["scenario"] == "capacity_surge"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 4. Priority Reroute
        pr_res = await client.post(
            "/api/v1/agent/simulate/priority_reroute",
            json={"session_id": session_id, "target_code": "IV AIML-A"},
        )
        assert pr_res.status_code == 200
        assert pr_res.json()["scenario"] == "priority_reroute"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 5. Constraint Adjustment
        ca_res = await client.post(
            "/api/v1/agent/simulate/constraint_adjustment",
            json={"session_id": session_id, "target_code": "HC-08"},
        )
        assert ca_res.status_code == 200
        assert ca_res.json()["scenario"] == "constraint_adjustment"


@pytest.mark.asyncio
async def test_mission_simulator_rate_limiting_cooldown_enforced(monkeypatch):
    """Verify that rapid consecutive simulation requests trigger HTTP 429 cooldown."""
    import time
    clock = {'now': 100.0}
    monkeypatch.setattr(time, 'time', lambda: clock['now'])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create Session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test mission simulator cooldown enforcement", "priority": ["hard_constraints"]},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        from app.api.v1.agent import _last_simulation_times, _in_progress_simulations
        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # Call 1: Should succeed
        res1 = await client.post(
            "/api/v1/agent/simulate/room_failure",
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"]},
        )
        assert res1.status_code == 200

        # Call 2: Immediate follow-up WITHOUT clearing _last_simulation_times MUST trigger 429
        res2 = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert res2.status_code == 429, f"Expected 429 Too Many Requests, got {res2.status_code}: {res2.text}"
        assert "Simulation cooldown active" in res2.json()["detail"]

        # Advance only the API cooldown clock; scheduler timing cannot affect this assertion.
        clock['now'] += 1.05
        res3 = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert res3.status_code == 200, res3.text
        assert res3.json()["scenario"] == "faculty_absence"

