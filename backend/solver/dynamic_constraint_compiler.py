"""Universal Dynamic Constraint Compiler & Pre-Flight Feasibility Engine (Phase 4)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

CANONICAL_WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
GULF_WEEKDAYS = ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")
_DAY_ALIASES = {
    "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
    "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
}


def _canon_day(raw: Any) -> str:
    tok = str(raw or "").strip().upper()
    return _DAY_ALIASES.get(tok, tok[:3])


def _parse_minutes(raw: Any) -> Optional[int]:
    if isinstance(raw, time):
        return raw.hour * 60 + raw.minute
    if isinstance(raw, str):
        parts = raw.strip().split(":")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return int(parts[0]) * 60 + int(parts[1])
    return None


def _positive_recorded_integer(value: Any) -> Optional[int]:
    """Parse a configured positive seat count without manufacturing a default."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    if isinstance(value, str) and value.strip().isdecimal():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


@dataclass(frozen=True)
class TimeGridTopology:
    """Derived calendar topology separating teaching periods from break boundaries."""

    operating_days: Tuple[str, ...]
    max_period: int
    usable_teaching_slots: List[Dict[str, Any]]
    blocked_intervals: List[Dict[str, Any]]
    slot_by_day_period: Dict[Tuple[str, int], Any]
    usable_periods_by_day: Dict[str, Set[int]]
    coordinate_span_by_day_period: Dict[Tuple[str, int], int]
    break_guard_pairs_by_day: Dict[str, Set[Tuple[int, int]]]
    break_guard_pairs: Set[Tuple[int, int]]

    def valid_lab_starts_by_day(self, span: int = 2) -> Dict[str, List[int]]:
        """Return legal starting periods on each operating day that do not cross breaks."""
        out: Dict[str, List[int]] = {}
        eff_span = max(1, span)
        for day in self.operating_days:
            periods = self.usable_periods_by_day.get(day, set())
            guards = self.break_guard_pairs_by_day.get(day, set())
            starts: List[int] = []
            for p in sorted(periods):
                coordinate_span = self.coordinate_span_by_day_period.get((day, p), 1)
                if eff_span == 1:
                    if coordinate_span == 1:
                        starts.append(p)
                    continue
                if coordinate_span == eff_span:
                    starts.append(p)
                    continue
                if coordinate_span != 1:
                    continue
                ok = True
                for offset in range(eff_span - 1):
                    p_cur = p + offset
                    p_next = p_cur + 1
                    if p_next not in periods or (p_cur, p_next) in guards:
                        ok = False
                        break
                if ok:
                    starts.append(p)
            out[day] = starts
        return out

    def consecutive_windows_by_day(self, span: int = 3) -> Dict[str, List[Tuple[int, ...]]]:
        """Return period windows that are numerically adjacent and cross no break boundary."""
        width = max(1, int(span))
        out: Dict[str, List[Tuple[int, ...]]] = {}
        for day in self.operating_days:
            periods = self.usable_periods_by_day.get(day, set())
            guards = self.break_guard_pairs_by_day.get(day, set())
            windows: List[Tuple[int, ...]] = []
            for start in sorted(periods):
                coordinate_span = self.coordinate_span_by_day_period.get((day, start), 1)
                if coordinate_span == width:
                    windows.append(tuple(start + offset for offset in range(width)))
                    continue
                if coordinate_span != 1:
                    continue
                window = tuple(start + offset for offset in range(width))
                if any(period not in periods for period in window):
                    continue
                if any((window[idx], window[idx + 1]) in guards for idx in range(width - 1)):
                    continue
                windows.append(window)
            out[day] = windows
        return out

    def fatigue_windows_by_day(self, span: int = 4, major_break_minutes: int = 30) -> Dict[str, List[Tuple[int, ...]]]:
        """Return contiguous teaching-period windows split only by major breaks (e.g. lunch >= 30m).

        Short tea/passing breaks (< major_break_minutes) do NOT reset faculty fatigue, matching
        ConflictChecker's HC-10 consecutive-teaching audit. Falls back to break_guard_pairs when
        slot clock timestamps are unavailable.
        """
        width = max(1, int(span))
        slot_times: Dict[Tuple[str, int], Tuple[int, int]] = {}
        for slot in self.usable_teaching_slots:
            day = _canon_day(slot.get("day"))
            raw_p = slot.get("period")
            if isinstance(raw_p, bool) or raw_p is None:
                continue
            try:
                p = int(raw_p)
            except (TypeError, ValueError):
                continue
            st = _parse_minutes(slot.get("start_time"))
            en = _parse_minutes(slot.get("end_time"))
            if st is not None and en is not None and en > st:
                slot_times[(day, p)] = (st, en)

        if not slot_times:
            return self.consecutive_windows_by_day(span=width)

        out: Dict[str, List[Tuple[int, ...]]] = {}
        for day in self.operating_days:
            periods = sorted(self.usable_periods_by_day.get(day, set()))
            guards = self.break_guard_pairs_by_day.get(day, set())
            windows: List[Tuple[int, ...]] = []
            for start in periods:
                window = tuple(start + offset for offset in range(width))
                if any(p not in self.usable_periods_by_day.get(day, set()) for p in window):
                    continue
                crosses_major_break = False
                for idx in range(width - 1):
                    p_cur, p_next = window[idx], window[idx + 1]
                    t_cur = slot_times.get((day, p_cur))
                    t_next = slot_times.get((day, p_next))
                    if t_cur is not None and t_next is not None:
                        if (t_next[0] - t_cur[1]) >= major_break_minutes:
                            crosses_major_break = True
                            break
                    elif (p_cur, p_next) in guards:
                        crosses_major_break = True
                        break
                if not crosses_major_break:
                    windows.append(window)
            out[day] = windows
        return out

    def valid_lab_starts_union(self, span: int = 2) -> Set[int]:
        union: Set[int] = set()
        for starts in self.valid_lab_starts_by_day(span=span).values():
            union.update(starts)
        return union

    def is_valid_span(self, day: str, start_period: int, span: int = 2) -> bool:
        d = _canon_day(day)
        eff_span = max(1, span)
        periods = self.usable_periods_by_day.get(d, set())
        guards = self.break_guard_pairs_by_day.get(d, set())
        if start_period not in periods:
            return False
        coordinate_span = self.coordinate_span_by_day_period.get((d, start_period), 1)
        if coordinate_span > 1:
            return coordinate_span == eff_span
        for offset in range(eff_span - 1):
            p_cur = start_period + offset
            p_next = p_cur + 1
            if p_next not in periods or (p_cur, p_next) in guards:
                return False
        return True

    def time_slot_ids_for_span(self, day: str, start_period: int, span: int = 1) -> List[Any]:
        """Return persisted slot IDs for one activity span.

        A composite calendar row (for example P1-P2 with a single 120-minute
        clock interval) has one persisted slot ID even though an activity
        occupies multiple logical coordinates. Ordinary spans still require
        one persisted row per adjacent period.
        """
        d = _canon_day(day)
        eff_span = max(1, int(span))
        if not self.is_valid_span(d, start_period, span=eff_span):
            return []
        start_key = (d, start_period)
        start_id = self.slot_by_day_period.get(start_key)
        if start_id is None:
            return []
        coordinate_span = self.coordinate_span_by_day_period.get(start_key, 1)
        if coordinate_span > 1:
            return [start_id] if coordinate_span == eff_span else []
        ids = [self.slot_by_day_period.get((d, p)) for p in range(start_period, start_period + eff_span)]
        return ids if all(slot_id is not None for slot_id in ids) else []

    @classmethod
    def from_time_slots(
        cls,
        time_slots: Sequence[Dict[str, Any]],
        working_days: Optional[Sequence[str]] = None,
        break_gap_threshold_minutes: int = 10,
    ) -> "TimeGridTopology":
        usable: List[Dict[str, Any]] = []
        blocked: List[Dict[str, Any]] = []
        present_days: Set[str] = set()
        slot_by_dp: Dict[Tuple[str, int], Any] = {}
        usable_periods_by_day: Dict[str, Set[int]] = defaultdict(set)
        coordinate_span_by_day_period: Dict[Tuple[str, int], int] = {}
        logical_coordinates: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
        times_by_dp: Dict[Tuple[str, int], Tuple[int, int]] = {}
        blocked_windows_by_day: Dict[str, List[Tuple[int, int]]] = defaultdict(list)

        max_p = 0
        for row in time_slots or ():
            day = _canon_day(row.get("day"))
            if day not in CANONICAL_WEEKDAYS:
                continue
            present_days.add(day)
            raw_p = row.get("period")
            period_int = int(raw_p) if isinstance(raw_p, (int, float)) and not isinstance(raw_p, bool) else None
            is_blk = bool(row.get("is_blocked", False))
            label_up = str(row.get("slot_label") or row.get("slot_name") or "").strip().upper()
            s_min = _parse_minutes(row.get("start_time"))
            if s_min is None and isinstance(row.get("start_minutes"), int):
                s_min = int(row["start_minutes"])
            e_min = _parse_minutes(row.get("end_time"))
            if e_min is None and isinstance(row.get("end_minutes"), int):
                e_min = int(row["end_minutes"])

            is_break_label = any(k in label_up for k in ("BREAK", "LUNCH", "PRAYER", "MEAL", "ASSEMBLY"))
            if is_blk or period_int is None or period_int <= 0 or is_break_label:
                blocked.append(dict(row))
                if s_min is not None and e_min is not None and e_min > s_min:
                    blocked_windows_by_day[day].append((s_min, e_min))
                continue

            raw_coordinate_span = row.get("coordinate_span", 1)
            if isinstance(raw_coordinate_span, bool):
                raise ValueError("Calendar coordinate_span must be an integer from 1 to 16")
            try:
                coordinate_span = int(raw_coordinate_span)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Calendar coordinate_span must be an integer from 1 to 16") from exc
            if str(raw_coordinate_span).strip() not in {str(coordinate_span), f"{coordinate_span}.0"} or not 1 <= coordinate_span <= 16:
                raise ValueError("Calendar coordinate_span must be an integer from 1 to 16")
            if period_int + coordinate_span - 1 > 16:
                raise ValueError(f"Calendar coordinate span at {day} P{period_int} exceeds P16")
            occupied_coordinates = set(range(period_int, period_int + coordinate_span))
            logical_coordinate_scope = (
                str(row.get("shift_id") or row.get("shift_code") or "REGULAR").strip().upper(),
                day,
            )
            if occupied_coordinates & logical_coordinates[logical_coordinate_scope]:
                raise ValueError(f"Overlapping logical teaching coordinates on {day} at P{period_int}")
            logical_coordinates[logical_coordinate_scope].update(occupied_coordinates)

            max_p = max(max_p, period_int + coordinate_span - 1)
            usable.append(dict(row))
            slot_by_dp[(day, period_int)] = row.get("id", f"{day}_{period_int}")
            usable_periods_by_day[day].add(period_int)
            coordinate_span_by_day_period[(day, period_int)] = coordinate_span
            if s_min is not None and e_min is not None and e_min > s_min:
                times_by_dp[(day, period_int)] = (s_min, e_min)

        if working_days:
            ordered = tuple(_canon_day(d) for d in working_days if _canon_day(d) in CANONICAL_WEEKDAYS)
            operating_days = ordered or CANONICAL_WEEKDAYS[:6]
        else:
            ref_order = GULF_WEEKDAYS if ("SUN" in present_days and "SAT" not in present_days) else CANONICAL_WEEKDAYS
            operating_days = tuple(d for d in ref_order if d in present_days) or CANONICAL_WEEKDAYS[:6]

        guards_by_day: Dict[str, Set[Tuple[int, int]]] = defaultdict(set)
        union_guards: Set[Tuple[int, int]] = set()
        has_any_clock_info = bool(times_by_dp or any(blocked_windows_by_day.values()))

        for day in operating_days:
            periods = sorted(usable_periods_by_day.get(day, set()))
            blk_wins = blocked_windows_by_day.get(day, [])
            for idx in range(len(periods) - 1):
                p1 = periods[idx]
                p2 = periods[idx + 1]
                if p2 != p1 + 1:
                    guards_by_day[day].add((p1, p1 + 1))
                    continue
                t1 = times_by_dp.get((day, p1))
                t2 = times_by_dp.get((day, p2))
                if t1 is not None and t2 is not None:
                    _, end1 = t1
                    start2, _ = t2
                    gap = start2 - end1
                    crossed_blocked = any(
                        b_start >= end1 and b_end <= start2 and (b_end - b_start) > 0
                        for b_start, b_end in blk_wins
                    )
                    if crossed_blocked or gap >= break_gap_threshold_minutes:
                        guards_by_day[day].add((p1, p2))
            union_guards.update(guards_by_day[day])

        # Preserve historical VFSTR 6x8 break boundaries only if caller supplied
        # synthetic slots without clock timings and without any custom break rows.
        if not has_any_clock_info and max_p == 8 and set(operating_days) <= set(CANONICAL_WEEKDAYS[:6]):
            for day in operating_days:
                for pair in ((2, 3), (5, 6)):
                    guards_by_day[day].add(pair)
                    union_guards.add(pair)

        return cls(
            operating_days=operating_days,
            max_period=max(max_p, 1),
            usable_teaching_slots=usable,
            blocked_intervals=blocked,
            slot_by_day_period=slot_by_dp,
            usable_periods_by_day=dict(usable_periods_by_day),
            coordinate_span_by_day_period=coordinate_span_by_day_period,
            break_guard_pairs_by_day=dict(guards_by_day),
            break_guard_pairs=union_guards,
        )


