"""Regression & multi-institution tests for TwoStageCPSATSolver."""

from __future__ import annotations

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.two_stage_solver import TwoStageCPSATSolver


def _mk_slots(days, start_hour=8, count=6, shift_id="REGULAR", prefix=""):
    slots = []
    for d in days:
        for p in range(1, count + 1):
            sh = start_hour + p - 1
            slots.append({
                "id": f"{prefix}{d}_{p}",
                "day": d,
                "period": p,
                "start_time": f"{sh:02d}:00:00",
                "end_time": f"{sh + 1:02d}:00:00",
                "shift_id": shift_id,
                "coordinate_span": 1,
            })
    return slots


@pytest.mark.no_db
def test_seeded_both_stages_use_single_worker_and_same_seed(monkeypatch):
    from ortools.sat.python import cp_model
    calls = []
    original = cp_model.CpSolver.solve

    def record(self, *args, **kwargs):
        calls.append((self.parameters.random_seed, self.parameters.num_search_workers))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(cp_model.CpSolver, "solve", record)
    cfg = SolverConfig(algorithm="CP-SAT", solver_mode="two_stage", use_hierarchical=False,
                       timeout_seconds=5, random_seed=19, num_search_workers=4,
                       allow_dynamic_calendar=True, inject_institutional_slots=False)
    results = []
    for _ in range(2):
        result = CPSATSolver(cfg).solve(
            sections=[dict(id=1, section_record_id=1, name="Group A", year_level=2, student_count=22, strength=22)],
            section_subjects=[dict(section_id=1, subject_id=101, subject_code="XYZ121", subject_type="L",
                                   activity_type="L", total_slots_needed=1, faculty_name="Test Instructor")],
            rooms=[dict(id=11, code="HallA", room_type="classroom", capacity=32, is_available=True)],
            time_slots=_mk_slots(["MON", "TUE"], count=5),
        )
        assert len(result["entries"]) == 1
        e = result["entries"][0]
        results.append((e["day"], e["period"], e["room"]))
    assert len(calls) >= 4 and set(calls) == {(19, 1)}
    assert results[0] == results[1]


@pytest.mark.no_db
def test_two_stage_routes_through_cpsat_solver_and_enforces_side_faculty_exclusivity():
    slots = _mk_slots(["MON", "TUE", "WED"], start_hour=9, count=4)
    sections = [
        {"id": 1, "section_record_id": 1, "name": "SEC-A", "year_level": 2, "student_count": 30},
        {"id": 2, "section_record_id": 2, "name": "SEC-B", "year_level": 2, "student_count": 30},
    ]
    rooms = [
        {"id": 10, "code": "C101", "room_type": "classroom", "capacity": 40, "gpu_capable": False},
        {"id": 11, "code": "C102", "room_type": "classroom", "capacity": 40, "gpu_capable": False},
        {"id": 20, "code": "L201", "room_type": "computer_lab", "capacity": 40, "gpu_capable": False},
        {"id": 21, "code": "L202", "room_type": "computer_lab", "capacity": 40, "gpu_capable": False},
    ]
    section_subjects = [
        {
            "section_id": 1, "section_record_id": 1, "subject_id": 101,
            "subject_code": "CS101", "subject_name": "Intro CS", "subject_type": "L",
            "activity_type": "L", "total_slots_needed": 2, "continuous_slots": 1,
            "faculty_name": "Dr. Alpha", "co_faculty": [],
        },
        {
            "section_id": 1, "section_record_id": 1, "subject_id": 102,
            "subject_code": "CS102(P)", "subject_name": "CS Lab", "subject_type": "P",
            "activity_type": "P", "total_slots_needed": 2, "continuous_slots": 2,
            "faculty_name": "Dr. Alpha", "co_faculty": ["Dr. Beta"],
        },
        {
            "section_id": 2, "section_record_id": 2, "subject_id": 102,
            "subject_code": "CS102(P)", "subject_name": "CS Lab", "subject_type": "P",
            "activity_type": "P", "total_slots_needed": 2, "continuous_slots": 2,
            "faculty_name": "Dr. Beta", "co_faculty": ["Dr. Alpha"],
        },
    ]
    res = CPSATSolver(SolverConfig(
        solver_mode="two_stage",
        timeout_seconds=15,
        allow_dynamic_calendar=True,
        provisional_class_coverage=True,
        num_search_workers=1,
    )).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=slots,
        # Exact lead cap (4h for Dr. Alpha, 2h for Dr. Beta) + side/co-faculty hours must still succeed cleanly
        faculty_weekly_caps={"Dr. Alpha": 4, "Dr. Beta": 2},
    )
    assert res["status"] == "FEASIBLE", res
    assert res["optimality_scope"] == "NONE"
    assert res["is_complete"] is True
    assert res["hard_violations"] == 0
    assert res["entries_count"] == 6
    assert res["solver_diagnostics"]["solver_strategy"] == "TWO_STAGE"

    # Verify lead + side/co-faculty never overlap in time
    checker = ConflictChecker(
        operating_days=["MON", "TUE", "WED"], max_period=4,
        time_slots=slots, allow_dynamic_calendar=True,
    )
    rep = checker.detect(res["entries"], context={"time_slots": slots, "rooms": rooms, "sections": sections}, check_extended_rules=True)
    assert rep.faculty_clashes == 0
    assert rep.physical_room_clashes == 0
    assert rep.student_clashes == 0
    assert rep.room_type_clashes == 0


