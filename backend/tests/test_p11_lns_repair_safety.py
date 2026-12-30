"""Fail-closed local LNS repair tests using synthetic calendars and demand."""

from solver.lns_repair_solver import LearnedLNSRepairSolver


def test_repair_consumers_require_both_native_approval_and_validated_entries():
    result = {
        "status": "FEASIBLE",
        "entries": [{"id": "candidate"}],
        "moved_count": 1,
        "accepted": True,
        "validation_status": "VALIDATED",
    }
    accepted = LearnedLNSRepairSolver.is_accepted_repair
    assert accepted(result)
    assert accepted({**result, "status": "OPTIMAL"})
    for key in ("status", "entries", "accepted", "validation_status"):
        assert not accepted({k: v for k, v in result.items() if k != key})
    for key, value in (
        ("status", "PARTIAL"),
        ("accepted", False),
        ("accepted", "true"),
        ("validation_status", "NOT_EVALUATED"),
        ("validation_status", "REJECTED"),
        ("entries", []),
        ("entries", "invalid"),
    ):
        assert not accepted({**result, key: value})


def slot(day: str, period: int, *, blocked: bool = False, label: str = ""):
    return {"id": f"{day}-{period}", "day": day, "period": period, "is_blocked": blocked, "slot_label": label}


def room(code: str, room_type: str = "classroom", capacity: int = 60):
    return {"code": code, "room_type": room_type, "capacity": capacity}


def test_active_repair_requires_explicit_tenant_calendar():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "A", "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 1, "room": "R1"}],
        unfrozen_slot_ids={"A"}, available_rooms=[room("R1")],
    )
    assert result["status"] == "NOT_EVALUATED"
    assert result["accepted"] is False
    assert result["validation_status"] == "NOT_EVALUATED"
    assert "tenant time-slot calendar" in result["acceptance_reason"]


def test_candidate_is_confined_to_supplied_sparse_calendar_and_not_accepted_without_matrix():
    entries = [
        {"id": "F", "section": "S2", "subject_code": "C2", "type": "L", "day": "MON", "period": 3, "room": "R1", "faculty": "F2"},
        {"id": "A", "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 3, "room": "R1", "faculty": "F1"},
    ]
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=entries,
        unfrozen_slot_ids={"A"},
        available_rooms=[room("R1"), room("R2")],
        time_slots=[slot("MON", 3)],
        required_demand={("S1", "C1", "L"): 1, ("S2", "C2", "L"): 1},
    )
    assert result["candidate_status"] in {"OPTIMAL", "FEASIBLE"}
    assert result["status"] == "NOT_EVALUATED"
    assert result["accepted"] is False
    repaired = next(entry for entry in result["entries"] if entry["id"] == "A")
    assert repaired["day"] == "MON" and repaired["period"] == 3
    assert repaired["room"] == "R2"


def test_two_period_lab_cannot_cross_absent_or_blocked_calendar_period():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "P", "section": "S1", "subject_code": "LAB1", "type": "P", "span_periods": 2, "day": "MON", "period": 1, "room": "LAB1"}],
        unfrozen_slot_ids={"P"},
        available_rooms=[room("LAB1", "lab")],
        time_slots=[slot("MON", 1), slot("MON", 2, blocked=True)],
        required_demand={("S1", "LAB1", "P"): 2},
    )
    assert result["status"] == "INFEASIBLE"
    assert result["accepted"] is False


def test_practical_span_above_two_is_rejected_before_solving():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "P", "section": "S1", "subject_code": "LAB1", "type": "P", "span_periods": 3, "day": "MON", "period": 1, "room": "LAB1"}],
        unfrozen_slot_ids={"P"},
        available_rooms=[room("LAB1", "lab")],
        time_slots=[slot("MON", 1), slot("MON", 2), slot("MON", 3)],
        required_demand={("S1", "LAB1", "P"): 3},
    )
    assert result["status"] == "REJECTED"
    assert "span" in result["acceptance_reason"]


def test_practical_with_unknown_span_is_rejected_instead_of_assuming_one_period():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "P", "section": "S1", "subject_code": "LAB1", "type": "P", "day": "MON", "period": 1, "room": "LAB1"}],
        unfrozen_slot_ids={"P"},
        available_rooms=[room("LAB1", "lab")],
        time_slots=[slot("MON", 1), slot("MON", 2)],
        required_demand={("S1", "LAB1", "P"): 2},
    )
    assert result["status"] == "REJECTED"
    assert "span" in result["acceptance_reason"]


def test_exact_demand_mismatch_is_rejected_before_solver_candidate_acceptance():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "A", "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 1, "room": "R1"}],
        unfrozen_slot_ids={"A"},
        available_rooms=[room("R1")],
        time_slots=[slot("MON", 1)],
        required_demand={("S1", "C1", "L"): 2},
    )
    assert result["status"] == "REJECTED"
    assert result["accepted"] is False
    assert "does not match" in result["acceptance_reason"]


def test_invalid_duplicate_calendar_coordinates_fail_closed():
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=[{"id": "A", "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 1, "room": "R1"}],
        unfrozen_slot_ids={"A"},
        available_rooms=[room("R1")],
        time_slots=[slot("MON", 1), slot("MON", 1)],
        required_demand={("S1", "C1", "L"): 1},
    )
    assert result["status"] == "NOT_EVALUATED"
    assert "duplicate coordinate" in result["acceptance_reason"]