def is_room_eligible_for_profile(
    *,
    section_id: Any,
    section_record_id: Any = None,
    subject_id: Any,
    room: Dict[str, Any],
    section_strength: int,
    room_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    section_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    subject_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    section_batches: Optional[Dict[Any, List[Dict[str, Any]]]] = None,
    raw_subject_id: Any = None,
) -> bool:
    """Enforce Phase 3 shift isolation, required equipment tags, and sub-batch sizing."""
    r_id = room.get("id")
    r_cap = _positive_recorded_integer(room.get("capacity"))
    effective_section_strength = _positive_recorded_integer(section_strength)
    if r_cap is None or effective_section_strength is None:
        return False
    r_prof = (room_profiles or {}).get(r_id) or {}
    s_prof = _section_profile_for(section_id, section_profiles, section_record_id)
    sub_key = raw_subject_id if raw_subject_id is not None else subject_id
    sub_prof = (subject_profiles or {}).get(sub_key) or (subject_profiles or {}).get(subject_id) or {}

    # 1. Shift restriction check
    sec_shift = str(s_prof.get("shift_code") or "").strip().upper()
    allowed_shifts = r_prof.get("allowed_shift_codes")
    if sec_shift and isinstance(allowed_shifts, list) and allowed_shifts:
        norm_shifts = {str(s).strip().upper() for s in allowed_shifts if str(s).strip()}
        if norm_shifts and sec_shift not in norm_shifts:
            return False

    # 2. Required equipment tags subset check (case-insensitive)
    req_tags = {
        str(t).strip().upper()
        for t in (sub_prof.get("required_equipment_tags") or [])
        if str(t).strip()
    }
    if req_tags:
        avail_tags = {
            str(t).strip().upper()
            for t in (r_prof.get("equipment_tags") or [])
            if str(t).strip()
        }
        if bool(room.get("gpu_capable", False)) or str(room.get("room_type", "")).lower() == "gpu_lab":
            avail_tags.add("GPU")
        if not req_tags.issubset(avail_tags):
            return False

    # 3. Sub-batch adjusted room capacity
    effective_needed_seats = effective_section_strength
    if sub_prof.get("lab_batch_required"):
        batches = (section_batches or {}).get(section_id) or []
        if batches:
            batch_counts = [
                count for batch in batches
                if (count := _positive_recorded_integer(batch.get("student_count"))) is not None
            ]
            effective_needed_seats = max(batch_counts) if batch_counts else effective_section_strength
        else:
            # Default 2 balanced lab sub-batches if lab_batch_required flag enabled
            effective_needed_seats = (effective_section_strength + 1) // 2

    if r_cap > 0 and effective_needed_seats > r_cap:
        return False

    # 4. Accessibility requirement check (opt-in; fail closed when required and unknown/false)
    requires_accessible = bool(
        s_prof.get("requires_ada_accessible")
        or s_prof.get("requires_accessibility")
        or sub_prof.get("requires_ada_accessible")
        or sub_prof.get("requires_accessibility")
    )
    if requires_accessible:
        if "is_ada_accessible" in r_prof:
            room_accessible = bool(r_prof.get("is_ada_accessible"))
        elif "is_ada_accessible" in room:
            room_accessible = bool(room.get("is_ada_accessible"))
        elif "accessible" in room:
            room_accessible = bool(room.get("accessible"))
        else:
            room_accessible = False
        if not room_accessible:
            return False
    return True


