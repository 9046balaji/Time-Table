"""Standalone, zero-solver-dependency independent timetable reference validator (NEW-60).

Validates a candidate schedule purely from raw authoritative inputs without
importing CP-SAT, ``ConflictChecker``, ``BitsetTimetable``, or solver helpers:
1. Exact session demand identity (no missing, duplicate, or extra sessions).
2. Physical room exclusivity via actual ``[start_min, end_min)`` wall-clock
   interval overlap per day (detects cross-shift overlaps).
3. Faculty exclusivity via actual ``[start_min, end_min)`` interval overlap per
   day (detects cross-shift double-bookings).
4. Section / cohort exclusivity (respecting explicit authorized combined pairs).
5. Authoritative room capacity from raw ``rooms``, ``sections``,
   ``section_batches``, and ``subject_profiles`` — **never** trusting mutable
   output fields like ``effective_strength``.
6. Calendar membership, unblocked slot check, and multi-period contiguity
   (rejects sessions crossing configured non-teaching breaks).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple


_DAY_ALIASES: Dict[str, str] = {
    "MON": "MON", "MONDAY": "MON",
    "TUE": "TUE", "TUESDAY": "TUE",
    "WED": "WED", "WEDNESDAY": "WED",
    "THU": "THU", "THURSDAY": "THU",
    "FRI": "FRI", "FRIDAY": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT",
    "SUN": "SUN", "SUNDAY": "SUN",
}
_VIRTUAL_ROOMS = frozenset({"", "VIRTUAL", "VIRTUAL_LIBRARY", "ONLINE", "NONE"})
_IGNORED_FACULTY = frozenset({"", "NONE", "NULL", "UNASSIGNED", "TBD", "TBA", "NA", "N/A"})


def _canon_day(value: Any) -> Optional[str]:
    raw = str(value or "").strip().upper()
    return _DAY_ALIASES.get(raw) or _DAY_ALIASES.get(raw[:3])


def _parse_hhmm(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 0 <= value <= 24 * 60 else None
    text = str(value).strip()
    if ":" not in text:
        return None
    parts = text.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        h, m = int(parts[0]), int(parts[1])
        if len(parts) == 3 and int(parts[2]) != 0:
            return None
    except ValueError:
        return None
    return h * 60 + m if (0 <= h < 24 and 0 <= m < 60) or (h, m) == (24, 0) else None


def _overlaps(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _positive_count(value: Any) -> Optional[int]:
    """Match the solver's positive whole-seat contract without rounding."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().isdecimal():
        try:
            value = int(value)
        except ValueError:
            return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) and value > 0 else None


def _authoritative_required_seats(
    entry: Mapping[str, Any],
    *,
    sec: Optional[Mapping[str, Any]],
    subject_profiles: Mapping[Any, Any],
    section_batches: Mapping[Any, Any],
) -> Optional[int]:
    source = sec if sec is not None else entry
    raw_strength = source.get("student_count")
    if raw_strength is None:
        raw_strength = source.get("strength", source.get("enrollment", source.get("section_strength")))
    strength = _positive_count(raw_strength)
    if strength is None:
        return None
    sec_key_id = str(source.get("id") if sec is not None else entry.get("section_id") or "").strip()
    sec_key_name = str(source.get("name") or entry.get("section") or entry.get("sectionName") or "").strip().upper()

    sub_id = entry.get("_raw_subject_id") or entry.get("subject_id")
    sub_code = str(entry.get("subject_code") or entry.get("subject") or "").strip().upper()
    sub_prof = None
    for k in (sub_id, str(sub_id) if sub_id is not None else None, sub_code):
        if k is not None and k in subject_profiles:
            sub_prof = subject_profiles[k]
            break

    batch_req = isinstance(sub_prof, Mapping) and bool(sub_prof.get("lab_batch_required"))
    if not batch_req:
        return strength

    for bk in (sec_key_id, sec.get("id") if sec else None, sec_key_name):
        if bk is not None and bk in section_batches:
            batches = section_batches[bk]
            if isinstance(batches, list) and batches:
                counts = []
                for batch in batches:
                    size = _positive_count(batch.get("student_count")) if isinstance(batch, Mapping) else None
                    if size is None:
                        return None
                    counts.append(size)
                return max(counts)
            return None
    return (strength + 1) // 2


