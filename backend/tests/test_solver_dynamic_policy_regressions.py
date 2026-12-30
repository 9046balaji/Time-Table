"""Regression coverage for policy and repair behavior on dynamic calendars."""

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import (
    CPSATSolver,
    SolverConfig,
    _cross_shift_overlap_pairs,
    _configured_minors_honors_capacity,
)
from backend.solver.dynamic_constraint_compiler import TimeGridTopology


def _slots(day: str, periods: range, *, base_minute: int = 8 * 60, gap: int = 5):
    rows = []
    for period in periods:
        start_minute = base_minute + (period - periods.start) * (50 + gap)
        end_minute = start_minute + 50
        start_hour, start_min = divmod(start_minute, 60)
        end_hour, end_min = divmod(end_minute, 60)
        rows.append({
            "id": f"{day}_{period}",
            "shift_id": "REGULAR",
            "day": day,
            "period": period,
            "slot_name": f"P{period}",
            "start_time": f"{start_hour:02d}:{start_min:02d}",
            "end_time": f"{end_hour:02d}:{end_min:02d}",
            "is_blocked": False,
        })
    return rows


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("days", "periods", "expected"),
    [
        (["SUN"], [9, 10], 2),
        (["SUN", "MON"], [9, 10, 11], 5),
    ],
)
def test_honors_preflight_capacity_is_intersected_with_calendar(days, periods, expected):
    slots = [
        row
        for day in days
        for row in _slots(day, range(9, 11) if expected == 5 and day == "MON" else range(9, 13))
    ]
    topology = TimeGridTopology.from_time_slots(slots, working_days=days)

    capacity = _configured_minors_honors_capacity(
        topology,
        {"days": days, "periods": periods},
    )

    assert capacity == expected


@pytest.mark.no_db
def test_compiled_minors_policy_controls_dynamic_solver_placement():
    slots = _slots("SUN", range(9, 10)) + _slots("MON", range(9, 10))
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=[{
            "id": "III POLICY-MH",
            "name": "III POLICY-MH",
            "year_level": 3,
            "student_count": 20,
        }],
        section_subjects=[{
            "section_id": "III POLICY-MH",
            "subject_id": "policy-minors",
            "subject_code": "22MH301",
            "subject_name": "Minors",
            "subject_type": "MINORS",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Minors Faculty",
        }],
        rooms=[{"id": 1, "code": "MH-ROOM", "room_type": "classroom", "capacity": 30}],
        time_slots=slots,
        minors_honors_policy={"parameters": {"weekdays": ["SUN"], "periods": [9]}},
        warm_start_hints=[],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert (result["entries"][0]["day"], result["entries"][0]["period"]) == ("SUN", 9)


@pytest.mark.no_db
def test_dynamic_minors_demand_without_approved_policy_fails_closed():
    with pytest.raises(ValueError, match="requires an approved MINORS policy"):
        CPSATSolver(SolverConfig(
            timeout_seconds=5,
            use_hierarchical=False,
            allow_dynamic_calendar=True,
        )).solve(
            sections=[{"id": 30, "name": "Section 30", "year_level": 3, "student_count": 20}],
            section_subjects=[{
                "section_id": 30, "subject_id": "minors", "subject_code": "22MH301",
                "subject_name": "Minors", "subject_type": "MINORS", "total_slots_needed": 1,
                "continuous_slots": 1, "faculty_name": "Minors Faculty",
            }],
            rooms=[{"id": 1, "code": "ROOM-1", "room_type": "classroom", "capacity": 30}],
            time_slots=_slots("SUN", range(16, 17)),
            warm_start_hints=[],
        )


@pytest.mark.no_db
def test_approved_library_annotation_controls_dynamic_year_three_window():
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=[{"id": 30, "name": "Section 30", "year_level": 3, "student_count": 20}],
        section_subjects=[{
            "section_id": 30, "subject_id": "library", "subject_code": "LIBRARY",
            "subject_name": "Library", "subject_type": "LIBRARY", "total_slots_needed": 1,
            "continuous_slots": 1, "policy_library_allowed_days": ["SUN"],
            "policy_library_allowed_periods": [16],
        }],
        rooms=[{"id": 1, "code": "ROOM-1", "room_type": "classroom", "capacity": 30}],
        time_slots=_slots("SUN", range(16, 17)),
        warm_start_hints=[],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert (result["entries"][0]["day"], result["entries"][0]["period"]) == ("SUN", 16)


