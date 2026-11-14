import pytest
import os
import sys
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.main import app

client = TestClient(app)


def test_wizard_solve_endpoint():
    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A", "II AIML-B"],
        "preferred_block": "Block-VI (601-619)",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS",
                "subject_name": "Data Structures",
                "subject_type": "L",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "weekly_hours": 3,
                "continuous_slots": 1
            },
            {
                "subject_code": "AI(P)",
                "subject_name": "Artificial Intelligence Lab",
                "subject_type": "P",
                "faculty_name": "Dr. B. Sudha Rani",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] > 0



def test_wizard_solve_multi_faculty_lab():
    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A", "II AIML-B"],
        "preferred_block": "Block-VI (601-619)",
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS(P)",
                "subject_name": "Data Structures Lab",
                "subject_type": "P",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "co_faculty": ["P. Girija", "K. Nikhitha", "Mr. Mahendra Varma"],
                "weekly_hours": 2,
                "continuous_slots": 2
            },
            {
                "subject_code": "DBMS",
                "subject_name": "Database Management Systems",
                "subject_type": "L",
                "faculty_name": "P. Girija",
                "weekly_hours": 3,
                "continuous_slots": 1
            }
        ]
    }

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] > 0



def test_wizard_solve_iii_year_with_minor_honors():
    payload = {
        "branch": "AIML",
        "year_level": "III Year",
        "sections": ["III AIML-A", "III AIML-B"],
        "preferred_block": "AFTF High-GPU Labs",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DL(P)",
                "subject_name": "Deep Learning Practical Lab",
                "subject_type": "P",
                "faculty_name": "Dr. Eva Patel",
                "co_faculty": ["V. Amarnath"],
                "weekly_hours": 2,
                "continuous_slots": 2
            },
            {
                "subject_code": "MINORHONOR",
                "subject_name": "Synchronized Minors / Honors",
                "subject_type": "P",
                "faculty_name": "A. Hruday Raj",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] in (8, 16)


async def _ensure_test_fixtures():
    from app.core.database import async_session_factory
    from app.models.academic_year import AcademicYear
    from app.models.department import Department
    from app.models.branch import Branch
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.time_slot import TimeSlot
    from sqlalchemy import select
    from datetime import time

    async with async_session_factory() as db:
        existing_sec = await db.scalar(select(Section).where(Section.name == "II AIML-A"))
        if existing_sec:
            return

        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        db.add(ay)
        await db.flush()

        dept = Department(code="ACSE", name="Advanced CSE")
        db.add(dept)
        await db.flush()

        branch = Branch(dept_id=dept.id, code="AIML", name="Artificial Intelligence & Machine Learning")
        db.add(branch)
        await db.flush()

        sec_a = Section(name="II AIML-A", label="A", year_level=2, branch_id=branch.id, academic_year_id=ay.id, strength=60)
        sec_b = Section(name="II AIML-B", label="B", year_level=2, branch_id=branch.id, academic_year_id=ay.id, strength=60)
        db.add_all([sec_a, sec_b])

        sub_ds = Subject(code="DS", full_name="Data Structures", slot_type="L", dept_id=dept.id)
        sub_ai = Subject(code="AI", full_name="Artificial Intelligence", slot_type="P", is_lab=True, dept_id=dept.id)
        sub_dbms = Subject(code="DBMS", full_name="Database Management Systems", slot_type="L", dept_id=dept.id)
        db.add_all([sub_ds, sub_ai, sub_dbms])

        fac1 = Faculty(name="Dr. S. Srikantha Reddy", designation="Associate Professor", dept_id=dept.id)
        fac2 = Faculty(name="Dr. B. Sudha Rani", designation="Assistant Professor", dept_id=dept.id)
        fac3 = Faculty(name="P. Girija", designation="Assistant Professor", dept_id=dept.id)
        db.add_all([fac1, fac2, fac3])

        r1 = Room(code="601", room_type="classroom", capacity=70, block="Block-VI")
        r2 = Room(code="AFTF-12", room_type="gpu_lab", capacity=70, block="Block-VI")
        db.add_all([r1, r2])

        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        for d in days:
            for p in range(1, 9):
                ts = TimeSlot(
                    day=d,
                    period=p,
                    slot_label=f"P{p}",
                    start_time=time(8 + p, 0),
                    end_time=time(8 + p, 50),
                    is_blocked=False
                )
                db.add(ts)
        await db.commit()


