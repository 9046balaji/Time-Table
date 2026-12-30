import pytest

from backend.solver.dynamic_constraint_compiler import (
    is_room_eligible_for_profile,
    preflight_pigeonhole_audit,
)


@pytest.mark.no_db
def test_room_eligibility_resolves_section_profile_by_persisted_record_id():
    eligible = is_room_eligible_for_profile(
        section_id="Y2-A",
        section_record_id=41,
        subject_id=101,
        room={"id": 9, "capacity": 40, "room_type": "classroom"},
        section_strength=30,
        room_profiles={9: {"allowed_shift_codes": ["EVENING"]}},
        section_profiles={41: {"shift_code": "MORNING"}},
    )

    assert eligible is False


@pytest.mark.no_db
def test_room_eligibility_rejects_missing_capacity_or_strength():
    assert is_room_eligible_for_profile(
        section_id="S1", subject_id=101,
        room={"id": 1, "capacity": None, "room_type": "classroom"},
        section_strength=30,
    ) is False
    assert is_room_eligible_for_profile(
        section_id="S1", subject_id=101,
        room={"id": 1, "capacity": 40, "room_type": "classroom"},
        section_strength=0,
    ) is False


@pytest.mark.no_db
def test_preflight_rejects_room_profile_conflict_for_display_name_section_id():
    report = preflight_pigeonhole_audit(
        sections=[{"id": "Y2-A", "section_record_id": 41, "name": "Y2-A", "student_count": 30}],
        section_subjects=[{
            "section_id": "Y2-A", "subject_id": 101, "subject_code": "CS101",
            "subject_type": "L", "total_slots_needed": 1,
        }],
        rooms=[{"id": 9, "code": "EVENING-ONLY", "capacity": 40, "room_type": "classroom"}],
        time_slots=[{
            "id": 1, "day": "MON", "period": 1, "shift_id": "MORNING",
            "start_time": "08:00", "end_time": "08:50", "is_blocked": False,
        }],
        section_profiles={41: {"shift_code": "MORNING"}},
        room_profiles={9: {"allowed_shift_codes": ["EVENING"]}},
    )

    assert report["feasible"] is False
    assert any(item["proof_code"] == "NO_ELIGIBLE_ROOM_FOR_SUBJECT" for item in report["blockers"])


@pytest.mark.no_db
def test_preflight_reports_missing_section_strength_and_room_capacity():
    report = preflight_pigeonhole_audit(
        sections=[{"id": "S1", "name": "Section with missing strength"}],
        section_subjects=[{
            "section_id": "S1", "subject_id": 101, "subject_code": "CS101",
            "subject_type": "L", "total_slots_needed": 1,
        }],
        rooms=[{"id": 1, "code": "R1", "room_type": "classroom"}],
        time_slots=[{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
    )

    assert report["feasible"] is False
    codes = {item["proof_code"] for item in report["blockers"]}
    assert "SECTION_STRENGTH_MISSING" in codes
    assert "ROOM_CAPACITY_MISSING" in codes


@pytest.mark.no_db
def test_cpsat_room_domain_rejects_room_for_other_shift_when_profile_uses_record_id(monkeypatch):
    from backend.solver.csat_solver import CPSATSolver, SolverConfig
    from backend.solver import dynamic_constraint_compiler

    # Keep this test focused on the live room-domain call; preflight behavior is
    # exercised separately above.
    monkeypatch.setattr(
        dynamic_constraint_compiler,
        "preflight_pigeonhole_audit",
        lambda *args, **kwargs: {"feasible": True, "blockers": []},
    )
    solver = CPSATSolver(SolverConfig(
        timeout_seconds=5, use_hierarchical=False, allow_dynamic_calendar=True,
    ))

    result = solver.solve(
        sections=[{"id": "Y2-A", "section_record_id": 41, "name": "Y2-A", "student_count": 30}],
        section_subjects=[{
            "section_id": "Y2-A", "subject_id": 101, "subject_code": "CS101",
            "subject_name": "Algorithms", "subject_type": "L", "total_slots_needed": 1,
            "faculty_name": "Faculty A",
        }],
        rooms=[{"id": 9, "code": "EVENING-ONLY", "capacity": 40, "room_type": "classroom"}],
        time_slots=[{
            "id": 1, "day": "MON", "period": 1, "shift_id": "MORNING",
            "start_time": "08:00", "end_time": "08:50", "is_blocked": False,
        }],
        section_profiles={41: {"shift_code": "MORNING"}},
        room_profiles={9: {"allowed_shift_codes": ["EVENING"]}},
        allow_dynamic_calendar=True,
        warm_start_hints=[],
    )

    assert result.get("entries") == []
    # The existing solver contract calls a model with no candidate variables
    # PARTIAL. This regression is specifically about never emitting an
    # assignment into a room from another shift.
    assert result["status"] == "PARTIAL"
