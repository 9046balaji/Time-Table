"""Deterministic multi-scale multi-college benchmark suite (Small 10, Medium 44, Large 100 Dual-Shift)."""

from __future__ import annotations

from dataclasses import dataclass
import random
import time
from typing import Any, Dict, List, Literal, Optional, Tuple

BenchmarkTier = Literal["SMALL_GULF_10", "MEDIUM_MULTI_44", "LARGE_DUALSHIFT_100"]


@dataclass(frozen=True)
class BenchmarkWorkload:
    tier: BenchmarkTier
    seed: int
    operating_days: List[str]
    max_period: int
    sections: List[Dict[str, Any]]
    section_subjects: List[Dict[str, Any]]
    rooms: List[Dict[str, Any]]
    time_slots: List[Dict[str, Any]]
    elective_baskets: List[Dict[str, Any]]
    room_profiles: Dict[Any, Dict[str, Any]]
    section_profiles: Dict[Any, Dict[str, Any]]
    subject_profiles: Dict[Any, Dict[str, Any]]
    section_batches: Dict[Any, List[Dict[str, Any]]]
    expected_demand_periods: int


def _build_gulf_sun_thu_slots(periods_per_day: int = 7, prayer_after: int = 4) -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    for day in ("SUN", "MON", "TUE", "WED", "THU"):
        cur_m = 8 * 60
        for p in range(1, periods_per_day + 1):
            slots.append({
                "id": f"{day}_{p}",
                "day": day,
                "period": p,
                "start_time": f"{cur_m // 60:02d}:{cur_m % 60:02d}",
                "end_time": f"{(cur_m + 50) // 60:02d}:{(cur_m + 50) % 60:02d}",
                "is_blocked": False,
                "slot_label": f"P{p}",
                "shift_id": "REGULAR",
                "interval_type": "TEACHING_PERIOD",
            })
            cur_m += 50
            if p == prayer_after:
                slots.append({
                    "id": f"{day}_PRAYER",
                    "day": day,
                    "period": None,
                    "start_time": f"{cur_m // 60:02d}:{cur_m % 60:02d}",
                    "end_time": f"{(cur_m + 40) // 60:02d}:{(cur_m + 40) % 60:02d}",
                    "is_blocked": True,
                    "slot_label": "DHUHR PRAYER",
                    "shift_id": "REGULAR",
                    "interval_type": "PRAYER_INTERVAL",
                })
                cur_m += 40
    return slots


def _build_aicte_6x8_slots() -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    windows = {
        1: ("08:15", "09:05"),
        2: ("09:05", "09:55"),
        3: ("10:10", "11:00"),
        4: ("11:00", "11:50"),
        5: ("11:50", "12:40"),
        6: ("13:40", "14:30"),
        7: ("14:30", "15:20"),
        8: ("15:20", "16:05"),
    }
    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        for p, (st, et) in windows.items():
            slots.append({
                "id": f"{day}_{p}",
                "day": day,
                "period": p,
                "start_time": st,
                "end_time": et,
                "is_blocked": False,
                "slot_label": f"P{p}",
            })
    return slots


def _build_dual_shift_6x10_slots() -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        cur_m = 7 * 60 + 30
        for p in range(1, 11):
            shift = "MORNING" if p <= 5 else "EVENING"
            slots.append({
                "id": f"{day}_{p}",
                "day": day,
                "period": p,
                "start_time": f"{cur_m // 60:02d}:{cur_m % 60:02d}",
                "end_time": f"{(cur_m + 45) // 60:02d}:{(cur_m + 45) % 60:02d}",
                "is_blocked": False,
                "slot_label": f"P{p}",
                "shift_id": shift,
                "interval_type": "TEACHING_PERIOD",
            })
            cur_m += 45
            if p == 5:
                cur_m += 30  # Shift handover gap
    return slots