@pytest.mark.no_db
def test_independent_hc14_uses_approved_library_count_and_window_without_year_defaults():
    from datetime import date
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2026,
        as_of=date.today(),
        policies={"LIBRARY": {"parameters": {
            "required_periods_by_section": {"30": 1},
            "allowed_days": ["SUN"],
            "allowed_periods": [16],
        }}},
        policy_sha256="synthetic-policy-digest",
    )
    row = {
        "day": "SUN", "period": 16, "section": "Section 30", "section_id": 30,
        "institution_id": 1, "academic_year_id": 2026, "subject_code": "LIBRARY",
        "subject_type": "LIBRARY", "faculty": "Library Faculty", "faculty_id": 10,
        "room": "VIRTUAL_LIBRARY", "room_capacity": 30, "student_count": 20,
    }

    matrix = ConflictChecker(operating_days=("SUN",), max_period=16).generate_constraint_satisfaction_matrix(
        [row], context={
            "approved_policy_snapshot": snapshot,
            "section_years_by_id": {30: 3},
        },
    )

    assert matrix["rules"]["HC-14"]["status"] == "PASS"


@pytest.mark.no_db
def test_independent_hc09_uses_approved_sunday_period_sixteen_window():
    from datetime import date
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2026,
        as_of=date.today(),
        policies={"MINORS": {"parameters": {
            "applicable": True, "weekdays": ["SUN"], "periods": [16], "scope_mode": "global",
        }}},
        policy_sha256="synthetic-policy-digest",
    )
    base = {
        "day": "SUN", "period": 16, "section": "Section 30", "section_id": 30,
        "institution_id": 1, "academic_year_id": 2026, "subject_type": "L",
        "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "ROOM-1",
        "room_capacity": 30, "student_count": 20,
    }
    context = {"approved_policy_snapshot": snapshot, "section_years_by_id": {30: 3}}
    checker = ConflictChecker(operating_days=("SUN",), max_period=16)

    protected_window_occupied = checker.generate_constraint_satisfaction_matrix(
        [{**base, "subject_code": "SYNTH101"}], context=context,
    )
    minors_in_window = checker.generate_constraint_satisfaction_matrix(
        [{**base, "subject_code": "22MH301", "subject_type": "MINORS"}], context=context,
    )

    assert protected_window_occupied["rules"]["HC-09"]["status"] == "FAIL"
    assert minors_in_window["rules"]["HC-09"]["status"] == "PASS"


@pytest.mark.no_db
def test_independent_hc10_uses_approved_year_four_sl_window_and_keeps_morning_lock():
    from datetime import date
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2026,
        as_of=date.today(),
        policies={"YEAR4_SL": {"parameters": {
            "applicable": True,
            "allowed_slots": [{"day": "SAT", "period": 16}],
        }}},
        policy_sha256="synthetic-policy-digest",
    )
    base = {
        "section": "Section 40", "section_id": 40, "institution_id": 1,
        "academic_year_id": 2026, "subject_code": "22SL401", "subject_type": "SL_EL",
        "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "VIRTUAL_LIBRARY",
        "room_capacity": 30, "student_count": 20,
    }
    context = {
        "approved_policy_snapshot": snapshot,
        "section_years_by_id": {40: 4},
    }
    checker = ConflictChecker(operating_days=("SAT",), max_period=16)

    approved_window = checker.generate_constraint_satisfaction_matrix(
        [{**base, "day": "SAT", "period": 16}], context=context,
    )
    reserved_morning = checker.generate_constraint_satisfaction_matrix(
        [{**base, "subject_code": "22CSE401", "subject_type": "L", "day": "SAT", "period": 1}],
        context=context,
    )

    assert approved_window["rules"]["HC-10"]["status"] == "PASS"
    assert approved_window["rules"]["P02-YEAR4_SL"]["status"] == "PASS"
    assert reserved_morning["rules"]["HC-10"]["status"] == "FAIL"


@pytest.mark.no_db
def test_dynamic_consecutive_windows_include_sunday_and_period_nine_plus():
    slots = _slots("SUN", range(9, 13))
    topology = TimeGridTopology.from_time_slots(slots, working_days=["SUN"])

    assert (9, 10, 11) in topology.consecutive_windows_by_day(span=3)["SUN"]
    assert (10, 11, 12) in topology.consecutive_windows_by_day(span=3)["SUN"]


