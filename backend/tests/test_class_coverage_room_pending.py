"""Focused acceptance checks for opt-in class-complete room-pending drafts."""

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.main import app

client = TestClient(app)


def _payload():
    return {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A"],
        "generation_mode": "fresh",
        "defer_room_assignment": True,
        "publish_if_complete": True,
        "assignments": [{
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. S. Srikantha Reddy",
            "weekly_hours": 1,
            "continuous_slots": 1,
        }],
    }


@pytest.mark.asyncio
async def test_complete_room_pending_draft_persists_roomless_and_cannot_publish(wizard_persistence_prerequisites):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.class_coverage_draft import ROOM_PENDING_PROFILE
    from app.services.write_tools import publish_schedule
    from wizard_persistence_support import configure_wizard_source_demand

    payload = _payload()
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == ROOM_PENDING_PROFILE
    assert result["validation_status"] == "ROOM_PENDING"
    assert result["room_assignment_status"] == "PENDING"
    assert result["class_coverage_status"] == "COMPLETE"
    assert result["publication_status"] == "DRAFT"
    assert result["persistence_status"] == "COMMITTED"
    assert result["entries_count"] > 0
    assert all(
        row.get(key) is None
        for row in result["entries"]
        for key in ("room", "room_id", "room_code", "room_name", "raw_room_text")
    )
    for code in ("HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS"):
        assert result["constraint_matrix"]["rules"][code]["status"] == "DEFERRED"
    assert result["constraint_matrix"]["hard_rules_summary"]["deferred"] >= 3

    async with async_session_factory() as db:
        db.info["institution_id"] = 1
        version = await db.get(TimetableVersion, result["version_id"])
        assert version is not None and version.is_current is False
        assert version.constraint_config_snapshot["acceptance_profile"] == ROOM_PENDING_PROFILE
        rows = (await db.execute(select(TimetableEntry).where(
            TimetableEntry.timetable_version_id == version.id
        ))).scalars().all()
        assert rows
        assert all(row.room_id is None and row.raw_room_text is None for row in rows)
        with pytest.raises(ValueError, match="Room-pending class draft cannot be published"):
            await publish_schedule(
                db, session_id=1, entries=[], version_label="must-refuse",
                source_version_id=version.id,
            )


@pytest.mark.asyncio
async def test_incomplete_room_pending_demand_does_not_persist(wizard_persistence_prerequisites, monkeypatch):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from backend.solver.csat_solver import CPSATSolver
    from sqlalchemy import func, select
    from wizard_persistence_support import configure_wizard_source_demand

    payload = _payload()
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    original_solve = CPSATSolver.solve

    def solve_without_one_period(self, *args, **kwargs):
        result = original_solve(self, *args, **kwargs)
        if result.get("entries"):
            result["entries"] = result["entries"][:-1]
            result["status"] = "PARTIAL"
        return result

    monkeypatch.setattr(CPSATSolver, "solve", solve_without_one_period)
    async with async_session_factory() as db:
        before_versions = await db.scalar(select(func.count()).select_from(TimetableVersion))
        before_entries = await db.scalar(select(func.count()).select_from(TimetableEntry))

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code in (200, 409), response.text
    result = response.json()
    assert result.get("persistence_status") != "COMMITTED"
    assert result.get("persisted_entry_count", 0) == 0
    async with async_session_factory() as db:
        after_versions = await db.scalar(select(func.count()).select_from(TimetableVersion))
        after_entries = await db.scalar(select(func.count()).select_from(TimetableEntry))
    assert after_versions == before_versions
    assert after_entries == before_entries


