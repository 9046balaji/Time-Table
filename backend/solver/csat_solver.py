import logging
import math
import re
import time
import os
import json
import hashlib
import platform
import heapq
from functools import lru_cache
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Set, FrozenSet, Literal, Union
try:
    from app.core.calendar_limits import MAX_CALENDAR_PERIODS
except ImportError:
    from backend.app.core.calendar_limits import MAX_CALENDAR_PERIODS

logger = logging.getLogger(__name__)


def _certify_cp_status(status: str, objective: Optional[float], bound: Optional[float]) -> Tuple[str, str]:
    """CP-SAT can return OPTIMAL when the requested relative tolerance is met."""
    if status != "OPTIMAL":
        return status, "FEASIBLE_INCUMBENT" if status == "FEASIBLE" else "NONE"
    if objective is None or bound is None or not (math.isfinite(objective) and math.isfinite(bound)):
        return "FEASIBLE", "FEASIBLE_INCUMBENT"
    if objective != bound:
        return "FEASIBLE", "WITHIN_GAP_TOLERANCE"
    return "OPTIMAL", "GLOBAL_OPTIMAL"


def _canonical_snapshot_value(value: Any) -> Any:
    """Convert solver inputs to deterministic JSON-compatible values."""
    if isinstance(value, dict):
        return {
            str(key): _canonical_snapshot_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (set, frozenset)):
        normalized = [_canonical_snapshot_value(item) for item in value]
        return sorted(normalized, key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":"), default=str))
    if isinstance(value, (list, tuple)):
        return [_canonical_snapshot_value(item) for item in value]
    if isinstance(value, Path):
        return value.as_posix()
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return _canonical_snapshot_value(value.model_dump(mode="json"))
    if hasattr(value, "isoformat") and callable(value.isoformat):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _write_hierarchical_solver_input_snapshot(snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Optionally write an exclusive, hashed solver-input artifact.

    This test/audit hook is disabled unless an explicit path and a synthetic
    fixture classification are set. Requiring both avoids accidentally
    snapshotting production solver inputs (which may contain personal data).
    Snapshot serialization failures are logged without changing solving.
    """
    destination = os.environ.get("TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH")
    if not destination:
        return None
    classification = os.environ.get("TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION", "").strip()
    scenario_id = os.environ.get("TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID", "").strip()
    if classification != "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL" or not scenario_id.startswith("synthetic-acse-"):
        return {
            "status": "rejected",
            "path": destination,
            "reason": "explicit synthetic test classification and scenario ID are required",
        }
    try:
        path = Path(destination)
        payload = _canonical_snapshot_value(snapshot)
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        payload_sha256 = hashlib.sha256(payload_bytes).hexdigest().upper()
        envelope = {
            "schema_version": 1,
            "capture_point": "hierarchical_solver_after_stage_partition_before_stage_1",
            "canonicalization": "sorted-json-keys_compact-utf8",
            "data_classification": classification,
            "scenario_id": scenario_id,
            "source_revision": os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION"),
            "snapshot_sha256": payload_sha256,
            "payload": payload,
        }
        encoded = (json.dumps(envelope, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation preserves each captured run as an immutable artifact.
        with path.open("xb") as stream:
            stream.write(encoded)
        return {
            "status": "written",
            "path": str(path),
            "snapshot_sha256": payload_sha256,
            "file_sha256": hashlib.sha256(encoded).hexdigest().upper(),
            "bytes": len(encoded),
            "data_classification": classification,
            "scenario_id": scenario_id,
        }
    except Exception as exc:
        logger.warning("[Hierarchical Solver] Optional input snapshot capture failed (%s)", type(exc).__name__, exc_info=True)
        return {
            "status": "failed",
            "path": destination,
            "error_type": type(exc).__name__,
        }
from collections import defaultdict
from dataclasses import dataclass
from pydantic import BaseModel, Field
from ortools.sat.python import cp_model


def _recovery_groups(ranked, mode):
    """Expand only after a failed solve, preserving ranked donor order."""
    for width in ((2, 4, 8) if mode == "two_stage" else (2,)):
        yield [idx for _, _, idx in ranked[:width]]
        if width >= len(ranked):
            break


def _provisional_batches(stages, subjects, max_sections=4):
    """Jointly solve bounded groups sharing staff before locking their slots."""
    demand = defaultdict(int)
    blocks = defaultdict(int)
    staff = defaultdict(set)
    for item in subjects:
        sid = str(item.get("section_id"))
        for name in [item.get("faculty_name"), *(item.get("co_faculty") or [])]:
            if name:
                staff[sid].add(str(name).strip().casefold())
        periods = int(item.get("total_slots_needed") or item.get("slots_needed") or 0)
        demand[sid] += periods
        if int(item.get("continuous_slots") or 1) > 1:
            blocks[sid] += periods

    def section_key(row):
        return str(row["id"] if row.get("id") is not None else row.get("name"))

    def priority(stage):
        ids = sorted(section_key(row) for row in stage)
        return (-max(demand[s] for s in ids), -sum(blocks[s] for s in ids), ids)

    def teachers(stage):
        return set().union(*(staff[section_key(s)] for s in stage))

    remaining = sorted(stages, key=priority)
    groups = []
    while remaining:
        group = list(remaining.pop(0))
        while len(group) < max_sections:
            assigned = teachers(group)
            viable = [(len(assigned & teachers(other)), -i) for i, other in enumerate(remaining)
                      if len(group) + len(other) <= max_sections]
            score, index = max(viable, default=(0, 0))
            if not score:
                break
            group.extend(remaining.pop(-index))
        groups.append(group)
    # Keep the final donor neighborhoods movable together instead of fixing
    # two more batches and having to reopen them on a failed last stage.
    if len(groups) >= 3 and sum(map(len, groups[-3:])) <= 3 * max_sections:
        groups[-3:] = [[section for group in groups[-3:] for section in group]]
    return groups


def _add_hierarchical_faculty_morning_windows(
    model: Any,
    vars_by_fac_canon_day_period: Dict[Tuple[str, str, int], List[Any]],
    norm_blocked_facs: Set[Tuple[str, str]],
    faculty_days: Set[Tuple[str, str]],
    obj_terms: Optional[List[Any]] = None,
    max_consecutive_by_faculty: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Add morning-window limits, counting earlier-stage faculty occupancy.

    Strictly enforces the legacy <=3 cap whenever a faculty has no explicit
    approved override / configured continuous practical span > 3.
    """
    inherited_conflicts: List[Dict[str, Any]] = []
    for faculty, day in sorted(faculty_days):
        cap = max(3, int((max_consecutive_by_faculty or {}).get(faculty, 3)))
        for window in ((1, 2, 3, 4), (2, 3, 4, 5)):
            period_vars: List[Any] = []
            prior_periods: List[int] = []
            for period in window:
                period_vars.extend(vars_by_fac_canon_day_period.get((faculty, day, period), []))
                if (faculty, f"{day}_{period}") in norm_blocked_facs:
                    prior_periods.append(period)

            if len(prior_periods) > cap:
                inherited_conflicts.append({
                    "rule_id": "F11_CONSECUTIVE_MORNING_PERIODS",
                    "faculty": faculty,
                    "day": day,
                    "window_periods": list(window),
                    "prior_committed_periods": prior_periods,
                    "prior_committed_count": len(prior_periods),
                    "max_allowed": cap,
                })
            if period_vars:
                bound = max(0, cap - len(prior_periods))
                if obj_terms is not None:
                    slack = model.new_int_var(0, len(period_vars), f"morn_slack_{faculty}_{day}_{window[0]}")
                    model.add(sum(period_vars) <= bound + slack)
                    # Outweigh compactness/first-hour weights (max 5000) so earlier stages
                    # do not violate F11 [1,2,3,4]/[2,3,4,5] and poison downstream stages.
                    obj_terms.append(slack * 50000)
                else:
                    model.add(sum(period_vars) <= bound)
    return inherited_conflicts


def _configured_minors_honors_capacity(topology: Any, policy: Optional[Dict[str, Any]]) -> int:
    """Count policy-eligible, usable weekly coordinates on one section calendar."""
    policy = policy or {}
    raw_days = policy.get("days", ("WED", "THU"))
    raw_periods = policy.get("periods", (7, 8))
    if not isinstance(raw_days, (list, tuple, set)) or not isinstance(raw_periods, (list, tuple, set)):
        return 0
    day_aliases = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
    }
    allowed_days = {
        day_aliases.get(str(day).strip().upper(), str(day).strip().upper()[:3])
        for day in raw_days
    }
    allowed_periods: Set[int] = set()
    for raw_period in raw_periods:
        if isinstance(raw_period, bool):
            continue
        try:
            period = int(raw_period)
        except (TypeError, ValueError):
            continue
        if period > 0 and str(raw_period).strip() in {str(period), f"{period}.0"}:
            allowed_periods.add(period)
    return sum(
        1
        for day in allowed_days
        for period in (getattr(topology, "usable_periods_by_day", {}).get(day, set()))
        if period in allowed_periods
    )


def _normalize_minors_honors_policy(policy: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Adapt the approved MINORS policy record to the solver's compact shape.

    The policy compiler stores the approved window under ``parameters`` and
    calls the day field ``weekdays``. Solver internals use ``days``. Accept
    both shapes so direct callers can pass the compiled record without
    silently falling back to the legacy HC-09 default.
    """
    if not isinstance(policy, dict):
        return None
    parameters = policy.get("parameters")
    source = parameters if isinstance(parameters, dict) else policy
    days = source.get("weekdays", source.get("days"))
    periods = source.get("periods")
    applicable = source.get("applicable", True)
    scope_mode = str(source.get("scope_mode", "global")).strip().lower()
    supported_days = {
        "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN",
        "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY",
    }
    if (
        type(applicable) is not bool
        or scope_mode not in {"global", "section_enrollment"}
        or not isinstance(days, list)
        or not days
        or any(not isinstance(day, str) or day.strip().upper() not in supported_days for day in days)
        or not isinstance(periods, list)
        or not periods
        or any(type(period) is not int or not 1 <= period <= MAX_CALENDAR_PERIODS for period in periods)
        or len({str(day).strip().upper()[:3] for day in days}) != len(days)
        or len(set(periods)) != len(periods)
    ):
        return None
    normalized_days = sorted({str(day).strip().upper()[:3] for day in days})
    return {
        "applicable": applicable,
        "scope_mode": scope_mode,
        "days": normalized_days,
        "periods": sorted(periods),
    }


def _cross_shift_overlap_pairs(time_slots: List[Dict[str, Any]]) -> Set[Tuple[Any, Any]]:
    """Find wall-clock-overlapping slot IDs from different shifts in O(n log n + k)."""
    aliases = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
    }

    def _minutes(slot: Dict[str, Any], key: str, clock_key: str) -> Optional[int]:
        raw = slot.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
        raw = slot.get(clock_key)
        if raw is not None and hasattr(raw, "hour") and hasattr(raw, "minute"):
            return int(raw.hour) * 60 + int(raw.minute)
        if isinstance(raw, str):
            parts = raw.strip().split(":")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                return int(parts[0]) * 60 + int(parts[1])
        return None

    slots_by_day: Dict[str, List[Tuple[int, int, str, Dict[str, Any]]]] = defaultdict(list)
    for slot in time_slots or []:
        raw_day = str(slot.get("day") or "").strip().upper()
        day = aliases.get(raw_day, raw_day[:3])
        start = _minutes(slot, "start_minutes", "start_time")
        end = _minutes(slot, "end_minutes", "end_time")
        if start is None or end is None or end <= start:
            continue
        shift = str(slot.get("shift_id") or "REGULAR").strip().upper()
        slots_by_day[day].append((start, end, shift, slot))

    overlap_pairs: Set[Tuple[Any, Any]] = set()
    for day_slots in slots_by_day.values():
        active_by_shift: Dict[str, Dict[int, Dict[str, Any]]] = defaultdict(dict)
        expiry_heap: List[Tuple[int, int, str]] = []
        serial = 0
        for right_start, right_end, right_shift, right in sorted(day_slots, key=lambda row: (row[0], row[1])):
            while expiry_heap and expiry_heap[0][0] <= right_start:
                _expired_end, expired_serial, expired_shift = heapq.heappop(expiry_heap)
                active_by_shift[expired_shift].pop(expired_serial, None)
                if not active_by_shift[expired_shift]:
                    del active_by_shift[expired_shift]

            # Skip the current shift before enumerating any active slot rows.
            # Dense overlap within one shift therefore stays O(n log n), while
            # cross-shift enumeration is proportional to emitted overlap pairs.
            for active_shift, active_slots in active_by_shift.items():
                if active_shift == right_shift:
                    continue
                for left in active_slots.values():
                    overlap_pairs.add((left.get("id"), right.get("id")))

            serial += 1
            active_by_shift[right_shift][serial] = right
            heapq.heappush(expiry_heap, (right_end, serial, right_shift))
    return overlap_pairs


def _hierarchical_entry_period(entry: Dict[str, Any]) -> Tuple[str, int]:
    """Return the occupied period represented by one emitted solver row.

    CP-SAT emits one timetable row for each active section/subject/room/slot
    variable. ``span_periods`` describes the repeated component's session size;
    expanding every row by that value double-counts overlapping lab rows.
    """
    day = str(entry.get("day") or "").strip().upper()
    try:
        period = int(entry.get("period"))
    except (TypeError, ValueError):
        period = 1
    return day, period

try:
    from backend.solver.diagnostics import (
        P08DomainDiagnostics, aggregate_stage_solver_diagnostics, build_status_demotion_reasons,
        demand_component_diagnostics, solver_status_diagnostics,
    )
except ImportError:
    from solver.diagnostics import (
        P08DomainDiagnostics, aggregate_stage_solver_diagnostics, build_status_demotion_reasons,
        demand_component_diagnostics, solver_status_diagnostics,
    )

try:
    from backend.solver.custom_rules import (
        AvoidSlot, BanDay, BanFacultySlot, BanSlot, FacultyAllowedSections,
        MaxDailyPeriods, MinimumRoomCapacity, PinSlot, PreferDay, PreferRoomCode,
        PreferSlot, RequireBuilding, RequireRoomCode, RequireRoomType, TimeWindow,
        max_daily_group_key, normalize_building_token, normalize_room_token,
        normalize_section_token, rule_matches_target,
    )
    from backend.solver.constraints import ConstraintRules
    from backend.solver.campus_spatial_matrix import CampusSpatialMatrix
    from backend.solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from backend.solver.combined_cohorts import get_official_combined_groups, get_section_anchor_room
    from backend.solver.conflict_explainer import SolverConflictExplainer
    from backend.solver.reified_relaxation import ReifiedRelaxationManager
except ImportError:
    from solver.custom_rules import (
        AvoidSlot, BanDay, BanFacultySlot, BanSlot, FacultyAllowedSections,
        MaxDailyPeriods, MinimumRoomCapacity, PinSlot, PreferDay, PreferRoomCode,
        PreferSlot, RequireBuilding, RequireRoomCode, RequireRoomType, TimeWindow,
        max_daily_group_key, normalize_building_token, normalize_room_token,
        normalize_section_token, rule_matches_target,
    )
    from solver.constraints import ConstraintRules
    from solver.campus_spatial_matrix import CampusSpatialMatrix
    from solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from solver.combined_cohorts import get_official_combined_groups, get_section_anchor_room
    try:
        from solver.conflict_explainer import SolverConflictExplainer
        from solver.reified_relaxation import ReifiedRelaxationManager
    except ImportError:
        SolverConflictExplainer = None
        ReifiedRelaxationManager = None




class SolverConfig(BaseModel):
    algorithm: str = "CP-SAT"
    scope: str = "ALL"
    # Optional institution calendar scope for the generic solve endpoint.
    # The wizard already carries this scope through its selected sections.
    academic_year_id: Optional[int] = Field(default=None, gt=0)
    shift_code: Optional[str] = Field(default=None, min_length=1, max_length=20)
    timeout_seconds: Union[int, float] = 120
    population_size: int = 200
    generations: int = 1000
    hard_penalty_weight: int = 10000
    linearization_level: int = 1
    use_hierarchical: bool = True
    # Total number of sections in the overall run â€” used by per-stage configs to
    # tune num_search_workers and log_search_progress without CPU thrash between stages.
    total_sections: int = 0
    # Optional execution controls used by reproducibility/benchmark harnesses.
    # None preserves the solver's existing automatic defaults.
    random_seed: Optional[int] = None
    num_search_workers: Optional[int] = None
    # Hierarchical child stages contain only a subset of the selected
    # curriculum. Preserve the parent solve's Minors/Honors scope so a stage
    # without its own MINORS component still respects the global HC-09 window.
    global_minors_honors_scope: bool = False
    # Keep the historical/global semantics unless a caller explicitly opts in
    # to section-enrollment scope for a class-coverage draft.
    minors_honors_scope_mode: Literal["global", "section_enrollment"] = "global"
    # A class-coverage draft seeks a feasible complete assignment, not a
    # room/pedagogical preference optimum. Defaults preserve the normal solve.
    class_coverage_only: bool = False
    # None retains the historical automatic full-department injection rule.
    # Callers validating exact source demand can explicitly disable it.
    inject_institutional_slots: Optional[bool] = None
    # Provisional class coverage measures exact candidate source demand without
    # academic normalization overrides (e.g. 1-period library quotas or 12-period SL/EL).
    provisional_class_coverage: bool = False
    objective_weights: Dict[str, int] = Field(default_factory=dict)
    use_beam_search: bool = False
    beam_width: int = 2
    allow_dynamic_calendar: bool = False
    stop_after_first_solution: bool = False
    # Relative optimality gap tolerance passed to CP-SAT (0.05 = within 5% of dual bound).
    # Set to 0.0 when proven mathematical optimality is required.
    relative_gap_limit: float = 0.05
    # When False, suppresses automatic Laya/rule-based and DSatur warm-start hint injection
    # so true zero-hint baselines and deterministic ablations are uncontaminated.
    auto_warm_start: bool = True
    # Hash of API-loaded source context that influences this solve but is not
    # itself a CP-SAT variable, such as an incremental target-version baseline.
    # It is included through solver_config in the solver input certificate.
    external_input_context_sha256: Optional[str] = None
    # Opt-in interval propagation mode ("interval_v2") adds NewOptionalFixedSizeIntervalVar
    # + AddNoOverlap per (room, day) alongside the baseline flat Boolean matrix.
    # "two_stage" runs global Time+Faculty CP-SAT followed by Exact Room-Type Coloring CP-SAT.
    solver_mode: Literal["boolean", "interval_v2", "two_stage"] = "boolean"


def _should_inject_institutional_slots(
    config: SolverConfig,
    section_count: int,
    *,
    allow_dynamic_calendar: Optional[bool] = None,
) -> bool:
    override = getattr(config, "inject_institutional_slots", None)
    if override is not None:
        return bool(override)
    is_dynamic = (
        bool(allow_dynamic_calendar)
        if allow_dynamic_calendar is not None
        else bool(getattr(config, "allow_dynamic_calendar", False))
    )
    if is_dynamic:
        return False
    return section_count >= 30


class LiveSolutionCallback(cp_model.CpSolverSolutionCallback):
    """Callback to stream intermediate CP-SAT solutions to live listeners."""

    def __init__(
        self,
        progress_callback: Optional[Any] = None,
        max_search_time: Optional[float] = None,
        min_search_time: float = 1.0,
        demand_slack_vars: Optional[List[Any]] = None,
        cancel_check: Optional[Any] = None,
        deadline_monotonic: Optional[float] = None,
    ):
        super().__init__()
        self._progress_callback = progress_callback
        self._max_search_time = max_search_time
        self._min_search_time = min_search_time
        self._demand_slack_vars = list(demand_slack_vars or [])
        self._cancel_check = cancel_check
        self._deadline_monotonic = deadline_monotonic
        self._cancelled = False
        self._solution_count = 0
        self._start_time = time.perf_counter()
        self._last_obj_val: Optional[float] = None
        self._plateau_count = 0

    def on_solution_callback(self) -> None:
        if callable(self._cancel_check):
            try:
                if self._cancel_check():
                    self._cancelled = True
                    self.StopSearch()
                    return
            except Exception:
                pass
        if self._deadline_monotonic is not None and time.monotonic() >= float(self._deadline_monotonic):
            self.StopSearch()
            return
        self._solution_count += 1
        elapsed = round(max(0.0, time.perf_counter() - self._start_time), 2)
        def callback_number(*names: str) -> Optional[float]:
            for name in names:
                try:
                    value = getattr(self, name, None)
                    value = value() if callable(value) else value
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        numeric = float(value)
                        if math.isfinite(numeric):
                            return numeric
                except Exception:
                    continue
            return None

        obj_val = callback_number("objective_value", "ObjectiveValue")
        best_bound = callback_number("best_objective_bound", "BestObjectiveBound")
        relative_gap = None
        if obj_val is not None and best_bound is not None:
            relative_gap = abs(obj_val - best_bound) / max(abs(obj_val), abs(best_bound), 1.0)

        demand_complete = True
        if self._demand_slack_vars:
            try:
                demand_complete = all(self.value(v) == 0 for v in self._demand_slack_vars)
            except Exception:
                demand_complete = obj_val is not None and obj_val < 500

        logger.info(
            "[CP-SAT Solver] Intermediate solution #%d found (cost=%s) in %.2fs",
            self._solution_count, f"{obj_val:.1f}" if obj_val is not None else "not reported", elapsed
        )

        if self._progress_callback:
            progress = {
                "type": "progress",
                "generation": self._solution_count * 20,
                "runtime_seconds": elapsed,
                "message": f"Intermediate CP-SAT solution #{self._solution_count} found."
            }
            if obj_val is not None:
                progress["objective_value"] = obj_val
                progress["fitness"] = -int(obj_val)
            if best_bound is not None:
                progress["best_objective_bound"] = best_bound
            if relative_gap is not None:
                progress["relative_gap"] = relative_gap
            self._progress_callback(progress)

        # Early-exit conditions for multi-section / hierarchical stages:
        # Once at least 1 feasible complete-demand solution is found:
        if self._max_search_time is not None and self._solution_count >= 1 and elapsed >= self._max_search_time and demand_complete:
            logger.info(
                "[CP-SAT Solver] Early-stopping search at %.2fs (solution #%d, cost=%.1f) - reached stage search cap on complete schedule",
                elapsed, self._solution_count, obj_val if obj_val is not None else float("nan")
            )
            self.StopSearch()
            return

        # Stop if soft objective gain has plateaued (<0.5% relative improvement) after min_search_time
        if self._solution_count >= 5 and elapsed >= self._min_search_time and demand_complete:
            if self._last_obj_val is not None:
                if obj_val is None:
                    return
                denom = max(1.0, abs(self._last_obj_val))
                rel_gain = (self._last_obj_val - obj_val) / denom
                if 0 <= rel_gain < 0.005:
                    self._plateau_count += 1
                    if self._plateau_count >= 3:
                        logger.info(
                            "[CP-SAT Solver] Plateau detected (<0.5%% gain, complete schedule cost=%.1f). Early-stopping search at %.2fs (solution #%d)",
                            obj_val, elapsed, self._solution_count
                        )
                        self.StopSearch()
                        return
                else:
                    self._plateau_count = 0
        if obj_val is not None:
            self._last_obj_val = obj_val


from contextvars import ContextVar

_active_dispatch = ContextVar("active_solver_dispatch", default=None)


def _trace_early_exit(solve):
    from functools import wraps

    @wraps(solve)
    def run(self, *args, **kwargs):
        start = time.monotonic()
        token = _active_dispatch.set(None)
        try:
            result = solve(self, *args, **kwargs)
            trace = _active_dispatch.get()
        finally:
            _active_dispatch.reset(token)
        diagnostics = result.setdefault("solver_diagnostics", {})
        if "dispatch" not in diagnostics and trace is not None:
            return trace(result)
        if "dispatch" not in diagnostics:
            # Preflight returns before routing. Flat construction exits occur
            # after resolve_dispatch; carry its decision on those returns.
            diagnostics["dispatch"] = dict(
                requested_solver=self.config.algorithm, actual_executed_solver=None,
                selection_reason="EXIT_BEFORE_DISPATCH", fallback_reason=None,
                termination_status=result.get("status"), elapsed_seconds=time.monotonic()-start,
            )
        return result
    return run


def _recovered_stage_coverage(demand, clashes, inherited):
    return bool(demand and demand.is_complete and clashes is not None
                and clashes.total_hard_violations == 0 and not inherited)


class CPSATSolver:
    """
    Production-grade CP-SAT Timetable Constraint Optimizer.
    Enforces Hard Constraints HC-01 through HC-13 and optimizes slot compacting objectives.
    """
    SELF_DIRECTED_TYPES: FrozenSet[str] = frozenset({
        "LIBRARY", "LIB", "SL_EL", "SL/EL", "SL", "SELF_LEARNING", "SELF-LEARNING",
    })
    
    VIRTUAL_LIB_ROOM: Dict[str, Any] = {
        "id": "VIRTUAL_LIBRARY",
        "code": "VIRTUAL",
        "room_type": "library",
        "capacity": 9999
    }

    def __init__(self, config: Optional[SolverConfig] = None):
        self.config = config or SolverConfig()

    @staticmethod
    def _recorded_positive_capacity(value: Any) -> Optional[int]:
        """Read a positive configured enrollment/capacity without a synthetic fallback."""
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, int):
            return value if value > 0 else None
        if isinstance(value, float):
            return int(value) if value.is_integer() and value > 0 else None
        if isinstance(value, str):
            raw = value.strip()
            if raw.isdecimal():
                parsed = int(raw)
                return parsed if parsed > 0 else None
        return None

    @classmethod
    def _validate_capacity_metadata(
        cls, sections: List[Dict[str, Any]], rooms: List[Dict[str, Any]],
    ) -> None:
        invalid_sections = [
            str(section.get("name") or section.get("id") or "unknown")
            for section in sections
            if cls._recorded_positive_capacity(
                section.get("student_count") if section.get("student_count") is not None else section.get("strength")
            ) is None
        ]
        invalid_rooms = [
            str(room.get("code") or room.get("id") or "unknown")
            for room in rooms
            if room.get("id") != cls.VIRTUAL_LIB_ROOM["id"]
            and cls._recorded_positive_capacity(room.get("capacity")) is None
        ]
        if invalid_sections or invalid_rooms:
            details = []
            if invalid_sections:
                details.append("section strength missing/invalid for " + ", ".join(invalid_sections[:10]))
            if invalid_rooms:
                details.append("room capacity missing/invalid for " + ", ".join(invalid_rooms[:10]))
            raise ValueError("Solver master data is incomplete: " + "; ".join(details) + ".")

    @classmethod
    def is_self_directed_subject(cls, sub_type: Any, sub_code: Any, name: Any = "") -> bool:
        """Return true only for library and SL/SL-EL instructor-free activities."""
        from solver.activity_classification import is_self_directed_activity

        return is_self_directed_activity(sub_type, sub_code, name)

    @classmethod
    def is_idp_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Inter-Departmental/Interdisciplinary Project (Rule G2)."""
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        return (
            st == "IDP"
            or sc == "IDP"
            or sc.startswith("IDP(")
            or "IDP" in sc.split()
            or "INTERDISCIPLINARY" in sc
            or "INTER-DEPARTMENTAL" in sc
            or nm == "IDP"
            or "IDP" in nm.split()
            or "INTERDISCIPLINARY" in nm
            or "INTER-DEPARTMENTAL" in nm
        )

    @classmethod
    def is_oe_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Open Elective (OE)."""
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        return (
            sc == "OE"
            or sc.startswith("22OE")
            or sc.startswith("OE-")
            or sc.startswith("OE_")
            or sc.startswith("OE(")
            or "OPEN ELECTIVE" in sc
            or sc.split() == ["OE"]
            or st == "OE"
            or "OPEN ELECTIVE" in st
            or "OPEN ELECTIVE" in nm
            or nm == "OE"
        )

    @classmethod
    def is_sl_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Self-Learning (SL / SL/EL)."""
        from solver.legacy_compat import is_legacy_subject_aliases_enabled
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        if is_legacy_subject_aliases_enabled() and sc.startswith("22SL"):
            return True
        return (
            sc in ("SL", "SL/EL", "SL_EL")
            or any(k in sc for k in ("SL/EL", "SL_EL", "SELF-LEARNING", "SELF LEARNING"))
            or any(k in st for k in ("SL", "SL/EL", "SL_EL", "SELF_LEARNING", "SELF-LEARNING", "SELF LEARNING"))
        ) or any(k in nm for k in ("SELF LEARNING", "SELF-LEARNING", "SL/EL", "SL_EL"))

    @classmethod
    def is_minors_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Minors/Honors (Rule HC-09)."""
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        return (
            sc.startswith("22MH")
            or "MINOR" in sc
            or "HONOR" in sc
            or sc in ("M_H", "MH")
            or st in ("M_H", "MINORS", "HONORS", "MINORS/HONORS", "MINOR", "HONOR")
            or "MINOR" in st
            or "HONOR" in st
            or "MINOR" in nm
            or "HONOR" in nm
        )

    @classmethod
    def is_counselling_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Mentoring & Counselling (Rule HC-15)."""
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        return (
            sc.startswith("22CN")
            or any(k in sc for k in ("COUNSELL", "COUNSELING", "MENTOR"))
            or any(k in st for k in ("COUNSELL", "COUNSELING", "MENTOR"))
            or any(k in nm for k in ("COUNSELL", "COUNSELING", "MENTOR"))
        )

    @classmethod
    def is_library_subject(cls, sub_code: Any, sub_type: Any = "", name: Any = "") -> bool:
        """Reliably identifies whether a course assignment is Library reading (Rule HC-14)."""
        from solver.legacy_compat import is_legacy_subject_aliases_enabled
        sc = str(sub_code or "").strip().upper()
        st = str(sub_type or "").strip().upper()
        nm = str(name or "").strip().upper()
        if is_legacy_subject_aliases_enabled() and sc.startswith("22LB"):
            return True
        return (
            sc in ("LIB", "LIBRARY")
            or st in ("LIB", "LIBRARY")
            or "LIBRARY" in sc
            or "LIBRARY" in nm
        )

    _PLACEHOLDER_FACULTY: Set[str] = {
        "NONE", "NULL", "UNASSIGNED", "TBD", "TBA", "NA", "N/A", "NOTASSIGNED", "NOT ASSIGNED", "--", "-", ""
    }
    _DAY_CANON_MAP: Dict[str, str] = {
        "MON": "MON", "MONDAY": "MON",
        "TUE": "TUE", "TUESDAY": "TUE",
        "WED": "WED", "WEDNESDAY": "WED",
        "THU": "THU", "THURSDAY": "THU",
        "FRI": "FRI", "FRIDAY": "FRI",
        "SAT": "SAT", "SATURDAY": "SAT",
    }

    @classmethod
    def _canon_day(cls, day_val: Any) -> str:
        raw = str(day_val or "MON").strip().upper()
        return cls._DAY_CANON_MAP.get(raw, raw[:3] if len(raw) >= 3 else raw)

    @classmethod
    def _parse_section_year(cls, sec: Optional[Dict[str, Any]], fallback_name: Any = None) -> Optional[int]:
        if isinstance(sec, dict):
            y_lvl = sec.get("year_level")
            if isinstance(y_lvl, int) and not isinstance(y_lvl, bool) and 1 <= y_lvl <= 5:
                return y_lvl
            raw_name = str(sec.get("name") or sec.get("id") or fallback_name or "").upper().strip()
        else:
            raw_name = str(sec or fallback_name or "").upper().strip()
        if not raw_name:
            return None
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

    @staticmethod
    def _has_faculty(ss: Dict[str, Any]) -> bool:
        """Determines if a subject assignment record carries a non-empty faculty assignment."""
        fname = (
            ss.get("faculty_name")
            or ss.get("faculty")
            or ss.get("facultyName")
            or ss.get("faculty_id")
        )
        if not fname or not str(fname).strip():
            return False
        fn_u = str(fname).strip().upper()
        return fn_u not in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "--", "")

    @staticmethod
    def get_base_subject_code(code: str) -> str:
        """Extracts the underlying course code by removing modality suffixes (P, T, L, LAB, etc.)."""
        if not code:
            return ""
        s = code.strip().upper()
        s = re.sub(r'\(.*?\)', '', s)
        s = re.sub(r'[-_](P|T|L|LAB|TUT|THEORY)$', '', s)
        return s.strip()

    @staticmethod
    @lru_cache(maxsize=32768)
    def is_room_code_match(code1: str, code2: str) -> bool:
        """Normalizes and checks if two room codes refer to the exact same physical venue."""
        if not code1 or not code2:
            return False
        c1_str = code1.strip().upper()
        c2_str = code2.strip().upper()
        if c1_str == c2_str:
            return True
        c1 = re.sub(r'^(NB|ROOM|HALL|LH)[-_ ]*', '', c1_str)
        c2 = re.sub(r'^(NB|ROOM|HALL|LH)[-_ ]*', '', c2_str)
        c1 = c1.replace("-", "").replace("_", "").replace(" ", "")
        c2 = c2.replace("-", "").replace("_", "").replace(" ", "")
        return bool(c1 and c2 and c1 == c2)

    @_trace_early_exit
    def solve(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_subject_map: Optional[Dict[str, List[str]]] = None,
        progress_callback: Optional[Any] = None,
        max_classes_per_teacher_per_day: Optional[int] = None,
        warm_start_hints: Optional[List[Dict[str, Any]]] = None,
        combined_groups: Optional[List[Dict[str, Any]]] = None,
        leadership_faculty_names: Optional[Set[str]] = None,
        faculty_subject_preferences: Optional[Dict[str, List[str]]] = None,
        faculty_cadres: Optional[Dict[str, str]] = None,
        faculty_weekly_caps: Optional[Dict[str, int]] = None,
        faculty_daily_caps: Optional[Dict[str, int]] = None,
        faculty_availability: Optional[Dict[str, Any]] = None,
        blocked_room_slots: Optional[Set[Tuple[Any, Any]]] = None,
        blocked_faculty_slots: Optional[Set[Tuple[Any, Any]]] = None,
        blocked_calendar_intervals: Optional[List[Dict[str, Any]]] = None,
        locked_slot_assignments: Optional[List[Dict[str, Any]]] = None,
        allow_soft_quota_slack: bool = False,
        allow_dynamic_calendar: Optional[bool] = None,
        elective_baskets: Optional[List[Dict[str, Any]]] = None,
        room_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        section_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        subject_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        section_batches: Optional[Dict[Any, List[Dict[str, Any]]]] = None,
        minors_honors_policy: Optional[Dict[str, Any]] = None,
        deadline_monotonic: Optional[float] = None,
        auto_warm_start: Optional[bool] = None,
        cancel_check: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Executes CP-SAT constraint optimization across section timetable demands.
        Returns a response dict containing status, runtime, entry counts, and scheduled slot entries.
        """
        if max_classes_per_teacher_per_day is None:
            max_classes_per_teacher_per_day = ConstraintRules.get_faculty_daily_cap()
        self._validate_capacity_metadata(sections or [], rooms or [])
        is_dynamic_calendar = bool(
            allow_dynamic_calendar
            if allow_dynamic_calendar is not None
            else getattr(self.config, "allow_dynamic_calendar", False)
        )
        try:
            from backend.solver.dynamic_constraint_compiler import (
                TimeGridTopology,
                apply_cbcs_elective_basket_sync,
                is_room_eligible_for_profile,
                normalize_section_batches_for_solver_sections,
                preflight_pigeonhole_audit,
            )
        except ImportError:
            from solver.dynamic_constraint_compiler import (
                TimeGridTopology,
                apply_cbcs_elective_basket_sync,
                is_room_eligible_for_profile,
                normalize_section_batches_for_solver_sections,
                preflight_pigeonhole_audit,
            )

        # Blocked intervals contribute calendar topology (for example, an
        # explicitly configured break between adjacent periods) but never
        # enter usable_slots or become CP-SAT assignment variables.
        topology_input_rows = list(time_slots or []) + list(blocked_calendar_intervals or [])
        seen_teaching_ids: Dict[Any, str] = {}
        for slot in time_slots or []:
            slot_id = slot.get("id")
            if slot_id is None:
                continue
            shift_id = str(slot.get("shift_id") or "REGULAR").strip().upper()
            previous_shift = seen_teaching_ids.get(slot_id)
            if previous_shift is not None and previous_shift != shift_id:
                raise ValueError(
                    f"Teaching slot ID {slot_id!r} is reused across shifts "
                    f"{previous_shift!r} and {shift_id!r}"
                )
            seen_teaching_ids[slot_id] = shift_id

        if is_dynamic_calendar:
            try:
                from app.services.solver_calendar_inputs import InvalidSolverCalendar
            except ImportError:
                from backend.app.services.solver_calendar_inputs import InvalidSolverCalendar
            topology = TimeGridTopology.from_time_slots(topology_input_rows)
            if not topology.usable_teaching_slots:
                raise InvalidSolverCalendar("Dynamic calendar contains no usable teaching slots")
        else:
            # Preserve strict legacy six-day / eight-period validation unless opted into dynamic TimeGrid
            try:
                from app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
                validate_legacy_solver_time_slots(time_slots)
            except ImportError:
                from backend.app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
                validate_legacy_solver_time_slots(time_slots)
            topology = TimeGridTopology.from_time_slots(topology_input_rows)

        start_perf_counter = time.perf_counter()
        try:
            from backend.solver.time_budget import MonotonicDeadline
        except ImportError:
            from solver.time_budget import MonotonicDeadline
        _deadline = MonotonicDeadline.from_optional(
            float(self.config.timeout_seconds or 0.0),
            deadline_monotonic=deadline_monotonic,
        )
        _eff_auto_warm_start = (
            bool(auto_warm_start)
            if auto_warm_start is not None
            else bool(getattr(self.config, "auto_warm_start", True))
        )
        try:
            from app.services.constraint_context_service import ConstraintContextService
        except ImportError:
            custom_rules = []
            custom_rule_categories = []
            eff_elective_baskets = list(elective_baskets or [])
            eff_room_profiles = dict(room_profiles or {})
            eff_section_profiles = dict(section_profiles or {})
            eff_subject_profiles = dict(subject_profiles or {})
            eff_section_batches = dict(section_batches or {})
        else:
            # Keep each rule's enforcement category beside the same compiled
            # rule index. Looking the category back up by only kind/weight can
            # mix a HARD and SOFT rule that happen to share those values.
            compiled_custom_rules = ConstraintContextService.get_compiled_custom_rules()
            custom_rules = [(item.rule, item.weight) for item in compiled_custom_rules]
            custom_rule_categories = [item.category for item in compiled_custom_rules]
            eff_elective_baskets = list(
                elective_baskets if elective_baskets is not None else ConstraintContextService.get_elective_baskets()
            )
            eff_room_profiles = dict(
                room_profiles if room_profiles is not None else ConstraintContextService.get_room_profiles()
            )
            eff_section_profiles = dict(
                section_profiles if section_profiles is not None else ConstraintContextService.get_section_profiles()
            )
            eff_subject_profiles = dict(
                subject_profiles if subject_profiles is not None else ConstraintContextService.get_subject_profiles()
            )
            eff_section_batches = dict(
                section_batches if section_batches is not None else ConstraintContextService.get_section_batches()
            )

        # The persistence layer keys batches by Section.id; solver variables
        # normally use Section.name. Keep the DB key and add the selected
        # solver key so both preflight and room-domain checks see configured
        # batch sizes.
        eff_section_batches = normalize_section_batches_for_solver_sections(sections, eff_section_batches)

        if is_dynamic_calendar and sections and section_subjects:
            known_shifts = {
                str(slot.get("shift_id") or "REGULAR").strip().upper()
                for slot in time_slots
            }
            if known_shifts:
                unknown_shift_sections = [
                    (sec.get("id"), str(sec.get("shift_code")).strip().upper())
                    for sec in sections
                    if sec.get("shift_code") and str(sec.get("shift_code")).strip().upper() not in known_shifts
                ]
                if unknown_shift_sections:
                    raise ValueError(
                        "Solver section shift has no matching calendar topology; "
                        f"section IDs and shifts: {unknown_shift_sections}"
                    )
            pf = preflight_pigeonhole_audit(
                sections,
                section_subjects,
                rooms,
                topology_input_rows,
                room_profiles=eff_room_profiles,
                section_profiles=eff_section_profiles,
                subject_profiles=eff_subject_profiles,
                section_batches=eff_section_batches,
            )
            if not pf["feasible"]:
                return {
                    "status": "INFEASIBLE",
                    "entries": [],
                    "entries_count": 0,
                    "runtime_seconds": round(time.perf_counter() - start_perf_counter, 4),
                    "preflight_blockers": pf["blockers"],
                    "solver_diagnostics": {"preflight": pf},
                }

        logger.info(
            "[CP-SAT Solver] Entering solve(): %d sections, %d subjects, %d rooms, %d slots (hierarchical=%s, timeout=%ds)",
            len(sections), len(section_subjects), len(rooms), len(time_slots),
            getattr(self.config, "use_hierarchical", False),
            getattr(self.config, "timeout_seconds", 120),
        )

        try:
            from backend.solver.strategy_selector import resolve_dispatch
        except ImportError:
            from solver.strategy_selector import resolve_dispatch
        _max_practical_span = max(
            (
                int(ss.get("continuous_slots") or 1)
                for ss in section_subjects
                if str(ss.get("subject_type") or ss.get("activity_type") or "").strip().upper()
                in {"P", "LAB", "PRACTICAL"}
            ),
            default=1,
        )
        route = resolve_dispatch(
            self.config, custom_rules=bool(custom_rules), dynamic=is_dynamic_calendar,
            availability=any(isinstance(v, dict) and v for v in (faculty_availability or {}).values()),
            locks=bool(locked_slot_assignments),
            blocked=bool(blocked_room_slots or blocked_faculty_slots or blocked_calendar_intervals),
            max_practical_span=_max_practical_span,
        )

        def traced(result):
            actual = route["selected"]
            if actual == "HIERARCHICAL" and result.get("beam_width"):
                actual = "BEAM"
            reasons = list(route["reasons"])
            if route["beam_requested"] and actual == "HIERARCHICAL":
                reasons.append("BEAM_NOT_EXECUTED")
            if actual == "FLAT" and route["requested_mode"] == "interval_v2":
                actual = "INTERVAL_V2"
            if actual == "INTERVAL_V2" and _max_practical_span > 1 and "INTERVAL_V2_ASSUMES_UNIT_SPAN" not in reasons:
                reasons.append("INTERVAL_V2_ASSUMES_UNIT_SPAN")
            diagnostics = result.setdefault("solver_diagnostics", {})
            result.setdefault("soft_penalty_status", "MEASURED" if result.get("soft_penalty") is not None else "NOT_EVALUATED")
            diagnostics["dispatch"] = {
                **route, "executed": actual, "actual_executed_solver": actual,
                "fallback_reason": reasons or None,
                "demand_coverage": result.get("completion_rate"),
                "hard_violations": result.get("hard_violations") if result.get("entries") else None,
                "soft_penalty": result.get("soft_penalty"),
                "soft_penalty_status": result["soft_penalty_status"],
                "termination_status": result.get("status"),
                "elapsed_seconds": round(time.perf_counter() - start_perf_counter, 6),
            }
            return result

        _active_dispatch.set(traced)
        if route["selected"] == "HYBRID":
            try:
                from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
            except ImportError:
                from solver.hybrid_cpsat_solver import HybridCPSATSolver
            hybrid_solver = HybridCPSATSolver(timeout_seconds=_deadline.remaining())
            # Attribute local demand evidence only when every input demand
            # and section agrees. This is not an authorization context.
            demand_scopes = {
                str(row.get("institution_id"))
                for group in (sections, section_subjects) for row in group
            }
            if len(demand_scopes) > 1:
                raise ValueError("Inconsistent hybrid demand institution scope")
            scope = next(iter(demand_scopes), "None")
            if scope != "None" and (not scope.isdecimal() or int(scope) <= 0):
                raise ValueError("Invalid hybrid demand institution scope")
            hybrid_res = hybrid_solver.solve(
                deadline_monotonic=_deadline.deadline_monotonic,
                cancel_check=cancel_check,
                institution_id=None if scope == "None" else int(scope),
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                warm_start_hints=warm_start_hints,
                faculty_subject_map=faculty_subject_map,
                progress_callback=progress_callback
            )
            try:
                from app.observability.solver_trace_hooks import record_hybrid_solver_outcome

                record_hybrid_solver_outcome(result=hybrid_res, sections_count=len(sections))
            except Exception:
                pass
            return traced(hybrid_res)

        if route["selected"] == "TWO_STAGE":
            try:
                from backend.solver.two_stage_solver import TwoStageCPSATSolver
            except ImportError:
                from solver.two_stage_solver import TwoStageCPSATSolver
            return traced(TwoStageCPSATSolver(self.config).solve(
                warm_start_hints=warm_start_hints,
                deadline_monotonic=_deadline.deadline_monotonic,
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_subject_map,
                combined_groups=combined_groups,
                leadership_faculty_names=leadership_faculty_names,
                faculty_weekly_caps=faculty_weekly_caps,
                faculty_daily_caps=faculty_daily_caps,
                faculty_availability=faculty_availability,
                blocked_room_slots=blocked_room_slots,
                blocked_faculty_slots=blocked_faculty_slots,
                blocked_calendar_intervals=blocked_calendar_intervals,
                faculty_cadres=faculty_cadres,
                room_profiles=eff_room_profiles,
                section_profiles=eff_section_profiles,
                subject_profiles=eff_subject_profiles,
                section_batches=eff_section_batches,
                minors_honors_policy=minors_honors_policy,
                max_classes_per_teacher_per_day=max_classes_per_teacher_per_day,
                cancel_check=cancel_check,
                progress_callback=progress_callback,
                allow_dynamic_calendar=is_dynamic_calendar,
            ))

        if route["selected"] == "HIERARCHICAL":
            return traced(self.solve_hierarchically(
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_subject_map,
                combined_groups=combined_groups,
                progress_callback=progress_callback,
                config=self.config,
                leadership_faculty_names=leadership_faculty_names,
                faculty_subject_preferences=faculty_subject_preferences,
                faculty_cadres=faculty_cadres,
                faculty_weekly_caps=faculty_weekly_caps,
                faculty_daily_caps=faculty_daily_caps,
                faculty_availability=faculty_availability,
                blocked_room_slots=blocked_room_slots,
                blocked_faculty_slots=blocked_faculty_slots,
                max_classes_per_teacher_per_day=max_classes_per_teacher_per_day,
                warm_start_hints=warm_start_hints,
                locked_slot_assignments=locked_slot_assignments,
                allow_dynamic_calendar=is_dynamic_calendar,
                elective_baskets=eff_elective_baskets,
                room_profiles=eff_room_profiles,
                section_profiles=eff_section_profiles,
                subject_profiles=eff_subject_profiles,
                section_batches=eff_section_batches,
                minors_honors_policy=minors_honors_policy,
                deadline_monotonic=_deadline.deadline_monotonic,
                cancel_check=cancel_check,
                auto_warm_start=_eff_auto_warm_start,
            ))

        model_build_perf_counter = time.perf_counter()
        model: Any = cp_model.CpModel()
        faculty_subject_map = faculty_subject_map or {}
        # Capture the approved cohort window once per solve instead of asking
        # the context bridge again for every candidate slot and lab component.
        minors_honors_policy = _normalize_minors_honors_policy(minors_honors_policy)
        approved_minors_policy_supplied = minors_honors_policy is not None
        if minors_honors_policy is None:
            minors_honors_policy = ConstraintRules.get_minors_honors_config()
        # Legacy policies remain global. Schema v2 stores a global default and
        # independent overrides keyed by academic-year ID and shift code.
        normalized_faculty_availability: Dict[str, Dict[str, Any]] = {}

        def _normalize_availability_calendar(raw_calendar: Any) -> Dict[str, Any]:
            normalized_days: Dict[str, Any] = {}
            if not isinstance(raw_calendar, dict):
                return normalized_days
            for raw_day, raw_periods in raw_calendar.items():
                day = self._canon_day(raw_day)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}:
                    continue
                if isinstance(raw_periods, dict):
                    normalized_states: Dict[int, str] = {}
                    for raw_period, raw_state in raw_periods.items():
                        try:
                            period = int(raw_period)
                        except (TypeError, ValueError):
                            continue
                        state = str(raw_state or "").strip().upper()
                        if 1 <= period <= 16 and state in {"AVAILABLE", "PREFERRED", "DISCOURAGED", "UNAVAILABLE"}:
                            normalized_states[period] = state
                    normalized_days[day] = normalized_states
                    continue
                if not isinstance(raw_periods, (list, tuple, set)):
                    continue
                normalized_periods: Set[int] = set()
                for raw_period in raw_periods:
                    if isinstance(raw_period, bool):
                        continue
                    try:
                        period = int(raw_period)
                    except (TypeError, ValueError):
                        continue
                    if 1 <= period <= 16 and str(raw_period).strip() in {str(period), f"{period}.0"}:
                        normalized_periods.add(period)
                normalized_days[day] = normalized_periods
            return normalized_days

        for faculty_ref, day_map in (faculty_availability or {}).items():
            if not isinstance(day_map, dict) or not day_map:
                continue
            faculty_key = re.sub(r"[^A-Z0-9]", "", str(faculty_ref).upper())
            if not faculty_key:
                continue
            if day_map.get("schema_version") == 2:
                global_policy = _normalize_availability_calendar(day_map.get("global"))
                raw_scoped = day_map.get("scoped")
                normalized_scoped: Dict[str, Dict[str, Any]] = {}
                if isinstance(raw_scoped, dict):
                    for raw_scope, calendar in raw_scoped.items():
                        try:
                            year_raw, shift_raw = str(raw_scope).split(":", 1)
                            year_id = int(year_raw)
                        except (ValueError, TypeError):
                            continue
                        shift = str(shift_raw).strip().upper()
                        if year_id > 0 and shift:
                            normalized_scoped[f"{year_id}:{shift}"] = _normalize_availability_calendar(calendar)
                normalized_faculty_availability[faculty_key] = {
                    "schema_version": 2,
                    "global": global_policy,
                    "scoped": normalized_scoped,
                }
            else:
                normalized_days = _normalize_availability_calendar(day_map)
                if normalized_days:
                    normalized_faculty_availability[faculty_key] = normalized_days
        # Clone section_subjects so solver-internal normalizations never mutate caller input dicts
        section_subjects = [dict(ss) for ss in section_subjects]
        demand_slack_vars: List[Any] = []

        # HC-11: Leadership Morning Exclusion default fallback
        if leadership_faculty_names is None:
            leadership_faculty_names = set(ConstraintRules.LEADERSHIP_FACULTY_NAMES)
        else:
            leadership_faculty_names = set(leadership_faculty_names) | set(ConstraintRules.LEADERSHIP_FACULTY_NAMES)

        # -----------------------------------------------------------------------
        # 1. Pre-index and group structures for fast O(1) lookups
        # -----------------------------------------------------------------------
        for ss in section_subjects:
            sub_c = str(ss.get("subject_code", "")).strip().upper()
            sub_t = str(ss.get("subject_type", "L")).strip().upper()
            raw_cur = ss.get("total_slots_needed")
            if raw_cur is None:
                raw_cur = ss.get("required_slots")
            if raw_cur is None:
                raw_cur = ss.get("slots_needed")
            if not self.config.class_coverage_only:
                # Operational generation may apply established session-shape
                # heuristics. Class-only coverage preserves every source period.
                if self.is_idp_subject(sub_c, sub_t, ss.get("name") or ss.get("subject_name", "")):
                    cur_n = int(raw_cur) if raw_cur is not None else 2
                    if cur_n > 0:
                        ss["continuous_slots"] = 2
                        if cur_n % 2 != 0:
                            ss["total_slots_needed"] = max(2, (cur_n // 2 + 1) * 2)
                        else:
                            ss["total_slots_needed"] = max(2, cur_n)
                    else:
                        ss["total_slots_needed"] = 0

                # Double-period lecture preference is strictly opt-in via explicit solver input
                # (no Subject DB column currently populates prefer_double_period).
                if bool(ss.get("prefer_double_period")):
                    ss["continuous_slots"] = max(2, ss.get("continuous_slots", 2))

                # Rule G-05: Two-period tutorial blocks are strictly opt-in; defaulting
                # to continuous_slots=2 with unit-row demand accounting doubles occupied periods.
                if sub_t == "T" or "(T)" in sub_c:
                    tut_n = int(raw_cur) if raw_cur is not None else 0
                    if ss.get("continuous_slots", 1) == 1 and tut_n >= 2 and tut_n % 2 == 0 and ss.get("prefer_2_period_tutorial", False):
                        ss["continuous_slots"] = 2

        # Deduplicate rooms so 'NB601' and '601' are never treated as separate rooms
        dedup_rooms = []
        seen_room_canons = set()
        for r in rooms:
            if not ConstraintRules.is_room_available(r.get("code") or r.get("id")):
                continue
            rcode = r.get("code") or r.get("id")
            canon = ConstraintRules.canonical_room_code(str(rcode))
            if not canon or canon in seen_room_canons:
                continue
            seen_room_canons.add(canon)
            r_copy = dict(r)
            r_copy["code"] = canon
            dedup_rooms.append(r_copy)
        rooms = dedup_rooms

        # Disambiguate colliding (section_id, subject_id) keys (e.g. when L/T/P rows
        # share a raw database subject_id) so CP-SAT demand constraints do not
        # enforce conflicting totals on the same variable list.
        sec_sub_counts: Dict[Tuple[Any, Any], int] = defaultdict(int)
        for ss in section_subjects:
            sec_sub_counts[(ss["section_id"], ss.get("subject_id"))] += 1

        raw_section_subjects = section_subjects
        seen_sec_sub_keys: Dict[Tuple[Any, Any], int] = defaultdict(int)
        normalized_section_subjects: List[Dict[str, Any]] = []
        sec_subjs_by_sec: Dict[Any, List[Dict[str, Any]]] = {}
        for ss in section_subjects:
            ss_copy = dict(ss)
            s_id = ss_copy["section_id"]
            raw_sub_id = ss_copy.get("subject_id")
            if sec_sub_counts[(s_id, raw_sub_id)] > 1:
                ss_copy["_raw_subject_id"] = raw_sub_id
                if raw_sub_id is not None and ss_copy.get("subject_record_id") is None and isinstance(raw_sub_id, int):
                    ss_copy["subject_record_id"] = raw_sub_id
                act = str(
                    ss_copy.get("activity_type")
                    or ss_copy.get("subject_type")
                    or ss_copy.get("subject_code")
                    or "ACT"
                ).strip().upper()
                candidate_sub_id = f"{raw_sub_id}__{act}"
                occ = seen_sec_sub_keys[(s_id, candidate_sub_id)]
                seen_sec_sub_keys[(s_id, candidate_sub_id)] += 1
                if occ > 0:
                    candidate_sub_id = f"{candidate_sub_id}__{occ}"
                ss_copy["subject_id"] = candidate_sub_id
            normalized_section_subjects.append(ss_copy)
            sec_subjs_by_sec.setdefault(s_id, []).append(ss_copy)
        section_subjects = normalized_section_subjects

        # Rule Y-04 / 12: Skip full internship semesters with zero scheduled academic classes (e.g. II MTECH DS)
        active_sections = []
        for sec in sections:
            s_id = sec.get("id")
            s_id_str = str(sec.get("name") or s_id).upper()
            if sec.get("is_internship_semester") or (len(sec_subjs_by_sec.get(s_id, [])) == 0 and ("MTECH" in s_id_str or "INTERN" in s_id_str)):
                logger.info("[CP-SAT Solver] Skipping full internship section with 0 classes: %s", s_id_str)
                continue
            active_sections.append(sec)
        sections = active_sections

        # HC-09 protects a global Minors/Honors window, not just the section
        # whose curriculum contains a Minors component. Hierarchical child
        # stages receive the parent scope through SolverConfig below.
        has_minors_scope = bool(getattr(self.config, "global_minors_honors_scope", False)) or any(
            self.is_minors_subject(
                ss.get("subject_code"), ss.get("subject_type"), ss.get("name")
            )
            for ss in section_subjects
        )
        if is_dynamic_calendar and has_minors_scope:
            if not approved_minors_policy_supplied:
                if not bool(getattr(self.config, "provisional_class_coverage", False)):
                    raise ValueError("Dynamic-calendar Minors/Honors demand requires an approved MINORS policy.")
            elif not minors_honors_policy.get("applicable", True):
                raise ValueError("Selected Minors/Honors demand conflicts with the approved non-applicable MINORS policy.")
        effective_minors_scope_mode = (
            minors_honors_policy.get("scope_mode")
            if approved_minors_policy_supplied
            else self.config.minors_honors_scope_mode
        ) or self.config.minors_honors_scope_mode

        # Rule R-07: Saturday Period 8 strictly blocked across all venues; filter invalid/break slots without period
        p08_domains = P08DomainDiagnostics()
        global_slot_exclusion_reasons: Dict[Any, str] = {}
        for _slot in time_slots:
            _period = int(_slot.get("period") or 0) if _slot.get("period") is not None else 0
            if _slot.get("is_blocked", False):
                _reason = "slot_marked_blocked"
            elif _period <= 0:
                _reason = "missing_or_invalid_period"
            elif ConstraintRules.is_break_slot(_period, _slot.get("slot_name", "")):
                _reason = "institutional_break_slot"
            else:
                continue
            global_slot_exclusion_reasons[_slot.get("id")] = _reason
            p08_domains.exclude_global_slot(_reason, _slot)

        usable_slots = [
            t for t in time_slots
            if not t.get("is_blocked", False)
            and (t.get("period") is not None and int(t.get("period") or 0) > 0)
            and not ConstraintRules.is_break_slot(int(t.get("period") or 0), t.get("slot_name", ""))
        ]
        # Sections assigned to a calendar shift may only use slots from that
        # shift. Missing shift metadata remains backward-compatible with legacy
        # single-calendar inputs; when present, shift IDs are domain constraints.
        section_shift_by_id: Dict[Any, str] = {}
        section_academic_year_by_id: Dict[Any, int] = {}
        for section in sections:
            section_id = section.get("id")
            profile = (eff_section_profiles or {}).get(section_id)
            if profile is None:
                profile = (eff_section_profiles or {}).get(str(section_id))
            if profile is None and section.get("section_record_id") is not None:
                profile = (eff_section_profiles or {}).get(section.get("section_record_id"))
            shift_code = section.get("shift_code") or (profile or {}).get("shift_code")
            if shift_code:
                section_shift_by_id[section_id] = str(shift_code).strip().upper()
            raw_academic_year_id = section.get("academic_year_id") or (profile or {}).get("academic_year_id")
            try:
                academic_year_id = int(raw_academic_year_id)
            except (TypeError, ValueError):
                academic_year_id = 0
            if academic_year_id > 0:
                section_academic_year_by_id[section_id] = academic_year_id

        # Keep calendar topology isolated by shift. A combined calendar can
        # contain the same (day, period) coordinate more than once; flattening
        # it into TimeGridTopology would silently let one shift's break layout
        # determine another shift's lab spans and compactness constraints.
        slots_by_shift: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for slot in topology_input_rows:
            shift = str(slot.get("shift_id") or "REGULAR").strip().upper()
            slots_by_shift[shift].append(slot)
        topology_by_shift = {
            shift: TimeGridTopology.from_time_slots(shift_slots)
            for shift, shift_slots in slots_by_shift.items()
        }
        slot_by_shift_day_p: Dict[Tuple[str, str, int], Any] = {
            (
                str(slot.get("shift_id") or "REGULAR").strip().upper(),
                self._canon_day(slot.get("day", "MON")),
                int(slot.get("period") or 1),
            ): slot["id"]
            for slot in usable_slots
        }

        def _section_shift(section_id: Any) -> Optional[str]:
            configured = section_shift_by_id.get(section_id)
            if configured:
                return configured
            # A missing profile remains compatible with a single legacy
            # calendar. For a mixed calendar, fail closed at the domain stage
            # below rather than choosing an arbitrary shift topology.
            if len(topology_by_shift) == 1:
                return next(iter(topology_by_shift))
            return None

        def _faculty_calendar_for_section(
            faculty_key: str,
            section_id: Any,
            slot_shift: Optional[str] = None,
        ) -> Dict[str, Any] | None:
            policy = normalized_faculty_availability.get(faculty_key)
            if policy is None:
                return None
            if policy.get("schema_version") != 2:
                return policy
            global_policy = policy.get("global")
            global_policy = global_policy if isinstance(global_policy, dict) else {}
            academic_year_id = section_academic_year_by_id.get(section_id)
            shift = section_shift_by_id.get(section_id) or slot_shift or _section_shift(section_id)
            scoped = policy.get("scoped")
            if academic_year_id is None or not shift or not isinstance(scoped, dict):
                return global_policy
            selected = scoped.get(f"{academic_year_id}:{str(shift).strip().upper()}")
            return selected if isinstance(selected, dict) else global_policy

        def _section_topology(section_id: Any) -> Optional[Any]:
            shift = _section_shift(section_id)
            return topology_by_shift.get(shift) if shift else None

        def _section_slot(section_id: Any, day: str, period: int) -> Any:
            shift = _section_shift(section_id)
            return slot_by_shift_day_p.get((shift, self._canon_day(day), int(period))) if shift else None

        if len(topology_by_shift) > 1:
            missing_shift_sections = [
                section.get("id") for section in sections
                if _section_shift(section.get("id")) is None
            ]
            if missing_shift_sections:
                raise ValueError(
                    "Mixed-shift solver input requires an explicit shift for every section; "
                    f"missing section IDs: {missing_shift_sections}"
                )
        unknown_shift_sections = [
            (section.get("id"), _section_shift(section.get("id")))
            for section in sections
            if _section_shift(section.get("id")) not in topology_by_shift
        ]
        if unknown_shift_sections:
            raise ValueError(
                "Solver section shift has no matching calendar topology; "
                f"section IDs and shifts: {unknown_shift_sections}"
            )

        # Distinct shift calendars can overlap in wall-clock time even when
        # their period numbers differ. Keep the solver's existing period-indexed
        # variables, then add shared room/faculty exclusions for overlapping
        # cross-shift intervals below.
        cross_shift_overlap_pairs = _cross_shift_overlap_pairs(usable_slots)
        # Normalized set of blocked room-slots and faculty-slots for cross-section clash prevention
        norm_blocked_rooms: Set[Tuple[str, str]] = set()
        if blocked_room_slots:
            for r_k, t_k in blocked_room_slots:
                r_str = str(r_k).strip().upper()
                t_str = str(t_k).strip().upper()
                norm_blocked_rooms.add((r_str, t_str))
                canon_r = ConstraintRules.canonical_room_code(r_str)
                if canon_r:
                    norm_blocked_rooms.add((canon_r, t_str))

        norm_blocked_facs: Set[Tuple[str, str]] = set()
        if blocked_faculty_slots:
            for f_k, t_k in blocked_faculty_slots:
                f_str = str(f_k).strip().upper()
                t_str = str(t_k).strip().upper()
                norm_blocked_facs.add((f_str, t_str))
                norm_f = ConstraintRules.normalize_string(f_str)
                if norm_f:
                    norm_blocked_facs.add((norm_f, t_str))
                canon_f = re.sub(r'[^A-Z0-9]', '', f_str)
                if canon_f:
                    norm_blocked_facs.add((canon_f, t_str))

        # -----------------------------------------------------------------------
        # 2. Decision Variable Initialization & Fast Pre-indexing
        # -----------------------------------------------------------------------
        x: Dict[Tuple[Any, Any, Any, Any], cp_model.IntVar] = {}
        vars_by_room_slot: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = {}
        vars_by_sec_slot: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = {}
        vars_by_sec_sub: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = {}
        vars_by_sec_sub_coordinate_units: Dict[Tuple[Any, Any], List[Tuple[cp_model.IntVar, int]]] = {}
        vars_by_sec_sub_start: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = {}
        vars_by_fac_slot: Dict[Tuple[str, Any], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_slot: Dict[Tuple[str, Any], List[cp_model.IntVar]] = {}
        vars_by_fac_day: Dict[Tuple[str, str], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_day: Dict[Tuple[str, str], List[cp_model.IntVar]] = {}
        vars_by_fac_day_period: Dict[Tuple[str, str, int], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_day_period: Dict[Tuple[str, str, int], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_theory_day_period: Dict[Tuple[str, str, int], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_shift_day_period: Dict[Tuple[str, str, str, int], List[cp_model.IntVar]] = {}
        vars_by_fac_canon_shift_theory_day_period: Dict[Tuple[str, str, str, int], List[cp_model.IntVar]] = {}
        vars_by_fac_week: Dict[str, List[cp_model.IntVar]] = {}
        vars_by_sec_day_teaching: Dict[Tuple[Any, str], List[cp_model.IntVar]] = {}
        vars_by_sec_sub_day: Dict[Tuple[Any, Any, str], List[cp_model.IntVar]] = {}
        vars_by_sec_base_sub_day: Dict[Tuple[Any, str, str], List[cp_model.IntVar]] = {}
        lab_starts_by_sec_day: Dict[Tuple[Any, str], List[Any]] = defaultdict(list)
        lab_starts_by_sec_base_day: Dict[Tuple[Any, str, str], List[Any]] = defaultdict(list)
        lab_starts_by_sec_period: Dict[Tuple[Any, int], List[Any]] = defaultdict(list)
        lab_start_covering_vars: Dict[Tuple[Any, Any, Any, Any], List[Any]] = defaultdict(list)
        lab_start_span_by_var_id: Dict[int, int] = {}
        lab_start_coordinate_by_var_id: Dict[int, Tuple[str, int]] = {}
        sec_lab_count: Dict[Any, int] = defaultdict(int)
        vars_by_sec_self_directed_day: Dict[Tuple[Any, Any, str], List[cp_model.IntVar]] = {}
        vars_by_sec_theory_day_period: Dict[Tuple[Any, str, int], List[cp_model.IntVar]] = {}
        vars_by_sec_lab_day_period: Dict[Tuple[Any, str, int], List[cp_model.IntVar]] = {}

        sec_by_id: Dict[Any, Dict[str, Any]] = {sec["id"]: sec for sec in sections}
        obj_terms: List[Any] = []

        combined_secondary_map: Set[Tuple[Any, Any]] = set()  # secondary (section_id, local subject_id)
        combined_sync_pairs: List[Tuple[Any, Any, Any, Any]] = []  # primary sid/subid, secondary sid/subid
        combined_group_rooms: Dict[Tuple[Any, Any], Set[str]] = defaultdict(set)  # (sec_id, sub_id) -> allowed room_ids
        combined_group_capacity: Dict[Tuple[Any, Any], int] = {}  # (sec_id, sub_id) -> summed enrollment

        # Index sections and subjects for robust resolution of combined cohort groups
        sec_alias_to_ids: Dict[str, List[Any]] = defaultdict(list)
        sec_record_id_to_solver_id: Dict[str, Any] = {}
        solver_id_to_record_id: Dict[Any, int] = {}

        def _index_sec_alias(raw_alias: Any, solver_sid: Any) -> None:
            norm = str(raw_alias or "").strip().upper()
            if norm and solver_sid not in sec_alias_to_ids[norm]:
                sec_alias_to_ids[norm].append(solver_sid)

        def _resolve_unique_sec_alias(norm_key: str, context: str) -> Optional[Any]:
            matches = sec_alias_to_ids.get(norm_key, [])
            if len(matches) > 1:
                raise ValueError(
                    f"Ambiguous section alias {norm_key!r} in {context}: matches multiple selected sections {matches}."
                )
            return matches[0] if matches else None

        for sec in sections:
            sid = sec["id"]
            _index_sec_alias(sid, sid)
            if sec.get("name"):
                _index_sec_alias(sec["name"], sid)
            if sec.get("code"):
                _index_sec_alias(sec["code"], sid)
            raw_record_id = sec.get("section_record_id")
            if raw_record_id is not None:
                if type(raw_record_id) is not int or raw_record_id < 1:
                    raise ValueError(f"Selected section {sid!r} has an invalid section_record_id")
                record_key = str(raw_record_id)
                if record_key in sec_record_id_to_solver_id and sec_record_id_to_solver_id[record_key] != sid:
                    raise ValueError(f"Selected section_record_id {raw_record_id} maps to multiple solver sections")
                sec_record_id_to_solver_id[record_key] = sid
                solver_id_to_record_id[sid] = raw_record_id
            elif type(sid) is int and sid > 0:
                # Legacy direct solver callers already use the selected
                # database ID as their solver key.
                sec_record_id_to_solver_id[str(sid)] = sid
                solver_id_to_record_id[sid] = sid

        sub_alias_to_id: Dict[str, Set[Any]] = {}
        for ss_list in sec_subjs_by_sec.values():
            for ss in ss_list:
                s_sub_id = ss.get("subject_id") or ss.get("id")
                for key in (str(s_sub_id), str(ss.get("subject_code", "")), str(ss.get("subject_name", ""))):
                    k_norm = key.strip().upper()
                    if k_norm:
                        sub_alias_to_id.setdefault(k_norm, set()).add(s_sub_id)
                # Policy-bound TAS groups use the canonical base course code,
                # while wizard component rows often carry suffixes such as
                # `(L)`, `(T)`, or `(P)`. Index that exact normalized alias too
                # so the group is recognized; local IDs are still resolved
                # per section below and never guessed from this cross-section set.
                base_course = self.get_base_subject_code(str(ss.get("subject_code", "")))
                if base_course:
                    sub_alias_to_id.setdefault(base_course, set()).add(s_sub_id)

        target_combined_groups = combined_groups if combined_groups is not None else get_official_combined_groups()
        if target_combined_groups:
            for grp in target_combined_groups:
                s_raw_ids = grp.get("section_ids", [])
                sub_raw_ids = grp.get("subject_ids", [])
                g_room = grp.get("room_id")

                s_ids = []
                for s_key in s_raw_ids:
                    s_norm = str(s_key).strip().upper()
                    # Policy TAS stores authenticated database section IDs;
                    # solver variables continue to use the selected display-name
                    # key. Never treat a numeric policy ID as that solver key.
                    if (type(s_key) is int or s_norm.isdigit()) and s_norm in sec_record_id_to_solver_id:
                        s_ids.append(sec_record_id_to_solver_id[s_norm])
                    elif s_key in sec_subjs_by_sec:
                        s_ids.append(s_key)
                    else:
                        resolved = (
                            _resolve_unique_sec_alias(s_norm, f"combined_group:{grp.get('group_id')}")
                            or _resolve_unique_sec_alias(s_norm.replace("-A", ""), f"combined_group:{grp.get('group_id')}")
                            or _resolve_unique_sec_alias(f"{s_norm}-A", f"combined_group:{grp.get('group_id')}")
                        )
                        if resolved is not None:
                            s_ids.append(resolved)

                if grp.get("policy_exact_binding") is True:
                    unique_refs = {str(value).strip().upper() for value in s_raw_ids if value is not None}
                    if len(s_ids) < 2 or len({str(value) for value in s_ids}) != len(unique_refs):
                        raise ValueError(
                            f"Combined policy group {grp.get('group_id')} does not resolve every selected database section ID"
                        )

                sub_ids: Set[Any] = set()
                for sub_key in sub_raw_ids:
                    s_norm = str(sub_key).strip().upper()
                    if s_norm in sub_alias_to_id:
                        sub_ids.update(sub_alias_to_id[s_norm])
                    elif any(sub_key == ss["subject_id"] for ss_list in sec_subjs_by_sec.values() for ss in ss_list):
                        sub_ids.add(sub_key)

                if len(s_ids) == 1 and sub_ids and grp.get("policy_exact_binding") is not True and g_room:
                    # Single-stage member of a cross-stage legacy directive:
                    # still prefer/bind its designated combined classroom for non-lab lectures/tutorials
                    # so earlier stages pick an officially authorized joint room (e.g., 602/607/614).
                    only_sid = s_ids[0]
                    for sub_id in sub_ids:
                        m_item = next((item for item in sec_subjs_by_sec.get(only_sid, []) if item.get("subject_id") == sub_id), None)
                        if m_item is None:
                            continue
                        m_code = str(m_item.get("subject_code") or "").strip().upper()
                        m_type = str(m_item.get("subject_type") or "L").strip().upper()
                        if (
                            not ConstraintRules.is_lab_subject(m_code, m_type)
                            and not self.is_idp_subject(m_code, m_type, m_item.get("name", ""))
                            and not self.is_self_directed_subject(m_type, m_code, m_item.get("name", ""))
                        ):
                            combined_group_rooms[(only_sid, sub_id)].add(str(g_room))

                if len(s_ids) >= 2 and sub_ids:
                    p_sid = s_ids[0]
                    exact_ids = grp.get("subject_ids_by_section")
                    if grp.get("policy_exact_binding") is True:
                        if not isinstance(exact_ids, dict):
                            raise ValueError(f"Combined policy group {grp.get('group_id')} lacks exact per-section subject IDs")
                        local_subject_ids = {}
                        for sid in s_ids:
                            record_id = solver_id_to_record_id.get(sid)
                            if record_id is None:
                                raise ValueError(
                                    f"Combined policy group {grp.get('group_id')} member {sid!r} lacks a stable selected section_record_id"
                                )
                            try:
                                local_subject_ids[sid] = exact_ids[str(record_id)]
                            except KeyError as exc:
                                raise ValueError(
                                    f"Combined policy group {grp.get('group_id')} lacks selected member binding {record_id}"
                                ) from exc
                        if any(
                            not ((type(subject_id) is int and subject_id > 0)
                                 or (isinstance(subject_id, str) and bool(subject_id.strip())))
                            for subject_id in local_subject_ids.values()
                        ):
                            raise ValueError(f"Combined policy group {grp.get('group_id')} has invalid local subject IDs")
                        expected_shared_faculty_id = grp.get("shared_faculty_id")
                        expected_shared_lead = re.sub(
                            r"[^A-Z0-9]", "", str(grp.get("shared_lead_identity") or "").upper()
                        )
                        if type(expected_shared_faculty_id) is not int or expected_shared_faculty_id < 1 or not expected_shared_lead:
                            raise ValueError(f"Combined policy group {grp.get('group_id')} lacks verified shared faculty identity")
                        for member_sid, member_subject_id in local_subject_ids.items():
                            member_subject = next(
                                (item for item in sec_subjs_by_sec.get(member_sid, [])
                                 if item.get("subject_id") == member_subject_id),
                                None,
                            )
                            if member_subject is None:
                                raise ValueError(f"Combined policy group {grp.get('group_id')} has missing local subject row")
                            actual_faculty_id = member_subject.get("faculty_id")
                            actual_lead = member_subject.get("faculty_name") or member_subject.get("faculty") or member_subject.get("facultyName")
                            actual_lead_key = re.sub(r"[^A-Z0-9]", "", str(actual_lead or "").upper())
                            if actual_faculty_id != expected_shared_faculty_id or actual_lead_key != expected_shared_lead:
                                raise ValueError(
                                    f"Combined policy group {grp.get('group_id')} member {member_sid} conflicts with its verified shared faculty assignment"
                                )
                        primary_subject_id = local_subject_ids[p_sid]
                        for s_sid in s_ids[1:]:
                            secondary_subject_id = local_subject_ids[s_sid]
                            combined_secondary_map.add((s_sid, secondary_subject_id))
                            combined_sync_pairs.append((p_sid, primary_subject_id, s_sid, secondary_subject_id))
                        if g_room:
                            for sid, subject_id in local_subject_ids.items():
                                combined_group_rooms[(sid, subject_id)] = {str(g_room)}
                        capacity_needed = grp.get("capacity_needed")
                        if type(capacity_needed) is not int or capacity_needed < 1:
                            raise ValueError(f"Combined policy group {grp.get('group_id')} lacks verified aggregate capacity")
                        member_enrollments = []
                        for member_sid in local_subject_ids:
                            member_section = sec_by_id.get(member_sid, {})
                            enrollment = member_section.get("student_count", member_section.get("strength"))
                            if type(enrollment) is not int or enrollment < 1:
                                raise ValueError(
                                    f"Combined policy group {grp.get('group_id')} lacks verified enrollment for section {member_sid}"
                                )
                            member_enrollments.append(enrollment)
                        if sum(member_enrollments) != capacity_needed:
                            raise ValueError(
                                f"Combined policy group {grp.get('group_id')} capacity {capacity_needed} "
                                f"does not equal aggregate member enrollment {sum(member_enrollments)}"
                            )
                        for sid, subject_id in local_subject_ids.items():
                            combined_group_capacity[(sid, subject_id)] = capacity_needed
                    else:
                        # Preserve legacy groups whose section-subject IDs are
                        # shared globally, ONLY for compatible non-lab components
                        # with matching weekly slot counts so unequal curricula
                        # (e.g. 4h vs 2h in COMB_04) never force 4 == 2 INFEASIBLE
                        # and practical labs never bypass HC-01/HC-02 in shared rooms.
                        for sub_id in sub_ids:
                            p_item = next((item for item in sec_subjs_by_sec.get(p_sid, []) if item.get("subject_id") == sub_id), None)
                            if p_item is None:
                                continue
                            p_code = str(p_item.get("subject_code") or "").strip().upper()
                            p_type = str(p_item.get("subject_type") or "L").strip().upper()
                            if ConstraintRules.is_lab_subject(p_code, p_type) or self.is_idp_subject(p_code, p_type, p_item.get("name", "")):
                                continue
                            p_needed = int(p_item.get("total_slots_needed") or p_item.get("required_slots") or p_item.get("slots_needed") or 0)
                            if g_room and not self.is_self_directed_subject(p_type, p_code, p_item.get("name", "")):
                                combined_group_rooms[(p_sid, sub_id)].add(str(g_room))
                            for s_sid in s_ids[1:]:
                                s_item = next((item for item in sec_subjs_by_sec.get(s_sid, []) if item.get("subject_id") == sub_id), None)
                                if s_item is None:
                                    continue
                                s_code = str(s_item.get("subject_code") or "").strip().upper()
                                s_type = str(s_item.get("subject_type") or "L").strip().upper()
                                if ConstraintRules.is_lab_subject(s_code, s_type) or self.is_idp_subject(s_code, s_type, s_item.get("name", "")):
                                    continue
                                s_needed = int(s_item.get("total_slots_needed") or s_item.get("required_slots") or s_item.get("slots_needed") or 0)
                                if g_room and not self.is_self_directed_subject(s_type, s_code, s_item.get("name", "")):
                                    combined_group_rooms[(s_sid, sub_id)].add(str(g_room))
                                if p_type == s_type and p_needed > 0 and p_needed == s_needed:
                                    combined_secondary_map.add((s_sid, sub_id))
                                    combined_sync_pairs.append((p_sid, sub_id, s_sid, sub_id))

        # Ensure every transitive equivalence class in combined_sync_pairs has
        # exactly ONE primary root so overlapping directives (e.g. COMB_09 +
        # COMB_15) do not leave two synced primaries colliding in HC-01/HC-02.
        if combined_sync_pairs:
            from .dsu_cohorts import cohort_root, link_to_primary

            sync_parent: Dict[Tuple[Any, Any], Tuple[Any, Any]] = {}
            for p_sid, p_sub_id, s_sid, s_sub_id in combined_sync_pairs:
                primary, secondary = (p_sid, p_sub_id), (s_sid, s_sub_id)
                sync_parent.setdefault(primary, primary)
                sync_parent.setdefault(secondary, secondary)
                link_to_primary(sync_parent, primary, secondary)

            for node in list(sync_parent.keys()):
                root = cohort_root(sync_parent, node)
                if node != root:
                    combined_secondary_map.add(node)
                else:
                    combined_secondary_map.discard(node)
            try:
                from app.observability.solver_trace_hooks import record_dsu_cohort_merge

                record_dsu_cohort_merge(pairs_count=len(combined_sync_pairs))
            except Exception:
                pass

        # Propagate room sets across synchronized legacy partners so overlapping
        # directives (e.g., COMB_09 + COMB_15 or COMB_05 + COMB_16) never lock
        # two synced sections into disjoint room pools.
        if combined_sync_pairs and combined_group_rooms:
            changed = True
            while changed:
                changed = False
                for p_sid, p_sub_id, s_sid, s_sub_id in combined_sync_pairs:
                    if (p_sid, p_sub_id) in combined_group_capacity or (s_sid, s_sub_id) in combined_group_capacity:
                        continue
                    p_rooms = combined_group_rooms.get((p_sid, p_sub_id), set())
                    s_rooms = combined_group_rooms.get((s_sid, s_sub_id), set())
                    merged_rooms = p_rooms | s_rooms
                    if merged_rooms and (merged_rooms != p_rooms or merged_rooms != s_rooms):
                        combined_group_rooms[(p_sid, p_sub_id)] = set(merged_rooms)
                        combined_group_rooms[(s_sid, s_sub_id)] = set(merged_rooms)
                        changed = True

        # Index predetermined locked slot assignments (e.g., from partner combined cohorts in earlier stages)
        locked_by_sec_sub: Dict[Tuple[Any, Any], List[Dict[str, Any]]] = defaultdict(list)
        if locked_slot_assignments:
            for item in locked_slot_assignments:
                s_target = item.get("section_id")
                sub_code = str(item.get("subject_code") or "").strip().upper()
                sub_name = str(item.get("subject_name") or "").strip().upper()
                sub_id_raw = str(item.get("subject_id") or "").strip()

                resolved_sids = set()
                s_norm = str(s_target).strip().upper() if s_target is not None else ""
                if s_target in sec_by_id:
                    resolved_sids.add(s_target)
                elif (type(s_target) is int or s_norm.isdigit()) and s_norm in sec_record_id_to_solver_id:
                    resolved_sids.add(sec_record_id_to_solver_id[s_norm])
                elif s_norm:
                    resolved_alias = _resolve_unique_sec_alias(s_norm, "locked_slot_assignments")
                    if resolved_alias is None and s_norm.endswith("-A"):
                        resolved_alias = _resolve_unique_sec_alias(s_norm.replace("-A", ""), "locked_slot_assignments")
                    if resolved_alias is not None:
                        resolved_sids.add(resolved_alias)

                base_target_code = self.get_base_subject_code(sub_code)
                item_type = str(item.get("entry_type") or item.get("subject_type") or ("P" if "(P)" in sub_code else ("T" if "(T)" in sub_code else "L"))).upper()
                is_exact_lock = bool(item.get("policy_exact_binding"))
                if not is_exact_lock and item_type in ("P", "LAB", "IDP"):
                    continue
                for rsid in resolved_sids:
                    matched_for_sec: Set[Any] = set()
                    for ss in sec_subjs_by_sec.get(rsid, []):
                        ss_c = str(ss.get("subject_code", "")).strip().upper()
                        ss_n = str(ss.get("subject_name", "")).strip().upper()
                        ss_id = str(ss.get("subject_id") or ss.get("id") or "")
                        ss_base = self.get_base_subject_code(ss_c)
                        ss_type = str(ss.get("subject_type") or ("P" if "(P)" in ss_c else ("T" if "(T)" in ss_c else "L"))).upper()
                        same_modality = (
                            (item_type in ("P", "LAB") and ss_type in ("P", "LAB"))
                            or (item_type == "T" and ss_type == "T")
                            or (item_type not in ("P", "LAB", "T") and ss_type not in ("P", "LAB", "T"))
                        )
                        if not same_modality:
                            continue
                        if (sub_id_raw and sub_id_raw == ss_id) or (sub_code and sub_code == ss_c) or (sub_name and sub_name == ss_n):
                            matched_for_sec.add(ss.get("subject_id") or ss.get("id"))
                        elif base_target_code and ss_base and base_target_code == ss_base:
                            matched_for_sec.add(ss.get("subject_id") or ss.get("id"))
                    for rsubid in matched_for_sec:
                        locked_by_sec_sub[(rsid, rsubid)].append(item)

        # Propagate locks symmetrically across legacy intra-stage synced partners
        # ONLY (never across exact policy_exact_binding pairs, and never overwrite
        # existing locks) so a prior-stage lock on one legacy section does not
        # have its partner's matching (room, slot) blocked by norm_blocked_rooms.
        if combined_sync_pairs and locked_by_sec_sub:
            sync_adj: Dict[Tuple[Any, Any], Set[Tuple[Any, Any]]] = defaultdict(set)
            for p_sid, p_sub_id, s_sid, s_sub_id in combined_sync_pairs:
                if (p_sid, p_sub_id) in combined_group_capacity or (s_sid, s_sub_id) in combined_group_capacity:
                    continue
                sync_adj[(p_sid, p_sub_id)].add((s_sid, s_sub_id))
                sync_adj[(s_sid, s_sub_id)].add((p_sid, p_sub_id))
            propagated_changed = True
            while propagated_changed:
                propagated_changed = False
                for node_a, neighbors in sync_adj.items():
                    locks_a = locked_by_sec_sub.get(node_a)
                    if not locks_a:
                        continue
                    for node_b in neighbors:
                        if locked_by_sec_sub.get(node_b):
                            continue
                        for lk in locks_a:
                            cloned = dict(lk)
                            cloned["section_id"] = node_b[0]
                            cloned["subject_id"] = node_b[1]
                            locked_by_sec_sub[node_b].append(cloned)
                        propagated_changed = True

        def _build_interruption(phase: str) -> Optional[Dict[str, Any]]:
            cancelled = callable(cancel_check) and cancel_check()
            if not cancelled and not _deadline.is_expired(reserve_seconds=0.0):
                return None
            return {
                "status": "CANCELLED" if cancelled else "TIMEOUT",
                "optimality_scope": "NONE", "objective_contract_honored": False,
                "runtime_seconds": time.perf_counter() - start_perf_counter,
                "hard_violations": 0, "soft_violations": 0,
                "entries_count": 0, "entries": [], "schedule": [],
                "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                "completion_rate": 0.0, "is_complete": False, "demand_report": None,
                "solver_diagnostics": {"phase": phase, "cancelled": bool(cancelled),
                                       "deadline_exhausted_before_cpsat": not cancelled},
                **({} if cancelled else {"deadline_exhausted_phase": phase}),
            }

        sec_has_minors_scope: bool = False
        sec_has_counselling: bool = False
        for sec in sections:
            if interrupted := _build_interruption("variable_construction"):
                return interrupted
            s_id = sec["id"]
            y_lvl = sec.get("year_level")
            s_id_str = str(sec.get("name") or s_id).upper()

            # Rule Y-04 / 12: Skip full internship semesters with zero scheduled academic classes (e.g. II MTECH DS)
            if sec.get("is_internship_semester") or (len(sec_subjs_by_sec.get(s_id, [])) == 0 and ("MTECH" in s_id_str or "INTERN" in s_id_str)):
                continue

            parsed_yr = self._parse_section_year(sec, s_id)
            is_fourth_year = parsed_yr == 4
            is_third_year = parsed_yr == 3
            is_second_year = parsed_yr == 2
            sec_subjs = sec_subjs_by_sec.get(s_id, [])
            sec_has_minors_scope = any(
                self.is_minors_subject(
                    item.get("subject_code"), item.get("subject_type"), item.get("name") or item.get("subject_name")
                )
                for item in sec_subjs
            )
            sec_has_slel = any(
                self.is_sl_subject(str(item.get("subject_code", "")), str(item.get("subject_type", "L")), str(item.get("name", "")))
                for item in sec_subjs
            )
            sec_slel_hours = sum(
                int(item.get("total_slots_needed") or item.get("required_slots") or item.get("slots_needed") or 0)
                for item in sec_subjs
                if self.is_sl_subject(str(item.get("subject_code", "")), str(item.get("subject_type", "L")), str(item.get("name", "")))
            )

            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                sub_type = str(ss.get("subject_type", "L")).strip().upper()
                sub_code = str(ss.get("subject_code", "")).strip().upper()
                sub_name = ss.get("name") or ss.get("subject_name", "")
                is_self_directed = self.is_self_directed_subject(sub_type, sub_code, sub_name)
                is_counselling = self.is_counselling_subject(sub_code, sub_type, sub_name)
                is_library = self.is_library_subject(sub_code, sub_type, sub_name)
                is_idp = self.is_idp_subject(sub_code, sub_type, sub_name)
                is_lab = ConstraintRules.is_lab_subject(sub_code, sub_type) and not is_self_directed
                raw_subject_demand = (
                    ss.get("total_slots_needed")
                    if ss.get("total_slots_needed") is not None
                    else ss.get("required_slots")
                    if ss.get("required_slots") is not None
                    else ss.get("slots_needed")
                )
                if is_dynamic_calendar and is_library and (
                    type(raw_subject_demand) is not int or raw_subject_demand < 0
                ):
                    raise ValueError(
                        f"Dynamic-calendar Library component {sub_id} lacks a recorded non-negative weekly demand."
                    )
                try:
                    subject_demand = int(raw_subject_demand or 0)
                except (TypeError, ValueError):
                    subject_demand = 0
                if is_dynamic_calendar and is_library and subject_demand > 0 and not (
                    isinstance(ss.get("policy_library_allowed_days"), list)
                    and isinstance(ss.get("policy_library_allowed_periods"), list)
                ) and not bool(getattr(self.config, "provisional_class_coverage", False)):
                    raise ValueError(
                        f"Dynamic-calendar Library demand for {sub_id} lacks approved allowed-day/period annotations."
                    )
                policy_sl_slots = ss.get("policy_sl_allowed_slots")
                if (
                    is_dynamic_calendar
                    and self.is_sl_subject(sub_code, sub_type, sub_name)
                    and (is_third_year or is_fourth_year)
                    and not isinstance(policy_sl_slots, list)
                    and not bool(getattr(self.config, "provisional_class_coverage", False))
                ):
                    raise ValueError(
                        f"Dynamic-calendar Year-{parsed_yr} SL/EL demand for {sub_id} lacks approved allowed-slot annotations."
                    )

                if is_self_directed:
                    room_pool = [self.VIRTUAL_LIB_ROOM]
                else:
                    # Dual-use venues: All physical department rooms can act as both laboratories and normal classrooms
                    room_pool = [r for r in rooms if r.get("id") != self.VIRTUAL_LIB_ROOM["id"]]

                _baseline_rooms = list(rooms)
                if is_self_directed:
                    _baseline_rooms.append(self.VIRTUAL_LIB_ROOM)
                _selected_room_ids = {str(r.get("id")) for r in room_pool}
                _eligibility_removed = [
                    r for r in _baseline_rooms if str(r.get("id")) not in _selected_room_ids
                ]
                p08_component_key = p08_domains.begin_component(
                    s_id, sub_id, sub_type, len(_baseline_rooms), len(usable_slots)
                )
                p08_domains.exclude_rooms(
                    p08_component_key, "activity_room_pool_eligibility",
                    len(_eligibility_removed) * len(usable_slots),
                    [r.get("id") for r in _eligibility_removed],
                )

                # Upfront capacity & type pruning (HC-05 & HC-06)
                if not is_self_directed:
                    raw_sec_cap = sec.get("student_count") if sec.get("student_count") is not None else sec.get("strength")
                    sec_capacity = self._recorded_positive_capacity(raw_sec_cap)
                    if sec_capacity is None:
                        raise ValueError(f"Section {sec.get('name') or s_id!r} has no valid recorded strength.")
                    sec_capacity = max(sec_capacity, combined_group_capacity.get((s_id, sub_id), 0))
                    compat_pool = [
                        r for r in room_pool
                        if ConstraintRules.is_room_compatible(
                            sub_type,
                            r.get("room_type", "classroom"),
                            r.get("code") or str(r.get("id")),
                            sub_code,
                        )
                        and is_room_eligible_for_profile(
                            section_id=s_id,
                            section_record_id=sec.get("section_record_id"),
                            subject_id=sub_id,
                            room=r,
                            section_strength=sec_capacity,
                            room_profiles=eff_room_profiles,
                            section_profiles=eff_section_profiles,
                            subject_profiles=eff_subject_profiles,
                            section_batches=eff_section_batches,
                            raw_subject_id=ss.get("_raw_subject_id") or ss.get("subject_record_id"),
                        )
                    ]
                    removed_rooms = [r for r in room_pool if r not in compat_pool]
                    p08_domains.exclude_rooms(
                        p08_component_key, "capacity_or_venue_type_compatibility",
                        len(removed_rooms) * len(usable_slots), [r.get("id") for r in removed_rooms],
                    )
                    room_pool = compat_pool

                # Legacy cohort directives designate rooms for theory/tutorials
                # only. Exact P02 TAS bindings carry a required physical room
                # for every modality, including practical components.
                designated_grp_rooms = combined_group_rooms.get((s_id, sub_id))
                exact_tas_binding = (s_id, sub_id) in combined_group_capacity
                if designated_grp_rooms and (not is_lab or exact_tas_binding):
                    canon_desig_set = {
                        ConstraintRules.canonical_room_code(str(dr))
                        for dr in designated_grp_rooms
                    }
                    raw_desig_upper = {str(dr).upper() for dr in designated_grp_rooms}
                    designated_pool = [
                        r for r in room_pool
                        if ConstraintRules.canonical_room_code(str(r.get("code", ""))) in canon_desig_set
                        or str(r.get("id", "")).upper() in raw_desig_upper
                    ]
                    if exact_tas_binding and not designated_pool:
                        raise ValueError(
                            f"Exact TAS component {s_id}/{sub_id} requires room {', '.join(sorted(designated_grp_rooms))}, "
                            "but that room is not present in the compatible candidate pool"
                        )
                    if designated_pool:
                        # If a prior hierarchical stage already locked this partner's
                        # room/slot via locked_slot_assignments, never strip that
                        # locked room from a legacy (non-exact) combined component.
                        if not exact_tas_binding and locked_by_sec_sub.get((s_id, sub_id)):
                            locked_room_tokens = {
                                str(lk.get("room_id") or "").strip().upper()
                                for lk in locked_by_sec_sub[(s_id, sub_id)]
                                if lk.get("room_id")
                            }
                            locked_canon_tokens = {
                                ConstraintRules.canonical_room_code(tok)
                                for tok in locked_room_tokens
                            }
                            for r in room_pool:
                                rc_u = str(r.get("code") or "").strip().upper()
                                ri_u = str(r.get("id") or "").strip().upper()
                                rc_c = ConstraintRules.canonical_room_code(rc_u)
                                if (rc_u in locked_room_tokens or ri_u in locked_room_tokens or rc_c in locked_canon_tokens) and r not in designated_pool:
                                    designated_pool.append(r)
                        removed_rooms = [r for r in room_pool if r not in designated_pool]
                        p08_domains.exclude_rooms(
                            p08_component_key, "designated_combined_cohort_room",
                            len(removed_rooms) * len(usable_slots), [r.get("id") for r in removed_rooms],
                        )
                        room_pool = designated_pool

                # Order large theory pools by fit without dropping exchange
                # partners. Equal block counts can hide different free slots.
                if (
                    not is_self_directed
                    and not is_lab
                    and not is_idp
                    and not designated_grp_rooms
                    and ss.get("policy_allowed_room_codes") is None
                    and (getattr(self.config, "total_sections", 0) or 0) > 15
                    and len(room_pool) > 8
                ):
                    sub_lock_items = locked_by_sec_sub.get((s_id, sub_id), [])
                    locked_raw_tokens = {
                        str(lk.get("room_id") or "").strip().upper()
                        for lk in sub_lock_items if lk.get("room_id")
                    }
                    locked_canon_tokens = {
                        ConstraintRules.canonical_room_code(tok)
                        for tok in locked_raw_tokens if tok
                    }
                    pinned_locked_rooms: List[Dict[str, Any]] = []
                    unlocked_candidates: List[Dict[str, Any]] = []
                    for r in room_pool:
                        rc_u = str(r.get("code") or "").strip().upper()
                        ri_u = str(r.get("id") or "").strip().upper()
                        rc_c = ConstraintRules.canonical_room_code(rc_u)
                        if rc_u in locked_raw_tokens or ri_u in locked_raw_tokens or rc_c in locked_canon_tokens:
                            pinned_locked_rooms.append(r)
                        else:
                            unlocked_candidates.append(r)

                    anchor_code = get_section_anchor_room(s_id_str)
                    canon_anchor = ConstraintRules.canonical_room_code(anchor_code) if anchor_code else ""
                    room_block_counts = {}
                    for r in unlocked_candidates:
                        rk_c = ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id")))
                        rk_u = str(r.get("id") or "").strip().upper()
                        room_block_counts[r.get("id")] = sum(
                            1 for br_k, _ in norm_blocked_rooms if br_k in (rk_c, rk_u)
                        )
                    top_unlocked = sorted(
                        unlocked_candidates,
                        key=lambda r: (
                            0 if (canon_anchor and ConstraintRules.canonical_room_code(str(r.get("code") or "")) == canon_anchor) else 1,
                            room_block_counts.get(r.get("id"), 0),
                            abs((self._recorded_positive_capacity(r.get("capacity")) or 0) - sec_capacity),
                            str(r.get("code") or r.get("id")),
                        ),
                    )
                    room_pool = pinned_locked_rooms + top_unlocked

                # Extract faculty assignments for this subject
                # Distinguish Lead Faculty (primary instructor, hard non-overlap)
                # from Teaching Assistants / co-faculty (secondary support, non-blocking)
                lead_fac: Optional[str] = None
                raw_fname = (
                    ss.get("faculty_name")
                    or ss.get("faculty")
                    or ss.get("facultyName")
                    or ss.get("faculty_id")
                )
                if raw_fname and str(raw_fname).strip():
                    rf_u = str(raw_fname).strip().upper()
                    if rf_u not in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "--", ""):
                        lead_fac = str(raw_fname).strip()

                ta_facs: Set[str] = set()
                for co in (ss.get("co_faculty") or []):
                    if co and str(co).strip():
                        co_u = str(co).strip().upper()
                        if co_u not in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "--", ""):
                            if not lead_fac:
                                lead_fac = str(co).strip()
                            elif str(co).strip() != lead_fac:
                                ta_facs.add(str(co).strip())

                for co in (ss.get("facultyNames") or []):
                    if co and str(co).strip():
                        co_u = str(co).strip().upper()
                        if co_u not in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "--", ""):
                            if not lead_fac:
                                lead_fac = str(co).strip()
                            elif str(co).strip() != lead_fac:
                                ta_facs.add(str(co).strip())

                if not lead_fac and not is_self_directed:
                    base_sub_code = self.get_base_subject_code(sub_code)
                    for f_name, codes in faculty_subject_map.items():
                        codes_set = set(codes)
                        codes_base_set = {self.get_base_subject_code(c) for c in codes}
                        if sub_code in codes_set or base_sub_code in codes_base_set:
                            lead_fac = f_name
                            break

                ss_facs: Set[str] = set()
                if lead_fac and lead_fac.strip().upper() not in self._PLACEHOLDER_FACULTY:
                    ss_facs.add(lead_fac)
                for ta in ta_facs:
                    if ta and ta.strip() and ta.strip().upper() not in self._PLACEHOLDER_FACULTY:
                        ss_facs.add(ta.strip())
                for co in (ss.get("co_faculty") or []):
                    co_s = str(co).strip() if co is not None else ""
                    if co_s and co_s.upper() not in self._PLACEHOLDER_FACULTY:
                        ss_facs.add(co_s)
                for co in (ss.get("facultyNames") or []):
                    co_s = str(co).strip() if co is not None else ""
                    if co_s and co_s.upper() not in self._PLACEHOLDER_FACULTY:
                        ss_facs.add(co_s)

                for t in usable_slots:
                    t_id = t["id"]
                    t_day = self._canon_day(t.get("day", "MON"))
                    t_p = int(t.get("period") or 1)

                    required_shift = section_shift_by_id.get(s_id)
                    slot_shift = str(t.get("shift_id") or "REGULAR").strip().upper()
                    if required_shift and slot_shift and slot_shift != required_shift:
                        p08_domains.exclude_slot(p08_component_key, "section_shift_calendar", t, len(room_pool))
                        continue

                    unavailable_faculty = False
                    if not is_self_directed:
                        for faculty_name in ss_facs:
                            faculty_key = re.sub(r"[^A-Z0-9]", "", str(faculty_name).upper())
                            availability_days = _faculty_calendar_for_section(faculty_key, s_id, slot_shift)
                            if availability_days is not None and t_day in availability_days:
                                day_rule = availability_days[t_day]
                                # Lists/sets are legacy allow-lists. State maps
                                # leave unspecified periods at standard availability.
                                if isinstance(day_rule, set) and t_p not in day_rule:
                                    unavailable_faculty = True
                                    break
                                if isinstance(day_rule, dict) and day_rule.get(t_p) == "UNAVAILABLE":
                                    unavailable_faculty = True
                                    break
                    if unavailable_faculty:
                        p08_domains.exclude_slot(p08_component_key, "faculty_availability", t, len(room_pool))
                        continue

                    # The subject/cohort windows below are explicit VFSTR
                    # academic-policy defaults (SL/EL, Honors, Library,
                    # counselling, leadership, Saturday rules), not properties
                    # inferred from a calendar. Only general continuity and
                    # fatigue windows are derived from dynamic topology; a
                    # non-VFSTR policy must replace these coordinate rules in
                    # its approved policy profile before generation.

                    # Domain Pruning 1: legacy VFSTR HC-08 lab duration/lunch guard.
                    # On dynamic calendars, break-free contiguity is enforced by
                    # sec_topology.valid_lab_starts_by_day(span=effective_c_slots).
                    if is_lab and not is_dynamic_calendar:
                        c_slots = int(ss.get("continuous_slots", 2) or 2)
                        if c_slots >= 3 and t_p in (1, 2):
                            p08_domains.exclude_slot(p08_component_key, "long_practical_period_1_2_guard", t, len(room_pool))
                            continue

                    # Domain Pruning 2: Minors/Honors Global Slot Protection (parameterized from HC-09 config)
                    mh_cfg = minors_honors_policy
                    mh_days = set(mh_cfg.get("days", ["WED", "THU"]))
                    mh_periods = set(mh_cfg.get("periods", [7, 8]))
                    is_minors_sub = self.is_minors_subject(sub_code, sub_type, ss.get("name", ""))
                    if mh_cfg.get("applicable", True):
                        if is_minors_sub:
                            if not (t_day in mh_days and t_p in mh_periods):
                                p08_domains.exclude_slot(p08_component_key, "minors_honors_window", t, len(room_pool))
                                continue
                        elif (
                            (
                                sec_has_minors_scope
                                if effective_minors_scope_mode == "section_enrollment"
                                else has_minors_scope
                            )
                            and t_day in mh_days
                            and t_p in mh_periods
                        ):
                            # Non-minors cannot displace Minors cohort slots for sections in minors scope
                            p08_domains.exclude_slot(p08_component_key, "protected_minors_honors_cohort_slot", t, len(room_pool))
                            continue

                    # Domain Pruning 3: Open Elective (OE) Never First Rule & SL/EL Invariants
                    is_oe = self.is_oe_subject(sub_code, sub_type, ss.get("name", ""))
                    is_slel = self.is_sl_subject(sub_code, sub_type, ss.get("name", ""))
                    policy_sl_slots = ss.get("policy_sl_allowed_slots")
                    has_policy_sl_window = isinstance(policy_sl_slots, list)
                    if is_slel and isinstance(policy_sl_slots, list):
                        allowed_coordinates = {
                            (str(item.get("day", "")).strip().upper()[:3], item.get("period"))
                            for item in policy_sl_slots if isinstance(item, dict)
                        }
                        if (t_day[:3].upper(), t_p) not in allowed_coordinates:
                            p08_domains.exclude_slot(p08_component_key, "approved_year_scoped_sl_window", t, len(room_pool))
                            continue

                    # Rule: Open Elective (OE) classes must NOT come first (Period 1 strictly banned)
                    if t_p == 1 and (is_oe or not ConstraintRules.check_oe_sl_not_first_period(
                        t_p, sub_code, sub_type, is_4th_year=is_fourth_year,
                        section_name=s_id_str, day=t_day
                    )):
                        p08_domains.exclude_slot(p08_component_key, "open_elective_period_1_ban", t, len(room_pool))
                        continue

                    is_senior = is_fourth_year or ConstraintRules.is_blank_morning_cohort(s_id_str)
                    is_named_exception = ConstraintRules.is_named_blank_morning_exception(s_id_str, t_day, t_p, sub_code)

                    if is_named_exception and not is_senior:
                        pass  # Exception whitelist (e.g. IV DS Thursday Period 1 TSAF): allowed
                    elif is_senior:
                        if is_slel:
                            if not is_dynamic_calendar and not has_policy_sl_window:
                                # Preserve compatibility for legacy callers; approved
                                # year-scoped windows are enforced above from the P02 annotation.
                                year4_sl_allowed = t_p in (1, 2) if is_fourth_year else (
                                    t_p in (1, 2) or (t_day in ("SAT", "SATURDAY") and t_p in (6, 7, 8))
                                )
                                if not year4_sl_allowed:
                                    p08_domains.exclude_slot(p08_component_key, "fourth_year_sl_el_hc10_window", t, len(room_pool))
                                    continue
                        else:
                            # HC-10: Senior Morning Blank / SL Protection
                            # In dynamic-calendar multi-institution mode, an allowed SL window
                            # never implies exclusive reservation of those coordinates; only
                            # enforce the P1-P2 regular-subject ban when explicitly reserved.
                            sec_reserves_morning_sl = any(
                                item.get("policy_sl_exclusive") is True
                                for item in sec_subjs
                            )
                            enforce_senior_morning_ban = (not is_dynamic_calendar) or sec_reserves_morning_sl
                            try:
                                composite_period_span = int(t.get("coordinate_span") or 1)
                            except (TypeError, ValueError):
                                composite_period_span = 1
                            composite_lab_window = (
                                composite_period_span == 2
                                and (is_lab or is_idp)
                            )
                            if enforce_senior_morning_ban and t_p in (1, 2) and not composite_lab_window:
                                p08_domains.exclude_slot(p08_component_key, "fourth_year_regular_subject_morning_ban", t, len(room_pool))
                                continue
                    else:
                        # Legacy compatibility: non-4th year SL banned in P1-P4 when not dynamic-calendar.
                        if not is_dynamic_calendar and is_slel and not has_policy_sl_window and t_p in (1, 2, 3, 4):
                            p08_domains.exclude_slot(p08_component_key, "second_or_third_year_sl_el_afternoon_window", t, len(room_pool))
                            continue

                    # Domain Pruning 4: 2nd Year Teaching Slot Protection (Period 7 allowed as per V7 empirical baseline)
                    # Period 8 is handled via soft SC-12 quiet hour objective


                    # Domain Pruning 5: HC-11 Leadership Morning Exclusion
                    # Deans, HoDs, Senior Profs must not teach P1-P2
                    if t_p in (1, 2) and ss_facs:
                        is_leader_teaching = any(
                            ConstraintRules.is_leadership_faculty(f)
                            or (leadership_faculty_names and (
                                ConstraintRules.normalize_string(f) in leadership_faculty_names
                                or any(lead in ConstraintRules.normalize_string(f) for lead in leadership_faculty_names)
                            ))
                            for f in ss_facs
                        )
                        if is_leader_teaching:
                            p08_domains.exclude_slot(p08_component_key, "leadership_faculty_period_1_2_ban", t, len(room_pool))
                            continue

                    # Domain Pruning 6: HC-15 Mentoring & Counselling Lock (approved policy coordinate or legacy fallback)
                    sec_has_counselling = any(
                        self.is_counselling_subject(item.get("subject_code"), item.get("subject_type"), item.get("name"))
                        for item in sec_subjs
                    )
                    is_counselling = self.is_counselling_subject(sub_code, sub_type, ss.get("name", ""))
                    policy_c_day = ss.get("policy_counselling_day") or next(
                        (item.get("policy_counselling_day") for item in sec_subjs if item.get("policy_counselling_day")),
                        None,
                    )
                    policy_c_period = ss.get("policy_counselling_period") or next(
                        (item.get("policy_counselling_period") for item in sec_subjs if item.get("policy_counselling_period") is not None),
                        None,
                    )
                    try:
                        from app.services.constraint_context_service import ConstraintContextService
                        _hc15_rule = ConstraintContextService.get_constraint_rule("HC-15")
                    except Exception:
                        _hc15_rule = None
                    hc15_params = (
                        (_hc15_rule.get("parameters") or {})
                        if (_hc15_rule and _hc15_rule.get("is_active", False))
                        else {}
                    )
                    if policy_c_day and isinstance(policy_c_period, int) and not isinstance(policy_c_period, bool):
                        hc15_day: Optional[str] = str(policy_c_day).strip().upper()[:3]
                        hc15_period: Optional[int] = int(policy_c_period)
                    elif not is_dynamic_calendar:
                        hc15_day = str(hc15_params.get("day", "WED")).strip().upper()[:3] if hc15_params else "WED"
                        hc15_period = int(hc15_params.get("period", 5)) if hc15_params else 5
                    elif hc15_params and hc15_params.get("day") and hc15_params.get("period") is not None:
                        hc15_day = str(hc15_params["day"]).strip().upper()[:3]
                        hc15_period = int(hc15_params["period"])
                    else:
                        hc15_day, hc15_period = None, None
                    enforce_universal_hc15 = hc15_day is not None and hc15_period is not None and (
                        (not is_dynamic_calendar) or bool(hc15_params) or bool(policy_c_day)
                    )
                    if is_counselling and hc15_day is not None and hc15_period is not None:
                        if not (t_day == hc15_day and t_p == hc15_period):
                            p08_domains.exclude_slot(p08_component_key, "counselling_approved_window_lock", t, len(room_pool))
                            continue
                    elif enforce_universal_hc15 and t_day == hc15_day and t_p == hc15_period and not (
                        self.is_library_subject(sub_code, sub_type, ss.get("name", ""))
                        or any(k in sub_code for k in ("CRT", "IIC", "ADVISORY", "COUNSELL", "COUNSEL"))
                    ):
                        p08_domains.exclude_slot(p08_component_key, "universally_locked_wednesday_period_5_counselling", t, len(room_pool))
                        continue

                    # Domain Pruning 8: HC-14 & Micro-Pattern 6 Library Study Hours Architecture
                    is_library = self.is_library_subject(sub_code, sub_type, ss.get("name", ""))
                    if is_library:
                        policy_days = ss.get("policy_library_allowed_days")
                        policy_periods = ss.get("policy_library_allowed_periods")
                        if isinstance(policy_days, list) and isinstance(policy_periods, list):
                            normalized_days = {str(day).strip().upper()[:3] for day in policy_days}
                            if any(type(period) is not int or period <= 0 for period in policy_periods):
                                raise ValueError(f"Approved Library window for {sub_id} contains an invalid period.")
                            normalized_periods = set(policy_periods)
                            if not normalized_days or not normalized_periods:
                                raise ValueError(f"Approved Library window for {sub_id} is empty.")
                            if t_day[:3].upper() not in normalized_days or t_p not in normalized_periods:
                                p08_domains.exclude_slot(p08_component_key, "approved_library_policy_window", t, len(room_pool))
                                continue
                        elif not is_dynamic_calendar:
                            # Legacy compatibility restrictions apply only in non-dynamic mode
                            # without an approved Library annotation.
                            if is_third_year or is_fourth_year:
                                p08_domains.exclude_slot(p08_component_key, "library_excluded_for_year_3_or_4", t, len(room_pool))
                                continue
                            if t_p in (1, 2, 6, 7, 8):
                                p08_domains.exclude_slot(p08_component_key, "library_banned_outside_midday", t, len(room_pool))
                                continue
                            if is_second_year and (t_day[:3] != "WED" or t_p not in (3, 4, 5)):
                                p08_domains.exclude_slot(p08_component_key, "hc14_year2_library_wednesday_p3_p5", t, len(room_pool))
                                continue

                    # Domain Pruning 9: Legacy Saturday afternoon regular theory limit (P6-P7).
                    # SAT/P8 is governed only by approved SAT_P8 policy.
                    if not is_dynamic_calendar and t_day in ("SAT", "SATURDAY") and t_p in (6, 7) and sub_type in ("L", "T"):
                        is_sat_special = is_slel or any(k in sub_code for k in ("CRT", "PROJECT", "IDP", "TRAINING", "SL"))
                        if not is_sat_special and not is_second_year:
                            p08_domains.exclude_slot(p08_component_key, "saturday_afternoon_regular_theory_ban", t, len(room_pool))
                            continue

                    is_combined_secondary = (s_id, sub_id) in combined_secondary_map
                    sub_locks = locked_by_sec_sub.get((s_id, sub_id), [])
                    sub_needed_count = int(
                        ss.get("total_slots_needed")
                        or ss.get("required_slots")
                        or ss.get("slots_needed")
                        or 0
                    )
                    distinct_lock_slots = {
                        (
                            str(lk.get("day") or "").strip().upper(),
                            int(lk.get("period")) if str(lk.get("period") or "").strip().isdigit() else -1,
                            str(lk.get("slot_id") or "").strip().upper(),
                        )
                        for lk in sub_locks
                    }
                    is_partial_lock_subset = bool(sub_locks) and 0 < len(distinct_lock_slots) < sub_needed_count
                    t_matches_any_lock = False
                    if sub_locks:
                        t_u_chk = str(t_id).strip().upper()
                        slot_day_p_chk = f"{t_day}_{t_p}".upper()
                        for lk in sub_locks:
                            lk_slot = str(lk.get("slot_id") or "").strip().upper()
                            lk_day = str(lk.get("day") or "").strip().upper()
                            try:
                                lk_p = int(lk.get("period")) if lk.get("period") is not None else -1
                            except Exception:
                                lk_p = -1
                            if (
                                (lk_slot and lk_slot in (t_u_chk, slot_day_p_chk))
                                or (lk_day and lk_p > 0 and lk_day == t_day and lk_p == t_p)
                            ):
                                t_matches_any_lock = True
                                break
                    for r in room_pool:
                        r_id = r["id"]
                        r_u = str(r_id).strip().upper()
                        t_u = str(t_id).strip().upper()
                        r_code_u = str(r.get("code") or r_id).strip().upper()
                        slot_day_p = f"{t_day}_{t_p}".upper()

                        policy_room_codes = ss.get("policy_allowed_room_codes")
                        if policy_room_codes is not None and not any(
                            self.is_room_code_match(r_code_u, str(code)) for code in policy_room_codes
                        ):
                            p08_domains.exclude_room_slot(p08_component_key, "approved_gpu_room_policy", t, r_id)
                            continue

                        is_locked_match = False
                        if sub_locks and (exact_tas_binding or not is_partial_lock_subset or t_matches_any_lock):
                            for lock in sub_locks:
                                l_room = str(lock.get("room_id") or "").strip().upper()
                                l_slot = str(lock.get("slot_id") or "").strip().upper()
                                l_day = str(lock.get("day") or "").strip().upper()
                                l_p = lock.get("period")
                                try:
                                    l_p_int = int(l_p) if l_p is not None else -1
                                except Exception:
                                    l_p_int = -1
                                r_match = (
                                    l_room == r_u
                                    or l_room == r_code_u
                                    or l_room == ConstraintRules.normalize_string(r_code_u)
                                    or l_room.replace("-", "") == r_code_u.replace("-", "")
                                    or (ConstraintRules.canonical_room_code(l_room) and ConstraintRules.canonical_room_code(l_room) == ConstraintRules.canonical_room_code(r_code_u))
                                )
                                t_match = (
                                    (l_slot and l_slot == t_u)
                                    or (l_day and l_p_int > 0 and l_day == t_day and l_p_int == t_p)
                                    or (l_slot and l_slot == slot_day_p)
                                )
                                if r_match and t_match:
                                    is_locked_match = True
                                    break
                            if not is_locked_match:
                                p08_domains.exclude_room_slot(p08_component_key, "locked_assignment_room_or_slot_mismatch", t, r_id)
                                continue
                            if not is_lab and not is_idp:
                                is_r_blocked = False
                                fac_blocked = False
                                is_combined_secondary = True
                            else:
                                is_r_blocked = False
                                fac_blocked = False
                        else:
                            check_span = 1 if (is_idp or is_lab) else min(2, max(1, int(ss.get("continuous_slots", 1) or 1)))
                            check_coords = [
                                (
                                    str(_section_slot(s_id, t_day, t_p + off) or slot_day_p).strip().upper(),
                                    f"{t_day}_{t_p + off}".upper(),
                                )
                                for off in range(check_span)
                            ]
                            # Check whether room is blocked at any occupied slot in span
                            is_r_blocked = False
                            if norm_blocked_rooms:
                                canon_r = ConstraintRules.canonical_room_code(r_code_u)
                                if any(
                                    (r_u, c_t) in norm_blocked_rooms
                                    or (r_code_u, c_t) in norm_blocked_rooms
                                    or (canon_r, c_t) in norm_blocked_rooms
                                    or (r_u, c_dp) in norm_blocked_rooms
                                    or (r_code_u, c_dp) in norm_blocked_rooms
                                    or (canon_r, c_dp) in norm_blocked_rooms
                                    for c_t, c_dp in check_coords
                                ):
                                    is_r_blocked = True

                            if r_id != self.VIRTUAL_LIB_ROOM["id"] and is_r_blocked:
                                p08_domains.exclude_room_slot(p08_component_key, "room_blocked_at_slot", t, r_id)
                                continue

                            # Check whether faculty is blocked at any occupied slot in span
                            fac_blocked = False
                            if norm_blocked_facs and ss_facs:
                                for f_cand in ss_facs:
                                    if not f_cand:
                                        continue
                                    fc_str = f_cand.strip().upper()
                                    if fc_str.startswith("FACULTY (") or fc_str.startswith("MENTOR (") or fc_str == "VIRTUAL":
                                        continue
                                    # Guard: Do NOT block timeslots on section names erroneously in faculty fields
                                    if any(fc_str.startswith(p) for p in ("I ", "II ", "III ", "IV ", "I-", "II-", "III-", "IV-")) and any(k in fc_str for k in ("AIML", "CSBS", "IOT", "DS", "CS", "BS", "MSC", "MTECH")):
                                        continue
                                    fc_norm = ConstraintRules.normalize_string(fc_str)
                                    fc_canon = re.sub(r'[^A-Z0-9]', '', fc_str)
                                    if any(
                                        (fc_str, c_t) in norm_blocked_facs
                                        or (fc_str, c_dp) in norm_blocked_facs
                                        or (fc_norm, c_t) in norm_blocked_facs
                                        or (fc_norm, c_dp) in norm_blocked_facs
                                        or (fc_canon, c_t) in norm_blocked_facs
                                        or (fc_canon, c_dp) in norm_blocked_facs
                                        for c_t, c_dp in check_coords
                                    ):
                                        fac_blocked = True
                                        break

                            if fac_blocked:
                                p08_domains.exclude_room_slot(p08_component_key, "faculty_blocked_at_slot", t, r_id)
                                continue

                        # HC-03 must reserve every period the selected assignment
                        # occupies, not only its start coordinate. In particular,
                        # two-period tutorials and other continuous sessions are
                        # emitted with span_periods and the independent checker
                        # expands that span when checking section conflicts.
                        # Reject starts whose section calendar has a gap inside
                        # that required span; such a start cannot represent the
                        # output session faithfully.
                        if is_idp or is_lab:
                            # Both labs and 2-period IDP emit one x variable per
                            # occupied period via 6.2 start_var; each x variable
                            # must only reserve its own period in HC-03.
                            section_span = 1
                        else:
                            try:
                                section_span = min(2, max(1, int(ss.get("continuous_slots", 1) or 1)))
                            except (TypeError, ValueError):
                                section_span = 1
                        try:
                            slot_coordinate_span = int(t.get("coordinate_span") or 1)
                        except (TypeError, ValueError):
                            slot_coordinate_span = 1
                        if slot_coordinate_span > 1:
                            requested_component_span = (
                                2 if is_idp else max(1, min(12, int(ss.get("continuous_slots", 2) or 2)))
                                if is_lab else section_span
                            )
                            if slot_coordinate_span != requested_component_span:
                                p08_domains.exclude_slot(
                                    p08_component_key,
                                    "composite_coordinate_requires_matching_component_span",
                                    t,
                                    len(room_pool),
                                )
                                continue
                            # A composite calendar coordinate has one persisted
                            # time slot covering its complete clock interval.
                            section_occupancy_slot_ids = [t_id]
                            section_span = slot_coordinate_span
                        else:
                            section_occupancy_slot_ids = [
                                _section_slot(s_id, t_day, occupied_period)
                                for occupied_period in range(t_p, t_p + section_span)
                            ]
                        if any(slot_id is None for slot_id in section_occupancy_slot_ids):
                            p08_domains.exclude_slot(
                                p08_component_key,
                                "section_span_missing_adjacent_period",
                                t,
                                len(room_pool),
                            )
                            continue

                        var = model.new_bool_var(f"x_{s_id}_{sub_id}_{r_id}_{t_id}")
                        x[s_id, sub_id, r_id, t_id] = var
                        p08_domains.accept(p08_component_key)
                        if is_locked_match and (exact_tas_binding or len(distinct_lock_slots) <= sub_needed_count):
                            model.add(var == 1)

                        if not is_self_directed and not is_combined_secondary:
                            for occupied_slot_id in section_occupancy_slot_ids:
                                vars_by_room_slot.setdefault((r_id, occupied_slot_id), []).append(var)
                        for occupied_slot_id in section_occupancy_slot_ids:
                            vars_by_sec_slot.setdefault((s_id, occupied_slot_id), []).append(var)

                        vars_by_sec_sub.setdefault((s_id, sub_id), []).append(var)
                        vars_by_sec_sub_coordinate_units.setdefault((s_id, sub_id), []).append(
                            (var, slot_coordinate_span)
                        )

                        # Micro-Pattern 3: Theory Day Spreading (at most 1 lecture/tutorial per day).
                        # Minors/Honors are already fixed to Wed/Thu P7-P8, so a
                        # generic one-per-day cap makes the required four weekly
                        # periods mathematically impossible (two on each day).
                        is_minors_sub = self.is_minors_subject(sub_code, sub_type, ss.get("name", ""))
                        if not is_lab and not is_idp and not is_self_directed and not is_minors_sub:
                            vars_by_sec_sub_day.setdefault((s_id, sub_id, t_day), []).append(var)
                            base_c = self.get_base_subject_code(sub_code)
                            vars_by_sec_base_sub_day.setdefault((s_id, base_c, t_day), []).append(var)
                            vars_by_sec_theory_day_period.setdefault((s_id, t_day, t_p), []).append(var)
                        elif is_self_directed:
                            vars_by_sec_self_directed_day.setdefault((s_id, sub_id, t_day), []).append(var)

                        # G05 FIX & Rule G2: Practical labs and IDP are strictly 2 continuous periods (HC-08, G01, G02, G04)
                        _valid_starts = (1, 3, 4, 6, 7)
                        if (is_lab or is_idp) and t_p in _valid_starts:
                            vars_by_sec_sub_start.setdefault((s_id, sub_id), []).append(var)
                        if is_lab or is_idp:
                            vars_by_sec_lab_day_period.setdefault((s_id, t_day, t_p), []).append(var)

                        if not is_self_directed:
                            vars_by_sec_day_teaching.setdefault((s_id, t_day), []).append(var)

                        if not is_self_directed and not is_combined_secondary:
                            for fname in ss_facs:
                                f_upper = fname.strip().upper()
                                if (not f_upper or f_upper in self._PLACEHOLDER_FACULTY
                                        or f_upper.startswith("FACULTY (")
                                        or f_upper.startswith("MENTOR (")
                                        or f_upper == "VIRTUAL"):
                                    continue
                                if (any(f_upper.startswith(p) for p in ("I ", "II ", "III ", "IV ", "I-", "II-", "III-", "IV-"))
                                        and any(k in f_upper for k in ("AIML", "CSBS", "IOT", "DS", "CS", "BS", "MSC", "MTECH"))):
                                    continue
                                vars_by_fac_day.setdefault((fname, t_day), []).append(var)
                                vars_by_fac_week.setdefault(fname, []).append(var)
                                f_canon = re.sub(r'[^A-Z0-9]', '', f_upper)
                                if f_canon:
                                    vars_by_fac_canon_day.setdefault((f_canon, t_day), []).append(var)
                                slot_shift = str(t.get("shift_id") or "REGULAR").strip().upper()
                                for occupied_offset, occupied_slot_id in enumerate(section_occupancy_slot_ids):
                                    occupied_p = t_p if slot_coordinate_span > 1 else (t_p + occupied_offset)
                                    vars_by_fac_slot.setdefault((fname, occupied_slot_id), []).append(var)
                                    vars_by_fac_day_period.setdefault((fname, t_day, occupied_p), []).append(var)
                                    if f_canon:
                                        vars_by_fac_canon_slot.setdefault((f_canon, occupied_slot_id), []).append(var)
                                        vars_by_fac_canon_day_period.setdefault((f_canon, t_day, occupied_p), []).append(var)
                                        vars_by_fac_canon_shift_day_period.setdefault(
                                            (f_canon, slot_shift, t_day, occupied_p), []
                                        ).append(var)
                                    if not is_lab and not is_idp:
                                        vars_by_fac_canon_theory_day_period.setdefault((f_canon, t_day, t_p), []).append(var)
                                        vars_by_fac_canon_shift_theory_day_period.setdefault(
                                            (f_canon, slot_shift, t_day, t_p), []
                                        ).append(var)


        # An approved LAB_SPAN policy may tighten (never relax) the immutable
        # two-period practical cap. When it sets a one-period cap, prohibit
        # adjacent practical assignments for the same section/component even
        # if they use different rooms.
        for section in sections:
            if interrupted := _build_interruption("lab_constraints"):
                return interrupted
            section_id = section.get("id")
            section_topology = _section_topology(section_id) or topology
            for subject in sec_subjs_by_sec.get(section_id, []):
                if not ConstraintRules.is_lab_subject(subject.get("subject_code"), str(subject.get("subject_type", ""))):
                    continue
                policy_limit = subject.get("policy_max_continuous_periods")
                if policy_limit is None or int(policy_limit) >= 2:
                    continue
                subject_id = subject.get("subject_id")
                for day in section_topology.operating_days:
                    for period in range(1, section_topology.max_period):
                        first_slot = _section_slot(section_id, day, period)
                        second_slot = _section_slot(section_id, day, period + 1)
                        if first_slot is None or second_slot is None:
                            continue
                        adjacent_vars = [
                            variable for (candidate_section, candidate_subject, _room, time_id), variable in x.items()
                            if candidate_section == section_id and candidate_subject == subject_id
                            and time_id in {first_slot, second_slot}
                        ]
                        if adjacent_vars:
                            model.add(sum(adjacent_vars) <= 1)

        # -----------------------------------------------------------------------
        # 3. HC-01: Room Conflict (At most 1 class per room per slot)
        # -----------------------------------------------------------------------
        for (r_id, t_id), r_vars in vars_by_room_slot.items():
            if len(r_vars) > 1:
                model.add_at_most_one(r_vars)
        for left_id, right_id in cross_shift_overlap_pairs:
            for room in rooms:
                overlap_vars = vars_by_room_slot.get((room.get("id"), left_id), []) + vars_by_room_slot.get((room.get("id"), right_id), [])
                if len(overlap_vars) > 1:
                    model.add_at_most_one(overlap_vars)

        if getattr(self.config, "solver_mode", "boolean") == "interval_v2":
            intervals_by_room_day: Dict[Tuple[Any, str], List[Any]] = defaultdict(list)
            slot_by_id_iv = {slot.get("id"): slot for slot in time_slots}
            for (s_k, c_k, r_k, t_k), var in x.items():
                slot_meta = slot_by_id_iv.get(t_k)
                if not slot_meta or slot_meta.get("period") is None:
                    continue
                day_val = str(slot_meta.get("day") or "").strip().upper()[:3]
                p_start = int(slot_meta["period"])
                # This branch has no per-course span map; preserve the previous default.
                span_val = 1
                iv = model.new_optional_fixed_size_interval_var(
                    p_start,
                    max(1, span_val),
                    var,
                    f"iv_r_{s_k}_{c_k}_{r_k}_{t_k}",
                )
                intervals_by_room_day[(r_k, day_val)].append(iv)
            for iv_list in intervals_by_room_day.values():
                if len(iv_list) > 1:
                    model.add_no_overlap(iv_list)

        # Symmetry-Breaking Room Lexicographic Inequalities (Section 4.1)
        # Groups interchangeable physical rooms (same type, building, capacity)
        # to collapse factorial branching permutations in branch-and-bound search.
        # CRITICAL GUARD: Only apply when NO rooms are blocked by previous stages!
        # In hierarchical/incremental solving, rooms have asymmetric availability.
        # Imposing sum(r1) >= sum(r2) when r1 is blocked elsewhere destroys feasibility.
        has_room_custom_rule = any(
            getattr(rule, "room_code", None)
            or getattr(rule, "building", None)
            or isinstance(rule, (RequireRoomCode, PreferRoomCode, RequireBuilding))
            or getattr(rule, "kind", None) in ("require_room_code", "prefer_room_code", "require_building")
            for rule, _w in (custom_rules or [])
        )
        if not norm_blocked_rooms and not blocked_room_slots and not has_room_custom_rule:
            room_domain_sigs: Dict[Any, Set[Tuple[Any, Any, Any]]] = defaultdict(set)
            room_vars_map: Dict[Any, List[cp_model.IntVar]] = defaultdict(list)
            for (s_k, c_k, r_k, t_k), var in x.items():
                room_domain_sigs[r_k].add((s_k, c_k, t_k))
                room_vars_map[r_k].append(var)

            room_equiv_classes: Dict[Tuple[str, str, int, frozenset], List[Any]] = defaultdict(list)
            for r in rooms:
                rtype = str(r.get("room_type", "classroom")).lower()
                bld = str(r.get("building") or r.get("block") or "").upper()
                cap = self._recorded_positive_capacity(r.get("capacity"))
                if cap is None:
                    continue
                rid = r["id"]
                if cap > 0 and rid != self.VIRTUAL_LIB_ROOM["id"] and room_vars_map.get(rid):
                    room_equiv_classes[(rtype, bld, cap, frozenset(room_domain_sigs[rid]))].append(rid)

            for (_rtype, _bld, _cap, _dom_sig), r_ids in room_equiv_classes.items():
                if len(r_ids) >= 2:
                    sorted_rids = sorted(r_ids, key=lambda rid: str(rid))
                    for i in range(len(sorted_rids) - 1):
                        r1 = sorted_rids[i]
                        r2 = sorted_rids[i + 1]
                        r1_vars = room_vars_map[r1]
                        r2_vars = room_vars_map[r2]
                        if r1_vars and r2_vars:
                            model.add(sum(r1_vars) >= sum(r2_vars))

        # G03: Combined cohort synchronization (HC-13)
        # Bind secondary section variables to primary section variable
        if combined_sync_pairs:
            for p_sid, p_sub_id, s_sid, s_sub_id in combined_sync_pairs:
                for t in usable_slots:
                    t_id = t["id"]
                    for r in rooms:
                        r_id = r["id"]
                        p_var = x.get((p_sid, p_sub_id, r_id, t_id))
                        s_var = x.get((s_sid, s_sub_id, r_id, t_id))
                        if p_var is None and s_var is None:
                            continue
                        if p_var is None:
                            model.add(s_var == 0)
                        elif s_var is None:
                            model.add(p_var == 0)
                        else:
                            model.add(s_var == p_var)


        # -----------------------------------------------------------------------
        # 4. HC-02: Faculty Assignments & Double-Booking Guard
        # -----------------------------------------------------------------------
        for (f_canon, t_id), f_vars in vars_by_fac_canon_slot.items():
            if len(f_vars) > 1:
                model.add_at_most_one(f_vars)
        for left_id, right_id in cross_shift_overlap_pairs:
            for faculty_key in {key for key, _slot_id in vars_by_fac_canon_slot.keys()}:
                overlap_vars = vars_by_fac_canon_slot.get((faculty_key, left_id), []) + vars_by_fac_canon_slot.get((faculty_key, right_id), [])
                if len(overlap_vars) > 1:
                    model.add_at_most_one(overlap_vars)

        # Teacher daily teaching cap constraint (AICTE standard: 5-6h max daily, with soft relaxation slack to eliminate artificial infeasibility)
        for (f_canon, day), fac_daily_vars in vars_by_fac_canon_day.items():
            if fac_daily_vars:
                persisted_daily_cap = (faculty_daily_caps or {}).get(f_canon)
                daily_cap = persisted_daily_cap or max_classes_per_teacher_per_day
                fac_daily_slack = model.new_int_var(0, len(fac_daily_vars), f"fac_daily_slack_{f_canon}_{day}")
                model.add(sum(fac_daily_vars) <= daily_cap + fac_daily_slack)
                obj_terms.append(fac_daily_slack * 60)

        # SC-01 / HC-11 / Fix F4: Faculty weekly teaching workload cap by cadre (Soft Constraint SC-01)
        for fname, fac_week_vars in vars_by_fac_week.items():
            if not fac_week_vars:
                continue
            cadre = (faculty_cadres or {}).get(fname, "") if faculty_cadres else ""
            _, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds(cadre)
            persisted_weekly_cap = (faculty_weekly_caps or {}).get(fname)
            if persisted_weekly_cap is not None:
                abs_max = min(abs_max, persisted_weekly_cap)
                p_max = min(p_max, persisted_weekly_cap)
            
            # SC-01 is a SOFT constraint with weight 50.
            # Never hard-cap sum(fac_week_vars) <= abs_max if the assigned curriculum demand
            # in this stage exceeds abs_max, because that causes instant CP-SAT presolve infeasibility
            # against HC-04 (Subject Frequency). Instead, apply a steep penalty for exceeding abs_max.
            if abs_max < 999:
                abs_over_slack = model.new_int_var(0, len(fac_week_vars), f"wl_abs_over_{fname}")
                model.add(sum(fac_week_vars) <= abs_max + abs_over_slack)
                obj_terms.append(abs_over_slack * 1000)

            if p_max < 20 and len(fac_week_vars) > p_max:
                # Soft cap: penalize exceeding prescribed p_max
                max_slack = len(fac_week_vars)
                over_slack = model.new_int_var(0, max(1, max_slack), f"wl_over_{fname}")
                model.add(sum(fac_week_vars) <= p_max + over_slack)
                obj_terms.append(over_slack * 200)

        # HC-10 & Micro-Pattern 4: Maximum Consecutive Teaching Hours per Faculty per Day
        # Institutional Rules:
        # 1. Continuous morning block: no faculty may teach >= 4 consecutive periods (P1-P4, P2-P5, or P1-P5).
        # 2. For faculty without a lab, ANY streak of 3 consecutive periods is strictly forbidden (<= 2).
        # 3. For ALL faculty, 3 consecutive theory lecture periods is strictly forbidden (<= 2).
        # 4. Windows checked: (1, 2, 3), (2, 3, 4), (3, 4, 5), (6, 7, 8).
        facs_with_lab: Set[str] = set()
        fac_max_continuous_lab: Dict[str, int] = {}
        for ss_item in section_subjects:
            c_slots_val = getattr(ss_item, "continuous_slots", None) or ss_item.get("continuous_slots", 1) or 1
            try:
                c_slots_int = max(1, min(12, int(c_slots_val)))
            except (TypeError, ValueError):
                c_slots_int = 1
            st_val = str(ss_item.get("subject_type") or "").upper()
            if c_slots_int >= 2 or st_val in ("P", "LAB"):
                fn_lead = ss_item.get("faculty_name")
                if fn_lead:
                    c_lead = re.sub(r'[^A-Z0-9]', '', str(fn_lead).upper())
                    if c_lead:
                        facs_with_lab.add(c_lead)
                        if st_val in ("P", "LAB") and c_slots_int > fac_max_continuous_lab.get(c_lead, 0):
                            fac_max_continuous_lab[c_lead] = c_slots_int
                for co in ss_item.get("co_faculty", []):
                    if co:
                        c_co = re.sub(r'[^A-Z0-9]', '', str(co).upper())
                        if c_co:
                            facs_with_lab.add(c_co)
                            if st_val in ("P", "LAB") and c_slots_int > fac_max_continuous_lab.get(c_co, 0):
                                fac_max_continuous_lab[c_co] = c_slots_int

        inherited_faculty_consecutive_conflicts: List[Dict[str, Any]] = []
        faculty_shifts_by_day: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
        if ConstraintRules.is_constraint_active("HC-10", default=True):
            if is_dynamic_calendar:
                faculty_shift_days = {
                    (faculty, shift, day)
                    for faculty, shift, day, _period in vars_by_fac_canon_shift_day_period
                }
                for faculty, shift, day in faculty_shift_days:
                    faculty_shifts_by_day[(faculty, day)].add(shift)
                blocked_by_canonical_faculty: Dict[str, Set[str]] = defaultdict(set)
                for faculty_key, slot_key in norm_blocked_facs:
                    canonical_faculty = re.sub(r"[^A-Z0-9]", "", faculty_key.upper())
                    if canonical_faculty:
                        blocked_by_canonical_faculty[canonical_faculty].add(slot_key.upper())

                def _prior_shift_period(faculty: str, shift: str, day: str, period: int) -> bool:
                    coordinate = f"{day}_{period}".upper()
                    slot_id = str(slot_by_shift_day_p.get((shift, day, period), "")).upper()
                    blocked_coordinates = {coordinate, slot_id} - {""}
                    return not blocked_coordinates.isdisjoint(
                        blocked_by_canonical_faculty.get(faculty, set())
                    )

                for faculty, shift, day in sorted(faculty_shift_days):
                    shift_topology = topology_by_shift.get(shift)
                    if shift_topology is None:
                        continue
                    # Default consecutive ceiling is 3 periods unless this faculty teaches
                    # an explicitly configured continuous practical session longer than 3 periods.
                    max_consec = max(3, fac_max_continuous_lab.get(faculty, 3))
                    from backend.solver.conflict_checker import CHECKER_MORNING_PERIODS
                    windows = {tuple(w): max_consec for w in
                               shift_topology.fatigue_windows_by_day(span=max_consec + 1).get(day, [])}
                    # Honor configured dynamic-calendar practical span (>3) while strictly
                    # preserving legacy <=3 cap whenever unconfigured/default.
                    morning_cap = max_consec if max_consec > 3 else 3
                    for i in range(len(CHECKER_MORNING_PERIODS) - 3):
                        windows[CHECKER_MORNING_PERIODS[i:i+4]] = morning_cap
                    for window, max_consec in sorted(windows.items()):
                        period_vars = [
                            var
                            for period in window
                            for var in vars_by_fac_canon_shift_day_period.get((faculty, shift, day, period), [])
                        ]
                        prior_count = sum(_prior_shift_period(faculty, shift, day, period) for period in window)
                        if prior_count > max_consec:
                            inherited_faculty_consecutive_conflicts.append({
                                "rule_id": "F11_CONSECUTIVE_TEACHING_PERIODS",
                                "faculty": faculty,
                                "shift": shift,
                                "day": day,
                                "window_periods": list(window),
                                "prior_committed_periods": [
                                    period for period in window
                                    if _prior_shift_period(faculty, shift, day, period)
                                ],
                                "prior_committed_count": prior_count,
                                "max_allowed": max_consec,
                            })
                        if period_vars:
                            bound = max(0, max_consec - prior_count)
                            model.add(sum(period_vars) <= bound)
            else:
                stage_faculty = {f for f, d in vars_by_fac_canon_day.keys()}
                faculty_days = set(vars_by_fac_canon_day.keys())
                for faculty_key, slot_key in norm_blocked_facs:
                    canonical_faculty = re.sub(r"[^A-Z0-9]", "", faculty_key.upper())
                    if canonical_faculty in stage_faculty:
                        match = re.fullmatch(r"(MON|TUE|WED|THU|FRI|SAT)_([1-8])", slot_key.upper())
                        if match:
                            faculty_days.add((canonical_faculty, match.group(1)))
                inherited_faculty_consecutive_conflicts = _add_hierarchical_faculty_morning_windows(
                    model,
                    vars_by_fac_canon_day_period,
                    norm_blocked_facs,
                    faculty_days,
                    obj_terms if allow_soft_quota_slack else None,
                )
            for conflict in inherited_faculty_consecutive_conflicts:
                logger.error(
                    "[CP-SAT Solver] Inherited faculty consecutive-period violation: faculty=%s day=%s window=%s prior=%s max=%s",
                    conflict["faculty"], conflict["day"], conflict["window_periods"],
                    conflict["prior_committed_periods"], conflict["max_allowed"],
                )

            for (f_canon, day) in list(vars_by_fac_canon_day.keys()):

                # Strict 3-period window rule:
                has_lab = f_canon in facs_with_lab
                if is_dynamic_calendar:
                    shift_windows = [
                        (shift, window)
                        for shift in sorted(faculty_shifts_by_day.get((f_canon, day), set()))
                        for shift_topology in (topology_by_shift[shift],)
                        for window in shift_topology.consecutive_windows_by_day(span=3).get(day, [])
                    ]
                else:
                    shift_windows = [(None, window) for window in ((1, 2, 3), (2, 3, 4), (3, 4, 5), (6, 7, 8))]
                for window_shift, consec_window in shift_windows:
                    if window_shift is None:
                        theory_by_period = vars_by_fac_canon_theory_day_period
                        all_by_period = vars_by_fac_canon_day_period
                        def theory_key(period: int) -> tuple[str, str, int]:
                            return (f_canon, day, period)

                        all_key = theory_key
                    else:
                        theory_by_period = vars_by_fac_canon_shift_theory_day_period
                        all_by_period = vars_by_fac_canon_shift_day_period
                        def theory_key(period: int) -> tuple[str, str, str, int]:
                            return (f_canon, window_shift, day, period)

                        all_key = theory_key
                    # A. Theory lectures can NEVER be 3 in a row for any faculty
                    w_theory_vars = []
                    prior_committed_theory = 0
                    for p in consec_window:
                        p_vars = theory_by_period.get(theory_key(p), [])
                        w_theory_vars.extend(p_vars)
                        day_p = f"{day}_{p}".upper()
                        if (f_canon, day_p) in norm_blocked_facs:
                            prior_committed_theory += 1
                    if w_theory_vars:
                        if prior_committed_theory > 0:
                            slack_theory = model.new_int_var(0, len(w_theory_vars), f"th_consec_slack_{f_canon}_{day}_{consec_window[0]}")
                            model.add(sum(w_theory_vars) <= max(0, 2 - prior_committed_theory) + slack_theory)
                            obj_terms.append(slack_theory * 200)
                        else:
                            model.add(sum(w_theory_vars) <= 2)

                    # B. If faculty has NO lab, all classes combined cannot be 3 consecutive
                    if not has_lab:
                        w_all_vars = []
                        prior_committed_all = 0
                        for p in consec_window:
                            p_vars = all_by_period.get(all_key(p), [])
                            w_all_vars.extend(p_vars)
                            day_p = f"{day}_{p}".upper()
                            if (f_canon, day_p) in norm_blocked_facs:
                                prior_committed_all += 1
                        if w_all_vars:
                            if prior_committed_all > 0:
                                slack_consec = model.new_int_var(0, len(w_all_vars), f"consec_slack_{f_canon}_{day}_{consec_window[0]}")
                                model.add(sum(w_all_vars) <= max(0, 2 - prior_committed_all) + slack_consec)
                                obj_terms.append(slack_consec * 150)
                            else:
                                model.add(sum(w_all_vars) <= 2)

        # Student Section Cognitive Fatigue Guard: Soft preference against 3 consecutive theory lecture hours
        for sec in sections:
            if interrupted := _build_interruption("fatigue_constraints"):
                return interrupted
            s_id = sec["id"]
            sec_topology = _section_topology(s_id) or topology
            if is_dynamic_calendar:
                fatigue_windows = [
                    (day, window)
                    for day, day_windows in sec_topology.consecutive_windows_by_day(span=3).items()
                    for window in day_windows
                ]
            else:
                # Preserve the calibrated VFSTR legacy bands. Dynamic calendars
                # use their actual teaching sequence and break boundaries above.
                fatigue_windows = [
                    (day, window)
                    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
                    for window in ((3, 4, 5), (6, 7, 8))
                ]
            for day, window in fatigue_windows:
                theory_vars = [
                    var
                    for period in window
                    for var in vars_by_sec_theory_day_period.get((s_id, day, period), [])
                ]
                if len(theory_vars) >= 3:
                    fatigue_slack = model.new_bool_var(f"sec_fatigue_{s_id}_{day}_{window[0]}")
                    model.add(sum(theory_vars) <= 2 + fatigue_slack)
                    obj_terms.append(fatigue_slack * 10)

        # HC-11: Leadership Morning Exclusion (Hard Model Constraint)
        # Deans, HoDs, Senior Professors must not teach in Period 1 and Period 2
        for (fname, day, p_num), f_p_vars in vars_by_fac_day_period.items():
            if p_num in (1, 2) and f_p_vars:
                if ConstraintRules.is_leadership_faculty(fname) or (
                    leadership_faculty_names and (
                        ConstraintRules.normalize_string(fname) in leadership_faculty_names
                        or any(lead in ConstraintRules.normalize_string(fname) for lead in leadership_faculty_names)
                    )
                ):
                    for v in f_p_vars:
                        model.add(v == 0)

        # Micro-Pattern 3 (Section 1.1 & 7): 98.9% Subject Daily Limit (SC-04 Theory Day Spreading)
        # At most 1 lecture/tutorial slot per subject per day per section when distinct days are sufficient
        num_distinct_days = len({self._canon_day(t.get("day")) for t in usable_slots if t.get("day")})
        sec_sub_needed = {
            (ss.get("section_id") or ss.get("sectionId"), ss.get("subject_id") or ss.get("subjectId")): (
                ss.get("total_slots_needed") or 1
            )
            for ss in section_subjects
        }
        for (s_id, sub_id, day), day_sub_vars in vars_by_sec_sub_day.items():
            if (s_id, sub_id) in locked_by_sec_sub:
                continue
            needed = sec_sub_needed.get((s_id, sub_id), 1)
            if len(day_sub_vars) > 1:
                max_daily_slots = 2 if needed > num_distinct_days else 1
                model.add(sum(day_sub_vars) <= max_daily_slots)

        # Micro-Pattern 3 / SC-04: Base-level Theory & Tutorial Spreading
        # Prevents same-day clustering of lecture + tutorial for the same core course (e.g. DL and DL(T))
        for (s_id, base_code, day), base_theory_vars in vars_by_sec_base_sub_day.items():
            if not base_code:
                continue
            is_self_d = any(k in base_code for k in ("SL", "LIB", "CRT", "PROJECT", "IDP", "OE", "MINOR", "HONOR"))
            if not is_self_d and len(base_theory_vars) > 1:
                slack = model.new_int_var(0, len(base_theory_vars), f"sec_base_sub_slack_{s_id}_{day}")
                model.add(sum(base_theory_vars) <= 1 + slack)
                obj_terms.append(slack * 25)

        # Cap self-directed subjects (SL, LIB) with adaptive daily limits and soft slack to prevent infeasibility
        for (s_id, sub_id, day), sd_vars in vars_by_sec_self_directed_day.items():
            needed = sec_sub_needed.get((s_id, sub_id), 1)
            daily_limit = 3 if needed > 10 else 2
            if len(sd_vars) > daily_limit:
                sd_slack = model.new_int_var(0, len(sd_vars), f"sd_slack_{s_id}_{sub_id}_{day}")
                model.add(sum(sd_vars) <= daily_limit + sd_slack)
                obj_terms.append(sd_slack * 20)



        # G04 FIX: Year-parameterized section daily teaching cap (HC-12)
        # 2nd Year: â‰¤ 6/day (36 slots/wk Ã· 6 days)
        # 3rd Year: â‰¤ 8/day (45 slots/wk, busiest year)
        # 4th Year: morning P1-P2 reserved for SL/EL; per-day caps come from policy.
        YEAR_DAILY_CAPS = ConstraintRules.get_year_daily_caps()
        for (s_id, day), sec_daily_teaching_vars in vars_by_sec_day_teaching.items():
            if not sec_daily_teaching_vars:
                continue
            sec_info = sec_by_id.get(s_id, {})
            parsed_sec_yr = self._parse_section_year(sec_info, s_id)
            if parsed_sec_yr == 4:
                daily_cap = max(YEAR_DAILY_CAPS.get("IV", 7), 7)
            elif parsed_sec_yr == 3:
                daily_cap = max(YEAR_DAILY_CAPS.get("III", 8), 8)
            elif parsed_sec_yr == 2:
                daily_cap = YEAR_DAILY_CAPS.get("II", 6)
            else:
                daily_cap = 7

            sec_needed = sum(
                (int(ss.get("total_slots_needed")) if ss.get("total_slots_needed") is not None else (int(ss.get("required_slots")) if ss.get("required_slots") is not None else 3))
                for ss in sec_subjs_by_sec.get(s_id, [])
                if not self.is_self_directed_subject(ss.get("subject_type", "L"), ss.get("subject_code", ""), ss.get("name", ""))
            )
            sec_topology = _section_topology(s_id) or topology
            num_days = max(1, len(sec_topology.operating_days))
            min_needed_per_day = (sec_needed + num_days - 1) // num_days if sec_needed > 0 else min(6, sec_topology.max_period)
            is_fourth_sec_inst = (parsed_sec_yr == 4)
            cap_limit = min(sec_topology.max_period, 7 if (is_fourth_sec_inst and not is_dynamic_calendar and day not in ("WED", "THU")) else sec_topology.max_period)
            effective_cap = min(cap_limit, max(daily_cap, min_needed_per_day))
            sec_day_slack = model.new_int_var(0, len(sec_daily_teaching_vars), f"sec_day_slack_{s_id}_{day}")
            model.add(sum(sec_daily_teaching_vars) <= effective_cap + sec_day_slack)
            obj_terms.append(sec_day_slack * 80)

            # Minimum daily teaching load on regular instructional days:
            # Prevents "orphan days" where a student comes in for only 1 or 2 isolated periods
            regular_days = set(sec_topology.operating_days) - {"SAT"}
            if day in regular_days and sec_needed >= max(12, num_days * 3):
                min_daily_target = 3
                day_under_var = model.new_int_var(0, min_daily_target, f"sec_day_under_{s_id}_{day}")
                model.add(sum(sec_daily_teaching_vars) + day_under_var >= min_daily_target)
                obj_terms.append(day_under_var * 1000)

        # -----------------------------------------------------------------------
        # 5. HC-03: Section Conflict (At most 1 class per section per slot)
        # -----------------------------------------------------------------------
        for (s_id, t_id), s_vars in vars_by_sec_slot.items():
            if len(s_vars) > 1:
                model.add_at_most_one(s_vars)

        # -----------------------------------------------------------------------
        # 6. HC-04: Subject Frequency (Exact slots needed per subject per section)
        #    & HC-08: Lab Consecutiveness and Same-Room Multi-Period Continuity
        # -----------------------------------------------------------------------
        sec_has_counselling: bool = False
        sec_has_minors_scope: bool = False
        for sec in sections:
            if interrupted := _build_interruption("section_constraints"):
                return interrupted
            s_id = sec["id"]
            y_lvl = sec.get("year_level")
            s_id_str = str(sec.get("name") or s_id).upper()
            parsed_yr = self._parse_section_year(sec, s_id)
            is_fourth_year = parsed_yr == 4
            is_third_year = parsed_yr == 3
            is_second_year = parsed_yr == 2
            sec_subjs = sec_subjs_by_sec.get(s_id, [])
            sec_has_counselling = any(
                any(k in str(ss.get("subject_code") or "").upper() for k in ("COUNSELL", "22CN"))
                for ss in sec_subjs
            )
            sec_has_minors_scope = any(
                any(k in str(ss.get("subject_code") or "").upper() for k in ("MINOR", "HONOR", "22MH"))
                for ss in sec_subjs
            )
            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                raw_needed = ss.get("total_slots_needed")
                if raw_needed is None:
                    raw_needed = ss.get("required_slots")
                if raw_needed is None:
                    raw_needed = ss.get("slots_needed")
                if raw_needed is None:
                    raw_needed = 3
                needed = int(raw_needed)
                policy_credit_demand = ss.get("policy_credit_weekly_periods")
                if policy_credit_demand is not None:
                    if type(policy_credit_demand) is not int or policy_credit_demand != needed:
                        raise ValueError(
                            f"Approved CREDITS weekly-period reconciliation disagrees with solver demand for {sub_id}"
                        )
                sub_type = str(ss.get("subject_type", "L")).strip().upper()
                sub_code = str(ss.get("subject_code", "")).strip().upper()
                sub_name = ss.get("name") or ss.get("subject_name", "")
                is_self_directed = self.is_self_directed_subject(sub_type, sub_code, sub_name)
                is_minors_sub = self.is_minors_subject(sub_code, sub_type, sub_name)
                is_lab = ConstraintRules.is_lab_subject(sub_code, sub_type) and not is_self_directed
                is_idp = self.is_idp_subject(sub_code, sub_type, sub_name)

                # HC-14: 3rd and 4th years receive exactly 0 library slots
                is_lib = self.is_library_subject(sub_code, sub_type, sub_name)
                has_approved_library_window = (
                    isinstance(ss.get("policy_library_allowed_days"), list)
                    and isinstance(ss.get("policy_library_allowed_periods"), list)
                )
                if (
                    is_lib and (is_third_year or is_fourth_year)
                    and not has_approved_library_window
                    and not is_dynamic_calendar
                    and not self.config.class_coverage_only
                ):
                    needed = 0

                # 6.1 Exact frequency equality for ALL subjects (theory, lab, self-directed)
                all_sub_vars = vars_by_sec_sub.get((s_id, sub_id), [])
                coordinate_unit_vars = vars_by_sec_sub_coordinate_units.get((s_id, sub_id), [])
                candidate_coordinate_units = sum(span for _var, span in coordinate_unit_vars)
                weighted_assignment = sum(var * span for var, span in coordinate_unit_vars)
                if candidate_coordinate_units < needed:
                    logger.warning("[CP-SAT Solver Alert] Insufficient candidate coordinate units for subject %s (%s): has %d, needs %d!", sub_id, sub_code, candidate_coordinate_units, needed)
                if all_sub_vars:
                    # Enforce strict upper bound to eliminate surplus/excess assignments (e.g. 79 excess periods)
                    model.add(weighted_assignment <= needed)
                    if (s_id, sub_id) in locked_by_sec_sub:
                        model.add(weighted_assignment == min(candidate_coordinate_units, needed))
                    elif candidate_coordinate_units >= needed and not allow_soft_quota_slack:
                        model.add(weighted_assignment == needed)
                    else:
                        # Fallback / Slack: if available candidates are fewer than needed or soft slack allowed
                        max_cnt = min(needed, candidate_coordinate_units)
                        actual_count = model.new_int_var(0, max_cnt, f"cnt_{s_id}_{sub_id}")
                        model.add(actual_count == weighted_assignment)
                        missing_slots = model.new_int_var(0, needed, f"miss_{s_id}_{sub_id}")
                        model.add(missing_slots == needed - actual_count)
                        demand_slack_vars.append(missing_slots)
                        obj_terms.append(missing_slots * 25000)
                # 6.2 Lab and IDP start period frequency and consecutiveness (policy-bounded, technical ceiling 12)
                if is_lab or is_idp:
                    c_slots = 2 if is_idp else max(1, min(int(ss.get("continuous_slots", 2) or 2), 12))
                    policy_limit = ss.get("policy_max_continuous_periods")
                    if policy_limit is not None:
                        eff_pol_cap = max(1, min(12, int(policy_limit)))
                        if c_slots > eff_pol_cap:
                            c_slots = eff_pol_cap
                    effective_c_slots = min(c_slots, needed, 12)
                    if effective_c_slots >= 1:
                        span_session_count = needed if effective_c_slots == 1 else needed // effective_c_slots
                        singleton_session_count = needed % effective_c_slots if effective_c_slots > 1 else 0
                        num_sessions = span_session_count + singleton_session_count
                        sec_lab_count[s_id] += num_sessions

                        # HC-08: Practical sessions are bounded by dynamic break-free spans
                        sec_topology = _section_topology(s_id) or topology
                        dynamic_starts_by_day = (
                            sec_topology.valid_lab_starts_by_day(span=effective_c_slots)
                            if is_dynamic_calendar
                            else None
                        )
                        mh_cfg = minors_honors_policy
                        mh_days = set(mh_cfg.get("days", ["WED", "THU"]))
                        mh_periods = set(mh_cfg.get("periods", [7, 8]))
                        policy_c_day = ss.get("policy_counselling_day") or next(
                            (item.get("policy_counselling_day") for item in sec_subjs if item.get("policy_counselling_day")),
                            None,
                        )
                        policy_c_period = ss.get("policy_counselling_period") or next(
                            (item.get("policy_counselling_period") for item in sec_subjs if item.get("policy_counselling_period") is not None),
                            None,
                        )
                        try:
                            from app.services.constraint_context_service import ConstraintContextService
                            _hc15_rule = ConstraintContextService.get_constraint_rule("HC-15")
                        except Exception:
                            _hc15_rule = None
                        hc15_params = (
                            (_hc15_rule.get("parameters") or {})
                            if (_hc15_rule and _hc15_rule.get("is_active", False))
                            else {}
                        )
                        if policy_c_day and isinstance(policy_c_period, int) and not isinstance(policy_c_period, bool):
                            hc15_day = str(policy_c_day).strip().upper()[:3]
                            hc15_period = int(policy_c_period)
                        elif not is_dynamic_calendar:
                            hc15_day = str(hc15_params.get("day", "WED")).strip().upper()[:3] if hc15_params else "WED"
                            hc15_period = int(hc15_params.get("period", 5)) if hc15_params else 5
                        elif hc15_params and hc15_params.get("day") and hc15_params.get("period") is not None:
                            hc15_day = str(hc15_params["day"]).strip().upper()[:3]
                            hc15_period = int(hc15_params["period"])
                        else:
                            hc15_day, hc15_period = None, None
                        enforce_universal_hc15 = hc15_day is not None and hc15_period is not None and (
                            (not is_dynamic_calendar) or bool(hc15_params) or bool(policy_c_day)
                        )

                        session_start_vars = []
                        days_pool = list(sec_topology.operating_days)
                        for lab_day in days_pool:
                            day_valid_starts = []
                            cand_starts = (
                                dynamic_starts_by_day.get(lab_day, [])
                                if dynamic_starts_by_day is not None
                                else [1, 3, 4, 6, 7]
                            )
                            for p in cand_starts:
                                if enforce_universal_hc15 and hc15_day is not None and hc15_period is not None and lab_day == hc15_day and p <= hc15_period and (p + effective_c_slots - 1) >= hc15_period:
                                    if sec_has_counselling:
                                        continue
                                protects_minors_scope = (
                                    sec_has_minors_scope
                                    if effective_minors_scope_mode == "section_enrollment"
                                    else has_minors_scope
                                )
                                if (
                                    mh_cfg.get("applicable", True)
                                    and not is_minors_sub
                                    and protects_minors_scope
                                    and lab_day in mh_days
                                    and any(occ_p in mh_periods for occ_p in range(p, p + effective_c_slots))
                                ):
                                    continue
                                day_valid_starts.append(p)

                            for p1 in day_valid_starts:
                                if is_dynamic_calendar:
                                    t_slot_ids = sec_topology.time_slot_ids_for_span(
                                        lab_day, p1, span=effective_c_slots
                                    )
                                else:
                                    p_slots = [p1 + offset for offset in range(effective_c_slots)]
                                    t_slot_ids = [
                                        _section_slot(s_id, lab_day, p_s) or f"{lab_day}_{p_s}"
                                        for p_s in p_slots
                                    ]
                                if not t_slot_ids:
                                    continue
                                for r in rooms:
                                    r_id = r["id"]
                                    v_vars = [x.get((s_id, sub_id, r_id, ts_i)) for ts_i in t_slot_ids]
                                    if all(v is not None for v in v_vars):
                                        start_var = model.new_bool_var(f"start_{s_id}_{sub_id}_{r_id}_{lab_day}_{p1}")
                                        lab_start_span_by_var_id[id(start_var)] = effective_c_slots
                                        lab_start_coordinate_by_var_id[id(start_var)] = (lab_day, p1)
                                        for v in v_vars:
                                            model.add(v == 1).only_enforce_if(start_var)
                                        for ts_i in t_slot_ids:
                                            lab_start_covering_vars[(s_id, sub_id, r_id, ts_i)].append(start_var)
                                        b_code = self.get_base_subject_code(sub_code)
                                        session_start_vars.append(start_var)
                                        lab_starts_by_sec_day[(s_id, lab_day)].append(start_var)
                                        lab_starts_by_sec_base_day[(s_id, b_code, lab_day)].append(start_var)
                                        lab_starts_by_sec_period[(s_id, p1)].append(start_var)

                        if session_start_vars:
                            if len(session_start_vars) >= span_session_count:
                                if not allow_soft_quota_slack:
                                    # Sufficient candidates and strict mode: enforce exact session count.
                                    model.add(sum(session_start_vars) == span_session_count)
                                else:
                                    # Sufficient candidates but soft-quota mode active: cap at needed,
                                    # add bounded slack so solver can still hit the target from below.
                                    logger.debug(
                                        "[CP-SAT Solver] Soft-quota mode for %s (%s): %d start vars available, "
                                        "need %d sessions. Adding bounded slack (soft_quota_slack=True).",
                                        sub_id, sub_code, len(session_start_vars), num_sessions
                                    )
                                    slack_sess = model.new_int_var(0, span_session_count, f"slack_sess_{sub_id}")
                                    model.add(sum(session_start_vars) + slack_sess == span_session_count)
                                    demand_slack_vars.append(slack_sess)
                                    obj_terms.append(slack_sess * 25000)
                            else:
                                # Genuinely insufficient candidates â€” a true supply shortage.
                                logger.warning(
                                    "[CP-SAT Solver Alert] Insufficient session start vars for %s (%s): "
                                    "only %d candidate slots available, need %d sessions! "
                                    "Adding mandatory soft slack (schedule may be incomplete).",
                                    sub_id, sub_code, len(session_start_vars), span_session_count
                                )
                                slack_sess = model.new_int_var(0, span_session_count, f"slack_sess_{sub_id}")
                                model.add(sum(session_start_vars) + slack_sess == span_session_count)
                                demand_slack_vars.append(slack_sess)
                                obj_terms.append(slack_sess * 25000)

                        # Odd lab demand is represented as legal two-period
                        # spans plus a legal singleton remainder.
                        singleton_start_vars = []
                        if singleton_session_count:
                            for lab_day in days_pool:
                                singleton_cands = (
                                    dynamic_starts_by_day.get(lab_day, [])
                                    if dynamic_starts_by_day is not None
                                    else [1, 3, 4, 6, 7]
                                )
                                for p in singleton_cands:
                                    if (not is_dynamic_calendar) and lab_day == "SAT" and p > 5:
                                        continue
                                    if (sec_has_counselling or not is_dynamic_calendar) and lab_day == hc15_day and p == hc15_period:
                                        continue
                                    if (not is_minors_sub and is_third_year
                                            and lab_day in mh_days and p in mh_periods):
                                        continue
                                    time_id = _section_slot(s_id, lab_day, p)
                                    if time_id is None:
                                        continue
                                    for room in rooms:
                                        room_id = room["id"]
                                        assignment_var = x.get((s_id, sub_id, room_id, time_id))
                                        if assignment_var is None:
                                            continue
                                        start_var = model.new_bool_var(f"single_start_{s_id}_{sub_id}_{room_id}_{lab_day}_{p}")
                                        lab_start_span_by_var_id[id(start_var)] = 1
                                        lab_start_coordinate_by_var_id[id(start_var)] = (lab_day, p)
                                        model.add(assignment_var == 1).only_enforce_if(start_var)
                                        singleton_start_vars.append(start_var)
                                        lab_start_covering_vars[(s_id, sub_id, room_id, time_id)].append(start_var)
                                        lab_starts_by_sec_day[(s_id, lab_day)].append(start_var)
                                        lab_starts_by_sec_base_day[(s_id, self.get_base_subject_code(sub_code), lab_day)].append(start_var)
                                        lab_starts_by_sec_period[(s_id, p)].append(start_var)
                            singleton_slack = model.new_int_var(0, singleton_session_count, f"single_slack_{sub_id}")
                            model.add(sum(singleton_start_vars) + singleton_slack == singleton_session_count)
                            if not allow_soft_quota_slack:
                                model.add(singleton_slack == 0)
                            else:
                                demand_slack_vars.append(singleton_slack)
                                obj_terms.append(singleton_slack * 25000)

                        # Every selected practical/IDP period must be part of
                        # one explicitly selected, same-room legal span. The
                        # reverse implication is essential: start -> periods
                        # alone permits orphan single periods, room switches,
                        # and split sessions to satisfy exact frequency.
                        for (candidate_section, candidate_subject, room_id, time_id), assignment_var in x.items():
                            if candidate_section != s_id or candidate_subject != sub_id:
                                continue
                            covering_starts = lab_start_covering_vars.get(
                                (candidate_section, candidate_subject, room_id, time_id), []
                            )
                            if covering_starts:
                                model.add(assignment_var <= sum(covering_starts))
                            else:
                                model.add(assignment_var == 0)
                    else:
                        # One-period practical demand is valid at the HC-08
                        # starts generated above. Reject candidate slots that
                        # have no such selected singleton-session indicator.
                        for (candidate_section, candidate_subject, room_id, time_id), assignment_var in x.items():
                            if candidate_section != s_id or candidate_subject != sub_id:
                                continue
                            covering_starts = lab_start_covering_vars.get(
                                (candidate_section, candidate_subject, room_id, time_id), []
                            )
                            if covering_starts:
                                model.add(assignment_var <= sum(covering_starts))
                            else:
                                model.add(assignment_var == 0)

        # 6.3 Maximum Practical Lab Sessions per Day per Section (AICTE standard: 1 lab/day, soft slack if >5 labs/week)
        num_distinct_days = len({self._canon_day(t.get("day")) for t in usable_slots if t.get("day")})
        for (s_id, lab_day), day_lab_starts in lab_starts_by_sec_day.items():
            if len(day_lab_starts) > 1:
                tot_labs = sec_lab_count.get(s_id, 0)
                if tot_labs <= max(1, num_distinct_days) and not allow_soft_quota_slack:
                    model.add(sum(day_lab_starts) <= 1)
                else:
                    lab_day_slack = model.new_int_var(0, len(day_lab_starts), f"lab_day_slack_{s_id}_{lab_day}")
                    model.add(sum(day_lab_starts) <= 1 + lab_day_slack)
                    obj_terms.append(lab_day_slack * 5000)

        # 6.3b Strict Same-Subject Multi-Period Lab Isolation per Day (HC-07 / HC-08):
        # When multiple days are available, never schedule 2 multi-period practical
        # sessions (continuous_slots >= 2) of the SAME lab subject on the same day
        # (prevents [P4-P5] + [P6-P7] from merging into a 4-period lunch-crossing block).
        if num_distinct_days > 1:
            multi_period_lab_bases = {
                (ss["section_id"], str(ss.get("subject_code") or ss.get("subject_id") or "").replace("(P)", "").strip())
                for ss in section_subjects
                if int(ss.get("continuous_slots", 1) or 1) >= 2
            }
            for (s_id, base_code, lab_day), base_lab_starts in lab_starts_by_sec_base_day.items():
                if len(base_lab_starts) > 1 and (s_id, base_code) in multi_period_lab_bases:
                    model.add(sum(base_lab_starts) <= 1)

        # 6.4 Cross-Modality Same-Day Subject Isolation (SC-04 Theory + Lab Spreading with soft penalty)
        # Compact O(1) indicator formulation (avoids 1,000,000+ cross-product constraint explosion)
        for (s_id, base_code, lab_day), base_lab_starts in lab_starts_by_sec_base_day.items():
            theory_tut_day_vars = vars_by_sec_base_sub_day.get((s_id, base_code, lab_day), [])
            if theory_tut_day_vars and base_lab_starts:
                has_lab_day = model.new_bool_var(f"has_lab_{s_id}_{base_code}_{lab_day}")
                has_th_day = model.new_bool_var(f"has_th_{s_id}_{base_code}_{lab_day}")
                model.add(sum(base_lab_starts) >= 1).only_enforce_if(has_lab_day)
                model.add(sum(base_lab_starts) == 0).only_enforce_if(has_lab_day.negated())
                model.add(sum(theory_tut_day_vars) >= 1).only_enforce_if(has_th_day)
                model.add(sum(theory_tut_day_vars) == 0).only_enforce_if(has_th_day.negated())
                same_day_slack = model.new_bool_var(f"same_day_{s_id}_{base_code}_{lab_day}")
                model.add(has_lab_day + has_th_day <= 1 + same_day_slack)
                obj_terms.append(same_day_slack * 40)

        # 6.5 Intra-Section Lab Start Period Diversity (SC-08)
        # Prevents a section from having all its lab sessions start at the exact same period (e.g., all at P1 or all at P3).
        for (s_id, start_p), p_start_vars in lab_starts_by_sec_period.items():
            sec_total_labs = sec_lab_count.get(s_id, 0)
            max_allowed_at_p = 1 if sec_total_labs <= 4 else 2
            if len(p_start_vars) > max_allowed_at_p:
                p_div_slack = model.new_int_var(0, len(p_start_vars), f"lab_p_div_{s_id}_{start_p}")
                model.add(sum(p_start_vars) <= max_allowed_at_p + p_div_slack)
                obj_terms.append(p_div_slack * 10000)

        # 6.6 CBCS Parallel Elective Basket Synchronization (Phase 4 Dynamic Compiler)
        if eff_elective_baskets:
            section_year_by_id = {
                sec.get("id"): sec.get("academic_year_id")
                for sec in sections
                if sec.get("id") is not None and sec.get("academic_year_id") is not None
            }
            apply_cbcs_elective_basket_sync(
                model, x, eff_elective_baskets, usable_slots, section_subjects,
                section_year_by_id=section_year_by_id,
            )


        # -----------------------------------------------------------------------
        # 10. Multi-Objective Function: Schedule Compacting, Block Locality, GPU Suitability
        #     + Section-Period Diversity (ANTI-HOMOGENIZATION: prevents all sections
        #       from landing on the same period/lab-start across the department)
        # -----------------------------------------------------------------------
        room_by_id = {r["id"]: r for r in rooms}
        room_by_id[self.VIRTUAL_LIB_ROOM["id"]] = self.VIRTUAL_LIB_ROOM

        sub_by_id = {ss["subject_id"]: ss for ss_list in sec_subjs_by_sec.values() for ss in ss_list}
        sub_by_sec_sub = {
            (ss.get("section_id") or ss.get("sectionId"), ss["subject_id"]): ss
            for ss_list in sec_subjs_by_sec.values()
            for ss in ss_list
        }
        sec_by_id = {sec["id"]: sec for sec in sections}
        slot_by_id = {t["id"]: t for t in usable_slots}

        # Build a stable section-index map so each section gets a different period offset.
        # This is the key anti-homogenization mechanism: section 0 prefers early periods,
        # section 1 gets a cost boost for early periods pushing it later, etc.
        # CRITICAL FIX: Derive index from section identity so single-section hierarchical stages
        # do not all collapse to idx=0 (which caused 100% homogenization across sections).
        sec_index_map: Dict[Any, int] = {}
        for idx, sec in enumerate(sections):
            sec_id = sec["id"]
            name = str(sec.get("name") or sec_id).strip().upper()
            m_alpha = re.search(r'[-_\s]([A-Z])$', name)
            if m_alpha:
                sec_idx_val = ord(m_alpha.group(1)) - ord('A')
            else:
                m_num = re.search(r'(\d+)$', name)
                if m_num:
                    sec_idx_val = max(0, int(m_num.group(1)) - 1)
                else:
                    branch_offsets = {"CSBS": 3, "IOT": 4, "DS": 2, "AIML": 0, "CS": 1, "IT": 5}
                    matched_offset = next((off for b_k, off in branch_offsets.items() if b_k in name), None)
                    sec_idx_val = matched_offset if matched_offset is not None else idx
            sec_index_map[sec_id] = sec_idx_val

        # Lab period rotation: rotate preferred lab start period per section
        # so different sections land on different lab blocks (afternoons P6 and mid-mornings P3 prioritized).
        LAB_PERIOD_ROTATION = [6, 3, 6, 3, 7, 4]  # Cycle through valid starts

        spatial_matrix = CampusSpatialMatrix()
        # Dynamic Soft Constraint Weights from PostgreSQL Database + SolverConfig.objective_weights
        cfg_obj_w = getattr(self.config, "objective_weights", None) or {}

        def _sc_weight(code: str, cfg_key: str, default: int) -> int:
            if cfg_key in cfg_obj_w:
                return int(cfg_obj_w[cfg_key])
            return ConstraintRules.get_constraint_weight(code, default) if ConstraintRules.is_constraint_active(code) else 0

        w_sc05 = _sc_weight("SC-05", "weight_room_capacity_match", 15)
        w_sc06 = _sc_weight("SC-06", "weight_gpu_lab_suitability", 35)
        w_sc07 = _sc_weight("SC-07", "weight_campus_block_locality", 40)
        w_sc08 = _sc_weight("SC-08", "weight_anti_homogenization", 30)
        w_sc09 = _sc_weight("SC-09", "weight_diurnal_shift_alignment", 25)
        w_sc11 = _sc_weight("SC-11", "weight_student_compactness", 20)
        w_sc12 = _sc_weight("SC-12", "weight_endofday_quiet_hour", 10)
        # A small configurable tie-breaker: academic feasibility and the
        # existing objective retain priority over personal preferences.
        w_faculty_availability = max(0, int(cfg_obj_w.get("weight_faculty_availability_preference", 1)))

        pin_target_vars: Dict[int, List[cp_model.IntVar]] = defaultdict(list)
        pin_match_vars: Dict[int, List[cp_model.IntVar]] = defaultdict(list)
        max_daily_rule_vars: Dict[Tuple[int, str, str], List[cp_model.IntVar]] = defaultdict(list)

        # obj_terms initialized earlier to preserve soft fatigue & cadence penalties.
        # NEVER silently drop configured optimization objectives near deadline (NEW-49):
        # if deadline is already exhausted before objective construction, abort honestly
        # with TIMEOUT instead of solving an altered objective contract.
        _objective_contract_honored = True
        if _deadline.is_expired(reserve_seconds=0.0) and not getattr(self.config, "class_coverage_only", False):
            return {
                "status": "TIMEOUT",
                "optimality_scope": "NONE",
                "objective_contract_honored": False,
                "deadline_exhausted_phase": "objective_construction",
                "runtime_seconds": round(max(0.0, time.perf_counter() - start_perf_counter), 2),
                "hard_violations": 0,
                "soft_violations": 0,
                "entries_count": 0,
                "entries": [],
                "schedule": [],
                "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                "completion_rate": 0.0,
                "is_complete": False,
                "demand_report": None,
                "solver_diagnostics": {"deadline_exhausted_before_cpsat": True, "phase": "objective_construction"},
            }
        for _obj_idx, ((s_id, sub_id, r_id, t_id), var) in enumerate(x.items()):
            if _obj_idx % 10000 == 0 and _obj_idx > 0:
                if callable(cancel_check) and cancel_check():
                    return {
                        "status": "CANCELLED",
                        "optimality_scope": "NONE",
                        "objective_contract_honored": False,
                        "deadline_exhausted_phase": "objective_construction",
                        "runtime_seconds": round(max(0.0, time.perf_counter() - start_perf_counter), 2),
                        "hard_violations": 0, "soft_violations": 0,
                        "entries_count": 0, "entries": [], "schedule": [],
                        "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                        "completion_rate": 0.0, "is_complete": False, "demand_report": None,
                        "solver_diagnostics": {"cancelled_during_objective_build": True, "vars_processed": _obj_idx},
                    }
                if _deadline.is_expired(reserve_seconds=0.0) and not getattr(self.config, "class_coverage_only", False):
                    return {
                        "status": "TIMEOUT",
                        "optimality_scope": "NONE",
                        "objective_contract_honored": False,
                        "deadline_exhausted_phase": "objective_construction",
                        "runtime_seconds": round(max(0.0, time.perf_counter() - start_perf_counter), 2),
                        "hard_violations": 0, "soft_violations": 0,
                        "entries_count": 0, "entries": [], "schedule": [],
                        "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                        "completion_rate": 0.0, "is_complete": False, "demand_report": None,
                        "solver_diagnostics": {"deadline_exhausted_during_objective_build": True, "vars_processed": _obj_idx},
                    }
            t_meta = slot_by_id.get(t_id, {})
            try:
                p_num = int(t_meta.get("period") or (int(str(t_id).split("_")[-1]) if "_" in str(t_id) else 1))
            except Exception:
                p_num = 1

            t_day = self._canon_day(t_meta.get("day") or (str(t_id).split("_")[0] if "_" in str(t_id) else "MON"))
            sec_idx = sec_index_map.get(s_id, 0)

            r_meta = room_by_id.get(r_id, {})
            ss_meta = sub_by_sec_sub.get((s_id, sub_id)) or sub_by_id.get(sub_id, {})
            sec_meta = sec_by_id.get(s_id, {})
            sub_type = str(ss_meta.get("subject_type", "L")).upper()
            base_fac = str(ss_meta.get("faculty_name") or ss_meta.get("faculty") or "").strip()
            co_fac_list = [str(c).strip() for c in (ss_meta.get("co_faculty") or []) if str(c).strip()]
            all_fac_str = ", ".join([f for f in [base_fac, *co_fac_list] if f])
            fname = base_fac

            for assigned_faculty in [fname, *co_fac_list]:
                faculty_availability_day = (_faculty_calendar_for_section(
                    re.sub(r"[^A-Z0-9]", "", assigned_faculty.upper()),
                    s_id,
                    str(t_meta.get("shift_id") or "REGULAR").strip().upper(),
                ) or {}).get(t_day)
                if isinstance(faculty_availability_day, dict):
                    availability_state = faculty_availability_day.get(p_num, "AVAILABLE")
                    if availability_state == "PREFERRED":
                        obj_terms.append(-w_faculty_availability * var)
                    elif availability_state == "DISCOURAGED":
                        obj_terms.append(w_faculty_availability * var)

            r_code = str(r_meta.get("code") or r_id).upper()
            r_bld_raw = str(r_meta.get("building") or r_meta.get("block") or ConstraintRules.get_room_block(r_code) or "")
            sub_code = str(ss_meta.get("subject_code") or "").upper()
            sec_cap = self._recorded_positive_capacity(
                sec_meta.get("student_count") if sec_meta.get("student_count") is not None else sec_meta.get("strength")
            )
            r_cap = self._recorded_positive_capacity(r_meta.get("capacity"))
            if sec_cap is None or r_cap is None:
                model.add(var == 0)
                continue

            sec_name_str = str(sec_meta.get("name") or s_id)
            sec_yr_val = self._parse_section_year(sec_meta, s_id)
            r_type_str = str(r_meta.get("room_type") or "").strip().lower()
            canon_sec_str = normalize_section_token(sec_name_str)
            canon_r_str = normalize_room_token(r_code)
            canon_bld_str = normalize_building_token(r_bld_raw, room_code=r_code)
            for rule_idx, (rule, weight) in enumerate(custom_rules):
                rule_kind = getattr(rule, "kind", None)
                is_pin = isinstance(rule, PinSlot) or rule_kind == "pin_slot"
                ignore_room_match = is_pin or isinstance(
                    rule, (RequireRoomCode, PreferRoomCode, RequireBuilding, FacultyAllowedSections)
                ) or rule_kind in ("require_room_code", "prefer_room_code", "require_building", "faculty_allowed_sections")
                if not rule_matches_target(
                    rule,
                    section=sec_name_str,
                    year_level=sec_yr_val,
                    subject_code=sub_code,
                    subject_type=sub_type,
                    faculty_name=all_fac_str or fname,
                    room_code=r_code,
                    building=r_bld_raw,
                    match_room=not ignore_room_match,
                ):
                    continue
                if isinstance(rule, MinimumRoomCapacity) or rule_kind == "minimum_room_capacity":
                    min_cap = int(getattr(rule, "minimum_capacity", 0) or 0)
                    if (r_meta.get("capacity") or 0) < min_cap:
                        model.add(var == 0)
                elif isinstance(rule, (BanSlot, BanFacultySlot)) or rule_kind in ("ban_slot", "ban_faculty_slot"):
                    if (t_day, p_num) == (getattr(rule, "day", None), getattr(rule, "period", None)):
                        model.add(var == 0)
                elif isinstance(rule, AvoidSlot) or rule_kind == "avoid_slot":
                    if (t_day, p_num) == (getattr(rule, "day", None), getattr(rule, "period", None)):
                        obj_terms.append(weight * var)
                elif isinstance(rule, BanDay) or rule_kind == "ban_day":
                    if t_day == getattr(rule, "day", None):
                        model.add(var == 0)
                elif isinstance(rule, PreferDay) or rule_kind == "prefer_day":
                    allowed_days = getattr(rule, "allowed_days", None) or []
                    if allowed_days and t_day not in allowed_days:
                        obj_terms.append(weight * var)
                elif isinstance(rule, TimeWindow) or rule_kind == "time_window":
                    allowed_days = getattr(rule, "allowed_days", None)
                    allowed_periods = getattr(rule, "allowed_periods", None)
                    if (allowed_days and t_day not in allowed_days) or (allowed_periods and p_num not in allowed_periods):
                        model.add(var == 0)
                elif isinstance(rule, FacultyAllowedSections) or rule_kind == "faculty_allowed_sections":
                    allowed_secs = {
                        normalize_section_token(s)
                        for s in (getattr(rule, "allowed_sections", None) or [])
                        if normalize_section_token(s)
                    }
                    if allowed_secs and canon_sec_str not in allowed_secs:
                        model.add(var == 0)
                elif isinstance(rule, RequireRoomType) or rule_kind == "require_room_type":
                    req_rt = str(getattr(rule, "room_type", "") or "").strip().lower()
                    if req_rt and req_rt not in r_type_str:
                        model.add(var == 0)
                elif isinstance(rule, RequireRoomCode) or rule_kind == "require_room_code":
                    allowed_rms = {
                        normalize_room_token(rm)
                        for rm in (getattr(rule, "allowed_rooms", None) or [])
                        if normalize_room_token(rm)
                    }
                    if allowed_rms and canon_r_str not in allowed_rms:
                        model.add(var == 0)
                elif isinstance(rule, PreferRoomCode) or rule_kind == "prefer_room_code":
                    allowed_rms = {
                        normalize_room_token(rm)
                        for rm in (getattr(rule, "allowed_rooms", None) or [])
                        if normalize_room_token(rm)
                    }
                    if allowed_rms and canon_r_str not in allowed_rms:
                        obj_terms.append(weight * var)
                elif isinstance(rule, RequireBuilding) or rule_kind == "require_building":
                    allowed_blds = {
                        normalize_building_token(b)
                        for b in (getattr(rule, "allowed_buildings", None) or [])
                        if normalize_building_token(b)
                    }
                    if allowed_blds and canon_bld_str not in allowed_blds:
                        model.add(var == 0)
                elif isinstance(rule, MaxDailyPeriods) or rule_kind == "max_daily_periods":
                    target_day = getattr(rule, "day", None)
                    if not target_day or t_day == target_day:
                        g_ent, g_day = max_daily_group_key(
                            rule,
                            section=sec_name_str,
                            subject_code=sub_code,
                            faculty_name=all_fac_str or fname,
                            room_code=r_code,
                            day=t_day,
                        )
                        max_daily_rule_vars[(rule_idx, g_ent, g_day)].append(var)
                elif is_pin:
                    req_room = getattr(rule, "room_code", None)
                    room_ok = (not req_room) or (canon_r_str == normalize_room_token(req_room))
                    is_span_activity = (
                        ConstraintRules.is_lab_subject(sub_code, sub_type)
                        or self.is_idp_subject(sub_code, sub_type, str(ss_meta.get("subject_name") or ""))
                    )
                    if is_span_activity:
                        # Lab assignment variables represent every occupied
                        # slot. A pin applies to the activity start, so use
                        # its explicit start variable instead of a continuation
                        # slot that happens to coincide with the pinned period.
                        start_vars = lab_start_covering_vars.get((s_id, sub_id, r_id, t_id), [])
                        start_vars = [
                            start_var for start_var in start_vars
                            if lab_start_coordinate_by_var_id.get(id(start_var)) == (t_day, p_num)
                        ]
                    else:
                        start_vars = [var]
                    for start_var in start_vars:
                        pin_target_vars[rule_idx].append(start_var)
                        if (t_day, p_num) == (getattr(rule, "day", None), getattr(rule, "period", None)) and room_ok:
                            pin_match_vars[rule_idx].append(start_var)
                elif (isinstance(rule, PreferSlot) or rule_kind == "prefer_slot") and (t_day, p_num) != (getattr(rule, "day", None), getattr(rule, "period", None)):
                    obj_terms.append(weight * var)

            # ----------------------------------------------------------------
            # Base cost: slightly prefer earlier periods, but modulated per section
            # Section 0: cost = period * 8 (prefers early)
            # Section 1: cost = period * 8 + 15 * (1 - period/8) (slight late push)
            # Section n: rotated so each section prefers a DIFFERENT period band
            # ----------------------------------------------------------------
            if sub_type in ("P", "LAB"):
                # SC-08 Anti-Homogenization: Rotate lab start periods dynamically across sections AND days
                # Prevents uniform repetitive schedules where all weekdays have the same lab timing!
                day_order = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
                day_idx = day_order.index(t_day) if t_day in day_order else 0
                is_4th_cohort = (self._parse_section_year(sec_meta, s_id) == 4)
                if is_4th_cohort:
                    # 4th year has P1-P2 locked for Self-Learning (SL/EL)
                    # Labs can ONLY start at Period 3 (P3-P4 morning), Period 4 (P4-P5 morning), or Period 6 (afternoon)!
                    LAB_ROTATION_CYCLE = [3, 4, 6, 3, 4, 6]
                else:
                    LAB_ROTATION_CYCLE = [1, 3, 6, 4, 1, 3, 6]
                preferred_start = LAB_ROTATION_CYCLE[(sec_idx * 2 + day_idx) % len(LAB_ROTATION_CYCLE)]
                if p_num in (preferred_start, preferred_start + 1):
                    cost = -int(w_sc08 * 0.9)  # Strong bonus matching dynamic (section, day) rotation
                elif p_num in (1, 2):
                    cost = 60 if is_4th_cohort else 0  # Morning lab preferred (4th year banned P1-P2)
                elif p_num in (3, 4, 5):
                    cost = 2  # Morning core lab preferred
                elif p_num in (6, 7):
                    cost = 15  # Afternoon lab less preferred than morning
                else:
                    cost = 80
            else:
                # G09 FIX: Diurnal Pedagogical Alignment (SC-09) & SC-08 Anti-Homogenization
                day_order = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
                day_idx = day_order.index(t_day) if t_day in day_order else 3
                preferred_day_idx = (sec_idx * 2) % len(day_order)
                day_cost = abs(day_idx - preferred_day_idx) * 2

                if sub_type in ("L", "LECTURE"):
                    # Stagger core theory window per section (SC-08 & SC-09)
                    theory_shift = sec_idx % 3
                    if theory_shift == 0:
                        pref_theory_periods = (1, 2, 3)
                    elif theory_shift == 1:
                        pref_theory_periods = (2, 3, 4)
                    else:
                        pref_theory_periods = (3, 4, 5)

                    if p_num in pref_theory_periods:
                        period_cost = -15
                    elif p_num in (1, 2, 3, 4, 5):
                        period_cost = 0  # Morning core theory is preferred across all P1-P5
                    elif p_num in (6, 7):
                        period_cost = 25 # Afternoon theory is acceptable but less preferred
                    elif p_num == 8:
                        period_cost = 50 # Period 8 quiet hour penalty
                    else:
                        period_cost = 10
                elif sub_type == "T":
                    # Stagger preferred tutorial period per section across bookends (P1, P2, P6, P4, P7)
                    tut_stagger = [1, 2, 6, 4, 7]
                    pref_tut_p = tut_stagger[sec_idx % len(tut_stagger)]
                    if p_num == pref_tut_p or p_num in (1, 6):
                        period_cost = 0  # Bookends preferred for tutorials
                    elif p_num in (2, 3, 4, 7):
                        period_cost = 10
                    elif p_num == 8:
                        period_cost = 60 # Period 8 tutorial banned/penalized
                    else:
                        period_cost = 15

                elif any(k in sub_code for k in ("LIB", "LIBRARY")):
                    # HC-14 Mid-Week Library Placement: strictly mid-day (Periods 3, 4, 5), Wednesday or Thursday
                    if p_num in (3, 4, 5):
                        period_cost = -60  # Strong bonus for proper mid-day library placement
                    elif p_num == 6:
                        period_cost = 20   # Period 6 acceptable as fallback
                    else:
                        period_cost = 800  # Banned / heavily penalized for Period 1, Period 2, Period 7, Period 8

                    if t_day == "WED":
                        day_cost = -30     # Wednesday preferred (institutional ground truth 39.3%)
                    elif t_day == "THU":
                        day_cost = -15     # Thursday second preferred (30.0%)
                    else:
                        day_cost = 15
                else:
                    period_cost = p_num * 3

                cost = period_cost + day_cost

                # Gap Row 13: Mathematical tutorials belong in regular classrooms; programming tutorials in labs
                if sub_type == "T":
                    r_type = str(r_meta.get("room_type") or r_meta.get("type") or "").upper()
                    if ConstraintRules.is_mathematical_tutorial(sub_code):
                        if r_type in ("LAB", "COMPUTER_LAB") or "LAB" in r_code.upper():
                            cost += 100  # Soft penalty for scheduling math tutorial in a computer lab
                        else:
                            cost -= 25   # Preferred regular classroom for math tutorial
                    elif ConstraintRules.is_programming_tutorial(sub_code):
                        if r_type in ("LAB", "COMPUTER_LAB") or "LAB" in r_code.upper():
                            cost -= 30   # Bonus for scheduling programming tutorial in computer lab

            # SC-06: GPU Lab Suitability & SC-07: Campus Building Block Locality
            # Use explicit DB gpu_required metadata; never guess GPU need from subject substrings
            # unless legacy VFSTR subject aliases are explicitly enabled.
            is_gpu_sub = bool(ss_meta.get("gpu_required", False)) or (
                os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"
                and any(k in sub_code for k in ("DL", "CV", "MLOP", "GENAI"))
            )
            r_blk = spatial_matrix.get_block(r_code)
            is_gpu_room = bool(r_meta.get("gpu_capable", False) or r_meta.get("room_type") == "gpu_lab")

            if is_gpu_sub and is_gpu_room:
                cost -= int(w_sc06 * 0.45)  # Preferred GPU lab allocation bonus
            elif is_gpu_sub and not is_gpu_room and sub_type in ("P", "LAB"):
                cost += int(w_sc06 * 0.70)  # Non-GPU lab penalty for AI/DL subjects

            # SC-07: Inter-Block Transit Penalty (NB vs AF)
            if r_blk == "AF" and not is_gpu_sub and sub_type not in ("P", "LAB"):
                cost += w_sc07
            elif "U-BLOCK" in str(r_meta.get("block") or "").upper():
                cost -= 5

            # SC-05: Capacity Fit (discourage allocating huge venues to smaller sections)
            if r_cap > sec_cap + 40 and r_cap > 100:
                cost += int(w_sc05 * 0.5)

            # Gap Row 10: Lab-only faculty protection (L=0 faculty should never be placed in theory lectures)
            fname_for_sub = str(ss_meta.get("faculty_name") or "")
            if fname_for_sub and sub_type in ("L", "LECTURE", "THEORY"):
                cadre = (faculty_cadres or {}).get(fname_for_sub, "") if faculty_cadres else ""
                if ConstraintRules.is_lab_only_faculty(fname_for_sub, faculty_cadre=cadre):
                    cost += 1000  # Prohibitive penalty: lab-only faculty must not teach lectures

            # Gap Row 5: Central Library Computer Labs reserved windows (configured via metadata; no hardcoded section codes)
            if ConstraintRules.is_library_lab_slot_reserved(r_code, t_day, p_num):
                sec_code_name = str(sec_meta.get("name") or s_id).upper()
                reserved_codes = {
                    str(x).strip().upper()
                    for x in (r_meta.get("reserved_section_codes") or r_meta.get("reserved_sections") or [])
                    if str(x).strip()
                }
                is_designated = bool(sec_meta.get("allow_reserved_library_lab")) or (
                    bool(reserved_codes) and sec_code_name in reserved_codes
                )
                if not is_designated:
                    cost += 500  # Penalize non-designated section booking reserved library lab

            # SC-05: Section Home Room Anchoring
            sec_name = str(sec_meta.get("name") or s_id)
            anchor_room = get_section_anchor_room(sec_name)
            if anchor_room and sub_type in ("L", "LECTURE", "T", "TUTORIAL"):
                if self.is_room_code_match(r_code, anchor_room):
                    cost -= 350  # Strong bonus for staying in section's assigned home classroom
                else:
                    cost += 350  # Strong penalty for roaming to foreign classrooms
                    # SC-07: Campus Block Locality Guard: Heavily penalize cross-building theory roaming
                    r_blk = ConstraintRules.get_room_block(r_code)
                    anc_blk = ConstraintRules.get_room_block(anchor_room)
                    if r_blk != "UNKNOWN" and anc_blk != "UNKNOWN" and r_blk != anc_blk:
                        cost += 600  # Strict penalty: do not drag students across campus for theory lectures

            # SC-07: Afternoon Room Load Balancing
            if sub_type in ("P", "LAB") and p_num in (6, 7):
                cost -= 5

            # SC-09 & Section 4: Diurnal Pedagogical Shift
            if sub_type in ("L", "LECTURE", "THEORY"):
                if p_num in (1, 2, 3, 4, 5):
                    cost -= int(w_sc09 * 0.5)
                elif p_num in (6, 7, 8):
                    cost += int(w_sc09 * 0.8)
            elif any(k in sub_code for k in ("CRT", "PROJECT", "MINOR", "HONOR")) and p_num in (6, 7, 8):
                cost -= int(w_sc09 * 0.8)

            # SC-09 & Section 5.1: Junior & Contract Faculty Morning Loading Pattern
            # Only apply to theory lectures and tutorials â€” NOT to labs!
            if p_num in (1, 2) and fname and sub_type in ("L", "LECTURE", "T", "TUTORIAL"):
                if ConstraintRules.is_leadership_faculty(fname):
                    cost += 500
                elif faculty_cadres:
                    cadre = (faculty_cadres.get(fname) or "").upper()
                    if any(k in cadre for k in ("ASST", "CONTRACT", "TA", "ASSOCIATE")):
                        cost -= 15

            # SC-12 & Micro-Pattern 8: End-of-Day Quiet Hour
            if p_num == 8 and sub_type in ("L", "LECTURE", "THEORY", "T", "TUTORIAL"):
                cost += w_sc12

            # OE Soft Alignment: Prefer Open Elective in mid-day periods (P3-P5), discourage early morning
            if self.is_oe_subject(sub_code, sub_type):
                if p_num in (3, 4, 5):
                    cost -= 25
                elif p_num == 2:
                    cost += 15

            obj_terms.append(var * cost)

        for rule_idx, target_vars in pin_target_vars.items():
            if not target_vars:
                continue
            matched_vars = pin_match_vars.get(rule_idx, [])
            if not matched_vars:
                model.add(target_vars[0] == 1)
                model.add(target_vars[0] == 0)
            else:
                model.add(sum(matched_vars) >= 1)

        if max_daily_rule_vars:
            for (rule_idx, g_ent, g_day), d_vars in max_daily_rule_vars.items():
                if not d_vars or rule_idx >= len(custom_rules) or rule_idx >= len(custom_rule_categories):
                    continue
                rule_obj, weight_val = custom_rules[rule_idx]
                max_p = int(getattr(rule_obj, "max_periods", 8))
                is_hard_cap = custom_rule_categories[rule_idx] == "HARD"
                if is_hard_cap:
                    model.add(sum(d_vars) <= max_p)
                else:
                    slack = model.new_int_var(0, len(d_vars), f"custom_daily_slack_{rule_idx}_{g_ent}_{g_day}")
                    model.add(sum(d_vars) <= max_p + slack)
                    obj_terms.append(slack * int(weight_val))

        # GAP 13 & Micro-Pattern 8: Student Schedule Compactness / Swiss-Cheese Prevention (SC-11)
        # Formulate complete daily prefix/suffix active indicators so EVERY internal idle hole is penalized.
        w_sc11_base = max(w_sc11, 450)  # Strong dominant weight to prevent holes
        max_p_sc11 = topology.max_period
        for sec in sections:
            s_id = sec["id"]
            sec_topology = _section_topology(s_id) or topology
            max_p_sc11 = sec_topology.max_period
            sec_info_name = str(sec.get("name") or s_id)
            for day in sec_topology.operating_days:
                # Collect active indicator per period y_p
                y_vars: Dict[int, Any] = {}
                for p in range(1, max_p_sc11 + 1):
                    t_id = _section_slot(s_id, day, p) or f"{day}_{p}"
                    v_list = vars_by_sec_slot.get((s_id, t_id), [])
                    if v_list:
                        y_p = model.new_bool_var(f"act_{s_id}_{day}_p{p}")
                        model.add(y_p == sum(v_list))
                        y_vars[p] = y_p
                    else:
                        y_vars[p] = None

                # Prefix active indicators: u_p = 1 iff student started on or before period p
                u_vars: Dict[int, Any] = {}
                for p in range(1, max_p_sc11 + 1):
                    if p == 1:
                        if y_vars[1] is not None:
                            u_vars[1] = y_vars[1]
                        else:
                            u_vars[1] = None
                    else:
                        prev_u = u_vars.get(p - 1)
                        curr_y = y_vars.get(p)
                        if prev_u is not None and curr_y is not None:
                            u_p = model.new_bool_var(f"u_{s_id}_{day}_p{p}")
                            model.add_max_equality(u_p, [prev_u, curr_y])
                            u_vars[p] = u_p
                        elif prev_u is not None:
                            u_vars[p] = prev_u
                        elif curr_y is not None:
                            u_vars[p] = curr_y
                        else:
                            u_vars[p] = None

                # Suffix active indicators: v_p = 1 iff student has class on or after period p
                v_vars: Dict[int, Any] = {}
                for p in range(max_p_sc11, 0, -1):
                    if p == max_p_sc11:
                        if y_vars[max_p_sc11] is not None:
                            v_vars[max_p_sc11] = y_vars[max_p_sc11]
                        else:
                            v_vars[max_p_sc11] = None
                    else:
                        next_v = v_vars.get(p + 1)
                        curr_y = y_vars.get(p)
                        if next_v is not None and curr_y is not None:
                            v_p = model.new_bool_var(f"v_{s_id}_{day}_p{p}")
                            model.add_max_equality(v_p, [next_v, curr_y])
                            v_vars[p] = v_p
                        elif next_v is not None:
                            v_vars[p] = next_v
                        elif curr_y is not None:
                            v_vars[p] = curr_y
                        else:
                            v_vars[p] = None

                # Detect and penalize every internal hole at p in 2..(max_p_sc11 - 1)
                for p in range(2, max_p_sc11):
                    u_prev = u_vars.get(p - 1)
                    v_next = v_vars.get(p + 1)
                    curr_y = y_vars.get(p)
                    if u_prev is not None and v_next is not None:
                        is_hole = model.new_bool_var(f"hole_{s_id}_{day}_p{p}")
                        if curr_y is not None:
                            model.add(is_hole >= u_prev + v_next - curr_y - 1)
                        else:
                            model.add(is_hole >= u_prev + v_next - 1)

                        # Heavily penalize all internal idle holes (P3, P4, P5 mid-day core holes penalized at 1500)
                        hole_penalty = 1500 if p in (3, 4, 5) else 800
                        obj_terms.append(is_hole * hole_penalty)

                # Special P4 Sandwich Guard: Force P3-P4-P5 theory contiguity
                y3 = y_vars.get(3)
                y4 = y_vars.get(4)
                y5 = y_vars.get(5)
                if y3 is not None and y4 is not None and y5 is not None:
                    p4_sandwich = model.new_bool_var(f"p4_sandwich_{s_id}_{day}")
                    model.add(p4_sandwich >= y3 + y5 - y4 - 1)
                    obj_terms.append(p4_sandwich * 2500)

                # Rule: First Hours (Period 1) Must NOT Be Empty on Active Days
                # Penalize empty Period 1 whenever subsequent periods (P2..P5) are active
                # GUARD (Fix F1 / Conflict R2): Skip this penalty for PG, BS(DS), and senior sections where P1 is intentionally blank
                sec_info_name = str(sec.get("name") or s_id)
                parsed_cohort_yr = self._parse_section_year(sec, s_id)
                is_4th_cohort = parsed_cohort_yr == 4
                is_3rd_cohort = parsed_cohort_yr == 3
                is_2nd_cohort = parsed_cohort_yr == 2
                is_core_cohort = is_4th_cohort or is_3rd_cohort or is_2nd_cohort

                # Period 1 Anchor for non-4th year sections:
                # Reference pre-built y_vars[p] (== sum(v_list)) instead of re-summing
                # hundreds of raw x variables per constraint (~50x fewer linear nonzeros).
                if not is_4th_cohort:
                    y1 = y_vars.get(1)
                    if y1 is not None:
                        for p_other in (2, 3, 4, 5, 6, 7):
                            y_other = y_vars.get(p_other)
                            if y_other is not None:
                                empty_p1_var = model.new_bool_var(f"empty_first_hour_{s_id}_{day}_p{p_other}")
                                model.add(empty_p1_var >= y_other - y1)
                                obj_terms.append(empty_p1_var * 5000)
                        y2 = y_vars.get(2)
                        if y2 is not None:
                            gap_p1 = model.new_bool_var(f"p1_p2_contig_{s_id}_{day}")
                            model.add(gap_p1 >= y2 - y1)
                            obj_terms.append(gap_p1 * 5000)

                # Solid Morning Core Bridge Constraints: Generalized to Years 2, 3, and 4 (Weight: 1,500)
                if is_core_cohort:
                    y3_core = y_vars.get(3)
                    y4_core = y_vars.get(4)
                    y5_core = y_vars.get(5)

                    if is_4th_cohort and y3_core is not None:
                        for p_other in (4, 5, 6, 7, 8):
                            y_other = y_vars.get(p_other)
                            if y_other is not None:
                                empty_p3_var = model.new_bool_var(f"empty_p3_anchor_{s_id}_{day}_p{p_other}")
                                model.add(empty_p3_var >= y_other - y3_core)
                                obj_terms.append(empty_p3_var * 1500)

                    # Solid Morning Core: Unbroken continuity across Periods 3, 4, 5
                    for p_aft in (6, 7, 8):
                        y_aft = y_vars.get(p_aft)
                        if y_aft is not None:
                            if y3_core is not None:
                                gap3 = model.new_bool_var(f"hole_p3_{s_id}_{day}_p{p_aft}")
                                model.add(gap3 >= y_aft - y3_core)
                                obj_terms.append(gap3 * 1500)
                            if y4_core is not None:
                                gap4 = model.new_bool_var(f"hole_p4_{s_id}_{day}_p{p_aft}")
                                model.add(gap4 >= y_aft - y4_core)
                                obj_terms.append(gap4 * 1500)
                            if y5_core is not None:
                                gap5 = model.new_bool_var(f"hole_p5_{s_id}_{day}_p{p_aft}")
                                model.add(gap5 >= y_aft - y5_core)
                                obj_terms.append(gap5 * 1500)

                    # Morning contiguity: if P4 active -> P3 active; if P5 active -> P4 active
                    if y3_core is not None and y4_core is not None:
                        gap_p3 = model.new_bool_var(f"morning_contig_p3_{s_id}_{day}")
                        model.add(gap_p3 >= y4_core - y3_core)
                        obj_terms.append(gap_p3 * 1500)
                    if y4_core is not None and y5_core is not None:
                        gap_p4 = model.new_bool_var(f"morning_contig_p4_{s_id}_{day}")
                        model.add(gap_p4 >= y5_core - y4_core)
                        obj_terms.append(gap_p4 * 1500)

                    # Period 6 Bridge: If P5 is active AND Minors/P8 is active (P7 or P8), Period 6 must not be empty!
                    y6_core = y_vars.get(6)
                    if y5_core is not None and y6_core is not None:
                        for p_aft in (7, 8):
                            y_aft = y_vars.get(p_aft)
                            if y_aft is not None:
                                p6_gap = model.new_bool_var(f"hole_p6_{s_id}_{day}_p{p_aft}")
                                model.add(p6_gap >= y5_core + y_aft - y6_core - 1)
                                obj_terms.append(p6_gap * 1500)

                # Prioritize morning lab placement over afternoon idle mornings:
                lab_p6_vars = vars_by_sec_lab_day_period.get((s_id, day, 6), [])
                if lab_p6_vars:
                    if not ConstraintRules.is_blank_morning_cohort(sec_info_name):
                        y_morn1 = [y_vars[pm] for pm in (1, 2) if y_vars.get(pm) is not None]
                        if y_morn1:
                            idle_morn1 = model.new_bool_var(f"idle_morn1_aft_lab_{s_id}_{day}")
                            model.add(idle_morn1 >= sum(lab_p6_vars) - sum(y_morn1))
                            obj_terms.append(idle_morn1 * 800)

                    y_morn2 = [y_vars[pm] for pm in (3, 4) if y_vars.get(pm) is not None]
                    if y_morn2:
                        idle_morn2 = model.new_bool_var(f"idle_morn2_aft_lab_{s_id}_{day}")
                        model.add(idle_morn2 >= sum(lab_p6_vars) - sum(y_morn2))
                        obj_terms.append(idle_morn2 * 800)

        # InstructorFairness (CPSolver criterion): balance prime morning hours (P3-P5) across faculty
        # Only applies when multiple faculty have >= 2 non-lab slots so SC-08 lab-start rotation is never distorted.
        fac_prime_by_name: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
        fac_total_by_name: Dict[str, int] = defaultdict(int)
        for (fname, t_id), v_list in vars_by_fac_slot.items():
            fac_total_by_name[fname] += len(v_list)
            t_meta = slot_by_id.get(t_id)
            if t_meta and int(t_meta.get("period", 0) or 0) in (3, 4, 5):
                fac_prime_by_name[fname].extend(v_list)
        eligible_fairness_facs = [fn for fn, tot in fac_total_by_name.items() if tot >= 2 and fn in fac_prime_by_name]
        if len(eligible_fairness_facs) >= 2 and len(sections) >= 2:
            fac_prime_exprs = []
            for idx_f, fname in enumerate(sorted(eligible_fairness_facs)):
                p_vars = fac_prime_by_name[fname]
                f_prime = model.new_int_var(0, 18, f"fac_prime_{idx_f}")
                model.add(f_prime == sum(p_vars))
                fac_prime_exprs.append(f_prime)
            max_prime = model.new_int_var(0, 18, "fac_prime_max")
            min_prime = model.new_int_var(0, 18, "fac_prime_min")
            model.add_max_equality(max_prime, fac_prime_exprs)
            model.add_min_equality(min_prime, fac_prime_exprs)
            obj_terms.append((max_prime - min_prime) * 10)

        if self.config.class_coverage_only:
            # Class-only generation deliberately ignores room/staffing and
            # soft-placement preferences, but demand slack must still have a
            # direction: maximize the number of required periods placed.
            # Without this objective CP-SAT may choose any feasible partial
            # schedule because missing-slot/session slack is otherwise free.
            coverage_vars = [
                variable
                for component_vars in vars_by_sec_sub.values()
                for variable in component_vars
            ]
            if coverage_vars:
                model.maximize(cp_model.LinearExpr.Sum(coverage_vars))
        elif obj_terms:
            model.minimize(cp_model.LinearExpr.Sum(obj_terms))

        # 11. CP-SAT Solver Tuning Parameters & Neuro-Symbolic Warm-Start Fusion
        # Explicit warm_start_hints=[] or auto_warm_start=False produces a TRUE zero-hint model.
        hinted_slots: Set[Tuple[Any, Any]] = set()
        _explicit_empty_hints = warm_start_hints is not None and len(warm_start_hints) == 0
        _allow_auto_hints = _eff_auto_warm_start and not _explicit_empty_hints and not _deadline.is_expired(reserve_seconds=1.0)
        _external_hints_added = 0
        _auto_hints_added = 0

        if warm_start_hints is None and _allow_auto_hints:
            try:
                from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
                # Only import laya_service (which initializes PyTorch / probes network endpoints)
                # when an explicit LAYA_SERVICE_URL is configured; otherwise keep deterministic
                # warm-start hint generation torch-free and network-free.
                _laya_router = None
                _laya_url = os.getenv("LAYA_SERVICE_URL", "").strip()
                _laya_disabled = os.getenv("LAYA_DISABLED", "false").strip().lower() == "true"
                if _laya_url and not _laya_disabled:
                    from app.services.laya_service import laya_engine
                    _laya_router = getattr(laya_engine, "_router", None)
                warm_start_hints = LayaCPSATIntegrator.generate_warm_start_hints(
                    sections=sections,
                    section_subjects=section_subjects,
                    rooms=rooms,
                    time_slots=time_slots,
                    caller="csat_solver_fallback",
                    laya_router=_laya_router,
                )
            except Exception as exc:  # noqa: BLE001 - optional warm-start integration
                logger.debug("Warm-start hint generation failed", exc_info=exc)

        _x_str_lookup: Optional[Dict[Tuple[str, str, str, str], Any]] = None

        def _resolve_hint_var(s_id: Any, sub_id: Any, sub_code: Any, r_id: Any, t_id: Any) -> Any:
            nonlocal _x_str_lookup
            var = x.get((s_id, sub_id, r_id, t_id))
            if var is not None:
                return var
            # Normalized string-key fallback so hints emitted with str IDs (e.g. DSATUR)
            # match int-keyed CP-SAT decision variables cleanly (NEW-22 / V7).
            if _x_str_lookup is None:
                _x_str_lookup = {
                    (str(xs), str(xsub), str(xr), str(xt)): xv
                    for (xs, xsub, xr, xt), xv in x.items()
                }
            var = _x_str_lookup.get((str(s_id), str(sub_id), str(r_id), str(t_id)))
            if var is not None:
                return var
            is_room_pending = bool(getattr(self.config, "class_coverage_only", False))
            _sec_cands = sec_subjs_by_sec.get(s_id)
            if _sec_cands is None and s_id is not None:
                _s_str = str(s_id)
                for _k, _v in sec_subjs_by_sec.items():
                    if str(_k) == _s_str:
                        _sec_cands = _v
                        s_id = _k
                        break
            for cand_ss in (_sec_cands or []):
                if (
                    cand_ss.get("subject_id") == sub_id
                    or (sub_id is not None and str(cand_ss.get("subject_id")) == str(sub_id))
                    or (sub_id is not None and cand_ss.get("_raw_subject_id") == sub_id)
                    or (sub_id is not None and str(cand_ss.get("subject_record_id")) == str(sub_id))
                    or (sub_code and str(cand_ss.get("subject_code") or "").strip().upper() == str(sub_code).strip().upper())
                ):
                    c_sub_id = cand_ss.get("subject_id")
                    var = x.get((s_id, c_sub_id, r_id, t_id))
                    if var is None:
                        var = _x_str_lookup.get((str(s_id), str(c_sub_id), str(r_id), str(t_id)))
                    if var is not None:
                        return var
                    if is_room_pending:
                        for pr in (cand_ss.get("policy_allowed_room_codes") or []):
                            var = x.get((s_id, c_sub_id, pr, t_id))
                            if var is not None:
                                return var
            return None

        mapped_hint_coords = []
        _hinted_var_indices: Set[int] = set()
        if warm_start_hints:
            for hint in warm_start_hints:
                s_id = hint.get("section_id")
                sub_id = hint.get("subject_id")
                sub_code = hint.get("subject_code")
                r_id = hint.get("room_id")
                t_id = hint.get("time_slot_id")
                var = _resolve_hint_var(s_id, sub_id, sub_code, r_id, t_id)
                if var is not None:
                    v_idx = int(var.Index())
                    if v_idx in _hinted_var_indices:
                        continue
                    _hinted_var_indices.add(v_idx)
                    model.add_hint(var, 1)
                    hinted_slots.add((s_id, t_id))
                    mapped_hint_coords.append((s_id, sub_id, t_id))
                    _external_hints_added += 1
        if mapped_hint_coords:
            try:
                from app.observability.solver_trace_hooks import record_warm_start_mapping
                record_warm_start_mapping(mapped_coords=mapped_hint_coords)
            except Exception:
                pass

        # Supplement unhinted slots with DSatur Graph Coloring Chromatic Upper Bounds
        # ONLY when automatic warm-start hints are allowed (never contaminate explicit zero-hint controls).
        if _allow_auto_hints:
            try:
                try:
                    from backend.solver.graph_feasibility import TimetableConflictGraph
                except ImportError:
                    from solver.graph_feasibility import TimetableConflictGraph

                conflict_graph = TimetableConflictGraph(
                    sections,
                    section_subjects,
                    max_slots_per_week=len(usable_slots),
                    elective_baskets=eff_elective_baskets,
                )
                auto_hints = conflict_graph.generate_warm_start_hints(usable_slots, rooms)
                for hint in auto_hints:
                    s_id = hint.get("section_id")
                    t_id = hint.get("time_slot_id")
                    if (s_id, t_id) not in hinted_slots:
                        sub_id = hint.get("subject_id")
                        sub_code = hint.get("subject_code")
                        r_id = hint.get("room_id")
                        var = _resolve_hint_var(s_id, sub_id, sub_code, r_id, t_id)
                        if var is not None:
                            v_idx = int(var.Index())
                            if v_idx in _hinted_var_indices:
                                continue
                            _hinted_var_indices.add(v_idx)
                            model.add_hint(var, 1)
                            hinted_slots.add((s_id, t_id))
                            _auto_hints_added += 1
            except Exception as exc:  # noqa: BLE001 - warm-start hints are optional
                logger.debug("Graph warm-start hint generation failed", exc_info=exc)

        model_ready_perf_counter = time.perf_counter()
        try:
            model_variable_count = len(model.proto.variables)
            model_constraint_count = len(model.proto.constraints)
            model_hint_count = len(model.proto.solution_hint.vars)
        except Exception:
            model_variable_count = None
            model_constraint_count = None
            model_hint_count = _external_hints_added + _auto_hints_added

        solver: Any = cp_model.CpSolver()
        params = solver.parameters
        _cfg_timeout = float(self.config.timeout_seconds)
        _remaining_for_cpsat = _deadline.remaining()
        # Honor shared end-to-end monotonic deadline rather than resetting full timeout for CP-SAT.
        _effective_cpsat_timeout = max(0.05, min(_cfg_timeout, _remaining_for_cpsat)) if _remaining_for_cpsat > 0.05 else 0.0
        params.max_time_in_seconds = _effective_cpsat_timeout
        _rel_gap = float(getattr(self.config, "relative_gap_limit", 0.05))
        params.relative_gap_limit = max(0.0, _rel_gap)
        # (uses module-level `os` import; do not shadow locally)
        _cpu_count = os.cpu_count() or 8
        # FIX (stop-start): For large hierarchical runs (many stages), cap workers to 4.
        # Running 16 workers per stage â†’ teardown â†’ setup 16 workers for next stage
        # causes 0.5-2s OS scheduler thrash between every stage, visible as "pauses" in frontend.
        # For small runs (<10 sections), use all available cores for maximum throughput.
        _total_sections_hint = getattr(self.config, 'total_sections', 0) or getattr(self.config, '_total_sections', 0) or 0
        if _total_sections_hint >= 30:
            params.num_search_workers = 4   # Large run: minimal worker thrash between 39 stages
        elif _total_sections_hint >= 10:
            params.num_search_workers = max(4, min(8, _cpu_count))
        else:
            params.num_search_workers = max(4, min(16, _cpu_count))  # Small run: full parallel
        if self.config.num_search_workers is not None:
            if self.config.num_search_workers < 1:
                raise ValueError("num_search_workers must be at least 1")
            params.num_search_workers = self.config.num_search_workers
        if self.config.random_seed is not None:
            params.random_seed = self.config.random_seed
        params.cp_model_presolve = True
        _tight_large_stage = _total_sections_hint >= 100 and _effective_cpsat_timeout < 2.0
        params.linearization_level = 0 if _tight_large_stage else int(getattr(self.config, "linearization_level", 1))
        params.cp_model_probing_level = 0 if _tight_large_stage else 1  # Avoid spending sub-2s budgets in probing
        params.search_branching = cp_model.PORTFOLIO_SEARCH
        if getattr(self.config, "stop_after_first_solution", False) or _tight_large_stage:
            params.stop_after_first_solution = True
        # FIX (stop-start): log_search_progress=True causes CP-SAT to flush a progress line
        # to stderr every few seconds â€” each flush is a synchronous write that creates a
        # visible 100-500ms pause in the solver output stream. Disable for large runs.
        params.log_search_progress = False if _total_sections_hint >= 5 else True

        # Stage search duration cap: prevent indefinite soft-score grinding in multi-section batches
        _stage_search_cap: Optional[float] = None
        _cfg_timeout = _effective_cpsat_timeout
        if _total_sections_hint >= 30:
            _stage_search_cap = min(_cfg_timeout, 15.0 if len(sections) > 1 else 8.0)
        elif _total_sections_hint >= 10:
            _stage_search_cap = min(_cfg_timeout, max(2.5, _cfg_timeout * 0.65) if _cfg_timeout <= 15.0 else (15.0 if len(sections) > 1 else 10.0))
        elif _total_sections_hint >= 5:
            _stage_search_cap = min(_cfg_timeout, max(2.5, _cfg_timeout * 0.70) if _cfg_timeout <= 15.0 else (18.0 if len(sections) > 1 else 12.0))

        cb = LiveSolutionCallback(
            progress_callback,
            max_search_time=_stage_search_cap,
            min_search_time=1.5,
            demand_slack_vars=demand_slack_vars,
            cancel_check=cancel_check,
            deadline_monotonic=_deadline.deadline_monotonic,
        )

        if callable(cancel_check) and cancel_check():
            return {
                "status": "CANCELLED",
                "optimality_scope": "NONE",
                "objective_contract_honored": False,
                "runtime_seconds": round(max(0.0, time.perf_counter() - start_perf_counter), 2),
                "hard_violations": 0,
                "soft_violations": 0,
                "entries_count": 0,
                "entries": [],
                "schedule": [],
                "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                "completion_rate": 0.0,
                "is_complete": False,
                "demand_report": None,
                "solver_diagnostics": {"cancelled_before_cpsat": True},
            }
        _cpsat_invoked = False
        # Recheck after setup and cancellation polling. Leave time for native
        # search shutdown, entry extraction and validation within the same budget.
        _available = min(_effective_cpsat_timeout, _deadline.remaining())
        _search_budget = _available - min(0.15 * _available, 0.05 * self.config.timeout_seconds)
        _effective_cpsat_timeout = _search_budget if _search_budget > 0.05 else 0.0
        params.max_time_in_seconds = _effective_cpsat_timeout
        if _effective_cpsat_timeout <= 0.0:
            status = cp_model.UNKNOWN
        else:
            from backend.solver.cooperative_stop import solve_interruptibly
            status = solve_interruptibly(solver, model, cancel_check, cb)
            _cpsat_invoked = True
            if cb._cancelled or (callable(cancel_check) and cancel_check()):
                return {
                    "status": "CANCELLED",
                    "optimality_scope": "NONE",
                    "objective_contract_honored": False,
                    "runtime_seconds": round(max(0.0, time.perf_counter() - start_perf_counter), 2),
                    "hard_violations": 0,
                    "soft_violations": 0,
                    "entries_count": 0,
                    "entries": [],
                    "schedule": [],
                    "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                    "completion_rate": 0.0,
                    "is_complete": False,
                    "demand_report": None,
                    "solver_diagnostics": {"cancelled_during_cpsat": True},
                }
        cp_sat_done_perf_counter = time.perf_counter()
        runtime = max(0.0, cp_sat_done_perf_counter - start_perf_counter)
        logger.info("[CP-SAT Solver] Solve finished: status=%s (%s), runtime=%.2fs", status, solver.status_name(status), runtime)
        if _cpsat_invoked:
            for stat_line in solver.response_stats().strip().splitlines():
                logger.info("[CP-SAT Solver Stats] %s", stat_line)
        else:
            logger.warning("[CP-SAT Solver] Skipped solver.solve() because effective timeout <= 0.0s (deadline exhausted before CP-SAT).")
        if status == cp_model.UNKNOWN:
            sol_info = solver.solution_info() if (_cpsat_invoked and hasattr(solver, "solution_info")) else "skipped_deadline_exhausted"
            logger.warning(
                "[CP-SAT Solver] Returned UNKNOWN: timeout=%.2fs, variables=%s, constraints=%s, solution_info=%r",
                float(getattr(self.config, "timeout_seconds", 0.0) or 0.0),
                model_variable_count,
                model_constraint_count,
                sol_info,
            )
        is_feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

        entries = []
        if is_feasible:
            # High-performance O(1) metadata lookup tables
            sec_by_id = {s["id"]: s for s in sections}
            sec_subj_map = {(ss.get("section_id") or ss.get("sectionId"), ss.get("subject_id") or ss.get("subjectId")): ss for ss in section_subjects}
            # Fallback map by subject_id alone
            subj_only_map = {ss.get("subject_id") or ss.get("subjectId"): ss for ss in section_subjects}
            room_by_id = {r["id"]: r for r in rooms}
            room_by_id[self.VIRTUAL_LIB_ROOM["id"]] = self.VIRTUAL_LIB_ROOM
            slot_by_id = {t["id"]: t for t in time_slots}

            # Fast lookup for locked combined cohort slot faculty assignments
            lock_fac_lookup = {}
            if locked_slot_assignments:
                for lock in locked_slot_assignments:
                    l_sec = str(lock.get("section_id") or "").strip().upper()
                    l_day = str(lock.get("day") or "").strip().upper()
                    l_p = str(lock.get("period") or "").strip()
                    l_sub = str(lock.get("subject_code") or "").strip().upper()
                    l_sub_base = self.get_base_subject_code(l_sub)
                    l_fac = lock.get("faculty") or lock.get("faculty_name")
                    if l_fac:
                        lock_fac_lookup[(l_sec, l_day, l_p, l_sub)] = l_fac
                        if l_sub_base:
                            lock_fac_lookup[(l_sec, l_day, l_p, l_sub_base)] = l_fac

            # Direct O(K) iteration over instantiated decision variables (25x faster than 4-nested loops)
            for (s_id, sub_id, r_id, t_id), var in x.items():
                if solver.value(var) == 1:
                    sec = sec_by_id.get(s_id, {})
                    ss = sec_subj_map.get((s_id, sub_id)) or subj_only_map.get(sub_id, {})
                    r = room_by_id.get(r_id, {})
                    t = slot_by_id.get(t_id, {})

                    sec_name = sec.get("name") or s_id
                    sub_code = ss.get("subject_code") or ss.get("subject_id") or sub_id
                    sub_name = ss.get("subject_name") or ss.get("name") or sub_code
                    room_code = r.get("code") or r.get("id") or r_id
                    fac_name = ss.get("faculty_name") or ""
                    if fac_name:
                        fac_name = str(fac_name).strip()
                    if fac_name.upper() in self._PLACEHOLDER_FACULTY:
                        fac_name = ""

                    # Combined cohort inheritance: if this slot was locked from primary section, inherit primary teacher
                    sec_name_u = sec_name.strip().upper()
                    sub_code_u = str(sub_code).strip().upper()
                    sub_base_u = self.get_base_subject_code(sub_code_u)
                    t_day_u = self._canon_day(t.get("day") or "")
                    t_p_str = str(t.get("period") or "").strip()
                    locked_fac = (
                        lock_fac_lookup.get((sec_name_u, t_day_u, t_p_str, sub_code_u))
                        or lock_fac_lookup.get((sec_name_u, t_day_u, t_p_str, sub_base_u))
                        or lock_fac_lookup.get((sec_name_u.replace("-A", ""), t_day_u, t_p_str, sub_code_u))
                        or lock_fac_lookup.get((sec_name_u.replace("-A", ""), t_day_u, t_p_str, sub_base_u))
                        or lock_fac_lookup.get((f"{sec_name_u}-A", t_day_u, t_p_str, sub_code_u))
                        or lock_fac_lookup.get((f"{sec_name_u}-A", t_day_u, t_p_str, sub_base_u))
                    )
                    co_facs = [
                        str(c).strip() for c in (ss.get("co_faculty") or [])
                        if c and str(c).strip().upper() not in self._PLACEHOLDER_FACULTY
                    ]
                    if locked_fac and str(locked_fac).strip().upper() not in self._PLACEHOLDER_FACULTY:
                        fac_name = str(locked_fac).strip()
                        co_facs = []
                    all_facs = ([fac_name] if fac_name else []) + [c for c in co_facs if c != fac_name]
                    sub_type = str(ss.get("subject_type", "L")).upper()
                    is_idp = self.is_idp_subject(sub_code, sub_type, sub_name)
                    c_slots_def = ss.get("continuous_slots", 1) or 1
                    if is_idp:
                        span = 2
                    elif sub_type in ("P", "LAB") or "(P)" in sub_code_u:
                        span = min(2, int(c_slots_def) if c_slots_def else 2)
                    else:
                        span = min(2, int(c_slots_def))
                    is_lab_assignment = is_idp or sub_type in ("P", "LAB") or "(P)" in sub_code_u
                    if is_lab_assignment:
                        active_session_spans = [
                            lab_start_span_by_var_id.get(id(start_var), span)
                            for start_var in lab_start_covering_vars.get((s_id, sub_id, r_id, t_id), [])
                            if solver.value(start_var) == 1
                        ]
                        if active_session_spans:
                            span = max(active_session_spans)
                    if is_idp and sub_type == "L":
                        sub_type = "IDP"

                    emitted_sub_id = ss.get("_raw_subject_id", sub_id)
                    _sec_strength_raw = sec.get("student_count", sec.get("strength"))
                    _sub_prof_for_emit = eff_subject_profiles.get(sub_id) or eff_subject_profiles.get(emitted_sub_id) or eff_subject_profiles.get(str(emitted_sub_id)) or eff_subject_profiles.get(sub_code) or {}
                    _lab_batch_req = bool(
                        isinstance(_sub_prof_for_emit, dict) and _sub_prof_for_emit.get("lab_batch_required")
                    ) or bool(ss.get("lab_batch_required"))
                    _eff_strength = _sec_strength_raw
                    if _lab_batch_req and _sec_strength_raw is not None:
                        _sec_batches_emit = (
                            eff_section_batches.get(s_id)
                            or eff_section_batches.get(str(s_id))
                            or eff_section_batches.get(sec.get("section_record_id"))
                            or []
                        )
                        _b_counts = [
                            int(b.get("student_count"))
                            for b in _sec_batches_emit
                            if isinstance(b, dict) and isinstance(b.get("student_count"), int) and b.get("student_count") > 0
                        ]
                        if _b_counts:
                            _eff_strength = max(_b_counts)
                        else:
                            try:
                                _eff_strength = (int(_sec_strength_raw) + 1) // 2
                            except (TypeError, ValueError):
                                _eff_strength = _sec_strength_raw
                    emitted_entry = {
                        "id": f"{s_id}_{emitted_sub_id}_{t_id}",
                        "section_id": s_id,
                        "section_record_id": sec.get("section_record_id"),
                        "section": sec_name,
                        "sectionName": sec_name,
                        "shift_code": str(t.get("shift_id") or sec.get("shift_code") or "REGULAR").strip().upper(),
                        "subject_id": emitted_sub_id,
                        # Source identities are provenance only. They let
                        # downstream validation bind a candidate to the
                        # SectionSubject/Subject rows without inventing a
                        # canonical component ID or faculty-role authority.
                        "section_subject_record_id": ss.get("section_subject_record_id"),
                        "subject_record_id": ss.get("subject_record_id"),
                        "activity_type": ss.get("activity_type"),
                        "subject": sub_name,
                        "subject_code": sub_code,
                        "subjectCode": sub_code,
                        "subject_name": sub_name,
                        "subjectName": sub_name,
                        "room_id": r_id,
                        "room": room_code,
                        "room_code": room_code,
                        "room_type": r.get("room_type"),
                        "roomCode": room_code,
                        "room_capacity": r.get("capacity"),
                        "time_slot_id": t_id,
                        "day": t.get("day"),
                        "period": t.get("period"),
                        "faculty": fac_name,
                        "faculty_id": ss.get("faculty_id"),
                        "student_count": _sec_strength_raw,
                        "effective_strength": _eff_strength,
                        "lab_batch_required": _lab_batch_req,
                        "is_projected_sibling": bool(span > 1),
                        "facultyName": fac_name,
                        "facultyNames": all_facs,
                        "type": sub_type,
                        "entry_type": sub_type,
                        "subject_type": sub_type,
                        "subjectType": sub_type,
                        "total_slots_needed": ss.get("total_slots_needed"),
                        "gpu_required": bool(ss.get("gpu_required", False)),
                        "span_periods": span,
                        "spanPeriods": span
                    }
                    inst_id_val = ss.get("institution_id") if ss.get("institution_id") is not None else sec.get("institution_id")
                    if inst_id_val is not None:
                        emitted_entry["institution_id"] = inst_id_val
                    acad_year_val = ss.get("academic_year") or sec.get("academic_year")
                    if acad_year_val:
                        emitted_entry["academic_year"] = acad_year_val
                    sess_id_val = ss.get("session_id") or sec.get("session_id")
                    if sess_id_val is not None:
                        emitted_entry["session_id"] = sess_id_val
                    entries.append(emitted_entry)

        status_str = {
            cp_model.OPTIMAL: "OPTIMAL",
            cp_model.FEASIBLE: "FEASIBLE",
            cp_model.INFEASIBLE: "INFEASIBLE",
            cp_model.MODEL_INVALID: "MODEL_INVALID",
            cp_model.UNKNOWN: "UNKNOWN",
        }.get(status, "UNRECOGNIZED")
        engine_status_str = status_str
        demand_report = None
        try:
            from backend.solver.demand_ledger import CurriculumDemandLedger
            is_provisional = bool(getattr(self.config, "provisional_class_coverage", False))
            ledger = CurriculumDemandLedger.build_from_section_subjects(
                sections=sections,
                section_subjects=raw_section_subjects,
                institution_id=int(getattr(self.config, "institution_id", 1) or 1),
                inject_institutional_slots=_should_inject_institutional_slots(
                    self.config, len(sections), allow_dynamic_calendar=is_dynamic_calendar
                ) and not is_provisional,
                apply_academic_normalizations=not is_provisional,
            )
            demand_report = ledger.reconcile_solution(entries)
        except Exception:
            logger.exception("[CP-SAT Solver] Canonical demand reconciliation failed")
        demand_integrity_violations = 0
        if demand_report:
            demand_integrity_violations = (
                demand_report.total_unscheduled_periods + demand_report.total_excess_periods
                + demand_report.total_unmapped_periods + demand_report.total_duplicate_periods
            )
        elif engine_status_str in ("OPTIMAL", "FEASIBLE"):
            demand_integrity_violations = 1

        status_demotion = build_status_demotion_reasons(
            engine_status=engine_status_str,
            demand_report=demand_report,
            inherited_faculty_consecutive_conflicts=inherited_faculty_consecutive_conflicts,
        )
        if status_demotion is not None:
            # The engine found an incumbent, but an independent post-solve gate
            # makes this stage diagnostic-only. Preserve PARTIAL semantics and
            # explain which gate caused the demotion.
            status_str = "PARTIAL"
        p08_domain_report = p08_domains.as_dict()
        solver_telemetry = solver_status_diagnostics(solver, status, cp_model, runtime)
        _obj_val = None
        _best_bound = None
        _rel_gap_achieved = None
        if is_feasible:
            try:
                _obj_val = float(solver.objective_value)
                _best_bound = float(solver.best_objective_bound)
                denom = max(1.0, abs(_obj_val))
                _rel_gap_achieved = round(abs(_obj_val - _best_bound) / denom, 6)
            except Exception:
                pass
        status_str, _optimality_scope = _certify_cp_status(status_str, _obj_val, _best_bound)
        logger.info(
            "[CP-SAT Solver] Returning result: status=%s, entries=%d, runtime=%.2fs",
            status_str, len(entries), round(runtime, 2)
        )
        solver_telemetry.update({
            "external_hint_count": _external_hints_added,
            "auto_hint_count": _auto_hints_added,
            "total_model_hints_added": model_hint_count,
            "effective_cpsat_timeout_seconds": round(_effective_cpsat_timeout, 4),
            "configured_relative_gap_limit": _rel_gap,
            "objective_value": _obj_val,
            "best_objective_bound": _best_bound,
            "relative_gap_achieved": _rel_gap_achieved,
            "optimality_scope": _optimality_scope,
            "objective_contract_honored": _objective_contract_honored,
            "deadline_exhausted_before_cpsat": _effective_cpsat_timeout <= 0.0,
        })
        if status == cp_model.INFEASIBLE and custom_rules and not _deadline.is_expired(reserve_seconds=1.5):
            try:
                def _iis_builder(iis_model: Any, add_assumed: Any) -> None:
                    # Probe custom-rule interactions via solver-native IIS assumptions
                    slot_var = iis_model.new_int_var(1, topology.max_period, "slot_probe")
                    for idx_r, (rule, _w) in enumerate(custom_rules[:25]):
                        if isinstance(rule, BanSlot):
                            add_assumed(f"ban_{rule.day}_P{rule.period}_{idx_r}", iis_model.add(slot_var != rule.period))
                iis_res = self.extract_iis_assumptions(_iis_builder, timeout_seconds=1.5)
                if iis_res.get("iis_core"):
                    solver_telemetry["iis_core"] = iis_res["iis_core"]
            except Exception:
                logger.debug("[CP-SAT Solver] Optional IIS diagnostic skipped", exc_info=True)
        solver_telemetry.update({
            "pre_model_setup_seconds": round(model_build_perf_counter - start_perf_counter, 6),
            "model_build_seconds": round(model_ready_perf_counter - model_build_perf_counter, 6),
            "post_cp_sat_seconds": round(max(0.0, time.perf_counter() - cp_sat_done_perf_counter), 6),
            "model_variable_count": model_variable_count,
            "model_constraint_count": model_constraint_count,
        })
        try:
            from app.observability.solver_trace_hooks import record_cpsat_solve_stage

            record_cpsat_solve_stage(
                sections_count=len(sections),
                subjects_count=len(section_subjects),
                rooms_count=len(rooms),
                status_str=status_str,
                entries_count=len(entries),
                runtime_seconds=runtime,
                model_variable_count=model_variable_count,
                model_constraint_count=model_constraint_count,
                p08_domain_report=p08_domain_report,
                solver_telemetry=solver_telemetry,
                warm_start_hints_count=model_hint_count,
                custom_rules_count=len(custom_rules or []),
                is_hierarchical_stage=False,
            )
        except Exception:
            pass
        logger.info(
            "[CP-SAT Profile] pre_model_setup=%.3fs model_build=%.3fs variables=%s constraints=%s cp_sat_wall=%.3fs",
            solver_telemetry["pre_model_setup_seconds"],
            solver_telemetry["model_build_seconds"],
            model_variable_count, model_constraint_count,
            solver_telemetry.get("wall_time_seconds") or 0.0,
        )
        try:
            import hashlib
            import json
            import platform
            import ortools

            def _canonicalize_input(value: Any) -> Any:
                if isinstance(value, dict):
                    return {str(k): _canonicalize_input(v) for k, v in sorted(value.items(), key=lambda pair: str(pair[0]))}
                if isinstance(value, (set, frozenset)):
                    return sorted((_canonicalize_input(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True, default=str))
                if isinstance(value, (list, tuple)):
                    return [_canonicalize_input(v) for v in value]
                return value

            _snapshot = {
                "sections": sections, "section_subjects": section_subjects, "rooms": rooms,
                "time_slots": time_slots, "blocked_room_slots": blocked_room_slots or [],
                "blocked_faculty_slots": blocked_faculty_slots or [],
                "locked_slot_assignments": locked_slot_assignments or [],
                "combined_groups": combined_groups or [],
                "faculty_subject_map": faculty_subject_map or {},
                "faculty_subject_preferences": faculty_subject_preferences or {},
                "faculty_cadres": faculty_cadres or {},
                "faculty_weekly_caps": faculty_weekly_caps or {},
                "faculty_daily_caps": faculty_daily_caps or {},
                "leadership_faculty_names": leadership_faculty_names or [],
                "active_custom_rules": custom_rules,
                "solver_config": (
                    self.config.model_dump()
                    if hasattr(self.config, "model_dump")
                    else getattr(self.config, "__dict__", {})
                ),
            }
            _snapshot_bytes = json.dumps(
                _canonicalize_input(_snapshot), sort_keys=True, separators=(",", ":"), default=str,
            ).encode("utf-8")
            p08_reproducibility = {
                "input_snapshot_sha256": hashlib.sha256(_snapshot_bytes).hexdigest(),
                "python_version": platform.python_version(),
                "ortools_version": getattr(ortools, "__version__", None),
                "random_seed": int(getattr(params, "random_seed", 0)),
                "configured_timeout_seconds": float(self.config.timeout_seconds),
                "configured_num_search_workers": params.num_search_workers,
                "stage_search_cap_seconds": _stage_search_cap,
                "fingerprinted_inputs": sorted(_snapshot.keys()),
                "source_revision": None,
                "source_revision_note": "Not available from this solve call; capture repository revision in the run envelope.",
            }
        except Exception:
            logger.exception("[CP-SAT Solver] P08 reproducibility fingerprint capture failed")
            p08_reproducibility = {"input_snapshot_sha256": None, "random_seed": int(getattr(params, "random_seed", 0))}

        result = {
            "status": status_str,
            "optimality_scope": _optimality_scope,
            "objective_value": _obj_val,
            "best_objective_bound": _best_bound,
            "relative_gap_limit": _rel_gap,
            "relative_gap_achieved": _rel_gap_achieved,
            "external_hint_count": _external_hints_added,
            "auto_hint_count": _auto_hints_added,
            "total_model_hints_added": model_hint_count,
            "status_demotion_reasons": status_demotion,
            "runtime_seconds": round(runtime, 2),
            "hard_violations": (
                (0 if is_feasible else (5 if status == cp_model.UNKNOWN else 10))
                + demand_integrity_violations
                + len(inherited_faculty_consecutive_conflicts)
            ),
            "soft_violations": 0,
            "entries_count": len(entries),
            "entries": entries,
            "schedule": entries,
            "unscheduled_demand": demand_report.total_unscheduled_periods if demand_report else 0,
            "completion_rate": demand_report.overall_completion_rate if demand_report else 0.0,
            "is_complete": bool(
                demand_report and demand_report.is_complete and is_feasible
                and not inherited_faculty_consecutive_conflicts
            ),
            "demand_report": demand_report.to_dict() if demand_report else None,
            "candidate_assignment_periods": demand_report.total_candidate_assignment_periods if demand_report else len(entries),
            "valid_demand_covered_periods": demand_report.total_valid_covered_periods if demand_report else 0,
            "excess_assignment_periods": demand_report.total_excess_periods if demand_report else 0,
            "unmapped_assignment_periods": demand_report.total_unmapped_periods if demand_report else 0,
            "duplicate_assignment_periods": demand_report.total_duplicate_periods if demand_report else 0,
            "solver_diagnostics": {
                "schema_version": 1,
                "application_status": status_str,
                "status_demotion_reasons": status_demotion,
                "cp_sat": solver_telemetry,
                "reproducibility": p08_reproducibility,
                "domain": p08_domain_report,
                "component_demand": demand_component_diagnostics(
                    demand_report, p08_domain_report.get("components", {})
                ),
                "inherited_faculty_consecutive_conflicts": inherited_faculty_consecutive_conflicts,
                "scope_note": (
                    "P08A construction and solver telemetry only. Domain exclusions are unary construction-time evidence; "
                    "this payload is not a proof of infeasibility and does not constitute P08B institutional acceptance."
                ),
            },
        }
        return traced(result)


    def solve_local_repair(
        self,
        current_entries: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        disrupted_room_code: Optional[str] = None,
        disrupted_faculty_name: Optional[str] = None,
        disrupted_sections: Optional[List[str]] = None,
        priority_level: str = "P2_HIGH",
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        validation_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Performs scoped minimal-disruption local repair.
        Freezes unaffected timetable entries and re-allocates only impacted cells to available replacement rooms.
        Priority Levels: P1_CRITICAL (Labs/4th-Year), P2_HIGH (Standard Theory), P3_NORMAL (Tutorial/Library)
        """
        start_time = time.perf_counter()
        sizes = {str(sec["id"]): sec.get("student_count") or sec.get("strength")
                 for sec in (validation_context or {}).get("sections", ()) if sec.get("id") is not None}

        def enrollment(row):
            value = row.get("student_count")
            if value is None:
                value = row.get("strength")
            return sizes.get(str(row.get("section_id"))) if value is None else value

        disrupted_room_norm = (disrupted_room_code or "").strip().upper()
        disrupted_fac_norm = (disrupted_faculty_name or "").strip().upper()

        repaired_entries = []
        moved_entries = []
        unrepaired_count = 0
        displaced_sections = set()

        disrupted_room_canon = ConstraintRules.canonical_room_code(disrupted_room_code) if disrupted_room_code else ""
        clean_fac_target = re.sub(r'[^A-Z0-9]', '', disrupted_fac_norm)
        clean_room_target = re.sub(r'[^A-Z0-9]', '', disrupted_room_canon or disrupted_room_norm)
        clean_sec_targets = [re.sub(r'[^A-Z0-9]', '', s.strip().upper()) for s in (disrupted_sections or []) if s.strip()]

        def matches_disruption(room_str: str, f_str: str, sec_str: str) -> bool:
            if clean_room_target:
                canon_r = ConstraintRules.canonical_room_code(room_str)
                clean_r = re.sub(r'[^A-Z0-9]', '', canon_r or room_str)
                if clean_r == clean_room_target:
                    return True
            if clean_fac_target:
                clean_f = re.sub(r'[^A-Z0-9]', '', f_str)
                if len(clean_fac_target) >= 4 and clean_fac_target in clean_f:
                    return True
            if clean_sec_targets:
                clean_s = re.sub(r'[^A-Z0-9]', '', sec_str)
                for st in clean_sec_targets:
                    if clean_s == st or st == "ALL":
                        return True
            return False

        def _extract_fac_keys(entry_obj: Dict[str, Any]) -> Set[str]:
            keys: Set[str] = set()
            for fk in ("faculty", "faculty_name", "facultyName", "facultyNames", "co_faculty"):
                val = entry_obj.get(fk)
                if isinstance(val, list):
                    for item in val:
                        s = str(item or "").strip().upper()
                        if s and s not in self._PLACEHOLDER_FACULTY:
                            keys.add(re.sub(r'[^A-Z0-9]', '', s))
                elif val:
                    for part in str(val).split(","):
                        s = part.strip().upper()
                        if s and s not in self._PLACEHOLDER_FACULTY:
                            keys.add(re.sub(r'[^A-Z0-9]', '', s))
            return keys - {""}

        # Auto-detect colliding entries when caller invokes general clash repair
        # without naming a specific disrupted room, faculty member, or section.
        has_explicit_target = bool(clean_room_target or clean_fac_target or clean_sec_targets)
        auto_disrupted_indices: Set[int] = set()
        if not has_explicit_target:
            seen_room_slots: Set[Tuple[str, int, str]] = set()
            seen_sec_slots: Set[Tuple[str, int, str]] = set()
            seen_fac_slots: Set[Tuple[str, int, str]] = set()
            for idx, e in enumerate(current_entries):
                room_raw = str(e.get("room") or e.get("room_code") or e.get("roomCode") or "").strip().upper()
                room = ConstraintRules.canonical_room_code(room_raw) or room_raw
                sec_str = str(e.get("section") or e.get("sectionName") or e.get("section_id") or "").strip().upper()
                d_norm = self._canon_day(e.get("day", "MON"))
                p_num = int(e.get("period") or 1)
                fks = _extract_fac_keys(e)
                collides = False
                if room and room not in ConstraintRules.IGNORED_ROOM_CODES and "VIRTUAL" not in room:
                    if (d_norm, p_num, room) in seen_room_slots:
                        collides = True
                if sec_str and (d_norm, p_num, sec_str) in seen_sec_slots:
                    collides = True
                if any((d_norm, p_num, fk) in seen_fac_slots for fk in fks):
                    collides = True
                if collides:
                    auto_disrupted_indices.add(idx)
                else:
                    if room and room not in ConstraintRules.IGNORED_ROOM_CODES and "VIRTUAL" not in room:
                        seen_room_slots.add((d_norm, p_num, room))
                    if sec_str:
                        seen_sec_slots.add((d_norm, p_num, sec_str))
                    for fk in fks:
                        seen_fac_slots.add((d_norm, p_num, fk))

        # Build indices of occupied room-time, section-time, and faculty-time cells by frozen entries
        occupied_cells: Set[Tuple[str, int, str]] = set()
        sec_occupied: Set[Tuple[str, int, str]] = set()
        fac_occupied: Set[Tuple[str, int, str]] = set()
        room_meta_by_canon: Dict[str, Dict[str, Any]] = {}
        for r in available_rooms:
            rc = ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id") or ""))
            if rc:
                room_meta_by_canon[rc] = r

        for idx, e in enumerate(current_entries):
            room_raw = str(e.get("room") or e.get("room_code") or e.get("roomCode") or "").strip().upper()
            room = ConstraintRules.canonical_room_code(room_raw) or room_raw
            facs = e.get("faculty") or e.get("facultyName") or e.get("faculty_name")
            fac_str = ", ".join(facs).upper() if isinstance(facs, list) else str(facs or "").upper()
            sec_str = str(e.get("section") or e.get("sectionName") or e.get("section_id") or "").strip().upper()

            is_disrupted = matches_disruption(room_raw, fac_str, sec_str) if has_explicit_target else (idx in auto_disrupted_indices)

            if not is_disrupted:
                d_norm = self._canon_day(e.get("day", "MON"))
                p_num = int(e.get("period") or 1)
                if room and room not in ConstraintRules.IGNORED_ROOM_CODES and "VIRTUAL" not in room:
                    occupied_cells.add((d_norm, p_num, room))
                if sec_str:
                    sec_occupied.add((d_norm, p_num, sec_str))
                for fk in _extract_fac_keys(e):
                    fac_occupied.add((d_norm, p_num, fk))

        # Collect disrupted entries and group by slot (day, period)
        disrupted_by_slot: Dict[Tuple[str, int], List[Tuple[int, Dict[str, Any]]]] = {}
        for idx, e in enumerate(current_entries):
            room_raw = str(e.get("room") or e.get("room_code") or e.get("roomCode") or "").strip().upper()
            facs = e.get("faculty") or e.get("facultyName") or e.get("faculty_name")
            fac_str = ", ".join(facs).upper() if isinstance(facs, list) else str(facs or "").upper()
            sec_str = str(e.get("section") or e.get("sectionName") or e.get("section_id") or "").strip().upper()

            is_disrupted = matches_disruption(room_raw, fac_str, sec_str) if has_explicit_target else (idx in auto_disrupted_indices)

            if is_disrupted:
                day = self._canon_day(e.get("day", "MON"))
                period = int(e.get("period") or 1)
                disrupted_by_slot.setdefault((day, period), []).append((idx, e))

        # STAGE 1: Optimal Simultaneous Room Matching via Hopcroft-Karp Bipartite Matching
        stage1_assignments: Dict[int, str] = {}
        for (day, period), slot_entries in disrupted_by_slot.items():
            # Identify candidate rooms unallocated at (day, period)
            free_rooms = []
            seen_free = set()
            for r in available_rooms:
                r_code = ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id") or ""))
                if not r_code or r_code == disrupted_room_canon or r_code in ConstraintRules.IGNORED_ROOM_CODES or "VIRTUAL" in r_code:
                    continue
                if not ConstraintRules.is_room_available(r_code):
                    continue
                if r_code in seen_free:
                    continue
                if (day, period, r_code) not in occupied_cells:
                    seen_free.add(r_code)
                    free_rooms.append(r)

            if free_rooms and slot_entries:
                sess_dicts = []
                # Only entries whose section AND faculty are free at (day, period) may
                # stay in the same slot via pure room swapping (Stage 1). Any entry with
                # a section or faculty clash at (day, period) MUST defer to Stage 2/3
                # slot relocation so Stage 1 never creates section/faculty clashes.
                stage1_sec_reserved: Set[str] = set()
                stage1_fac_reserved: Set[str] = set()
                for idx, e in slot_entries:
                    sec_s1 = str(e.get("section") or e.get("sectionName") or e.get("section_id") or "").strip().upper()
                    facs_s1 = _extract_fac_keys(e)
                    if sec_s1 and ((day, period, sec_s1) in sec_occupied or sec_s1 in stage1_sec_reserved):
                        continue
                    if any((day, period, fk) in fac_occupied or fk in stage1_fac_reserved for fk in facs_s1):
                        continue
                    sub_code_e = str(e.get("subject_code") or e.get("subject") or "")
                    sub_type = str(e.get("entry_type") or e.get("type") or e.get("subject_type") or "L").upper()
                    if ConstraintRules.is_lab_subject(sub_code_e, sub_type):
                        sub_type = "P"
                    student_count = self._recorded_positive_capacity(
                        enrollment(e)
                    )
                    if student_count is None:
                        continue
                    if sec_s1:
                        stage1_sec_reserved.add(sec_s1)
                    stage1_fac_reserved.update(facs_s1)
                    sess_dicts.append({
                        "id": str(idx),
                        "subject_type": sub_type,
                        "subject_code": sub_code_e,
                        "student_count": student_count,
                    })

                compat_graph = HopcroftKarpRoomAssigner.build_compatibility_graph(sess_dicts, free_rooms)
                assigner = HopcroftKarpRoomAssigner(
                    sessions=[s["id"] for s in sess_dicts],
                    rooms=[ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id"))) for r in free_rooms],
                    compatibility_graph=compat_graph,
                )
                _, assignments, _ = assigner.compute_max_matching()
                for str_idx, r_code in assignments.items():
                    orig_idx = int(str_idx)
                    canon_rc = ConstraintRules.canonical_room_code(r_code) or r_code
                    stage1_assignments[orig_idx] = canon_rc
                    occupied_cells.add((day, period, canon_rc))
                    e_orig = current_entries[orig_idx]
                    sec_o = str(e_orig.get("section") or e_orig.get("sectionName") or e_orig.get("section_id") or "").strip().upper()
                    if sec_o:
                        sec_occupied.add((day, period, sec_o))
                    for fk in _extract_fac_keys(e_orig):
                        fac_occupied.add((day, period, fk))

        def _is_room_valid_for_entry(r_obj: Dict[str, Any], entry_obj: Dict[str, Any], sub_type_val: str, sub_code_val: str) -> Optional[str]:
            r_raw = str(r_obj.get("code") or r_obj.get("id") or "")
            r_c = ConstraintRules.canonical_room_code(r_raw)
            if not r_c or r_c == disrupted_room_canon or r_c in ConstraintRules.IGNORED_ROOM_CODES or "VIRTUAL" in r_c:
                return None
            if not ConstraintRules.is_room_available(r_c):
                return None
            r_type_val = str(r_obj.get("room_type") or "classroom").lower()
            r_cap = self._recorded_positive_capacity(r_obj.get("capacity"))
            s_strength = self._recorded_positive_capacity(
                enrollment(entry_obj)
            )
            if r_cap is None or s_strength is None:
                return None
            if r_cap < s_strength:
                return None
            if not ConstraintRules.is_room_compatible(sub_type_val, r_type_val, r_c, sub_code_val):
                return None
            return r_c

        try:
            from app.services.constraint_context_service import ConstraintContextService
            repair_max_period = ConstraintContextService.get_max_periods_per_day(default=8)
        except Exception:
            repair_max_period = 8
        repair_valid_lab_starts = ConstraintRules.derive_valid_lab_start_periods(
            getattr(self, "time_slots", None)
        )

        is_dynamic_calendar = bool(getattr(self.config, "allow_dynamic_calendar", False))
        repair_time_slots = time_slots if time_slots is not None else (getattr(self, "time_slots", None) or [])
        repair_allowed_coords: Optional[Set[Tuple[str, int]]] = None
        repair_days: List[str] = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        repair_periods: List[int] = [3, 4, 6, 7, 1, 2, 5]
        if is_dynamic_calendar and repair_time_slots:
            coords: Set[Tuple[str, int]] = set()
            seen_days: List[str] = []
            seen_periods: Set[int] = set()
            for ts in repair_time_slots:
                if ts.get("is_blocked"):
                    continue
                d_val = self._canon_day(ts.get("day", ""))
                p_raw = ts.get("period")
                if not d_val or p_raw is None:
                    continue
                p_int = int(p_raw)
                coords.add((d_val, p_int))
                if d_val not in seen_days:
                    seen_days.append(d_val)
                seen_periods.add(p_int)
            if coords:
                repair_allowed_coords = coords
                repair_days = seen_days
                repair_periods = sorted(seen_periods)
                repair_max_period = max(repair_max_period, max(seen_periods))
        elif is_dynamic_calendar and current_entries:
            seen_days_e = list(dict.fromkeys(
                self._canon_day(e.get("day", "")) for e in current_entries if e.get("day")
            ))
            seen_periods_e = sorted({
                int(e.get("period")) for e in current_entries if e.get("period") is not None
            })
            if seen_days_e:
                repair_days = seen_days_e
            if seen_periods_e:
                repair_periods = seen_periods_e
                repair_max_period = max(repair_max_period, max(seen_periods_e))

        def _is_slot_valid_for_entry(day_val: str, p_val: int, sec_val: str, sub_code_val: str, sub_type_val: str, fac_keys: Set[str]) -> bool:
            if p_val < 1 or p_val > repair_max_period or ConstraintRules.is_break_slot(p_val, ""):
                return False
            if repair_allowed_coords is not None and (day_val, p_val) not in repair_allowed_coords:
                return False
            if not is_dynamic_calendar:
                if day_val == "WED" and p_val == 5 and not self.is_counselling_subject(sub_code_val, sub_type_val) and not self.is_library_subject(sub_code_val, sub_type_val):
                    return False
                is_4th = self._parse_section_year(None, sec_val) == 4
                if is_4th and p_val in (1, 2) and not self.is_sl_subject(sub_code_val, sub_type_val):
                    return False
            if ConstraintRules.is_lab_subject(sub_code_val, sub_type_val) and p_val not in repair_valid_lab_starts:
                return False
            if sec_val and (day_val, p_val, sec_val) in sec_occupied:
                return False
            if any((day_val, p_val, fk) in fac_occupied for fk in fac_keys):
                return False
            return True

        # Process entries for repair
        for idx, e in enumerate(current_entries):
            entry_copy = dict(e)
            room_raw = str(e.get("room") or e.get("room_code") or e.get("roomCode") or "").strip().upper()
            facs = e.get("faculty") or e.get("facultyName") or e.get("faculty_name")
            fac_str = ", ".join(facs).upper() if isinstance(facs, list) else str(facs or "").upper()
            sec_str = str(e.get("section") or e.get("sectionName") or e.get("section_id") or "").strip().upper()

            is_disrupted = matches_disruption(room_raw, fac_str, sec_str) if has_explicit_target else (idx in auto_disrupted_indices)

            if is_disrupted:
                day = self._canon_day(e.get("day", "MON"))
                period = int(e.get("period") or 1)
                sec = str(e.get("section") or e.get("sectionName") or "Section")
                sub_code_e = str(e.get("subject_code") or e.get("subject") or "")
                sub_type = str(e.get("entry_type") or e.get("type") or e.get("subject_type") or "L").upper()
                if ConstraintRules.is_lab_subject(sub_code_e, sub_type):
                    sub_type = "P"
                fac_keys = _extract_fac_keys(e)

                # Check if Hopcroft-Karp already assigned an optimal venue in Stage 1
                assigned_room = stage1_assignments.get(idx)
                assigned_day = day
                assigned_period = period
                repair_stage = "STAGE_1_BIPARTITE" if assigned_room else "STAGE_1_STRICT"

                # STAGE 1 fallback: Strict Same-Slot Room Swap (HC-01/HC-05/HC-06 compliant)
                # Only allowed when section AND faculty are free at (day, period)!
                sec_busy_here = bool(sec_str and (day, period, sec_str) in sec_occupied)
                fac_busy_here = any((day, period, fk) in fac_occupied for fk in fac_keys)
                if not assigned_room and not sec_busy_here and not fac_busy_here:
                    for r in available_rooms:
                        r_c = _is_room_valid_for_entry(r, e, sub_type, sub_code_e)
                        if r_c and (day, period, r_c) not in occupied_cells:
                            assigned_room = r_c
                            occupied_cells.add((day, period, r_c))
                            if sec_str:
                                sec_occupied.add((day, period, sec_str))
                            for fk in fac_keys:
                                fac_occupied.add((day, period, fk))
                            break

                # STAGE 2: Time Slot Relaxation (Valid Period on Same Day, HC-01/02/03/05/06/07/08/10/15 compliant)
                if not assigned_room:
                    repair_stage = "STAGE_2_SLOT_RELAXATION"
                    for adj_period in [period + 1, period - 1, period + 2, period - 2, 3, 4, 6, 7, 1, 2]:
                        if not _is_slot_valid_for_entry(day, adj_period, sec_str, sub_code_e, sub_type, fac_keys):
                            continue
                        for r in available_rooms:
                            r_c = _is_room_valid_for_entry(r, e, sub_type, sub_code_e)
                            if r_c and (day, adj_period, r_c) not in occupied_cells:
                                assigned_room = r_c
                                assigned_period = adj_period
                                occupied_cells.add((day, adj_period, r_c))
                                if sec_str:
                                    sec_occupied.add((day, adj_period, sec_str))
                                for fk in fac_keys:
                                    fac_occupied.add((day, adj_period, fk))
                                break
                        if assigned_room:
                            break

                # STAGE 3: Cross-Day Search (never emit an already-occupied clash room)
                if not assigned_room:
                    repair_stage = "STAGE_3_CROSS_DAY"
                    for cand_day in repair_days:
                        for cand_p in repair_periods:
                            if not _is_slot_valid_for_entry(cand_day, cand_p, sec_str, sub_code_e, sub_type, fac_keys):
                                continue
                            for r in available_rooms:
                                r_c = _is_room_valid_for_entry(r, e, sub_type, sub_code_e)
                                if r_c and (cand_day, cand_p, r_c) not in occupied_cells:
                                    assigned_room = r_c
                                    assigned_day = cand_day
                                    assigned_period = cand_p
                                    occupied_cells.add((cand_day, cand_p, r_c))
                                    if sec_str:
                                        sec_occupied.add((cand_day, cand_p, sec_str))
                                    for fk in fac_keys:
                                        fac_occupied.add((cand_day, cand_p, fk))
                                    break
                            if assigned_room:
                                break
                        if assigned_room:
                            break

                if not assigned_room:
                    repair_stage = "UNREPAIRED"
                    unrepaired_count += 1
                    entry_copy["repair_stage"] = repair_stage
                    repaired_entries.append(entry_copy)
                    continue

                rm_meta = room_meta_by_canon.get(assigned_room, {})
                display_room = str((rm_meta.get("code") if rm_meta else None) or assigned_room)
                entry_copy["room"] = display_room
                entry_copy["room_code"] = display_room
                entry_copy["roomCode"] = display_room
                if rm_meta:
                    if rm_meta.get("id") is not None:
                        entry_copy["room_id"] = rm_meta["id"]
                    if rm_meta.get("capacity") is not None:
                        entry_copy["room_capacity"] = rm_meta["capacity"]
                    if rm_meta.get("room_type") is not None:
                        entry_copy["room_type"] = rm_meta["room_type"]
                entry_copy["day"] = assigned_day
                entry_copy["period"] = assigned_period
                if (assigned_day, assigned_period) != (day, period):
                    slots = [s for s in (time_slots or ()) if s.get("day") == assigned_day
                             and s.get("period") == assigned_period and not s.get("is_blocked")
                             and (not e.get("shift_id") or s.get("shift_id") == e["shift_id"])]
                    entry_copy["time_slot_id"] = (slots[0].get("id") if len(slots) == 1
                                                  else f"{assigned_day}_{assigned_period}")
                entry_copy["repair_stage"] = repair_stage
                if clean_fac_target and clean_fac_target in re.sub(r'[^A-Z0-9]', '', fac_str):
                    unrepaired_count += 1  # Moving rooms cannot supply a substitute.
                moved_entries.append(entry_copy)
                displaced_sections.add(sec)

            repaired_entries.append(entry_copy)

        # STAGE 4: Bounded CP-SAT MPR Cascade Repair if greedy Stage 1-3 left unrepaired entries
        if unrepaired_count > 0:
            unrepaired_indices = {
                idx for idx, ent in enumerate(repaired_entries)
                if ent.get("repair_stage") == "UNREPAIRED"
            }
            cascade_res = self._bounded_cpsat_mpr_repair(
                entries=repaired_entries,
                target_indices=unrepaired_indices,
                available_rooms=available_rooms,
                disrupted_room_canon=disrupted_room_canon,
                disrupted_fac_clean=clean_fac_target,
                max_neighbors=12,
                timeout_seconds=0.35,
                deadline_monotonic=(validation_context or {}).get("deadline_monotonic"),
                cancel_check=(validation_context or {}).get("cancel_check"),
            )
            if cascade_res["resolved"]:
                repaired_entries = cascade_res["entries"]
                moved_entries = cascade_res["moved_entries"]
                unrepaired_count = 0
                for ent in moved_entries:
                    displaced_sections.add(str(ent.get("section") or ent.get("sectionName") or "Section"))

        runtime = round(max(0.0, time.perf_counter() - start_time), 3)
        post_hard_violations = 0
        post_is_valid = True
        try:
            from solver.conflict_checker import ConflictChecker as _PostChecker
            _pc = _PostChecker(
                operating_days=repair_days,
                max_period=repair_max_period,
                time_slots=repair_time_slots if repair_time_slots else None,
                allow_dynamic_calendar=is_dynamic_calendar,
            )
            _rep = _pc.detect(repaired_entries, context=validation_context)
            _pre = _pc.detect(current_entries, context=validation_context)
            pre_hard_violations = int(_pre.total_hard_violations)
            post_hard_violations = int(_rep.total_hard_violations)
            post_is_valid = bool(_rep.is_valid)
        except Exception as _pc_exc:
            logger.warning("[solve_local_repair] Post-repair ConflictChecker failed: %s", _pc_exc)
            post_is_valid = False
            post_hard_violations = -1
            pre_hard_violations = -1

        repair_accepted = unrepaired_count == 0 and post_is_valid and post_hard_violations == 0
        repair_gate = {"status": "NOT_EVALUATED", "reason": "Candidate only"}
        if validation_context is not None:
            from backend.solver.repair_pipeline import RepairInputs
            repair_gate = RepairInputs(
                repair_time_slots, validation_context.get("required_demand"), validation_context,
            ).check(current_entries, repaired_entries)
            repair_accepted = repair_accepted and repair_gate["status"] == "VALIDATED"
        if repair_accepted:
            status_label = "UNCHANGED" if len(moved_entries) == 0 else "FEASIBLE"
        elif pre_hard_violations >= 0 and post_hard_violations >= 0 and post_hard_violations < pre_hard_violations:
            status_label = "PARTIAL_IMPROVEMENT"
        else:
            status_label = "PARTIAL"
        early_stopped = repair_accepted and len(moved_entries) <= 2
        return {
            "status": status_label,
            "repair_accepted": repair_accepted and repair_gate["status"] == "VALIDATED",
            "persistence_status": "NOT_ATTEMPTED",
            "accepted": repair_accepted and repair_gate["status"] == "VALIDATED",
            "validation_status": repair_gate["status"],
            "acceptance_reason": repair_gate["reason"],
            "unrepaired_count": unrepaired_count,
            "pre_validation_hard_violations": pre_hard_violations,
            "post_validation_hard_violations": post_hard_violations,
            "post_validation_is_valid": post_is_valid,
            "runtime_seconds": runtime,
            "total_entries": len(repaired_entries),
            "moved_count": len(moved_entries),
            "early_stopped_mpp": early_stopped,
            "displaced_sections": sorted(list(displaced_sections)),
            "entries": repaired_entries
        }

    def _bounded_cpsat_mpr_repair(
        self,
        entries: List[Dict[str, Any]],
        target_indices: Set[int],
        available_rooms: List[Dict[str, Any]],
        disrupted_room_canon: str = "",
        disrupted_fac_clean: str = "",
        max_neighbors: int = 12,
        max_moves: Optional[int] = None,
        timeout_seconds: float = 0.35,
        pinned_override: Optional[Dict[int, Tuple[str, int, str]]] = None,
        excluded_move_sets: Optional[List[Set[Tuple[int, str, int, str]]]] = None,
        deadline_monotonic=None,
        cancel_check=None,
    ) -> Dict[str, Any]:
        """Bounded CP-SAT Minimal Perturbation Problem (MPP) cascade repair."""
        end = time.monotonic() + float(timeout_seconds)
        if deadline_monotonic is not None:
            end = min(end, float(deadline_monotonic))
        def stopped():
            return time.monotonic() >= end or (callable(cancel_check) and cancel_check())
        failed = {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}
        if stopped():
            return failed
        mpr_time_slots = getattr(self, "time_slots", None) or []
        mpr_is_dynamic = bool(getattr(self.config, "allow_dynamic_calendar", False))
        mpr_allowed_coords: Optional[Set[Tuple[str, int]]] = None
        if mpr_is_dynamic and mpr_time_slots:
            seen_days: List[str] = []
            coords: Set[Tuple[str, int]] = set()
            for ts in mpr_time_slots:
                if ts.get("is_blocked"):
                    continue
                d_val = self._canon_day(ts.get("day", ""))
                p_raw = ts.get("period")
                if not d_val or p_raw is None:
                    continue
                coords.add((d_val, int(p_raw)))
                if d_val not in seen_days:
                    seen_days.append(d_val)
            if coords:
                mpr_allowed_coords = coords
                days = tuple(seen_days)
            else:
                days = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
        else:
            days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        day_to_idx = {d: i for i, d in enumerate(days)}

        def _entry_facs(ent: Dict[str, Any]) -> Set[str]:
            keys: Set[str] = set()
            for fk in ("faculty", "faculty_name", "facultyName", "facultyNames", "co_faculty"):
                val = ent.get(fk)
                if isinstance(val, list):
                    for item in val:
                        s = str(item or "").strip().upper()
                        if s and s not in self._PLACEHOLDER_FACULTY:
                            keys.add(re.sub(r"[^A-Z0-9]", "", s))
                elif val:
                    for part in str(val).split(","):
                        s = part.strip().upper()
                        if s and s not in self._PLACEHOLDER_FACULTY:
                            keys.add(re.sub(r"[^A-Z0-9]", "", s))
            return keys - {""}

        valid_rooms: List[Dict[str, Any]] = []
        seen_rc: Set[str] = set()
        for r in available_rooms:
            rc = ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id") or ""))
            if not rc or rc == disrupted_room_canon or rc in ConstraintRules.IGNORED_ROOM_CODES or "VIRTUAL" in rc:
                continue
            if not ConstraintRules.is_room_available(rc) or rc in seen_rc:
                continue
            seen_rc.add(rc)
            valid_rooms.append({**r, "_canon": rc})

        if not valid_rooms or not target_indices:
            return {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}

        # Select target indices + immediate overlapping neighbors (same section, faculty, or room)
        target_secs = {str(entries[i].get("section") or entries[i].get("sectionName") or "").strip().upper() for i in target_indices}
        target_facs = set()
        for i in target_indices:
            target_facs |= _entry_facs(entries[i])

        unfrozen: Set[int] = set(target_indices)
        for i, ent in enumerate(entries):
            if i in unfrozen:
                continue
            if len(unfrozen) - len(target_indices) >= max_neighbors:
                break
            sec_i = str(ent.get("section") or ent.get("sectionName") or "").strip().upper()
            facs_i = _entry_facs(ent)
            if (sec_i and sec_i in target_secs) or (facs_i & target_facs):
                unfrozen.add(i)

        # Build frozen occupancy sets
        frozen_room_cells: Set[Tuple[str, int, str]] = set()
        frozen_sec_cells: Set[Tuple[str, int, str]] = set()
        frozen_fac_cells: Set[Tuple[str, int, str]] = set()
        for i, ent in enumerate(entries):
            if i in unfrozen:
                continue
            d_i = self._canon_day(ent.get("day", "MON"))
            p_i = int(ent.get("period") or 1)
            r_i = ConstraintRules.canonical_room_code(str(ent.get("room") or ent.get("room_code") or ent.get("roomCode") or ""))
            s_i = str(ent.get("section") or ent.get("sectionName") or "").strip().upper()
            if r_i and r_i not in ConstraintRules.IGNORED_ROOM_CODES and "VIRTUAL" not in r_i:
                frozen_room_cells.add((d_i, p_i, r_i))
            if s_i:
                frozen_sec_cells.add((d_i, p_i, s_i))
            for fk in _entry_facs(ent):
                frozen_fac_cells.add((d_i, p_i, fk))

        model = cp_model.CpModel()
        cand_vars: Dict[int, List[Tuple[cp_model.IntVar, str, int, str, int]]] = {}
        move_flags: List[cp_model.IntVar] = []
        obj_terms: List[Any] = []
        room_slot_vars: Dict[Tuple[str, int, str], List[cp_model.IntVar]] = defaultdict(list)
        sec_slot_vars: Dict[Tuple[str, int, str], List[cp_model.IntVar]] = defaultdict(list)
        fac_slot_vars: Dict[Tuple[str, int, str], List[cp_model.IntVar]] = defaultdict(list)

        for i in sorted(unfrozen):
            ent = entries[i]
            orig_d = self._canon_day(ent.get("day", "MON"))
            orig_p = int(ent.get("period") or 1)
            orig_r = ConstraintRules.canonical_room_code(str(ent.get("room") or ent.get("room_code") or ent.get("roomCode") or ""))
            sec_i = str(ent.get("section") or ent.get("sectionName") or "").strip().upper()
            sub_code_i = str(ent.get("subject_code") or ent.get("subject") or "")
            sub_type_i = str(ent.get("entry_type") or ent.get("type") or ent.get("subject_type") or "L").upper()
            if ConstraintRules.is_lab_subject(sub_code_i, sub_type_i):
                sub_type_i = "P"
            facs_i = _entry_facs(ent)
            strength_i = self._recorded_positive_capacity(
                ent.get("student_count") if ent.get("student_count") is not None else ent.get("strength")
            )
            if strength_i is None:
                return {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}
            is_4th = self._parse_section_year(None, sec_i) == 4
            is_lab = ConstraintRules.is_lab_subject(sub_code_i, sub_type_i)

            compat_rooms = [
                r for r in valid_rooms
                if (cap := self._recorded_positive_capacity(r.get("capacity"))) is not None
                and cap >= strength_i
                and ConstraintRules.is_room_compatible(sub_type_i, str(r.get("room_type") or "classroom").lower(), r["_canon"], sub_code_i)
            ]
            if not compat_rooms:
                return {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}

            override = (pinned_override or {}).get(i)
            entry_lits: List[cp_model.IntVar] = []
            entry_cands: List[Tuple[cp_model.IntVar, str, int, str, int]] = []

            override_periods = [
                int(value[1])
                for value in (pinned_override or {}).values()
                if isinstance(value, (tuple, list))
                and len(value) > 1
                and type(value[1]) is int
                and 1 <= value[1] <= MAX_CALENDAR_PERIODS
            ]
            mpr_max_p = min(MAX_CALENDAR_PERIODS, max(
                [8] + [int(e.get("period") or 8) for e in entries if e.get("period") is not None]
                + override_periods
            ))
            for d in days:
                for p in range(1, mpr_max_p + 1):
                    if override and (d != override[0] or p != override[1]):
                        continue
                    if not override:
                        if mpr_allowed_coords is not None and (d, p) not in mpr_allowed_coords:
                            continue
                        if ConstraintRules.is_break_slot(p, ""):
                            continue
                        if not bool(getattr(self.config, "allow_dynamic_calendar", False)):
                            if d == "WED" and p == 5 and not self.is_counselling_subject(sub_code_i, sub_type_i) and not self.is_library_subject(sub_code_i, sub_type_i):
                                continue
                            if is_4th and p in (1, 2) and not self.is_sl_subject(sub_code_i, sub_type_i):
                                continue
                        if is_lab and p not in ConstraintRules.derive_valid_lab_start_periods(getattr(self, "time_slots", None)):
                            continue
                    if sec_i and (d, p, sec_i) in frozen_sec_cells:
                        continue
                    if any((d, p, fk) in frozen_fac_cells for fk in facs_i):
                        continue

                    for r in compat_rooms:
                        rc = r["_canon"]
                        if override and rc != override[2]:
                            continue
                        if (d, p, rc) in frozen_room_cells:
                            continue
                        v = model.new_bool_var(f"mpr_{i}_{d}_{p}_{rc}")
                        is_changed = int(d != orig_d or p != orig_p or rc != orig_r)
                        cost = (
                            (50 if d != orig_d else 0)
                            + 10 * abs(p - orig_p)
                            + (15 if rc != orig_r else 0)
                            + (100 * is_changed)
                        )
                        entry_lits.append(v)
                        entry_cands.append((v, d, p, rc, cost))
                        room_slot_vars[(d, p, rc)].append(v)
                        if sec_i:
                            sec_slot_vars[(d, p, sec_i)].append(v)
                        for fk in facs_i:
                            fac_slot_vars[(d, p, fk)].append(v)
                        if is_changed:
                            move_flags.append(v)
                        if cost > 0:
                            obj_terms.append(v * cost)

            if not entry_lits:
                return {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}
            model.add_exactly_one(entry_lits)
            cand_vars[i] = entry_cands

        for vars_list in room_slot_vars.values():
            if len(vars_list) > 1:
                model.add_at_most_one(vars_list)
        for vars_list in sec_slot_vars.values():
            if len(vars_list) > 1:
                model.add_at_most_one(vars_list)
        for vars_list in fac_slot_vars.values():
            if len(vars_list) > 1:
                model.add_at_most_one(vars_list)

        if max_moves is not None and move_flags:
            model.add(sum(move_flags) <= max_moves)

        if excluded_move_sets:
            for prev_set in excluded_move_sets:
                nogood = []
                for idx_e, d_e, p_e, rc_e in prev_set:
                    for v, d, p, rc, _ in cand_vars.get(idx_e, []):
                        if d == d_e and p == p_e and rc == rc_e:
                            nogood.append(v)
                if nogood:
                    model.add(sum(nogood) <= len(nogood) - 1)

        if obj_terms:
            model.minimize(sum(obj_terms))

        solver = cp_model.CpSolver()
        if stopped():
            return failed
        solver.parameters.max_time_in_seconds = max(0.0, end - time.monotonic())
        solver.parameters.num_search_workers = 1
        status_val = solver.solve(model)
        if stopped():
            return failed
        if status_val not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return {"resolved": False, "entries": entries, "moved_entries": [], "mpr_score": 0}

        room_meta_map = {r["_canon"]: r for r in valid_rooms}
        new_entries = [dict(e) for e in entries]
        moved_list: List[Dict[str, Any]] = []
        chosen_moves: Set[Tuple[int, str, int, str]] = set()
        total_mpr = 0

        for i, cands in cand_vars.items():
            for v, d, p, rc, cost in cands:
                if solver.boolean_value(v):
                    ent = new_entries[i]
                    orig_d = self._canon_day(ent.get("day", "MON"))
                    orig_p = int(ent.get("period") or 1)
                    orig_r = ConstraintRules.canonical_room_code(str(ent.get("room") or ent.get("room_code") or ent.get("roomCode") or ""))
                    if d != orig_d or p != orig_p or rc != orig_r or ent.get("repair_stage") == "UNREPAIRED":
                        rm_meta = room_meta_map.get(rc, {})
                        disp_r = str(rm_meta.get("code") or rc)
                        ent["room"] = disp_r
                        ent["room_code"] = disp_r
                        ent["roomCode"] = disp_r
                        if rm_meta.get("id") is not None:
                            ent["room_id"] = rm_meta["id"]
                        ent["day"] = d
                        ent["period"] = p
                        ent["time_slot_id"] = f"{d}_{p}"
                        ent["repair_stage"] = "STAGE_4_CPSAT_MPR_CASCADE"
                        moved_list.append(ent)
                        chosen_moves.add((i, d, p, rc))
                        total_mpr += cost
                    break

        return {
            "resolved": True,
            "entries": new_entries,
            "moved_entries": moved_list,
            "mpr_score": total_mpr,
            "chosen_moves": chosen_moves,
        }

    def suggest_cascade_moves(
        self,
        current_entries: List[Dict[str, Any]],
        target_index: int,
        desired_day: str,
        desired_period: int,
        desired_room_code: str,
        available_rooms: List[Dict[str, Any]],
        max_suggestions: int = 3,
        max_depth: int = 3,
        timeout_seconds: float = 0.3,
    ) -> Dict[str, Any]:
        """Generate ranked, zero-clash ripple swap suggestions for UI drag-and-drop."""
        t0 = time.perf_counter()
        if target_index < 0 or target_index >= len(current_entries):
            return {"suggestions": [], "runtime_seconds": 0.0}

        d_norm = self._canon_day(desired_day)
        r_canon = ConstraintRules.canonical_room_code(desired_room_code) or str(desired_room_code).strip().upper()
        p_int = int(desired_period)

        # Find entries colliding with the desired placement
        target_ent = current_entries[target_index]
        target_sec = str(target_ent.get("section") or target_ent.get("sectionName") or "").strip().upper()
        unfrozen: Set[int] = {target_index}
        for idx, ent in enumerate(current_entries):
            if idx == target_index:
                continue
            ed = self._canon_day(ent.get("day", "MON"))
            ep = int(ent.get("period") or 1)
            er = ConstraintRules.canonical_room_code(str(ent.get("room") or ent.get("room_code") or ent.get("roomCode") or ""))
            es = str(ent.get("section") or ent.get("sectionName") or "").strip().upper()
            if ed == d_norm and ep == p_int and (er == r_canon or (target_sec and es == target_sec)):
                unfrozen.add(idx)

        suggestions: List[Dict[str, Any]] = []
        excluded: List[Set[Tuple[int, str, int, str]]] = []
        end = time.monotonic() + float(timeout_seconds)
        for rank in range(max(1, min(5, max_suggestions))):
            if time.monotonic() >= end:
                break
            res = self._bounded_cpsat_mpr_repair(
                entries=current_entries,
                target_indices=unfrozen,
                available_rooms=available_rooms,
                max_neighbors=10,
                max_moves=max_depth,
                timeout_seconds=max(0.0, end - time.monotonic()),
                deadline_monotonic=end,
                pinned_override={target_index: (d_norm, p_int, r_canon)},
                excluded_move_sets=excluded,
            )
            if not res["resolved"]:
                break
            excluded.append(res["chosen_moves"])
            moves_summary = [
                {
                    "section": m.get("section") or m.get("sectionName"),
                    "subject": m.get("subject_code") or m.get("subject"),
                    "new_day": m.get("day"),
                    "new_period": m.get("period"),
                    "new_room": m.get("room"),
                }
                for m in res["moved_entries"]
            ]
            suggestions.append({
                "rank": rank + 1,
                "mpr_score": res["mpr_score"],
                "moved_count": len(moves_summary),
                "moves": moves_summary,
                "entries": res["entries"],
            })

        return {
            "suggestions": suggestions,
            "runtime_seconds": round(max(0.0, time.perf_counter() - t0), 3),
        }

    @classmethod
    def solve_lns_repair(
        cls,
        current_entries: List[Dict[str, Any]],
        unfrozen_slot_ids: Set[Any],
        available_rooms: List[Dict[str, Any]],
        timeout_seconds: float = 5.0,
        max_displacement_radius: int = 4,
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        required_demand: Optional[Dict[Tuple[str, str, str], int]] = None,
        acceptance_context: Optional[Dict[str, Any]] = None,
        max_practical_periods: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Direct entry point for bounded LNS repair.

        Callers must supply the tenant's canonical time slots, exact demand map,
        and independent acceptance context for an accepted result. Without
        those inputs the solver can return only an unaccepted candidate.
        """
        try:
            from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
        except ImportError:
            from solver.lns_repair_solver import LearnedLNSRepairSolver

        return LearnedLNSRepairSolver.solve_bounded_local_repair(
            all_entries=current_entries,
            unfrozen_slot_ids=unfrozen_slot_ids,
            available_rooms=available_rooms,
            timeout_seconds=timeout_seconds,
            max_displacement_radius=max_displacement_radius,
            time_slots=time_slots,
            required_demand=required_demand,
            acceptance_context=acceptance_context,
            max_practical_periods=max_practical_periods,
        )

    @classmethod
    def diagnose_infeasibility(
        cls,
        model: Any,
        assumption_literals: List[Any],
        literal_descriptions: Dict[int, str]
    ) -> List[str]:
        """
        Diagnoses mathematical conflict core from CP-SAT assumption literals (Enhancement 1).
        """
        if SolverConflictExplainer is None:
            return ["SolverConflictExplainer module unavailable."]
        return SolverConflictExplainer.diagnose_infeasibility(
            model=model,
            assumption_literals=assumption_literals,
            literal_descriptions=literal_descriptions
        )

    @classmethod
    def create_reification_manager(cls, model: Any) -> Any:
        """
        Instantiates dynamic reified relaxation manager for over-constrained solving (Enhancement 4).
        """
        if ReifiedRelaxationManager is None:
            return None
        return ReifiedRelaxationManager(model)

    from backend.solver.dispatch_outcome import measured

    @classmethod
    @measured("HIERARCHICAL")
    def solve_hierarchically(
        cls,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_subject_map: Optional[Dict[str, List[str]]] = None,
        combined_groups: Optional[List[Dict[str, Any]]] = None,
        progress_callback: Optional[Any] = None,
        config: Optional[SolverConfig] = None,
        blocked_room_slots: Optional[Set[Tuple[Any, Any]]] = None,
        blocked_faculty_slots: Optional[Set[Tuple[Any, Any]]] = None,
        **kwargs: Any
    ) -> Dict[str, Any]:
        """
        Hierarchical Domain Decomposition Solver Pipeline (Yr 2 -> Yr 3 -> Yr 4).
        CRITICAL FIX: Schedule the LARGEST / most-constrained cohort (Year 2, 12+ AIML sections)
        FIRST so it gets priority pick of faculty and rooms before senior years consume the pool.
        Formerly Yr4->Yr3->Yr2 order caused cascading INFEASIBLE for all II AIML sections because
        faculty like Ms Mohitha (who teaches all 12 II AIML sections) had all her slots consumed
        by the III AIML stages before the II AIML stages ran.
        Partitions strictly per academic year and caps stage size to <= 2 sections.
        """
        start_monotonic = time.monotonic()

        try:
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
        except ImportError:
            from solver.dynamic_constraint_compiler import TimeGridTopology

        # The hierarchical HC-09 preflight runs before flat-stage `solve`, so
        # it must derive its own calendar topology. Preserve shift identity and
        # explicit blocked intervals exactly as the flat solver does.
        topology_rows = list(time_slots or []) + list(kwargs.get("blocked_calendar_intervals") or [])
        topology = TimeGridTopology.from_time_slots(topology_rows)
        hierarchy_slots_by_shift: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for slot in topology_rows:
            shift_code = str(slot.get("shift_id") or "REGULAR").strip().upper()
            hierarchy_slots_by_shift[shift_code].append(slot)
        hierarchy_topology_by_shift = {
            shift_code: TimeGridTopology.from_time_slots(shift_rows)
            for shift_code, shift_rows in hierarchy_slots_by_shift.items()
        }
        # Convert cross-shift wall-clock overlaps into the slot-ID aliases
        # expected by the flat stage solver. Prior stages are solved separately,
        # so their resource occupancy must block every overlapping slot in a
        # different shift, even when the period numbers differ.
        hierarchy_overlap_slots_by_slot: Dict[str, Set[str]] = defaultdict(set)
        for left_slot_id, right_slot_id in _cross_shift_overlap_pairs(list(time_slots or [])):
            if left_slot_id is None or right_slot_id is None:
                continue
            left_key = str(left_slot_id).strip().upper()
            right_key = str(right_slot_id).strip().upper()
            if left_key and right_key:
                hierarchy_overlap_slots_by_slot[left_key].add(right_key)
                hierarchy_overlap_slots_by_slot[right_key].add(left_key)

        def _hierarchy_resource_time_keys(slot_id: Any) -> Set[str]:
            slot_key = str(slot_id or "").strip().upper()
            if not slot_key:
                return set()
            return {slot_key, *hierarchy_overlap_slots_by_slot.get(slot_key, set())}

        hierarchy_section_profiles = kwargs.get("section_profiles") or {}
        hierarchy_section_shift: Dict[Any, str] = {}
        for section in sections:
            section_id = section.get("id")
            profile = hierarchy_section_profiles.get(section_id)
            if profile is None:
                profile = hierarchy_section_profiles.get(str(section_id))
            if profile is None and section.get("section_record_id") is not None:
                profile = hierarchy_section_profiles.get(section.get("section_record_id"))
            shift_code = section.get("shift_code") or (profile or {}).get("shift_code")
            if shift_code:
                hierarchy_section_shift[section_id] = str(shift_code).strip().upper()

        def _hierarchy_topology_for_section(section: Dict[str, Any]) -> Optional[Any]:
            section_id = section.get("id")
            shift_code = hierarchy_section_shift.get(section_id)
            if shift_code:
                return hierarchy_topology_by_shift.get(shift_code)
            if len(hierarchy_topology_by_shift) == 1:
                return next(iter(hierarchy_topology_by_shift.values()))
            return None

        if len(hierarchy_topology_by_shift) > 1:
            missing_shift_sections = [
                section.get("id") for section in sections
                if _hierarchy_topology_for_section(section) is None
            ]
            if missing_shift_sections:
                raise ValueError(
                    "Hierarchical mixed-shift preflight requires an explicit shift for every section; "
                    f"missing section IDs: {missing_shift_sections}"
                )

        def _get_year(s: Dict[str, Any]) -> int:
            parsed = cls._parse_section_year(s, s.get("id"))
            return parsed if parsed is not None else 2

        cohorts: Dict[int, List[Dict[str, Any]]] = {1: [], 2: [], 3: [], 4: [], 5: []}
        for sec in sections:
            s_id = sec.get("id")
            s_id_str = str(sec.get("name") or s_id).upper()
            if sec.get("is_internship_semester") or (
                len([ss for ss in section_subjects if ss.get("section_id") == s_id]) == 0
                and ("INTERN" in s_id_str)
            ):
                continue
            cohorts[_get_year(sec)].append(sec)

        # FIX #1 (P0 CRITICAL): Partition and schedule stages in constraint order:
        # Yr2 (Sophomores - 19 sections, 12 AIML sharing massive faculty) -> Yr1 (I BS(DS)) -> Yr4 (Seniors - morning SL/EL locks, tightest 28-period window) -> Yr3 (Juniors - 45h peak labs across full day) -> Yr5 (Postgraduates)
        active_years = [yr for yr in [2, 1, 4, 3, 5] if cohorts[yr]]
        cohort_stages: List[List[Dict[str, Any]]] = []
        target_comb = combined_groups if combined_groups is not None else get_official_combined_groups()

        # Hierarchical decomposition must not split an explicitly combined
        # cohort across independent per-section models. Build connected
        # components of selected sections from the exact directive membership;
        # every component will be scheduled as one indivisible stage.
        selected_by_ref: Dict[str, Dict[str, Any]] = {}
        selected_by_id: Dict[str, Dict[str, Any]] = {}
        selected_by_record_id: Dict[str, Dict[str, Any]] = {}
        for sec in sections:
            sec_id = str(sec.get("id") or "").strip()
            sec_name = str(sec.get("name") or sec.get("id") or "").strip()
            if sec_id:
                selected_by_id[sec_id.upper()] = sec
            record_id = sec.get("section_record_id")
            if record_id is not None:
                if type(record_id) is not int or record_id < 1:
                    raise ValueError(f"Selected section {sec_id!r} has an invalid section_record_id")
                record_key = str(record_id)
                if record_key in selected_by_record_id and selected_by_record_id[record_key] is not sec:
                    raise ValueError(f"Selected section_record_id {record_id} maps to multiple solver sections")
                selected_by_record_id[record_key] = sec
            elif type(sec.get("id")) is int and sec["id"] > 0:
                # Existing direct callers whose solver IDs are DB IDs retain
                # their historical exact identity behavior.
                selected_by_record_id[str(sec["id"])] = sec
            for ref in (sec_id, sec_name):
                normalized = (ref or "").strip().upper()
                if normalized:
                    selected_by_ref[normalized] = sec
                    selected_by_ref[normalized.replace("-A", "")] = sec
                    if not normalized.endswith("-A"):
                        selected_by_ref[f"{normalized}-A"] = sec

        parent_by_id = {str(sec.get("id") or sec.get("name")): str(sec.get("id") or sec.get("name")) for sec in sections}

        from .dsu_cohorts import cohort_root, link_to_primary

        def _joint_find(value: str) -> str:
            return cohort_root(parent_by_id, value)

        def _joint_union(left: str, right: str) -> None:
            link_to_primary(parent_by_id, left, right)

        for group in target_comb or []:
            if not isinstance(group, dict):
                continue
            refs = group.get("section_ids")
            if not refs:
                refs = [group.get("primary_section"), *(group.get("secondary_sections") or [])]
            members = []
            for ref in refs:
                normalized = str(ref or "").strip().upper()
                # Exact policy groups carry tenant-scoped database IDs, while
                # CP-SAT variable keys remain the user-facing section names.
                sec = (selected_by_record_id.get(normalized)
                       if type(ref) is int or normalized.isdigit() else None)
                sec = sec or selected_by_id.get(normalized) or selected_by_ref.get(normalized)
                if sec is not None:
                    member_key = str(sec.get("id") or sec.get("name"))
                    if member_key not in members:
                        members.append(member_key)
            # A partially selected legacy directive is not used to merge
            # stages. Exact TAS binding must resolve every database identity or
            # fail closed instead of silently reverting to singleton stages.
            unique_refs = {str(ref).strip().upper() for ref in refs if ref is not None}
            all_members_resolved = len(members) == len(unique_refs)
            if group.get("policy_exact_binding") is True and (len(members) < 2 or not all_members_resolved):
                raise ValueError(
                    f"Combined policy group {group.get('group_id')} does not resolve every selected database section ID"
                )
            if len(members) >= 2 and all_members_resolved:
                should_merge_stage = (
                    group.get("policy_exact_binding") is True
                    or combined_groups is not None
                    or not section_subjects
                )
                grp_sub_tokens = {
                    cls.get_base_subject_code(str(sk or "").strip().upper())
                    for sk in (group.get("subject_ids") or [group.get("subject_code"), group.get("subject_name")])
                    if sk
                } | {
                    str(sk or "").strip().upper()
                    for sk in (group.get("subject_ids") or [group.get("subject_code"), group.get("subject_name")])
                    if sk
                }
                grp_sub_tokens.discard("")
                if not should_merge_stage:
                    # Only merge legacy combined cohorts into one multi-section stage
                    # when the selected curriculum actually includes the group's subject(s).
                    if grp_sub_tokens:
                        should_merge_stage = all(
                            any(
                                str(ss.get("subject_id") or "").strip().upper() in grp_sub_tokens
                                or str(ss.get("subject_code") or "").strip().upper() in grp_sub_tokens
                                or cls.get_base_subject_code(str(ss.get("subject_code") or "")) in grp_sub_tokens
                                or str(ss.get("subject_name") or ss.get("name") or "").strip().upper() in grp_sub_tokens
                                for ss in section_subjects
                                if str(ss.get("section_id") or ss.get("sectionId") or "") == m_key
                            )
                            for m_key in members
                        )
                if should_merge_stage:
                    if group.get("policy_exact_binding") is True:
                        for member in members[1:]:
                            _joint_union(members[0], member)
                    else:
                        # Cap legacy transitive merges at <= 2 sections per stage (and only
                        # when the directive has an actual equal-demand non-lab sync candidate)
                        # so chained directives never collapse 3-4 unrelated sections into one
                        # 30k-48k var presolve-stalling stage; cross-stage partners sync via
                        # combined_locked_by_sec.
                        has_syncable_nonlab = True
                        if section_subjects and grp_sub_tokens:
                            p_slots_set = {
                                (
                                    str(ss.get("subject_type") or "L").strip().upper(),
                                    int(ss.get("total_slots_needed") or ss.get("required_slots") or ss.get("slots_needed") or 0),
                                )
                                for ss in section_subjects
                                if str(ss.get("section_id") or ss.get("sectionId") or "") == members[0]
                                and not ConstraintRules.is_lab_subject(ss.get("subject_code"), str(ss.get("subject_type") or ""))
                                and (
                                    str(ss.get("subject_id") or "").strip().upper() in grp_sub_tokens
                                    or str(ss.get("subject_code") or "").strip().upper() in grp_sub_tokens
                                    or cls.get_base_subject_code(str(ss.get("subject_code") or "")) in grp_sub_tokens
                                    or str(ss.get("subject_name") or ss.get("name") or "").strip().upper() in grp_sub_tokens
                                )
                            }
                            has_syncable_nonlab = any(
                                (
                                    str(ss.get("subject_type") or "L").strip().upper(),
                                    int(ss.get("total_slots_needed") or ss.get("required_slots") or ss.get("slots_needed") or 0),
                                ) in p_slots_set
                                for m_key in members[1:]
                                for ss in section_subjects
                                if str(ss.get("section_id") or ss.get("sectionId") or "") == m_key
                                and not ConstraintRules.is_lab_subject(ss.get("subject_code"), str(ss.get("subject_type") or ""))
                                and (
                                    str(ss.get("subject_id") or "").strip().upper() in grp_sub_tokens
                                    or str(ss.get("subject_code") or "").strip().upper() in grp_sub_tokens
                                    or cls.get_base_subject_code(str(ss.get("subject_code") or "")) in grp_sub_tokens
                                    or str(ss.get("subject_name") or ss.get("name") or "").strip().upper() in grp_sub_tokens
                                )
                            )
                        if has_syncable_nonlab:
                            for member in members[1:]:
                                r0, rm = _joint_find(members[0]), _joint_find(member)
                                if r0 == rm:
                                    continue
                                merged_size = sum(
                                    1 for k in parent_by_id if _joint_find(k) in (r0, rm)
                                )
                                if merged_size <= 2:
                                    _joint_union(members[0], member)
        joint_stage_members: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for sec in sections:
            sec_key = str(sec.get("id") or sec.get("name"))
            joint_stage_members[_joint_find(sec_key)].append(sec)
        section_to_joint_members = {
            str(sec.get("id") or sec.get("name")): members
            for members in joint_stage_members.values() if len(members) > 1
            for sec in members
        }

        def _combined_groups_for_stage(stage_sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            """Pass a child only policy groups wholly represented in that child."""
            stage_db_ids: Set[str] = set()
            stage_refs: Set[str] = set()
            for sec in stage_sections:
                raw_record_id = sec.get("section_record_id")
                raw_solver_id = sec.get("id")
                if type(raw_record_id) is int and raw_record_id > 0:
                    stage_db_ids.add(str(raw_record_id))
                elif type(raw_solver_id) is int and raw_solver_id > 0:
                    stage_db_ids.add(str(raw_solver_id))
                for raw_ref in (sec.get("id"), sec.get("name"), sec.get("code")):
                    normalized = str(raw_ref or "").strip().upper()
                    if normalized:
                        stage_refs.add(normalized)
                        stage_refs.add(normalized.replace("-A", ""))
                        stage_refs.add(normalized if normalized.endswith("-A") else f"{normalized}-A")

            applicable: List[Dict[str, Any]] = []
            for group in target_comb or []:
                if not isinstance(group, dict):
                    continue
                refs = group.get("section_ids")
                if not isinstance(refs, list) or len(refs) < 2:
                    refs = [group.get("primary_section"), *(group.get("secondary_sections") or [])]
                normalized_refs = {str(ref).strip().upper() for ref in refs if ref is not None}
                if len(normalized_refs) < 2:
                    continue

                def _ref_in_stage(raw_ref: Any) -> bool:
                    normalized = str(raw_ref or "").strip().upper()
                    if type(raw_ref) is int or normalized.isdigit():
                        return normalized in stage_db_ids
                    return normalized in stage_refs

                if all(_ref_in_stage(ref) for ref in refs if ref is not None):
                    applicable.append(group)
                elif group.get("policy_exact_binding") is not True and any(
                    _ref_in_stage(ref) for ref in refs if ref is not None
                ):
                    # Pass legacy cross-stage directives too so single-section
                    # stages preserve designated combined lecture rooms (e.g. 602/607).
                    applicable.append(group)
            return applicable

        try:
            # Map section name / ID to uppercase subject codes & names present in this run
            sec_subjs_map = defaultdict(set)
            for ss in section_subjects:
                s_id_key = str(ss.get("section_id") or ss.get("sectionId") or "").strip().upper()
                sub_c = str(ss.get("subject_code") or "").strip().upper()
                sub_n = str(ss.get("subject_name") or ss.get("name") or "").strip().upper()
                if s_id_key:
                    if sub_c:
                        sec_subjs_map[s_id_key].add(sub_c)
                    if sub_n:
                        sec_subjs_map[s_id_key].add(sub_n)

            for s in sections:
                s_name = str(s.get("name") or "").strip().upper()
                s_id = str(s.get("id") or "").strip().upper()
                if s_name and s_id and s_id in sec_subjs_map:
                    sec_subjs_map[s_name].update(sec_subjs_map[s_id])

            # Cohort Hierarchy: Schedule Year 4 first (28 eligible slots due to P1-P2 locks),
            # then Year 3 (45 slots/wk), then Year 1 (I BS(DS) - shares tight DR. MANIGANDAN A labs with Yr 2 AIML),
            # then Year 2 (19 sections), then Postgraduate (Yr 5).
            emitted_joint_roots: Set[str] = set()
            for yr in [4, 3, 1, 2, 5]:
                yr_secs = cohorts[yr]
                if not yr_secs:
                    continue

                # Pull complete directive-connected groups into one stage,
                # even when member sections belong to different year buckets.
                ordinary_secs = []
                for sec in sorted(yr_secs, key=lambda x: str(x.get("name") or x.get("id") or "")):
                    sec_key = str(sec.get("id") or sec.get("name"))
                    members = section_to_joint_members.get(sec_key)
                    if not members:
                        ordinary_secs.append(sec)
                        continue
                    root_key = _joint_find(sec_key)
                    if root_key in emitted_joint_roots:
                        continue
                    emitted_joint_roots.add(root_key)
                    cohort_stages.append(sorted(members, key=lambda x: str(x.get("name") or x.get("id") or "")))

                # Generic contention-based stage partitioning (independent of section
                # names such as AIML/CSE/etc.). Sections sharing instructors are
                # ordered by descending contention and paired greedily (stage size <= 2)
                # only when not running beam search or 20+ section sweeps, keeping
                # CP-SAT stage sizes bounded while balancing shared faculty jointly.
                fac_sec_counts: Dict[str, Set[Any]] = defaultdict(set)
                sec_facs: Dict[Any, Set[str]] = defaultdict(set)
                for ss_item in section_subjects:
                    sid_item = ss_item.get("section_id")
                    fn_u = str(ss_item.get("faculty_name") or "").strip().upper()
                    if fn_u and sid_item is not None:
                        fac_sec_counts[fn_u].add(sid_item)
                        sec_facs[sid_item].add(fn_u)

                def _sec_contention_key(sec_obj: Dict[str, Any]) -> Tuple[int, str]:
                    sid_k = sec_obj.get("id")
                    score = sum(
                        max(0, len(fac_sec_counts.get(fn_u, set())) - 1)
                        for fn_u in sec_facs.get(sid_k, set())
                    )
                    return (-score, str(sec_obj.get("name") or sec_obj.get("id") or ""))

                ordered_secs = sorted(ordinary_secs, key=_sec_contention_key)
                if (
                    yr == 3
                    or (config is not None and getattr(config, "use_beam_search", False))
                    or len(sections) > 20
                ):
                    for s in ordered_secs:
                        cohort_stages.append([s])
                else:
                    paired_keys: Set[str] = set()
                    for idx, s_a in enumerate(ordered_secs):
                        key_a = str(s_a.get("id") or s_a.get("name"))
                        if key_a in paired_keys:
                            continue
                        facs_a = sec_facs.get(s_a.get("id"), set())
                        best_partner = None
                        best_shared = 0
                        for s_b in ordered_secs[idx + 1:]:
                            key_b = str(s_b.get("id") or s_b.get("name"))
                            if key_b in paired_keys:
                                continue
                            shared = len(facs_a & sec_facs.get(s_b.get("id"), set()))
                            if shared > best_shared:
                                best_shared = shared
                                best_partner = s_b
                        if best_partner is not None and best_shared > 0:
                            cohort_stages.append([s_a, best_partner])
                            paired_keys.add(key_a)
                            paired_keys.add(str(best_partner.get("id") or best_partner.get("name")))
                        else:
                            cohort_stages.append([s_a])
                            paired_keys.add(key_a)

        except Exception as ex_dsu:
            logger.warning("[Hierarchical Solver] Partitioning Warning: %s", ex_dsu)
            cohort_stages = [[s] for s in sections]

        if not cohort_stages:
            cohort_stages = [[s] for s in sections]

        # Prioritize stages carrying tightly windowed Minors/Honors demand so
        # non-Minors sections (including cross-year combined partners) cannot
        # consume shared classrooms in the Minors window before Minors stages run.
        _minors_sec_keys = {
            str(ss.get("section_id") or ss.get("sectionId"))
            for ss in section_subjects
            if cls.is_minors_subject(
                ss.get("subject_code"), ss.get("subject_type"), ss.get("name") or ss.get("subject_name")
            )
        }
        if _minors_sec_keys:
            cohort_stages = [
                st for st in cohort_stages
                if any(str(s.get("id") or s.get("name")) in _minors_sec_keys for s in st)
            ] + [
                st for st in cohort_stages
                if not any(str(s.get("id") or s.get("name")) in _minors_sec_keys for s in st)
            ]

        cfg = config or SolverConfig(algorithm="CP-SAT")
        if cfg.solver_mode == "two_stage" and cfg.provisional_class_coverage and cfg.class_coverage_only:
            # Roomless stages do not compete for physical minors rooms. Order
            # them by actual workload and staff contention across year levels.
            cohort_stages = _provisional_batches(cohort_stages, section_subjects)
        # Honor explicit use_beam_search / beam_width kwargs with documented precedence:
        # explicit kwarg > SolverConfig > default (False / 2).
        construction_retry = kwargs.pop("_construction_retry", False)
        if (cfg.solver_mode == "two_stage" and not construction_retry
                and not cfg.provisional_class_coverage and not cfg.use_beam_search
                and not kwargs.get("use_beam_search")):
            # Reserve scarce windows before freezing flexible cohorts. A restart
            # retains the original ordering to explore a different prefix.
            from backend.solver.beam_search import _tight_stages
            cohort_stages = _tight_stages(cohort_stages, section_subjects, cls)
        _eff_use_beam = (
            bool(kwargs["use_beam_search"])
            if "use_beam_search" in kwargs and kwargs["use_beam_search"] is not None
            else bool(getattr(cfg, "use_beam_search", False))
        )
        _eff_beam_width = (
            max(1, int(kwargs["beam_width"]))
            if "beam_width" in kwargs and kwargs["beam_width"] is not None
            else max(1, int(getattr(cfg, "beam_width", 2) or 2))
        )
        num_stages = max(1, len(cohort_stages))
        # Treat timeout_seconds as a hard wall-clock budget for the entire
        # decomposition, including retries and Python-side orchestration.
        total_time = max(0.0, float(cfg.timeout_seconds or 1200))
        deadline = start_monotonic + total_time
        if kwargs.get("deadline_monotonic") is not None:
            deadline = min(deadline, float(kwargs["deadline_monotonic"]))

        # Pre-compute subject counts per stage for proportional time allocation
        stage_subject_counts: List[int] = []
        for stage_secs in cohort_stages:
            stage_sec_ids = {str(s.get("id") or s.get("name")) for s in stage_secs}
            stage_subj_count = sum(
                1 for ss in section_subjects
                if str(ss.get("section_id") or ss.get("sectionId")) in stage_sec_ids
            )
            stage_subject_counts.append(max(1, stage_subj_count))
        total_subjects_across_stages = max(1, sum(stage_subject_counts))

        logger.info(
            "[Hierarchical Solver] Partitioned %d sections into %d stage(s) (total_timeout=%ds). Active years: %s",
            len(sections), num_stages, total_time, active_years
        )

        # A caller may already have partitioned the institution. A slice
        # without minors demand must retain the parent's protected window.
        global_minors_honors_scope = bool(cfg.global_minors_honors_scope) or any(
            cls.is_minors_subject(
                ss.get("subject_code"), ss.get("subject_type"), ss.get("name")
            )
            for ss in section_subjects
        )
        minors_honors_policy = _normalize_minors_honors_policy(kwargs.get("minors_honors_policy"))
        if getattr(cfg, "allow_dynamic_calendar", False) and global_minors_honors_scope:
            if minors_honors_policy is None:
                if not bool(getattr(cfg, "provisional_class_coverage", False)):
                    raise ValueError("Dynamic hierarchical Minors/Honors demand requires an approved MINORS policy.")
            elif not minors_honors_policy.get("applicable", True):
                raise ValueError("Selected Minors/Honors demand conflicts with the approved non-applicable MINORS policy.")
        if minors_honors_policy is None:
            minors_honors_policy = ConstraintRules.get_minors_honors_config()

        if _eff_use_beam and num_stages >= 2:
            try:
                from backend.solver.beam_search import HierarchicalBeamSearch
            except ImportError:
                from solver.beam_search import HierarchicalBeamSearch
            beam_extra_kwargs = {
                k: kwargs[k]
                for k in (
                    "max_classes_per_teacher_per_day",
                    "leadership_faculty_names",
                    "faculty_subject_preferences",
                    "faculty_availability",
                    "faculty_cadres",
                    "faculty_weekly_caps",
                    "faculty_daily_caps",
                    "blocked_calendar_intervals",
                    "minors_honors_policy",
                    "approved_policy_snapshot",
                )
                if k in kwargs and kwargs[k] is not None
            }
            beam_extra_kwargs.update(deadline_monotonic=deadline, cancel_check=kwargs.get("cancel_check"))
            beam_engine = HierarchicalBeamSearch(beam_width=_eff_beam_width)
            beam_extra_kwargs["minors_honors_policy"] = minors_honors_policy
            beam_auto = kwargs.get("auto_warm_start")
            if beam_auto is None:
                beam_auto = cfg.auto_warm_start
            return beam_engine.solve(
                solver_cls=cls,
                base_config=cfg.model_copy(update={"auto_warm_start": bool(beam_auto)}),
                warm_start_hints=kwargs.get("warm_start_hints"),
                stages=cohort_stages,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_subject_map,
                combined_groups=target_comb,
                initial_blocked_rooms=blocked_room_slots,
                initial_blocked_faculty=blocked_faculty_slots,
                timeout_seconds=max(0.0, deadline - time.monotonic()),
                global_minors_honors_scope=global_minors_honors_scope,
                extra_solver_kwargs=beam_extra_kwargs,
            )

        init_blocked_rooms = blocked_room_slots or kwargs.pop("blocked_room_slots", None)
        init_blocked_facs = blocked_faculty_slots or kwargs.pop("blocked_faculty_slots", None)
        occupied_room_slots: Set[Tuple[Any, Any]] = set()
        if init_blocked_rooms:
            for r_k, t_k in init_blocked_rooms:
                occupied_room_slots.add((r_k, t_k))
                canon_r = ConstraintRules.canonical_room_code(str(r_k))
                if canon_r:
                    occupied_room_slots.add((canon_r, t_k))
        occupied_faculty_slots: Set[Tuple[Any, Any]] = set(init_blocked_facs or [])

        all_entries: List[Dict[str, Any]] = []
        total_runtime = 0.0
        failed_stages_count = 0
        deferred_unknown_stages: List[Dict[str, Any]] = []
        inherited_faculty_consecutive_conflicts: List[Dict[str, Any]] = []
        inherited_conflict_keys: Set[Tuple[str, str, Tuple[int, ...]]] = set()
        combined_locked_by_sec: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        stage_audit_manifest: List[Dict[str, Any]] = []

        # Captured only for explicitly opted-in verification runs. This records
        # the normalized solver boundary and the already-derived stage order so
        # later replay comparisons can use the exact same inputs. Failure to
        # write this optional artifact must never affect the solve.
        effective_default_seed = cp_model.CpSolver().parameters.random_seed
        source_revision = os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION")
        hierarchical_input_snapshot = _write_hierarchical_solver_input_snapshot({
            "solver_inputs": {
                "sections": sections,
                "section_subjects": section_subjects,
                "rooms": rooms,
                "time_slots": time_slots,
                "faculty_subject_map": faculty_subject_map or {},
                "combined_groups": target_comb or [],
                "faculty_cadres": kwargs.get("faculty_cadres") or {},
                "faculty_weekly_caps": kwargs.get("faculty_weekly_caps") or {},
                "faculty_daily_caps": kwargs.get("faculty_daily_caps") or {},
                "max_classes_per_teacher_per_day": kwargs.get("max_classes_per_teacher_per_day"),
                "warm_start_hints": kwargs.get("warm_start_hints") or [],
                "locked_slot_assignments": kwargs.get("locked_slot_assignments") or [],
                "other_solver_kwargs": kwargs,
            },
            "resource_locks_and_occupancy": {
                "blocked_room_slots_input": init_blocked_rooms or [],
                "blocked_faculty_slots_input": init_blocked_facs or [],
                "initial_occupied_room_slots": occupied_room_slots,
                "initial_occupied_faculty_slots": occupied_faculty_slots,
                "prior_stage_occupancy_policy": "Each completed stage contributes its assigned room/faculty slots to subsequent stages.",
            },
            "execution": {
                "solver_config": cfg.model_dump() if callable(getattr(cfg, "model_dump", None)) else getattr(cfg, "__dict__", {}),
                "source_revision": source_revision,
                "python_version": platform.python_version(),
                "ortools_version": getattr(cp_model, "__version__", None),
                "effective_default_random_seed": effective_default_seed,
                "configured_random_seed": cfg.random_seed,
                "retry_seed_policy": "base_seed + 1000 + stage_index when a deferred retry is needed",
                "total_timeout_seconds": total_time,
                "active_year_order": active_years,
                "global_minors_honors_scope": global_minors_honors_scope,
                "stage_subject_counts": stage_subject_counts,
                "stage_order": [
                    {
                        "stage": index,
                        "section_ids": [section.get("id") for section in stage_sections],
                        "section_names": [str(section.get("name") or section.get("id")) for section in stage_sections],
                        "section_record_ids": [section.get("section_record_id") for section in stage_sections],
                    }
                    for index, stage_sections in enumerate(cohort_stages, 1)
                ],
            },
        })

        for stage_idx, stage_secs in enumerate(cohort_stages, 1):
            _hier_cancel_check = kwargs.get("cancel_check")
            if callable(_hier_cancel_check) and _hier_cancel_check():
                return {
                    "status": "CANCELLED",
                    "optimality_scope": "NONE",
                    "objective_contract_honored": False,
                    "entries": [],
                    "entries_count": 0,
                    "schedule": [],
                    "runtime_seconds": round(total_runtime, 2),
                    "hard_violations": 0,
                    "soft_violations": 0,
                    "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                    "completion_rate": 0.0,
                    "is_complete": False,
                    "solver_diagnostics": {"cancelled_before_stage": stage_idx},
                }
            stage_sec_names = [str(s.get("name") or s.get("id")) for s in stage_secs]
            remaining_time = max(0.0, deadline - time.monotonic())
            stages_left = num_stages - stage_idx + 1

            if remaining_time <= 0:
                logger.warning(
                    "[Hierarchical Solver] Deadline reached before stage %d/%d; stopping.",
                    stage_idx, num_stages
                )
                failed_stages_count += stages_left
                break

            this_stage_subjects = stage_subject_counts[stage_idx - 1]
            remaining_subjects = max(1, sum(stage_subject_counts[stage_idx - 1:]))
            subject_weight = this_stage_subjects / remaining_subjects
            is_multi = len(stage_secs) > 1
            _n_total_secs = len(sections)
            fair_share = remaining_time / max(1, stages_left)
            weighted_share = remaining_time * subject_weight
            stage_time = max(0.05, min(remaining_time, max(fair_share, weighted_share)))
            if not is_multi:
                # Prevent any single-section stage from starving later stages
                stage_time = min(stage_time, max(1.0, fair_share * 1.5), 20.0)
            if cfg.solver_mode == "two_stage" and cfg.random_seed is not None:
                # Allow a difficult stage to borrow slack for deterministic search.
                # Keep a quarter of the remaining deadline for retries and
                # reserve half a fair share for each subsequent stage.
                spendable = remaining_time * 0.75 - fair_share * (stages_left - 1) * 0.5
                stage_time = min(spendable, max(stage_time, 6.0))

            logger.info(
                "[Hierarchical Solver] Executing stage %d/%d with %d sections: %s (stage_timeout=%.2fs, remaining_time=%.2fs)",
                stage_idx, len(cohort_stages), len(stage_secs), stage_sec_names, stage_time, remaining_time
            )

            stage_cfg = cfg.model_copy(update={
                "algorithm": "CP-SAT",
                "use_hierarchical": False,
                "timeout_seconds": stage_time,
                "total_sections": _n_total_secs,
                "global_minors_honors_scope": global_minors_honors_scope,
            })
            solver = cls(stage_cfg)

            stage_sec_ids = {str(s.get("id") or s.get("name")) for s in stage_secs}
            stage_subjs = [
                ss for ss in section_subjects
                if str(ss.get("section_id") or ss.get("sectionId")) in stage_sec_ids
            ]
            stage_combined_groups = _combined_groups_for_stage(stage_secs)

            # FIX #3 (Pre-flight): Detect guaranteed INFEASIBLE conditions BEFORE building
            # the expensive CP-SAT model. Catches HONORS/MINORS over-demand in microseconds.
            _preflight_ok = True
            _preflight_reason = ""
            _preflight_proof_code = None
            if not stage_subjs:
                _preflight_ok = False
                _preflight_reason = "No subjects found for this stage"
                _preflight_proof_code = "MISSING_SUBJECTS"
            else:
                _HONORS_KW = (
                    ("HONOR", "MINOR", "M_H", "MINORHONOR", "22MH")
                    if os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"
                    else ("HONOR", "MINOR", "M_H", "MINORHONOR")
                )
                stage_section_by_ref = {}
                for stage_sec in stage_secs:
                    stage_id = str(stage_sec.get("id") or "")
                    stage_name = str(stage_sec.get("name") or stage_id)
                    stage_topology = _hierarchy_topology_for_section(stage_sec)
                    stage_section_by_ref[stage_id] = (stage_sec, stage_topology)
                    stage_section_by_ref[stage_name] = (stage_sec, stage_topology)
                for _ss in stage_subjs:
                    _sc = str(_ss.get("subject_code", "")).strip().upper()
                    _st = str(_ss.get("subject_type", "")).strip().upper()
                    _needed = int(_ss.get("total_slots_needed") or 0)
                    if not (any(k in _sc for k in _HONORS_KW) or any(k in _st for k in _HONORS_KW)):
                        continue
                    section_ref = str(_ss.get("section_id") or _ss.get("sectionId") or "")
                    stage_section, fallback_topology = stage_section_by_ref.get(section_ref, (None, None))
                    section_topology = _hierarchy_topology_for_section(stage_section) if stage_section else fallback_topology
                    if section_topology is None:
                        section_topology = TimeGridTopology.from_time_slots(time_slots or [])
                    honors_capacity = _configured_minors_honors_capacity(
                        section_topology, minors_honors_policy
                    )
                    if _needed > honors_capacity:
                        _preflight_ok = False
                        _preflight_reason = (
                            f"HC-09 violation: {_sc} demands {_needed} slots but only "
                            f"{honors_capacity} configured HONORS/MINORS-eligible teaching slots "
                            f"exist on the selected calendar. Reduce weekly_hours to â‰¤{honors_capacity}."
                        )
                        _preflight_proof_code = "HC09_OVER_DEMAND"
                        break

            if not _preflight_ok:
                failed_stages_count += 1
                logger.warning(
                    "[Hierarchical Solver] Stage %d/%d (%s) SKIPPED (pre-flight rejection, proof=%s): %s",
                    stage_idx, len(cohort_stages), stage_sec_names, _preflight_proof_code, _preflight_reason
                )
                logger.info(
                    "[Hierarchical Solver] Stage %d/%d completed: status=INFEASIBLE (pre-flight), "
                    "stage_entries=0, cumulative_entries=%d, stage_runtime=0.00s",
                    stage_idx, len(cohort_stages), len(all_entries)
                )
                stage_audit_manifest.append({
                    "stage": stage_idx,
                    "sections": stage_sec_names,
                    "status": "PREFLIGHT_FAIL",
                    "entries": 0,
                    "runtime_seconds": 0.0,
                    "selected_attempt": None,
                    "attempts": [],
                    "preflight_reason": _preflight_reason,
                    "preflight_proof_code": _preflight_proof_code,
                })
                continue  # Skip CP-SAT model build entirely â€” saves 0.2-2s per infeasible stage

            # Pass locked slot assignments if any were recorded for sections in this stage
            this_stage_locks: List[Dict[str, Any]] = []
            seen_lock_keys = set()
            for s in stage_secs:
                s_u = str(s.get("name") or s.get("id") or "").strip().upper()
                s_id_u = str(s.get("id") or "").strip().upper()
                for k in (s_u, s_id_u, s_u.replace("-A", "") if "-A" in s_u else f"{s_u}-A"):
                    if k in combined_locked_by_sec:
                        for lock in combined_locked_by_sec[k]:
                            l_day = str(lock.get("day") or "").upper()
                            l_p = str(lock.get("period") or "")
                            l_room = str(lock.get("room_id") or "").upper()
                            l_sub = str(lock.get("subject_code") or "").upper()
                            l_key = (l_day, l_p, l_room, l_sub)
                            if l_key not in seen_lock_keys:
                                seen_lock_keys.add(l_key)
                                this_stage_locks.append(lock)

            stage_kwargs = {
                k: v for k, v in kwargs.items()
                if k not in (
                    "locked_slot_assignments",
                    "allow_soft_quota_slack",
                    "max_classes_per_teacher_per_day",
                    "use_beam_search",
                    "beam_width",
                    "deadline_monotonic",
                    "cancel_check",
                )
            }
            stage_kwargs["minors_honors_policy"] = minors_honors_policy

            # Prioritize a tight-fit pool, then retain the tail. Capacity,
            # profile restrictions and multi-period availability mean that
            # aggregate free slots do not prove room interchangeability.
            stage_rooms = rooms
            _has_custom_rules = bool(kwargs.get("custom_rules"))
            if not _has_custom_rules:
                try:
                    from app.services.constraint_context_service import ConstraintContextService
                    _has_custom_rules = bool(ConstraintContextService.get_compiled_custom_rules())
                except Exception:
                    pass
            _disable_pool_reduction = os.getenv("CPSAT_DISABLE_STAGE_ROOM_POOL_REDUCTION", "false").strip().lower() == "true"
            if (cfg.solver_mode != "two_stage" and len(rooms) > 36 and not _disable_pool_reduction
                    and not _has_custom_rules and not stage_combined_groups):
                _stage_has_lab = any(
                    str(ss.get("subject_type") or "").strip().upper() in {"P", "LAB", "PRACTICAL"}
                    for ss in stage_subjs
                )
                _stage_has_gpu = any(
                    bool(ss.get("gpu_required")) for ss in stage_subjs
                )
                _locked_room_refs = {
                    str(lk.get("room_id") or lk.get("room") or "").strip().upper()
                    for lk in this_stage_locks
                }
                try:
                    from backend.solver.combined_cohorts import get_section_anchor_room as _get_anchor
                except ImportError:
                    from solver.combined_cohorts import get_section_anchor_room as _get_anchor
                for _sec_item in stage_secs:
                    _anc = _get_anchor(str(_sec_item.get("name") or _sec_item.get("id") or ""))
                    if _anc:
                        _locked_room_refs.add(str(_anc).strip().upper())
                    if _sec_item.get("anchor_room_code"):
                        _locked_room_refs.add(str(_sec_item["anchor_room_code"]).strip().upper())
                # Shift- & demand-aware adaptive room pool: measure free slots strictly
                # inside this stage's own shift(s) so rooms packed in another shift never
                # displace open rooms, and prefer tight-fit capacity (SC-05) whenever
                # ample headroom exists (NEW-68 / NEW-77 / NEW-78).
                _stage_shifts: Set[str] = set()
                _sp_map = kwargs.get("section_profiles") or {}
                for _sec_item in stage_secs:
                    _sc_id = _sec_item.get("id")
                    _prof = (
                        _sp_map.get(_sc_id)
                        or _sp_map.get(str(_sc_id))
                        or _sp_map.get(_sec_item.get("name"))
                        or {}
                    )
                    _sh = str(_sec_item.get("shift_code") or _sec_item.get("shift_id") or _prof.get("shift_code") or _prof.get("shift_id") or "").strip().upper()
                    if _sh:
                        _stage_shifts.add(_sh)
                _stage_slot_keys: List[Tuple[str, str]] = []
                for _ts in (time_slots or []):
                    if _ts.get("is_blocked") or _ts.get("is_break") or _ts.get("period") is None:
                        continue
                    _ts_sh = str(_ts.get("shift_code") or _ts.get("shift_id") or "").strip().upper()
                    if _stage_shifts and _ts_sh and _ts_sh not in _stage_shifts:
                        continue
                    _ts_day = str(_ts.get("day") or _ts.get("day_of_week") or "").strip().upper()
                    _ts_per = str(_ts.get("period"))
                    _ts_id = str(_ts.get("id") or "")
                    _dp = f"{_ts_day}_{_ts_per}".upper() if _ts_day else ""
                    if _dp or _ts_id:
                        _stage_slot_keys.append((_dp, _ts_id))
                _stage_demand = sum(int(ss.get("total_slots_needed") or 0) for ss in stage_subjs)
                _total_stage_slots = max(1, len(_stage_slot_keys))
                _room_free_slots: Dict[Any, int] = {}
                for _rm in rooms:
                    _rid = _rm.get("id")
                    _rc_u = str(_rm.get("code") or "").strip().upper()
                    _rkeys = (str(_rid), _rc_u)
                    _free = 0
                    for _dp, _tid in _stage_slot_keys:
                        _occ = False
                        for _rk in _rkeys:
                            if not _rk:
                                continue
                            if (_dp and (_rk, _dp) in occupied_room_slots) or (_tid and (_rk, _tid) in occupied_room_slots):
                                _occ = True
                                break
                        if not _occ:
                            _free += 1
                    _room_free_slots[_rid] = _free
                _by_type: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
                _pinned_rooms: List[Dict[str, Any]] = []
                _pinned_ids: Set[Any] = set()
                for _rm in rooms:
                    _rid = _rm.get("id")
                    _rc = str(_rm.get("code") or "").strip().upper()
                    _rt = str(_rm.get("room_type") or "classroom").strip().lower()
                    if (
                        (_rm.get("gpu_capable") and _stage_has_gpu)
                        or _rm.get("features")
                        or _rm.get("equipment")
                        or _rm.get("accessible")
                        or _rc in _locked_room_refs
                        or str(_rid).upper() in _locked_room_refs
                    ):
                        _pinned_rooms.append(_rm)
                        _pinned_ids.add(_rid)
                        continue
                    if not _stage_has_gpu and _rm.get("gpu_capable"):
                        continue
                    if not _stage_has_lab and "lab" in _rt:
                        continue
                    _by_type[_rt].append(_rm)
                _stage_max_strength = max(
                    (int(ss.get("student_count") or 0) for ss in stage_subjs),
                    default=0,
                ) or max((int(sc.get("student_count") or sc.get("strength") or 0) for sc in stage_secs), default=0)
                _selected_rooms = list(_pinned_rooms)
                for _rt, _rlist in _by_type.items():
                    _eligible = [r for r in _rlist if _room_free_slots.get(r.get("id"), 0) > 0] or _rlist
                    _avg_free_ratio = (
                        sum(_room_free_slots.get(r.get("id"), 0) for r in _eligible)
                        / max(1, len(_eligible) * _total_stage_slots)
                    )
                    if len(stage_secs) == 1 and not _stage_has_lab and not _stage_has_gpu:
                        if _avg_free_ratio >= 0.60:
                            _per_type_cap = 4
                        elif _avg_free_ratio >= 0.35:
                            _per_type_cap = 6
                        else:
                            _per_type_cap = 8
                    else:
                        _per_type_cap = max(8, len(stage_secs) * 4)
                    # Guarantee selected rooms hold at least enough aggregate free slots for demand
                    def _room_sort_key(r: Dict[str, Any]):
                        _cap = int(r.get("capacity") or 0)
                        _free = _room_free_slots.get(r.get("id"), 0)
                        _fits_cap = 0 if (_stage_max_strength <= 0 or _cap >= _stage_max_strength) else 1
                        _fit_waste = (_cap - _stage_max_strength) if (_stage_max_strength > 0 and _cap >= _stage_max_strength) else (10_000 + abs(_cap - _stage_max_strength))
                        _ample = 0 if _free >= max(4, _stage_demand // 2) else 1
                        return (
                            _fits_cap,
                            _ample,
                            _fit_waste if (_stage_max_strength > 0 and _free >= max(4, _stage_demand // 2)) else -_free,
                            -_free,
                            str(r.get("code") or r.get("id") or ""),
                        )
                    _eligible.sort(key=_room_sort_key)
                    _picked_free = sum(_room_free_slots.get(r.get("id"), 0) for r in _selected_rooms)
                    for _idx_rm, _rm in enumerate(_eligible):
                        if _idx_rm >= _per_type_cap and _picked_free >= max(_stage_demand, 1) * 2:
                            break
                        if _idx_rm >= max(_per_type_cap * 3, 12):
                            break
                        if _rm.get("id") not in _pinned_ids:
                            _selected_rooms.append(_rm)
                            _pinned_ids.add(_rm.get("id"))
                            _picked_free += _room_free_slots.get(_rm.get("id"), 0)
                if 0 < len(_selected_rooms) < len(rooms):
                    stage_rooms = _selected_rooms + [
                        room for room in rooms if room.get("id") not in _pinned_ids
                    ]

            stage_res = solver.solve(
                sections=stage_secs,
                section_subjects=stage_subjs,
                rooms=stage_rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_subject_map,
                combined_groups=stage_combined_groups,
                progress_callback=progress_callback,
                blocked_room_slots=occupied_room_slots,
                blocked_faculty_slots=occupied_faculty_slots,
                locked_slot_assignments=this_stage_locks if this_stage_locks else None,
                max_classes_per_teacher_per_day=kwargs.get("max_classes_per_teacher_per_day"),
                deadline_monotonic=deadline,
                cancel_check=kwargs.get("cancel_check"),
                **stage_kwargs
            )
            if stage_res.get("status") == "CANCELLED":
                return {
                    "status": "CANCELLED",
                    "optimality_scope": "NONE",
                    "objective_contract_honored": False,
                    "entries": [],
                    "entries_count": 0,
                    "schedule": [],
                    "runtime_seconds": round(total_runtime + float(stage_res.get("runtime_seconds") or 0.0), 2),
                    "hard_violations": 0,
                    "soft_violations": 0,
                    "unscheduled_demand": sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects),
                    "completion_rate": 0.0,
                    "is_complete": False,
                    "solver_diagnostics": {"cancelled_in_stage": stage_idx, "stage_diagnostics": stage_res.get("solver_diagnostics")},
                }
            stage_attempts = [{
                "attempt": 1,
                "budget_seconds": stage_time,
                "status": stage_res.get("status", "UNKNOWN"),
                "runtime_seconds": stage_res.get("runtime_seconds", 0.0),
                "status_demotion_reasons": stage_res.get("solver_diagnostics", {}).get(
                    "status_demotion_reasons"
                ),
                "diagnostics": stage_res.get("solver_diagnostics"),
            }]
            selected_attempt = 0

            entries = stage_res.get("entries", [])
            st_status = stage_res.get("status")
            stage_demand_complete = False
            dr = stage_res.get("demand_report")
            if dr:
                stage_demand_complete = (
                    bool(dr.get("is_complete", False)) if isinstance(dr, dict) else bool(getattr(dr, "is_complete", False))
                )
            elif entries:
                total_needed_stage = sum(int(ss.get("total_slots_needed") or 0) for ss in stage_subjs)
                stage_demand_complete = (len(entries) >= total_needed_stage)

            active_soft_quota_slack = bool(kwargs.get("allow_soft_quota_slack", False))
            active_max_daily_cap = kwargs.get("max_classes_per_teacher_per_day")

            should_retry = (
                st_status == "INFEASIBLE"
                or (st_status == "PARTIAL" and not stage_demand_complete)
            )
            if should_retry:
                logger.warning(
                    "[Hierarchical Solver] Stage %d/%d (%s) finished with non-feasible status: %s (entries=%d). Attempting fallback retry with frozen daily faculty cap...",
                    stage_idx, len(cohort_stages), stage_sec_names, st_status, len(entries)
                )
                retry_remaining = max(0.0, deadline - time.monotonic())
                retry_time = min(retry_remaining, max(0.05, stage_time))
                if retry_time <= 0:
                    failed_stages_count += 1
                    logger.warning("[Hierarchical Solver] Stage %d retry skipped: global deadline reached.", stage_idx)
                    retry_time = 0.0
                if retry_time > 0:
                    # Freeze the approved daily faculty cap across retries (never silently increment).
                    retry_max_daily_cap = kwargs.get("max_classes_per_teacher_per_day")
                    retry_cfg = cfg.model_copy(update={
                        "algorithm": "CP-SAT",
                        "use_hierarchical": False,
                        "timeout_seconds": retry_time,
                        "total_sections": len(sections),
                        "global_minors_honors_scope": global_minors_honors_scope,
                    })
                    retry_solver = cls(retry_cfg)
                    stage_res_retry = retry_solver.solve(
                        sections=stage_secs,
                        section_subjects=stage_subjs,
                        rooms=rooms,
                        time_slots=time_slots,
                        faculty_subject_map=faculty_subject_map,
                        combined_groups=stage_combined_groups,
                        progress_callback=progress_callback,
                        blocked_room_slots=occupied_room_slots,
                        blocked_faculty_slots=occupied_faculty_slots,
                        locked_slot_assignments=this_stage_locks if this_stage_locks else None,
                        allow_soft_quota_slack=True,
                        max_classes_per_teacher_per_day=retry_max_daily_cap,
                        deadline_monotonic=deadline,
                        cancel_check=kwargs.get("cancel_check"),
                        **stage_kwargs
                    )
                    stage_attempts.append({
                        "attempt": 2,
                        "budget_seconds": retry_time,
                        "status": stage_res_retry.get("status", "UNKNOWN"),
                        "runtime_seconds": stage_res_retry.get("runtime_seconds", 0.0),
                        "status_demotion_reasons": stage_res_retry.get("solver_diagnostics", {}).get(
                            "status_demotion_reasons"
                        ),
                        "diagnostics": stage_res_retry.get("solver_diagnostics"),
                    })
                    retry_status = stage_res_retry.get("status")
                    retry_entries = stage_res_retry.get("entries", [])
                    retry_quality = int(stage_res_retry.get("valid_demand_covered_periods") or len(retry_entries))
                    current_quality = int(stage_res.get("valid_demand_covered_periods") or len(entries))
                    if retry_status in ("OPTIMAL", "FEASIBLE") and retry_entries:
                        stage_res, entries, st_status = stage_res_retry, retry_entries, retry_status
                        selected_attempt = 1
                        active_soft_quota_slack = True
                        active_max_daily_cap = retry_max_daily_cap
                    elif retry_status == "PARTIAL" and retry_entries and retry_quality >= current_quality:
                        stage_res, entries, st_status = stage_res_retry, retry_entries, retry_status
                        selected_attempt = 1
                        active_soft_quota_slack = True
                        active_max_daily_cap = retry_max_daily_cap
                    else:
                        failed_stages_count += 1
                        logger.warning(
                            "[Hierarchical Solver] Stage %d/%d (%s) retry produced no usable candidate: status=%s",
                            stage_idx, len(cohort_stages), stage_sec_names, retry_status
                        )

                # A nonempty PARTIAL result is a candidate fragment, not an
                # accepted stage. Continue solving the same full demand using
                # those assignments as hints, bounded by the global deadline.
                if st_status == "PARTIAL" and entries:
                    continuation_remaining = max(0.0, deadline - time.monotonic())
                    continuation_time = min(continuation_remaining, max(0.05, stage_time))
                    if continuation_time > 0:
                        hint_sections = {str(s.get("id") or s.get("name")): s for s in stage_secs}
                        hint_subjects = {
                            str(ss.get("subject_id") or ss.get("subjectId")): ss
                            for ss in stage_subjs
                        }
                        hint_rooms = {str(r.get("code") or r.get("id")): r for r in rooms}
                        hint_slots = {
                            (str(t.get("day", "")).upper(), str(t.get("period", ""))): t
                            for t in time_slots
                        }
                        continuation_hints = []
                        for entry in entries:
                            section = hint_sections.get(str(entry.get("section_id")))
                            subject = hint_subjects.get(str(entry.get("subject_id")))
                            room = hint_rooms.get(str(entry.get("room") or entry.get("room_code") or entry.get("room_id")))
                            slot = hint_slots.get((str(entry.get("day", "")).upper(), str(entry.get("period", ""))))
                            if section and subject and room and slot:
                                continuation_hints.append({
                                    "section_id": section.get("id"),
                                    "subject_id": subject.get("subject_id") or subject.get("subjectId"),
                                    "room_id": room.get("id"),
                                    "time_slot_id": slot.get("id"),
                                })
                        continuation_cfg = cfg.model_copy(update={
                            "algorithm": "CP-SAT", "use_hierarchical": False,
                            "timeout_seconds": continuation_time,
                            "total_sections": len(sections),
                            "global_minors_honors_scope": global_minors_honors_scope,
                        })
                        continuation_kwargs = {k: v for k, v in stage_kwargs.items() if k != "warm_start_hints"}
                        if active_soft_quota_slack:
                            continuation_kwargs["allow_soft_quota_slack"] = True
                        if active_max_daily_cap is not None:
                            continuation_kwargs["max_classes_per_teacher_per_day"] = active_max_daily_cap
                        continuation_res = cls(continuation_cfg).solve(
                            sections=stage_secs, section_subjects=stage_subjs,
                            rooms=rooms, time_slots=time_slots,
                            faculty_subject_map=faculty_subject_map,
                            combined_groups=stage_combined_groups,
                            progress_callback=progress_callback,
                            blocked_room_slots=occupied_room_slots,
                            blocked_faculty_slots=occupied_faculty_slots,
                            locked_slot_assignments=this_stage_locks if this_stage_locks else None,
                            warm_start_hints=continuation_hints,
                            deadline_monotonic=deadline,
                            cancel_check=kwargs.get("cancel_check"),
                            **continuation_kwargs,
                        )
                        stage_attempts.append({
                            "attempt": 3,
                            "budget_seconds": continuation_time,
                            "status": continuation_res.get("status", "UNKNOWN"),
                            "runtime_seconds": continuation_res.get("runtime_seconds", 0.0),
                            "status_demotion_reasons": continuation_res.get("solver_diagnostics", {}).get(
                                "status_demotion_reasons"
                            ),
                            "diagnostics": continuation_res.get("solver_diagnostics"),
                        })
                        if continuation_res.get("status") in ("OPTIMAL", "FEASIBLE") and continuation_res.get("is_complete"):
                            stage_res = continuation_res
                            entries = continuation_res.get("entries", [])
                            st_status = continuation_res.get("status")
                            selected_attempt = 2
                        elif continuation_res.get("status") == "PARTIAL" and continuation_res.get("entries"):
                            continuation_quality = int(
                                continuation_res.get("valid_demand_covered_periods")
                                or len(continuation_res["entries"])
                            )
                            current_quality = int(stage_res.get("valid_demand_covered_periods") or len(entries))
                            if continuation_quality > current_quality:
                                stage_res = continuation_res
                                entries = continuation_res["entries"]
                                st_status = "PARTIAL"
                                selected_attempt = 2
            elif st_status not in ("OPTIMAL", "FEASIBLE") or not entries:
                # UNKNOWN means CP-SAT did not produce an incumbent. Rebuilding
                # the same large stage with relaxed soft bounds cannot turn
                # that status into an infeasibility proof and consumes budget
                # needed by later sections. Keep the run truthful and proceed.
                failed_stages_count += 1
                logger.warning(
                    "[Hierarchical Solver] Stage %d/%d (%s) has no usable candidate (status=%s); skipping duplicate retry.",
                    stage_idx, len(cohort_stages), stage_sec_names, st_status,
                )
                if st_status == "UNKNOWN" and not entries:
                    deferred_unknown_stages.append({
                        "stage": stage_idx,
                        "sections": stage_secs,
                        "subjects": stage_subjs,
                        "combined_groups": stage_combined_groups,
                        "locked_assignments": this_stage_locks,
                        "stage_kwargs": dict(stage_kwargs),
                        "max_classes_per_teacher_per_day": kwargs.get("max_classes_per_teacher_per_day"),
                        "manifest_index": len(stage_audit_manifest),
                        "initial_result": stage_res,
                        "initial_attempts": stage_attempts,
                    })
            for conflict in stage_res.get("solver_diagnostics", {}).get(
                "inherited_faculty_consecutive_conflicts", []
            ):
                conflict_key = (
                    str(conflict.get("faculty")),
                    str(conflict.get("day")),
                    tuple(int(period) for period in conflict.get("window_periods", [])),
                )
                if conflict_key not in inherited_conflict_keys:
                    inherited_conflict_keys.add(conflict_key)
                    inherited_faculty_consecutive_conflicts.append(conflict)
            all_entries.extend(entries)
            total_runtime += stage_res.get("runtime_seconds", 0.0)

            logger.info(
                "[Hierarchical Solver] Stage %d/%d completed: status=%s, stage_entries=%d, cumulative_entries=%d, stage_runtime=%.2fs",
                stage_idx, len(cohort_stages), st_status, len(entries), len(all_entries), stage_res.get("runtime_seconds", 0.0)
            )

            stage_audit_manifest.append({
                "stage": stage_idx,
                "sections": stage_sec_names,
                "status": st_status,
                "entries": len(entries),
                "runtime_seconds": round(stage_res.get("runtime_seconds", 0.0), 2),
                "budget_seconds": round(sum(float(a.get("budget_seconds", 0.0) or 0.0) for a in stage_attempts), 3),
                "used_seconds": round(sum(float(a.get("runtime_seconds", 0.0) or 0.0) for a in stage_attempts), 3),
                "selected_attempt": selected_attempt,
                "inherited_faculty_consecutive_conflicts": stage_res.get("solver_diagnostics", {}).get(
                    "inherited_faculty_consecutive_conflicts", []
                ),
                "status_demotion_reasons": stage_res.get("solver_diagnostics", {}).get(
                    "status_demotion_reasons"
                ),
                "attempts": stage_attempts,
            })

            # If this stage scheduled a primary section for a combined group,
            # record the locked slot assignments for partner secondary sections
            for s in stage_secs:
                s_u = str(s.get("name") or s.get("id") or "").strip().upper()
                for grp in (target_comb or []):
                    if isinstance(grp, dict):
                        p_raw = grp.get("primary_section") or (grp.get("section_ids", [])[0] if grp.get("section_ids") else "")
                        sec_raw = grp.get("secondary_sections") or (grp.get("section_ids", [])[1:] if grp.get("section_ids") else [])
                        grp_sub_keys = [str(k).strip().upper() for k in grp.get("subject_ids", []) if k]
                        if not grp_sub_keys:
                            grp_sub_keys = [str(k).strip().upper() for k in (grp.get("subject_code"), grp.get("subject_name")) if k]
                    else:
                        p_raw = getattr(grp, "primary_section", "")
                        sec_raw = getattr(grp, "secondary_sections", [])
                        grp_sub_keys = [str(k).strip().upper() for k in (getattr(grp, "subject_code", None), getattr(grp, "subject_name", None)) if k]

                    p_u = str(p_raw).strip().upper()
                    if s_u == p_u or s_u.replace("-A", "") == p_u.replace("-A", ""):
                        for e in entries:
                            e_code = str(e.get("subject_code") or "").strip().upper()
                            e_name = str(e.get("subject_name") or e.get("subject") or "").strip().upper()
                            e_sub_id = str(e.get("subject_id") or "").strip().upper()
                            e_base = cls.get_base_subject_code(e_code)
                            e_room = str(e.get("room") or e.get("room_id") or e.get("room_code") or "").strip().upper()
                            grp_room = str(grp.get("room_id") or "").strip().upper()

                            is_lab_entry = (
                                str(e.get("entry_type") or e.get("type") or "").upper() in ("P", "LAB", "IDP")
                                or int(e.get("span_periods") or e.get("spanPeriods") or 1) >= 2
                            )
                            is_exact_group = isinstance(grp, dict) and grp.get("policy_exact_binding") is True
                            # Legacy directives never synchronize practical laboratory sessions across sections
                            if is_lab_entry and not is_exact_group:
                                continue

                            # If the combined group designates a specific room, e must match that room for theory/tutorials.
                            if not is_lab_entry and grp_room and e_room:
                                canon_grp_r = ConstraintRules.canonical_room_code(grp_room)
                                canon_e_r = ConstraintRules.canonical_room_code(e_room)
                                if canon_grp_r and canon_e_r:
                                    if canon_grp_r != canon_e_r:
                                        continue
                                elif grp_room != e_room and grp_room.replace("-", "") != e_room.replace("-", ""):
                                    continue

                            # Exact base subject code matching (NEVER use 'k in e_code' which falsely matches 'DS' in 'SFCDS')
                            matches_grp_sub = False
                            for k in grp_sub_keys:
                                if not k:
                                    continue
                                k_base = cls.get_base_subject_code(k)
                                if e_code == k or e_name == k or e_sub_id == k or e_base == k or e_base == k_base or e_name == k_base:
                                    matches_grp_sub = True
                                    break

                            if matches_grp_sub:
                                for sec_partner in sec_raw:
                                    partner_u = str(sec_partner).strip().upper()
                                    lock_entry = {
                                        "section_id": partner_u,
                                        "subject_code": e.get("subject_code"),
                                        "subject_name": e.get("subject_name") or e.get("subject"),
                                        "subject_id": e.get("subject_id"),
                                        "room_id": e.get("room") or e.get("room_id") or e.get("room_code"),
                                        "slot_id": e.get("time_slot_id") or e.get("slot_id"),
                                        "day": e.get("day"),
                                        "period": e.get("period"),
                                        "faculty": e.get("faculty") or e.get("facultyName") or "",
                                        "faculty_name": e.get("faculty") or e.get("facultyName") or "",
                                        "faculty_ids": e.get("faculty_ids") or e.get("facultyNames") or [],
                                        "entry_type": e.get("entry_type") or e.get("type") or ("P" if is_lab_entry else "L"),
                                    }
                                    combined_locked_by_sec[partner_u].append(lock_entry)
                                    s_sub = lock_entry.get("subject_name") or lock_entry.get("subject_code")
                                    logger.info(
                                        "[Hierarchical Solver] Synchronized combined slot: %s -> %s for %s at %s (%s P%s)",
                                        s_u, partner_u, s_sub, lock_entry["room_id"], lock_entry["day"], lock_entry["period"]
                                    )

            # Accumulate assigned room and faculty slots to guarantee inter-cohort exclusivity
            for e in entries:
                t_val = str(e.get("time_slot_id") or "")
                resource_time_keys = _hierarchy_resource_time_keys(t_val)
                day_val, p_start = _hierarchical_entry_period(e)

                r_val = str(e.get("room") or e.get("room_id") or e.get("roomCode") or e.get("room_code") or "").strip()
                r_norm = ConstraintRules.normalize_string(r_val) if r_val else ""
                r_code_raw = str(e.get("room_code") or e.get("roomCode") or r_val).strip()

                # Labs and IDP emit one row per constituent slot; non-lab spans
                # (e.g. 2-period tutorials) emit one row at p_start with span_periods > 1.
                e_type_u = str(e.get("entry_type") or e.get("type") or "").strip().upper()
                if e_type_u in ("P", "LAB", "IDP"):
                    periods_to_block = (p_start,)
                else:
                    span_p = max(1, int(e.get("span_periods") or e.get("spanPeriods") or 1))
                    periods_to_block = tuple(range(p_start, p_start + span_p))
                for p_curr in periods_to_block:
                    day_p = f"{day_val}_{p_curr}".upper() if day_val else ""

                    if r_val and r_val.upper() not in ("VIRTUAL_LIBRARY", "VIRTUAL", "--", "/AL/IL"):
                        canon_r = ConstraintRules.canonical_room_code(r_val)
                        if day_p:
                            occupied_room_slots.add((r_val, day_p))
                            occupied_room_slots.add((r_val.upper(), day_p))
                            if canon_r:
                                occupied_room_slots.add((canon_r, day_p))
                            if r_code_raw:
                                occupied_room_slots.add((r_code_raw.upper(), day_p))
                                occupied_room_slots.add((ConstraintRules.canonical_room_code(r_code_raw), day_p))
                            if r_norm:
                                occupied_room_slots.add((r_norm, day_p))
                        if p_curr == p_start:
                            for conflict_time_key in resource_time_keys:
                                occupied_room_slots.add((r_val, conflict_time_key))
                                occupied_room_slots.add((r_val.upper(), conflict_time_key))
                                if canon_r:
                                    occupied_room_slots.add((canon_r, conflict_time_key))

                    # FIX #5 (P2): Track ALL faculty representations across all span periods
                    facs_to_block = set()
                    for k in ("faculty", "faculty_name", "facultyName"):
                        v = e.get(k)
                        if v:
                            if isinstance(v, list):
                                facs_to_block.update(str(x).strip().upper() for x in v if x)
                            else:
                                facs_to_block.add(str(v).strip().upper())
                    for k in ("facultyNames", "co_faculty"):
                        v = e.get(k)
                        if isinstance(v, list):
                            facs_to_block.update(str(x).strip().upper() for x in v if x)

                    for f_name in facs_to_block:
                        f_str = f_name.strip().upper()  # FIX #5: Always uppercase normalized
                        if f_str and not f_str.startswith("FACULTY (") and not f_str.startswith("MENTOR (") and f_str != "VIRTUAL":
                            # Guard: Do NOT block timeslots on section names erroneously in faculty fields
                            if any(f_str.startswith(p) for p in ("I ", "II ", "III ", "IV ", "I-", "II-", "III-", "IV-")) and any(k in f_str for k in ("AIML", "CSBS", "IOT", "DS", "CS", "BS", "MSC", "MTECH")):
                                continue
                            f_norm = ConstraintRules.normalize_string(f_str)
                            f_canon = re.sub(r'[^A-Z0-9]', '', f_str)
                            if day_p:
                                occupied_faculty_slots.add((f_str, day_p))
                                if f_norm:
                                    occupied_faculty_slots.add((f_norm, day_p))
                                if f_canon:
                                    occupied_faculty_slots.add((f_canon, day_p))
                            if p_curr == p_start:
                                for conflict_time_key in resource_time_keys:
                                    occupied_faculty_slots.add((f_str, conflict_time_key))
                                    if f_norm:
                                        occupied_faculty_slots.add((f_norm, conflict_time_key))
                                    if f_canon:
                                        occupied_faculty_slots.add((f_canon, conflict_time_key))

        # Give no-incumbent UNKNOWN stages one bounded, diversified pass after
        # the normal schedule has been built. This uses only the deadline slack
        # left by faster stages and treats every existing assignment as fixed
        # occupancy, so a retry cannot displace earlier stage output.
        for retry_index, deferred in enumerate(deferred_unknown_stages):
            retry_remaining = max(0.0, deadline - time.monotonic())
            retries_left = len(deferred_unknown_stages) - retry_index
            if retry_remaining <= 0.05:
                break
            # Keep a small bounded tail for ledger/conflict acceptance work.
            acceptance_reserve = min(5.0, retry_remaining * 0.1)
            retry_budget = max(
                0.05,
                (retry_remaining - acceptance_reserve) / max(1, retries_left),
            )
            stage_idx = int(deferred["stage"])
            retry_seed = (cfg.random_seed if cfg.random_seed is not None else 1) + 1000 + stage_idx
            retry_cfg = cfg.model_copy(update={
                "algorithm": "CP-SAT",
                "use_hierarchical": False,
                "timeout_seconds": retry_budget,
                "total_sections": len(sections),
                "global_minors_honors_scope": global_minors_honors_scope,
                "random_seed": retry_seed,
            })
            retry_solver = cls(retry_cfg)
            refreshed_deferred_locks: List[Dict[str, Any]] = []
            seen_def_lock_keys = set()
            for ds in deferred["sections"]:
                ds_u = str(ds.get("name") or ds.get("id") or "").strip().upper()
                ds_id_u = str(ds.get("id") or "").strip().upper()
                for lk_k in (ds_u, ds_id_u, ds_u.replace("-A", "") if "-A" in ds_u else f"{ds_u}-A"):
                    for lk in combined_locked_by_sec.get(lk_k, []):
                        l_key = (
                            str(lk.get("section_id") or "").upper(),
                            str(lk.get("day") or "").upper(),
                            str(lk.get("period") or ""),
                            str(lk.get("room_id") or "").upper(),
                            str(lk.get("subject_code") or "").upper(),
                        )
                        if l_key not in seen_def_lock_keys:
                            seen_def_lock_keys.add(l_key)
                            refreshed_deferred_locks.append(lk)
            effective_deferred_locks = refreshed_deferred_locks or deferred["locked_assignments"] or []
            retry_result = retry_solver.solve(
                sections=deferred["sections"],
                section_subjects=deferred["subjects"],
                rooms=rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_subject_map,
                combined_groups=deferred["combined_groups"],
                progress_callback=progress_callback,
                blocked_room_slots=occupied_room_slots,
                blocked_faculty_slots=occupied_faculty_slots,
                locked_slot_assignments=effective_deferred_locks or None,
                max_classes_per_teacher_per_day=deferred["max_classes_per_teacher_per_day"],
                deadline_monotonic=deadline,
                cancel_check=kwargs.get("cancel_check"),
                **deferred["stage_kwargs"],
            )
            retry_status = retry_result.get("status", "UNKNOWN")
            retry_entries = retry_result.get("entries", []) or []
            retry_runtime = float(retry_result.get("runtime_seconds", 0.0) or 0.0)
            total_runtime += retry_runtime
            audit_row = stage_audit_manifest[deferred["manifest_index"]]
            audit_row["attempts"].append({
                "attempt": 4,
                "kind": "DEFERRED_UNKNOWN_RETRY",
                "budget_seconds": retry_budget,
                "random_seed": retry_seed,
                "status": retry_status,
                "runtime_seconds": retry_runtime,
                "entries": len(retry_entries),
                "diagnostics": retry_result.get("solver_diagnostics"),
            })
            audit_row["budget_seconds"] = round(
                float(audit_row.get("budget_seconds", 0.0)) + retry_budget, 3
            )
            audit_row["used_seconds"] = round(
                float(audit_row.get("used_seconds", 0.0)) + retry_runtime, 3
            )
            audit_row["runtime_seconds"] = round(
                float(audit_row.get("runtime_seconds", 0.0)) + retry_runtime, 2
            )

            if retry_status in ("OPTIMAL", "FEASIBLE", "PARTIAL") and retry_entries:
                # The independent global conflict and demand gates below remain
                # authoritative; retain useful partial output without ever
                # turning it into a complete/publishable result by itself.
                all_entries.extend(retry_entries)
                audit_row["status"] = retry_status
                audit_row["entries"] = len(retry_entries)
                audit_row["selected_attempt"] = len(audit_row["attempts"]) - 1
                if retry_status in ("OPTIMAL", "FEASIBLE"):
                    failed_stages_count = max(0, failed_stages_count - 1)

                # Reserve the retry's slots before attempting another deferred
                # stage. Mirror the normal hierarchical occupancy key aliases.
                for entry in retry_entries:
                    day_val, period_val = _hierarchical_entry_period(entry)
                    day_period = f"{day_val}_{period_val}".upper() if day_val else ""
                    time_value = str(entry.get("time_slot_id") or entry.get("slot_id") or "")
                    resource_time_keys = _hierarchy_resource_time_keys(time_value)
                    room_value = str(
                        entry.get("room") or entry.get("room_id") or entry.get("roomCode")
                        or entry.get("room_code") or ""
                    ).strip()
                    room_values = {
                        room_value, room_value.upper(),
                        ConstraintRules.canonical_room_code(room_value),
                        ConstraintRules.normalize_string(room_value) if room_value else "",
                    } - {None, ""}
                    for room_key in room_values:
                        if day_period:
                            occupied_room_slots.add((room_key, day_period))
                        for conflict_time_key in resource_time_keys:
                            occupied_room_slots.add((room_key, conflict_time_key))

                    faculty_values: Set[str] = set()
                    for key in ("faculty", "faculty_name", "facultyName", "facultyNames", "faculty_ids", "co_faculty"):
                        value = entry.get(key)
                        if isinstance(value, (list, tuple, set)):
                            faculty_values.update(str(item).strip() for item in value if item)
                        elif value:
                            faculty_values.add(str(value).strip())
                    for faculty_value in faculty_values:
                        faculty_upper = faculty_value.upper()
                        faculty_keys = {
                            faculty_upper,
                            ConstraintRules.normalize_string(faculty_upper),
                            re.sub(r"[^A-Z0-9]", "", faculty_upper),
                        } - {""}
                        for faculty_key in faculty_keys:
                            if day_period:
                                occupied_faculty_slots.add((faculty_key, day_period))
                            for conflict_time_key in resource_time_keys:
                                occupied_faculty_slots.add((faculty_key, conflict_time_key))
            else:
                logger.info(
                    "[Hierarchical Solver] Deferred retry for stage %d returned no usable entries (status=%s).",
                    stage_idx, retry_status,
                )

        # Phase 4B: Bounded Cross-Stage LNS Recovery
        # When a stage remains starved/partial because earlier greedy stages
        # locked out a shared faculty or constrained room slot, jointly re-solve
        # the starved stage together with a bounded set of resource-sharing feasible stages
        # while keeping all other stages frozen and all HC-01..HC-15 intact.
        lns_remaining = deadline - time.monotonic()
        has_partial_stage = any(m.get("status") == "PARTIAL" for m in stage_audit_manifest)
        if (
            (failed_stages_count > 0 or has_partial_stage)
            and len(stage_audit_manifest) >= 2
            and lns_remaining > 1.5
        ):
            def _stage_sec_ids_and_names(stage_idx_0: int) -> Tuple[Set[str], Set[str]]:
                secs = cohort_stages[stage_idx_0]
                s_ids = {str(s.get("id") or s.get("name") or "").strip() for s in secs if (s.get("id") or s.get("name"))}
                s_names = {str(s.get("name") or s.get("id") or "").strip().upper() for s in secs if (s.get("name") or s.get("id"))}
                return s_ids, s_names

            starved_indices: List[int] = []
            for m_idx, m_row in enumerate(stage_audit_manifest):
                if m_row.get("status") not in ("OPTIMAL", "FEASIBLE"):
                    s_ids, s_names = _stage_sec_ids_and_names(m_idx)
                    stage_subjs_for_check = [
                        ss for ss in section_subjects
                        if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in s_ids
                    ]
                    if not stage_subjs_for_check:
                        continue
                    needed_periods = sum(
                        int(ss.get("total_slots_needed") or ss.get("hours_per_week") or ss.get("weekly_hours") or 1)
                        for ss in stage_subjs_for_check
                    )
                    scheduled_periods = sum(
                        int(e.get("span_periods") or 1)
                        for e in all_entries
                        if str(e.get("section_id") or "").strip() in s_ids
                        or str(e.get("section") or e.get("section_name") or "").strip().upper() in s_names
                    )
                    if scheduled_periods < needed_periods:
                        starved_indices.append(m_idx)

            # Each successful neighborhood changes the frozen occupancy.
            # Rebuild donors against it for every remaining deficit.
            for starved_idx in starved_indices:
                if deadline - time.monotonic() <= 1.5:
                    break
                starved_ids, _ = _stage_sec_ids_and_names(starved_idx)
                starved_subjs = [
                    ss for ss in section_subjects
                    if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in starved_ids
                ]
                starved_facs: Set[str] = set()
                for ss in starved_subjs:
                    for fk in ("faculty_name", "facultyName", "faculty", "co_faculty"):
                        fv = ss.get(fk)
                        if isinstance(fv, (list, tuple, set)):
                            starved_facs.update(str(x).strip().upper() for x in fv if x)
                        elif fv:
                            starved_facs.add(str(fv).strip().upper())

                donor_candidates: List[Tuple[bool, int, int]] = []
                for m_idx, m_row in enumerate(stage_audit_manifest):
                    if m_idx == starved_idx or m_row.get("status") not in ("OPTIMAL", "FEASIBLE"):
                        continue
                    c_ids, _ = _stage_sec_ids_and_names(m_idx)
                    c_facs: Set[str] = set()
                    for ss in section_subjects:
                        if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in c_ids:
                            for fk in ("faculty_name", "facultyName", "faculty", "co_faculty"):
                                fv = ss.get(fk)
                                if isinstance(fv, (list, tuple, set)):
                                    c_facs.update(str(x).strip().upper() for x in fv if x)
                                elif fv:
                                    c_facs.add(str(fv).strip().upper())
                    overlap = len(starved_facs & c_facs)
                    # Only earlier stages could have occupied shared faculty
                    # when the starved stage first ran. Keep later donors as
                    # fallbacks if fewer than two such stages exist.
                    donor_candidates.append((m_idx < starved_idx and overlap > 0, overlap, m_idx))

                donor_candidates.sort(reverse=True)
                for donor_indices in _recovery_groups(donor_candidates, cfg.solver_mode):
                    lns_remaining = deadline - time.monotonic()
                    cancel = kwargs.get("cancel_check")
                    if lns_remaining <= 1.5 or (callable(cancel) and cancel()):
                        break
                    if donor_indices:
                        unfrozen_indices = sorted([starved_idx] + donor_indices)
                        unfrozen_secs: List[Dict[str, Any]] = []
                        unfrozen_sec_ids: Set[str] = set()
                        unfrozen_sec_names: Set[str] = set()
                        for u_idx in unfrozen_indices:
                            unfrozen_secs.extend(cohort_stages[u_idx])
                            u_ids, u_names = _stage_sec_ids_and_names(u_idx)
                            unfrozen_sec_ids.update(u_ids)
                            unfrozen_sec_names.update(u_names)

                        unfrozen_subjs = [
                            ss for ss in section_subjects
                            if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in unfrozen_sec_ids
                        ]

                        frozen_entries: List[Dict[str, Any]] = []
                        unfrozen_old_entries: List[Dict[str, Any]] = []
                        for entry in all_entries:
                            e_sid = str(entry.get("section_id") or "").strip()
                            e_sname = str(entry.get("section") or entry.get("section_name") or "").strip().upper()
                            if e_sid in unfrozen_sec_ids or (e_sname and e_sname in unfrozen_sec_names):
                                unfrozen_old_entries.append(entry)
                            else:
                                frozen_entries.append(entry)

                        lns_blocked_rooms: Set[Tuple[str, str]] = set(blocked_room_slots or ())
                        lns_blocked_facs: Set[Tuple[str, str]] = set(blocked_faculty_slots or ())
                        for entry in frozen_entries:
                            day_val, period_val = _hierarchical_entry_period(entry)
                            day_period = f"{day_val}_{period_val}".upper() if day_val else ""
                            time_value = str(entry.get("time_slot_id") or entry.get("slot_id") or "")
                            resource_time_keys = _hierarchy_resource_time_keys(time_value)
                            room_value = str(
                                entry.get("room") or entry.get("room_id") or entry.get("roomCode")
                                or entry.get("room_code") or ""
                            ).strip()
                            room_values = {
                                room_value, room_value.upper(),
                                ConstraintRules.canonical_room_code(room_value),
                                ConstraintRules.normalize_string(room_value) if room_value else "",
                            } - {None, ""}
                            for room_key in room_values:
                                if day_period:
                                    lns_blocked_rooms.add((room_key, day_period))
                                for conflict_time_key in resource_time_keys:
                                    lns_blocked_rooms.add((room_key, conflict_time_key))

                            faculty_values_lns: Set[str] = set()
                            for key in ("faculty", "faculty_name", "facultyName", "facultyNames", "faculty_ids", "co_faculty"):
                                value = entry.get(key)
                                if isinstance(value, (list, tuple, set)):
                                    faculty_values_lns.update(str(item).strip() for item in value if item)
                                elif value:
                                    faculty_values_lns.add(str(value).strip())
                            for faculty_value in faculty_values_lns:
                                faculty_upper = faculty_value.upper()
                                faculty_keys = {
                                    faculty_upper,
                                    ConstraintRules.normalize_string(faculty_upper),
                                    re.sub(r"[^A-Z0-9]", "", faculty_upper),
                                } - {""}
                                for faculty_key in faculty_keys:
                                    if day_period:
                                        lns_blocked_facs.add((faculty_key, day_period))
                                    if time_value:
                                        lns_blocked_facs.add((faculty_key, time_value))

                        lns_budget = min(lns_remaining * 0.5, 10.0)
                        lns_cfg = cfg.model_copy(update={
                            "algorithm": "CP-SAT",
                            "use_hierarchical": False,
                            "timeout_seconds": lns_budget,
                            "enable_multi_start": False,
                            "total_sections": len(sections),
                            "global_minors_honors_scope": global_minors_honors_scope,
                        })
                        lns_locked: List[Dict[str, Any]] = []
                        seen_lns_keys = set()
                        for k, v_list in combined_locked_by_sec.items():
                            if k in unfrozen_sec_ids or str(k).strip().upper() in unfrozen_sec_names:
                                for lk in (v_list or []):
                                    l_key = (
                                        str(lk.get("section_id") or "").upper(),
                                        str(lk.get("day") or "").upper(),
                                        str(lk.get("period") or ""),
                                        str(lk.get("room_id") or "").upper(),
                                        str(lk.get("subject_code") or "").upper(),
                                    )
                                    if l_key not in seen_lns_keys:
                                        seen_lns_keys.add(l_key)
                                        lns_locked.append(lk)
                        lns_kwargs = {
                            k: v for k, v in kwargs.items()
                            if k not in {
                                "blocked_room_slots",
                                "blocked_faculty_slots",
                                "locked_slot_assignments",
                                "allow_soft_quota_slack",
                                "use_beam_search",
                                "beam_width",
                                "deadline_monotonic",
                                "cancel_check",
                            }
                        }
                        logger.info(
                            "[Hierarchical Solver] Phase 4B Cross-Stage LNS unfreezing stages %s (starved=%d, budget=%.2fs)",
                            unfrozen_indices, starved_idx, lns_budget,
                        )
                        lns_res = cls(lns_cfg).solve(
                            sections=unfrozen_secs,
                            section_subjects=unfrozen_subjs,
                            rooms=rooms,
                            time_slots=time_slots,
                            faculty_subject_map=faculty_subject_map,
                            combined_groups=_combined_groups_for_stage(unfrozen_secs),
                            progress_callback=progress_callback,
                            blocked_room_slots=lns_blocked_rooms,
                            blocked_faculty_slots=lns_blocked_facs,
                            locked_slot_assignments=lns_locked or None,
                            allow_soft_quota_slack=True,
                            deadline_monotonic=deadline,
                            cancel_check=kwargs.get("cancel_check"),
                            **lns_kwargs,
                        )
                        lns_status = lns_res.get("status", "UNKNOWN")
                        lns_entries = lns_res.get("entries", []) or []
                        lns_runtime = float(lns_res.get("runtime_seconds", 0.0) or 0.0)
                        total_runtime += lns_runtime

                        if lns_status in ("OPTIMAL", "FEASIBLE", "PARTIAL") and len(lns_entries) > len(unfrozen_old_entries):
                            logger.info(
                                "[Hierarchical Solver] Phase 4B Cross-Stage LNS improved entries %d -> %d (status=%s).",
                                len(unfrozen_old_entries), len(lns_entries), lns_status,
                            )
                            all_entries = frozen_entries + lns_entries
                            occupied_room_slots = set(lns_blocked_rooms)
                            occupied_faculty_slots = set(lns_blocked_facs)
                            for entry in lns_entries:
                                day_val, period_val = _hierarchical_entry_period(entry)
                                day_period = f"{day_val}_{period_val}".upper() if day_val else ""
                                time_value = str(entry.get("time_slot_id") or entry.get("slot_id") or "")
                                resource_time_keys = _hierarchy_resource_time_keys(time_value)
                                room_value = str(
                                    entry.get("room") or entry.get("room_id") or entry.get("roomCode")
                                    or entry.get("room_code") or ""
                                ).strip()
                                room_values = {
                                    room_value, room_value.upper(),
                                    ConstraintRules.canonical_room_code(room_value),
                                    ConstraintRules.normalize_string(room_value) if room_value else "",
                                } - {None, ""}
                                for room_key in room_values:
                                    if day_period:
                                        occupied_room_slots.add((room_key, day_period))
                                    for conflict_time_key in resource_time_keys:
                                        occupied_room_slots.add((room_key, conflict_time_key))
                                faculty_values_new: Set[str] = set()
                                for key in ("faculty", "faculty_name", "facultyName", "facultyNames", "faculty_ids", "co_faculty"):
                                    value = entry.get(key)
                                    if isinstance(value, (list, tuple, set)):
                                        faculty_values_new.update(str(item).strip() for item in value if item)
                                    elif value:
                                        faculty_values_new.add(str(value).strip())
                                for faculty_value in faculty_values_new:
                                    faculty_upper = faculty_value.upper()
                                    faculty_keys = {
                                        faculty_upper,
                                        ConstraintRules.normalize_string(faculty_upper),
                                        re.sub(r"[^A-Z0-9]", "", faculty_upper),
                                    } - {""}
                                    for faculty_key in faculty_keys:
                                        if day_period:
                                            occupied_faculty_slots.add((faculty_key, day_period))
                                        for conflict_time_key in resource_time_keys:
                                            occupied_faculty_slots.add((faculty_key, conflict_time_key))

                            for u_idx in unfrozen_indices:
                                u_ids, u_names = _stage_sec_ids_and_names(u_idx)
                                u_count = sum(
                                    1 for e in lns_entries
                                    if str(e.get("section_id") or "").strip() in u_ids
                                    or str(e.get("section") or e.get("section_name") or "").strip().upper() in u_names
                                )
                                stage_audit_manifest[u_idx]["entries"] = u_count
                                stage_audit_manifest[u_idx]["lns_recovery"] = True
                                if u_idx == starved_idx and lns_status in ("OPTIMAL", "FEASIBLE"):
                                    stage_audit_manifest[u_idx]["status"] = lns_status
                                    failed_stages_count = max(0, failed_stages_count - 1)
                            break

        # A partial neighborhood can fill the ledger yet still fail the final
        # checks. Try one independent construction under the original deadline.
        # A failed donor search may never set lns_recovery. Allow one
        # deterministic alternate construction for the default seed too.
        restart_seed = 2 if cfg.random_seed == 1 else 1
        if (cfg.solver_mode == "two_stage" and cfg.random_seed is not None
                and not construction_retry
                and any(row.get("status") not in ("FEASIBLE", "OPTIMAL", "SKIPPED")
                        for row in stage_audit_manifest)
                and deadline - time.monotonic() > time.monotonic() - start_monotonic
                and not (callable(kwargs.get("cancel_check")) and kwargs["cancel_check"]())):
            rerun = cls.solve_hierarchically(
                sections, section_subjects, rooms, time_slots, faculty_subject_map,
                combined_groups, progress_callback, cfg.model_copy(update={"random_seed": restart_seed}),
                blocked_room_slots, blocked_faculty_slots,
                **{**kwargs, "deadline_monotonic": deadline, "_construction_retry": True},
            )
            if (rerun.get("status") == "FEASIBLE" and not rerun.get("hard_violations")
                    and len(rerun.get("entries", ())) >= len(all_entries)):
                elapsed = time.monotonic() - start_monotonic
                rerun["runtime_seconds"] = elapsed
                rerun["fallback_reason"] = "PARTIAL_NEIGHBORHOOD_RESTART"
                rerun.setdefault("solver_diagnostics", {}).update(
                    fallback_reason="PARTIAL_NEIGHBORHOOD_RESTART", initial_seed=cfg.random_seed,
                    restart_seed=restart_seed, elapsed_seconds=elapsed)
                return rerun

        # Phase 5: Post-Hierarchical Mathematical Conflict Gate & Targeted Local Repair
        clash_rep = None
        clashes_before_repair = 0
        clashes_after_repair = 0
        selected_numeric_section_ids = {
            int(sec.get("section_record_id", sec.get("id"))) for sec in sections
            if type(sec.get("section_record_id", sec.get("id"))) is int
            and sec.get("section_record_id", sec.get("id")) > 0
        }
        verified_solver_combined_groups = [
            group for group in (target_comb or [])
            if isinstance(group, dict)
            and group.get("policy_exact_binding") is True
            and isinstance(group.get("section_ids"), list)
            and all(type(sid) is int and sid in selected_numeric_section_ids for sid in group["section_ids"])
            and isinstance(group.get("subject_ids_by_section"), dict)
            and type(group.get("capacity_needed")) is int and group["capacity_needed"] > 0
            and type(group.get("shared_faculty_id")) is int and group["shared_faculty_id"] > 0
        ]
        has_legacy_combined_groups = any(
            isinstance(group, dict) and group.get("policy_exact_binding") is not True
            for group in (target_comb or [])
        )
        clash_context = {
            "verified_solver_combined_groups": verified_solver_combined_groups,
            "time_slots": time_slots,
            "allow_dynamic_calendar": bool(kwargs.get("allow_dynamic_calendar", getattr(cfg, "allow_dynamic_calendar", False))),
            "sections": sections,
            "section_profiles": kwargs.get("section_profiles"),
            "subject_profiles": kwargs.get("subject_profiles"),
            "section_batches": kwargs.get("section_batches"),
        }
        if not verified_solver_combined_groups and has_legacy_combined_groups:
            clash_context["historical_cohort_inference"] = True
        if all_entries:
            try:
                from backend.solver.conflict_checker import ConflictChecker
                checker = ConflictChecker(
                    time_slots=time_slots,
                    allow_dynamic_calendar=bool(kwargs.get("allow_dynamic_calendar", getattr(cfg, "allow_dynamic_calendar", False))),
                )
                clash_rep = checker.detect(all_entries, context=clash_context)
                clashes_before_repair = int(clash_rep.faculty_clashes + clash_rep.physical_room_clashes)
                clashes_after_repair = clashes_before_repair
                if clash_rep.faculty_clashes > 0 or clash_rep.physical_room_clashes > 0:
                    logger.warning(
                        "[Hierarchical Solver] Post-Solve Clash Gate detected %d faculty clashes and %d room clashes. Triggering targeted conflict repair.",
                        clash_rep.faculty_clashes, clash_rep.physical_room_clashes
                    )
                    repaired_entries = cls._repair_hierarchical_clashes(
                        entries=all_entries,
                        rooms=rooms,
                        time_slots=time_slots,
                        clash_report=clash_rep,
                        context=clash_context,
                    )
                    repaired_rep = checker.detect(repaired_entries, context=clash_context)
                    repaired_total = int(repaired_rep.faculty_clashes + repaired_rep.physical_room_clashes)
                    if repaired_total <= clashes_before_repair:
                        all_entries = repaired_entries
                        clash_rep = repaired_rep
                        clashes_after_repair = repaired_total
                    else:
                        logger.warning(
                            "[Hierarchical Solver] Post-Repair Verification regressed (%d -> %d clashes); reverting to pre-repair schedule.",
                            clashes_before_repair, repaired_total,
                        )
                        clashes_after_repair = clashes_before_repair
                    logger.info(
                        "[Hierarchical Solver] Post-Repair Verification: %d faculty clashes, %d physical room clashes.",
                        clash_rep.faculty_clashes, clash_rep.physical_room_clashes
                    )
            except Exception as ex_gate:
                logger.warning("[Hierarchical Solver] Clash gate exception: %s", ex_gate)

        # Phase 6: Canonical Curriculum-Demand Ledger Reconciliation & Completeness Gate
        demand_report = None
        unscheduled_demand = 0
        completion_rate = 100.0
        try:
            from backend.solver.demand_ledger import CurriculumDemandLedger
            inst_id = getattr(cfg, "institution_id", 1) or 1
            is_provisional = bool(getattr(cfg, "provisional_class_coverage", False))
            inject_inst = _should_inject_institutional_slots(
                cfg,
                len(sections),
                allow_dynamic_calendar=bool(kwargs.get("allow_dynamic_calendar", getattr(cfg, "allow_dynamic_calendar", False))),
            ) and not is_provisional
            ledger = CurriculumDemandLedger.build_from_section_subjects(
                sections=sections,
                section_subjects=section_subjects,
                institution_id=inst_id,
                inject_institutional_slots=inject_inst,
                apply_academic_normalizations=not is_provisional,
            )
            demand_report = ledger.reconcile_solution(all_entries)
            unscheduled_demand = demand_report.total_unscheduled_periods
            completion_rate = demand_report.overall_completion_rate
            logger.info(
                "[Hierarchical Solver Demand Ledger] Reconciled: %d/%d periods assigned (%.1f%% completion, %d unscheduled)",
                demand_report.total_assigned_periods,
                demand_report.total_normalized_demand,
                completion_rate,
                unscheduled_demand,
            )
        except Exception as ex_ledger:
            logger.warning("[Hierarchical Solver] Demand Ledger reconciliation warning: %s", ex_ledger)

        actual_hard_clashes = clash_rep.total_hard_violations if clash_rep else 0
        demand_integrity_violations = 0
        if demand_report:
            demand_integrity_violations = (
                demand_report.total_excess_periods
                + demand_report.total_unmapped_periods
                + demand_report.total_duplicate_periods
            )
        # A retried stage can be locally partial while the final merged ledger
        # reconciles every component. Keep attempts in the audit trail.
        if (cfg.solver_mode == "two_stage" and failed_stages_count and all_entries
                and _recovered_stage_coverage(demand_report, clash_rep, inherited_faculty_consecutive_conflicts)
                and not unscheduled_demand and not demand_integrity_violations):
            failed_stages_count = 0
        total_hard_violations = (
            actual_hard_clashes + unscheduled_demand + demand_integrity_violations
            + failed_stages_count + len(inherited_faculty_consecutive_conflicts)
        )

        all_stages_optimal = bool(stage_audit_manifest) and all(
            item.get("status") == "OPTIMAL" for item in stage_audit_manifest
        )
        if not all_entries:
            # A sequence of greedy stage failures is not a proof that the
            # complete timetable model is infeasible. In particular, UNKNOWN
            # can mean the run budget expired before CP-SAT found a candidate.
            # Only a single-stage solve represents the full input as one model
            # and can safely surface its proven INFEASIBLE status here.
            full_model_proven_infeasible = (
                len(cohort_stages) == 1
                and len(stage_audit_manifest) == 1
                and (
                    stage_audit_manifest[0].get("status") == "INFEASIBLE"
                    or stage_audit_manifest[0].get("preflight_proof_code") == "HC09_OVER_DEMAND"
                )
            )
            if full_model_proven_infeasible:
                final_status = "INFEASIBLE"
            elif not sections:
                final_status = "EMPTY"
            elif any(stage.get("preflight_proof_code") == "MISSING_SUBJECTS" for stage in stage_audit_manifest):
                final_status = "INVALID_INPUT"
            else:
                final_status = "UNKNOWN"
            optimality_scope = "NONE"
        elif (unscheduled_demand > 0 or demand_integrity_violations > 0
              or not demand_report or not demand_report.is_complete or failed_stages_count > 0):
            # FIX: A solution with missing curriculum contact periods is PARTIAL, never complete/feasible.
            final_status = "PARTIAL"
            optimality_scope = "PARTIAL"
        elif actual_hard_clashes > 0 or inherited_faculty_consecutive_conflicts:
            final_status = "PARTIAL"
            optimality_scope = "PARTIAL"
        elif len(cohort_stages) == 1 and all_stages_optimal:
            # Single-stage solve covers the entire model, so mathematical optimality is global.
            final_status = "OPTIMAL"
            optimality_scope = "GLOBAL_OPTIMAL"
        else:
            # Multi-stage decomposition cannot prove global optimality across coupled stages.
            final_status = "FEASIBLE"
            optimality_scope = "STAGE_WISE_OPTIMAL" if all_stages_optimal else "STAGE_WISE_FEASIBLE"

        if cfg.solver_mode == "two_stage":
            optimality_scope = "NONE"
            if final_status == "OPTIMAL":
                final_status = "FEASIBLE"

        # Compute real global soft penalties
        penalty_status = "MEASURED"
        soft_penalties = 0
        try:
            dict_slots = all_entries
            sc02 = ConstraintRules.audit_faculty_daily_hours_cap(dict_slots) if hasattr(ConstraintRules, "audit_faculty_daily_hours_cap") else {}
            sc04 = ConstraintRules.audit_subject_daily_limit_989(dict_slots) if hasattr(ConstraintRules, "audit_subject_daily_limit_989") else {}
            sc07 = ConstraintRules.audit_block_transit(dict_slots) if hasattr(ConstraintRules, "audit_block_transit") else {}
            sc11 = ConstraintRules.audit_schedule_compactness(dict_slots) if hasattr(ConstraintRules, "audit_schedule_compactness") else {}
            soft_penalties = (
                sc02.get("violations_count", 0) * 10
                + sc04.get("multi_lecture_violations_count", 0) * 5
                + sc07.get("student_midday_crossings", 0) * 5
                + sc11.get("idle_gaps_count", 0) * 5
            )
        except Exception as ex_soft:
            penalty_status = "NOT_EVALUATED"
            logger.warning("[Hierarchical Solver] Soft penalty calculation warning: %s", ex_soft)

        fitness_score = max(0, 1000 - (total_hard_violations * 100) - min(300, soft_penalties))

        successful_stages = len(cohort_stages) - failed_stages_count
        logger.info(
            "[Hierarchical Solver] Finished: status=%s, stages=%d/%d succeeded, unscheduled_stages=%d, unscheduled_demand=%d, entries=%d, runtime=%.2fs",
            final_status, successful_stages, len(cohort_stages), failed_stages_count, unscheduled_demand, len(all_entries), round(total_runtime, 2)
        )

        manifest_lines = [
            "\n" + "=" * 80,
            "                   HIERARCHICAL SOLVER AUDIT MANIFEST",
            "=" * 80,
            f"{'Stage':<8}{'Section(s)':<25}{'Status':<14}{'Entries':<10}{'Runtime':<10}",
            "-" * 80,
        ]
        for item in stage_audit_manifest:
            sec_str = ", ".join(item["sections"])[:24]
            manifest_lines.append(
                f"{item['stage']:<8}{sec_str:<25}{item['status']:<14}{item['entries']:<10}{item['runtime_seconds']:<10.2f}s"
            )
        manifest_lines.append("=" * 80)
        manifest_lines.append(
            f"TOTAL: {len(stage_audit_manifest)} stages, {len(all_entries)} entries, {failed_stages_count} failed stages, "
            f"{unscheduled_demand} unscheduled periods, {total_runtime:.2f}s solver runtime"
        )
        manifest_lines.append("=" * 80 + "\n")
        logger.info("\n".join(manifest_lines))

        run_elapsed_seconds = max(0.0, time.monotonic() - start_monotonic)
        solver_diagnostics = aggregate_stage_solver_diagnostics(
            application_status=final_status,
            execution_mode="hierarchical_cp_sat",
            run_elapsed_seconds=run_elapsed_seconds,
            stage_records=stage_audit_manifest,
            demand_report=demand_report,
            configured_timeout_seconds=total_time,
        )
        solver_diagnostics.update(optimality_scope=optimality_scope, soft_penalty_status=penalty_status)
        if hierarchical_input_snapshot is not None:
            reproducibility = solver_diagnostics.setdefault("reproducibility", {})
            reproducibility["hierarchical_input_snapshot"] = hierarchical_input_snapshot

        try:
            from app.observability.solver_trace_hooks import record_hierarchical_summary

            record_hierarchical_summary(
                stages_manifest=stage_audit_manifest,
                final_status=final_status,
                entries_count=len(all_entries),
                failed_stages_count=failed_stages_count,
                repaired_clashes_before=clashes_before_repair,
                repaired_clashes_after=clashes_after_repair,
                total_runtime=total_runtime,
            )
        except Exception:
            pass

        return {
            "status": final_status,
            "optimality_scope": optimality_scope,
            "all_stages_optimal": all_stages_optimal,
            "entries": all_entries,
            "schedule": all_entries,
            "entries_count": len(all_entries),
            "runtime_seconds": round(total_runtime, 2),
            "generation": 1000,
            "hard_violations": total_hard_violations,
            "soft_violations": soft_penalties,
            "soft_penalty_status": penalty_status,
            **({"soft_penalty": soft_penalties} if penalty_status == "MEASURED" else {}),
            "fitness_score": fitness_score,
            "decomposition_stages": len(cohort_stages),
            "failed_stages": failed_stages_count,
            "inherited_faculty_consecutive_conflicts": inherited_faculty_consecutive_conflicts,
            "unscheduled_demand": unscheduled_demand,
            "completion_rate": completion_rate,
            "is_complete": (bool(demand_report and demand_report.is_complete)
                            and total_hard_violations == 0 and failed_stages_count == 0),
            "demand_report": demand_report.to_dict() if demand_report else None,
            "candidate_assignment_periods": demand_report.total_candidate_assignment_periods if demand_report else len(all_entries),
            "valid_demand_covered_periods": demand_report.total_valid_covered_periods if demand_report else 0,
            "excess_assignment_periods": demand_report.total_excess_periods if demand_report else 0,
            "unmapped_assignment_periods": demand_report.total_unmapped_periods if demand_report else 0,
            "duplicate_assignment_periods": demand_report.total_duplicate_periods if demand_report else 0,
            "manifest": stage_audit_manifest,
            # Exact bindings proven at the solver boundary are propagated to
            # the independent checker; arbitrary shared-looking rows remain
            # ordinary faculty/room conflicts.
            "verified_solver_combined_groups": verified_solver_combined_groups,
            "solver_diagnostics": solver_diagnostics,
            "solver_engine": "Hierarchical Domain Decomposer (Intra-Year Branch Stages)",
        }

    @classmethod
    def _repair_hierarchical_clashes(
        cls,
        entries: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        clash_report: Any,
        context: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Targeted conflict repair gate to guarantee ZERO faculty and physical room clashes.
        Identifies colliding entries from ConflictChecker and shifts colliding single-period
        theory/tutorial sessions into clash-free slots with compatible open venues.
        """
        try:
            from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key
        except ImportError:
            from solver.conflict_checker import ConflictChecker, faculty_identity_key

        checker = ConflictChecker(
            time_slots=time_slots,
            allow_dynamic_calendar=bool((context or {}).get("allow_dynamic_calendar", False)),
        )
        dynamic_calendar = bool((context or {}).get("allow_dynamic_calendar", False))
        try:
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
        except ImportError:
            from solver.dynamic_constraint_compiler import TimeGridTopology
        slots_by_shift: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for slot in time_slots:
            slots_by_shift[str(slot.get("shift_id") or "REGULAR").strip().upper()].append(slot)
        topology_by_shift = {
            shift: TimeGridTopology.from_time_slots(shift_slots)
            for shift, shift_slots in slots_by_shift.items()
        }
        section_shift_by_identity: Dict[str, str] = {}
        section_identity_by_name: Dict[str, Set[str]] = defaultdict(set)
        section_year_by_id: Dict[str, int] = {}
        section_profiles = (context or {}).get("section_profiles") or {}

        def stable_section_id_key(value: Any, *, allow_numeric_string: bool = False) -> Optional[str]:
            if isinstance(value, bool) or value is None:
                return None
            if isinstance(value, int):
                return f"ID:{value}" if value > 0 else None
            if allow_numeric_string and isinstance(value, str) and value.strip().isdigit():
                parsed = int(value.strip())
                return f"ID:{parsed}" if parsed > 0 else None
            return None

        def legacy_section_name_key(value: Any) -> Optional[str]:
            normalized = str(value or "").strip().upper()
            return f"NAME:{normalized}" if normalized else None

        def entry_section_identity(entry: Dict[str, Any]) -> Optional[str]:
            section_key = stable_section_id_key(entry.get("section_record_id"), allow_numeric_string=True)
            if section_key:
                return section_key
            raw_section_id = entry.get("section_id")
            section_key = stable_section_id_key(raw_section_id)
            if section_key:
                return section_key
            return legacy_section_name_key(entry.get("section") or entry.get("section_name") or raw_section_id)

        def clash_section_identity(detail: Any, side: str) -> Optional[str]:
            section_key = stable_section_id_key(
                getattr(detail, f"section_{side}_id", None),
                allow_numeric_string=True,
            )
            if section_key:
                return section_key
            return legacy_section_name_key(getattr(detail, f"section_{side}", None))

        for section in (context or {}).get("sections", []):
            if not isinstance(section, dict):
                continue
            profile = None
            for profile_key in (section.get("id"), str(section.get("id") or ""), section.get("section_record_id")):
                if profile_key in section_profiles:
                    profile = section_profiles[profile_key]
                    break
            raw_shift = (
                section.get("shift_code")
                or section.get("shift_id")
                or (profile or {}).get("shift_code")
            )
            shift = str(raw_shift or "").strip().upper()
            record_identity = stable_section_id_key(
                section.get("section_record_id"),
                allow_numeric_string=True,
            )
            solver_identity = stable_section_id_key(section.get("id"))
            identity = (
                record_identity
                or solver_identity
                or legacy_section_name_key(section.get("name") or section.get("id") or section.get("code"))
            )
            if identity and shift:
                section_shift_by_identity[identity] = shift
                refs = [section.get("name"), section.get("code")]
                if record_identity is None and solver_identity is None:
                    refs.append(section.get("id"))
                for ref in refs:
                    name_key = legacy_section_name_key(ref)
                    if name_key:
                        section_identity_by_name[name_key].add(identity)
                raw_year = section.get("year_level")
                try:
                    section_year = int(raw_year)
                except (TypeError, ValueError):
                    section_year = 0
                if identity.startswith("ID:") and section_year > 0:
                    section_year_by_id[identity] = section_year

        section_shift_by_name = {
            name_key: section_shift_by_identity.get(next(iter(identities)), "")
            for name_key, identities in section_identity_by_name.items()
            if len(identities) == 1
        }

        def _repair_topology(section_record_id: Any, section_id: Any, section_name: Any) -> Optional[Any]:
            identity = (
                stable_section_id_key(section_record_id, allow_numeric_string=True)
                or stable_section_id_key(section_id)
            )
            shift = section_shift_by_identity.get(identity) if identity else None
            if not shift:
                name_key = legacy_section_name_key(section_name or section_id or section_record_id)
                shift = section_shift_by_name.get(name_key) if name_key else None
            if shift:
                return topology_by_shift.get(shift)
            if len(topology_by_shift) == 1:
                return next(iter(topology_by_shift.values()))
            return None

        classroom_pool = [
            str(r.get("code") or r.get("id")).strip().upper()
            for r in rooms
            if str(r.get("room_type", "classroom")).lower() in ("classroom", "theory")
            and str(r.get("code") or r.get("id")).strip().upper() not in ("VIRTUAL", "VIRTUAL_LIBRARY", "--")
        ]
        if not classroom_pool:
            classroom_pool = [
                str(r.get("code") or r.get("id")).strip().upper()
                for r in rooms
                if str(r.get("code") or r.get("id")).strip().upper() not in ("VIRTUAL", "VIRTUAL_LIBRARY", "--")
            ]

        # Max 60 repair iterations
        repair_ctx = dict(context or {})
        if "historical_cohort_inference" not in repair_ctx and repair_ctx.get("verified_solver_combined_groups"):
            has_legacy = any(
                isinstance(g, dict) and g.get("policy_exact_binding") is not True
                for g in repair_ctx["verified_solver_combined_groups"]
            )
            if has_legacy:
                repair_ctx["historical_cohort_inference"] = True
        unrepairable_keys: Set[Tuple[str, str, int, str, str]] = set()
        for iteration in range(60):
            rep = checker.detect(entries, context=repair_ctx)
            if rep.faculty_clashes == 0 and rep.physical_room_clashes == 0:
                logger.info("[Clash Gate] 0 clashes reached after %d repair iterations.", iteration)
                break

            active_clashes = [
                d for d in rep.details
                if d.is_violation and d.clash_type in ("FACULTY", "ROOM")
                and (
                    d.clash_type,
                    d.day,
                    int(d.period),
                    clash_section_identity(d, "a") or "",
                    clash_section_identity(d, "b") or "",
                ) not in unrepairable_keys
            ]
            if not active_clashes:
                break

            target_clash = active_clashes[0]
            c_day = target_clash.day
            c_p = int(target_clash.period)
            sec_a = target_clash.section_a
            sec_b = target_clash.section_b
            sec_a_identity = clash_section_identity(target_clash, "a") or ""
            sec_b_identity = clash_section_identity(target_clash, "b") or ""
            clash_sig = (target_clash.clash_type, c_day, c_p, sec_a_identity, sec_b_identity)

            # Collect candidate entries to move: prefer non-lab entries first, then labs of sec_b, then sec_a
            candidate_pairs: List[Tuple[int, Dict[str, Any], Optional[int], Optional[Dict[str, Any]]]] = []
            for target_sec_identity in (sec_b_identity, sec_a_identity):
                for is_lab_pass in (False, True):
                    for idx, e in enumerate(entries):
                        e_sec_identity = entry_section_identity(e)
                        e_day = cls._canon_day(e.get("day") or "")
                        e_p = int(e.get("period") or 1)
                        e_type = str(e.get("entry_type") or e.get("type") or e.get("subject_type") or "L").upper()
                        e_span = int(e.get("span_periods") or e.get("spanPeriods") or 1)
                        e_is_lab = (e_type in ("P", "LAB", "IDP") or e_span >= 2)
                        if e_day == c_day and e_p == c_p and e_sec_identity == target_sec_identity and e_is_lab == is_lab_pass:
                            partner_idx = None
                            partner_entry = None
                            if e_is_lab:
                                e_sub = str(e.get("subject_code") or e.get("subject") or "").strip().upper()
                                e_rm = ConstraintRules.canonical_room_code(str(e.get("room") or e.get("room_code") or ""))
                                for p_idx, pe in enumerate(entries):
                                    if p_idx == idx:
                                        continue
                                    pe_sec_identity = entry_section_identity(pe)
                                    pe_day = cls._canon_day(pe.get("day") or "")
                                    pe_p = int(pe.get("period") or 1)
                                    pe_sub = str(pe.get("subject_code") or pe.get("subject") or "").strip().upper()
                                    pe_rm = ConstraintRules.canonical_room_code(str(pe.get("room") or pe.get("room_code") or ""))
                                    if pe_sec_identity == e_sec_identity and pe_day == e_day and pe_sub == e_sub and abs(pe_p - e_p) == 1 and pe_rm == e_rm:
                                        partner_idx = p_idx
                                        partner_entry = pe
                                        break
                            candidate_pairs.append((idx, e, partner_idx, partner_entry))

            if not candidate_pairs:
                logger.warning("[Clash Gate] Could not locate entry for clash: %s", target_clash)
                unrepairable_keys.add(clash_sig)
                continue

            moved_any = False
            for candidate_idx, candidate_entry, partner_idx, partner_entry in candidate_pairs:
                move_sec_identity = entry_section_identity(candidate_entry)
                move_sec_name = str(
                    candidate_entry.get("section")
                    or candidate_entry.get("section_name")
                    or candidate_entry.get("section_id")
                    or ""
                ).strip()
                move_sub = str(candidate_entry.get("subject_code") or candidate_entry.get("subject") or "").strip().upper()
                move_type = str(candidate_entry.get("entry_type") or candidate_entry.get("type") or candidate_entry.get("subject_type") or "L").strip().upper()
                move_strength = cls._recorded_positive_capacity(
                    candidate_entry.get("student_count")
                    if candidate_entry.get("student_count") is not None else candidate_entry.get("strength")
                )
                if move_strength is None:
                    continue
                is_block_move = partner_idx is not None and partner_entry is not None
                move_span = (
                    2 if is_block_move else
                    max(1, int(candidate_entry.get("span_periods") or candidate_entry.get("spanPeriods") or 1))
                )
                candidate_is_lab = (
                    str(candidate_entry.get("entry_type") or candidate_entry.get("type") or candidate_entry.get("subject_type") or "L").upper()
                    in ("P", "LAB", "IDP")
                    or int(candidate_entry.get("span_periods") or candidate_entry.get("spanPeriods") or 1) >= 2
                )
                if dynamic_calendar and candidate_is_lab and not is_block_move:
                    # A dynamic lab must move as one validated calendar span;
                    # never relocate one emitted period out of its block.
                    continue

                fac_vals = []
                for fk in ("faculty", "faculty_name", "facultyName"):
                    fv = candidate_entry.get(fk)
                    if fv:
                        if isinstance(fv, list):
                            fac_vals.extend(str(x) for x in fv if x)
                        else:
                            fac_vals.append(str(fv))
                for fk in ("facultyNames", "co_faculty"):
                    fv = candidate_entry.get(fk)
                    if isinstance(fv, list):
                        fac_vals.extend(str(x) for x in fv if x)
                fac_ids = {faculty_identity_key(f) for f in fac_vals if faculty_identity_key(f)}

                sec_busy = set()
                fac_busy = set()
                room_busy = defaultdict(set)
                sec_day_counts = defaultdict(int)
                skip_indices = {candidate_idx}
                if partner_idx is not None:
                    skip_indices.add(partner_idx)

                # Precompute emitted per-period coordinates per (section, day, subject, room)
                # so multi-row lab blocks (e.g. P9 and P10 each tagged span_periods=2)
                # do not bleed occupancy into P11.
                emitted_coords_by_entry_group: Dict[Tuple[str, str, str, str], Set[int]] = defaultdict(set)
                for i, e in enumerate(entries):
                    if i in skip_indices:
                        continue
                    ed_g = cls._canon_day(e.get("day") or "")
                    ep_g = int(e.get("period") or 1)
                    esec_g = entry_section_identity(e) or ""
                    esub_g = str(e.get("subject_code") or e.get("subject") or "").strip().upper()
                    eroom_g = ConstraintRules.canonical_room_code(str(e.get("room") or e.get("room_id") or e.get("room_code") or "")) or ""
                    emitted_coords_by_entry_group[(esec_g, ed_g, esub_g, eroom_g)].add(ep_g)

                for i, e in enumerate(entries):
                    if i in skip_indices:
                        continue
                    ed = cls._canon_day(e.get("day") or "")
                    ep = int(e.get("period") or 1)
                    e_span = max(1, int(e.get("span_periods") or e.get("spanPeriods") or 1))
                    esec = entry_section_identity(e)
                    esub = str(e.get("subject_code") or e.get("subject") or "").strip().upper()
                    eroom = str(e.get("room") or e.get("room_id") or e.get("room_code") or "").strip().upper()
                    eroom_canon = ConstraintRules.canonical_room_code(eroom) or eroom
                    group_periods = emitted_coords_by_entry_group.get((esec or "", ed, esub, eroom_canon or ""), set())
                    if e_span > 1 and ((ep + 1) in group_periods or (ep - 1) in group_periods):
                        occupied_periods = range(ep, ep + 1)
                    else:
                        occupied_periods = range(ep, ep + e_span)

                    if esec:
                        sec_busy.update((esec, ed, occupied_period) for occupied_period in occupied_periods)
                        sec_day_counts[(esec, ed)] += 1
                    if eroom_canon and eroom_canon not in ConstraintRules.IGNORED_ROOM_CODES and "VIRTUAL" not in eroom_canon:
                        for occupied_period in occupied_periods:
                            room_busy[(ed, occupied_period)].add(eroom)
                            room_busy[(ed, occupied_period)].add(eroom_canon)
                            room_busy[(ed, occupied_period)].add(ConstraintRules.normalize_string(eroom))

                    efacs = []
                    for fk in ("faculty", "faculty_name", "facultyName"):
                        fv = e.get(fk)
                        if fv:
                            if isinstance(fv, list):
                                efacs.extend(str(x) for x in fv if x)
                            else:
                                efacs.append(str(fv))
                    for fk in ("facultyNames", "co_faculty"):
                        fv = e.get(fk)
                        if isinstance(fv, list):
                            efacs.extend(str(x) for x in fv if x)
                    for ef in efacs:
                        ef_id = faculty_identity_key(ef)
                        if ef_id:
                            fac_busy.update((ef_id, ed, occupied_period) for occupied_period in occupied_periods)

                section_topology = _repair_topology(
                    candidate_entry.get("section_record_id"),
                    candidate_entry.get("section_id"),
                    move_sec_name,
                )
                active_topology = section_topology if dynamic_calendar else None
                days_pool = (
                    list(active_topology.operating_days)
                    if active_topology is not None
                    else ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
                )
                parsed_move_yr = (
                    section_year_by_id.get(move_sec_identity or "")
                    or cls._parse_section_year(None, move_sec_name)
                )
                day_cap = 6 if parsed_move_yr == 2 else (8 if parsed_move_yr == 3 else 7)
                slot_id_by_coord = {
                    (cls._canon_day(ts.get("day") or ""), int(ts.get("period") or 0)): ts.get("id")
                    for ts in (active_topology.usable_teaching_slots if active_topology else time_slots)
                    if ts.get("day") and ts.get("period")
                }

                compatible_rooms = []
                for rm in rooms:
                    rc = ConstraintRules.canonical_room_code(str(rm.get("code") or rm.get("id") or ""))
                    if not rc or rc in ConstraintRules.IGNORED_ROOM_CODES or "VIRTUAL" in rc:
                        continue
                    if not ConstraintRules.is_room_available(rc):
                        continue
                    room_capacity = cls._recorded_positive_capacity(rm.get("capacity"))
                    if room_capacity is None or room_capacity < move_strength:
                        continue
                    rtype = str(rm.get("room_type") or "classroom").lower()
                    if not ConstraintRules.is_room_compatible(move_type, rtype, rc, move_sub):
                        continue
                    compatible_rooms.append((rc, rm))

                found_slot = False
                for d in days_pool:
                    if not dynamic_calendar and sec_day_counts.get((move_sec_identity, d), 0) + (1 if is_block_move else 0) >= day_cap:
                        continue
                    if dynamic_calendar:
                        if active_topology is None:
                            continue
                        if is_block_move:
                            span = 2
                            starts = active_topology.valid_lab_starts_by_day(span=span).get(d, [])
                            period_groups = [tuple(start + offset for offset in range(span)) for start in starts]
                        else:
                            period_groups = [(period,) for period in sorted(active_topology.usable_periods_by_day.get(d, set()))]
                    elif is_block_move:
                        period_groups = [(3, 4), (6, 7), (1, 2), (4, 5)]
                    else:
                        period_groups = [(p,) for p in (3, 4, 6, 7, 1, 2, 5)]
                    for p_tup in period_groups:
                        invalid_coord = False
                        candidate_start = p_tup[0]
                        occupied_move_periods = tuple(range(candidate_start, candidate_start + move_span))
                        for p in occupied_move_periods:
                            if not dynamic_calendar and (d, p) not in slot_id_by_coord:
                                invalid_coord = True
                                break
                            if not dynamic_calendar and d == "WED" and p == 5 and not cls.is_counselling_subject(move_sub, move_type) and not cls.is_library_subject(move_sub, move_type):
                                invalid_coord = True
                                break
                            if not dynamic_calendar and d == "SAT" and p in (7, 8):
                                invalid_coord = True
                                break
                            if not dynamic_calendar and parsed_move_yr == 4 and p in (1, 2) and not cls.is_sl_subject(move_sub, move_type):
                                invalid_coord = True
                                break
                            if (move_sec_identity, d, p) in sec_busy:
                                invalid_coord = True
                                break
                            if any((fid, d, p) in fac_busy for fid in fac_ids):
                                invalid_coord = True
                                break
                        if invalid_coord:
                            continue
                        if (
                            move_span > 1
                            and section_topology is not None
                            and not section_topology.is_valid_span(d, candidate_start, span=move_span)
                        ):
                            continue

                        free_room_pair = next(
                            (
                                (rc, rm) for rc, rm in compatible_rooms
                                if all(
                                    rc not in room_busy[(d, p)] and ConstraintRules.normalize_string(rc) not in room_busy[(d, p)]
                                    for p in occupied_move_periods
                                )
                            ),
                            None,
                        )
                        if not free_room_pair:
                            continue

                        best_room, best_rm_meta = free_room_pair
                        p_label = f"P{p_tup[0]}" if len(p_tup) == 1 else f"P{p_tup[0]}-P{p_tup[-1]}"
                        logger.info(
                            "[Clash Gate Repair] Shifted %s [%s] from %s P%s -> %s %s (Room %s)",
                            move_sec_identity, move_sub, c_day, c_p, d, p_label, best_room
                        )
                        targets_to_update = (
                            [candidate_entry, partner_entry]
                            if (is_block_move and len(p_tup) == 2 and partner_entry is not None)
                            else [candidate_entry]
                        )
                        updated_periods = p_tup if len(targets_to_update) == len(p_tup) else (candidate_start,)
                        for target_e, new_p in zip(targets_to_update, updated_periods):
                            target_e["day"] = d
                            target_e["period"] = new_p
                            target_e["room"] = best_room
                            target_e["room_code"] = best_room
                            target_e["roomCode"] = best_room
                            if best_rm_meta.get("id") is not None:
                                target_e["room_id"] = best_rm_meta["id"]
                            if best_rm_meta.get("capacity") is not None:
                                target_e["room_capacity"] = best_rm_meta["capacity"]
                            if best_rm_meta.get("room_type") is not None:
                                target_e["room_type"] = best_rm_meta["room_type"]
                            target_e["time_slot_id"] = slot_id_by_coord.get((d, new_p), f"{d}_{new_p}")
                        found_slot = True
                        break
                    if found_slot:
                        moved_any = True
                        break
                if moved_any:
                    break

            if not moved_any:
                logger.warning(
                    "[Clash Gate Repair] Could not find an open slot for %s/%s at %s P%s; continuing remaining clashes.",
                    sec_a, sec_b, c_day, c_p
                )
                unrepairable_keys.add(clash_sig)
                continue

        return entries

    @staticmethod
    def extract_iis_assumptions(
        constraints_builder: Any,
        timeout_seconds: float = 5.0,
    ) -> Dict[str, Any]:
        """
        Solver-Native Irreducible Infeasible Subset (IIS) extractor using OR-Tools
        CP-SAT assumption literals (`OnlyEnforceIf` + `AddAssumptions` +
        `SufficientAssumptionsForInfeasibility`).

        ``constraints_builder(model, add_assumed_constraint)`` registers constraints
        via ``add_assumed_constraint(name, ct)``; if the model is INFEASIBLE, returns
        the minimal core assumption names causing infeasibility.
        """
        model = cp_model.CpModel()
        assumptions: List[Any] = []

        def _add_assumed(name: str, ct: Any) -> Any:
            lit = model.new_bool_var(f"iis_{name}")
            ct.only_enforce_if(lit)
            assumptions.append(lit)
            return lit

        constraints_builder(model, _add_assumed)
        if assumptions:
            model.add_assumptions(assumptions)

        solver = cp_model.CpSolver()
        # OR-Tools requires single-worker search when extracting sufficient assumptions
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = max(0.5, float(timeout_seconds))
        status = solver.solve(model)

        if status == cp_model.INFEASIBLE:
            core_indices = solver.sufficient_assumptions_for_infeasibility()
            core_names = [
                model.get_bool_var_from_proto_index(idx).Name().removeprefix("iis_")
                for idx in core_indices
            ]
            return {"status": "INFEASIBLE", "iis_core": core_names}

        return {"status": solver.status_name(status), "iis_core": []}


# Module-level aliases
CSATSolver = CPSATSolver