@pytest.mark.no_db
def test_odd_lab_demand_emits_singleton_span_without_false_adjacent_clash():
    slots = _slots("MON", range(1, 3))
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=[{"id": "II SPAN-A", "name": "II SPAN-A", "year_level": 2, "student_count": 20}],
        section_subjects=[
            {
                "section_id": "II SPAN-A", "subject_id": "odd-lab", "subject_code": "LAB101",
                "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 2,
                "faculty_name": "Lab Faculty",
            },
            {
                "section_id": "II SPAN-A", "subject_id": "adjacent-theory", "subject_code": "THEORY101",
                "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
                "faculty_name": "Theory Faculty",
            },
        ],
        rooms=[
            {"id": 1, "code": "LAB1", "room_type": "computer_lab", "capacity": 30},
            {"id": 2, "code": "ROOM1", "room_type": "classroom", "capacity": 30},
        ],
        time_slots=slots,
        warm_start_hints=[],
    )

    lab = next(entry for entry in result["entries"] if entry["subject_code"] == "LAB101")
    theory = next(entry for entry in result["entries"] if entry["subject_code"] == "THEORY101")
    assert lab["span_periods"] == 1
    assert {lab["period"], theory["period"]} == {1, 2}
    checker = ConflictChecker(
        operating_days=["MON"], max_period=2, time_slots=slots, allow_dynamic_calendar=True,
    )
    report = checker.detect(result["entries"])
    assert report.student_clashes == 0


@pytest.mark.no_db
def test_even_lab_demand_keeps_full_two_period_span_metadata():
    slots = _slots("MON", range(1, 3))
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=[{"id": "II SPAN-B", "name": "II SPAN-B", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": "II SPAN-B", "subject_id": "even-lab", "subject_code": "LAB201",
            "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2,
            "faculty_name": "Lab Faculty",
        }],
        rooms=[{"id": 1, "code": "LAB1", "room_type": "computer_lab", "capacity": 30}],
        time_slots=slots,
        warm_start_hints=[],
    )

    labs = [entry for entry in result["entries"] if entry["subject_code"] == "LAB201"]
    assert len(labs) == 2
    assert {(entry["period"], entry["span_periods"]) for entry in labs} == {(1, 2), (2, 2)}


@pytest.mark.no_db
def test_hc03_reserves_both_periods_of_a_continuous_tutorial():
    slots = _slots("MON", range(1, 7))
    section_id = "II TUTORIAL-SPAN"
    section = {"id": section_id, "name": section_id, "year_level": 2, "student_count": 24}
    result = CPSATSolver(SolverConfig(
        timeout_seconds=8,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        random_seed=7,
        num_search_workers=1,
    )).solve(
        sections=[section],
        section_subjects=[
            {
                "section_id": section_id,
                "subject_id": "tutorial",
                "subject_code": "DMS(T)",
                "subject_type": "T",
                "total_slots_needed": 2,
                "continuous_slots": 2,
                "faculty_name": "Tutorial Faculty",
            },
            {
                "section_id": section_id,
                "subject_id": "lecture",
                "subject_code": "DMS",
                "subject_type": "L",
                "total_slots_needed": 1,
                "continuous_slots": 1,
                "faculty_name": "Lecture Faculty",
            },
        ],
        rooms=[{"id": 1, "code": "ROOM-1", "room_type": "classroom", "capacity": 30}],
        time_slots=slots,
        warm_start_hints=[],
    )

    report = ConflictChecker(
        operating_days=["MON"], max_period=6, time_slots=slots, allow_dynamic_calendar=True,
    ).detect(result["entries"], context={"time_slots": slots, "allow_dynamic_calendar": True, "sections": [section]})

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert result["demand_report"]["is_complete"] is True
    assert report.student_clashes == 0, [detail.message for detail in report.details]