@pytest.mark.asyncio
async def test_provisional_class_coverage_uses_live_demand_without_policy_or_faculty(wizard_persistence_prerequisites, monkeypatch):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.write_tools import publish_schedule
    from backend.solver.csat_solver import CPSATSolver
    from wizard_persistence_support import configure_wizard_source_demand
    from app.services import academic_policy_compiler

    source_assignments = [{
        "subject_code": "DS",
        "subject_name": "Data Structures",
        "subject_type": "L",
        "faculty_name": "",
        "weekly_hours": 1,
        "continuous_slots": 1,
    }]
    await configure_wizard_source_demand(
        section_names=["II AIML-A"], assignments=source_assignments,
    )
    payload = _payload()
    payload.update({
        "assignments": [],
        "provisional_class_coverage": True,
        "publish_if_complete": False,
    })

    async def no_approved_policy(*_args, **_kwargs):
        raise ValueError("synthetic test: no approved policy bundle")

    monkeypatch.setattr(academic_policy_compiler, "compile_approved_policy_snapshot", no_approved_policy)
    original_solve = CPSATSolver.solve
    solver_inputs = []
    solver_configs = []

    def solve_without_faculty_constraints(self, *args, **kwargs):
        solver_inputs.append(kwargs)
        solver_configs.append(self.config)
        return original_solve(self, *args, **kwargs)

    monkeypatch.setattr(CPSATSolver, "solve", solve_without_faculty_constraints)

    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "PROVISIONAL_CLASS_COVERAGE_ONLY"
    assert result["validation_status"] == "CLASS_COVERAGE_ONLY"
    assert result["class_coverage_status"] == "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
    assert result["room_assignment_status"] == "OUT_OF_SCOPE"
    assert result["academic_policy_status"] == "UNVERIFIED"
    assert result["staffing_status"] == "UNVERIFIED"
    assert result["persistence_status"] == "COMMITTED"
    assert result["publication_status"] == "DRAFT"
    assert result["is_complete"] is True
    assert result["unscheduled_demand"] == 0
    assert all(
        row.get(key) is None
        for row in result["entries"]
        for key in ("room", "room_id", "room_code", "room_name", "raw_room_text")
    )
    assert any(item["status"] == "MISSING_EXACT_COMPONENT_MAPPING" for item in result["staffing_findings"])
    assert result["constraint_matrix"]["class_coverage_acceptance"]["accepted"] is True
    assert result["constraint_matrix"]["class_coverage_acceptance"]["publishable"] is False
    assert solver_inputs and solver_inputs[0]["faculty_subject_map"] == {}
    assert solver_configs[0].inject_institutional_slots is False
    assert all(not row.get("faculty") and not row.get("faculty_name") for row in result["entries"])

    async with async_session_factory() as db:
        db.info["institution_id"] = 1
        version = await db.get(TimetableVersion, result["version_id"])
        assert version is not None and version.is_current is False
        assert version.constraint_config_snapshot["provisional_class_coverage"] is True
        assert version.constraint_config_snapshot["academic_policy_status"] == "UNVERIFIED"
        rows = (await db.execute(select(TimetableEntry).where(
            TimetableEntry.timetable_version_id == version.id
        ))).scalars().all()
        assert rows and all(row.room_id is None for row in rows)
        placement_snapshot = version.constraint_config_snapshot.get("roomless_class_placement_snapshot_v1")
        assert placement_snapshot and len(placement_snapshot["placements"]) == len(rows)
        from app.services.timetable_service import TimetableService
        readback = await TimetableService.get_version_timetable(
            db, version_id=version.id, section_name="ALL", bypass_cache=True
        )
        assert readback["academic_year_id"] == version.academic_year_id
        assert readback["entries"]
        assert all(entry["slot_shift_code"] and "slot_academic_year_id" in entry for entry in readback["entries"])
        assert readback["session_contract_status"] == "UNAVAILABLE_LEGACY"
        assert readback["class_placement_contract_status"] == "VERIFIED_ROOMLESS_CLASS_ONLY"
        assert readback["roomless_class_placement_snapshot"]["sha256"] == placement_snapshot["sha256"]
        # Even if a later workflow assigns physical rooms, this provisional
        # version lacks policy/staffing validation and must remain nonpublishable.
        for row in rows:
            row.room_id = 999
        await db.flush()
        with pytest.raises(ValueError, match="Provisional class-coverage draft cannot be published"):
            await publish_schedule(
                db, session_id=1, entries=[], version_label="must-refuse-provisional",
                source_version_id=version.id,
            )


