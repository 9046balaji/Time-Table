"""Unified Progressive Repair Pipeline & Mandatory Acceptance Gate (NEW-59 / OE-05).

Provides ONE authoritative acceptance contract evaluated identically for every
repair engine (deterministic direct swap, ReAct, Graph of Thoughts, bounded
CP-SAT local repair, and Adaptive LNS):
1. Zero violations under the standalone ``independent_reference_validator``.
2. Exact demand preservation (every input session identity retained).
3. Locked/frozen assignment preservation (no unauthorized displacement).
4. Explicit disruption metrics & rejection reasons.

Progressive escalation levels:
- Level 1: Direct deterministic repair (caller-supplied fast swap / ReAct / GoT).
- Level 2: Bounded CP-SAT local repair (``LearnedLNSRepairSolver``).
- Level 3: Adaptive LNS multi-armed bandit (``RLAdaptiveLNS``).
- Level 4: Explicit escalation status (broader regeneration required).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Tuple

try:
    from backend.solver.independent_reference_validator import validate_schedule_independently
except ImportError:
    from solver.independent_reference_validator import validate_schedule_independently


@dataclass
class RepairAcceptanceResult:
    accepted: bool
    status: str  # "ACCEPTED" | "REJECTED"
    reason: str
    hard_violations: int
    entries_before: int
    entries_after: int
    displaced_count: int
    locked_violations: int
    validation_report: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "accepted": self.accepted,
            "status": self.status,
            "reason": self.reason,
            "hard_violations": self.hard_violations,
            "entries_before": self.entries_before,
            "entries_after": self.entries_after,
            "displaced_count": self.displaced_count,
            "locked_violations": self.locked_violations,
            "validation_report": self.validation_report,
        }


def _slot_coord(entry: Mapping[str, Any]) -> Tuple[str, Any, str]:
    return (
        str(entry.get("day") or "").strip().upper(),
        entry.get("period"),
        str(entry.get("room") or entry.get("room_code") or entry.get("roomCode") or "").strip().upper(),
    )


class RepairAcceptanceGate:
    """Single mandatory acceptance gate shared by ALL repair engines."""

    @staticmethod
    def evaluate(
        *,
        original_entries: List[Dict[str, Any]],
        candidate_entries: List[Dict[str, Any]],
        locked_entry_ids: Optional[Set[str]] = None,
        sections: Iterable[Mapping[str, Any]] = (),
        rooms: Iterable[Mapping[str, Any]] = (),
        time_slots: Iterable[Mapping[str, Any]] = (),
        section_subjects: Iterable[Mapping[str, Any]] = (),
        subject_profiles: Optional[Mapping[Any, Any]] = None,
        section_batches: Optional[Mapping[Any, Any]] = None,
        operating_days: Optional[Iterable[str]] = None,
        max_period: Optional[int] = None,
        max_displacement: Optional[int] = None,
        unavailable_faculty_days: Iterable[Tuple[str, str]] = (),
    ) -> RepairAcceptanceResult:
        locked = {str(x) for x in (locked_entry_ids or set())}
        orig_by_id = {str(e.get("id")): e for e in original_entries if e.get("id") is not None}
        cand_by_id = {str(e.get("id")): e for e in candidate_entries if e.get("id") is not None}

        if len(candidate_entries) != len(original_entries):
            return RepairAcceptanceResult(
                accepted=False,
                status="REJECTED",
                reason=f"ENTRY_COUNT_MISMATCH: expected {len(original_entries)}, got {len(candidate_entries)}",
                hard_violations=0,
                entries_before=len(original_entries),
                entries_after=len(candidate_entries),
                displaced_count=0,
                locked_violations=0,
                validation_report={},
            )

        # A positional fallback cannot prove the identity of a locked assignment.
        # Require a unique ID on each side and compare the entire locked record.
        locked_violations = 0
        if locked:
            from collections import Counter

            before = Counter(str(e["id"]) for e in original_entries if e.get("id") is not None)
            after = Counter(str(e["id"]) for e in candidate_entries if e.get("id") is not None)
            locked_violations = sum(
                not eid.strip() or before[eid] != 1 or after[eid] != 1
                or orig_by_id[eid] != cand_by_id[eid]
                for eid in locked
            )
        displaced = 0
        if orig_by_id and cand_by_id and set(orig_by_id.keys()) == set(cand_by_id.keys()):
            for eid, orig in orig_by_id.items():
                cand = cand_by_id[eid]
                if _slot_coord(orig) != _slot_coord(cand):
                    displaced += 1
        else:
            for orig, cand in zip(original_entries, candidate_entries):
                if _slot_coord(orig) != _slot_coord(cand):
                    displaced += 1

        if locked_violations > 0:
            return RepairAcceptanceResult(
                accepted=False,
                status="REJECTED",
                reason=f"LOCKED_ENTRY_MODIFIED: {locked_violations} locked assignment(s) changed or unverified",
                hard_violations=0,
                entries_before=len(original_entries),
                entries_after=len(candidate_entries),
                displaced_count=displaced,
                locked_violations=locked_violations,
                validation_report={},
            )

        if max_displacement is not None and displaced > int(max_displacement):
            return RepairAcceptanceResult(
                accepted=False,
                status="REJECTED",
                reason=f"DISPLACEMENT_LIMIT_EXCEEDED: {displaced} > {max_displacement}",
                hard_violations=0,
                entries_before=len(original_entries),
                entries_after=len(candidate_entries),
                displaced_count=displaced,
                locked_violations=0,
                validation_report={},
            )

        val = validate_schedule_independently(
            candidate_entries,
            sections=sections,
            rooms=rooms,
            time_slots=time_slots,
            section_subjects=section_subjects,
            subject_profiles=subject_profiles,
            section_batches=section_batches,
            operating_days=operating_days,
            max_period=max_period,
            unavailable_faculty_days=unavailable_faculty_days,
        )
        if not val.valid:
            return RepairAcceptanceResult(
                accepted=False,
                status="REJECTED",
                reason=f"INDEPENDENT_VALIDATION_FAILED: {val.total_violations} violation(s) {dict(val.to_dict()['violation_counts'])}",
                hard_violations=val.total_violations,
                entries_before=len(original_entries),
                entries_after=len(candidate_entries),
                displaced_count=displaced,
                locked_violations=0,
                validation_report=val.to_dict(),
            )

        return RepairAcceptanceResult(
            accepted=True,
            status="ACCEPTED",
            reason="PASSED_MANDATORY_ACCEPTANCE_GATE",
            hard_violations=0,
            entries_before=len(original_entries),
            entries_after=len(candidate_entries),
            displaced_count=displaced,
            locked_violations=0,
            validation_report=val.to_dict(),
        )


class UnifiedRepairPipeline:
    """Executes progressive repair levels under one shared RepairAcceptanceGate."""

    @staticmethod
    def run(
        *,
        original_entries: List[Dict[str, Any]],
        levels: List[Tuple[str, Callable[[], List[Dict[str, Any]]]]],
        locked_entry_ids: Optional[Set[str]] = None,
        validation_kwargs: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        vkw = dict(validation_kwargs or {})
        for key in ("unavailable_faculty_days", "sections", "rooms", "time_slots", "section_subjects", "operating_days"):
            if vkw.get(key) is not None:
                vkw[key] = deepcopy(tuple(vkw[key]))
        baseline = deepcopy(original_entries)
        frozen_locks = set(locked_entry_ids or ())
        attempts: List[Dict[str, Any]] = []
        for level_name, repair_fn in levels:
            try:
                candidate = repair_fn()
            except Exception as exc:
                attempts.append({"level": level_name, "status": "ERROR", "reason": f"{type(exc).__name__}: {exc}"})
                continue
            if not candidate:
                attempts.append({"level": level_name, "status": "REJECTED", "reason": "EMPTY_CANDIDATE"})
                continue
            acc = RepairAcceptanceGate.evaluate(
                original_entries=baseline,
                candidate_entries=candidate,
                locked_entry_ids=frozen_locks,
                **vkw,
            )
            attempts.append({"level": level_name, **acc.to_dict()})
            if acc.accepted:
                return {
                    "status": "REPAIRED",
                    "accepted_level": level_name,
                    "entries": candidate,
                    "acceptance": acc.to_dict(),
                    "attempts": attempts,
                }
        return {
            "status": "ESCALATE_REGENERATION",
            "accepted_level": None,
            "entries": [],
            "acceptance": None,
            "attempts": attempts,
        }


@dataclass(frozen=True)
class RepairInputs:
    """One invocation's authoritative input. Never serialize this as workflow state."""
    time_slots: list
    required_demand: dict
    acceptance_context: dict

    def kwargs(self):
        return dict(time_slots=self.time_slots, required_demand=self.required_demand,
                    acceptance_context=self.acceptance_context)

    def remaining(self):
        import time
        return max(0.0, self.acceptance_context.get("deadline_monotonic", float("inf")) - time.monotonic())

    def occupied_rows(self, entries):
        spans = self.acceptance_context.get("period_rows", {})
        return [dict(e, span_periods=1) if str(e.get("id")) in spans else e for e in entries]

    def check(self, original, candidate):
        from backend.solver.conflict_checker import ConflictChecker
        from backend.solver.repair_resources import accessibility_pair
        ctx = self.acceptance_context
        rooms_by_code = {str(r.get("code")).strip().upper(): r for r in (ctx.get("rooms") or ()) if r.get("code")}
        for row in candidate:
            rm = rooms_by_code.get(str(row.get("room") or "").strip().upper())
            if rm is not None:
                req_acc, is_acc = accessibility_pair(row, rm, ctx)
                if req_acc and is_acc is not True:
                    return dict(status="REJECTED", reason="ACCESSIBILITY_VIOLATION", accepted=False)
        checker = ConflictChecker(time_slots=self.time_slots, operating_days=ctx.get("operating_days"),
                                  max_period=ctx.get("max_period"))
        if any(e.get("span_periods") != span for e in candidate
               if (span := self.acceptance_context.get("period_rows", {}).get(str(e.get("id")))) is not None):
            return {"status":"REJECTED","reason":"Changed persisted session duration"}
        cancel = ctx.get("cancel_check")
        if not self.remaining() or (callable(cancel) and cancel()):
            return {"status": "NOT_EVALUATED", "reason": "Repair deadline exhausted or cancelled"}
        result = validate_repair(checker, self.occupied_rows(candidate), original_entries=self.occupied_rows(original), **self.kwargs())
        if not self.remaining() or (callable(cancel) and cancel()):
            return {"status": "NOT_EVALUATED", "reason": "Repair deadline exhausted or cancelled"}
        return result

    def outage(self, original, rooms):
        """Repair the whole outage atomically using persisted span semantics."""
        ctx = self.acceptance_context
        bad = {str(code).strip().upper() for code in ctx.get("unavailable_rooms", ())}
        affected = {str(e["id"]) for e in original
                    if str(e.get("room") or e.get("roomCode") or "").strip().upper() in bad}
        if not affected:
            return None
        if not self.time_slots or not self.required_demand or not ctx.get("approved_policy_snapshot") or "locked_entry_ids" not in ctx:
            return dict(accepted=False,status="NOT_EVALUATED",validation_status="NOT_EVALUATED",
                        acceptance_reason="Incomplete outage context",entries=original)
        if affected.intersection(map(str,ctx.get("locked_entry_ids", ()))):
            return dict(accepted=False, status="REJECTED", validation_status="REJECTED",
                        acceptance_reason="Locked outage", entries=original)
        available = [r for r in rooms if str(r.get("code")).strip().upper() not in bad]
        # Prefer a same-time whole-room substitution. The independent gate
        # checks the complete timetable, including cross-shift occupancy.
        from backend.solver.repair_resources import accessibility_pair, physical_venue_allowed
        sizes = {str(s["id"]):s.get("strength") or s.get("student_count")
                 for s in ctx.get("sections", ())}
        targets = [e for e in original if str(e["id"]) in affected]
        if len(bad) == 1 and sizes:
            cells = {(e["day"],e["period"]) for e in targets}
            busy = {e.get("room") for e in original if (e["day"],e["period"]) in cells}
            for room in sorted(available,key=lambda r:str(r.get("code"))):
                if not self.remaining():
                    break
                code = room.get("code")
                if not code or code in busy or not room.get("is_available",True) or not room.get("id"):
                    continue
                if not all(
                    (lambda req_acc, is_acc: physical_venue_allowed(
                        e.get("entry_type"), room.get("room_type"), code,
                        e.get("subject_code"), capacity=room.get("capacity"),
                        enrollment=sizes.get(str(e["section_id"])),
                        requires_accessible=req_acc, is_accessible=is_acc,
                    ))(*accessibility_pair(e, room, ctx))
                    for e in targets
                ):
                    continue
                candidate = [dict(e) for e in original]
                for e in candidate:
                    if str(e["id"]) in affected:
                        e.update(room=code,room_id=room["id"])
                        for k,v in (("room_code",code),("roomCode",code),("room_type",room.get("room_type")),
                                    ("room_capacity",room.get("capacity"))):
                            if k in e:
                                e[k]=v
                if self.check(original,candidate)["status"]=="VALIDATED":
                    return dict(status="FEASIBLE",accepted=True,validation_status="VALIDATED",
                                entries=candidate,actual_executed_solver="DIRECT_REPLACEMENT")
                break
        # A room may have different substitutes at different times. Keep
        # all period rows of a practical together during the exchange.
        if sizes and self.remaining():
            taken = {}
            for e in original:
                taken.setdefault((e["day"],e["period"]),set()).add(e.get("room"))
            groups = {}
            for e in targets:
                key = (e["section_id"],e["subject_id"],e["day"],e["entry_type"],e["room"])
                groups.setdefault(key,[]).append(e)
            choices = {}
            for group in sorted(groups.values(), key=len, reverse=True):
                cells = [(e["day"],e["period"]) for e in group]
                row = group[0]
                for room in sorted(available,key=lambda r:str(r.get("code"))):
                    code = room.get("code")
                    req_acc, is_acc = accessibility_pair(row, room, ctx)
                    if (not code or not room.get("id") or not room.get("is_available",True)
                            or any(code in taken[cell] for cell in cells)
                            or not physical_venue_allowed(row["entry_type"],room.get("room_type"),code,
                                row.get("subject_code"),capacity=room.get("capacity"),
                                enrollment=sizes.get(str(row["section_id"])),
                                requires_accessible=req_acc, is_accessible=is_acc)):
                        continue
                    for e,cell in zip(group,cells):
                        taken[cell].add(code)
                        choices[str(e["id"])] = room
                    break
            if set(choices)==affected:
                candidate = [dict(e) for e in original]
                for e in candidate:
                    room = choices.get(str(e["id"]))
                    if room:
                        e.update(room=room["code"],room_id=room["id"])
                        for k,v in (("room_code",room["code"]),("roomCode",room["code"]),
                                    ("room_type",room.get("room_type")),("room_capacity",room.get("capacity"))):
                            if k in e:
                                e[k]=v
                if self.check(original,candidate)["status"]=="VALIDATED":
                    return dict(status="FEASIBLE",accepted=True,validation_status="VALIDATED",
                                entries=candidate,actual_executed_solver="DIRECT_REPLACEMENT")
        result = self.propose(original, affected, available, max_search_seconds=10)
        if not result.get("accepted"):
            result["entries"] = original
        return result

    def propose(self, original, unfrozen, rooms, *, deadline_monotonic=None, max_search_seconds=4.0):
        import time
        def remaining():
            return min(self.remaining(), deadline_monotonic - time.monotonic()
                       if deadline_monotonic is not None else float("inf"))
        from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as lns
        ctx = self.acceptance_context
        movable = {str(i) for i in unfrozen} - set(ctx["locked_entry_ids"])
        available = [r for r in rooms if r.get("code") not in ctx.get("unavailable_rooms", ())]
        available = [r for r in available if r.get("is_available", True)
                     and str(r.get("room_type", "")).lower() != "virtual_room"]
        if not movable or remaining() <= 0:
            return dict(accepted=False, status="NOT_EVALUATED", entries=original)
        result = lns.solve_bounded_local_repair(
            all_entries=self.occupied_rows(original), unfrozen_slot_ids=movable, available_rooms=available,
            timeout_seconds=min(max_search_seconds, remaining()), **self.kwargs())
        spans = ctx.get("period_rows", {})
        result["entries"] = [dict(e, span_periods=spans[str(e["id"])]) if str(e["id"]) in spans else e
                             for e in result.get("entries", original)]
        if lns.is_accepted_repair(result):
            gate = self.check(original, result["entries"])
            if gate["status"] != "VALIDATED":
                result.update(accepted=False, validation_status=gate["status"],
                              status=gate["status"], acceptance_reason=gate["reason"])
        return result


