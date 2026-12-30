"""Raw, independently derived observations for soft timetable objectives.

These measurements describe the candidate using the institution's actual calendar
and batch/enrollment metadata when supplied. They do not assign PASS/FAIL unless
an applicable, approved P02 policy context is explicitly provided.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping


_ALL_WEEKDAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
_DAY_ALIASES = {
    "MON": "MON", "MONDAY": "MON",
    "TUE": "TUE", "TUESDAY": "TUE",
    "WED": "WED", "WEDNESDAY": "WED",
    "THU": "THU", "THURSDAY": "THU",
    "FRI": "FRI", "FRIDAY": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT",
    "SUN": "SUN", "SUNDAY": "SUN",
}


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    if isinstance(value, str) and value.strip() != str(result):
        return None
    return result


def _key(value: Any) -> str:
    return " ".join(str(value or "").strip().upper().split())


def _canon_day(value: Any) -> str:
    raw = _key(value)
    return _DAY_ALIASES.get(raw) or _DAY_ALIASES.get(raw[:3]) or raw[:3]


def _parse_clock_minutes(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 0 <= value <= 24 * 60 else None
    text = str(value).strip()
    if ":" not in text:
        return None
    parts = text.split(":", 1)
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if 0 <= hour <= 24 and 0 <= minute < 60:
        return hour * 60 + minute
    return None


def _row_periods(row: dict[str, Any], *, max_period: int, is_projected_sibling: bool = False) -> list[int]:
    start = _integer(row.get("period"))
    if start is None or not (1 <= start <= max_period):
        return []
    # Already-projected sibling rows represent a single occupied period each.
    # Re-expanding span_periods would double-count 2-period labs as 4 periods!
    if is_projected_sibling:
        return [start]
    span = _integer(row.get("span_periods"))
    if span is None:
        span = 1
    if not (1 <= span <= max_period and start + span - 1 <= max_period):
        return []
    return list(range(start, start + span))


def _faculties(row: dict[str, Any]) -> list[str]:
    raw = row.get("faculty_ids") or row.get("facultyNames") or row.get("faculty_names")
    if raw is None:
        raw = [row.get("faculty_id") or row.get("faculty") or row.get("facultyName")]
    elif not isinstance(raw, (list, tuple, set)):
        raw = [raw]
    seen = set()
    result = []
    for value in raw:
        faculty = _key(value)
        if faculty and faculty not in {"NONE", "NULL", "UNASSIGNED", "TBD", "NA"} and faculty not in seen:
            seen.add(faculty)
            result.append(faculty)
    return result


def _group_identity(row: dict[str, Any]) -> str:
    return _key(row.get("section_id") or row.get("section") or row.get("sectionName"))


def _subject_identity(row: dict[str, Any]) -> str:
    return _key(row.get("subject_id") or row.get("subject_code") or row.get("subject") or row.get("subjectCode"))


def _activity(row: dict[str, Any]) -> str:
    return _key(row.get("subject_type") or row.get("subjectType") or row.get("type") or "L")


def _metric(status: str, values: dict[str, Any] | None = None, reason: str | None = None) -> dict[str, Any]:
    return {"measurement_status": status, "values": values or {}, "unavailable_reason": reason}


def _resolve_effective_enrollment(
    row: dict[str, Any],
    *,
    subject_profiles: Mapping[Any, Any],
    section_batches: Mapping[Any, Any],
) -> tuple[int | None, str, bool]:
    """Return authoritative attending seat demand (NEW-56).

    Computes effective demand from authoritative ``student_count`` +
    ``subject_profiles`` (``lab_batch_required``) + ``section_batches`` FIRST so
    a tampered/stale row-level ``effective_strength`` output field can never
    falsely suppress capacity violations. Flags any discrepancy between a
    row-level ``effective_strength`` and the authoritative calculation.
    """
    raw_enrollment = next(
        (row.get(name) for name in ("student_count", "enrollment", "section_strength") if row.get(name) is not None),
        None,
    )
    enrollment = _integer(raw_enrollment)
    claimed_eff = _integer(row.get("effective_strength"))

    sub_id = row.get("subject_id")
    sub_code = _key(row.get("subject_code") or row.get("subject"))
    sub_prof = None
    for candidate_key in (sub_id, str(sub_id) if sub_id is not None else None, sub_code):
        if candidate_key is not None and candidate_key in subject_profiles:
            sub_prof = subject_profiles[candidate_key]
            break

    batch_required = (
        isinstance(sub_prof, Mapping) and bool(sub_prof.get("lab_batch_required"))
    ) or bool(row.get("lab_batch_required"))

    if enrollment is not None and enrollment >= 0:
        if batch_required:
            sec_id = row.get("section_id")
            sec_name = _key(row.get("section") or row.get("sectionName"))
            batches = None
            for candidate_key in (sec_id, str(sec_id) if sec_id is not None else None, sec_name):
                if candidate_key is not None and candidate_key in section_batches:
                    batches = section_batches[candidate_key]
                    break
            if isinstance(batches, list) and batches:
                batch_counts = [
                    _integer(b.get("student_count"))
                    for b in batches
                    if isinstance(b, Mapping)
                ]
                valid_counts = [c for c in batch_counts if c is not None and c > 0]
                if valid_counts:
                    auth_val = max(valid_counts)
                    discrepancy = claimed_eff is not None and claimed_eff != auth_val
                    return auth_val, "section_batches_max", discrepancy
            auth_val = (enrollment + 1) // 2
            discrepancy = claimed_eff is not None and claimed_eff != auth_val
            return auth_val, "lab_batch_half_fallback", discrepancy
        discrepancy = claimed_eff is not None and claimed_eff != enrollment
        return enrollment, "section_enrollment", discrepancy

    for field in ("effective_strength", "batch_size", "attending_strength", "batch_student_count"):
        val = _integer(row.get(field))
        if val is not None and val >= 0:
            return val, field, False

    return None, "missing", False


def _detect_projected_sibling_indices(rows: list[dict[str, Any]]) -> set[int]:
    """Identify rows emitted one-per-period with duplicated ``span_periods > 1``."""
    by_group: dict[tuple[str, str, str, str, int], set[int]] = defaultdict(set)
    for row in rows:
        span = _integer(row.get("span_periods")) or 1
        if span <= 1:
            continue
        day = _canon_day(row.get("day"))
        period = _integer(row.get("period"))
        if not day or period is None:
            continue
        sec = _group_identity(row)
        sub = _subject_identity(row)
        room = _key(row.get("room_id") or row.get("room") or row.get("roomCode"))
        by_group[(sec, sub, day, room, span)].add(period)

    sibling_indices: set[int] = set()
    for idx, row in enumerate(rows):
        if row.get("is_projected_sibling") is True:
            sibling_indices.add(idx)
            continue
        span = _integer(row.get("span_periods")) or 1
        if span <= 1:
            continue
        day = _canon_day(row.get("day"))
        period = _integer(row.get("period"))
        if not day or period is None:
            continue
        sec = _group_identity(row)
        sub = _subject_identity(row)
        room = _key(row.get("room_id") or row.get("room") or row.get("roomCode"))
        periods_seen = by_group[(sec, sub, day, room, span)]
        if len(periods_seen) > 1:
            sibling_indices.add(idx)
    return sibling_indices


def collect_soft_objective_metrics(
    rows: list[dict[str, Any]],
    *,
    operating_days: Iterable[str] | None = None,
    max_period: int | None = None,
    time_slots: list[dict[str, Any]] | None = None,
    subject_profiles: Mapping[Any, Any] | None = None,
    section_batches: Mapping[Any, Any] | None = None,
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute candidate observations respecting dynamic calendars and batch rules."""
    sub_profiles = subject_profiles or {}
    sec_batches = section_batches or {}
    pol = policy or {}

    slot_clock_by_day_period: dict[tuple[str, int], tuple[int, int]] = {}
    slot_days: set[str] = set()
    slot_max_period = 0
    if time_slots:
        for ts in time_slots:
            d = _canon_day(ts.get("day"))
            p = _integer(ts.get("period"))
            if d in _ALL_WEEKDAYS:
                slot_days.add(d)
            if p is not None and p > slot_max_period:
                slot_max_period = p
            st = _parse_clock_minutes(ts.get("start_time"))
            et = _parse_clock_minutes(ts.get("end_time"))
            if d and p is not None and st is not None and et is not None and st < et:
                slot_clock_by_day_period[(d, p)] = (st, et)

    row_max_period = max(
        (_integer(r.get("period")) or 0 for r in rows),
        default=0,
    )
    resolved_max_period = (
        int(max_period)
        if max_period is not None and int(max_period) >= 1
        else max(slot_max_period, row_max_period, 1)
    )

    if operating_days is not None:
        allowed_days = {_canon_day(d) for d in operating_days if _canon_day(d) in _ALL_WEEKDAYS}
    elif slot_days:
        allowed_days = slot_days
    else:
        allowed_days = set(_ALL_WEEKDAYS)

    # Policy-driven time bands (no hardcoded VFSTR P1/P6/P8/SAT assumptions unless configured).
    theory_band_cfg = pol.get("theory_preferred_periods")
    theory_band: set[int] = set(int(p) for p in theory_band_cfg) if theory_band_cfg is not None else set()
    active_band_cfg = pol.get("active_preferred_periods")
    active_band: set[int] = set(int(p) for p in active_band_cfg) if active_band_cfg is not None else set()
    prime_band_cfg = pol.get("prime_periods")
    prime_band: set[int] = set(int(p) for p in prime_band_cfg) if prime_band_cfg is not None else set()
    quiet_period_cfg = _integer(pol.get("quiet_period"))
    bookend_periods_cfg = pol.get("tutorial_bookend_periods")
    bookend_periods: set[int] = set(int(p) for p in bookend_periods_cfg) if bookend_periods_cfg is not None else set()
    block_pairs_cfg = pol.get("contiguous_block_pairs")
    block_pairs: list[tuple[int, int]] = (
        [(int(a), int(b)) for a, b in block_pairs_cfg] if block_pairs_cfg is not None else []
    )
    half_days_cfg = pol.get("half_days")
    half_days: set[str] = {_canon_day(d) for d in half_days_cfg} if half_days_cfg is not None else set()

    has_policy_targets = bool(pol)
    active_types = {"P", "LAB", "PRACTICAL", "T", "TUTORIAL", "ACTIVE", "PROJECT"}
    if isinstance(pol.get("active_subject_types"), (list, tuple, set)):
        active_types = {_key(x) for x in pol["active_subject_types"]}

    sibling_indices = _detect_projected_sibling_indices(rows)

    faculty_week = Counter()
    faculty_day = Counter()
    faculty_prime = Counter()
    subject_day_periods: dict[tuple[str, str, str], set[int]] = defaultdict(set)
    room_capacity_values: list[tuple[int, int, str]] = []
    gpu_required = gpu_matched = gpu_unknown = 0
    practical_periods = Counter()
    theory_periods = Counter()
    active_periods = Counter()
    tutorial_periods = Counter()
    section_day_periods: dict[tuple[str, str], set[int]] = defaultdict(set)
    quiet_section_days: set[tuple[str, str]] = set()
    section_blocks: dict[tuple[str, str], dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    valid_entry_count = 0
    dropped_rows_count = 0
    enrollment_discrepancies = 0
    projected_sibling_rows_count = len(sibling_indices)
    unique_session_coords: set[tuple[str, str, int, str]] = set()

    for idx, row in enumerate(rows):
        day = _canon_day(row.get("day"))
        is_sibling = idx in sibling_indices
        periods = _row_periods(row, max_period=resolved_max_period, is_projected_sibling=is_sibling)
        section = _group_identity(row)
        subject = _subject_identity(row)
        activity = _activity(row)
        if day not in allowed_days or not periods:
            dropped_rows_count += 1
            continue
        valid_entry_count += 1
        faculties = _faculties(row)
        for period in periods:
            unique_session_coords.add((section, day, period, subject))
            for faculty in faculties:
                faculty_week[faculty] += 1
                faculty_day[(faculty, day)] += 1
                if prime_band and period in prime_band:
                    faculty_prime[faculty] += 1
            if section:
                section_day_periods[(section, day)].add(period)
                if quiet_period_cfg is not None and period == quiet_period_cfg:
                    quiet_section_days.add((section, day))
                block = _key(row.get("campus_block") or row.get("building") or row.get("block"))
                if block:
                    section_blocks[(section, day)][period].add(block)
            if section and subject and activity in {"L", "LECTURE", "THEORY"}:
                subject_day_periods[(section, subject, day)].add(period)
            if activity in {"P", "LAB", "PRACTICAL"}:
                practical_periods[period] += 1
            elif activity in {"T", "TUTORIAL"}:
                tutorial_periods[period] += 1
            elif activity in {"L", "LECTURE", "THEORY"}:
                theory_periods[period] += 1
            if activity in active_types:
                active_periods[period] += 1

        capacity_raw = next((row.get(name) for name in ("room_capacity", "capacity") if row.get(name) is not None), None)
        capacity = _integer(capacity_raw)
        enrollment, enrollment_source, eff_discrepancy = _resolve_effective_enrollment(
            row, subject_profiles=sub_profiles, section_batches=sec_batches
        )
        if eff_discrepancy:
            enrollment_discrepancies += 1
        if capacity is not None and capacity >= 0 and enrollment is not None and enrollment >= 0:
            room_capacity_values.append((capacity, enrollment, enrollment_source))

        explicit_gpu_need = row.get("gpu_required")
        if isinstance(explicit_gpu_need, bool) and explicit_gpu_need:
            gpu_required += 1
            room_gpu = row.get("room_gpu_capable")
            if room_gpu is None:
                room_gpu = _key(row.get("room_type")) in {"GPU", "GPU LAB", "GPU_LAB"}
            if isinstance(room_gpu, bool):
                gpu_matched += int(room_gpu)
            else:
                gpu_unknown += 1

    subject_day_sessions = {
        key: sum(1 for period in periods if period - 1 not in periods)
        for key, periods in subject_day_periods.items()
    }
    repeated_theory = sum(max(0, count - 1) for count in subject_day_sessions.values())
    room_waste = [max(0, capacity - enrollment) for capacity, enrollment, _src in room_capacity_values]
    room_over_capacity = sum(capacity < enrollment for capacity, enrollment, _src in room_capacity_values)
    enrollment_source_counts = dict(Counter(src for _cap, _enr, src in room_capacity_values))

    tutorial_total = sum(tutorial_periods.values())
    tutorial_bookends = sum(tutorial_periods[p] for p in bookend_periods) if bookend_periods else None
    theory_total = sum(theory_periods.values())
    active_total = sum(active_periods.values())
    sc09_misaligned = None
    if theory_band or active_band:
        sc09_misaligned = 0
        if theory_band:
            sc09_misaligned += sum(count for period, count in theory_periods.items() if period not in theory_band)
        if active_band:
            sc09_misaligned += sum(count for period, count in active_periods.items() if period not in active_band)

    gaps: list[int] = []
    gap_minutes: list[int] = []
    used_clock_gaps = False
    broken_block_fragments = 0
    for (section, day), periods in section_day_periods.items():
        if len(periods) > 1:
            ordered = sorted(periods)
            clocks = [slot_clock_by_day_period.get((day, p)) for p in ordered]
            if slot_clock_by_day_period and all(c is not None for c in clocks):
                used_clock_gaps = True
                total_gap_min = 0
                for c_prev, c_next in zip(clocks, clocks[1:]):
                    assert c_prev is not None and c_next is not None
                    if c_next[0] > c_prev[1]:
                        total_gap_min += c_next[0] - c_prev[1]
                gap_minutes.append(total_gap_min)
                gaps.append(sum(1 for p in range(ordered[0], ordered[-1]) if p not in periods))
            else:
                gaps.append(sum(1 for period in range(ordered[0], ordered[-1]) if period not in periods))
        if block_pairs and day not in half_days:
            for p_a, p_b in block_pairs:
                if (p_a in periods) ^ (p_b in periods):
                    broken_block_fragments += 1

    prime_counts = [faculty_prime.get(f, 0) for f in faculty_week] if prime_band else []
    if prime_counts:
        prime_mean = sum(prime_counts) / len(prime_counts)
        prime_abs_dev_sum = round(sum(abs(c - prime_mean) for c in prime_counts), 3)
        prime_spread = max(prime_counts) - min(prime_counts)
    else:
        prime_mean = None
        prime_abs_dev_sum = None
        prime_spread = None

    transitions = 0
    for by_period in section_blocks.values():
        ordered = sorted(by_period)
        for left, right in zip(ordered, ordered[1:]):
            if right == left + 1 and by_period[left].isdisjoint(by_period[right]):
                transitions += 1

    sc03_preferences = sum(bool(row.get("faculty_preferences") or row.get("preferences")) for row in rows)

    metrics = {
        "SC-01": _metric(
            "partial" if faculty_week else "unavailable",
            {
                "faculty_contact_periods": dict(sorted(faculty_week.items())),
                "faculty_count": len(faculty_week),
                "total_contact_periods": sum(faculty_week.values()),
                "accounting": {
                    "input_rows": len(rows),
                    "valid_entry_count": valid_entry_count,
                    "dropped_rows_count": dropped_rows_count,
                    "projected_sibling_rows_detected": projected_sibling_rows_count,
                    "unique_occupied_coords": len(unique_session_coords),
                    "total_occupied_periods_counted": sum(theory_periods.values()) + sum(practical_periods.values()) + sum(tutorial_periods.values()),
                },
            },
            "Contact periods are counted without double-expanding sibling rows; approved RELIEF units/rank caps are required for equity evaluation." if faculty_week else "No resolved faculty identities appear in candidate rows.",
        ),
        "SC-02": _metric(
            "measured" if faculty_day else "unavailable",
            {
                "faculty_day_contact_periods": {f"{faculty}|{day}": count for (faculty, day), count in sorted(faculty_day.items())},
                "max_contact_periods_per_faculty_day": max(faculty_day.values(), default=0),
            },
            None if faculty_day else "No resolved faculty identities appear in candidate rows.",
        ),
        "SC-03": _metric(
            "partial" if sc03_preferences else "unavailable",
            {
                "rows_with_explicit_preference_data": sc03_preferences,
                "candidate_rows": len(rows),
            },
            "Preference records are present, but subject identity/weighting is not independently scored." if sc03_preferences else "Faculty preference records were not supplied in candidate rows.",
        ),
        "SC-04": _metric(
            "measured" if subject_day_sessions else "unavailable",
            {
                "section_subject_day_session_counts": {f"{section}|{subject}|{day}": count for (section, subject, day), count in sorted(subject_day_sessions.items())},
                "extra_same_day_theory_sessions": repeated_theory,
                "distinct_section_subject_days": len(subject_day_sessions),
            },
            None if subject_day_sessions else "Section, subject, or theory activity identities are missing.",
        ),
        "SC-05": _metric(
            "measured" if room_capacity_values else "unavailable",
            {
                "evaluated_assignments": len(room_capacity_values),
                "missing_capacity_or_enrollment_assignments": max(0, valid_entry_count - len(room_capacity_values)),
                "total_unused_seats": sum(room_waste),
                "mean_unused_seats_per_assignment": (sum(room_waste) / len(room_waste)) if room_waste else None,
                "over_capacity_assignments": room_over_capacity,
                "enrollment_source_counts": enrollment_source_counts,
                "effective_strength_discrepancies": enrollment_discrepancies,
            },
            None if room_capacity_values else "Room capacity and enrollment values are unavailable.",
        ),
        "SC-06": _metric(
            "partial" if gpu_required else "unavailable",
            {
                "explicit_gpu_required_assignments": gpu_required,
                "explicitly_gpu_capable_assignments": gpu_matched,
                "gpu_capability_unknown_assignments": gpu_unknown,
            },
            None if gpu_required else "No explicit gpu_required evidence was supplied; subject-name inference is intentionally not used.",
        ),
        "SC-07": _metric(
            "partial" if section_blocks else "unavailable",
            {
                "section_periods_with_block_evidence": sum(len(periods) for periods in section_blocks.values()),
                "adjacent_period_block_transitions": transitions,
            },
            "Only adjacent-period block changes are counted; no approved transit-time matrix is applied." if section_blocks else "Candidate rows do not include explicit campus-block/building identities.",
        ),
        "SC-08": _metric(
            "partial" if practical_periods else "unavailable",
            {
                "practical_assigned_period_counts": dict(sorted(practical_periods.items())),
                "practical_assigned_periods": sum(practical_periods.values()),
            },
            "Occupied-period distribution is measured; explicit session identities are needed for true lab-start rotation." if practical_periods else "No practical assignments are present.",
        ),
        "SC-09": _metric(
            "measured" if (theory_total or active_total) and (theory_band or active_band) else ("partial" if (theory_total or active_total) else "unavailable"),
            {
                "theory_period_counts": dict(sorted(theory_periods.items())),
                "active_period_counts": dict(sorted(active_periods.items())),
                "theory_periods": theory_total,
                "active_periods": active_total,
                "periods_outside_configured_time_bands": sc09_misaligned,
                "measurement_bands": {"theory": sorted(theory_band), "active": sorted(active_band)},
            },
            None if (theory_band or active_band) else "No approved policy time bands configured; distribution recorded without hardcoded period bands.",
        ),
        "SC-10": _metric(
            "measured" if tutorial_total and bookend_periods else ("partial" if tutorial_total else "unavailable"),
            {
                "tutorial_period_counts": dict(sorted(tutorial_periods.items())),
                "tutorial_assignments": tutorial_total,
                "configured_bookend_periods": sorted(bookend_periods),
                "tutorials_at_configured_bookends": tutorial_bookends,
                "tutorial_bookend_ratio": (tutorial_bookends / tutorial_total) if (tutorial_total and tutorial_bookends is not None) else None,
            },
            "No tutorial assignments are present." if not tutorial_total else (None if bookend_periods else "No tutorial_bookend_periods configured in policy."),
        ),
        "SC-11": _metric(
            "measured" if used_clock_gaps else ("partial" if section_day_periods else "unavailable"),
            {
                "section_days": len(section_day_periods),
                "internal_idle_periods": sum(gaps),
                "internal_gap_minutes": sum(gap_minutes) if used_clock_gaps else None,
                "section_days_with_internal_gaps": sum(value > 0 for value in gaps),
                "calendar_assumption": (
                    "Actual time_slots clock gaps computed between consecutive occupied intervals."
                    if used_clock_gaps
                    else "Gaps count missing numbered periods between first and last assigned periods; supply time_slots for clock-interval gaps."
                ),
            },
            None if section_day_periods else "No section/day coordinates are available.",
        ),
        "SC-12": _metric(
            "measured" if section_day_periods and quiet_period_cfg is not None else "unavailable",
            {
                "section_days": len(section_day_periods),
                "configured_quiet_period": quiet_period_cfg,
                "section_days_with_quiet_period": len(quiet_section_days) if quiet_period_cfg is not None else None,
                "quiet_period_occupancy_ratio": (len(quiet_section_days) / len(section_day_periods)) if (section_day_periods and quiet_period_cfg is not None) else None,
            },
            None if (section_day_periods and quiet_period_cfg is not None) else "No quiet_period configured in approved policy.",
        ),
        "INSTRUCTOR_FAIRNESS": _metric(
            "measured" if faculty_week and prime_band else "unavailable",
            {
                "faculty_count": len(faculty_week),
                "prime_periods_band": sorted(prime_band),
                "prime_period_mean": round(prime_mean, 3) if prime_mean is not None else None,
                "prime_period_abs_deviation_sum": prime_abs_dev_sum,
                "prime_period_spread": prime_spread,
            },
            None if (faculty_week and prime_band) else "No prime_periods configured in policy or no resolved faculty identities.",
        ),
        "BROKEN_TIME_PATTERNS": _metric(
            "measured" if section_day_periods and block_pairs else "unavailable",
            {
                "isolated_block_fragments": broken_block_fragments if block_pairs else None,
                "configured_block_pairs": [list(p) for p in block_pairs],
                "section_days": len(section_day_periods),
            },
            None if (section_day_periods and block_pairs) else "No contiguous_block_pairs configured in policy.",
        ),
    }
    return {
        "schema_version": 2,
        "policy_status": "POLICY_EVALUATED" if has_policy_targets else "OBSERVATION_ONLY",
        "calendar_context": {
            "operating_days": sorted(allowed_days),
            "max_period": resolved_max_period,
            "time_slots_supplied": bool(slot_clock_by_day_period),
        },
        "rules": metrics,
    }
