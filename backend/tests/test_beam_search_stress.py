"""Full stress test for HierarchicalBeamSearch under heavy hard constraints & 100+ custom rules."""

from __future__ import annotations

import time
from types import SimpleNamespace

from app.services.constraint_context_service import ConstraintContextService
from solver.conflict_checker import ConflictChecker
from solver.csat_solver import CPSATSolver, SolverConfig
from solver.custom_rule_audit import evaluate_custom_rules
from solver.custom_rules import compile_active_custom_rules


def test_beam_search_heavy_hard_constrained_stress(monkeypatch):
    # 1. Build 105 active scoped custom rules (BanSlot, BanFacultySlot, RequireRoomType, MinimumRoomCapacity, PreferSlot)
    rule_records = [
        {
            "code": "STRESS_BAN_YR2_MON4",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_slot", "day": "MON", "period": 4, "year_level": 2},
        },
        {
            "code": "STRESS_BAN_FAC_A_TUE3",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_faculty_slot", "faculty_name": "Prof. Alpha", "day": "TUE", "period": 3},
        },
        {
            "code": "STRESS_BAN_FAC_B_WED4",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_faculty_slot", "faculty_name": "Prof. Beta", "day": "WED", "period": 4},
        },
        {
            "code": "STRESS_REQ_LAB_201L",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "require_room_type", "subject_code": "CS201L", "room_type": "lab"},
        },
        {
            "code": "STRESS_MIN_CAP_ALL",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "minimum_room_capacity", "minimum_capacity": 50},
        },
    ]
    for i in range(50):
        rule_records.append({
            "code": f"STRESS_BAN_SCOPED_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_slot", "day": "SAT", "period": 7, "section": f"EXT_SEC_{i}"},
        })
    for i in range(30):
        rule_records.append({
            "code": f"STRESS_FAC_UNAVAIL_{i}",
            "type": "HARD",
            "weight": 10000,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_faculty_slot", "faculty_name": f"Prof. External {i}", "day": "FRI", "period": 6},
        })
    for i in range(20):
        rule_records.append({
            "code": f"STRESS_PREFER_{i}",
            "type": "SOFT",
            "weight": 15,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "prefer_slot", "day": "MON", "period": 3, "section": "II CS-A" if i == 0 else f"EXT_{i}"},
        })

    compiled = compile_active_custom_rules(rule_records)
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

    # 2. Build 8 sections across Year 2, Year 3, Year 4 with shared faculty, 2-period labs, Minors & SL/EL
    sections = [
        {"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 55},
        {"id": 2, "name": "II CS-B", "year_level": 2, "student_count": 55},
        {"id": 3, "name": "II DS-A", "year_level": 2, "student_count": 55},
        {"id": 4, "name": "III CS-A", "year_level": 3, "student_count": 55},
        {"id": 5, "name": "III CS-B", "year_level": 3, "student_count": 55},
        {"id": 6, "name": "III AIML-A", "year_level": 3, "student_count": 55},
        {"id": 7, "name": "IV CS-A", "year_level": 4, "student_count": 55},
        {"id": 8, "name": "IV AIML-A", "year_level": 4, "student_count": 55},
    ]

    section_subjects = []
    fac_names = [
        "Prof. Alpha", "Prof. Beta", "Prof. Gamma", "Prof. Delta", "Prof. Epsilon",
        "Prof. Zeta", "Prof. Eta", "Prof. Theta", "Prof. Iota", "Prof. Kappa",
    ]
    sid_counter = 100
    for idx, sec in enumerate(sections):
        yr = sec["year_level"]
        s_id = sec["id"]
        f1 = fac_names[idx % len(fac_names)]
        f2 = fac_names[(idx + 1) % len(fac_names)]
        f3 = fac_names[(idx + 2) % len(fac_names)]
        f4 = fac_names[(idx + 3) % len(fac_names)]

        # Core Theory (3 slots)
        sid_counter += 1
        section_subjects.append({
            "id": sid_counter, "section_id": s_id, "subject_id": 1000 + idx * 10 + 1,
            "subject_code": f"CS{yr}01", "subject_name": "Core Theory", "subject_type": "L",
            "total_slots_needed": 3, "continuous_slots": 1, "faculty_name": f1,
        })
        # 2-Period Practical Lab (2 slots = 1 block of 2)
        sid_counter += 1
        section_subjects.append({
            "id": sid_counter, "section_id": s_id, "subject_id": 1000 + idx * 10 + 2,
            "subject_code": "CS201L" if yr == 2 else f"CS{yr}01L", "subject_name": "Core Lab", "subject_type": "P",
            "total_slots_needed": 2, "continuous_slots": 2, "faculty_name": f2,
        })
        # Second Theory (2 slots)
        sid_counter += 1
        section_subjects.append({
            "id": sid_counter, "section_id": s_id, "subject_code": f"CS{yr}02",
            "subject_id": 1000 + idx * 10 + 3,
            "subject_name": "Elective", "subject_type": "L",
            "total_slots_needed": 2, "continuous_slots": 1, "faculty_name": f3,
        })
        # Year 4 SL/EL (2 slots) or Year 3 Minors (2 slots)
        if yr == 4:
            sid_counter += 1
            section_subjects.append({
                "id": sid_counter, "section_id": s_id, "subject_id": 1000 + idx * 10 + 4,
                "subject_code": "SL_EL", "subject_name": "Self Learning", "subject_type": "SL_EL",
                "total_slots_needed": 12, "continuous_slots": 1, "faculty_name": f4,
            })
        elif yr == 3:
            sid_counter += 1
            section_subjects.append({
                "id": sid_counter, "section_id": s_id, "subject_id": 1000 + idx * 10 + 5,
                "subject_code": "22MH_MINOR", "subject_name": "Minor", "subject_type": "M_H",
                "total_slots_needed": 2, "continuous_slots": 1, "faculty_name": f2,
            })

    rooms = [
        {"id": 1, "code": "NB601", "room_type": "classroom", "capacity": 65},
        {"id": 2, "code": "NB602", "room_type": "classroom", "capacity": 65},
        {"id": 3, "code": "NB603", "room_type": "classroom", "capacity": 65},
        {"id": 4, "code": "NB604", "room_type": "classroom", "capacity": 65},
        {"id": 5, "code": "AFTF-01", "room_type": "lab", "capacity": 65},
        {"id": 6, "code": "AFTF-02", "room_type": "lab", "capacity": 65},
        {"id": 7, "code": "AFTF-03", "room_type": "lab", "capacity": 65},
    ]
    time_slots = [
        {"id": f"{d}_{p}", "day": d, "period": p, "slot_type": "regular", "is_blocked": False}
        for d in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        for p in range(1, 9)
    ]

    expected_total_entries = sum(ss["total_slots_needed"] for ss in section_subjects)

    t0 = time.perf_counter()
    cfg = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=True,
        use_beam_search=True,
        beam_width=3,
        timeout_seconds=35.0,
        enable_multi_start=False,
    )
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        faculty_subject_map={},
    )
    elapsed = round(time.perf_counter() - t0, 3)
    entries = res.get("entries", [])
    print(
        f"\n[Beam Stress] status={res.get('status')} entries={len(entries)}/{expected_total_entries} "
        f"failed_stages={res.get('failed_stages')} beam_width={res.get('beam_width')} elapsed={elapsed}s"
    )

    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert res["failed_stages"] == 0
    assert res["beam_width"] == 3
    assert len(entries) == expected_total_entries

    # Independent ConflictChecker & Custom Rule Audit
    checker = ConflictChecker()
    clash_report = checker.detect(entries)
    assert clash_report.room_clashes == 0
    assert clash_report.faculty_clashes == 0
    assert clash_report.student_clashes == 0

    ev = evaluate_custom_rules(entries, compiled)
    hard_failures = [item for item in ev if item["category"] == "HARD" and item["status"] == "FAIL"]
    assert hard_failures == []
