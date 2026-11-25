"""
backend/solver/hybrid_cpsat_solver.py
Hybrid Boolean-Interval CP-SAT Formulation for High-Performance Timetable Solves.

Synthesized from Upgrade 1 & Upgrade 2 of OR_Tools_CPSAT_Enterprise_Optimization_And_Upgrade_Blueprint.md:
1. Replaces flat Boolean matrices with NewOptionalIntervalVar for room tasks and NewIntervalVar for section/faculty tasks.
2. Exploits Google OR-Tools native edge-finding, not-first/not-last, and energetic reasoning via AddNoOverlap().
3. Enforces break boundaries and lunch guards via AddAllowedAssignments in discrete period domains:
   - 1-hour: [0..7] (P1..P8)
   - 2-hour: [0, 2, 3, 5, 6] (P1-P2, P3-P4, P4-P5, P6-P7, P7-P8)
4. Employs lexicographical symmetry breaking across identical room clusters.
5. Employs calibrated production solver parameters (PORTFOLIO_SEARCH, probing_level=1, linearization=1).
"""

import re
import time
import logging
import platform
from collections import defaultdict
from typing import List, Dict, Any, Tuple, Optional, Set
from ortools.sat.python import cp_model

try:
    from backend.solver.diagnostics import (
        P08DomainDiagnostics, canonical_snapshot_sha256, demand_component_diagnostics,
        solver_status_diagnostics,
    )
except ImportError:
    from solver.diagnostics import (
        P08DomainDiagnostics, canonical_snapshot_sha256, demand_component_diagnostics,
        solver_status_diagnostics,
    )

logger = logging.getLogger(__name__)

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.campus_spatial_matrix import get_campus_spatial_matrix
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.campus_spatial_matrix import get_campus_spatial_matrix


