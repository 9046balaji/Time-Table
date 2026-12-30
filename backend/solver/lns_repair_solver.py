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


from backend.solver.repair_resources import accessibility_pair, matched_demand_ledger, physical_venue_allowed, room_neighbors, shift_key


class LearnedLNSRepairSolver:
    """Bounded displacement repair with independent, fail-closed acceptance."""

    @staticmethod
    def is_accepted_repair(result: Mapping[str, Any]) -> bool:
        """Check the internal solver contract before a caller uses candidate entries."""
        entries = result.get("entries")
        return (
            result.get("status") in ("OPTIMAL", "FEASIBLE")
            and result.get("accepted") is True
            and result.get("validation_status") == "VALIDATED"
            and isinstance(entries, list)
            and bool(entries)
        )

    DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
    MAX_PERIOD = 16
    WEIGHT_DAY_SHIFT = 50
    WEIGHT_PERIOD_DELTA = 10
    WEIGHT_ROOM_CHANGE = 15
    PRACTICAL_TYPES = {"P", "LAB", "PRACTICAL"}
    _DAY_ALIASES = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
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
            if day not in cls.DAYS or period < 1 or period > cls.MAX_PERIOD:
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
    def _span(cls, entry: Mapping[str, Any], *, max_practical_periods: int = 2) -> int | None:
        raw_value = entry.get("span_periods", entry.get("duration_periods"))
        practical = str(entry.get("type") or entry.get("subject_type") or entry.get("subjectType") or "L").upper() in cls.PRACTICAL_TYPES
        if raw_value is None and practical:
            return None
        value = 1 if raw_value is None else raw_value
        if type(value) is not int or value < 1 or value > 8:
            return None
        if practical and value > max(1, int(max_practical_periods)):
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
            if isinstance(value, (list, tuple, set)):
                values.extend(value)
            elif value not in (None, ""):
                values.append(value)
        for key in ("faculty_ids", "facultyIds", "facultyNames", "faculty_names"):
            extra = entry.get(key, [])
            if isinstance(extra, (list, tuple, set)):
                values.extend(value for value in extra if value not in (None, ""))
        normalized = {faculty_identity_key(value) for value in values}
        # The display-name filter rejects pure numbers as possible room codes.
        # Explicit faculty identifiers have a separate, unambiguous namespace.
        for field in ("faculty_id", "facultyId", "faculty_ids", "facultyIds"):
            raw = entry.get(field)
            for value in raw if isinstance(raw, (list, tuple, set)) else [raw]:
                if type(value) in (int, str) and str(value).strip():
                    normalized.add("id:" + str(value).strip().upper())
        return {key for key in normalized if key}

    @classmethod
    def _absence_index(cls, context: Optional[Dict[str, Any]]) -> set[tuple[str, str]]:
        rows = (context or {}).get("unavailable_faculty_days", ())
        if not isinstance(rows, (tuple, list, set, frozenset)):
            raise ValueError("Whole-day absences require a reusable collection")
        index = set()
        for pair in rows:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise ValueError("Invalid faculty absence pair")
            identity, weekday = pair
            if type(identity) not in (int, str) or not str(identity).strip():
                raise ValueError("Invalid faculty absence identity")
            key = faculty_identity_key(identity)
            day = str(weekday).strip().upper()
            day = cls._DAY_ALIASES.get(day, day)
            if day not in cls.DAYS:
                raise ValueError("Invalid faculty absence identity or weekday")
            index.add((day, "id:" + str(identity).strip().upper()))
            if key:
                index.add((day, key))
        return index

    @classmethod
    def _compatible_venue(cls, subject_type, room_type, room_code, subject_code,
                          *, requires_accessible=False, is_accessible=None):
        return physical_venue_allowed(subject_type, room_type, room_code, subject_code,
                                      requires_accessible=requires_accessible,
                                      is_accessible=is_accessible)

    @classmethod
    def _entry_room(cls, entry: Mapping[str, Any]) -> str:
        return ConstraintRules.canonical_room_code(str(entry.get("room") or entry.get("roomCode") or entry.get("room_code") or ""))

    @classmethod
    def _demand_key(cls, entry: Mapping[str, Any]) -> tuple[str, str, str] | None:
        section = cls._section_key(entry)
        subject = str(entry.get("subject_id", entry.get("subject_code") or entry.get("subjectCode") or entry.get("subject") or "")).strip()
        component = str(entry.get("component_type") or entry.get("entry_type") or entry.get("component") or entry.get("subject_type") or entry.get("subjectType") or entry.get("type") or "").strip().upper()
        if not section or not subject or not component:
            return None
        return section.casefold(), subject.casefold(), component

    @classmethod
    def _actual_demand(
        cls,
        entries: list[dict[str, Any]],
        *,
        max_practical_periods: int = 2,
    ) -> Counter:
        demand: Counter = Counter()
        for entry in entries:
            key = cls._demand_key(entry)
            span = cls._span(entry, max_practical_periods=max_practical_periods)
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
    def _expanded_for_audit(
        cls,
        entries: list[dict[str, Any]],
        *,
        max_practical_periods: int = 2,
        context: Optional[Dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        expanded: list[dict[str, Any]] = []
        ctx = context or {}
        sections = {s.get("id"): s for s in ctx.get("sections", ())}
        rooms = {r.get("code"): r for r in ctx.get("rooms", ())}
        for entry in entries:
            span = cls._span(entry, max_practical_periods=max_practical_periods)
            if span is None:
                return []
            try:
                start = int(entry.get("period"))
            except (TypeError, ValueError):
                return []
            for offset in range(span):
                row = dict(entry)
                # Version reads expose entry_type and slot_academic_year_id.
                # Enrich only audit copies, never change frozen source rows.
                if ctx.get("academic_year_id") is not None:
                    if any(entry.get(key) not in (None, ctx["academic_year_id"])
                           for key in ("academic_year_id", "slot_academic_year_id")):
                        return []
                    row["academic_year_id"] = ctx["academic_year_id"]
                if entry.get("entry_type"):
                    row["subject_type"] = entry["entry_type"]
                    if entry["entry_type"] == "IDP":
                        row["source_component_type"] = ctx.get("source_components", {}).get(str(entry.get("id")))
                section = sections.get(entry.get("section_id"))
                if section:
                    row["student_count"] = section.get("strength", section.get("student_count"))
                room = rooms.get(entry.get("room") or entry.get("roomCode"))
                if room:
                    row["room_type"] = room.get("room_type")
                    row["room_capacity"] = room.get("capacity")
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
            "actual_executed_solver": "LEARNED_LNS", "fallback_reason": None,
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
    def _rank_outage(cls, rows, direct, impacted, graph, ctx, limit=400):
        kinds = {r["code"]: str(r.get("room_type") or "").lower()
                 for r in ctx.get("rooms", ()) if r.get("code")}
        faculty = {}
        for row in rows:
            if str(row["id"]) in impacted:
                key = row.get("day"), kinds.get(row.get("room"))
                faculty.setdefault(key, set()).update(cls._faculty_keys(row))
        groups = {}
        for row in rows:
            rid = str(row["id"])
            if rid not in graph:
                continue
            key = row.get("day"), kinds.get(row.get("room"))
            shared = len(faculty.get(key, set()) & cls._faculty_keys(row))
            block = (rid,)
            if row.get("entry_type") in ("P", "PRACTICAL", "LAB"):
                block = tuple(row.get(k) for k in
                              ("section_id", "subject_id", "day", "room", "entry_type"))
            groups.setdefault(block, []).append((key not in faculty, -shared, rid))
        chosen = set(direct)
        for group in sorted(groups.values(), key=min):
            ids = {item[2] for item in group}
            if len(chosen | ids) <= limit:
                chosen.update(ids)
        return chosen

    from backend.solver.dispatch_outcome import measured

    @classmethod
    @measured("BOUNDED_LNS")
    def solve_bounded_local_repair(
        cls, all_entries, unfrozen_slot_ids, available_rooms, timeout_seconds=5.0,
        max_displacement_radius=4, *, time_slots=None, required_demand=None,
        acceptance_context=None, max_practical_periods=None,
    ):
        """Try the caller's neighborhood before a single bounded outage escalation."""
        started = time.monotonic()
        ctx = acceptance_context if isinstance(acceptance_context, dict) else {}
        locked = {str(x) for x in ctx.get("locked_entry_ids", ())}
        direct = {str(x).strip() for x in unfrozen_slot_ids} - locked
        def run(ids, budget, *, compact=False, fixed_times=None):
            return cls._solve_neighborhood(
                all_entries, ids, available_rooms, timeout_seconds=budget,
                max_displacement_radius=max_displacement_radius, time_slots=time_slots,
                required_demand=required_demand, acceptance_context=acceptance_context,
                max_practical_periods=max_practical_periods,
                room_only_neighbors=ids - direct if compact else fixed_times)
        if (not direct or not ctx.get("unavailable_rooms") or not time_slots or not required_demand
                or not getattr(ctx.get("approved_policy_snapshot"), "policy_sha256", None)
                or not isinstance(timeout_seconds, (int, float)) or isinstance(timeout_seconds, bool)
                or not 0 < timeout_seconds < float("inf") or not isinstance(all_entries, list)
                or any(not isinstance(row, dict) or row.get("id") is None for row in all_entries)):
            return run(direct, timeout_seconds)
        deadline = min(started + timeout_seconds, ctx.get("deadline_monotonic", float("inf")))
        outages = set(ctx["unavailable_rooms"])
        impacted = {str(r["id"]) for r in all_entries if r.get("room") in outages}
        if not impacted or not impacted <= direct or impacted & locked:
            return run(direct, timeout_seconds)
        from backend.solver.repair_resources import lab_block_deficit
        calendar, error = cls._calendar(time_slots)
        if not error and not (callable(ctx.get("cancel_check")) and ctx["cancel_check"]()):
            proof = lab_block_deficit(all_entries, available_rooms, calendar, ctx, cls.PRACTICAL_TYPES, cls._faculty_keys)
            if proof and time.monotonic() < deadline:
                result = cls._rejected("INFEASIBLE", f"Lab supply short by {proof['deficit']} blocks",
                                       all_entries, time.monotonic()-started)
                result.update(block_supply=proof, neighborhood="PREFLIGHT",
                              preflight_ms=round((time.monotonic()-started)*1000,3))
                return result
        # Rank same-cell neighbors without splitting practical blocks.
        graph = room_neighbors(all_entries, impacted, ctx, limit=len(all_entries))
        expanded = direct | graph
        if len(expanded) > 400 and len(direct) < 400:
            expanded = cls._rank_outage(all_entries, direct, impacted, graph, ctx)
        if expanded == direct or len(expanded) > 400:
            result = run(direct, timeout_seconds)
            result.update(neighborhood="DIRECT_ONLY", graph_size=len(graph), movable_count=len(direct))
            return result
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return cls._rejected("TIMEOUT", "Repair deadline exhausted", all_entries)
        result = run(direct, min(remaining, max(0.2, remaining * 0.25)))
        first = result.get("status")
        cancel = ctx.get("cancel_check")
        remaining = deadline - time.monotonic()
        if (first in {"INFEASIBLE", "TIMEOUT", "UNKNOWN"} and remaining > 0.1
                and not (callable(cancel) and cancel())):
            # First let neighbors exchange rooms without moving their teaching
            # times. Outage rows retain the full displacement domain.
            compact = len(graph) > 400 and len(outages) > 1
            fixed_times = None
            constrained = set()
            if compact or len(expanded) >= 100:
                # A fixed-time matching deficit needs temporal donors. Reopen
                # those cells before spending the cap on unrelated neighbors.
                from backend.solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
                inventory = {r["code"]: r for r in available_rooms if r.get("code")
                             and r.get("is_available", True) and r["code"] not in outages}
                sizes = {str(s["id"]): s.get("strength") or s.get("student_count")
                         for s in ctx.get("sections", ())}
                cells = {}
                for row in all_entries:
                    if row.get("room") in inventory or row.get("room") in outages:
                        cells.setdefault((row.get("day"), row.get("period")), []).append(row)
                for group in cells.values():
                    if not inventory or not any(str(r["id"]) in impacted for r in group):
                        continue
                    edges = {}
                    for r in group:
                        rid = str(r["id"])
                        edges[rid] = ([r["room"]] if rid in locked else [
                            code for code, venue in inventory.items() if (
                                lambda req_acc, is_acc: physical_venue_allowed(
                                    r.get("entry_type"), venue.get("room_type"), code,
                                    r.get("subject_code") or "", capacity=venue.get("capacity"),
                                    enrollment=sizes.get(str(r.get("section_id"))),
                                    requires_accessible=req_acc, is_accessible=is_acc,
                                )
                            )(*accessibility_pair(r, venue, ctx))])
                    matched, _, _ = HopcroftKarpRoomAssigner(list(edges), list(inventory), edges).compute_max_matching()
                    if matched < len(edges):
                        constrained.update(rid for rid in edges if rid in impacted)
                if constrained:
                    donors = room_neighbors(all_entries, constrained, ctx, limit=len(all_entries))
                    # Include only modalities with insufficient supply first.
                    kinds = {r["code"]: r.get("room_type") for r in ctx.get("rooms", ())}
                    supply = Counter(kinds.get(code) for code in inventory)
                    scarce = {str(r["id"]) for group in cells.values() for r in group
                              if str(r["id"]) in constrained and sum(
                                  kinds.get(x["room"]) == kinds.get(r["room"]) for x in group
                              ) > supply[kinds.get(r["room"])]}
                    if scarce:
                        # Continuity may need an exchange on either side of a
                        # saturated cell, including other outage lab blocks.
                        scarce_types = {kinds.get(r["room"]) for r in all_entries if str(r["id"]) in scarce}
                        roots = {str(r["id"]) for r in all_entries if str(r["id"]) in impacted
                                 and kinds.get(r.get("room")) in scarce_types}
                        # Follow exchange partners through other times of the
                        # same modality. A nominally free period may have no
                        # room available for the whole displaced session.
                        partners = {str(r["id"]) for r in all_entries
                                    if kinds.get(r.get("room")) in scarce_types and str(r["id"]) not in locked}
                        donors = room_neighbors(all_entries, roots, ctx, limit=len(all_entries))
                        if compact:
                            donors = room_neighbors(all_entries, scarce, ctx, limit=len(all_entries)) | roots
                            # Prefer sessions that can legally move to another
                            # modality before breaking up practical windows.
                            donors.update(str(r["id"]) for r in all_entries if str(r["id"]) in partners
                                          and any(kinds.get(code) not in scarce_types and (
                                              lambda req_acc, is_acc: physical_venue_allowed(
                                                  r.get("entry_type"), v.get("room_type"), code,
                                                  r.get("subject_code") or "", capacity=v.get("capacity"),
                                                  enrollment=sizes.get(str(r.get("section_id"))),
                                                  requires_accessible=req_acc, is_accessible=is_acc,
                                              )
                                          )(*accessibility_pair(r, v, ctx))
                                              for code,v in inventory.items()))
                        extra = cls._rank_outage(all_entries, direct | donors, impacted,
                                                 partners, ctx, limit=315 if compact else 330)
                        donors.update(extra - direct)
                    expanded = cls._rank_outage(all_entries, direct, impacted, donors, ctx)
                    fixed_times = direct - donors
                    # A lab may have no empty consecutive window in its
                    # section. Include same-section singles at the destination
                    # so they can exchange times with the disrupted block.
                    # Prioritize complete destination windows over isolated
                    # holes. Include blocking instructors' other classes too.
                    blockers = {}
                    for r in all_entries:
                        sid = cls._section_key(r)
                        for resource in [("s",sid), *(("f",f) for f in cls._faculty_keys(r))]:
                            blockers.setdefault((r["day"],r["period"],resource),set()).add(str(r["id"]))
                    flexible = {str(r["id"]) for r in all_entries if r.get("entry_type") in ("L","T")
                                and str(r["id"]) not in locked and r.get("room") in inventory}
                    windows = []
                    for row in all_entries:
                        if str(row["id"]) not in donors or row.get("entry_type") not in cls.PRACTICAL_TYPES:
                            continue
                        resources = [("s",cls._section_key(row)), *(("f",f) for f in cls._faculty_keys(row))]
                        opts = []
                        for day,p in sorted(cells):
                            if day == row["day"] or (day,p+1) not in cells:
                                continue
                            needed = set().union(*(blockers.get((day,q,k),set())
                                                   for q in (p,p+1) for k in resources)) - expanded
                            if needed and needed <= flexible:
                                opts.append((len(needed),tuple(sorted(needed))))
                        windows.extend((i,amount,ids) for i,(amount,ids) in enumerate(sorted(set(opts))))
                    for _,_,ids in sorted(windows):
                        if len(expanded.union(ids)) <= 400:
                            expanded.update(ids)
            remaining = deadline - time.monotonic()
            result = run(expanded, max(0.001, remaining * 0.25 if compact and not constrained else remaining * 0.82),
                         compact=compact and not constrained, fixed_times=fixed_times)
            if compact:
                compact_status = result.get("status")
                remaining = deadline - time.monotonic()
                if (not result.get("accepted") and remaining > 0.1
                        and not (callable(cancel) and cancel())):
                    result = run(expanded, remaining)
                result["compact_status"] = compact_status
            result.update(neighborhood="ROOM_CONFLICT_GRAPH", direct_status=first, graph_size=len(graph),
                          movable_count=len(expanded), runtime_seconds=time.monotonic()-started)
        # timeout_seconds caps search. Independent validation consumes the
        # caller's remaining end-to-end budget, never another search allocation.
        final_deadline = ctx.get("deadline_monotonic", deadline)
        if time.monotonic() >= final_deadline or (callable(cancel) and cancel()):
            rejected = cls._rejected("TIMEOUT" if time.monotonic() >= final_deadline else "CANCELLED",
                                     "Repair deadline exhausted or cancelled", all_entries)
            rejected.update({k:result[k] for k in ("neighborhood","direct_status","movable_count") if k in result})
            return rejected
        return result

    @classmethod
    def _solve_neighborhood(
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
        max_practical_periods: Optional[int] = None,
        room_only_neighbors: Optional[Set[str]] = None,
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
        ctx = acceptance_context if isinstance(acceptance_context, dict) else {}
        cancel = ctx.get("cancel_check")
        deadline = ctx.get("deadline_monotonic", float("inf"))

        def interrupted():
            if callable(cancel) and cancel():
                return cls._rejected("CANCELLED", "Repair cancelled", entries, time.perf_counter()-started)
            if time.monotonic() >= deadline:
                return cls._rejected("TIMEOUT", "Shared repair deadline exhausted", entries, time.perf_counter()-started)

        if stopped := interrupted():
            return stopped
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

        raw_max_practical = (
            max_practical_periods
            if max_practical_periods is not None
            else (
                acceptance_context.get("max_practical_periods", 2)
                if isinstance(acceptance_context, dict)
                else 2
            )
        )
        if type(raw_max_practical) is not int or raw_max_practical < 1 or raw_max_practical > 12:
            return cls._rejected(
                "NOT_EVALUATED",
                "Configured max_practical_periods must be an integer between 1 and 12",
                entries,
                max(0.0, time.perf_counter() - started),
            )
        effective_max_practical = raw_max_practical

        spans: dict[str, int] = {}
        seen_entry_ids: set[str] = set()
        for entry in entries:
            entry_id = str(entry.get("id") or "").strip()
            if not entry_id or entry_id in seen_entry_ids:
                return cls._rejected("NOT_EVALUATED", "Every repair entry needs a unique stable ID", entries, max(0.0, time.perf_counter() - started))
            seen_entry_ids.add(entry_id)
            span = cls._span(entry, max_practical_periods=effective_max_practical)
            if span is None:
                return cls._rejected("REJECTED", f"Entry {entry_id or '<unknown>'} has invalid or over-limit session span", entries, max(0.0, time.perf_counter() - started))
            spans[entry_id] = span

        expected_demand = cls._expected_demand(required_demand)
        if expected_demand is None:
            acceptance_inputs_missing = "An authoritative exact required_demand map is required for repair acceptance"
        elif cls._actual_demand(entries, max_practical_periods=effective_max_practical) != expected_demand:
            return cls._rejected("REJECTED", "Input schedule does not match the supplied exact required_demand map", entries, max(0.0, time.perf_counter() - started))
        else:
            acceptance_inputs_missing = None

        # Occupancy uses every period consumed by a session, including co-faculty.
        blocked_room: set[tuple[str, int, str]] = set()
        blocked_section: set[tuple[str, int, str]] = set()
        blocked_faculty: set[tuple[str, int, str]] = set()
        try:
            absences = cls._absence_index(acceptance_context)
        except ValueError as exc:
            return cls._rejected("NOT_EVALUATED", str(exc), entries)
        for entry in frozen:
            day = cls._day(entry.get("day"))
            try:
                start_period = int(entry.get("period"))
            except (TypeError, ValueError):
                return cls._rejected("NOT_EVALUATED", "Frozen entry has no valid period", entries, max(0.0, time.perf_counter() - started))
            section = cls._section_key(entry)
            room = cls._entry_room(entry)
            faculty = cls._faculty_keys(entry)
            if any((day, key) in absences for key in faculty):
                return cls._rejected("REJECTED", "Frozen assignment violates a faculty absence", entries)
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

        # Persisted timetables have one row per occupied period, including
        # continuations. Reconstruct contiguous blocks before generating moves.
        ctx = acceptance_context or {}
        persisted = ctx.get("period_rows", {}) if getattr(ctx.get("approved_policy_snapshot"), "policy_sha256", None) else {}
        blocks = {}
        for row in entries:
            rid = str(row.get("id"))
            if rid not in persisted or not row.get("subject_id") or str(row.get("entry_type", "")).upper() not in cls.PRACTICAL_TYPES:
                continue
            key = (cls._section_key(row), row.get("subject_id"), cls._day(row.get("day")),
                   tuple(sorted(cls._faculty_keys(row))), shift_key(row))
            blocks.setdefault(key, []).append((int(row["period"]), rid))
        linked = {}
        for seq in blocks.values():
            groups = []
            for p, rid in sorted(seq):
                if not groups or p != groups[-1][-1][0] + 1:
                    groups.append([])
                groups[-1].append((p, rid))
            for group in groups:
                for p, rid in group:
                    linked[rid] = (group[0][1], p - group[0][0], len(group),
                                   all(other in unfrozen for _, other in group))
        section_sizes = {str(s["id"]): s.get("strength", s.get("student_count"))
                         for s in ctx.get("sections", ()) if s.get("id") is not None}
        empty_domains = []
        by_entry = {}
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
            subject_type = str(entry.get("entry_type") or entry.get("type") or entry.get("subject_type") or entry.get("subjectType") or "L").upper()
            is_lab = subject_type in cls.PRACTICAL_TYPES
            enrollment = section_sizes.get(str(entry.get("section_id")))
            if enrollment is None:
                enrollment = entry.get("enrollment", entry.get("student_count", entry.get("section_strength")))
            candidate_vars = []
            excluded = Counter()
            choices = by_entry[entry_id] = {}
            root, offset, length, complete_block = linked.get(entry_id, (entry_id, 0, span, False))
            relocating = complete_block and (
                any((orig_day, key) in absences for key in fac_keys)
                or bool(ctx.get("unavailable_rooms"))
            )

            for (day, period), slot in calendar.items():
                if room_only_neighbors and entry_id in room_only_neighbors and (day, period) != (orig_day, orig_period):
                    continue
                if shift_key(entry) and shift_key(slot) and shift_key(entry) != shift_key(slot):
                    continue
                # Persisted practical rows are individual periods of a session.
                # Keep their time fixed until the entire block can move together.
                fixed = entry_id in persisted and is_lab and not relocating
                if fixed and (day, period) != (orig_day, orig_period):
                    excluded["fixed_practical_time"] += 1
                    continue
                if any((day, key) in absences for key in fac_keys):
                    excluded["absence"] += 1
                    continue
                # A room-only edit retains an existing policy-validated block.
                # Legacy start rules apply to new starts, never continuations.
                keep_block = entry_id in linked and (day, period) == (orig_day, orig_period)
                if is_lab and not keep_block and day == "SAT":
                    excluded["lab_day"] += 1
                    continue
                if day == orig_day and abs(period - orig_period) > max_displacement_radius:
                    excluded["radius"] += 1
                    continue
                if is_lab and not keep_block:
                    allowed_starts = entry.get("allowed_start_periods", [1, 3, 4, 6, 7])
                    if not isinstance(allowed_starts, (list, tuple, set)) or period-offset not in allowed_starts:
                        excluded["lab_start"] += 1
                        continue
                    block = [(day, period-offset+j) for j in range(length)]
                    if any(point not in calendar for point in block) or any(
                        calendar[a].get("end_time") != calendar[b].get("start_time")
                        for a,b in zip(block,block[1:])
                    ):
                        excluded["calendar"] += 1
                        continue
                occupied = [(day, period + offset) for offset in range(span)]
                if any(coordinate not in calendar for coordinate in occupied):
                    excluded["calendar"] += 1
                    continue
                if any((d, p, section.casefold()) in blocked_section for d, p in occupied) if section else False:
                    excluded["section"] += 1
                    continue
                if any((d, p, fkey) in blocked_faculty for d, p in occupied for fkey in fac_keys):
                    excluded["faculty"] += 1
                    continue
                for room_code, room in room_records:
                    room_type = str(room.get("room_type") or room.get("type") or "").strip().lower()
                    if not cls._compatible_venue(subject_type, room_type, room_code, entry.get("subject_code") or ""):
                        excluded["room_type"] += 1
                        continue
                    if enrollment is not None:
                        capacity = room.get("capacity", room.get("room_capacity"))
                        try:
                            if capacity is None or int(capacity) < int(enrollment):
                                excluded["capacity"] += 1
                                continue
                        except (TypeError, ValueError):
                            excluded["capacity_invalid"] += 1
                            continue
                    if any((d, p, room_code) in blocked_room for d, p in occupied):
                        excluded["occupied_room"] += 1
                        continue
                    var = model.new_bool_var(f"repair_{index}_{day}_{period}_{room_code}")
                    if day == orig_day and period == orig_period and room_code == orig_room:
                        model.add_hint(var, 1)
                    candidate_vars.append(var)
                    assignment_vars[(entry_id, day, period, room_code)] = var
                    choices[day, period-offset, room_code] = var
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
                empty_domains.append(dict(id=entry_id, component=subject_type, day=orig_day,
                                          period=orig_period, span=span, excluded=dict(excluded)))
                continue
            model.add_exactly_one(candidate_vars)

        for rid, (root, offset, _, complete) in linked.items():
            if not complete or not offset:
                continue
            first, current = by_entry[root], by_entry[rid]
            for key in first.keys() | current.keys():
                model.add(first.get(key, 0) == current.get(key, 0))

        for resource_map in (active_room, active_section, active_faculty):
            for variables in resource_map.values():
                if len(variables) > 1:
                    model.add_at_most_one(variables)
        if empty_domains:
            result = cls._rejected("INFEASIBLE", f"No legal candidate placement for active entry {empty_domains[0]['id']}",
                                   entries, max(0.0, time.perf_counter() - started))
            result["empty_domains"] = empty_domains[:64]
            return result
        if objective:
            model.minimize(sum(objective))

        if len(active) >= 100:
            # Project room choices onto time first. The union of remaining
            # legal rooms is a necessary bound, not a matching certificate.
            # The full model below still proves individual room assignments.
            temporal = cp_model.CpModel()
            choices_at = {}
            for rid, day, period, code in assignment_vars:
                choices_at.setdefault((rid, day, period), set()).add(code)
            starts = {key:temporal.new_bool_var("") for key in choices_at}
            buckets = {}
            penalties = []
            per_entry = {}
            source = {e["_repair_id"]:e for e in active}
            for (rid, day, period), v in starts.items():
                row = source[rid]
                per_entry.setdefault(rid, []).append(v)
                if (day,period) != (cls._day(row["day"]),int(row["period"])):
                    penalties.append(v * (100 + abs(int(row["period"])-period)
                                           + 10 * (day != cls._day(row["day"]))))
                for p in range(period, period + spans[rid]):
                    for key in [("section",cls._section_key(row).casefold()),*(("faculty",f) for f in cls._faculty_keys(row))]:
                        if key[1]:
                            buckets.setdefault((day,p,key),[]).append(v)
                    buckets.setdefault((day,p,None),[]).append((v,choices_at[rid,day,period]))
            for vs in per_entry.values():
                temporal.add_exactly_one(vs)
            for (_,_,key),vs in buckets.items():
                if key:
                    temporal.add_at_most_one(vs)
                else:
                    for pool in {frozenset(codes) for _,codes in vs}:
                        temporal.add(sum(v for v,codes in vs if codes <= pool) <= len(pool))
            for (rid,day,p),v in starts.items():
                root,off,_,complete = linked.get(rid,(rid,0,1,False))
                if complete and off:
                    temporal.add(v == starts.get((root,day,p-off),0))
            temporal.minimize(sum(penalties))
            pre = cp_model.CpSolver()
            pre.parameters.num_search_workers = 1
            pre.parameters.max_time_in_seconds = max(0.001, min(2.0, (timeout_seconds-(time.perf_counter()-started))*0.25))
            from backend.solver.cooperative_stop import solve_interruptibly
            projected = solve_interruptibly(pre, temporal, cancel)
            if projected == cp_model.INFEASIBLE:
                return cls._rejected("INFEASIBLE", "No time assignment in this frozen neighborhood", entries,
                                     time.perf_counter()-started)
            if projected in (cp_model.OPTIMAL,cp_model.FEASIBLE):
                for (rid,day,p,code),var in assignment_vars.items():
                    if not pre.boolean_value(starts[rid,day,p]):
                        model.add(var == 0)

        solver = cp_model.CpSolver()
        if stopped := interrupted():
            return stopped
        remaining = min(float(timeout_seconds) - (time.perf_counter() - started), deadline-time.monotonic())
        if remaining <= 0:
            return cls._rejected("TIMEOUT", "Repair construction exhausted deadline", entries)
        solver.parameters.max_time_in_seconds = remaining
        if room_only_neighbors or len(active) >= 100:
            # Large outage recovery needs a feasible incumbent first.
            solver.parameters.num_search_workers = 4
            solver.parameters.random_seed = 1
            solver.parameters.symmetry_level = 0
            solver.parameters.cp_model_probing_level = 0
            solver.parameters.linearization_level = 0
            solver.parameters.stop_after_first_solution = True
        else:
            solver.parameters.num_search_workers = 4
        from backend.solver.cooperative_stop import solve_interruptibly
        status = solve_interruptibly(solver, model, cancel)
        if stopped := interrupted():
            return stopped
        if stopped := interrupted():
            return stopped
        runtime = max(0.0, time.perf_counter() - started)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return cls._rejected(solver.status_name(status), f"CP-SAT repair status was {solver.status_name(status)}", entries, runtime)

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
            else:
                repaired.append(updated)
                continue
            updated.update(day=day, period=period, room=room_code, roomCode=room_code)
            if "room_code" in updated:
                updated["room_code"] = room_code
            room_row = next((r for r in available_rooms if str(r.get("code", "")).upper() == room_code), None)
            if room_row and room_row.get("id") is not None:
                updated["room_id"] = room_row["id"]
                for key, field in (("room_capacity","capacity"), ("room_type","room_type")):
                    if key in updated:
                        updated[key] = room_row.get(field)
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
        demand_actual = cls._actual_demand(repaired, max_practical_periods=effective_max_practical)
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

        _dyn_cal = bool(acceptance_context.get("allow_dynamic_calendar", False))
        checker = ConflictChecker(
            operating_days=acceptance_context.get("operating_days"),
            max_period=acceptance_context.get("max_period"),
            time_slots=time_slots,
            allow_dynamic_calendar=_dyn_cal,
        )
        expanded = cls._expanded_for_audit(repaired, max_practical_periods=effective_max_practical,
                                          context=acceptance_context)
        if not expanded:
            return cls._rejected("NOT_EVALUATED", "Could not expand candidate sessions for independent audit", entries, runtime)
        # Enrich room_type / room_capacity from authoritative room catalog when omitted on entry dicts
        _room_lookup: Dict[str, Dict[str, Any]] = {}
        for _rm in list(available_rooms or []) + list(acceptance_context.get("rooms") or []):
            if not isinstance(_rm, dict):
                continue
            for _rk in (_rm.get("code"), _rm.get("room_code"), _rm.get("id")):
                if _rk is not None and str(_rk).strip():
                    _room_lookup[str(_rk).strip().upper()] = _rm
        if _room_lookup:
            for _row in expanded:
                _rc = str(_row.get("room") or _row.get("roomCode") or _row.get("room_id") or "").strip().upper()
                _rmeta = _room_lookup.get(_rc)
                if _rmeta:
                    if not _row.get("room_type") and _rmeta.get("room_type"):
                        _row["room_type"] = _rmeta["room_type"]
                    if not _row.get("room_capacity") and _rmeta.get("capacity") is not None:
                        _row["room_capacity"] = _rmeta["capacity"]
        demand_ledger = matched_demand_ledger(expected_demand, demand_actual)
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
        from backend.solver.repair_pipeline import validate_repair
        gate = validate_repair(checker, repaired, original_entries=entries, required_demand=required_demand,
                               time_slots=time_slots, acceptance_context=acceptance_context)
        if gate["status"] != "VALIDATED":
            return cls._rejected(gate["status"], gate["reason"], entries, runtime)
        if stopped := interrupted():
            return stopped
        return {
            "actual_executed_solver": "LEARNED_LNS", "fallback_reason": None,
            "status": candidate_solver_status, "candidate_status": candidate_solver_status,
            "accepted": True, "validation_status": "VALIDATED", "persistence_status": "NOT_ATTEMPTED",
            "acceptance_reason": "Exact demand matched and every applicable independent hard rule passed",
            "hard_rules_summary": summary,
            "runtime_seconds": round(runtime, 3), "moved_count": moved,
            "total_entries": len(repaired), "entries": repaired,
        }