def check_repair_scope(context, original, candidate):
    """Validate version-bound resources before computing any success or reward."""
    import time
    tenant = context.get("institution_id")
    policy = context.get("approved_policy_snapshot")
    if type(tenant) is not int or tenant <= 0 or not getattr(policy, "policy_sha256", None):
        return {"status": "NOT_EVALUATED", "reason": "Missing tenant or approved policy"}
    if policy.institution_id != tenant or policy.academic_year_id != context.get("academic_year_id"):
        return {"status": "REJECTED", "reason": "Policy scope mismatch"}
    if time.monotonic() >= context.get("deadline_monotonic", float("inf")):
        return {"status": "NOT_EVALUATED", "reason": "Repair deadline exhausted"}
    baseline = {str(e.get("id")):e for e in original}
    if len(baseline) != len(original) or "None" in baseline or len(candidate) != len(original):
        return {"status": "REJECTED", "reason": "Invalid repair identity"}
    if set(baseline) != {str(e.get("id")) for e in candidate}:
        return {"status": "REJECTED", "reason": "Changed repair identity"}
    rooms = {r["code"]:r.get("id") for r in context.get("rooms", ()) if r.get("is_available", True)}
    for e in candidate:
        old = baseline[str(e["id"])]
        if e.get("institution_id") != tenant or old.get("institution_id") != tenant:
            return {"status": "REJECTED", "reason": "Foreign timetable entry"}
        if any(e.get(k) != old.get(k) for k in ("section_id", "subject_id", "entry_type", "faculty_ids", "version_token")):
            return {"status": "REJECTED", "reason": "Unauthorized assignment change"}
        room = e.get("room") or e.get("roomCode")
        if any(lock["day"] == e["day"] and lock["target_year_level"] in (
                None, context["section_years_by_id"][e["section_id"]])
               and e["period"] <= lock["period"] < e["period"] + int(e.get("span_periods") or 1)
               for lock in context.get("slot_locks", ())) and old != e:
            return {"status": "REJECTED", "reason": "Protected institutional slot"}
        virtual = context.get("virtual_assignments", {}).get(str(e["id"]))
        if virtual and (virtual != (room, e.get("room_id")) or old != e):
            return {"status":"REJECTED","reason":"Changed virtual assignment"}
        if room and ((room not in rooms and not virtual) or room in context.get("unavailable_rooms", ())):
            return {"status": "REJECTED", "reason": "Room unavailable"}
        if room and not virtual and e.get("room_id") is not None and rooms.get(room) != e["room_id"]:
            return {"status": "REJECTED", "reason": "Room identity mismatch"}
        if str(e["id"]) in {str(i) for i in context.get("locked_entry_ids", ())} and old != e:
            return {"status": "REJECTED", "reason": "Locked assignment modified"}
        for fid in e.get("faculty_ids") or ():
            availability = context.get("faculty_availability", {})
            if str(fid) not in availability:
                return {"status": "NOT_EVALUATED", "reason": "Missing faculty record"}
            rules = availability[str(fid)] or {}
            if rules.get("schema_version") == 2:
                scope = f"{policy.academic_year_id}:{e.get('slot_shift_code') or e.get('shift_id')}"
                rules = rules.get("scoped", {}).get(scope, rules.get("global", {}))
            day = rules.get(e["day"])
            if day is None:
                continue
            for p in range(e["period"], e["period"] + int(e.get("span_periods") or 1)):
                if isinstance(day, (list, set)) and p in day:
                    continue
                if isinstance(day, dict) and day.get(str(p), day.get(p)) not in ("UNAVAILABLE", False):
                    continue
                return {"status": "REJECTED", "reason": "Faculty unavailable"}
    return None