@pytest.mark.no_db
def test_two_stage_gulf_multishift_overlapping_clocks_gpu_and_combined_cohort():
    # Structurally different institution: SUN-THU week, overlapping MORNING (09-12) and EVENING (11-14)
    morning_slots = _mk_slots(["SUN", "MON", "TUE"], start_hour=9, count=3, shift_id="MORNING", prefix="M_")
    evening_slots = _mk_slots(["SUN", "MON", "TUE"], start_hour=11, count=3, shift_id="EVENING", prefix="E_")
    all_slots = morning_slots + evening_slots

    sections = [
        {"id": 10, "section_record_id": 10, "name": "BIO-M1", "year_level": 1, "student_count": 20, "shift_code": "MORNING"},
        {"id": 11, "section_record_id": 11, "name": "BIO-M2", "year_level": 1, "student_count": 20, "shift_code": "MORNING"},
        {"id": 20, "section_record_id": 20, "name": "BIO-E1", "year_level": 1, "student_count": 20, "shift_code": "EVENING"},
    ]
    rooms = [
        {"id": 100, "code": "HALL-A", "room_type": "classroom", "capacity": 50, "gpu_capable": False},
        {"id": 101, "code": "HALL-B", "room_type": "classroom", "capacity": 25, "gpu_capable": False},
        {"id": 200, "code": "GPU-1", "room_type": "gpu_lab", "capacity": 30, "gpu_capable": True},
        {"id": 201, "code": "LAB-1", "room_type": "computer_lab", "capacity": 30, "gpu_capable": False},
    ]
    section_subjects = [
        {
            "section_id": 10, "section_record_id": 10, "subject_id": 501,
            "subject_code": "BIO101", "subject_name": "Biology", "subject_type": "L",
            "activity_type": "L", "total_slots_needed": 2, "continuous_slots": 1,
            "faculty_name": "Prof. Gulf", "faculty_id": 999,
        },
        {
            "section_id": 11, "section_record_id": 11, "subject_id": 501,
            "subject_code": "BIO101", "subject_name": "Biology", "subject_type": "L",
            "activity_type": "L", "total_slots_needed": 2, "continuous_slots": 1,
            "faculty_name": "Prof. Gulf", "faculty_id": 999,
        },
        {
            "section_id": 20, "section_record_id": 20, "subject_id": 502,
            "subject_code": "AI202(P)", "subject_name": "GPU Lab", "subject_type": "P",
            "activity_type": "P", "total_slots_needed": 2, "continuous_slots": 2,
            "faculty_name": "Prof. Gulf", "faculty_id": 999, "gpu_required": True,
        },
    ]
    combined_groups = [{
        "group_id": "G1",
        "section_ids": [10, 11],
        "subject_ids": ["BIO101"],
        "subject_code": "BIO101",
        "component_type": "L",
        "subject_ids_by_section": {"10": 501, "11": 501},
        "capacity_needed": 40,
        "shared_faculty_id": 999,
        "room_id": "HALL-A",
        "policy_exact_binding": True,
    }]
    res = TwoStageCPSATSolver(SolverConfig(
        solver_mode="two_stage",
        timeout_seconds=15,
        allow_dynamic_calendar=True,
        provisional_class_coverage=True,
        num_search_workers=1,
    )).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=all_slots,
        combined_groups=combined_groups,
    )
    assert res["status"] == "FEASIBLE", res
    assert res["is_complete"] is True
    assert res["hard_violations"] == 0

    bio_10 = {(e["day"], e["period"], e["room_code"]) for e in res["entries"] if e["section_id"] == 10}
    bio_11 = {(e["day"], e["period"], e["room_code"]) for e in res["entries"] if e["section_id"] == 11}
    assert bio_10 == bio_11
    assert all(rc == "HALL-A" for _, _, rc in bio_10)

    gpu_entries = [e for e in res["entries"] if e["subject_code"] == "AI202(P)"]
    assert len(gpu_entries) == 2
    assert all(e["room_code"] == "GPU-1" for e in gpu_entries)

    # Verify NO cross-shift clock overlap for Prof. Gulf
    checker = ConflictChecker(
        operating_days=["SUN", "MON", "TUE"], max_period=3,
        time_slots=all_slots, allow_dynamic_calendar=True,
    )
    rep = checker.detect(
        res["entries"],
        context={
            "time_slots": all_slots,
            "rooms": rooms,
            "sections": sections,
            "verified_solver_combined_groups": combined_groups,
        },
        check_extended_rules=True,
    )
    assert rep.faculty_clashes == 0
    assert rep.physical_room_clashes == 0
    assert rep.student_clashes == 0