@pytest.mark.asyncio
async def test_provisional_known_faculty_mode_uses_only_exact_component_lead(wizard_persistence_prerequisites, monkeypatch):
    """Known mappings constrain their exact component without cross-section inference."""
    from backend.solver.csat_solver import CPSATSolver
    from wizard_persistence_support import configure_wizard_source_demand
    from app.services import academic_policy_compiler

    await configure_wizard_source_demand(
        section_names=["II AIML-A"],
        assignments=[{
            "subject_code": "DS", "subject_name": "Data Structures", "subject_type": "L",
            "faculty_name": "Dr. Faculty A", "weekly_hours": 1, "continuous_slots": 1,
        }],
    )
    payload = _payload()
    payload.update({
        "assignments": [],
        "provisional_class_coverage": True,
        "provisional_use_known_faculty": True,
        "publish_if_complete": False,
    })

    async def no_approved_policy(*_args, **_kwargs):
        raise ValueError("synthetic test: no approved policy bundle")

    monkeypatch.setattr(academic_policy_compiler, "compile_approved_policy_snapshot", no_approved_policy)
    original_solve = CPSATSolver.solve
    captured = []
    captured_maps = []

    def capture_solver_inputs(self, *args, **kwargs):
        captured.extend(row.copy() for row in kwargs["section_subjects"])
        captured_maps.append(dict(kwargs["faculty_subject_map"]))
        return original_solve(self, *args, **kwargs)

    monkeypatch.setattr(CPSATSolver, "solve", capture_solver_inputs)
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["class_coverage_status"] == "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
    assert result["staffing_status"] == "UNVERIFIED"
    assert result["persistence_status"] == "COMMITTED"
    assert captured
    ds_row = next(row for row in captured if row["subject_code"] == "DS")
    assert ds_row["faculty_name"] == "Dr. Faculty A"
    assert ds_row["faculty_id"] is not None
    assert captured_maps == [{}]
    scheduled_ds = [row for row in result["entries"] if row["subject_code"] == "DS"]
    assert scheduled_ds
    assert all(not row.get("faculty") and not row.get("faculty_name") for row in result["entries"])
    assert any(item["status"] == "KNOWN_LEAD_FACULTY_CONSTRAINED" for item in result["staffing_findings"])

    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry
    from sqlalchemy import select
    async with async_session_factory() as db:
        rows = (await db.execute(select(TimetableEntry).where(
            TimetableEntry.timetable_version_id == result["version_id"]
        ))).scalars().all()
        assert rows and all(row.faculty_ids is None for row in rows)


@pytest.mark.asyncio
async def test_provisional_source_faculty_persists_lead_and_practical_cofaculty(wizard_persistence_prerequisites, monkeypatch):
    """Source leads staff L/T/P; declared practical support stays co-faculty."""
    from sqlalchemy import select
    from app.core.database import async_session_factory
    from app.models.faculty import Faculty
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.services import academic_policy_compiler
    from app.services.timetable_service import TimetableService
    from wizard_persistence_support import configure_wizard_source_demand

    await configure_wizard_source_demand(
        section_names=["II AIML-A"],
        assignments=[
            {"subject_code": "DS", "subject_name": "Data Structures", "subject_type": "L",
             "weekly_hours": 1, "faculty_name": "Dr. Faculty A"},
            {"subject_code": "DS", "subject_name": "Data Structures", "subject_type": "T",
             "weekly_hours": 1, "faculty_name": "Dr. Faculty A"},
            {"subject_code": "DS", "subject_name": "Data Structures", "subject_type": "P",
             "weekly_hours": 2, "faculty_name": "Dr. Faculty A", "co_faculty": ["Dr. Faculty B"]},
        ],
    )

    async def no_approved_policy(*_args, **_kwargs):
        raise ValueError("synthetic test: no approved policy bundle")

    monkeypatch.setattr(academic_policy_compiler, "compile_approved_policy_snapshot", no_approved_policy)
    payload = _payload()
    payload.update({
        "assignments": [],
        "provisional_class_coverage": True,
        "provisional_use_known_faculty": True,
        "provisional_persist_known_faculty": True,
        "publish_if_complete": False,
    })
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["class_coverage_status"] == "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
    assert result["staffing_status"] == "UNVERIFIED"
    assert result["publication_status"] == "DRAFT"
    assert result["persistence_status"] == "COMMITTED"

    async with async_session_factory() as db:
        db.info["institution_id"] = 1
        faculty_a = await db.scalar(select(Faculty).where(Faculty.name == "Dr. Faculty A"))
        faculty_b = await db.scalar(select(Faculty).where(Faculty.name == "Dr. Faculty B"))
        version = await db.get(TimetableVersion, result["version_id"])
        rows = (await db.execute(select(TimetableEntry).where(
            TimetableEntry.timetable_version_id == result["version_id"],
        ))).scalars().all()
        ds_rows = [row for row in rows if row.raw_subject_text in {"DS", "DS(T)", "DS(P)"}]
        assert faculty_a is not None and faculty_b is not None and version is not None
        assert version.is_current is False
        assert version.constraint_config_snapshot["provisional_persist_known_faculty"] is True
        assert sorted(row.entry_type for row in ds_rows) == ["L", "P", "P", "T"]
        by_type = {kind: [row for row in ds_rows if row.entry_type == kind] for kind in ("L", "T", "P")}
        assert all(row.faculty_ids == [faculty_a.id] for kind in ("L", "T") for row in by_type[kind])
        assert all(row.faculty_ids == [faculty_a.id, faculty_b.id] for row in by_type["P"])
        for row in ds_rows:
            links = (await db.execute(select(TimetableEntryFaculty).where(
                TimetableEntryFaculty.timetable_entry_id == row.id,
            ))).scalars().all()
            role_by_id = {link.faculty_id: link.role_type for link in links}
            assert role_by_id[faculty_a.id] == "LEAD"
            assert role_by_id.get(faculty_b.id) == ("CO_INSTRUCTOR" if row.entry_type == "P" else None)

        readback = await TimetableService.get_version_timetable(
            db, version_id=version.id, section_name="ALL", bypass_cache=True,
        )
        assert readback["class_placement_contract_status"] == "VERIFIED_ROOMLESS_CLASS_ONLY"
        placement_by_id = {item["entry_id"]: item for item in readback["roomless_class_placement_snapshot"]["placements"]}
        for row in ds_rows:
            assert placement_by_id[row.id]["faculty_ids"] == row.faculty_ids


