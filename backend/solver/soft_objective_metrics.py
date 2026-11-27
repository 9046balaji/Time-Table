"""Raw, independently derived observations for soft timetable objectives.

These measurements describe the candidate only. They do not assign PASS/FAIL;
that requires an applicable, approved P02 target and policy scope.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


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


def _row_periods(row: dict[str, Any]) -> list[int]:
    start = _integer(row.get("period"))
    span = _integer(row.get("span_periods"))
    if span is None:
        span = 1
    if start is None or not (1 <= start <= 8 and 1 <= span <= 8 and start + span - 1 <= 8):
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


def collect_soft_objective_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute raw candidate observations while leaving policy decisions to P02."""
    faculty_week = Counter()
    faculty_day = Counter()
    faculty_prime = Counter()
    subject_day_periods: dict[tuple[str, str, str], set[int]] = defaultdict(set)
    room_capacity_values: list[tuple[int, int]] = []
    gpu_required = gpu_matched = 0
    gpu_unknown = 0
    practical_periods = Counter()
    theory_periods = Counter()
    active_periods = Counter()
    tutorial_periods = Counter()
    section_day_periods: dict[tuple[str, str], set[int]] = defaultdict(set)
    p8_section_days: set[tuple[str, str]] = set()
    section_blocks: dict[tuple[str, str], dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    valid_entry_count = 0

    for row in rows:
        day = _key(row.get("day"))[:3]
        periods = _row_periods(row)
        section = _group_identity(row)
        subject = _subject_identity(row)
        activity = _activity(row)
        if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or not periods:
            continue
        valid_entry_count += 1
        faculties = _faculties(row)
        for period in periods:
            for faculty in faculties:
                faculty_week[faculty] += 1
                faculty_day[(faculty, day)] += 1
                if period in {3, 4, 5}:
                    faculty_prime[faculty] += 1
            if section:
                section_day_periods[(section, day)].add(period)
                if period == 8:
                    p8_section_days.add((section, day))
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
            if activity in {"P", "LAB", "PRACTICAL", "T", "TUTORIAL", "CRT", "ACTIVE", "PROJECT"}:
                active_periods[period] += 1

        capacity_raw = next((row.get(name) for name in ("room_capacity", "capacity") if row.get(name) is not None), None)
        enrollment_raw = next((row.get(name) for name in ("student_count", "enrollment", "section_strength") if row.get(name) is not None), None)
        capacity = _integer(capacity_raw)
        enrollment = _integer(enrollment_raw)
        if capacity is not None and capacity >= 0 and enrollment is not None and enrollment >= 0:
            room_capacity_values.append((capacity, enrollment))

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

    subject_day_sessions = {}
    for key, periods in subject_day_periods.items():
        runs = sum(1 for period in periods if period - 1 not in periods)
        subject_day_sessions[key] = runs
    repeated_theory = sum(max(0, count - 1) for count in subject_day_sessions.values())
    room_waste = [max(0, capacity - enrollment) for capacity, enrollment in room_capacity_values]
    room_over_capacity = sum(capacity < enrollment for capacity, enrollment in room_capacity_values)
    tutorial_total = sum(tutorial_periods.values())
    tutorial_bookends = tutorial_periods[1] + tutorial_periods[6]
    theory_total = sum(theory_periods.values())
    active_total = sum(active_periods.values())
    sc09_misaligned = sum(count for period, count in theory_periods.items() if period not in {3, 4, 5})
    sc09_misaligned += sum(count for period, count in active_periods.items() if period not in {1, 2, 6, 7, 8})

    gaps = []
    broken_2h_fragments = 0
    for (section, day), periods in section_day_periods.items():
        if len(periods) > 1:
            gaps.append(sum(1 for period in range(min(periods), max(periods)) if period not in periods))
        if day != "SAT":
            # BrokenTimePatterns: isolated 1-period unused gaps inside 2h blocks (P1-P2, P3-P5, P6-P8)
            for p_a, p_b in ((1, 2), (3, 4), (4, 5), (6, 7), (7, 8)):
                if (p_a in periods) ^ (p_b in periods):
                    broken_2h_fragments += 1

    prime_counts = [faculty_prime.get(f, 0) for f in faculty_week]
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
        "SC-01": _metric("partial" if faculty_week else "unavailable", {
            "faculty_contact_periods": dict(sorted(faculty_week.items())),
            "faculty_count": len(faculty_week), "total_contact_periods": sum(faculty_week.values()),
        }, "Contact periods are counted, but approved RELIEF units/rank caps are required to evaluate workload equity." if faculty_week else "No resolved faculty identities appear in candidate rows."),
        "SC-02": _metric("measured" if faculty_day else "unavailable", {
            "faculty_day_contact_periods": {f"{faculty}|{day}": count for (faculty, day), count in sorted(faculty_day.items())},
            "max_contact_periods_per_faculty_day": max(faculty_day.values(), default=0),
        }, None if faculty_day else "No resolved faculty identities appear in candidate rows."),
        "SC-03": _metric("partial" if sc03_preferences else "unavailable", {
            "rows_with_explicit_preference_data": sc03_preferences,
            "candidate_rows": len(rows),
        }, "Preference records are present, but subject identity/weighting is not independently scored." if sc03_preferences else "Faculty preference records were not supplied in candidate rows."),
        "SC-04": _metric("measured" if subject_day_sessions else "unavailable", {
            "section_subject_day_session_counts": {f"{section}|{subject}|{day}": count for (section, subject, day), count in sorted(subject_day_sessions.items())},
            "extra_same_day_theory_sessions": repeated_theory,
            "distinct_section_subject_days": len(subject_day_sessions),
        }, None if subject_day_sessions else "Section, subject, or theory activity identities are missing."),
        "SC-05": _metric("measured" if room_capacity_values else "unavailable", {
            "evaluated_assignments": len(room_capacity_values),
            "missing_capacity_or_enrollment_assignments": max(0, valid_entry_count - len(room_capacity_values)),
            "total_unused_seats": sum(room_waste),
            "mean_unused_seats_per_assignment": (sum(room_waste) / len(room_waste)) if room_waste else None,
            "over_capacity_assignments": room_over_capacity,
        }, None if room_capacity_values else "Room capacity and enrollment values are unavailable."),
        "SC-06": _metric("partial" if gpu_required else "unavailable", {
            "explicit_gpu_required_assignments": gpu_required,
            "explicitly_gpu_capable_assignments": gpu_matched,
            "gpu_capability_unknown_assignments": gpu_unknown,
        }, None if gpu_required else "No explicit gpu_required evidence was supplied; subject-name inference is intentionally not used."),
        "SC-07": _metric("partial" if section_blocks else "unavailable", {
            "section_periods_with_block_evidence": sum(len(periods) for periods in section_blocks.values()),
            "adjacent_period_block_transitions": transitions,
        }, "Only adjacent-period block changes are counted; no approved transit-time matrix is applied." if section_blocks else "Candidate rows do not include explicit campus-block/building identities."),
        "SC-08": _metric("partial" if practical_periods else "unavailable", {
            "practical_assigned_period_counts": dict(sorted(practical_periods.items())),
            "practical_assigned_periods": sum(practical_periods.values()),
        }, "Occupied-period distribution is measured; explicit session identities are needed for true lab-start rotation." if practical_periods else "No practical assignments are present."),
        "SC-09": _metric("measured" if theory_total or active_total else "unavailable", {
            "theory_period_counts": dict(sorted(theory_periods.items())),
            "active_period_counts": dict(sorted(active_periods.items())),
            "theory_periods": theory_total,
            "active_periods": active_total,
            "periods_outside_observed_time_bands": sc09_misaligned,
            "measurement_bands": {"theory": [3, 4, 5], "active": [1, 2, 6, 7, 8]},
        }, None if theory_total or active_total else "No recognized theory or active-session assignments are present."),
        "SC-10": _metric("measured" if tutorial_total else "unavailable", {
            "tutorial_period_counts": dict(sorted(tutorial_periods.items())),
            "tutorial_assignments": tutorial_total,
            "tutorials_at_period_1_or_6": tutorial_bookends,
            "tutorial_bookend_ratio": tutorial_bookends / tutorial_total if tutorial_total else None,
        }, None if tutorial_total else "No tutorial assignments are present."),
        "SC-11": _metric("partial" if section_day_periods else "unavailable", {
            "section_days": len(section_day_periods),
            "internal_idle_periods": sum(gaps),
            "section_days_with_internal_gaps": sum(value > 0 for value in gaps),
            "calendar_assumption": "Gaps count missing numbered periods between the first and last assigned periods; configured time-slot interval semantics are not applied.",
        }, None if section_day_periods else "No section/day coordinates are available."),
        "SC-12": _metric("measured" if section_day_periods else "unavailable", {
            "section_days": len(section_day_periods),
            "section_days_with_period_8": len(p8_section_days),
            "period_8_occupancy_ratio": len(p8_section_days) / len(section_day_periods) if section_day_periods else None,
        }, None if section_day_periods else "No section/day coordinates are available."),
        "INSTRUCTOR_FAIRNESS": _metric("measured" if faculty_week else "unavailable", {
            "faculty_count": len(faculty_week),
            "prime_periods_band": [3, 4, 5],
            "prime_period_mean": round(prime_mean, 3) if prime_mean is not None else None,
            "prime_period_abs_deviation_sum": prime_abs_dev_sum,
            "prime_period_spread": prime_spread,
        }, None if faculty_week else "No resolved faculty identities appear in candidate rows."),
        "BROKEN_TIME_PATTERNS": _metric("measured" if section_day_periods else "unavailable", {
            "isolated_2h_block_fragments": broken_2h_fragments,
            "section_days": len(section_day_periods),
        }, None if section_day_periods else "No section/day coordinates are available."),
    }
    return {"schema_version": 1, "policy_status": "OBSERVATION_ONLY", "rules": metrics}