@pytest.mark.no_db
def test_two_stage_counts_prior_teaching_across_morning_break():
    slots = _mk_slots(["MON"], count=5)
    for slot in slots[2:]:
        slot["start_time"] = f"{8 + slot['period']}:00:00"
        slot["end_time"] = f"{9 + slot['period']}:00:00"
    faculty = "Dr. Rowan"
    result = TwoStageCPSATSolver(SolverConfig(
        solver_mode="two_stage", timeout_seconds=5, allow_dynamic_calendar=True,
        provisional_class_coverage=True, num_search_workers=1,
    )).solve(
        sections=[dict(id=1, name="A", year_level=1, student_count=10)],
        section_subjects=[dict(section_id=1, subject_id=1, subject_code="X101",
                               subject_type="L", activity_type="L", total_slots_needed=1, faculty_name=faculty)],
        rooms=[dict(id=1, code="R1", room_type="classroom", capacity=20)],
        time_slots=slots, blocked_faculty_slots={(faculty, f"MON_{p}") for p in (1, 2, 3)},
    )
    assert result["status"] == "FEASIBLE", result
    assert [row["period"] for row in result["entries"]] == [5]
    prior = [dict(section="B", subject_code="X102", subject_type="L", faculty=faculty,
                  day="MON", period=p) for p in (1, 2, 3)]
    report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(
        prior + result["entries"], check_extended_rules=True)
    assert report.faculty_consecutive_clashes == 0


@pytest.mark.no_db
def test_two_stage_lab_span_separates_remainder_under_approved_policy():
    from datetime import date
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    policy = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"LAB_SPAN": {"parameters": {"max_continuous_periods": 2}}},
        policy_sha256="a" * 64,
    )
    slots = _mk_slots(["MON"], count=4)
    result = TwoStageCPSATSolver(SolverConfig(
        solver_mode="two_stage", timeout_seconds=5, allow_dynamic_calendar=True,
        provisional_class_coverage=True, num_search_workers=1,
    )).solve(
        sections=[dict(id=1, name="A", year_level=1, student_count=10, academic_year_id=1)],
        section_subjects=[dict(section_id=1, subject_id=2, subject_code="X201(P)",
                               subject_type="P", activity_type="P", total_slots_needed=3,
                               continuous_slots=2, faculty_name="Dr. Rowan")],
        rooms=[dict(id=1, code="R2", room_type="computer_lab", capacity=20)],
        time_slots=slots, approved_policy_snapshot=policy,
    )
    assert result["status"] == "FEASIBLE", result
    assert sorted(r["period"] for r in result["entries"]) in ([1, 2, 4], [1, 3, 4])
    report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(
        result["entries"], check_extended_rules=True, context={"approved_policy_snapshot": policy})
    assert not any(d.clash_type == "LAB_MAX_DURATION_EXCEEDED" for d in report.details)


@pytest.mark.no_db
@pytest.mark.parametrize("deferred,room,expected", [
    (True, {}, 0),
    (False, {}, 1),
    (True, {"room": "R1", "room_id": 1, "room_type": "classroom"}, 1),
    (True, {"room_id": 1, "room_type": "classroom"}, 1),
])
def test_room_deferral_applies_only_to_unassigned_entries(deferred, room, expected):
    slots = _mk_slots(["MON"], count=2)
    row = dict(day="MON", period=1, section="A", subject_code="X(P)",
               subject_type="P", entry_type="P", **room)
    report = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True).detect(
        [row], check_extended_rules=True, context={"rooms_deferred": deferred})
    assert report.room_type_clashes == expected