def test_synthetic_venues_preserve_ordinary_and_joint_lab_domains():
    from app.schemas.wizard import TimetableGenerationRequest
    from app.services.class_coverage_draft import build_room_pending_solver_inputs

    assert TimetableGenerationRequest().defer_room_assignment is False
    sections, rows, rooms, groups, synthetic_codes = build_room_pending_solver_inputs(
        sections=[
            {"id": "II A", "section_record_id": 101, "name": "II A", "strength": 40},
            {"id": "II B", "section_record_id": 102, "name": "II B", "strength": 41},
        ],
        section_subjects=[
            {"section_id": "II A", "subject_id": "lab-7", "subject_code": "AI(P)", "subject_type": "P"},
            {"section_id": "II B", "subject_id": "lab-7", "subject_code": "AI(P)", "subject_type": "P"},
            {"section_id": "II A", "subject_id": "theory-3", "subject_code": "AI", "subject_type": "L", "policy_allowed_room_codes": ["physical-12"]},
        ],
        combined_groups=[{
            "group_id": "joint-ai-lab",
            "section_ids": ["II A", "II B"],
            "subject_ids_by_section": {"101": "lab-7", "102": "lab-7"},
            "subject_ids": ["AI"],
            "component_type": "P",
        }],
    )
    lab_room = next(room for room in rooms if "GROUP-" in room["code"])
    assert lab_room["room_type"] == "computer_lab"
    assert rows[0]["policy_allowed_room_codes"] == rows[1]["policy_allowed_room_codes"] == [lab_room["code"]]
    theory_row = rows[2]
    assert theory_row["policy_allowed_room_codes"][0] in synthetic_codes
    assert theory_row["policy_allowed_room_codes"] != ["physical-12"]
    assert theory_row["policy_allowed_room_codes"] != [lab_room["code"]]
    assert rooms and all(str(room["code"]).startswith("ROOM-PENDING-") for room in rooms)
    assert all(
        set(row.get("policy_allowed_room_codes") or []).issubset(synthetic_codes)
        for row in rows if row.get("policy_allowed_room_codes")
    )
    assert all(room["capacity"] > 41 for room in rooms)
    assert len(groups) == 1


def test_counselling_receives_a_synthetic_room_in_roomless_class_coverage():
    from app.services.class_coverage_draft import build_room_pending_solver_inputs

    _, rows, rooms, _, synthetic_codes = build_room_pending_solver_inputs(
        sections=[{"id": "II SYN-A", "section_record_id": 101, "name": "II SYN-A", "strength": 40}],
        section_subjects=[{
            "section_id": "II SYN-A", "subject_id": "counselling-101",
            "subject_code": "22CN001", "subject_name": "Student Counselling",
            "subject_type": "COUNSELLING", "activity_type": "L", "total_slots_needed": 1,
        }],
        combined_groups=[],
    )

    assert rows[0]["policy_allowed_room_codes"]
    assert set(rows[0]["policy_allowed_room_codes"]).issubset(synthetic_codes)
    assert rooms and all(room["code"] in synthetic_codes for room in rooms)
    assert not any("VIRTUAL" in room["code"] for room in rooms)


