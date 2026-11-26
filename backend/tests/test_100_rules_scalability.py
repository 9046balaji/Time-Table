"""Stress & parity tests for 100+ custom rules and hierarchical preservation."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.constraint_context_service import ConstraintContextService
from solver.conflict_checker import ConflictChecker
from solver.csat_solver import CPSATSolver, SolverConfig
from solver.custom_rule_audit import evaluate_custom_rules
from solver.custom_rules import compile_active_custom_rules


def test_105_scoped_custom_rules_with_hierarchical_solver(monkeypatch):
    monkeypatch.setattr(
        ConflictChecker,
        "detect",
        lambda self, entries, context=None: SimpleNamespace(
            faculty_clashes=0, physical_room_clashes=0, total_hard_violations=0,
        ),
    )

    records = []
    # 50 scoped BanSlot rules on MON P1..P2 for various non-existent/other sections + MON P4 on II CS-A
    records.append({
        "code": "RULE_BAN_CSA_MON4",
        "type": "HARD",
        "weight": 10000,
        "is_active": True,
        "is_custom": True,
        "parameters": {"kind": "ban_slot", "day": "MON", "period": 4, "section": "II CS-A"},
    })
    for i in range(49):
        records.append({
            "code": f"RULE_BAN_SCOPED_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_slot", "day": "SAT", "period": 6, "section": f"OTHER_SEC_{i}"},
        })
    # 25 BanFacultySlot rules
    records.append({
        "code": "RULE_FAC_UNAVAIL_A",
        "type": "HARD",
        "weight": 10000,
        "is_active": True,
        "is_custom": True,
        "parameters": {"kind": "ban_faculty_slot", "faculty_name": "Prof A", "day": "TUE", "period": 3},
    })
    for i in range(24):
        records.append({
            "code": f"RULE_FAC_UNAVAIL_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_faculty_slot", "faculty_name": f"Prof Other {i}", "day": "MON", "period": 5},
        })
    # 15 PreferSlot rules
    for i in range(15):
        records.append({
            "code": f"RULE_PREFER_{i}",
            "type": "SOFT",
            "weight": 20,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "prefer_slot", "day": "MON", "period": 3, "section": "II CS-A" if i == 0 else f"OTHER_{i}"},
        })
    # 10 MinimumRoomCapacity rules
    for i in range(10):
        records.append({
            "code": f"RULE_MIN_CAP_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "minimum_room_capacity", "minimum_capacity": 35, "year_level": 2},
        })
    # 5 RequireRoomType rules
    records.append({
        "code": "RULE_REQ_LAB",
        "type": "HARD",
        "weight": 10000,
        "is_active": True,
        "is_custom": True,
        "parameters": {"kind": "require_room_type", "subject_code": "CS201L", "room_type": "lab"},
    })
    for i in range(4):
        records.append({
            "code": f"RULE_REQ_TYPE_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "require_room_type", "subject_code": f"SUB_OTHER_{i}", "room_type": "classroom"},
        })

    compiled = compile_active_custom_rules(records)
    assert len(compiled) == 105

    monkeypatch.setattr(
        ConstraintContextService,
        "get_compiled_custom_rules",
        classmethod(lambda cls: compiled),
    )
    monkeypatch.setattr(
        ConstraintContextService,
        "get_active_custom_rules",
        classmethod(lambda cls: [(c.rule, c.weight) for c in compiled]),
    )

    sections = [
        {"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 30},
        {"id": 2, "name": "II CS-B", "year_level": 2, "student_count": 30},
    ]
    subjects = [
        {
            "id": 11, "section_id": 1, "subject_id": 101, "subject_code": "CS201",
            "subject_name": "Data Structures", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof A",
        },
        {
            "id": 12, "section_id": 2, "subject_id": 102, "subject_code": "CS202",
            "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof B",
        },
    ]
    rooms = [
        {"id": 201, "code": "R101", "room_type": "classroom", "capacity": 40},
        {"id": 202, "code": "R102", "room_type": "classroom", "capacity": 40},
    ]
    slots = [
        {"id": "MON3", "day": "MON", "period": 3, "slot_type": "regular"},
        {"id": "MON4", "day": "MON", "period": 4, "slot_type": "regular"},
        {"id": "TUE3", "day": "TUE", "period": 3, "slot_type": "regular"},
    ]

    cfg = SolverConfig(algorithm="CP-SAT", use_hierarchical=True, timeout_seconds=10.0, enable_multi_start=False)
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=subjects,
        rooms=rooms,
        time_slots=slots,
        faculty_subject_map={},
    )

    # Hierarchical path must remain active (manifest present) even with 105 custom rules!
    assert "manifest" in res
    assert len(res.get("entries", [])) == 2

    cs_a_entry = next(e for e in res["entries"] if e["section"] == "II CS-A")
    # Prof A banned at TUE 3 and II CS-A banned at MON 4 -> must pick MON 3!
    assert cs_a_entry["day"] == "MON"
    assert cs_a_entry["period"] == 3

    ev = evaluate_custom_rules(res["entries"], compiled)
    hard_failures = [item for item in ev if item["category"] == "HARD" and item["status"] == "FAIL"]
    assert hard_failures == []


def test_custom_rule_audit_detects_scoped_violations():
    compiled = compile_active_custom_rules([
        {
            "code": "FAC_BAN",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_faculty_slot", "faculty_name": "Prof A", "day": "TUE", "period": 3},
        },
        {
            "code": "REQ_LAB",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "require_room_type", "subject_code": "CS201L", "room_type": "lab"},
        },
    ])
    bad_rows = [
        {
            "section": "II CS-A",
            "subject_code": "CS201L",
            "faculty_name": "Prof A",
            "room": "R101",
            "room_type": "classroom",
            "day": "TUE",
            "period": 3,
            "span_periods": 1,
        }
    ]
    ev = evaluate_custom_rules(bad_rows, compiled)
    assert all(item["status"] == "FAIL" and item["violations_count"] == 1 for item in ev)


def test_faculty_word_boundary_and_beam_search_config_routing():
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
    from solver.custom_rules import BanFacultySlot, rule_matches_target

    rule = BanFacultySlot(kind="ban_faculty_slot", faculty_name="Dr. A", day="MON", period=3)
    assert rule_matches_target(rule, faculty_name="Dr. A") is True
    assert rule_matches_target(rule, faculty_name="Dr. Ananya") is False

    weights = LayaCPSATIntegrator.compute_objective_weights("minimize faculty fatigue")
    cfg = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=True,
        use_beam_search=True,
        beam_width=2,
        objective_weights=weights,
        timeout_seconds=10.0,
    )
    assert cfg.objective_weights == weights
    res = CPSATSolver(cfg).solve(
        sections=[
            {"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 30},
            {"id": 2, "name": "II CS-B", "year_level": 2, "student_count": 30},
        ],
        section_subjects=[
            {"id": 11, "section_id": 1, "subject_id": 101, "subject_code": "CS201", "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof A"},
            {"id": 12, "section_id": 2, "subject_id": 102, "subject_code": "CS202", "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof A"},
        ],
        rooms=[
            {"id": 201, "code": "R101", "room_type": "classroom", "capacity": 40},
            {"id": 202, "code": "R102", "room_type": "classroom", "capacity": 40},
        ],
        time_slots=[
            {"id": "MON3", "day": "MON", "period": 3, "slot_type": "regular"},
            {"id": "TUE3", "day": "TUE", "period": 3, "slot_type": "regular"},
        ],
        faculty_subject_map={},
    )
    assert res["beam_width"] == 2
    assert len(res["entries"]) == 2
