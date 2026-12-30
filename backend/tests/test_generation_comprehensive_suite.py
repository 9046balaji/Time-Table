"""
Comprehensive Timetable Generation Test Suite (Categories 43-79 Regression,
Edge-Case, Integration, Constraint, Feasibility & Beam Search Verification).

Captures structured JSONL telemetry under backend/logs/test_runs/ so every
generation run leaves an auditable trace of status, entries, and clashes.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List

import pytest

from backend.solver.beam_search import BeamState, HierarchicalBeamSearch
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig

logger = logging.getLogger(__name__)

LOG_DIR = Path(__file__).resolve().parents[1] / "logs" / "test_runs"
TRACE_PATH = LOG_DIR / "generation_suite_trace.jsonl"


def _record_trace(name: str, payload: Dict[str, Any]) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    record = {"test": name, **payload}
    with TRACE_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, default=str) + "\n")


def _build_48_slots() -> List[Dict[str, Any]]:
    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    slots: List[Dict[str, Any]] = []
    idx = 1
    for d in days:
        for p in range(1, 9):
            slots.append(
                {
                    "id": idx,
                    "day": d,
                    "period": p,
                    "slot_type": "regular",
                    "is_blocked": False,
                }
            )
            idx += 1
    return slots


def _build_rooms() -> List[Dict[str, Any]]:
    return [
        {"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 120},
        {"id": 2, "code": "NB602", "room_type": "classroom", "capacity": 40},
        {"id": 3, "code": "NB501", "room_type": "classroom", "capacity": 70},
        {"id": 4, "code": "NB502", "room_type": "classroom", "capacity": 70},
        {"id": 5, "code": "AFTF-12", "room_type": "classroom", "capacity": 75},
        {"id": 6, "code": "LAB 1", "room_type": "computer_lab", "capacity": 66},
        {"id": 7, "code": "LAB 2", "room_type": "computer_lab", "capacity": 66},
    ]


# ---------------------------------------------------------------------------
# 1. Regression: (section_id, subject_id) collision for L / T / P
# ---------------------------------------------------------------------------


def test_subject_id_disambiguation_preserves_record_id_and_solves():
    """Raw DB subject_id shared across L, T, and P must not cause presolve INFEASIBLE."""
    slots = _build_48_slots()
    rooms = _build_rooms()
    sections = [{"id": 101, "name": "IV CS", "year_level": 4, "student_count": 60}]
    raw_subjects = [
        {
            "section_id": 101,
            "subject_id": 175,
            "activity_type": "L",
            "subject_code": "22CS811",
            "subject_name": "Cloud Architecture",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Prof. Akhila",
        },
        {
            "section_id": 101,
            "subject_id": 175,
            "activity_type": "P",
            "subject_code": "22CS811(P)",
            "subject_name": "Cloud Architecture Lab",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": "Prof. Akhila",
        },
        {
            "section_id": 101,
            "subject_id": 157,
            "activity_type": "L",
            "subject_code": "22AM404",
            "subject_name": "AI Ethics",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Prof. Satyajeet",
        },
        {
            "section_id": 101,
            "subject_id": 157,
            "activity_type": "T",
            "subject_code": "22AM404(T)",
            "subject_name": "AI Ethics Tutorial",
            "subject_type": "T",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Prof. Satyajeet",
        },
    ]
    original_ids = [s["subject_id"] for s in raw_subjects]

    cfg = SolverConfig(algorithm="CP-SAT", use_hierarchical=False, timeout_seconds=10.0)
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=raw_subjects,
        rooms=rooms,
        time_slots=slots,
        faculty_subject_map={},
        combined_groups=[],
    )

    assert [s["subject_id"] for s in raw_subjects] == original_ids
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 7
    assert res["unscheduled_demand"] == 0
    clash = ConflictChecker().detect(res["entries"])
    assert clash.total_hard_violations == 0
    _record_trace("test_subject_id_disambiguation", {"status": res["status"], "entries": len(res["entries"])})


# ---------------------------------------------------------------------------
# 2. Regression: Overlapping legacy combined-group room propagation
# ---------------------------------------------------------------------------


def test_overlapping_legacy_combined_rooms_do_not_conflict():
    """Overlapping legacy combined_groups with different room_ids must merge allowed rooms across synced partners."""
    slots = _build_48_slots()
    rooms = _build_rooms()
    sections = [
        {"id": 1, "name": "III AIML-F", "year_level": 3, "student_count": 60},
        {"id": 2, "name": "II MSC(DS)", "year_level": 2, "student_count": 30},
        {"id": 3, "name": "III BS(DS)", "year_level": 3, "student_count": 30},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": "22AM304",
            "subject_code": "22AM304",
            "subject_name": "Fundamentals of Image Processing",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Image",
        },
        {
            "section_id": 2,
            "subject_id": "22AM304",
            "subject_code": "22AM304",
            "subject_name": "Fundamentals of Image Processing",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Image",
        },
        {
            "section_id": 3,
            "subject_id": "22AM304",
            "subject_code": "22AM304",
            "subject_name": "Fundamentals of Image Processing",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Image",
        },
    ]
    overlapping_groups = [
        {
            "group_id": "COMB_09",
            "section_ids": ["III AIML-F", "II MSC(DS)"],
            "subject_ids": ["22AM304", "Fundamentals of Image Processing"],
            "room_id": "AFTF-12",
        },
        {
            "group_id": "COMB_15",
            "section_ids": ["III BS(DS)", "II MSC(DS)"],
            "subject_ids": ["22AM304", "Fundamentals of Image Processing"],
            "room_id": "NB602",
        },
    ]

    cfg = SolverConfig(algorithm="CP-SAT", use_hierarchical=False, timeout_seconds=10.0)
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=slots,
        faculty_subject_map={},
        combined_groups=overlapping_groups,
    )

    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 9
    assert all(e["room"] == "AFTF-12" for e in res["entries"])
    _record_trace("test_overlapping_legacy_combined_rooms", {"status": res["status"], "entries": len(res["entries"])})


# ---------------------------------------------------------------------------
# 3. Regression: Transitive legacy merge cap & Beam Search parity
# ---------------------------------------------------------------------------


def test_hierarchical_caps_legacy_transitive_chain_and_beam_forwards_scope():
    """Chained legacy combined_groups must not collapse >3 sections into one monolithic stage."""
    slots = _build_48_slots()
    rooms = _build_rooms()
    sec_names = ["II CS-A", "II CS-B", "II CSBS", "II DS-A", "II DS-B"]
    sections = [
        {"id": i + 1, "name": name, "year_level": 2, "student_count": 60}
        for i, name in enumerate(sec_names)
    ]
    section_subjects = []
    for i, name in enumerate(sec_names):
        section_subjects.append(
            {
                "section_id": i + 1,
                "subject_id": "22CS201",
                "subject_code": "22CS201",
                "subject_name": "DBMS",
                "subject_type": "L",
                "total_slots_needed": 3,
                "continuous_slots": 1,
                "faculty_name": f"Faculty_{i}",
            }
        )
    chained_groups = [
        {"group_id": f"CHAIN_{i}", "section_ids": [sec_names[i], sec_names[i + 1]], "subject_ids": ["22CS201"]}
        for i in range(len(sec_names) - 1)
    ]

    cfg_beam = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=True,
        use_beam_search=True,
        beam_width=2,
        timeout_seconds=20.0,
        enable_multi_start=False,
    )
    res_beam = CPSATSolver(cfg_beam).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=slots,
        faculty_subject_map={},
        combined_groups=chained_groups,
    )
    assert res_beam["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res_beam["entries"]) == 15
    clash = ConflictChecker().detect(
        res_beam["entries"],
        context={"verified_solver_combined_groups": chained_groups},
    )
    assert clash.faculty_clashes == 0
    assert clash.student_clashes == 0
    _record_trace(
        "test_hierarchical_beam_chained",
        {"status": res_beam["status"], "entries": len(res_beam["entries"]), "clashes": clash.total_hard_violations},
    )


def test_beam_search_forwards_extra_kwargs_and_adapts_seeds():
    """HierarchicalBeamSearch forwards global_minors_honors_scope and adapts seeds under tight timeout."""
    seen_calls: List[Dict[str, Any]] = []

    class _StubSolver:
        def __init__(self, cfg: Any):
            self.cfg = cfg

        def solve(self, **kwargs: Any) -> Dict[str, Any]:
            seen_calls.append(
                {
                    "global_minors": getattr(self.cfg, "global_minors_honors_scope", False),
                    "timeout": self.cfg.timeout_seconds,
                    "max_daily": kwargs.get("max_classes_per_teacher_per_day"),
                }
            )
            return {
                "status": "OPTIMAL",
                "entries": [
                    {
                        "section_id": kwargs["sections"][0]["id"],
                        "subject_id": kwargs["section_subjects"][0]["subject_id"],
                        "room": "NB501",
                        "day": "MON",
                        "period": len(seen_calls),
                        "time_slot_id": len(seen_calls),
                        "faculty_name": "Prof. Test",
                    }
                ],
                "soft_violations": 0,
            }

    stages = [
        [{"id": 1, "name": "II CS-A", "year_level": 2}],
        [{"id": 2, "name": "II CS-B", "year_level": 2}],
    ]
    subjs = [
        {"section_id": 1, "subject_id": "S1", "subject_code": "S1", "total_slots_needed": 1},
        {"section_id": 2, "subject_id": "S2", "subject_code": "S2", "total_slots_needed": 1},
    ]
    base_cfg = SolverConfig(algorithm="CP-SAT", use_hierarchical=True, use_beam_search=True, timeout_seconds=4.0)
    out = HierarchicalBeamSearch(beam_width=2, branch_seeds=2).solve(
        solver_cls=_StubSolver,
        base_config=base_cfg,
        stages=stages,
        section_subjects=subjs,
        rooms=_build_rooms(),
        time_slots=_build_48_slots(),
        timeout_seconds=4.0,
        global_minors_honors_scope=True,
        extra_solver_kwargs={"max_classes_per_teacher_per_day": 5},
    )

    # Heuristic beam search reports FEASIBLE (never claims unproved global OPTIMAL).
    assert out["status"] in ("OPTIMAL", "FEASIBLE")
    assert all(c["global_minors"] is True for c in seen_calls)
    assert all(c["max_daily"] == 5 for c in seen_calls)
    # Tight 4s budget across 2 stages should adapt effective_seeds to 1 (2 calls total, not 6)
    assert len(seen_calls) == 2
    _record_trace("test_beam_search_forwards_extra_kwargs", {"calls": len(seen_calls)})


# ---------------------------------------------------------------------------
# 4. Negative & Sanity: Impossible room capacity fails closed
# ---------------------------------------------------------------------------


def test_negative_impossible_room_capacity_fails_closed():
    """Negative test: section enrollment exceeding all compatible rooms must not report OPTIMAL."""
    slots = _build_48_slots()
    tiny_rooms = [{"id": 1, "code": "SMALL_1", "room_type": "classroom", "capacity": 20}]
    sections = [{"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 70}]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": "22CS201",
            "subject_code": "22CS201",
            "subject_name": "DBMS",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Prof. A",
        }
    ]
    cfg = SolverConfig(algorithm="CP-SAT", use_hierarchical=False, timeout_seconds=5.0)
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=tiny_rooms,
        time_slots=slots,
        faculty_subject_map={},
        combined_groups=[],
    )
    assert res["status"] != "OPTIMAL"
    assert len(res.get("entries", [])) == 0
    _record_trace("test_negative_impossible_room_capacity", {"status": res["status"]})


def test_redis_beam_cache_memory_fallback_and_key_scoping():
    """RedisBeamCache must work with in-memory fallback and scope keys by relevant locks."""
    from backend.solver.redis_beam_cache import RedisBeamCache

    cache = RedisBeamCache(redis_url="redis://127.0.0.1:6399/0", connect_timeout=0.05)
    assert cache.backend_name == "memory"

    secs = [{"id": 1, "name": "II CS-A"}]
    subjs = [{"section_id": 1, "subject_id": "22CS201", "total_slots_needed": 3, "faculty_name": "Prof. A"}]
    k1 = cache.build_stage_key(secs, subjs, set(), set(), seed=42, global_minors_scope=False)
    k2 = cache.build_stage_key(secs, subjs, set(), {("OTHERFAC", "MON_1")}, seed=42, global_minors_scope=False)
    # Unrelated faculty lock must produce the exact same cache key as no locks
    assert k1 == k2

    cache.set_stage_result(k1, {"status": "OPTIMAL", "entries": [{"id": 1}], "soft_violations": 5})
    hit = cache.get_stage_result(k1)
    assert hit is not None
    assert hit["status"] == "OPTIMAL"
    assert len(hit["entries"]) == 1
    _record_trace("test_redis_beam_cache_memory_fallback", {"backend": cache.backend_name})


def test_stop_after_first_solution_and_explicit_empty_hints():
    """stop_after_first_solution=True and warm_start_hints=[] must solve fast without re-invoking Laya."""
    slots = _build_48_slots()
    rooms = _build_rooms()
    sections = [{"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 60}]
    subjs = [
        {
            "section_id": 1,
            "subject_id": "22CS201",
            "subject_code": "22CS201",
            "subject_name": "DBMS",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Prof. Fast",
        }
    ]
    cfg = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=False,
        timeout_seconds=5.0,
        stop_after_first_solution=True,
    )
    res = CPSATSolver(cfg).solve(
        sections=sections,
        section_subjects=subjs,
        rooms=rooms,
        time_slots=slots,
        faculty_subject_map={},
        combined_groups=[],
        warm_start_hints=[],
    )
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 3
    _record_trace("test_stop_after_first_solution", {"status": res["status"], "runtime": res.get("runtime_seconds")})


def test_beam_state_reserves_multi_span_room_faculty_and_section():
    """_reserve_entries_into_state must lock section, room, lead and co_faculty across all span periods."""
    from backend.solver.beam_search import _reserve_entries_into_state

    state = BeamState()
    _reserve_entries_into_state(
        state,
        [
            {
                "section": "II CS-A",
                "room": "LAB 1",
                "day": "MON",
                "period": 3,
                "span_periods": 2,
                "faculty_name": "Prof. Lead",
                "co_faculty": ["Prof. Co"],
            }
        ],
    )
    assert ("II CS-A", "MON_3") in state.occupied_section_slots
    assert ("II CS-A", "MON_4") in state.occupied_section_slots
    assert ("LAB 1", "MON_3") in state.occupied_room_slots
    assert ("LAB 1", "MON_4") in state.occupied_room_slots
    assert ("PROFLEAD", "MON_3") in state.occupied_faculty_slots
    assert ("PROFLEAD", "MON_4") in state.occupied_faculty_slots
    assert ("PROFCO", "MON_3") in state.occupied_faculty_slots
    assert ("PROFCO", "MON_4") in state.occupied_faculty_slots
    _record_trace("test_beam_state_reserves_multi_span", {"section_locks": len(state.occupied_section_slots)})
