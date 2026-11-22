"""Persistence after a mocked institutional-policy decision; real gates covered separately."""
import pytest
import os
import sys
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.main import app

client = TestClient(app)


async def _assert_saved_entries(response):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from sqlalchemy import select, func
    assert response["version_id"] is not None
    async with async_session_factory() as session:
        assert await session.get(TimetableVersion, response["version_id"]) is not None
        count = await session.scalar(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.timetable_version_id == response["version_id"]))
        assert count == response["entries_count"]


@pytest.mark.asyncio
async def test_wizard_solve_endpoint(wizard_persistence_prerequisites):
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

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] > 0
    await _assert_saved_entries(data)



@pytest.mark.asyncio
async def test_wizard_solve_multi_faculty_lab(wizard_persistence_prerequisites):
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

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] > 0
    await _assert_saved_entries(data)
    from app.core.database import async_session_factory
    from app.models.faculty import Faculty
    from app.models.timetable import TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from sqlalchemy import select
    async with async_session_factory() as session:
        rows = (await session.execute(select(TimetableEntry.id, Faculty.name)
            .join(TimetableEntryFaculty, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
            .join(Faculty, Faculty.id == TimetableEntryFaculty.faculty_id)
            .where(TimetableEntry.timetable_version_id == data["version_id"], TimetableEntry.entry_type == "P"))).all()
    names_by_entry = {}
    for entry_id, name in rows:
        names_by_entry.setdefault(entry_id, set()).add(name)
    assert names_by_entry
    assert all(names == {"Dr. S. Srikantha Reddy", "P. Girija", "K. Nikhitha", "Mr. Mahendra Varma"}
               for names in names_by_entry.values())



@pytest.mark.asyncio
async def test_wizard_solve_iii_year_with_minor_honors(wizard_persistence_prerequisites):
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

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["hard_violations"] == 0
    assert data["entries_count"] in (8, 16)
    await _assert_saved_entries(data)


@pytest.mark.asyncio
async def test_wizard_fresh_generation_database_integrity(wizard_persistence_prerequisites):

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

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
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
async def test_wizard_branch_version_faculty_cloning(wizard_persistence_prerequisites):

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
        from wizard_persistence_support import configure_wizard_source_demand
        await configure_wizard_source_demand(
            section_names=fresh_payload["sections"], assignments=fresh_payload["assignments"]
        )
        fresh_resp = client.post("/api/v1/solve/generate-from-wizard", json=fresh_payload)
        assert fresh_resp.status_code == 200
        active_version_id = fresh_resp.json()["version_id"]

    assert active_version_id is not None

    def entry_faculty_rows(version_id):
        return select(TimetableEntry.section_id, TimetableEntry.subject_id, TimetableEntry.time_slot_id,
                      TimetableEntry.room_id, TimetableEntry.entry_type, TimetableEntry.span_periods,
                      TimetableEntryFaculty.faculty_id, TimetableEntryFaculty.role_type).join(
            TimetableEntryFaculty, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id
        ).where(TimetableEntry.timetable_version_id == version_id)

    async with async_session_factory() as db:
        original_rows = set((await db.execute(entry_faculty_rows(active_version_id))).all())
    assert original_rows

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

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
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
        source_sections = {row[0] for row in original_rows}
        branch_rows = set((await db.execute(entry_faculty_rows(branched_version_id))).all())
        assert {row for row in branch_rows if row[0] in source_sections} == original_rows
        assert set((await db.execute(entry_faculty_rows(active_version_id))).all()) == original_rows



