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

    from app.services.solver_calendar_inputs import ALL_WEEKDAYS as DAYS
    PERIODS_PER_DAY: int = 8
    SLOT_COUNT = len(DAYS) * PERIODS_PER_DAY

    # Identical room clusters for lexicographical symmetry breaking (populated dynamically
    # from equivalent room attributes per institution; never hardcoded to one campus).
    IDENTICAL_ROOM_CLUSTERS: List[List[str]] = []
    _PLACEHOLDER_FACULTY: Set[str] = {
        "NONE", "NULL", "UNASSIGNED", "TBD", "TBA", "NA", "N/A", "NOTASSIGNED", "NOT ASSIGNED", "--", "-", ""
    }

    @staticmethod
    def _fac_identity_key(raw: Any) -> str:
        s = str(raw or "").strip().upper()
        if not s or s in HybridCPSATSolver._PLACEHOLDER_FACULTY:
            return ""
        s_no_title = re.sub(r"^(?:DR|PROF|MR|MS|MRS)\.?\s+", "", s).strip()
        return re.sub(r"[^A-Z0-9]", "", s_no_title or s)

    @staticmethod
    def _parse_year_level(sec: Dict[str, Any]) -> Optional[int]:
        y_lvl = sec.get("year_level")
        if isinstance(y_lvl, int) and not isinstance(y_lvl, bool) and 1 <= y_lvl <= 5:
            return y_lvl
        raw_name = str(sec.get("name") or sec.get("id") or "").upper().strip()
        tokens = set(re.split(r"[\s_\-./()]+", raw_name)) - {""}
        if tokens & {"MSC", "MTECH", "MCA", "POSTGRADUATE"} or "M.SC" in raw_name or "M.TECH" in raw_name:
            return 5
        if "IV" in tokens or "YEAR_4" in raw_name or "YEAR-4" in raw_name or "4TH" in tokens:
            return 4
        if "III" in tokens or "YEAR_3" in raw_name or "YEAR-3" in raw_name or "3RD" in tokens:
            return 3
        if "II" in tokens or "YEAR_2" in raw_name or "YEAR-2" in raw_name or "2ND" in tokens:
            return 2
        if "I" in tokens or "YEAR_1" in raw_name or "YEAR-1" in raw_name or "1ST" in tokens:
            return 1
        return None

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
        """Decode a slot using this calendar's stride."""
        day_idx = slot_idx // cls.PERIODS_PER_DAY
        period = (slot_idx % cls.PERIODS_PER_DAY) + 1
        day = cls.DAYS[min(day_idx, len(cls.DAYS) - 1)]
        return day, period

    @classmethod
    def day_period_to_slot_index(cls, day: str, period: int) -> int:
        """Encode a one-based teaching period."""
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
        coordinates = validate_legacy_solver_time_slots(time_slots, include_sunday=True,
                                                        max_period=cls.PERIODS_PER_DAY)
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
        cancel = kwargs.get("cancel_check")
        end = time.monotonic() + float(self.timeout_seconds)
        if kwargs.get("deadline_monotonic") is not None:
            end = min(end, float(kwargs["deadline_monotonic"]))

        def stopped():
            reason = "CANCELLED" if callable(cancel) and cancel() else "TIMEOUT" if time.monotonic() >= end else None
            if reason:
                return dict(status=reason, entries=[], is_feasible=False, total_entries=0,
                            runtime_seconds=time.perf_counter()-start_time,
                            solver_diagnostics={"dispatch": dict(actual_executed_solver="HYBRID",
                                                               fallback_reason=None, termination_status=reason)})

        if interrupted := stopped():
            return interrupted
        model = cp_model.CpModel()

        room_intervals: Dict[Any, List[cp_model.IntervalVar]] = defaultdict(list)
        sec_intervals: Dict[Any, List[cp_model.IntervalVar]] = defaultdict(list)
        fac_intervals: Dict[str, List[cp_model.IntervalVar]] = defaultdict(list)

        # Track decision structures for solution extraction
        task_meta_list: List[Dict[str, Any]] = []
        p08_domains = P08DomainDiagnostics()
        if time_slots:
            # Isolate classmethod coordinate helpers per solve, including
            # concurrent calls with different calendar widths.
            import copy
            width = max((int(r.get("period") or 0) for r in time_slots
                         if isinstance(r, dict)), default=0)
            if width > 0 and width != self.PERIODS_PER_DAY:
                self = copy.copy(self)
                self.__class__ = type("CalendarHybrid", (type(self),), {
                    "PERIODS_PER_DAY": width, "SLOT_COUNT": width * len(self.DAYS)})
        available_calendar_slots = self._available_calendar_slots(time_slots)
        from app.services.solver_calendar_inputs import SOLVER_DAY_ORDER
        operating = sorted({i // self.PERIODS_PER_DAY for i in available_calendar_slots}) if available_calendar_slots is not None else [self.DAYS.index(d) for d in SOLVER_DAY_ORDER]

        # Room lookup
        room_by_id = {r["id"]: r for r in rooms}
        room_by_code = {str(r.get("code") or r["id"]).upper(): r for r in rooms}

        def _parse_blocked_slot(raw_t: Any) -> Optional[int]:
            if isinstance(raw_t, int) and 0 <= raw_t < self.SLOT_COUNT:
                return raw_t
            if isinstance(raw_t, tuple) and len(raw_t) == 2:
                return self.day_period_to_slot_index(str(raw_t[0]), int(raw_t[1]))
            s_t = str(raw_t or "").strip().upper()
            if "_" in s_t:
                parts = s_t.split("_", 1)
                if parts[1].isdigit():
                    return self.day_period_to_slot_index(parts[0], int(parts[1]))
            return None

        blocked_fac_idx: Set[Tuple[str, int]] = set()
        for f_raw, t_raw in (kwargs.get("blocked_faculty_slots") or ()):
            fk = self._fac_identity_key(f_raw)
            s_idx = _parse_blocked_slot(t_raw)
            if fk and s_idx is not None:
                blocked_fac_idx.add((fk, s_idx))

        blocked_room_idx: Set[Tuple[str, int]] = set()
        for r_raw, t_raw in (kwargs.get("blocked_room_slots") or ()):
            rc = ConstraintRules.canonical_room_code(str(r_raw)) or str(r_raw).strip().upper()
            s_idx = _parse_blocked_slot(t_raw)
            if rc and s_idx is not None:
                blocked_room_idx.add((rc, s_idx))

        combined_groups: List[Dict[str, Any]] = list(kwargs.get("combined_groups") or [])
        combined_peer_keys: Set[Tuple[str, str]] = set()
        for grp in combined_groups:
            sub_c = str(grp.get("subject_code") or "").strip().upper()
            sec_refs = [str(sr).strip().upper() for sr in (grp.get("sections") or grp.get("section_ids") or [])]
            if sub_c and len(sec_refs) >= 2:
                for peer_ref in sec_refs[1:]:
                    combined_peer_keys.add((peer_ref, sub_c))

        # Leadership & Minors global scope detection
        leadership_names = {
            ConstraintRules.normalize_string(n)
            for n in (kwargs.get("leadership_faculty_names") or set())
        } | set(ConstraintRules.LEADERSHIP_FACULTY_NAMES)
        from solver.legacy_compat import is_legacy_subject_aliases_enabled
        _legacy_sub = is_legacy_subject_aliases_enabled()
        has_minors_scope = any(
            (_legacy_sub and str(ss.get("subject_code") or "").upper().startswith("22MH"))
            or ConstraintRules.check_minors_honors_slot_protection("MON", 1, ss.get("subject_code")) is False
            for ss in section_subjects
        )
        has_counselling_scope = any(
            "COUNSELL" in str(ss.get("subject_code") or "").upper()
            or "COUNSEL" in str(ss.get("subject_code") or "").upper()
            or "MENTOR" in str(ss.get("subject_code") or "").upper()
            or str(ss.get("subject_type") or "").upper() in ("COUNSELLING", "COUNSEL", "MENTORING")
            for ss in section_subjects
        )

        # -------------------------------------------------------------------
        # 1. Task Interval Variable Creation
        # -------------------------------------------------------------------
        for sec in sections:
            s_id = sec["id"]
            sec_name = sec.get("name") or str(s_id)
            sec_capacity = sec.get("student_count") or sec.get("strength") or 60
            sec_yr = self._parse_year_level(sec)
            is_4th_year = sec_yr == 4
            is_3rd_year = sec_yr == 3

            sec_subjs = [
                ss for ss in section_subjects
                if (ss.get("section_id") or ss.get("sectionId")) == s_id
            ]

            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                sub_code = str(ss.get("subject_code") or sub_id).upper()
                sub_name = str(ss.get("name") or ss.get("subject_name") or "")
                sub_type = str(ss.get("subject_type") or "L").upper()
                is_self_directed = ConstraintRules.is_self_directed_subject(sub_type, sub_code, sub_name)
                is_lab = ConstraintRules.is_lab_subject(sub_code, sub_type) and not is_self_directed
                is_minors = (
                    "MINOR" in sub_code or "HONOR" in sub_code
                    or sub_code.startswith("22MH") or sub_type in ("MINORS", "HONORS", "M_H")
                )
                is_slel = ConstraintRules.is_sl_subject(sub_code, sub_type, sub_name)
                is_lib = ConstraintRules.is_library_subject(sub_code, sub_type, sub_name)
                is_counselling = (
                    sub_code.startswith("22CN")
                    or any(k in sub_code for k in ("COUNSEL", "MENTOR", "ADVISORY"))
                    or sub_type in ("COUNSEL", "COUNSELLING", "MENTORING")
                )

                raw_continuous = ss.get("continuous_slots")
                if raw_continuous:
                    duration = int(raw_continuous)
                elif is_lab:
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
                if is_lib and (is_3rd_year or is_4th_year):
                    total_needed = 0
                if duration < 1 or duration > 2:
                    raise ValueError(
                        f"Invalid continuous duration for section {s_id}, subject {sub_id}: {duration}; "
                        "the supported maximum is 2 periods"
                    )
                if total_needed == 0:
                    continue
                if total_needed % duration != 0:
                    raise ValueError(
                        f"Total demand {total_needed} for section {s_id}, subject {sub_id} "
                        f"is not divisible by continuous duration {duration}"
                    )
                span_tasks = total_needed // duration
                task_durations = [duration] * span_tasks

                raw_fac_candidates = [
                    ss.get("faculty_name"),
                    ss.get("faculty"),
                    ss.get("facultyName"),
                    ss.get("faculty_id"),
                ]
                fac_name = ""
                for cand in raw_fac_candidates:
                    if cand is not None and str(cand).strip().upper() not in self._PLACEHOLDER_FACULTY:
                        fac_name = str(cand).strip()
                        break
                extra_facs = []
                for key in ("co_faculty", "facultyNames"):
                    for f in (ss.get(key) or []):
                        fs = str(f or "").strip()
                        if fs and fs.upper() not in self._PLACEHOLDER_FACULTY and fs != fac_name:
                            extra_facs.append(fs)
                if not fac_name and not is_self_directed and faculty_subject_map:
                    for fm_name, codes in faculty_subject_map.items():
                        if sub_code in set(codes or []):
                            fac_name = fm_name
                            break
                raw_all_facs = ([fac_name] if fac_name else []) + extra_facs
                fac_keys = []
                seen_fkeys = set()
                for f_item in raw_all_facs:
                    fk = self._fac_identity_key(f_item)
                    if fk and fk not in seen_fkeys:
                        seen_fkeys.add(fk)
                        fac_keys.append(fk)

                is_leadership_fac = any(
                    ConstraintRules.is_leadership_faculty(f_item)
                    or ConstraintRules.normalize_string(f_item) in leadership_names
                    for f_item in raw_all_facs
                )

                # Filter compatible rooms upfront, retaining exclusion causes for P08.
                excluded_non_classroom_types = ConstraintRules.LAB_ROOM_TYPES | {
                    "virtual", "virtual_room", "online", "external", "project_lab",
                }
                if is_self_directed:
                    type_eligible_rooms = [{"id": "VIRTUAL_LIBRARY", "code": "VIRTUAL_LIBRARY", "room_type": "virtual_room", "capacity": 999}]
                elif is_lab:
                    type_eligible_rooms = [
                        r for r in rooms
                        if str(r.get("room_type") or "").strip().lower() in ConstraintRules.LAB_ROOM_TYPES
                    ]
                elif sub_type in ("T", "TUTORIAL") and ConstraintRules.is_programming_tutorial(sub_code):
                    type_eligible_rooms = [
                        r for r in rooms
                        if str(r.get("room_type") or "").strip().lower() not in {"virtual", "virtual_room", "online", "external"}
                    ]
                else:
                    type_eligible_rooms = [
                        r for r in rooms
                        if str(r.get("room_type") or "").strip().lower() not in excluded_non_classroom_types
                    ]
                from backend.solver.repair_resources import physical_venue_allowed
                before_venue_filter = type_eligible_rooms
                if not is_self_directed:
                    type_eligible_rooms = [r for r in type_eligible_rooms
                        if r.get("is_available", True) and physical_venue_allowed(
                            sub_type, r.get("room_type"), r.get("code") or str(r["id"]), sub_code,
                            capacity=r.get("capacity"), enrollment=sec_capacity)]
                compat_rooms = (
                    type_eligible_rooms if is_self_directed else [
                        r for r in type_eligible_rooms
                        if int(r.get("capacity") or 60) >= sec_capacity
                    ]
                )
                if not compat_rooms:
                    kind = "lab" if is_lab else "non-lab"
                    raise ValueError(
                        f"No compatible {kind} room with capacity >= {sec_capacity} "
                        f"for section {s_id}, subject {sub_id}"
                    )

                def _valid_starts_for_dur(t_dur: int) -> List[int]:
                    day_starts = range(self.PERIODS_PER_DAY) if t_dur == 1 else [0, 2, 3, 5, 6]
                    v_days = [d for d in operating if not is_lab or self.DAYS[d] != "SAT"]
                    cand_starts = [
                        d * self.PERIODS_PER_DAY + p
                        for d in v_days for p in day_starts
                        if p + t_dur <= self.PERIODS_PER_DAY
                    ]
                    out_starts = []
                    for st in cand_starts:
                        if available_calendar_slots is not None and not all(
                            (st + off) in available_calendar_slots for off in range(t_dur)
                        ):
                            continue
                        coords = [self.slot_index_to_day_period(st + off) for off in range(t_dur)]
                        # HC-09, HC-10, HC-11, HC-14, HC-15 checks across all spanned periods
                        valid_coord = True
                        for c_day, c_p in coords:
                            if is_minors and not (c_day in ("WED", "THU") and c_p in (7, 8)):
                                valid_coord = False
                                break
                            if not is_minors and has_minors_scope and c_day in ("WED", "THU") and c_p in (7, 8):
                                valid_coord = False
                                break
                            if is_4th_year:
                                if is_slel and c_p not in (1, 2):
                                    valid_coord = False
                                    break
                                if not is_slel and c_p in (1, 2):
                                    valid_coord = False
                                    break
                            elif is_slel and c_p in (1, 2, 3, 4):
                                valid_coord = False
                                break
                            if is_leadership_fac and c_p in (1, 2):
                                valid_coord = False
                                break
                            if is_lib and c_p in (1, 2, 6, 7, 8):
                                valid_coord = False
                                break
                            if is_counselling and not (c_day == "WED" and c_p == 5):
                                valid_coord = False
                                break
                            if has_counselling_scope and not is_counselling and not is_lib and c_day == "WED" and c_p == 5:
                                valid_coord = False
                                break
                            if any((fk, st + off) in blocked_fac_idx for fk in fac_keys for off in range(t_dur)):
                                valid_coord = False
                                break
                        if valid_coord:
                            out_starts.append(st)
                    return out_starts

                valid_global_starts = _valid_starts_for_dur(duration)
                num_tasks = len(task_durations)

                # P08 counts the builder's candidate room/start pairs, not CP-SAT
                # variables or propagation. Preserve the reference grid for
                # sparse availability masks, extending it for extra days/periods.
                reference_days = sorted(set(operating).union(
                    self.DAYS.index(day) for day in SOLVER_DAY_ORDER
                ))
                width = max(self.PERIODS_PER_DAY, HybridCPSATSolver.PERIODS_PER_DAY)
                p08_key = p08_domains.begin_component(
                    s_id, sub_id, sub_type, len(rooms), len(reference_days) * width, num_tasks
                )
                for d in reference_days:
                    for p in range(self.PERIODS_PER_DAY, width):
                        p08_domains.exclude_slot(
                            p08_key, "calendar_slot_unavailable",
                            {"id": self.SLOT_COUNT + d * width + p, "day": self.DAYS[d], "period": p + 1},
                            len(rooms) * num_tasks,
                        )
                valid_start_set = set(valid_global_starts)
                _p08_day_starts = range(self.PERIODS_PER_DAY) if duration == 1 else [0, 2, 3, 5, 6]
                _p08_valid_days = [d for d in operating if not is_lab or self.DAYS[d] != "SAT"]
                for start in range(self.SLOT_COUNT):
                    if start // self.PERIODS_PER_DAY not in reference_days:
                        continue
                    if start in valid_start_set:
                        continue
                    day, period = self.slot_index_to_day_period(start)
                    if start not in (
                        d * self.PERIODS_PER_DAY + p for d in _p08_valid_days for p in _p08_day_starts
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
                    [r for r in before_venue_filter if r not in compat_rooms
                     and r.get("is_available", True) and r.get("capacity") is not None
                     and int(r["capacity"]) < sec_capacity]
                )
                # The shared venue predicate already checked capacity.
                # Attribute each excluded room once without changing eligibility.
                type_removed = [r for r in type_removed if r not in capacity_removed]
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

                for task_idx, t_dur in enumerate(task_durations):
                    task_starts = valid_global_starts if t_dur == duration else _valid_starts_for_dur(t_dur)
                    task_prefix = f"tsk_{s_id}_{sub_id}_{task_idx}"

                    start_var = model.new_int_var(0, self.SLOT_COUNT - t_dur, f"{task_prefix}_start")
                    end_var = model.new_int_var(t_dur, self.SLOT_COUNT, f"{task_prefix}_end")
                    model.add(end_var == start_var + t_dur)

                    # Allowed assignment domain for start periods
                    model.add_allowed_assignments([start_var], [[s] for s in task_starts])

                    # Cohort interval (Section Exclusivity HC-03)
                    sec_interval = model.new_interval_var(
                        start_var, t_dur, end_var, f"{task_prefix}_sec_interval"
                    )
                    sec_intervals[s_id].append(sec_interval)

                    is_combined_peer = (
                        (str(s_id).strip().upper(), sub_code) in combined_peer_keys
                        or (sec_name.strip().upper(), sub_code) in combined_peer_keys
                    )

                    # Faculty intervals (Faculty Exclusivity HC-02; skip self-directed and combined peers)
                    if not is_self_directed and not is_combined_peer:
                        for fk in fac_keys:
                            fac_interval = model.new_interval_var(
                                start_var, t_dur, end_var, f"{task_prefix}_fac_{fk}"
                            )
                            fac_intervals[fk].append(fac_interval)

                    # Room allocation via Optional Intervals (Room Exclusivity HC-01; virtual & combined peers exempt)
                    room_presence_vars: List[cp_model.IntVar] = []
                    room_var_map: Dict[Any, cp_model.IntVar] = {}

                    if not is_self_directed:
                        for r in compat_rooms:
                            r_id = r["id"]
                            is_in_room = model.new_bool_var(f"{task_prefix}_in_rm_{r_id}")
                            room_presence_vars.append(is_in_room)
                            room_var_map[r_id] = is_in_room

                            if not is_combined_peer:
                                interval = model.new_optional_interval_var(
                                    start_var, t_dur, end_var, is_in_room, f"{task_prefix}_interval_rm_{r_id}"
                                )
                                room_intervals[r_id].append(interval)

                        # Exactly one room must be selected for this task
                        if room_presence_vars:
                            model.add_exactly_one(room_presence_vars)

                    task_meta_list.append({
                        "task_prefix": task_prefix,
                        "section_id": s_id,
                        "section_name": sec_name,
                        "section_year": sec_yr,
                        "section_capacity": sec_capacity,
                        "subject_id": sub_id,
                        "raw_subject_id": ss.get("_raw_subject_id"),
                        "subject_record_id": ss.get("subject_record_id"),
                        "subject_code": sub_code,
                        "subject_type": sub_type,
                        "gpu_required": bool(ss.get("gpu_required")),
                        "faculty": fac_name,
                        "all_faculty": raw_all_facs,
                        "duration": t_dur,
                        "start_var": start_var,
                        "end_var": end_var,
                        "valid_starts": set(task_starts),
                        "is_self_directed": is_self_directed,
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
        # 2.5 HC-13 Combined Cohort Sync & Blocked Room Slots
        # -------------------------------------------------------------------
        if blocked_room_idx:
            for tsk in task_meta_list:
                if tsk.get("is_self_directed"):
                    continue
                s_var = tsk["start_var"]
                t_dur = tsk["duration"]
                for r_id, b_var in tsk["room_var_map"].items():
                    rm = room_by_id.get(r_id, {})
                    rc = ConstraintRules.canonical_room_code(str(rm.get("code") or rm.get("id") or r_id))
                    for st in tsk["valid_starts"]:
                        if any((rc, st + off) in blocked_room_idx for off in range(t_dur)):
                            model.add(s_var != st).only_enforce_if(b_var)

        if combined_groups:
            tasks_by_sec_sub_code: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
            for tsk in task_meta_list:
                tasks_by_sec_sub_code[(str(tsk["section_id"]).strip().upper(), str(tsk["subject_code"]).strip().upper())].append(tsk)
                tasks_by_sec_sub_code[(str(tsk["section_name"]).strip().upper(), str(tsk["subject_code"]).strip().upper())].append(tsk)
            for grp in combined_groups:
                sub_c = str(grp.get("subject_code") or "").strip().upper()
                sec_refs = [str(sr).strip().upper() for sr in (grp.get("sections") or grp.get("section_ids") or [])]
                if not sub_c or len(sec_refs) < 2:
                    continue
                anchor_tasks = tasks_by_sec_sub_code.get((sec_refs[0], sub_c), [])
                for other_sec in sec_refs[1:]:
                    peer_tasks = tasks_by_sec_sub_code.get((other_sec, sub_c), [])
                    for idx_t in range(min(len(anchor_tasks), len(peer_tasks))):
                        model.add(anchor_tasks[idx_t]["start_var"] == peer_tasks[idx_t]["start_var"])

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

        # HC-12: Year-level daily section teaching caps (Yr 2 <= 6, Yr 3 <= 8, Yr 4 <= 7)
        hc12_daily_caps = {2: 6, 3: 8, 4: 7}
        tasks_by_sec_year: Dict[Any, Tuple[int, List[Dict[str, Any]]]] = {}
        for tsk in task_meta_list:
            yr = tsk.get("section_year")
            if yr in hc12_daily_caps:
                sid = tsk["section_id"]
                if sid not in tasks_by_sec_year:
                    tasks_by_sec_year[sid] = (yr, [])
                tasks_by_sec_year[sid][1].append(tsk)
        for sid, (yr, sec_tasks) in tasks_by_sec_year.items():
            cap = hc12_daily_caps[yr]
            total_sec_hours = sum(t["duration"] for t in sec_tasks)
            if total_sec_hours <= cap:
                continue
            day_terms: Dict[int, List[Any]] = defaultdict(list)
            for tsk in sec_tasks:
                d_var = model.new_int_var(0, len(self.DAYS) - 1, f"{tsk['task_prefix']}_hc12_day")
                model.add_division_equality(d_var, tsk["start_var"], self.PERIODS_PER_DAY)
                for d_idx in range(len(self.DAYS)):
                    on_day = model.new_bool_var(f"{tsk['task_prefix']}_d{d_idx}")
                    model.add(d_var == d_idx).only_enforce_if(on_day)
                    model.add(d_var != d_idx).only_enforce_if(on_day.negated())
                    day_terms[d_idx].append(on_day * tsk["duration"])
            for d_idx, terms in day_terms.items():
                if terms:
                    model.add(sum(terms) <= cap)

        # -------------------------------------------------------------------
        # 4. Multi-Objective Function Terms (SC-05, SC-06, SC-09, SC-12, Spatial)
        # -------------------------------------------------------------------
        obj_terms = []
        spatial_matrix = get_campus_spatial_matrix()

        for tsk in task_meta_list:
            s_var = tsk["start_var"]
            sub_type = tsk["subject_type"]
            is_lab = sub_type in ("P", "LAB")

            # SC-09 / SC-12: Penalize Period 8 for theory/tutorials via mod-8 indicator
            if not is_lab and not tsk.get("is_self_directed"):
                period_var = model.new_int_var(0, self.PERIODS_PER_DAY - 1, f"{tsk['task_prefix']}_p_mod")
                model.add_modulo_equality(period_var, s_var, self.PERIODS_PER_DAY)
                is_p8 = model.new_bool_var(f"{tsk['task_prefix']}_is_p8")
                model.add(period_var == self.PERIODS_PER_DAY - 1).only_enforce_if(is_p8)
                model.add(period_var != self.PERIODS_PER_DAY - 1).only_enforce_if(is_p8.negated())
                obj_terms.append(is_p8 * 15)

                # SC-09: Diurnal theory preference (prefer P3-P5 -> period_var in {2,3,4})
                if sub_type in ("L", "LECTURE", "THEORY"):
                    is_prime = model.new_bool_var(f"{tsk['task_prefix']}_is_prime")
                    model.add_allowed_assignments([period_var], [(2,), (3,), (4,)]).only_enforce_if(is_prime)
                    model.add_forbidden_assignments([period_var], [(2,), (3,), (4,)]).only_enforce_if(is_prime.negated())
                    obj_terms.append(is_prime.negated() * 10)

            # SC-05 Room waste + SC-06 GPU preference + Spatial block penalty
            if not tsk.get("is_self_directed"):
                sec_cap_raw = tsk.get("section_capacity")
                sec_cap = int(sec_cap_raw) if sec_cap_raw is not None else 0
                for r_id, b_var in tsk["room_var_map"].items():
                    rm = room_by_id.get(r_id, {})
                    r_cap_raw = rm.get("capacity")
                    r_cap = int(r_cap_raw) if r_cap_raw is not None else 0
                    waste = max(0, r_cap - sec_cap) if (r_cap > 0 and sec_cap > 0) else 0
                    if waste > 0:
                        obj_terms.append(b_var * min(20, waste // 5))
                    rc = str(rm.get("code") or rm.get("id") or "")
                    if tsk.get("gpu_required"):
                        is_gpu_rm = (
                            rm.get("gpu_capable") is True
                            or str(rm.get("room_type") or "").strip().lower() == "gpu_lab"
                        )
                        if not is_gpu_rm:
                            obj_terms.append(b_var * 35)
                    if spatial_matrix is not None:
                        is_specialized_rm = (
                            rm.get("gpu_capable") is True
                            or str(rm.get("room_type") or "").strip().lower() in ("gpu_lab", "computer_lab")
                        )
                        block_pen = 5 if is_specialized_rm and not is_lab else 0
                        if block_pen:
                            obj_terms.append(b_var * block_pen)

        if obj_terms:
            model.minimize(sum(obj_terms))

        # -------------------------------------------------------------------
        # 4.5. Warm-Start Variable Hints (ML4CO Â§3.1 + CAP-OPT-12 canonicalization)
        # -------------------------------------------------------------------
        if warm_start_hints:
            applied_hints = 0
            tasks_by_sec_sub = defaultdict(list)
            for tsk in task_meta_list:
                sec_keys = {
                    str(tsk["section_id"]).strip().upper(),
                    str(tsk["section_name"]).strip().upper(),
                }
                sub_keys = {
                    str(tsk["subject_id"]).strip().upper(),
                    str(tsk["subject_code"]).strip().upper(),
                }
                if tsk.get("raw_subject_id") is not None:
                    sub_keys.add(str(tsk["raw_subject_id"]).strip().upper())
                if tsk.get("subject_record_id") is not None:
                    sub_keys.add(str(tsk["subject_record_id"]).strip().upper())
                for sk in sec_keys:
                    for subk in sub_keys:
                        if sk and subk:
                            tasks_by_sec_sub[(sk, subk)].append(tsk)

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

                if slot_idx is not None and slot_idx in target_tsk.get("valid_starts", set()):
                    model.add_hint(target_tsk["start_var"], slot_idx)
                    applied_hints += 1

                hint_room = str(h.get("room_id") or h.get("room") or h.get("room_code") or "").strip().upper()
                if hint_room and target_tsk["room_var_map"]:
                    matched_rid = next(
                        (
                            r_id for r_id in target_tsk["room_var_map"]
                            if hint_room in (str(r_id).upper(), str(room_by_id.get(r_id, {}).get("code") or r_id).upper())
                        ),
                        None,
                    )
                    if matched_rid is not None:
                        for r_id, b_var in target_tsk["room_var_map"].items():
                            model.add_hint(b_var, 1 if r_id == matched_rid else 0)

            logger.info("HybridCPSATSolver: Applied %d warm-start hints to CpModel", applied_hints)

        # -------------------------------------------------------------------
        # 5. Calibrated Solver Parameters (Upgrade 4)
        # -------------------------------------------------------------------
        solver = cp_model.CpSolver()
        params = solver.parameters
        params.max_time_in_seconds = max(0.0, float(self.timeout_seconds) - (time.perf_counter() - start_time))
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

        if interrupted := stopped():
            return interrupted
        params.max_time_in_seconds = min(params.max_time_in_seconds, max(0.0, end-time.monotonic()))
        status = solver.solve(model)
        if interrupted := stopped():
            return interrupted
        runtime = round(max(0.0, time.perf_counter() - start_time), 3)
        status_name = solver.status_name(status)
        is_feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

        entries = []
        if is_feasible:
            for tsk in task_meta_list:
                start_val = solver.value(tsk["start_var"])
                duration = tsk["duration"]

                # Find selected room
                if tsk.get("is_self_directed"):
                    assigned_room_id = "VIRTUAL_LIBRARY"
                    assigned_room_code = "VIRTUAL_LIBRARY"
                else:
                    assigned_room_id = None
                    assigned_room_code = None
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
                        "subject_code": tsk["subject_code"],
                        "subject_type": tsk["subject_type"],
                        "room_type": room_by_id.get(assigned_room_id, {}).get("room_type") or (
                            "virtual_room" if assigned_room_id == "VIRTUAL_LIBRARY" else None),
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
                        "student_count": tsk.get("section_capacity"),
                        "room_capacity": room_by_id.get(assigned_room_id, {}).get("capacity"),
                    })

        demand_report = None
        try:
            from backend.solver.demand_ledger import CurriculumDemandLedger
        except ImportError:
            from solver.demand_ledger import CurriculumDemandLedger
        raw_inst_id = kwargs.get("institution_id")
        if raw_inst_id is not None:
            try:
                ledger = CurriculumDemandLedger.build_from_section_subjects(
                    sections=sections,
                    section_subjects=section_subjects,
                    institution_id=int(raw_inst_id),
                    inject_institutional_slots=bool(kwargs.get("inject_institutional_slots", False)),
                )
                demand_report = ledger.reconcile_solution(entries)
            except Exception:
                logger.exception("HybridCPSATSolver: failed to construct P08 demand evidence")
        else:
            logger.warning("HybridCPSATSolver: skipping P08 demand evidence because institution_id was not supplied")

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