@pytest.mark.asyncio
async def test_wizard_fresh_generation_database_integrity():
    await _ensure_test_fixtures()

    from app.core.database import async_session_factory
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from sqlalchemy import select, func

    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A"],
        "preferred_block": "Block-VI (601-619)",
        "generation_mode": "fresh",
        "is_incremental": False,
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS",
                "subject_name": "Data Structures",
                "subject_type": "L",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "weekly_hours": 3,
                "continuous_slots": 1
            },
            {
                "subject_code": "AI(P)",
                "subject_name": "Artificial Intelligence Lab",
                "subject_type": "P",
                "faculty_name": "Dr. B. Sudha Rani",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    version_id = data["version_id"]
    assert version_id is not None

    async with async_session_factory() as db:
        v_res = await db.execute(select(TimetableVersion).where(TimetableVersion.id == version_id))
        ver = v_res.scalar_one()
        # Partial 1-section fresh solve must remain draft (is_current=False) to prevent overwriting active timetable
        assert ver.is_current is False
        assert ver.version_label.startswith("V")

        # Verify all entries have non-null subject_id and are linked in timetable_entry_faculty
        entries_res = await db.execute(
            select(TimetableEntry).where(TimetableEntry.timetable_version_id == version_id)
        )
        entries = entries_res.scalars().all()
        assert len(entries) > 0

        null_subjects = [e for e in entries if e.subject_id is None]
        assert len(null_subjects) == 0, f"Found {len(null_subjects)} entries with null subject_id!"

        fac_links_count = await db.scalar(
            select(func.count(TimetableEntryFaculty.id))
            .join(TimetableEntry, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
            .where(TimetableEntry.timetable_version_id == version_id)
        )
        assert (fac_links_count or 0) > 0, "No faculty links found in timetable_entry_faculty for fresh version!"


@pytest.mark.asyncio
async def test_wizard_branch_version_faculty_cloning():
    await _ensure_test_fixtures()

    from app.core.database import async_session_factory
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from sqlalchemy import select, func

    # Step 1: Find or create active base version with scheduled entries
    active_version_id = None
    async with async_session_factory() as db:
        res = await db.execute(
            select(TimetableVersion.id)
            .where(TimetableVersion.is_current == True)
            .order_by(TimetableVersion.id.desc())
        )
        active_version_id = res.scalar()

    if active_version_id is None:
        fresh_payload = {
            "branch": "AIML",
            "year_level": "II Year",
            "sections": ["II AIML-A"],
            "preferred_block": "Block-VI (601-619)",
            "generation_mode": "fresh",
            "is_incremental": False,
            "max_daily_teaching_hours": 5,
            "max_classes_per_teacher_per_day": 5,
            "assignments": [
                {
                    "subject_code": "DS",
                    "subject_name": "Data Structures",
                    "subject_type": "L",
                    "faculty_name": "Dr. S. Srikantha Reddy",
                    "weekly_hours": 3,
                    "continuous_slots": 1
                }
            ]
        }
        fresh_resp = client.post("/api/v1/solve/generate-from-wizard", json=fresh_payload)
        assert fresh_resp.status_code == 200
        active_version_id = fresh_resp.json()["version_id"]

    assert active_version_id is not None

    # Step 2: Request incremental solve with branch_new_version=True
    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-B"],
        "generation_mode": "incremental",
        "is_incremental": True,
        "target_version_id": active_version_id,
        "branch_new_version": True,
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DBMS",
                "subject_name": "Database Management Systems",
                "subject_type": "L",
                "faculty_name": "P. Girija",
                "weekly_hours": 3,
                "continuous_slots": 1
            }
        ]
    }

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    branched_version_id = data["version_id"]
    assert branched_version_id != active_version_id

    # Step 3: Verify the branched version has cloned entries AND their child faculty records
    async with async_session_factory() as db:
        cloned_entries_res = await db.execute(
            select(TimetableEntry).where(TimetableEntry.timetable_version_id == branched_version_id)
        )
        cloned_entries = cloned_entries_res.scalars().all()
        assert len(cloned_entries) > 0

        # Verify child faculty links exist for cloned entries
        cloned_fac_links_count = await db.scalar(
            select(func.count(TimetableEntryFaculty.id))
            .join(TimetableEntry, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
            .where(TimetableEntry.timetable_version_id == branched_version_id)
        )
        assert (cloned_fac_links_count or 0) > 0, "Branched version failed to clone faculty associations in join table!"