def generate_workload(tier: BenchmarkTier, seed: int = 42) -> BenchmarkWorkload:
    """Create a deterministic, guaranteed-feasible multi-college synthetic workload."""
    rng = random.Random(seed)
    sections: List[Dict[str, Any]] = []
    section_subjects: List[Dict[str, Any]] = []
    rooms: List[Dict[str, Any]] = []
    elective_baskets: List[Dict[str, Any]] = []
    room_profiles: Dict[Any, Dict[str, Any]] = {}
    section_profiles: Dict[Any, Dict[str, Any]] = {}
    subject_profiles: Dict[Any, Dict[str, Any]] = {}
    section_batches: Dict[Any, List[Dict[str, Any]]] = {}

    if tier == "SMALL_GULF_10":
        operating_days = ["SUN", "MON", "TUE", "WED", "THU"]
        max_period = 7
        time_slots = _build_gulf_sun_thu_slots(7, 4)
        num_sections, num_classrooms, num_labs, num_faculty = 10, 10, 4, 24
        use_sub_batches = True
        allowed_shifts = ["REGULAR"]
    elif tier == "MEDIUM_MULTI_44":
        operating_days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        max_period = 8
        time_slots = _build_aicte_6x8_slots()
        num_sections, num_classrooms, num_labs, num_faculty = 44, 32, 10, 80
        use_sub_batches = False
        allowed_shifts = ["REGULAR"]
    else:
        operating_days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        max_period = 10
        time_slots = _build_dual_shift_6x10_slots()
        num_sections, num_classrooms, num_labs, num_faculty = 100, 45, 15, 150
        use_sub_batches = False
        allowed_shifts = ["MORNING", "EVENING"]

    for i in range(1, num_classrooms + 1):
        rid = i
        rooms.append({"id": rid, "code": f"CR-{i:03d}", "capacity": 70, "room_type": "classroom", "block": f"BLK-{(i % 2) + 1}"})
        room_profiles[rid] = {"equipment_tags": ["PROJECTOR"], "allowed_shift_codes": list(allowed_shifts)}

    for j in range(1, num_labs + 1):
        rid = num_classrooms + j
        cap = 35 if use_sub_batches else 70
        rooms.append({"id": rid, "code": f"LAB-{j:03d}", "capacity": cap, "room_type": "computer_lab", "block": "BLK-2"})
        room_profiles[rid] = {"equipment_tags": ["FPGA", "LAB"], "allowed_shift_codes": list(allowed_shifts)}

    fac_names = [f"Fac-{idx:03d}" for idx in range(1, num_faculty + 1)]
    expected_total = 0

    if tier == "SMALL_GULF_10":
        elective_baskets.append({"id": 1, "code": "PE-1", "year_level": 3, "slots_per_week": 2, "subject_ids": [90001, 90002], "is_active": True})
        subject_profiles[99999] = {"required_equipment_tags": ["FPGA"], "lab_batch_required": True}

    theory_courses_per_sec = 3 if tier == "SMALL_GULF_10" else (4 if tier == "MEDIUM_MULTI_44" else 3)
    for s_idx in range(1, num_sections + 1):
        yr = 2 + (s_idx % 3)
        sec_name = f"SEC-{s_idx:03d}"
        sec_shift = "REGULAR" if len(allowed_shifts) == 1 else ("MORNING" if s_idx <= num_sections // 2 else "EVENING")
        sections.append({"id": s_idx, "name": sec_name, "student_count": 60, "year_level": yr})
        section_profiles[s_idx] = {"shift_code": sec_shift}
        if use_sub_batches:
            section_batches[s_idx] = [
                {"batch_name": "B1", "student_count": 30},
                {"batch_name": "B2", "student_count": 30},
            ]

        core_fac_pool = fac_names[:20] if tier == "SMALL_GULF_10" else fac_names
        base_fac = (s_idx - 1) * 2
        for c_idx in range(theory_courses_per_sec):
            sub_id = 10000 + s_idx * 100 + c_idx + 1
            fac = core_fac_pool[(base_fac + c_idx) % len(core_fac_pool)]
            slots_need = 3 if (c_idx % 2 == 0 or rng.random() > 0.25) else 2
            section_subjects.append({
                "section_id": s_idx,
                "subject_id": sub_id,
                "subject_code": f"TH{s_idx:03d}{c_idx + 1}",
                "name": f"Theory {c_idx + 1}",
                "subject_type": "L",
                "total_slots_needed": slots_need,
                "faculty_name": fac,
            })
            expected_total += slots_need

        # One 2h lab per section
        lab_sub_id = 99999 if tier == "SMALL_GULF_10" else (10000 + s_idx * 100 + 99)
        lab_fac = core_fac_pool[(base_fac + 1) % len(core_fac_pool)]
        section_subjects.append({
            "section_id": s_idx,
            "subject_id": lab_sub_id,
            "subject_code": f"LAB{s_idx:03d}P",
            "name": "FPGA Practical" if tier == "SMALL_GULF_10" else "Computing Lab",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": lab_fac,
        })
        expected_total += 2

        if tier == "SMALL_GULF_10" and yr == 3:
            is_even = (s_idx % 2 == 0)
            pe_sid = 90002 if is_even else 90001
            pe_code = "PE302" if is_even else "PE301"
            pe_fac = "Fac-024" if is_even else "Fac-023"
            section_subjects.append({
                "section_id": s_idx,
                "subject_id": pe_sid,
                "subject_code": pe_code,
                "name": "CBCS Elective",
                "subject_type": "L",
                "total_slots_needed": 2,
                "faculty_name": pe_fac,
            })
            expected_total += 2

    return BenchmarkWorkload(
        tier=tier,
        seed=seed,
        operating_days=operating_days,
        max_period=max_period,
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        elective_baskets=elective_baskets,
        room_profiles=room_profiles,
        section_profiles=section_profiles,
        subject_profiles=subject_profiles,
        section_batches=section_batches,
        expected_demand_periods=expected_total,
    )


def run_benchmark_tier(
    tier: BenchmarkTier,
    *,
    seed: int = 42,
    timeout_seconds: int = 25,
    use_hierarchical: Optional[bool] = None,
) -> Dict[str, Any]:
    """Run preflight, graph feasibility, CP-SAT solve, and parameterized ConflictChecker for a tier."""
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver, SolverConfig
    from backend.solver.dynamic_constraint_compiler import preflight_pigeonhole_audit
    from backend.solver.graph_feasibility import TimetableConflictGraph

    wl = generate_workload(tier, seed=seed)

    t0 = time.perf_counter()
    preflight = preflight_pigeonhole_audit(
        sections=wl.sections,
        section_subjects=wl.section_subjects,
        rooms=wl.rooms,
        time_slots=wl.time_slots,
        room_profiles=wl.room_profiles,
        section_profiles=wl.section_profiles,
        subject_profiles=wl.subject_profiles,
        section_batches=wl.section_batches,
    )
    preflight_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    graph_audit = TimetableConflictGraph(
        sections=wl.sections,
        section_subjects=wl.section_subjects,
        time_slots=wl.time_slots,
        elective_baskets=wl.elective_baskets,
    ).audit_feasibility()
    graph_ms = (time.perf_counter() - t1) * 1000.0

    from backend.solver.strategy_selector import select_solver_strategy
    strategy_decision = select_solver_strategy(
        sections=wl.sections,
        section_subjects=wl.section_subjects,
        rooms=wl.rooms,
        time_slots=wl.time_slots,
        timeout_seconds=timeout_seconds,
        override=use_hierarchical,
    )
    eff_hier = strategy_decision.use_hierarchical
    cfg = SolverConfig(
        algorithm="CP-SAT",
        timeout_seconds=timeout_seconds,
        use_hierarchical=eff_hier,
        allow_dynamic_calendar=True,
        inject_institutional_slots=False,
        random_seed=seed,
        num_search_workers=4,
    )

    t2 = time.perf_counter()
    if eff_hier:
        solve_res = CPSATSolver.solve_hierarchically(
            sections=wl.sections,
            section_subjects=wl.section_subjects,
            rooms=wl.rooms,
            time_slots=wl.time_slots,
            config=cfg,
            elective_baskets=wl.elective_baskets,
            room_profiles=wl.room_profiles,
            section_profiles=wl.section_profiles,
            subject_profiles=wl.subject_profiles,
            section_batches=wl.section_batches,
        )
    else:
        solver = CPSATSolver(cfg)
        solve_res = solver.solve(
            sections=wl.sections,
            section_subjects=wl.section_subjects,
            rooms=wl.rooms,
            time_slots=wl.time_slots,
            elective_baskets=wl.elective_baskets,
            room_profiles=wl.room_profiles,
            section_profiles=wl.section_profiles,
            subject_profiles=wl.subject_profiles,
            section_batches=wl.section_batches,
        )
    solve_wall_s = time.perf_counter() - t2

    entries = solve_res.get("entries", [])
    slots_by_id = {str(slot.get("id")): slot for slot in wl.time_slots}
    sections_by_id = {section.get("id"): section for section in wl.sections}
    shift_domain_violations = 0
    for entry in entries:
        section = sections_by_id.get(entry.get("section_id"), {})
        section_profile = wl.section_profiles.get(section.get("id"), {})
        required_shift = str(section_profile.get("shift_code") or "REGULAR").strip().upper()
        slot = slots_by_id.get(str(entry.get("time_slot_id")), {})
        actual_shift = str(slot.get("shift_id") or "REGULAR").strip().upper()
        if required_shift != actual_shift:
            shift_domain_violations += 1
    checker = ConflictChecker(
        operating_days=wl.operating_days,
        max_period=wl.max_period,
        time_slots=wl.time_slots,
        allow_dynamic_calendar=True,
    )
    report = checker.detect(
        entries,
        context={
            "subject_profiles": wl.subject_profiles,
            "section_batches": wl.section_batches,
        },
    )

    completion_pct = (
        round((len(entries) / wl.expected_demand_periods) * 100.0, 2)
        if wl.expected_demand_periods > 0
        else 100.0
    )

    return {
        "tier": tier,
        "seed": seed,
        "sections_count": len(wl.sections),
        "rooms_count": len(wl.rooms),
        "usable_weekly_slots": len([t for t in wl.time_slots if not t.get("is_blocked")]),
        "preflight_feasible": bool(preflight.get("feasible")),
        "preflight_ms": round(preflight_ms, 2),
        "graph_feasible": bool(graph_audit.get("is_feasible")),
        "graph_clique_omega": int(graph_audit.get("max_clique_size", 0)),
        "graph_ms": round(graph_ms, 2),
        "solver_status": solve_res.get("status"),
        "solve_wall_s": round(solve_wall_s, 3),
        "entries_count": len(entries),
        "expected_demand_periods": wl.expected_demand_periods,
        "demand_completion_pct": completion_pct,
        "checker_is_valid": bool(report.is_valid),
        "hard_violations": int(report.total_hard_violations),
        "hard_violation_breakdown": {
            name: int(getattr(report, name))
            for name in (
                "room_type_clashes", "lab_continuity_clashes", "special_slot_clashes",
                "leadership_morning_clashes", "lab_start_period_clashes",
                "faculty_consecutive_clashes", "hc10_protection_clashes",
                "custom_rule_violations", "candidate_coordinate_unevaluated_items",
            )
        },
        "candidate_coordinate_details": list(report.candidate_coordinate_details[:100]),
        "shift_domain_violations": shift_domain_violations,
        "shift_domains_valid": shift_domain_violations == 0,
    }