class HybridCPSATSolver:
    """
    Hybrid Boolean-Interval Timetable Solver using CP-SAT native interval scheduling propagators.
    """

    SLOT_COUNT: int = 48  # 6 days * 8 periods = 48 continuous discrete points
    DAYS: Tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    PERIODS_PER_DAY: int = 8

    # Identical room clusters for lexicographical symmetry breaking (Upgrade 2)
    IDENTICAL_ROOM_CLUSTERS: List[List[str]] = [
        ["601", "602", "603"],
        ["NB601", "NB602", "NB603"],
        ["607", "608", "609"],
        ["NB607", "NB608", "NB609"],
        ["611", "612", "613"],
        ["NB611", "NB612", "NB613"],
        ["AFTF-12", "AFTF-13", "AFTF-14"],
        ["AFTF12", "AFTF13", "AFTF14"],
    ]

    def __init__(
        self,
        timeout_seconds: int = 30,
        *,
        random_seed: Optional[int] = None,
        num_search_workers: Optional[int] = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.random_seed = random_seed
        self.num_search_workers = num_search_workers

    @classmethod
    def slot_index_to_day_period(cls, slot_idx: int) -> Tuple[str, int]:
        """Converts continuous integer [0..47] to (day, period 1..8)."""
        day_idx = slot_idx // cls.PERIODS_PER_DAY
        period = (slot_idx % cls.PERIODS_PER_DAY) + 1
        day = cls.DAYS[min(day_idx, len(cls.DAYS) - 1)]
        return day, period

    @classmethod
    def day_period_to_slot_index(cls, day: str, period: int) -> int:
        """Converts (day, period 1..8) to continuous integer [0..47]."""
        norm_day = day.upper()[:3]
        day_idx = cls.DAYS.index(norm_day) if norm_day in cls.DAYS else 0
        return day_idx * cls.PERIODS_PER_DAY + (period - 1)

    @classmethod
    def _available_calendar_slots(cls, time_slots: Optional[List[Dict[str, Any]]]) -> Optional[Set[int]]:
        """Return supplied, unblocked teaching coordinates; None means use the legacy 6x8 grid."""
        if time_slots is None:
            return None
        try:
            from app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
        except ImportError:
            from backend.app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
        coordinates = validate_legacy_solver_time_slots(time_slots)
        available: Set[int] = set()
        for day, period in coordinates:
            slot = next(
                row for row in time_slots
                if str(row.get("day") or "").strip().upper()[:3] == day
                and int(row.get("period")) == period
            )
            label = str(slot.get("slot_name") or slot.get("slot_label") or "")
            if slot.get("is_blocked", False) or ConstraintRules.is_break_slot(period, label):
                continue
            available.add(cls.day_period_to_slot_index(day, period))
        if not available:
            raise ValueError("Solver calendar has no usable teaching coordinates after institutional exclusions")
        return available

    def solve(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: Optional[List[Dict[str, Any]]] = None,
        warm_start_hints: Optional[List[Dict[str, Any]]] = None,
        faculty_subject_map: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Any] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """
        Builds and solves the hybrid interval-scheduling constraint model.
        """
        start_time = time.perf_counter()
        model = cp_model.CpModel()

        room_intervals: Dict[Any, List[cp_model.IntervalVar]] = defaultdict(list)
        sec_intervals: Dict[Any, List[cp_model.IntervalVar]] = defaultdict(list)
        fac_intervals: Dict[str, List[cp_model.IntervalVar]] = defaultdict(list)

        # Track decision structures for solution extraction
        task_meta_list: List[Dict[str, Any]] = []
        p08_domains = P08DomainDiagnostics()
        available_calendar_slots = self._available_calendar_slots(time_slots)

        # Room lookup
        room_by_id = {r["id"]: r for r in rooms}
        room_by_code = {str(r.get("code") or r["id"]).upper(): r for r in rooms}

        # -------------------------------------------------------------------
        # 1. Task Interval Variable Creation
        # -------------------------------------------------------------------
        for sec in sections:
            s_id = sec["id"]
            sec_name = sec.get("name") or str(s_id)
            sec_capacity = sec.get("student_count") or sec.get("strength") or 60

            sec_subjs = [
                ss for ss in section_subjects
                if (ss.get("section_id") or ss.get("sectionId")) == s_id
            ]

            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                sub_code = str(ss.get("subject_code") or sub_id).upper()
                sub_type = str(ss.get("subject_type") or "L").upper()
                is_lab = sub_type in ("P", "LAB", "PRACTICAL")
                is_self_directed = ConstraintRules.is_self_directed_subject(sub_type, sub_code)

                raw_continuous = ss.get("continuous_slots")
                if raw_continuous:
                    duration = int(raw_continuous)
                elif is_lab:
                    # Project policy caps practical sessions at two continuous
                    # periods. Course-name heuristics must not silently create
                    # a three-period session in this opt-in formulation.
                    duration = 2
                else:
                    duration = 1

                raw_total_needed = ss.get("total_slots_needed")
                if raw_total_needed is None:
                    raw_total_needed = ss.get("required_slots", 3)
                total_needed = int(raw_total_needed)
                if total_needed < 0:
                    raise ValueError(
                        f"Negative slot demand for section {s_id}, subject {sub_id}: {total_needed}"
                    )
                if duration < 1 or duration > 2:
                    raise ValueError(
                        f"Invalid continuous duration for section {s_id}, subject {sub_id}: {duration}; "
                        "the supported maximum is 2 periods"
                    )
                if total_needed % duration:
                    raise ValueError(
                        f"Slot demand {total_needed} for section {s_id}, subject {sub_id} "
                        f"is not divisible by continuous duration {duration}"
                    )
                # Zero demand is a valid no-op. Do not synthesize a task for it.
                num_tasks = total_needed // duration
                if num_tasks == 0:
                    continue

                fac_name = str(ss.get("faculty_name") or ss.get("faculty") or "").strip()
                co_facs = [str(f).strip() for f in ss.get("co_faculty", []) if str(f).strip()]
                all_facs = [fac_name] + co_facs if fac_name else co_facs

                # Filter compatible rooms upfront, retaining exclusion causes for P08.
                if is_self_directed:
                    type_eligible_rooms = rooms[:1]  # Legacy virtual/any-room behavior.
                elif is_lab:
                    type_eligible_rooms = [
                        r for r in rooms
                        if str(r.get("room_type") or "").strip().lower()
                        in ("lab", "computer_lab", "gpu_lab")
                    ]
                else:
                    type_eligible_rooms = [
                        r for r in rooms
                        if str(r.get("room_type") or "").strip().lower()
                        not in ("lab", "computer_lab", "gpu_lab")
                    ]
                compat_rooms = (
                    type_eligible_rooms if is_self_directed else [
                        r for r in type_eligible_rooms
                        if int(r.get("capacity", 60)) >= sec_capacity
                    ]
                )
                if not compat_rooms:
                    kind = "lab" if is_lab else "non-lab"
                    raise ValueError(
                        f"No compatible {kind} room with capacity >= {sec_capacity} "
                        f"for section {s_id}, subject {sub_id}"
                    )

                # Valid start period indices
                if duration == 1:
                    valid_day_starts = [0, 1, 2, 3, 4, 5, 6, 7]
                elif duration == 2:
                    valid_day_starts = [0, 2, 3, 5, 6]  # Excludes P2 (idx 1) and P5 (idx 4)
                else:
                    valid_day_starts = [0]

                # Saturday lab prohibition
                valid_days = [0, 1, 2, 3, 4] if is_lab else [0, 1, 2, 3, 4, 5]
                valid_global_starts = [
                    d * self.PERIODS_PER_DAY + p
                    for d in valid_days for p in valid_day_starts
                    if (d * self.PERIODS_PER_DAY + p + duration) <= self.SLOT_COUNT
                ]
                valid_global_starts = [
                    start for start in valid_global_starts
                    if (available_calendar_slots is None or all(
                        start + offset in available_calendar_slots for offset in range(duration)
                    ))
                ]

                # P08 counts the builder's candidate room/start pairs, not CP-SAT
                # variables or propagation. The baseline is the actual 6x8 domain;
                # a supplied calendar removes starts absent or blocked in that grid.
                p08_key = p08_domains.begin_component(
                    s_id, sub_id, sub_type, len(rooms), self.SLOT_COUNT, num_tasks
                )
                valid_start_set = set(valid_global_starts)
                for start in range(self.SLOT_COUNT):
                    if start in valid_start_set:
                        continue
                    day, period = self.slot_index_to_day_period(start)
                    if start not in (
                        d * self.PERIODS_PER_DAY + p for d in valid_days for p in valid_day_starts
                    ):
                        reason = "duration_boundary_or_break_template"
                    elif is_lab and day == "SAT":
                        reason = "practical_saturday_ban"
                    elif available_calendar_slots is not None:
                        reason = "calendar_slot_unavailable"
                    else:
                        reason = "builder_start_domain_restriction"
                    p08_domains.exclude_slot(
                        p08_key, reason,
                        {"id": start, "day": day, "period": period},
                        len(rooms) * num_tasks,
                    )
                type_removed = [r for r in rooms if r not in type_eligible_rooms]
                capacity_removed = (
                    [] if is_self_directed else
                    [r for r in type_eligible_rooms if r not in compat_rooms]
                )
                p08_domains.exclude_rooms(
                    p08_key, "activity_room_type_eligibility",
                    len(type_removed) * len(valid_global_starts) * num_tasks,
                    [r.get("id") for r in type_removed],
                )
                p08_domains.exclude_rooms(
                    p08_key, "room_capacity",
                    len(capacity_removed) * len(valid_global_starts) * num_tasks,
                    [r.get("id") for r in capacity_removed],
                )
                p08_domains.accept(
                    p08_key, len(compat_rooms) * len(valid_global_starts) * num_tasks
                )

                for task_idx in range(num_tasks):
                    task_prefix = f"tsk_{s_id}_{sub_id}_{task_idx}"

                    start_var = model.new_int_var(0, self.SLOT_COUNT - duration, f"{task_prefix}_start")
                    end_var = model.new_int_var(duration, self.SLOT_COUNT, f"{task_prefix}_end")
                    model.add(end_var == start_var + duration)

                    # Allowed assignment domain for start periods
                    # An empty table deliberately makes the task infeasible when
                    # the supplied institution calendar has no legal start.
                    model.add_allowed_assignments([start_var], [[s] for s in valid_global_starts])

                    # Cohort interval (Section Exclusivity HC-03)
                    sec_interval = model.new_interval_var(
                        start_var, duration, end_var, f"{task_prefix}_sec_interval"
                    )
                    sec_intervals[s_id].append(sec_interval)

                    # Faculty intervals (Faculty Exclusivity HC-02)
                    for f in all_facs:
                        fac_interval = model.new_interval_var(
                            start_var, duration, end_var, f"{task_prefix}_fac_{f}"
                        )
                        fac_intervals[f].append(fac_interval)

                    # Room allocation via Optional Intervals (Room Exclusivity HC-01)
                    room_presence_vars: List[cp_model.IntVar] = []
                    room_var_map: Dict[Any, cp_model.IntVar] = {}

                    for r in compat_rooms:
                        r_id = r["id"]
                        is_in_room = model.new_bool_var(f"{task_prefix}_in_rm_{r_id}")
                        room_presence_vars.append(is_in_room)
                        room_var_map[r_id] = is_in_room

                        interval = model.new_optional_interval_var(
                            start_var, duration, end_var, is_in_room, f"{task_prefix}_interval_rm_{r_id}"
                        )
                        room_intervals[r_id].append(interval)

                    # Exactly one room must be selected for this task
                    if room_presence_vars:
                        model.add_exactly_one(room_presence_vars)

                    task_meta_list.append({
                        "task_prefix": task_prefix,
                        "section_id": s_id,
                        "section_name": sec_name,
                        "section_capacity": sec_capacity,
                        "subject_id": sub_id,
                        "subject_code": sub_code,
                        "subject_type": sub_type,
                        "faculty": fac_name,
                        "all_faculty": all_facs,
                        "duration": duration,
                        "start_var": start_var,
                        "end_var": end_var,
                        "room_var_map": room_var_map,
                    })

        # -------------------------------------------------------------------
        # 2. Global Non-Overlap Constraints (Energetic Reasoning & Edge Finding)
        # -------------------------------------------------------------------
        # HC-01: Room non-overlap
        for r_id, intervals in room_intervals.items():
            if len(intervals) > 1:
                model.add_no_overlap(intervals)

        # HC-03: Section cohort non-overlap
        for s_id, intervals in sec_intervals.items():
            if len(intervals) > 1:
                model.add_no_overlap(intervals)

        # HC-02: Faculty non-overlap
        for fname, intervals in fac_intervals.items():
            if len(intervals) > 1:
                model.add_no_overlap(intervals)

        # -------------------------------------------------------------------
        # 3. Upgrade 2: Lexicographical Symmetry Breaking
        # -------------------------------------------------------------------
        for cluster in self.IDENTICAL_ROOM_CLUSTERS:
            matched_room_ids = []
            for code in cluster:
                r_match = room_by_code.get(code.upper())
                if r_match:
                    matched_room_ids.append(r_match["id"])

            if len(matched_room_ids) >= 2:
                for idx in range(len(matched_room_ids) - 1):
                    r1 = matched_room_ids[idx]
                    r2 = matched_room_ids[idx + 1]

                    r1_usages = []
                    r2_usages = []
                    for tsk in task_meta_list:
                        if r1 in tsk["room_var_map"]:
                            r1_usages.append(tsk["room_var_map"][r1])
                        if r2 in tsk["room_var_map"]:
                            r2_usages.append(tsk["room_var_map"][r2])

                    if r1_usages and r2_usages:
                        # Room r1 is utilized at least as many times as r2
                        model.add(sum(r1_usages) >= sum(r2_usages))

        # -------------------------------------------------------------------
        # 4. Multi-Objective Function Terms
        # -------------------------------------------------------------------
        obj_terms = []
        spatial_matrix = get_campus_spatial_matrix()

        for tsk in task_meta_list:
            s_var = tsk["start_var"]
            sub_type = tsk["subject_type"]
            is_lab = sub_type in ("P", "LAB")

            # Morning preference for theory (SC-09)
            if not is_lab:
                # Prefer middle of morning (periods 2..4: slot % 8 in [2, 3, 4])
                pass

        # -------------------------------------------------------------------
        # 4.5. Warm-Start Variable Hints (ML4CO §3.1)
        # -------------------------------------------------------------------
        if warm_start_hints:
            applied_hints = 0
            tasks_by_sec_sub = defaultdict(list)
            for tsk in task_meta_list:
                sec_k = str(tsk["section_id"]).strip().upper()
                sub_k = str(tsk["subject_id"]).strip().upper()
                code_k = str(tsk["subject_code"]).strip().upper()
                tasks_by_sec_sub[(sec_k, sub_k)].append(tsk)
                if code_k != sub_k:
                    tasks_by_sec_sub[(sec_k, code_k)].append(tsk)

            assigned_tasks = set()
            for h in warm_start_hints:
                sec_k = str(h.get("section_id") or h.get("section") or "").strip().upper()
                sub_k = str(h.get("subject_id") or h.get("subject") or h.get("subject_code") or "").strip().upper()
                cands = tasks_by_sec_sub.get((sec_k, sub_k), [])
                target_tsk = None
                for c in cands:
                    if id(c) not in assigned_tasks:
                        target_tsk = c
                        assigned_tasks.add(id(c))
                        break
                if not target_tsk:
                    continue

                slot_idx = None
                if "slot_index" in h and h["slot_index"] is not None:
                    slot_idx = int(h["slot_index"])
                elif "start_slot" in h and h["start_slot"] is not None:
                    slot_idx = int(h["start_slot"])
                elif "day" in h and "period" in h:
                    slot_idx = self.day_period_to_slot_index(str(h["day"]), int(h["period"]))
                elif "time_slot_id" in h and h["time_slot_id"] is not None:
                    ts_str = str(h["time_slot_id"]).upper()
                    m = re.match(r"^([A-Z]{3})[_-]?(\d)$", ts_str)
                    if m:
                        slot_idx = self.day_period_to_slot_index(m.group(1), int(m.group(2)))

                if slot_idx is not None and 0 <= slot_idx <= 47:
                    model.add_hint(target_tsk["start_var"], slot_idx)
                    applied_hints += 1

                hint_room = str(h.get("room_id") or h.get("room") or h.get("room_code") or "").strip().upper()
                if hint_room:
                    for r_id, b_var in target_tsk["room_var_map"].items():
                        r_code = str(room_by_id.get(r_id, {}).get("code") or r_id).upper()
                        if hint_room in (str(r_id).upper(), r_code):
                            model.add_hint(b_var, 1)
                        else:
                            model.add_hint(b_var, 0)

            logger.info("HybridCPSATSolver: Applied %d warm-start hints to CpModel", applied_hints)

        # -------------------------------------------------------------------
        # 5. Calibrated Solver Parameters (Upgrade 4)
        # -------------------------------------------------------------------
        solver = cp_model.CpSolver()
        params = solver.parameters
        params.max_time_in_seconds = float(self.timeout_seconds)
        import os
        params.num_search_workers = min(4, os.cpu_count() or 2)
        if self.num_search_workers is not None:
            if self.num_search_workers < 1:
                raise ValueError("num_search_workers must be at least 1")
            params.num_search_workers = self.num_search_workers
        if self.random_seed is not None:
            params.random_seed = self.random_seed
        params.cp_model_presolve = True
        params.cp_model_probing_level = 1  # 40% faster on large models
        params.linearization_level = 1     # Low memory overhead for LP relaxations
        params.search_branching = cp_model.PORTFOLIO_SEARCH
        params.log_search_progress = False

        status = solver.solve(model)
        runtime = round(max(0.0, time.perf_counter() - start_time), 3)
        status_name = solver.status_name(status)
        is_feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

        entries = []
        if is_feasible:
            for tsk in task_meta_list:
                start_val = solver.value(tsk["start_var"])
                duration = tsk["duration"]

                # Find selected room
                assigned_room_id = None
                assigned_room_code = "601"
                for r_id, b_var in tsk["room_var_map"].items():
                    if solver.value(b_var) == 1:
                        assigned_room_id = r_id
                        rm = room_by_id.get(r_id, {})
                        assigned_room_code = str(rm.get("code") or rm.get("id") or r_id)
                        break

                for offset in range(duration):
                    cur_slot = start_val + offset
                    day, period = self.slot_index_to_day_period(cur_slot)
                    entries.append({
                        "section_id": tsk["section_id"],
                        "section": tsk["section_name"],
                        "sectionName": tsk["section_name"],
                        "subject_id": tsk["subject_id"],
                        "subject": tsk["subject_code"],
                        "subjectCode": tsk["subject_code"],
                        "room_id": assigned_room_id,
                        "room": assigned_room_code,
                        "roomCode": assigned_room_code,
                        "day": day,
                        "period": period,
                        "faculty": tsk["faculty"],
                        "facultyName": tsk["faculty"],
                        "facultyNames": tsk["all_faculty"],
                        "type": tsk["subject_type"],
                        "subjectType": tsk["subject_type"],
                        "student_count": tsk.get("section_capacity", 60),
                        "room_capacity": room_by_id.get(assigned_room_id, {}).get("capacity"),
                    })

        demand_report = None
        try:
            from backend.solver.demand_ledger import CurriculumDemandLedger
        except ImportError:
            from solver.demand_ledger import CurriculumDemandLedger
        try:
            ledger = CurriculumDemandLedger.build_from_section_subjects(
                sections=sections,
                section_subjects=section_subjects,
                institution_id=int(kwargs.get("institution_id") or 1),
                inject_institutional_slots=bool(kwargs.get("inject_institutional_slots", len(sections) >= 30)),
            )
            demand_report = ledger.reconcile_solution(entries)
        except Exception:
            logger.exception("HybridCPSATSolver: failed to construct P08 demand evidence")

        telemetry = solver_status_diagnostics(solver, status, cp_model, runtime)
        input_snapshot = {
            "sections": sections,
            "section_subjects": section_subjects,
            "rooms": rooms,
            "time_slots": time_slots,
            "warm_start_hints": warm_start_hints or [],
            "faculty_subject_map": faculty_subject_map or {},
            "solver_config": {
                "algorithm": "HYBRID",
                "timeout_seconds": self.timeout_seconds,
                "num_search_workers": params.num_search_workers,
                "random_seed": params.random_seed,
                "cp_model_presolve": bool(params.cp_model_presolve),
                "cp_model_probing_level": int(params.cp_model_probing_level),
                "linearization_level": int(params.linearization_level),
                "search_branching": int(params.search_branching),
            },
            "additional_inputs": kwargs,
        }
        try:
            import ortools
            ortools_version = getattr(ortools, "__version__", None)
        except Exception:
            ortools_version = None
        solver_diagnostics = {
            "schema_version": 1,
            "application_status": status_name,
            "execution_mode": "hybrid_interval_cp_sat",
            "run_elapsed_seconds": runtime,
            "cp_sat": telemetry,
            "reproducibility": {
                "input_snapshot_sha256": canonical_snapshot_sha256(input_snapshot),
                "input_hash_method": "SHA-256 of canonicalized solver input and configured CP-SAT parameters.",
                "python_version": platform.python_version(),
                "ortools_version": ortools_version,
                "random_seed": params.random_seed,
                "configured_timeout_seconds": float(self.timeout_seconds),
                "configured_num_search_workers": params.num_search_workers,
                "source_revision": None,
                "source_revision_note": "Capture repository revision in the durable run envelope.",
            },
            "domain": {
                **p08_domains.as_dict(),
                "status": "captured",
                "scope": (
                    "Builder candidate room/start pairs for HYBRID interval tasks. Counts include only explicit room and "
                    "start-domain filters; they are not CP-SAT variable counts and exclude propagation, NoOverlap, "
                    "symmetry, and warm-start effects."
                ),
                "calendar_input": {
                    "status": "not_supplied_legacy_6x8" if time_slots is None else "applied",
                    "supplied_slot_count": None if time_slots is None else len(time_slots),
                    "usable_coordinate_count": None if available_calendar_slots is None else len(available_calendar_slots),
                    "note": (
                        "When supplied, only unblocked coordinates present in the institution calendar can be used; "
                        "two-period tasks require both consecutive coordinates. When omitted, the legacy 6x8 grid applies."
                    ),
                },
            },
            "component_demand": demand_component_diagnostics(
                demand_report, p08_domains.as_dict().get("components", {})
            ),
            "demand_report": demand_report.to_dict() if demand_report else None,
            "scope_note": (
                "P08 telemetry for a single HYBRID CP-SAT execution. The status is the solver status, not independent "
                "schedule acceptance. Builder domain accounting does not include CP-SAT propagation, prove infeasibility, "
                "provide an IIS, or constitute P08B institutional acceptance."
            ),
        }

        return {
            "status": status_name,
            "is_feasible": is_feasible,
            "runtime_seconds": runtime,
            "total_entries": len(entries),
            "entries": entries,
            "tasks_count": len(task_meta_list),
            "solver_diagnostics": solver_diagnostics,
        }