@pytest.mark.no_db
def test_joint_lab_room_placeholder_does_not_capture_unresolved_lecture_component():
    from app.services.class_coverage_draft import build_room_pending_solver_inputs

    _, rows, rooms, groups, _ = build_room_pending_solver_inputs(
        sections=[
            {"id": "II SYN-19", "section_record_id": 19, "name": "II SYN-19", "strength": 24},
            {"id": "II SYN-21", "section_record_id": 21, "name": "II SYN-21", "strength": 24},
        ],
        section_subjects=[
            {"section_id": "II SYN-19", "subject_id": "oop-19-L", "subject_code": "22CS203",
             "subject_type": "L", "total_slots_needed": 4},
            {"section_id": "II SYN-21", "subject_id": "oop-21-L", "subject_code": "22CS203",
             "subject_type": "L", "total_slots_needed": 2},
            {"section_id": "II SYN-19", "subject_id": "oop-19-P", "subject_code": "22CS203(P)",
             "subject_type": "P", "total_slots_needed": 2},
            {"section_id": "II SYN-21", "subject_id": "oop-21-P", "subject_code": "22CS203(P)",
             "subject_type": "P", "total_slots_needed": 2},
        ],
        combined_groups=[{
            "group_id": "COMB_04-P", "section_ids": [19, 21],
            "subject_ids_by_section": {"19": "oop-19-P", "21": "oop-21-P"},
            "subject_ids": ["22CS203"], "subject_code": "22CS203", "component_type": "P",
        }],
    )

    assert len(groups) == 1
    group_room = groups[0]["room_id"]
    lecture_rows = [row for row in rows if row["subject_type"] == "L"]
    practical_rows = [row for row in rows if row["subject_type"] == "P"]
    assert [row["total_slots_needed"] for row in lecture_rows] == [4, 2]
    assert all(row["policy_allowed_room_codes"] != [group_room] for row in lecture_rows)
    assert all(row["policy_allowed_room_codes"] == [group_room] for row in practical_rows)
    assert next(room for room in rooms if room["code"] == group_room)["room_type"] == "computer_lab"


def test_room_deferral_preserves_non_room_matrix_and_policy_failures():
    from app.services.class_coverage_draft import mark_room_rules_deferred

    def matrix(*, section_status="PASS", topic_status="CONNECTED", blockers=None, compile_error=None):
        rules = {
            code: {"category": "HARD", "status": status, "violations_count": count}
            for code, status, count in (
                ("HC-01", "PASS", 0),
                ("HC-05", "FAIL", 1),
                ("HC-06", "PASS", 0),
                ("P02-GPU-ROOMS", "FAIL", 1),
                ("HC-02", section_status, 0 if section_status == "PASS" else 1),
            )
        }
        return {
            "is_valid": False,
            "rules": rules,
            "candidate_input_integrity": {"status": "PASS"},
            "policy_topic_execution": {"status": topic_status, "blockers": blockers or []},
            "policy_compilation_error": compile_error,
            "hard_rules_summary": {},
        }

    room_only = mark_room_rules_deferred(matrix())
    assert room_only["is_valid"] is True
    assert all(room_only["rules"][code]["status"] == "DEFERRED" for code in ("HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS"))

    synthetic_rooms_make_room_checks_appear_passed = matrix()
    synthetic_rooms_make_room_checks_appear_passed["rules"]["HC-01"].update(status="PASS", violations_count=0)
    synthetic_rooms_make_room_checks_appear_passed["rules"]["HC-05"].update(status="PASS", violations_count=0)
    synthetic_rooms_make_room_checks_appear_passed["rules"]["P02-GPU-ROOMS"].update(status="PASS", violations_count=0)
    synthetic_rooms_make_room_checks_appear_passed["total_hard_violations"] = 0
    assert mark_room_rules_deferred(synthetic_rooms_make_room_checks_appear_passed)["is_valid"] is True

    non_room_hard_failure = mark_room_rules_deferred(matrix(section_status="FAIL"))
    assert non_room_hard_failure["is_valid"] is False
    topic_failure = mark_room_rules_deferred(matrix(topic_status="BLOCKED", blockers=[{"reason": "unwired"}]))
    assert topic_failure["is_valid"] is False
    compile_failure = mark_room_rules_deferred(matrix(compile_error="policy compilation failed"))
    assert compile_failure["is_valid"] is False


def test_institutional_slot_injection_override_preserves_default_and_supports_exact_source_mode():
    from backend.solver.csat_solver import SolverConfig, _should_inject_institutional_slots

    assert _should_inject_institutional_slots(SolverConfig(), 44) is True
    assert _should_inject_institutional_slots(
        SolverConfig(inject_institutional_slots=False), 44,
    ) is False
    assert _should_inject_institutional_slots(
        SolverConfig(inject_institutional_slots=True), 1,
    ) is True
