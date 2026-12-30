import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.solver.csat_solver import CPSATSolver, SolverConfig


def test_cp_sat_solver_basic():
    sections = [
        {"id": 1, "name": "SEC-A", "student_count": 60},
        {"id": 2, "name": "SEC-B", "student_count": 60},
    ]
    section_subjects = [
        {"section_id": 1, "subject_id": 101, "total_slots_needed": 3},
        {"section_id": 1, "subject_id": 102, "total_slots_needed": 3},
        {"section_id": 2, "subject_id": 101, "total_slots_needed": 3},
        {"section_id": 2, "subject_id": 102, "total_slots_needed": 3},
    ]
    rooms = [
        {"id": 1, "code": "601", "type": "classroom", "capacity": 60},
        {"id": 2, "code": "602", "type": "classroom", "capacity": 60},
    ]
    # Provide MON + TUE usable periods (max 5 teaching hours per day per section)
    time_slots = [
        {"id": 1, "day": "MON", "period": 1, "is_blocked": False},
        {"id": 2, "day": "MON", "period": 2, "is_blocked": False},
        {"id": 3, "day": "MON", "period": 3, "is_blocked": False},
        {"id": 4, "day": "MON", "period": 4, "is_blocked": False},
        {"id": 5, "day": "MON", "period": 5, "is_blocked": False},
        {"id": 6, "day": "MON", "period": 6, "is_blocked": True},  # Lunch
        {"id": 7, "day": "MON", "period": 7, "is_blocked": False},
        {"id": 8, "day": "MON", "period": 8, "is_blocked": False},
        {"id": 9, "day": "TUE", "period": 1, "is_blocked": False},
        {"id": 10, "day": "TUE", "period": 2, "is_blocked": False},
        {"id": 11, "day": "TUE", "period": 3, "is_blocked": False},
        {"id": 12, "day": "TUE", "period": 4, "is_blocked": False},
        {"id": 13, "day": "TUE", "period": 5, "is_blocked": False},
        {"id": 14, "day": "TUE", "period": 6, "is_blocked": True},  # Lunch
        {"id": 15, "day": "TUE", "period": 7, "is_blocked": False},
        {"id": 16, "day": "TUE", "period": 8, "is_blocked": False},
    ]

    solver = CPSATSolver(config=SolverConfig(timeout_seconds=10, use_hierarchical=False))
    result = solver.solve(sections, section_subjects, rooms, time_slots)

    print("\n--- CP-SAT Solver Test Result ---")
    print("Status:", result["status"])
    print("Runtime:", result["runtime_seconds"], "s")
    print("Entries Scheduled:", result["entries_count"])

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["hard_violations"] == 0
    assert result["entries_count"] == 12  # 2 sections x 6 slots needed
    # Verify no entries assigned to blocked period 6
    p6_entries = [e for e in result["entries"] if e["time_slot_id"] == 6]
    assert len(p6_entries) == 0, "No classes should be scheduled in blocked period"


def test_lab_start_period_diversity_across_week():
    """
    Empirical & Architectural Requirement:
    Student section practical labs must NOT all start at the same period every weekday (e.g. all P1-P2 or all P3-P4).
    Labs must exhibit intra-week start period diversity across available windows (P1, P3, P6).
    """
    sections = [{"id": 1, "name": "III AIML-D", "student_count": 60}]
    # 3 distinct practical labs (each 2 continuous hours, requiring 2 slots)
    section_subjects = [
        {"section_id": 1, "subject_id": 201, "subject_code": "DL(P)", "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2, "faculty_name": "Dr. Deep"},
        {"section_id": 1, "subject_id": 202, "subject_code": "CV(P)", "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2, "faculty_name": "Dr. Vision"},
        {"section_id": 1, "subject_id": 203, "subject_code": "NLP(P)", "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2, "faculty_name": "Dr. Language"},
    ]
    rooms = [
        {"id": 1, "code": "LAB-601", "room_type": "lab", "capacity": 60},
        {"id": 2, "code": "LAB-602", "room_type": "lab", "capacity": 60},
    ]
    # Usable time slots across MON-FRI for periods 1 to 8
    time_slots = []
    ts_id = 1
    for day in ("MON", "TUE", "WED", "THU", "FRI"):
        for p in range(1, 9):
            time_slots.append({"id": ts_id, "day": day, "period": p, "is_blocked": False})
            ts_id += 1

    # This assertion measures a soft objective. Require an exact solve of the
    # small fixture so an incumbent within the default gap cannot mask it.
    solver = CPSATSolver(config=SolverConfig(
        timeout_seconds=15, use_hierarchical=False, relative_gap_limit=0.0, num_search_workers=1,
    ))
    result = solver.solve(sections, section_subjects, rooms, time_slots)

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["entries_count"] == 6

    # Group scheduled lab slots by day and find the start period for each day's lab
    ts_dict = {ts["id"]: ts for ts in time_slots}
    labs_by_day = {}
    for entry in result["entries"]:
        t_meta = ts_dict[entry["time_slot_id"]]
        day = t_meta["day"]
        period = t_meta["period"]
        labs_by_day.setdefault(day, []).append(period)

    # Each day with a lab should have a start period (min period on that day)
    start_periods = [min(periods) for periods in labs_by_day.values()]
    print("\nScheduled Lab Start Periods across week:", start_periods)

    # Must have scheduled 3 lab days
    assert len(start_periods) == 3
    # The labs must NOT all have the exact same start period (diversity across days)
    assert len(set(start_periods)) >= 2, f"Labs must not all start at the same period! Got: {start_periods}"


def test_cp_sat_solver_rejects_missing_strength_or_physical_room_capacity():
    solver = CPSATSolver(config=SolverConfig(timeout_seconds=1, use_hierarchical=False))
    section = {"id": 1, "name": "Configured Section", "student_count": 41}
    room = {"id": 10, "code": "ROOM-10", "room_type": "classroom", "capacity": 45}

    with pytest.raises(ValueError, match="section strength missing/invalid"):
        solver.solve([{**section, "student_count": None}], [], [room], [])
    with pytest.raises(ValueError, match="room capacity missing/invalid"):
        solver.solve([section], [], [{key: value for key, value in room.items() if key != "capacity"}], [])


if __name__ == "__main__":
    test_cp_sat_solver_basic()
    test_lab_start_period_diversity_across_week()

def test_optimality_requires_unrounded_bound_equality():
    from backend.solver.csat_solver import _certify_cp_status

    assert _certify_cp_status("OPTIMAL", 19946, 19892) == ("FEASIBLE", "WITHIN_GAP_TOLERANCE")
    assert _certify_cp_status("OPTIMAL", 100000000, 99999999)[0] == "FEASIBLE"
    assert _certify_cp_status("OPTIMAL", None, None)[0] == "FEASIBLE"
    assert _certify_cp_status("OPTIMAL", 42, 42) == ("OPTIMAL", "GLOBAL_OPTIMAL")
    assert _certify_cp_status("PARTIAL", 42, 42)[0] == "PARTIAL"