@dataclass
class ReferenceValidationReport:
    valid: bool
    entries_checked: int
    expected_demand_total: Optional[int]
    violations: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)

    @property
    def total_violations(self) -> int:
        return sum(len(v) for v in self.violations.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "validator": "independent_reference_validator_v1",
            "valid": self.valid,
            "entries_checked": self.entries_checked,
            "expected_demand_total": self.expected_demand_total,
            "total_violations": self.total_violations,
            "violation_counts": {k: len(v) for k, v in sorted(self.violations.items())},
            "violations_sample": {k: v[:20] for k, v in sorted(self.violations.items()) if v},
        }


def validate_schedule_independently(
    entries: List[Dict[str, Any]],
    *,
    sections: Iterable[Mapping[str, Any]] = (),
    rooms: Iterable[Mapping[str, Any]] = (),
    time_slots: Iterable[Mapping[str, Any]] = (),
    section_subjects: Iterable[Mapping[str, Any]] = (),
    subject_profiles: Optional[Mapping[Any, Any]] = None,
    section_batches: Optional[Mapping[Any, Any]] = None,
    operating_days: Optional[Iterable[str]] = None,
    max_period: Optional[int] = None,
    break_gap_threshold_minutes: int = 10,
    authorized_combined_keys: Optional[Set[Tuple[str, str]]] = None,
    unavailable_faculty_days: Iterable[Tuple[str, str]] = (),
    blocked_day_periods: Iterable[Tuple[str, int]] = (),
) -> ReferenceValidationReport:
    """Validate candidate entries against raw institutional master data."""
    violations: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    sub_profiles = subject_profiles or {}
    sec_batches = section_batches or {}
    combined_ok = authorized_combined_keys or set()
    absences = set()
    for identity, weekday in unavailable_faculty_days:
        key = str(identity or "").strip().upper()
        absence_day = _canon_day(weekday)
        if not key or key in _IGNORED_FACULTY or not absence_day:
            raise ValueError("Whole-day absence requires a faculty identity and weekday")
        absences.add((key, absence_day))

    # Numeric codes and display names can coincide with unrelated primary keys.
    sections_by_id = {}
    sections_by_name = {}
    for section in sections:
        if section.get("id") is not None:
            sections_by_id[str(section["id"]).strip()] = section
        name = str(section.get("name") or "").strip().upper()
        if name:
            sections_by_name[name] = section

    rooms_by_id = {}
    rooms_by_code = {}
    for room in rooms:
        if room.get("id") is not None:
            rooms_by_id[str(room["id"]).strip()] = room
        code = str(room.get("code") or room.get("room_code") or "").strip().upper()
        if code:
            rooms_by_code[code] = room

    slots_by_id: Dict[str, Mapping[str, Any]] = {}
    slots_by_coord: Dict[Tuple[str, str, int], Mapping[str, Any]] = {}
    for ts in time_slots:
        tid = ts.get("id")
        if tid is not None:
            slots_by_id[str(tid)] = ts
        d = _canon_day(ts.get("day"))
        p = ts.get("period")
        sh = str(ts.get("shift_id") or "REGULAR").strip().upper()
        if d and isinstance(p, int) and not isinstance(p, bool):
            slots_by_coord[(sh, d, p)] = ts

    allowed_days = {_canon_day(d) for d in operating_days} if operating_days is not None else None
    if allowed_days is not None:
        allowed_days.discard(None)

    room_occ: Dict[str, List[Tuple[str, str, int, Optional[Tuple[int, int]], Dict[str, Any]]]] = defaultdict(list)
    fac_occ: Dict[str, List[Tuple[str, str, int, Optional[Tuple[int, int]], Dict[str, Any]]]] = defaultdict(list)
    sec_occ: Dict[str, List[Tuple[str, str, int, Optional[Tuple[int, int]], Dict[str, Any]]]] = defaultdict(list)
    lab_runs = defaultdict(list)
    actual_demand: Counter[Tuple[str, str]] = Counter()
    # Only absolute exclusions for the entire candidate cohort belong here.
    blocked = set()
    for excluded_day, excluded_period in blocked_day_periods:
        canonical = _canon_day(excluded_day)
        if not canonical or type(excluded_period) is not int or excluded_period < 1:
            raise ValueError("Invalid blocked day or period")
        blocked.add((canonical, excluded_period))

    for idx, e in enumerate(entries):
        slot_id = e.get("time_slot_id")
        ts_meta = slots_by_id.get(str(slot_id)) if slot_id is not None else None
        if ts_meta is not None:
            # A moved placement can retain the old slot FK. Do not let lookup
            # silently validate a different coordinate from the one displayed.
            explicit_period = e.get("period")
            wrong_day = e.get("day") is not None and _canon_day(e["day"]) != _canon_day(ts_meta.get("day"))
            wrong_period = explicit_period is not None and (
                isinstance(explicit_period, bool) or str(explicit_period).strip() != str(ts_meta.get("period"))
            )
            if wrong_day or wrong_period:
                violations["TIME_SLOT_IDENTITY_MISMATCH"].append({"index": idx})
        day = _canon_day((ts_meta or {}).get("day") or e.get("day"))
        raw_p = (ts_meta or {}).get("period") if ts_meta and ts_meta.get("period") is not None else e.get("period")
        shift = str((ts_meta or {}).get("shift_id") or e.get("shift_code") or e.get("shift_id") or "REGULAR").strip().upper()

        if day is None or isinstance(raw_p, bool) or not isinstance(raw_p, int) or raw_p < 1:
            violations["INVALID_COORDINATE"].append({"index": idx, "day": e.get("day"), "period": raw_p})
            continue
        if (day, raw_p) in blocked:
            violations["BLOCKED_DAY_PERIOD"].append({"index": idx, "day": day, "period": raw_p})
        if ts_meta is None and slots_by_coord:
            ts_meta = slots_by_coord.get((shift, day, raw_p))
            if ts_meta is None:
                violations["OUTSIDE_CALENDAR"].append({"index": idx, "day": day, "period": raw_p})
            elif e.get("time_slot_id") is not None and slots_by_id:
                violations["UNKNOWN_TIME_SLOT"].append({"index": idx})
        if allowed_days is not None and day not in allowed_days:
            violations["OUTSIDE_OPERATING_DAYS"].append({"index": idx, "day": day, "period": raw_p})
        if max_period is not None and raw_p > int(max_period):
            violations["OUTSIDE_MAX_PERIOD"].append({"index": idx, "day": day, "period": raw_p, "max_period": max_period})
        if ts_meta is not None and ts_meta.get("is_blocked"):
            violations["BLOCKED_SLOT"].append({"index": idx, "time_slot_id": e.get("time_slot_id"), "day": day, "period": raw_p})

        st = _parse_hhmm((ts_meta or {}).get("start_time") or e.get("start_time"))
        et = _parse_hhmm((ts_meta or {}).get("end_time") or e.get("end_time"))
        interval: Optional[Tuple[int, int]] = None
        if (st is None) ^ (et is None):
            violations["PARTIAL_CLOCK_INTERVAL"].append({"index": idx, "day": day, "period": raw_p})
        elif st is not None and et is not None:
            if st >= et:
                violations["INVALID_CLOCK_INTERVAL"].append({"index": idx, "start": st, "end": et})
            else:
                interval = (st, et)

        sec_id = str(e.get("section_id") or e.get("section") or e.get("sectionName") or "").strip()
        sub_id = str(e.get("subject_id") or e.get("subject_code") or e.get("subject") or "").strip()
        room_code = str(e.get("room") or e.get("room_code") or e.get("roomCode") or e.get("room_id") or "").strip().upper()
        if sec_id and sub_id:
            actual_demand[(sec_id, sub_id)] += 1

        # Authoritative room capacity check (ignores mutable row effective_strength!).
        room_id = str(e.get("room_id") or "").strip()
        room_obj = rooms_by_id.get(room_id) if room_id else rooms_by_code.get(room_code)
        if room_obj is not None:
            canonical = str(room_obj.get("code") or room_obj.get("room_code") or room_id).strip().upper()
            if room_code not in {canonical, room_id.upper()}:
                violations["ROOM_IDENTITY_MISMATCH"].append({"index": idx})
            room_code = canonical
        elif (rooms_by_id or rooms_by_code) and (room_id or room_code not in _VIRTUAL_ROOMS):
            violations["UNKNOWN_ROOM"].append({"index": idx})

        if sec_id and sub_id:
            lab_runs[(sec_id, sub_id)].append((shift, day, raw_p, room_code, interval))

        if room_code and room_code not in _VIRTUAL_ROOMS:
            section_id = str(e.get("section_record_id") or e.get("section_id") or "").strip()
            sec = sections_by_id.get(section_id) if section_id else sections_by_name.get(sec_id.upper())
            if sec is None and section_id and not section_id.isdecimal():
                sec = sections_by_name.get(section_id.upper())
            if sec is None and (sections_by_id or sections_by_name):
                violations["UNKNOWN_SECTION"].append({"index": idx})
            raw_cap = room_obj.get("capacity") if room_obj is not None else e.get("room_capacity", e.get("capacity"))
            req_seats = _authoritative_required_seats(
                e, sec=sec, subject_profiles=sub_profiles, section_batches=sec_batches
            )
            cap = _positive_count(raw_cap)
            if cap is None:
                violations["INVALID_ROOM_CAPACITY"].append({"index": idx, "room": room_code})
            if req_seats is None:
                violations["INVALID_SECTION_STRENGTH"].append({"index": idx, "section": sec_id})
            elif cap is not None and cap < req_seats:
                violations["CAPACITY_EXCEEDED"].append({
                    "index": idx, "section": sec_id, "subject": sub_id,
                    "room": room_code, "capacity": cap, "required_seats": req_seats,
                })

            for prev_sh, prev_d, prev_p, prev_iv, prev_e in room_occ[room_code]:
                if prev_d != day:
                    continue
                clash = (
                    (interval is not None and prev_iv is not None and _overlaps(interval, prev_iv))
                    or (prev_sh == shift and prev_p == raw_p)
                )
                if clash:
                    s_pair = tuple(sorted([sec_id, str(prev_e.get("section_id") or prev_e.get("section") or "").strip()]))
                    if s_pair not in combined_ok:
                        violations["ROOM_OVERLAP"].append({
                            "room": room_code, "day": day, "period": raw_p, "prev_period": prev_p,
                            "sections": list(s_pair), "shift": shift, "prev_shift": prev_sh,
                        })
            room_occ[room_code].append((shift, day, raw_p, interval, e))

        # Faculty exclusivity (handles co-teaching lists + cross-shift clock overlap).
        raw_fac = e.get("facultyNames") or e.get("faculty_names") or e.get("faculty_ids")
        if not raw_fac:
            raw_fac = e.get("faculty_id") or e.get("faculty") or e.get("facultyName") or e.get("faculty_name")
        if not isinstance(raw_fac, (list, tuple, set)):
            raw_fac = [raw_fac]
        if absences:
            identities = set()
            for field in ("faculty_id", "faculty_ids", "faculty", "facultyName", "faculty_name", "facultyNames", "faculty_names"):
                value = e.get(field)
                values = value if isinstance(value, (list, tuple, set)) else [value]
                identities.update(str(v or "").strip().upper() for v in values)
            if any((identity, day) in absences for identity in identities):
                violations["FACULTY_UNAVAILABLE"].append({"day": day, "period": raw_p, "section": sec_id})
        for f_item in raw_fac:
            fkey = str(f_item or "").strip().upper()
            if fkey in _IGNORED_FACULTY:
                continue
            for prev_sh, prev_d, prev_p, prev_iv, prev_e in fac_occ[fkey]:
                if prev_d != day:
                    continue
                clash = (
                    (interval is not None and prev_iv is not None and _overlaps(interval, prev_iv))
                    or (prev_sh == shift and prev_p == raw_p)
                )
                if clash:
                    s_pair = tuple(sorted([sec_id, str(prev_e.get("section_id") or prev_e.get("section") or "").strip()]))
                    if s_pair not in combined_ok:
                        violations["FACULTY_OVERLAP"].append({
                            "faculty": fkey, "day": day, "period": raw_p, "prev_period": prev_p,
                            "shift": shift, "prev_shift": prev_sh,
                        })
            fac_occ[fkey].append((shift, day, raw_p, interval, e))

        # Section exclusivity.
        if sec_id:
            for prev_sh, prev_d, prev_p, prev_iv, _prev_e in sec_occ[sec_id]:
                if prev_d != day:
                    continue
                clash = (
                    (interval is not None and prev_iv is not None and _overlaps(interval, prev_iv))
                    or (prev_sh == shift and prev_p == raw_p)
                )
                if clash:
                    violations["SECTION_OVERLAP"].append({
                        "section": sec_id, "day": day, "period": raw_p, "prev_period": prev_p,
                        "shift": shift, "prev_shift": prev_sh,
                    })
            sec_occ[sec_id].append((shift, day, raw_p, interval, e))

    expected_total: Optional[int] = None
    ss_list = list(section_subjects)
    if ss_list:
        expected_demand: Counter[Tuple[str, str]] = Counter()
        for ss in ss_list:
            sk = str(ss.get("section_id") or ss.get("sectionId") or ss.get("section") or "").strip()
            ck = str(ss.get("subject_id") or ss.get("subjectId") or ss.get("subject_code") or "").strip()
            need = int(ss.get("total_slots_needed") or 0)
            if sk and ck and need > 0:
                expected_demand[(sk, ck)] += need
                kind = str(ss.get("subject_type") or ss.get("component") or "").upper()
                if kind not in {"P", "LAB", "PRACTICAL"} or "continuous_slots" not in ss:
                    continue
                span = _positive_count(ss["continuous_slots"])
                cap = _positive_count(ss.get("policy_max_continuous_periods", 12))
                if not span or not cap or span > cap or cap > 12:
                    violations["INVALID_LAB_SPAN"].append({"section": sk, "subject": ck})
                    continue
                # Count complete blocks, allowing only the solver's explicit
                # singleton remainder. Period totals alone cannot prove continuity.
                runs = []
                prev = None
                for row in sorted(lab_runs[(sk, ck)], key=lambda item: item[:4]):
                    same_run = (prev is not None and prev[:2] == row[:2]
                                and prev[2] + 1 == row[2] and prev[3] == row[3])
                    if same_run and prev[4] is not None and row[4] is not None:
                        same_run = 0 <= row[4][0] - prev[4][1] < break_gap_threshold_minutes
                    if same_run:
                        runs[-1] += 1
                    else:
                        runs.append(1)
                    prev = row
                if sum(length // span for length in runs) < need // span:
                    violations["LAB_CONTINUITY"].append({"section": sk, "subject": ck, "span": span})
        expected_total = sum(expected_demand.values())
        for key in sorted(set(expected_demand.keys()) | set(actual_demand.keys())):
            exp_n = expected_demand.get(key, 0)
            act_n = actual_demand.get(key, 0)
            if act_n < exp_n:
                violations["DEMAND_SHORTFALL"].append({"section_id": key[0], "subject_id": key[1], "expected": exp_n, "actual": act_n})
            elif act_n > exp_n:
                violations["DEMAND_EXCESS"].append({"section_id": key[0], "subject_id": key[1], "expected": exp_n, "actual": act_n})

    total_v = sum(len(v) for v in violations.values())
    return ReferenceValidationReport(
        valid=(total_v == 0),
        entries_checked=len(entries),
        expected_demand_total=expected_total,
        violations=dict(violations),
    )