@pytest.mark.no_db
def test_hierarchical_clash_repair_does_not_move_class_into_tutorial_span():
    slots = _slots("MON", range(1, 7))
    entries = [
        {
            "section": "II REPAIR-A", "subject_code": "SFCDS", "entry_type": "L",
            "day": "MON", "period": 3, "span_periods": 1, "room": "ROOM-1",
            "faculty": "Lecture Faculty A", "student_count": 24,
        },
        {
            "section": "II REPAIR-B", "subject_code": "DMS(T)", "entry_type": "T",
            "day": "MON", "period": 2, "span_periods": 2, "room": "ROOM-1",
            "faculty": "Tutorial Faculty", "student_count": 24,
        },
        {
            "section": "II REPAIR-B", "subject_code": "DMS", "entry_type": "L",
            "day": "MON", "period": 3, "span_periods": 1, "room": "ROOM-1",
            "faculty": "Lecture Faculty B", "student_count": 24,
        },
    ]
    checker = ConflictChecker(time_slots=slots, allow_dynamic_calendar=False)
    initial_report = checker.detect(entries, context={"time_slots": slots})

    repaired = CPSATSolver._repair_hierarchical_clashes(
        entries=[dict(entry) for entry in entries],
        rooms=[{"id": 1, "code": "ROOM-1", "room_type": "classroom", "capacity": 30}],
        time_slots=slots,
        clash_report=initial_report,
        context={"time_slots": slots, "allow_dynamic_calendar": False},
    )
    lecture = next(entry for entry in repaired if entry["subject_code"] == "DMS")
    final_report = checker.detect(repaired, context={"time_slots": slots})

    assert lecture["period"] != 3
    assert final_report.student_clashes == 0, [detail.message for detail in final_report.details]
    assert final_report.physical_room_clashes == 0


@pytest.mark.no_db
def test_evening_section_cannot_use_untagged_regular_slot():
    regular_slot = _slots("SUN", range(9, 10))[0]
    regular_slot.pop("shift_id")
    evening_slot = _slots("SUN", range(9, 10))[0]
    evening_slot["id"] = "EVENING_SUN_9"
    evening_slot["shift_id"] = "EVENING"
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=[{
            "id": "III SHIFT-E",
            "name": "III SHIFT-E",
            "year_level": 3,
            "shift_code": "EVENING",
            "student_count": 20,
        }],
        section_subjects=[{
            "section_id": "III SHIFT-E",
            "subject_id": "evening-course",
            "subject_code": "EVENING101",
            "subject_type": "L",
            "total_slots_needed": 1,
            "faculty_name": "Evening Faculty",
        }],
        rooms=[{"id": 1, "code": "EVENING-ROOM", "room_type": "classroom", "capacity": 30}],
        time_slots=[regular_slot, evening_slot],
        warm_start_hints=[],
    )

    assert len(result["entries"]) == 1
    assert result["entries"][0]["time_slot_id"] == "EVENING_SUN_9"


@pytest.mark.no_db
def test_cross_shift_overlap_sweep_returns_only_cross_shift_intersections():
    slots = [
        {"id": "A1", "day": "SUN", "shift_id": "A", "start_time": "09:00", "end_time": "10:00"},
        {"id": "A2", "day": "SUN", "shift_id": "A", "start_time": "09:30", "end_time": "10:30"},
        {"id": "B1", "day": "SUN", "shift_id": "B", "start_time": "09:45", "end_time": "10:15"},
        {"id": "B2", "day": "SUN", "shift_id": "B", "start_time": "10:30", "end_time": "11:00"},
    ]

    assert _cross_shift_overlap_pairs(slots) == {("A1", "B1"), ("A2", "B1")}


@pytest.mark.no_db
def test_cross_shift_sweep_handles_large_same_shift_calendars_without_pairs():
    # Dense same-shift intervals exercise the former quadratic scan of the
    # active list, even though no cross-shift conflict pairs can be emitted.
    dense_same_shift = [
        {"id": f"D{i}", "day": "SUN", "shift_id": "REGULAR", "start_minutes": 540, "end_minutes": 600}
        for i in range(2048)
    ]
    disjoint_same_shift = [
        {"id": f"S{i}", "day": "SUN", "shift_id": "REGULAR", "start_minutes": i * 55, "end_minutes": i * 55 + 50}
        for i in range(4096)
    ]

    assert _cross_shift_overlap_pairs(dense_same_shift) == set()
    assert _cross_shift_overlap_pairs(disjoint_same_shift) == set()


@pytest.mark.no_db
def test_hc10_faculty_consecutive_limit_covers_sunday_periods_above_eight():
    slots = _slots("SUN", range(9, 12))
    solver = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    ))

    result = solver.solve(
        sections=[{"id": "III DYN-A", "name": "III DYN-A", "year_level": 3, "student_count": 20}],
        section_subjects=[
            {
                "section_id": "III DYN-A",
                "subject_id": f"dyn-{period}",
                "subject_code": f"DYN{period}",
                "subject_type": "L",
                "total_slots_needed": 1,
                "faculty_name": "Dr Dynamic Faculty",
            }
            for period in range(3)
        ],
        rooms=[
            {"id": idx, "code": f"ROOM-{idx}", "room_type": "classroom", "capacity": 30}
            for idx in range(3)
        ],
        time_slots=slots,
        warm_start_hints=[],
    )

    # Some solver-side completeness gates report INFEASIBLE rather than a
    # partial candidate when this is the only available coordinate window.
    assert result["status"] in {"PARTIAL", "INFEASIBLE"}
    assert len(result["entries"]) <= 2
    faculty_periods = sorted(int(row["period"]) for row in result["entries"])
    assert faculty_periods != [9, 10, 11]