def _section_profile_for(
    section_id: Any,
    section_profiles: Optional[Dict[Any, Dict[str, Any]]],
    section_record_id: Any = None,
) -> Dict[str, Any]:
    """Resolve the profile by solver key first, then its persisted section key."""
    profiles = section_profiles or {}
    keys = [section_id, str(section_id)]
    if section_record_id is not None:
        keys.extend((section_record_id, str(section_record_id)))
    for key in keys:
        profile = profiles.get(key)
        if profile is not None:
            return profile
    return {}


def normalize_section_batches_for_solver_sections(
    sections: Sequence[Dict[str, Any]],
    section_batches: Optional[Dict[Any, List[Dict[str, Any]]]],
) -> Dict[Any, List[Dict[str, Any]]]:
    """Expose DB-keyed batch rows under the solver section keys they belong to."""
    normalized = dict(section_batches or {})
    for section in sections:
        solver_id = section.get("id")
        record_id = section.get("section_record_id")
        if solver_id is None or record_id is None or solver_id in normalized:
            continue
        rows = normalized.get(record_id)
        if rows is None:
            rows = normalized.get(str(record_id))
        if rows is not None:
            normalized[solver_id] = rows
    return normalized


def preflight_pigeonhole_audit(
    sections: List[Dict[str, Any]],
    section_subjects: List[Dict[str, Any]],
    rooms: List[Dict[str, Any]],
    time_slots: List[Dict[str, Any]],
    *,
    room_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    section_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    subject_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
    section_batches: Optional[Dict[Any, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """O(N) mathematical feasibility check before constructing CP-SAT variables."""
    topology = TimeGridTopology.from_time_slots(time_slots)
    blockers: List[Dict[str, Any]] = []

    slots_by_shift: Dict[str, int] = defaultdict(int)
    for slot in topology.usable_teaching_slots:
        sh = str(slot.get("shift_id") or "REGULAR").strip().upper()
        slots_by_shift[sh] += int(slot.get("coordinate_span") or 1)
    total_usable_slots = len(topology.usable_teaching_slots)

    invalid_capacity_rooms = [
        str(room.get("code") or room.get("id") or "unknown")
        for room in rooms
        if room.get("id") != "VIRTUAL_LIBRARY"
        and "virtual" not in str(room.get("room_type") or "").lower()
        and _positive_recorded_integer(room.get("capacity")) is None
    ]
    if invalid_capacity_rooms:
        blockers.append({
            "proof_code": "ROOM_CAPACITY_MISSING",
            "room_ids": invalid_capacity_rooms,
            "message": (
                "Room-capacity feasibility cannot be established; positive capacity is missing or invalid for "
                + ", ".join(invalid_capacity_rooms[:10]) + "."
            ),
        })

    demand_by_section: Dict[Any, int] = defaultdict(int)
    by_sec: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for ss in section_subjects:
        sid = ss.get("section_id")
        needed = int(ss.get("total_slots_needed") or ss.get("required_slots") or ss.get("slots_needed") or 0)
        demand_by_section[sid] += needed
        by_sec[sid].append(ss)

    for sec in sections:
        sid = sec.get("id")
        s_name = str(sec.get("name") or sid)
        s_prof = _section_profile_for(
            sid, section_profiles, sec.get("section_record_id"),
        )
        sec_shift = str(sec.get("shift_code") or s_prof.get("shift_code") or "").strip().upper()
        # An explicit section shift has no usable time when that shift is
        # missing from the calendar. Falling back to the tenant-wide total
        # falsely clears preflight for a different shift's slots.
        avail = slots_by_shift.get(sec_shift, 0) if sec_shift else total_usable_slots
        sec_need = demand_by_section.get(sid, 0)
        if sec_need > avail:
            blockers.append({
                "proof_code": "SECTION_DEMAND_EXCEEDS_WEEKLY_SLOTS",
                "section_id": sid,
                "section_name": s_name,
                "required_slots": sec_need,
                "available_slots": avail,
                "shift_code": sec_shift or "REGULAR",
                "message": f"Section {s_name} requires {sec_need} slots/week but only {avail} usable slots exist in calendar.",
            })

        physical_subjects = []
        for ss in by_sec.get(sid, []):
            needed = int(ss.get("total_slots_needed") or ss.get("required_slots") or ss.get("slots_needed") or 0)
            if needed <= 0:
                continue
            sub_type = str(ss.get("subject_type") or "L").upper()
            # Skip virtual/self-directed rooms check
            if sub_type in {"LIBRARY", "LIB", "SL", "SL_EL", "MINORS_HONORS", "COUNSELLING"}:
                continue
            physical_subjects.append(ss)

        if not physical_subjects:
            continue

        raw_strength = sec.get("student_count") if sec.get("student_count") is not None else sec.get("strength")
        s_strength = _positive_recorded_integer(raw_strength)
        if s_strength is None:
            blockers.append({
                "proof_code": "SECTION_STRENGTH_MISSING",
                "section_id": sid,
                "section_name": s_name,
                "message": f"Section {s_name} has no valid recorded student strength; room feasibility cannot be established.",
            })
            continue

        for ss in physical_subjects:
            sub_code = str(ss.get("subject_code") or "")
            eligible = [
                r for r in rooms
                if is_room_eligible_for_profile(
                    section_id=sid,
                    section_record_id=sec.get("section_record_id"),
                    subject_id=ss.get("subject_id"),
                    room=r,
                    section_strength=s_strength,
                    room_profiles=room_profiles,
                    section_profiles=section_profiles,
                    subject_profiles=subject_profiles,
                    section_batches=section_batches,
                    raw_subject_id=ss.get("_raw_subject_id") or ss.get("subject_record_id"),
                )
            ]
            if not eligible:
                blockers.append({
                    "proof_code": "NO_ELIGIBLE_ROOM_FOR_SUBJECT",
                    "section_id": sid,
                    "section_name": s_name,
                    "subject_code": sub_code,
                    "message": f"No active room satisfies shift/equipment/capacity profile for {s_name} · {sub_code}.",
                })

    return {
        "feasible": len(blockers) == 0,
        "blockers": blockers,
        "operating_days": list(topology.operating_days),
        "max_period": topology.max_period,
        "usable_slots": total_usable_slots,
    }


def apply_cbcs_elective_basket_sync(
    model: Any,
    x: Dict[Tuple[Any, Any, Any, Any], Any],
    elective_baskets: Iterable[Dict[str, Any]],
    usable_slots: Sequence[Dict[str, Any]],
    section_subjects: Sequence[Dict[str, Any]],
    section_year_by_id: Optional[Dict[Any, Any]] = None,
) -> int:
    """Enforce CBCS parallel elective baskets so sibling electives run at the same time slots."""
    if not elective_baskets:
        return 0

    sub_vars_by_slot: Dict[Tuple[Any, Any, Any], List[Any]] = defaultdict(list)
    raw_sub_id_map: Dict[Tuple[Any, Any], Any] = {}
    section_years = section_year_by_id or {}
    subject_years: Dict[Tuple[Any, Any], Any] = {}
    for ss in section_subjects:
        raw_id = ss.get("_raw_subject_id") or ss.get("subject_record_id") or ss.get("subject_id")
        raw_sub_id_map[(ss.get("section_id"), ss.get("subject_id"))] = raw_id
        year_id = ss.get("academic_year_id")
        if year_id is None:
            year_id = section_years.get(ss.get("section_id"))
        subject_years[(ss.get("section_id"), ss.get("subject_id"))] = year_id

    for (s_id, sub_id, _r_id, t_id), var in x.items():
        raw_sub = raw_sub_id_map.get((s_id, sub_id), sub_id)
        year_id = subject_years.get((s_id, sub_id))
        sub_vars_by_slot[(year_id, raw_sub, t_id)].append(var)
        if year_id is not None:
            sub_vars_by_slot[(None, raw_sub, t_id)].append(var)

    synced_constraints = 0
    slot_ids = [s.get("id") for s in usable_slots if s.get("id") is not None]

    for basket in elective_baskets:
        if basket.get("is_active", True) is False:
            continue
        member_ids = [sid for sid in (basket.get("subject_ids") or []) if sid is not None]
        if len(member_ids) < 2:
            continue
        basket_year_id = basket.get("academic_year_id")
        # An academic-year basket must never synchronize sections from another
        # year. Legacy baskets without a year retain their historical scope.
        scoped_year_id = basket_year_id if basket_year_id is not None else None

        # Build indicator b_{sub, t} = (sum of assignments for subject sub in slot t >= 1)
        active_members = [
            m for m in member_ids
            if any((scoped_year_id, m, tid) in sub_vars_by_slot for tid in slot_ids)
        ]
        if len(active_members) < 2:
            continue

        anchor = active_members[0]
        anchor_indicators: Dict[Any, Any] = {}
        for tid in slot_ids:
            a_vars = sub_vars_by_slot.get((scoped_year_id, anchor, tid), [])
            if not a_vars:
                anchor_indicators[tid] = None
                continue
            b_anchor = model.new_bool_var(f"eb_anc_{basket.get('id', 'b')}_{anchor}_{tid}")
            model.add(sum(a_vars) >= 1).only_enforce_if(b_anchor)
            model.add(sum(a_vars) == 0).only_enforce_if(b_anchor.Not())
            anchor_indicators[tid] = b_anchor

        for peer in active_members[1:]:
            for tid in slot_ids:
                a_ind = anchor_indicators.get(tid)
                p_vars = sub_vars_by_slot.get((scoped_year_id, peer, tid), [])
                if a_ind is None and p_vars:
                    model.add(sum(p_vars) == 0)
                    synced_constraints += 1
                elif a_ind is not None and not p_vars:
                    model.add(a_ind == 0)
                    synced_constraints += 1
                elif a_ind is not None and p_vars:
                    model.add(sum(p_vars) >= 1).only_enforce_if(a_ind)
                    model.add(sum(p_vars) == 0).only_enforce_if(a_ind.Not())
                    synced_constraints += 1

    return synced_constraints
