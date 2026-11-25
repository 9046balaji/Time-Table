"""Fail-closed bounded CP-SAT repair for timetable entries.

This solver creates a candidate only from an explicitly supplied institution
calendar. It does not claim an accepted repair unless the caller also supplies
an exact curriculum-demand map and an acceptance context that lets the
independent conflict matrix evaluate every hard rule.
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from ortools.sat.python import cp_model

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker, faculty_identity_key


class LearnedLNSRepairSolver:
    """Bounded displacement repair with independent, fail-closed acceptance."""

    DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    WEIGHT_DAY_SHIFT = 50
    WEIGHT_PERIOD_DELTA = 10
    WEIGHT_ROOM_CHANGE = 15
    PRACTICAL_TYPES = {"P", "LAB", "PRACTICAL"}
    _DAY_ALIASES = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT",
    }

    @classmethod
    def _day(cls, value: Any) -> str:
        raw = str(value or "").strip().upper()
        return cls._DAY_ALIASES.get(raw, raw[:3])

    @classmethod
    def _calendar(cls, time_slots: Any) -> tuple[dict[tuple[str, int], dict[str, Any]], str | None]:
        if not isinstance(time_slots, list) or not time_slots:
            return {}, "An explicit tenant time-slot calendar is required for local repair"
        available: dict[tuple[str, int], dict[str, Any]] = {}
        seen: set[tuple[str, int]] = set()
        for index, slot in enumerate(time_slots):
            if not isinstance(slot, dict):
                return {}, f"Calendar row {index} is not a mapping"
            day = cls._day(slot.get("day"))
            raw_period = slot.get("period")
            if type(raw_period) is not int:
                return {}, f"Calendar row {index} has no integer period"
            period = raw_period
            if day not in cls.DAYS or period < 1 or period > 8:
                return {}, f"Calendar row {index} has an unsupported day/period coordinate"
            coordinate = (day, period)
            if coordinate in seen:
                return {}, f"Calendar contains duplicate coordinate {day} P{period}"
            seen.add(coordinate)
            label = str(slot.get("slot_label") or slot.get("label") or slot.get("name") or "")
            blocked = (
                slot.get("is_blocked") is True
                or slot.get("blocked") is True
                or slot.get("is_available") is False
                or str(slot.get("status", "")).strip().upper() in {"BLOCKED", "UNAVAILABLE"}
                or ConstraintRules.is_break_slot(period, label)
            )
            if not blocked:
                available[coordinate] = dict(slot)
        if not available:
            return {}, "Tenant calendar has no available teaching periods"
        return available, None

    @classmethod
    def _span(cls, entry: Mapping[str, Any]) -> int | None:
        raw_value = entry.get("span_periods", entry.get("duration_periods"))
        practical = str(entry.get("type") or entry.get("subject_type") or entry.get("subjectType") or "L").upper() in cls.PRACTICAL_TYPES
        if raw_value is None and practical:
            return None
        value = 1 if raw_value is None else raw_value
        if type(value) is not int or value < 1 or value > 8:
            return None
        if practical and value > 2:
            return None
        return value

    @classmethod
    def _section_key(cls, entry: Mapping[str, Any]) -> str:
        value = entry.get("section_id", entry.get("section") or entry.get("sectionName"))
        return str(value or "").strip()

    @classmethod
    def _faculty_keys(cls, entry: Mapping[str, Any]) -> set[str]:
        values: list[Any] = []
        for key in ("faculty_id", "facultyId", "faculty", "faculty_name", "facultyName"):
            value = entry.get(key)
            if value not in (None, ""):
                values.append(value)
        for key in ("faculty_ids", "facultyIds", "facultyNames"):
            extra = entry.get(key, [])
            if isinstance(extra, (list, tuple, set)):
                values.extend(value for value in extra if value not in (None, ""))
        normalized = {faculty_identity_key(value) for value in values}
        return {key for key in normalized if key}

    @classmethod
    def _entry_room(cls, entry: Mapping[str, Any]) -> str:
        return ConstraintRules.canonical_room_code(str(entry.get("room") or entry.get("roomCode") or entry.get("room_code") or ""))

    @classmethod
    def _demand_key(cls, entry: Mapping[str, Any]) -> tuple[str, str, str] | None:
        section = cls._section_key(entry)
        subject = str(entry.get("subject_id", entry.get("subject_code") or entry.get("subjectCode") or entry.get("subject") or "")).strip()
        component = str(entry.get("component_type") or entry.get("component") or entry.get("subject_type") or entry.get("subjectType") or entry.get("type") or "").strip().upper()
        if not section or not subject or not component:
            return None
        return section.casefold(), subject.casefold(), component

    @classmethod
    def _actual_demand(cls, entries: list[dict[str, Any]]) -> Counter:
        demand: Counter = Counter()
        for entry in entries:
            key = cls._demand_key(entry)
            span = cls._span(entry)
            if key is None or span is None:
                return Counter()
            demand[key] += span
        return demand

    @classmethod
    def _expected_demand(cls, required_demand: Any) -> Counter | None:
        if not isinstance(required_demand, Mapping) or not required_demand:
            return None
        expected: Counter = Counter()
        for key, value in required_demand.items():
            if not isinstance(key, (tuple, list)) or len(key) != 3 or type(value) is not int or value < 0:
                return None
            normalized = tuple(str(part).strip().casefold() if index < 2 else str(part).strip().upper()
                               for index, part in enumerate(key))
            if any(not part for part in normalized):
                return None
            expected[normalized] += value
        return expected

    @classmethod
    def _expanded_for_audit(cls, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        expanded: list[dict[str, Any]] = []
        for entry in entries:
            span = cls._span(entry)
            if span is None:
                return []
            try:
                start = int(entry.get("period"))
            except (TypeError, ValueError):
                return []
            for offset in range(span):
                row = dict(entry)
                row["period"] = start + offset
                row["span_periods"] = 1
                occupied_slot_ids = entry.get("occupied_time_slot_ids")
                if isinstance(occupied_slot_ids, list) and len(occupied_slot_ids) == span:
                    row["time_slot_id"] = occupied_slot_ids[offset]
                row["_repair_source_id"] = str(entry.get("id", ""))
                expanded.append(row)
        return expanded

    @classmethod
    def _rejected(cls, status: str, reason: str, all_entries: list[dict[str, Any]], runtime: float = 0.0) -> dict[str, Any]:
        return {
            "status": status,
            "accepted": False,
            "validation_status": "NOT_EVALUATED" if status == "NOT_EVALUATED" else "REJECTED",
            "persistence_status": "NOT_ATTEMPTED",
            "acceptance_reason": reason,
            "runtime_seconds": round(runtime, 3),
            "moved_count": 0,
            "total_entries": len(all_entries),
            "entries": [dict(entry) for entry in all_entries],
        }

    @classmethod
    def solve_bounded_local_repair(
        cls,
        all_entries: List[Dict[str, Any]],
        unfrozen_slot_ids: Set[Any],
        available_rooms: List[Dict[str, Any]],
        timeout_seconds: float = 5.0,
        max_displacement_radius: int = 4,
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        required_demand: Optional[Mapping[tuple[str, str, str], int]] = None,
        acceptance_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build a repair candidate and accept it only after independent gates.

        `time_slots` must be the selected tenant's authoritative teaching grid.
        `required_demand` is an exact mapping of (section, subject, component)
        to required teaching periods. `acceptance_context` is passed to the
        independent hard-rule matrix and must contain its approved policy and
        source evidence. Without all three inputs, a solver-feasible result is
        returned only as an unaccepted candidate.
        """
        started = time.perf_counter()
        if not isinstance(all_entries, list) or any(not isinstance(entry, dict) for entry in all_entries):
            safe_entries = [dict(entry) for entry in all_entries if isinstance(entry, dict)] if isinstance(all_entries, list) else []
            return cls._rejected("NOT_EVALUATED", "Repair entries must be a list of mappings", safe_entries)
        entries = [dict(entry) for entry in all_entries]
        if type(max_displacement_radius) is not int or max_displacement_radius < 0:
            return cls._rejected("NOT_EVALUATED", "Displacement radius must be a non-negative integer", entries)
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not 0 < float(timeout_seconds) < float("inf"):
            return cls._rejected("NOT_EVALUATED", "Repair timeout must be a finite positive number", entries)
        unfrozen = {str(value).strip() for value in unfrozen_slot_ids}
        active: list[dict[str, Any]] = []
        frozen: list[dict[str, Any]] = []
        for index, entry in enumerate(entries):
            entry_id = str(entry.get("id") or f"entry_{index}").strip()
            if entry_id in unfrozen:
                row = dict(entry)
                row["_repair_id"] = entry_id
                active.append(row)
            else:
                frozen.append(entry)
        if not active:
            return {
                "status": "NOOP", "accepted": False, "validation_status": "NOT_EVALUATED",
                "persistence_status": "NOT_ATTEMPTED", "acceptance_reason": "No entries were selected for repair",
                "runtime_seconds": 0.0, "moved_count": 0, "total_entries": len(entries), "entries": entries,
            }

        calendar, calendar_error = cls._calendar(time_slots)
        if calendar_error:
            return cls._rejected("NOT_EVALUATED", calendar_error, entries, max(0.0, time.perf_counter() - started))

        spans: dict[str, int] = {}
        seen_entry_ids: set[str] = set()
        for entry in entries:
            entry_id = str(entry.get("id") or "").strip()
            if not entry_id or entry_id in seen_entry_ids:
                return cls._rejected("NOT_EVALUATED", "Every repair entry needs a unique stable ID", entries, max(0.0, time.perf_counter() - started))
            seen_entry_ids.add(entry_id)
            span = cls._span(entry)
            if span is None:
                return cls._rejected("REJECTED", f"Entry {entry_id or '<unknown>'} has invalid or over-limit session span", entries, max(0.0, time.perf_counter() - started))
            spans[entry_id] = span

        expected_demand = cls._expected_demand(required_demand)
        if expected_demand is None:
            acceptance_inputs_missing = "An authoritative exact required_demand map is required for repair acceptance"
        elif cls._actual_demand(entries) != expected_demand:
            return cls._rejected("REJECTED", "Input schedule does not match the supplied exact required_demand map", entries, max(0.0, time.perf_counter() - started))
        else:
            acceptance_inputs_missing = None

        # Occupancy uses every period consumed by a session, including co-faculty.
        blocked_room: set[tuple[str, int, str]] = set()
        blocked_section: set[tuple[str, int, str]] = set()
        blocked_faculty: set[tuple[str, int, str]] = set()
        for entry in frozen:
            day = cls._day(entry.get("day"))
            try:
                start_period = int(entry.get("period"))
            except (TypeError, ValueError):
                return cls._rejected("NOT_EVALUATED", "Frozen entry has no valid period", entries, max(0.0, time.perf_counter() - started))
            section = cls._section_key(entry)
            room = cls._entry_room(entry)
            faculty = cls._faculty_keys(entry)
            span = spans.get(str(entry.get("id") or ""), 1)
            for period in range(start_period, start_period + span):
                coordinate = (day, period)
                if coordinate not in calendar:
                    return cls._rejected("REJECTED", f"Frozen session occupies absent or blocked tenant calendar period {day} P{period}", entries, max(0.0, time.perf_counter() - started))
                if room:
                    blocked_room.add((day, period, room))
                if section:
                    blocked_section.add((day, period, section.casefold()))
                blocked_faculty.update((day, period, fkey) for fkey in faculty)

        model = cp_model.CpModel()
        weight_day = ConstraintRules.get_constraint_weight("SC-04", default=cls.WEIGHT_DAY_SHIFT)
        weight_period = ConstraintRules.get_constraint_weight("SC-10", default=cls.WEIGHT_PERIOD_DELTA)
        weight_room = ConstraintRules.get_constraint_weight("SC-05", default=cls.WEIGHT_ROOM_CHANGE)
        assignment_vars: dict[tuple[str, str, int, str], cp_model.IntVar] = {}
        active_room: dict[tuple[str, int, str], list[cp_model.IntVar]] = {}
        active_section: dict[tuple[str, int, str], list[cp_model.IntVar]] = {}
        active_faculty: dict[tuple[str, int, str], list[cp_model.IntVar]] = {}
        objective = []

        room_records = []
        seen_room_codes: set[str] = set()
        for room in available_rooms:
            if not isinstance(room, dict):
                continue
            code = ConstraintRules.canonical_room_code(str(room.get("code") or room.get("roomCode") or room.get("id") or ""))
            if code:
                if code in seen_room_codes:
                    return cls._rejected("NOT_EVALUATED", f"Room inventory contains duplicate canonical code {code}", entries, max(0.0, time.perf_counter() - started))
                seen_room_codes.add(code)
                room_records.append((code, room))
        if not room_records:
            return cls._rejected("NOT_EVALUATED", "No usable room inventory was supplied", entries, max(0.0, time.perf_counter() - started))

        for index, entry in enumerate(active):
            entry_id = entry["_repair_id"]
            try:
                orig_period = int(entry.get("period"))
            except (TypeError, ValueError):
                return cls._rejected("NOT_EVALUATED", f"Active entry {entry_id} has no valid start period", entries, max(0.0, time.perf_counter() - started))
            orig_day = cls._day(entry.get("day"))
            orig_room = cls._entry_room(entry)
            section = cls._section_key(entry)
            fac_keys = cls._faculty_keys(entry)
            span = spans.get(str(entry.get("id") or ""), 1)
            subject_type = str(entry.get("type") or entry.get("subject_type") or entry.get("subjectType") or "L").upper()
            is_lab = subject_type in cls.PRACTICAL_TYPES
            enrollment = entry.get("enrollment", entry.get("student_count", entry.get("section_strength")))
            candidate_vars = []

            for (day, period), slot in calendar.items():
                if is_lab and day == "SAT":
                    continue
                if day == orig_day and abs(period - orig_period) > max_displacement_radius:
                    continue
                if is_lab:
                    allowed_starts = entry.get("allowed_start_periods", [1, 3, 4, 6, 7])
                    if not isinstance(allowed_starts, (list, tuple, set)) or period not in allowed_starts:
                        continue
                occupied = [(day, period + offset) for offset in range(span)]
                if any(coordinate not in calendar for coordinate in occupied):
                    continue
                if any((d, p, section.casefold()) in blocked_section for d, p in occupied) if section else False:
                    continue
                if any((d, p, fkey) in blocked_faculty for d, p in occupied for fkey in fac_keys):
                    continue
                for room_code, room in room_records:
                    room_type = str(room.get("room_type") or room.get("type") or "").strip().lower()
                    if not room_type or not ConstraintRules.is_room_compatible(subject_type, room_type, room_code):
                        continue
                    if enrollment is not None:
                        capacity = room.get("capacity", room.get("room_capacity"))
                        try:
                            if capacity is None or int(capacity) < int(enrollment):
                                continue
                        except (TypeError, ValueError):
                            continue
                    if any((d, p, room_code) in blocked_room for d, p in occupied):
                        continue
                    var = model.new_bool_var(f"repair_{index}_{day}_{period}_{room_code}")
                    candidate_vars.append(var)
                    assignment_vars[(entry_id, day, period, room_code)] = var
                    for d, p in occupied:
                        active_room.setdefault((d, p, room_code), []).append(var)
                        if section:
                            active_section.setdefault((d, p, section.casefold()), []).append(var)
                        for faculty_key in fac_keys:
                            active_faculty.setdefault((d, p, faculty_key), []).append(var)
                    displacement = (weight_day if day != orig_day else 0)
                    if period != orig_period:
                        displacement += abs(period - orig_period) * weight_period
                    if room_code != orig_room:
                        displacement += weight_room
                    objective.append(var * displacement)

            if not candidate_vars:
                return cls._rejected("INFEASIBLE", f"No legal candidate placement for active entry {entry_id}", entries, max(0.0, time.perf_counter() - started))
            model.add_exactly_one(candidate_vars)

        for resource_map in (active_room, active_section, active_faculty):
            for variables in resource_map.values():
                if len(variables) > 1:
                    model.add_at_most_one(variables)
        if objective:
            model.minimize(sum(objective))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(0.01, float(timeout_seconds))
        solver.parameters.num_search_workers = 4
        status = solver.solve(model)
        runtime = max(0.0, time.perf_counter() - started)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return cls._rejected("INFEASIBLE", f"CP-SAT repair status was {solver.status_name(status)}", entries, runtime)

        repaired = [dict(entry) for entry in frozen]
        moved = 0
        original_by_id = {entry["_repair_id"]: entry for entry in active}
        slot_id_by_coordinate = {
            (day, period): slot.get("id", slot.get("time_slot_id"))
            for (day, period), slot in calendar.items()
        }
        for (entry_id, day, period, room_code), variable in assignment_vars.items():
            if not solver.boolean_value(variable):
                continue
            updated = dict(original_by_id[entry_id])
            updated.pop("_repair_id", None)
            original_room = cls._entry_room(updated)
            if cls._day(updated.get("day")) != day or int(updated.get("period")) != period or original_room != room_code:
                moved += 1
            updated.update(day=day, period=period, room=room_code, roomCode=room_code)
            mapped_slot_id = slot_id_by_coordinate.get((day, period))
            if mapped_slot_id is not None:
                updated["time_slot_id"] = mapped_slot_id
            updated["occupied_time_slot_ids"] = [
                slot_id_by_coordinate.get((day, period + offset)) for offset in range(spans.get(str(updated.get("id") or ""), 1))
            ]
            repaired.append(updated)
        if len(repaired) != len(entries):
            return cls._rejected("INFEASIBLE", "CP-SAT candidate omitted one or more entries", entries, runtime)

        candidate_solver_status = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
        demand_actual = cls._actual_demand(repaired)
        if expected_demand is None:
            return {
                "status": "NOT_EVALUATED", "candidate_status": candidate_solver_status,
                "accepted": False, "validation_status": "NOT_EVALUATED", "persistence_status": "NOT_ATTEMPTED",
                "acceptance_reason": acceptance_inputs_missing,
                "runtime_seconds": round(runtime, 3), "moved_count": moved,
                "total_entries": len(repaired), "entries": repaired,
            }
        if demand_actual != expected_demand:
            return {
                "status": "REJECTED", "candidate_status": candidate_solver_status,
                "accepted": False, "validation_status": "REJECTED", "persistence_status": "NOT_ATTEMPTED",
                "acceptance_reason": "Candidate fails exact section/subject/component demand equality",
                "expected_demand": dict(expected_demand), "actual_demand": dict(demand_actual),
                "runtime_seconds": round(runtime, 3), "moved_count": moved,
                "total_entries": len(repaired), "entries": repaired,
            }

        if not isinstance(acceptance_context, dict) or not acceptance_context:
            return {
                "status": "NOT_EVALUATED", "candidate_status": candidate_solver_status,
                "accepted": False, "validation_status": "NOT_EVALUATED", "persistence_status": "NOT_ATTEMPTED",
                "acceptance_reason": "Independent hard-rule acceptance context is required",
                "runtime_seconds": round(runtime, 3), "moved_count": moved,
                "total_entries": len(repaired), "entries": repaired,
            }

        checker = ConflictChecker()
        expanded = cls._expanded_for_audit(repaired)
        if not expanded:
            return cls._rejected("NOT_EVALUATED", "Could not expand candidate sessions for independent audit", entries, runtime)
        demand_total = sum(expected_demand.values())
        demand_ledger = {
            "total_unscheduled_periods": 0,
            "overall_completion_rate": 100.0,
            "total_normalized_demand": demand_total,
            "total_assigned_periods": demand_total,
            "total_required_periods": demand_total,
            "total_scheduled_periods": demand_total,
            "total_excess_periods": 0,
            "total_unmapped_periods": 0,
            "total_duplicate_periods": 0,
            "is_complete": True,
        }
        matrix = checker.generate_constraint_satisfaction_matrix(
            expanded, demand_ledger=demand_ledger,
            context={**acceptance_context, "time_slots": time_slots},
        )
        hard_rules = [rule for rule in matrix.get("rules", {}).values() if rule.get("category") == "HARD"]
        summary = matrix.get("hard_rules_summary", {})
        all_hard_evaluated = bool(hard_rules) and all(
            rule.get("status") in {"PASS", "NOT_APPLICABLE"} for rule in hard_rules
        )
        if not matrix.get("is_valid") or not all_hard_evaluated:
            has_unknowns = bool(summary.get("not_evaluated", 0) or summary.get("partial", 0))
            result_status = "NOT_EVALUATED" if has_unknowns and not summary.get("failed", 0) else "REJECTED"
            return {
                "status": result_status, "candidate_status": candidate_solver_status,
                "accepted": False, "validation_status": result_status, "persistence_status": "NOT_ATTEMPTED",
                "acceptance_reason": (
                    "Independent hard-rule matrix has unevaluated or partial rules"
                    if result_status == "NOT_EVALUATED"
                    else "Independent hard-rule matrix found a hard-rule failure"
                ),
                "hard_rules_summary": summary,
                "runtime_seconds": round(runtime, 3), "moved_count": moved,
                "total_entries": len(repaired), "entries": repaired,
            }
        return {
            "status": candidate_solver_status, "candidate_status": candidate_solver_status,
            "accepted": True, "validation_status": "VALIDATED", "persistence_status": "NOT_ATTEMPTED",
            "acceptance_reason": "Exact demand matched and every applicable independent hard rule passed",
            "hard_rules_summary": summary,
            "runtime_seconds": round(runtime, 3), "moved_count": moved,
            "total_entries": len(repaired), "entries": repaired,
        }