def validate_repair(
    checker: Any,
    schedule: List[Dict[str, Any]],
    *,
    original_entries: List[Dict[str, Any]],
    required_demand: Optional[Dict[Any, Any]],
    time_slots: Optional[List[Dict[str, Any]]],
    acceptance_context: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fail-closed exact-demand and independent hard-rule acceptance gate."""
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
    if not required_demand or not time_slots or not acceptance_context:
        return {"status": "NOT_EVALUATED", "reason": "Exact demand, tenant time-slot calendar, and independent hard-rule context are required"}
    try:
        scope_error = check_repair_scope(acceptance_context, original_entries, schedule)
        if scope_error:
            return scope_error
        raw_max_practical = (
            acceptance_context.get("max_practical_periods", 2)
            if isinstance(acceptance_context, dict)
            else 2
        )
        if type(raw_max_practical) is not int or raw_max_practical < 1 or raw_max_practical > 12:
            return {"status": "NOT_EVALUATED", "reason": "Configured max_practical_periods must be an integer between 1 and 12"}
        effective_max_practical = raw_max_practical
        expected = LearnedLNSRepairSolver._expected_demand(required_demand)
        actual = LearnedLNSRepairSolver._actual_demand(schedule, max_practical_periods=effective_max_practical)
        if expected is None:
            return {"status": "NOT_EVALUATED", "reason": "Exact required demand is malformed"}
        if actual != expected:
            return {"status": "REJECTED", "reason": "Candidate does not match exact section/subject/component demand"}

        calendar, calendar_error = LearnedLNSRepairSolver._calendar(time_slots)
        if calendar_error:
            return {"status": "NOT_EVALUATED", "reason": calendar_error}
        absences = LearnedLNSRepairSolver._absence_index(acceptance_context)
        for entry in schedule:
            day = LearnedLNSRepairSolver._day(entry.get("day"))
            if any((day, key) in absences for key in LearnedLNSRepairSolver._faculty_keys(entry)):
                return {"status": "REJECTED", "reason": "Candidate violates a faculty absence"}
            period = entry.get("period")
            span = LearnedLNSRepairSolver._span(entry, max_practical_periods=effective_max_practical)
            if day not in LearnedLNSRepairSolver.DAYS or type(period) is not int or span is None:
                return {"status": "REJECTED", "reason": "Candidate contains an invalid calendar coordinate or session span"}
            for occupied_period in range(period, period + span):
                if (day, occupied_period) not in calendar:
                    return {
                        "status": "REJECTED",
                        "reason": (
                            "Candidate occupies a period absent from or blocked by the supplied tenant calendar: "
                            f"{day} P{occupied_period}"
                        ),
                    }

        expanded = LearnedLNSRepairSolver._expanded_for_audit(
            schedule, max_practical_periods=effective_max_practical, context=acceptance_context)
        if not expanded:
            return {"status": "NOT_EVALUATED", "reason": "Candidate sessions could not be expanded for independent audit"}
        from backend.solver.repair_resources import matched_demand_ledger
        ledger = matched_demand_ledger(expected, actual)
        independent = RepairAcceptanceGate.evaluate(
            original_entries=original_entries, candidate_entries=schedule, time_slots=time_slots,
            **{k: acceptance_context[k] for k in (
                "locked_entry_ids", "max_displacement", "sections", "rooms", "section_subjects",
                "subject_profiles", "section_batches", "operating_days", "max_period",
                "unavailable_faculty_days",
            ) if k in acceptance_context},
        )
        if not independent.accepted:
            return {"status": "REJECTED", "reason": independent.reason}
        matrix = checker.generate_constraint_satisfaction_matrix(
            expanded,
            demand_ledger=ledger,
            context={**acceptance_context, "time_slots": time_slots},
        )
        rules = [rule for rule in matrix.get("rules", {}).values() if rule.get("category") == "HARD"]
        summary = matrix.get("hard_rules_summary", {})
        if not matrix.get("is_valid") or not rules or any(
            rule.get("status") not in {"PASS", "NOT_APPLICABLE"} for rule in rules
        ):
            unknown = summary.get("not_evaluated", 0) or summary.get("partial", 0)
            status = "NOT_EVALUATED" if unknown and not summary.get("failed", 0) else "REJECTED"
            return {"status": status, "reason": "Independent hard-rule matrix did not pass every applicable rule"}
        return {"status": "VALIDATED", "reason": "Exact demand matched and every applicable independent hard rule passed"}
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Repair acceptance evaluation failed")
        return {"status": "NOT_EVALUATED", "reason": "Candidate acceptance evaluator failed"}