@pytest.mark.no_db
def test_provisional_shared_staff_batches_keep_tail_movable_and_stable():
    from backend.solver.csat_solver import _provisional_batches
    stages = [[dict(id=i)] for i in range(16)]
    subjects = [dict(section_id=i, faculty_name=f"Teacher {i % 4}", total_slots_needed=30+i)
                for i in range(16)]
    batches = _provisional_batches(stages, subjects)
    assert batches == _provisional_batches(stages[::-1], subjects[::-1])
    assert {s["id"] for s in batches[0]} == {3, 7, 11, 15}
    assert len(batches[-1]) == 12
    assert sorted(s["id"] for group in batches for s in group) == list(range(16))


@pytest.mark.no_db
def test_stage_one_checks_prior_lab_occupancy_through_end_of_session():
    result = TwoStageCPSATSolver(SolverConfig(
        solver_mode="two_stage", timeout_seconds=5, allow_dynamic_calendar=True,
        provisional_class_coverage=True, num_search_workers=1,
    )).solve(
        sections=[dict(id=1, name="A", year_level=1, student_count=10, academic_year_id=1)],
        section_subjects=[dict(section_id=1, subject_id=2, subject_code="X201(P)",
                               subject_type="P", activity_type="P", total_slots_needed=2,
                               continuous_slots=2, faculty_name="Dr. Rowan")],
        rooms=[dict(id=1, code="R2", room_type="computer_lab", capacity=20),
               dict(id=2, code="R3", room_type="classroom", capacity=20)],
        time_slots=_mk_slots(["MON"], count=4), blocked_room_slots={("R2", "MON_2")},
    )
    assert result["status"] == "FEASIBLE", result
    assert sorted(e["period"] for e in result["entries"]) == [3, 4]
    assert all(e["room_id"] == 1 for e in result["entries"])


@pytest.mark.no_db
def test_two_stage_infeasible_is_truthful():
    slots = _mk_slots(["MON"], start_hour=9, count=1)
    sections = [
        {"id": 1, "section_record_id": 1, "name": "S1", "year_level": 1, "student_count": 20},
        {"id": 2, "section_record_id": 2, "name": "S2", "year_level": 1, "student_count": 20},
    ]
    rooms = [{"id": 1, "code": "R1", "room_type": "classroom", "capacity": 30}]
    section_subjects = [
        {"section_id": 1, "subject_id": 1, "subject_code": "A", "subject_type": "L", "activity_type": "L", "total_slots_needed": 1, "faculty_name": "F1"},
        {"section_id": 2, "subject_id": 2, "subject_code": "B", "subject_type": "L", "activity_type": "L", "total_slots_needed": 1, "faculty_name": "F2"},
    ]
    res = TwoStageCPSATSolver(SolverConfig(
        solver_mode="two_stage", timeout_seconds=5,
        allow_dynamic_calendar=True, provisional_class_coverage=True, num_search_workers=1,
    )).solve(sections=sections, section_subjects=section_subjects, rooms=rooms, time_slots=slots)
    assert res["status"] == "INFEASIBLE"
    assert res["entries"] == []
    assert res["is_complete"] is False


@pytest.mark.no_db
def test_two_stage_operational_mode_fails_closed_without_minors_policy():
    slots = _mk_slots(["WED", "THU"], start_hour=14, count=2)
    sections = [{"id": 1, "section_record_id": 1, "name": "Y4-A", "year_level": 4, "student_count": 20}]
    rooms = [{"id": 1, "code": "R1", "room_type": "classroom", "capacity": 30}]
    section_subjects = [
        {"section_id": 1, "subject_id": 1, "subject_code": "22MH301", "subject_type": "MINORS", "activity_type": "L", "total_slots_needed": 2},
    ]
    with pytest.raises(ValueError, match="MINORS policy"):
        TwoStageCPSATSolver(SolverConfig(
            solver_mode="two_stage", timeout_seconds=5,
            allow_dynamic_calendar=True, provisional_class_coverage=False, num_search_workers=1,
        )).solve(sections=sections, section_subjects=section_subjects, rooms=rooms, time_slots=slots)
