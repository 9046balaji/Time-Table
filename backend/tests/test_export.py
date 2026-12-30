import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from datetime import date, time
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
async def _seed_published_export_version():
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
                id=1, name="Test Export Institute", code="TEI",
                working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
                daily_periods=8,
            )
            db.add(inst)
            await db.flush()
        ay = AcademicYear(id=1, institution_id=1, year=2025, semester=1, label="2025-26", is_current=True)
        dept = Department(id=1, institution_id=1, code="CSE", name="CSE")
        branch = Branch(id=1, institution_id=1, dept_id=1, code="CSBS", name="CSBS")
        sec = Section(id=1, institution_id=1, branch_id=1, year_level=2, label="A", name="II CSBS", strength=60, academic_year_id=1)
        sub_l = Subject(id=1, institution_id=1, dept_id=1, code="CS201", name="Data Structures", subject_type="L")
        sub_p = Subject(id=2, institution_id=1, dept_id=1, code="CS201L", name="DS Lab", subject_type="P")
        fac = Faculty(id=1, institution_id=1, dept_id=1, employee_id="EXP01", name="Dr. Export", designation="Professor", cadre="PROFESSOR", max_hours_per_week=16)
        r1 = Room(id=1, institution_id=1, dept_id=1, code="R101", room_type="CLASSROOM", capacity=60, block="A")
        r2 = Room(id=2, institution_id=1, dept_id=1, code="LAB1", room_type="LAB", capacity=60, block="A")
        db.add_all([ay, dept, branch, sec, sub_l, sub_p, fac, r1, r2])
        await db.flush()

        slots = []
        teaching_slots = []
        slot_id = 1
        for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
            for period in range(1, 9):
                st = time(8 + period - 1, 0)
                et = time(8 + period - 1, 50)
                ts = TimeSlot(
                    id=slot_id, institution_id=1, academic_year_id=1, shift_code="REGULAR",
                    day=day, period=period, slot_label=f"P{period}", start_time=st, end_time=et,
                    coordinate_span=1, is_blocked=False,
                )
                slots.append(ts)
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
            id=5, institution_id=1, academic_year_id=1, version_label="v5-export",
            is_current=True, source="WIZARD", valid_from=date.today(),
            period_config_snapshot=snap,
        )
        db.add(ver)
        await db.flush()
        db.add_all([
            TimetableEntry(institution_id=1, timetable_version_id=5, section_id=1, subject_id=1, room_id=1, time_slot_id=1, faculty_ids=[1], entry_type="L", span_periods=1),
            TimetableEntry(institution_id=1, timetable_version_id=5, section_id=1, subject_id=2, room_id=2, time_slot_id=3, faculty_ids=[1], entry_type="P", span_periods=2),
            TimetableEntry(institution_id=1, timetable_version_id=5, section_id=1, subject_id=2, room_id=2, time_slot_id=4, faculty_ids=[1], entry_type="P", span_periods=2),
        ])
        await db.commit()


def test_export_excel_endpoint():
    response = client.post("/api/v1/export/excel")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert len(response.content) > 1000  # Non-empty binary Excel workbook file


def test_export_pdf_endpoint():
    response = client.post("/api/v1/export/pdf/sections")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert response.content.rstrip().endswith(b"%%EOF")


def test_export_json_endpoint():
    response = client.get("/api/v1/export/json")
    assert response.status_code == 200
    data = response.json()
    assert "entries" in data
    assert isinstance(data["entries"], list)


def test_export_excel_lab_horizontal_merge():
    """Verify continuous lab sessions are horizontally merged in Excel export."""
    import io
    import openpyxl  # type: ignore

    response = client.post("/api/v1/export/excel")
    assert response.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(response.content))
    assert len(wb.sheetnames) >= 1
    has_merged = any(len(ws.merged_cells.ranges) > 0 for ws in wb.worksheets)
    assert has_merged is True


def test_export_head_request():
    """Verify HEAD requests on export endpoints succeed with 200 without 405 Method Not Allowed."""
    response = client.head("/api/v1/export/excel/section/II%20CSBS?version_id=5")
    assert response.status_code == 200
    assert "content-disposition" in response.headers


if __name__ == "__main__":
    test_export_excel_endpoint()
    test_export_pdf_endpoint()
    test_export_json_endpoint()
    test_export_excel_lab_horizontal_merge()
    test_export_head_request()