@pytest.mark.no_db
def test_dynamic_repair_moves_entire_lab_block_on_sunday_extended_calendar():
    slots = _slots("SUN", range(9, 13))
    entries = []
    for section, faculty in (("II DYN-A", "Faculty A"), ("II DYN-B", "Faculty B")):
        for period in (9, 10):
            entries.append({
                "id": f"{section}-{period}",
                "section": section,
                "section_id": section,
                "subject": "DYN-LAB",
                "subject_code": "DYN-LAB",
                "subject_type": "P",
                "entry_type": "P",
                "span_periods": 2,
                "room": "LAB-A",
                "room_code": "LAB-A",
                "day": "SUN",
                "period": period,
                "time_slot_id": f"SUN_{period}",
                "faculty": faculty,
                "student_count": 20,
            })
    # With only one physical lab, repair must move the session in time rather
    # than mask the collision by placing it into another room.
    rooms = [{"id": "LAB-A", "code": "LAB-A", "room_type": "computer_lab", "capacity": 30}]
    checker = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True)
    initial = checker.detect(entries)
    assert initial.physical_room_clashes > 0

    repaired = CPSATSolver._repair_hierarchical_clashes(
        entries=entries,
        rooms=rooms,
        time_slots=slots,
        clash_report=initial,
        context={
            "allow_dynamic_calendar": True,
            "time_slots": slots,
            "sections": [
                {"id": "II DYN-A", "name": "II DYN-A", "shift_code": "REGULAR"},
                {"id": "II DYN-B", "name": "II DYN-B", "shift_code": "REGULAR"},
            ],
        },
    )

    final = checker.detect(repaired)
    assert final.faculty_clashes == 0
    assert final.physical_room_clashes == 0
    moved = [row for row in repaired if row["section"] == "II DYN-B"]
    assert sorted(int(row["period"]) for row in moved) == [11, 12]
    assert all(row["day"] == "SUN" for row in moved)
    assert all(row["time_slot_id"] in {"SUN_11", "SUN_12"} for row in moved)


@pytest.mark.no_db
def test_dynamic_repair_uses_section_record_id_when_display_names_and_shift_calendars_differ():
    morning_slots = _slots("MON", range(1, 3))
    evening_slots = _slots("MON", range(1, 2))
    for row in morning_slots:
        row["id"] = f"MORNING_{row['period']}"
        row["shift_id"] = "MORNING"
    for row in evening_slots:
        row["id"] = f"EVENING_{row['period']}"
        row["shift_id"] = "EVENING"
    slots = morning_slots + evening_slots
    entries = [
        {
            "id": "morning-entry",
            "section": "Shared Display Name",
            "section_id": 101,
            "section_record_id": 101,
            "shift_code": "MORNING",
            "subject_code": "MORNING-COURSE",
            "entry_type": "L",
            "span_periods": 1,
            "day": "MON",
            "period": 1,
            "time_slot_id": "MORNING_1",
            "room": "ROOM-MORNING",
            "faculty": "Shared Faculty",
            "student_count": 20,
        },
        {
            "id": "evening-entry",
            "section": "Shared Display Name",
            "section_id": 202,
            "section_record_id": 202,
            "shift_code": "EVENING",
            "subject_code": "EVENING-COURSE",
            "entry_type": "L",
            "span_periods": 1,
            "day": "MON",
            "period": 1,
            "time_slot_id": "EVENING_1",
            "room": "ROOM-EVENING",
            "faculty": "Shared Faculty",
            "student_count": 20,
        },
    ]
    rooms = [
        {"id": "ROOM-MORNING", "code": "ROOM-MORNING", "room_type": "classroom", "capacity": 30},
        {"id": "ROOM-EVENING", "code": "ROOM-EVENING", "room_type": "classroom", "capacity": 30},
    ]
    checker = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True)
    initial = checker.detect(entries)
    assert initial.faculty_clashes == 1

    repaired = CPSATSolver._repair_hierarchical_clashes(
        entries=[dict(entry) for entry in entries],
        rooms=rooms,
        time_slots=slots,
        clash_report=initial,
        context={
            "allow_dynamic_calendar": True,
            "time_slots": slots,
            "sections": [
                {"id": 101, "section_record_id": 101, "name": "Shared Display Name", "year_level": 2, "shift_code": "MORNING"},
                {"id": 202, "section_record_id": 202, "name": "Shared Display Name", "year_level": 2, "shift_code": "EVENING"},
            ],
        },
    )

    moved_morning = next(row for row in repaired if row["id"] == "morning-entry")
    assert moved_morning["period"] == 2
    assert moved_morning["time_slot_id"] == "MORNING_2"
    assert checker.detect(repaired).faculty_clashes == 0


@pytest.mark.no_db
def test_tutorial_defaults_to_single_period_rows_without_doubling_demand():
    slots = _slots("MON", range(1, 4))
    section = {"id": "II TUT-DEFAULT", "name": "II TUT-DEFAULT", "year_level": 2, "student_count": 20}
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        num_search_workers=1,
    )).solve(
        sections=[section],
        section_subjects=[
            {
                "section_id": section["id"],
                "subject_id": "tut2",
                "subject_code": "MAT(T)",
                "subject_type": "T",
                "total_slots_needed": 2,
                "continuous_slots": 1,
                "faculty_name": "Math Faculty",
            },
            {
                "section_id": section["id"],
                "subject_id": "lec1",
                "subject_code": "PHY",
                "subject_type": "L",
                "total_slots_needed": 1,
                "continuous_slots": 1,
                "faculty_name": "Physics Faculty",
            },
        ],
        rooms=[{"id": 1, "code": "R101", "room_type": "classroom", "capacity": 30}],
        time_slots=slots,
        warm_start_hints=[],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert result["demand_report"]["is_complete"] is True
    tut_entries = [e for e in result["entries"] if e["subject_code"] == "MAT(T)"]
    assert len(tut_entries) == 2
    assert all(e["span_periods"] == 1 for e in tut_entries)


@pytest.mark.no_db
def test_integrated_lab_requires_consecutive_is_not_applied_to_lecture_component():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    wizard_src = (repo_root / "backend" / "app" / "api" / "v1" / "wizard_solve.py").read_text(encoding="utf-8")
    solve_src = (repo_root / "backend" / "app" / "services" / "solve_service.py").read_text(encoding="utf-8")
    assert "_lecture_uses_consec" in wizard_src
    assert "_lecture_uses_consec" in solve_src
    assert 'getattr(sub_row, "is_lab", False)' in wizard_src
    assert 'getattr(ss_item.subject, "is_lab", False)' in solve_src


@pytest.mark.no_db
def test_provisional_class_coverage_bypasses_dynamic_policy_errors_while_operational_fails_closed():
    slots = [
        {
            "id": f"REG_{day}_{p}",
            "day": day,
            "period": p,
            "start_time": f"{7 + p:02d}:00:00",
            "end_time": f"{8 + p:02d}:00:00",
            "shift_id": "REGULAR",
        }
        for day in ("WED", "THU")
        for p in (7, 8)
    ]
    section = {"id": "IV MINORS-A", "name": "IV MINORS-A", "year_level": 4, "student_count": 20}
    subjects = [
        {
            "section_id": section["id"],
            "subject_id": "minors_4",
            "subject_code": "22MH301",
            "subject_type": "MINORS",
            "total_slots_needed": 4,
            "continuous_slots": 1,
            "faculty_name": "",
        }
    ]
    rooms = [{"id": 1, "code": "PENDING_1", "room_type": "classroom", "capacity": 30}]

    with pytest.raises(ValueError, match="MINORS policy"):
        CPSATSolver(SolverConfig(
            timeout_seconds=5,
            use_hierarchical=False,
            allow_dynamic_calendar=True,
            provisional_class_coverage=False,
            num_search_workers=1,
        )).solve(
            sections=[section],
            section_subjects=[dict(s) for s in subjects],
            rooms=rooms,
            time_slots=slots,
            warm_start_hints=[],
        )

    provisional = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        class_coverage_only=True,
        provisional_class_coverage=True,
        num_search_workers=1,
    )).solve(
        sections=[section],
        section_subjects=[dict(s) for s in subjects],
        rooms=rooms,
        time_slots=slots,
        warm_start_hints=[],
    )
    assert provisional["status"] in {"OPTIMAL", "FEASIBLE"}, provisional
    assert len(provisional["entries"]) == 4
    assert all(e["span_periods"] == 1 for e in provisional["entries"])


