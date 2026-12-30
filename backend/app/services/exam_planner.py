"""Pure interval-based examination planner. No persistence or forced fallback."""
from collections import Counter, defaultdict
from datetime import date, time, timedelta
from time import monotonic
from typing import Any
from ortools.sat.python import cp_model
from backend.solver.constraints import ExamRules


def _faculty_name_key(value):
    """Normalize display names for identity comparisons in exam assignments."""
    return str(value or "").strip().casefold()


def _faculty_name_to_ids(pairs):
    aliases = defaultdict(set)
    for faculty_id, name in pairs:
        if type(faculty_id) is int and faculty_id > 0 and _faculty_name_key(name):
            aliases[_faculty_name_key(name)].add(faculty_id)
    return {name: next(iter(ids)) for name, ids in aliases.items() if len(ids) == 1}


def _resolved_faculty_identity(faculty_id=None, name=None, name_to_id=None):
    if type(faculty_id) is int and faculty_id > 0:
        return ("id", faculty_id)
    normalized = _faculty_name_key(name)
    mapped_id = (name_to_id or {}).get(normalized)
    if mapped_id is not None:
        return ("id", mapped_id)
    return ("name", normalized)


def _faculty_record_identity(member, name_to_id=None):
    return _resolved_faculty_identity(member.get("id"), member.get("name"), name_to_id)


def _exam_faculty_name_to_id(exams):
    pairs = []
    for exam in exams:
        ids = exam.get("invigilator_ids", [])
        for index, name in enumerate(exam.get("invigilators", [])):
            pairs.append((ids[index] if index < len(ids) else None, name))
        pairs.append((exam.get("examiner_id"), exam.get("examiner")))
    return _faculty_name_to_ids(pairs)


def _faculty_alias_index(faculty):
    return _faculty_name_to_ids((member.get("id"), member.get("name")) for member in faculty)


def _exam_start_date(options):
    raw_start = options.get("start_date")
    if not isinstance(raw_start, str) or not raw_start.strip():
        raise ValueError("An explicit exam start_date in YYYY-MM-DD format is required")
    raw_start = raw_start.strip()
    try:
        start = date.fromisoformat(raw_start)
    except ValueError as exc:
        raise ValueError("Exam start_date must be a valid YYYY-MM-DD date") from exc
    if start.isoformat() != raw_start:
        raise ValueError("Exam start_date must use YYYY-MM-DD format")
    if start < date.today():
        raise ValueError("Exam start_date cannot be in the past")
    return start


def _validate_time_windows(config: dict, practical_minutes: int, label: str = "") -> dict[str, int]:
    prefix = f"{label}: " if label else ""
    windows: dict[str, int] = {}
    for name, default in (("morning_start", "09:30"), ("morning_end", "12:30"),
                          ("afternoon_start", "13:30"), ("afternoon_end", "16:30")):
        try:
            parsed = time.fromisoformat(config.get(name, default))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{prefix}{name.replace('_', ' ').capitalize()} must be a valid 24-hour time") from exc
        if parsed.second or parsed.microsecond:
            raise ValueError(f"{prefix}Examination times must use 15-minute increments")
        minutes = parsed.hour * 60 + parsed.minute
        if minutes % 15:
            raise ValueError(f"{prefix}Examination times must use 15-minute increments")
        windows[name] = minutes
    if not (windows["morning_start"] < windows["morning_end"] <= windows["afternoon_start"] < windows["afternoon_end"]):
        raise ValueError(f"{prefix}Morning and afternoon sessions must be ordered and must not overlap")
    if practical_minutes > min(windows["morning_end"] - windows["morning_start"], windows["afternoon_end"] - windows["afternoon_start"]):
        raise ValueError(f"{prefix}Practical duration must fit inside both examination sessions")
    return windows


def _validate_session_time_overrides(options: dict, practical_minutes: int) -> None:
    overrides = options.get("session_time_overrides") or []
    if not isinstance(overrides, list) or len(overrides) > 200:
        raise ValueError("Provide up to 200 branch or section timing overrides")
    seen: set[tuple[str, str]] = set()
    for idx, rule in enumerate(overrides, 1):
        if not isinstance(rule, dict):
            raise ValueError(f"Timing override #{idx} must be an object")
        scope = str(rule.get("scope") or "").strip().upper()
        target = str(rule.get("target") or "").strip()
        if scope not in ("BRANCH", "SECTION"):
            raise ValueError(f"Timing override #{idx}: scope must be BRANCH or SECTION")
        if not target:
            raise ValueError(f"Timing override #{idx}: target branch or section is required")
        key = (scope, target.upper())
        if key in seen:
            raise ValueError(f"Duplicate timing override for {scope.lower()} '{target}'")
        seen.add(key)
        _validate_time_windows(rule, practical_minutes, label=f"{scope.title()} '{target}'")


def _resolve_timing_rule(options: dict, *, section: str | None = None, branch_code: str | None = None) -> tuple[dict, str]:
    """Precedence: SECTION override > BRANCH override > global default."""
    overrides = options.get("session_time_overrides") or []
    sec_key = str(section or "").strip().upper()
    br_key = str(branch_code or "").strip().upper()
    if sec_key:
        for rule in overrides:
            if isinstance(rule, dict) and str(rule.get("scope") or "").strip().upper() == "SECTION" and str(rule.get("target") or "").strip().upper() == sec_key:
                return rule, "SECTION"
    if br_key:
        for rule in overrides:
            if isinstance(rule, dict) and str(rule.get("scope") or "").strip().upper() == "BRANCH" and str(rule.get("target") or "").strip().upper() == br_key:
                return rule, "BRANCH"
    return options, "DEFAULT"


def resolve_session_window(session: str, component: str, options: dict, *, section: str | None = None, branch_code: str | None = None) -> tuple[int, int, str, str]:
    """Return (start_minutes, end_minutes, formatted_window, timing_source)."""
    rule, source = _resolve_timing_rule(options, section=section, branch_code=branch_code)
    if session == "MORNING":
        start_key, end_key = "morning_start", "morning_end"
    else:
        start_key, end_key = "afternoon_start", "afternoon_end"
    start = time.fromisoformat(rule.get(start_key, "09:30" if session == "MORNING" else "13:30"))
    end = time.fromisoformat(rule.get(end_key, "12:30" if session == "MORNING" else "16:30"))
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    if component == "PRACTICAL":
        end_minutes = start_minutes + int(180 if options.get("practical_minutes") is None else options.get("practical_minutes"))
    return start_minutes, end_minutes, f"{start_minutes // 60:02d}:{start_minutes % 60:02d}–{end_minutes // 60:02d}:{end_minutes % 60:02d}", source


def _exam_intervals_overlap(a: dict, b: dict) -> bool:
    """True when two exams on the same date overlap by actual clock time."""
    if a.get("date") != b.get("date"):
        return False
    a_s, a_e = a.get("start_minutes"), a.get("end_minutes")
    b_s, b_e = b.get("start_minutes"), b.get("end_minutes")
    if all(isinstance(v, int) and not isinstance(v, bool) for v in (a_s, a_e, b_s, b_e)):
        return a_s < b_e and b_s < a_e
    return a.get("session") == b.get("session")


def validate_options(options):
    _exam_start_date(options)
    exam_type = options.get("exam_type", "MID_TERM_1")
    if exam_type not in ExamRules.MID_TERM_TYPES | {"END_SEM"}:
        raise ValueError("Choose Mid-term 1, Mid-term 2 or Semester examination")
    if not 1 <= int(options.get("num_days", 6)) <= 31:
        raise ValueError("Exam window must contain 1–31 days")
    if float(options.get("spacing_factor", .5)) not in ExamRules.SEATING_FACTORS:
        raise ValueError("Examinations must use the required 50% seating capacity")
    if options.get("exam_mode", "THEORY") not in ("THEORY", "PRACTICAL", "BOTH"):
        raise ValueError("Choose theory, practical or both")
    if int(options.get("papers_per_section", 0)) not in (0, 1, 2, 3):
        raise ValueError("Choose all papers or 1–3 papers per section")
    size = int(options.get("practical_batch_size") or 0)
    duration = int(180 if options.get("practical_minutes") is None else options.get("practical_minutes"))
    if not 0 <= size <= 500 or not 1 <= duration <= 180:
        raise ValueError("Practical batch size must be 1–500 (or automatic), and duration 1–180 minutes")
    if int(options.get("max_exams_per_day", 1)) != 1:
        raise ValueError("The examination policy permits one paper per section per day")
    targets = options.get("target_sections")
    if targets is not None and (not isinstance(targets, list) or any(not isinstance(v, str) or not v.strip() for v in targets) or len(targets) != len(set(targets))):
        raise ValueError("target_sections must be a list of unique section names")
    selected = options.get("selected_subjects")
    if selected is not None and (not isinstance(selected, list) or any(not isinstance(v, str) or not v.strip() for v in selected) or len(selected) != len(set(selected))):
        raise ValueError("selected_subjects must be a list of unique subject codes")
    _validate_time_windows(options, duration)
    _validate_session_time_overrides(options, duration)
    excluded = options.get("excluded_dates") or []
    if not isinstance(excluded, list) or len(excluded) > 31 or any(not isinstance(day, str) for day in excluded):
        raise ValueError("Provide up to 31 excluded dates in YYYY-MM-DD format")
    for day in excluded:
        date.fromisoformat(day)


def exam_dates(options):
    start = _exam_start_date(options)
    excluded = options.get("excluded_dates") or []
    if not isinstance(excluded, list) or len(excluded) > 31:
        raise ValueError("Provide up to 31 excluded dates")
    blocked = {date.fromisoformat(day) for day in excluded}
    return [day for i in range(int(options.get("num_days", 6)))
            if (day := start + timedelta(days=i)) not in blocked]


def session_window(session, component, options, *, section=None, branch_code=None):
    return resolve_session_window(session, component, options, section=section, branch_code=branch_code)[2]


def seat_capacity(room, spacing, batch_size=0):
    capacity = int(int(room.get("capacity", 0)) * spacing)
    if "layout" in room:
        capacity = min(capacity, len(room["layout"]))
    return min(capacity, batch_size) if batch_size else capacity


def eligible_rooms(task, rooms, spacing, practical_batch_size=0):
    result = []
    for room in rooms:
        kind = room.get("room_type", "").lower()
        if not room.get("is_available", True):
            continue
        if task["component"] == "THEORY" and kind not in ExamRules.THEORY_ROOM_TYPES:
            continue
        if task["component"] == "PRACTICAL" and ("lab" not in kind or
                (task.get("gpu_required") and not room.get("gpu_capable"))):
            continue
        capacity = seat_capacity(room, spacing, practical_batch_size if task["component"] == "PRACTICAL" else 0)
        if capacity > 0:
            result.append((room["code"], capacity))
    return result


def exam_preflight(tasks, rooms, options):
    days = len(exam_dates(options))
    daily = int(options.get("max_exams_per_day", 1))
    spacing = float(options.get("spacing_factor", .5))
    demand = defaultdict(Counter)
    rows = []
    for task in tasks:
        demand[task["section"]][task["component"]] += 1
        choices = eligible_rooms(task, rooms, spacing, int(options.get("practical_batch_size") or 0))
        capacity = sum(cap for _, cap in choices)
        rows.append({**task, "suitable_rooms": len(choices), "available_seats": capacity,
                     "seat_shortfall": max(0, task["registered_students"] - capacity),
                     "approved_examiner_count": len(task["approved_examiners"])
                     if isinstance(task.get("approved_examiners"), list) else None})
    shortages = [f"{row['section']} / {row['subject']} ({row['component']}): needs {row['seat_shortfall']} more suitable seats."
                 for row in rows if row["seat_shortfall"]]
    shortages.extend(f"{row['section']} / {row['subject']}: no approved practical examiner was supplied."
                     for row in rows if row["component"] == "PRACTICAL"
                     and row["approved_examiner_count"] == 0)
    shortages.extend(f"{section} needs at least {minimum} examination days."
                     for section, counts in demand.items()
                     for minimum in [counts["PRACTICAL"] + (counts["THEORY"] + daily - 1) // daily]
                     if minimum > days)
    if not tasks:
        shortages.append("No eligible papers match these selections.")
    if not days:
        shortages.append("No dates are available in the selected window.")
    return {"papers": rows, "available_days": days, "shortages": shortages}


def audit_exams(exams, max_per_day=1, expected_count=None, room_inventory=None) -> dict[str, Any]:
    violations = []
    counters = Counter()
    days = defaultdict(list)
    rooms_by_date: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    teachers_by_date: dict[str, dict[Any, list[dict]]] = defaultdict(lambda: defaultdict(list))
    sessions_by_date: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    students_by_date: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    faculty_name_to_id = _exam_faculty_name_to_id(exams)
    for ex in exams:
        key = (ex["section"], ex["date"])
        days[key].append(ex)
        if any(_exam_intervals_overlap(ex, prior) for prior in sessions_by_date[ex["date"]][ex["section"]]):
            counters["student_clashes"] += 1
            violations.append(f"EC-01 overlapping section session: {(*key, ex['session'])}")
        sessions_by_date[ex["date"]][ex["section"]].append(ex)
        declared_rooms = [str(room) for room in ex.get("allocated_rooms", []) or []]
        allocations = ex.get("room_allocations")
        allocation_rows_valid = allocations is None or (
            isinstance(allocations, list)
            and all(
                isinstance(row, dict)
                and isinstance(row.get("room"), str)
                and bool(row["room"].strip())
                and type(row.get("students_allocated")) is int
                and row["students_allocated"] >= 0
                and type(row.get("exam_capacity")) is int
                and row["exam_capacity"] >= 0
                for row in allocations
            )
        )
        allocated_rows = (
            [row["room"] for row in allocations
             if isinstance(row, dict) and isinstance(row.get("room"), str) and row["room"].strip()]
            if isinstance(allocations, list) else None
        )
        if allocations is not None and not allocation_rows_valid:
            counters["venue_violations"] += 1
            violations.append(f"EC-06 malformed room allocation rows: {key}")
        if allocated_rows is not None:
            if Counter(declared_rooms) != Counter(allocated_rows):
                counters["venue_violations"] += 1
                violations.append(f"EC-06 allocated room list does not match room allocations: {key}")
            # Room occupancy must be checked from persisted allocation rows;
            # allocated_rooms is a redundant display field and may be stale.
            rooms_to_check = allocated_rows
        else:
            rooms_to_check = declared_rooms
        for room in rooms_to_check:
            rk = (ex["date"], ex["session"], room)
            if any(_exam_intervals_overlap(ex, prior) for prior in rooms_by_date[ex["date"]][room]):
                counters["room_clashes"] += 1
                violations.append(f"EC-03 room clash: {rk}")
            rooms_by_date[ex["date"]][room].append(ex)
        invigilators = ex.get("invigilators", [])
        invigilator_ids = ex.get("invigilator_ids", [])
        for index, inv in enumerate(invigilators):
            faculty_id = invigilator_ids[index] if index < len(invigilator_ids) else None
            identity = _resolved_faculty_identity(faculty_id, inv, faculty_name_to_id)
            ik = (ex["date"], ex["session"], identity)
            if any(_exam_intervals_overlap(ex, prior) for prior in teachers_by_date[ex["date"]][identity]):
                counters["invigilator_clashes"] += 1
                violations.append(f"EC-04 invigilator clash: {ik}")
            teachers_by_date[ex["date"]][identity].append(ex)
            if _faculty_name_key(inv) in {
                _faculty_name_key(name) for name in ex.get("course_teachers", [])
            }:
                counters["self_invigilation_clashes"] += 1
                violations.append(f"EC-05 self-invigilation: {inv}")
        if isinstance(allocations, list):
            if allocation_rows_valid:
                if sum(r["students_allocated"] for r in allocations) != ex["registered_students"] or any(r["students_allocated"] > r["exam_capacity"] for r in allocations):
                    counters["capacity_violations"] += 1
                    violations.append(f"EC-03 insufficient seating: {key}")
                if len(ex.get("invigilators", [])) != len(allocations):
                    counters["invigilator_clashes"] += 1
                    violations.append(f"EC-04 missing room invigilator: {key}")
                for room in allocations:
                    seat_labels = set()
                    room_code = room.get("room")
                    inventory = (room_inventory or {}).get(room_code)
                    inventory_map = {}
                    if isinstance(inventory, dict):
                        inventory_map = {str(label): bool(accessible) for label, accessible in inventory.items()}
                    elif isinstance(inventory, list):
                        inventory_map = {
                            item.get("label"): bool(item.get("accessible", False))
                            for item in inventory
                            if isinstance(item, dict) and isinstance(item.get("label"), str)
                        }
                    assigned_rows = room.get("student_seats", [])
                    if assigned_rows and not inventory_map:
                        counters["seat_inventory_violations"] += 1
                        violations.append(f"EC-10 missing seat inventory for allocated room {room_code}")
                    for student in room.get("student_seats", []):
                        sid = student["student_id"]
                        if any(_exam_intervals_overlap(ex, prior) for prior in students_by_date[ex["date"]][sid]) or student["seat"] in seat_labels:
                            counters["student_clashes"] += 1
                            violations.append(f"EC-08 overlapping student or assigned seat in {key}")
                        students_by_date[ex["date"]][sid].append(ex)
                        seat_labels.add(student["seat"])
                        if inventory and student["seat"] not in inventory_map:
                            counters["seat_inventory_violations"] += 1
                            violations.append(f"EC-10 unknown seat {student['seat']} in room {room_code}")
                        if student.get("accessible", False) and inventory and not inventory_map.get(student["seat"], False):
                            counters["accessibility_violations"] += 1
                            violations.append(f"EC-11 accessible student assigned to inaccessible seat in room {room_code}")
                    if assigned_rows and len(assigned_rows) != int(room.get("students_allocated", -1)):
                        counters["seat_inventory_violations"] += 1
                        violations.append(f"EC-10 seat assignment count does not match students allocated in room {room_code}")
                    if not room.get("is_available", True) or "virtual" in room.get("room_type", "") or (ex.get("component") == "THEORY" and room.get("room_type") not in ExamRules.THEORY_ROOM_TYPES) or (ex.get("component") == "PRACTICAL" and ("lab" not in room.get("room_type", "") or (ex.get("gpu_required") and not room.get("gpu_capable")))):
                        counters["venue_violations"] += 1
                        violations.append(f"EC-06 unsuitable venue: {room['room']}")
        if ex.get("examiner"):
            course_teacher_keys = {
                _faculty_name_key(name) for name in ex.get("course_teachers", []) if _faculty_name_key(name)
            }
            examiner_name = str(ex["examiner"]).strip()
            if _faculty_name_key(examiner_name) and _faculty_name_key(examiner_name) in course_teacher_keys:
                counters["self_invigilation_clashes"] += 1
                violations.append(f"EC-05 practical examiner is a course teacher: {examiner_name}")
            examiner_identity = _resolved_faculty_identity(
                ex.get("examiner_id"), ex["examiner"], faculty_name_to_id)
            if any(_exam_intervals_overlap(ex, prior) for prior in teachers_by_date[ex["date"]][examiner_identity]):
                counters["invigilator_clashes"] += 1
                violations.append(f"EC-09 examiner has overlapping duties: {ex['examiner']}")
            teachers_by_date[ex["date"]][examiner_identity].append(ex)
    for key, values in days.items():
        cap = 1 if any(e.get("component") == "PRACTICAL" for e in values) else max_per_day
        if len(values) > cap:
            counters["student_clashes"] += len(values) - cap
            violations.append(f"EC-01 daily paper limit: {key}")
    if expected_count is not None and len(exams) != expected_count:
        counters["missing_papers"] += abs(expected_count - len(exams))
        violations.append("EC-07 incomplete paper allocation")
    for key in ("student_clashes", "room_clashes", "invigilator_clashes", "self_invigilation_clashes",
                "seat_inventory_violations", "accessibility_violations"):
        counters.setdefault(key, 0)
    total = sum(counters.values())
    return {**counters, "hard_violations": total, "is_valid": total == 0, "violations": violations}


def _assign_exam_duties(tasks, faculty, canonical_faculty_indexes, solver, starts, room_choices, time_limit, options=None):
    """Find a valid invigilator/examiner assignment for one fixed paper schedule using real clock intervals."""
    duty_model = cp_model.CpModel()
    duty_intervals, duties = defaultdict(list), defaultdict(list)
    allocations, duty_choices, examiner_choices = [], {}, {}
    for i, task in enumerate(tasks):
        when = solver.value(starts[i])
        day_idx, sess_idx = divmod(when, 2)
        if options is not None:
            sess_name = "MORNING" if sess_idx == 0 else "AFTERNOON"
            s_min, e_min, _, _ = resolve_session_window(
                sess_name, task["component"], options,
                section=task.get("section"), branch_code=task.get("branch_code"),
            )
            iv_start = day_idx * 1440 + s_min
            iv_dur = max(1, e_min - s_min)
            iv_end = iv_start + iv_dur
        else:
            iv_start, iv_dur, iv_end = when, 1, when + 1
        selected = [(j, cap) for j, chosen, cap in room_choices[i] if solver.value(chosen)]
        allocations.append(selected)
        for j, _ in selected:
            candidates = []
            course_teacher_keys = {_faculty_name_key(name) for name in task["course_teachers"]}
            for f in canonical_faculty_indexes:
                member = faculty[f]
                if _faculty_name_key(member["name"]) in course_teacher_keys:
                    continue
                chosen = duty_model.new_bool_var(f"duty_{i}_{j}_{f}")
                duty_intervals[f].append(duty_model.new_optional_interval_var(iv_start, iv_dur, iv_end, chosen, f"inv_{i}_{j}_{f}"))
                duties[f].append(chosen)
                candidates.append((f, chosen))
            if not candidates:
                return cp_model.INFEASIBLE, None, None, None, None, f"No independent invigilator for {task['subject']}."
            duty_model.add_exactly_one(c for _, c in candidates)
            duty_choices[i, j] = candidates
        if "approved_examiners" in task:
            examiners = []
            approved_examiner_keys = {_faculty_name_key(name) for name in task["approved_examiners"]}
            for f in canonical_faculty_indexes:
                member = faculty[f]
                if _faculty_name_key(member["name"]) not in approved_examiner_keys:
                    continue
                chosen = duty_model.new_bool_var(f"examiner_{i}_{f}")
                duty_intervals[f].append(duty_model.new_optional_interval_var(iv_start, iv_dur, iv_end, chosen, f"assessment_{i}_{f}"))
                duties[f].append(chosen)
                examiners.append((f, chosen))
            if not examiners:
                return cp_model.INFEASIBLE, None, None, None, None, f"No approved examiner for practical paper {task['subject']}."
            duty_model.add_exactly_one(choice for _, choice in examiners)
            examiner_choices[i] = examiners
    for intervals in duty_intervals.values():
        duty_model.add_no_overlap(intervals)
    max_duties = duty_model.new_int_var(0, len(tasks), "maximum_duty_load")
    for choices in duties.values():
        duty_model.add(sum(choices) <= max_duties)
    duty_model.minimize(max_duties)
    duty_solver = cp_model.CpSolver()
    duty_solver.parameters.max_time_in_seconds = max(0.1, min(20, time_limit))
    duty_solver.parameters.num_search_workers = 8
    status = duty_solver.solve(duty_model)
    return status, duty_solver, allocations, duty_choices, examiner_choices, None


def plan_exams(tasks, rooms, faculty, options):
    validate_options(options)
    dates = exam_dates(options)
    days = len(dates)
    daily_cap = int(options.get("max_exams_per_day", 1))
    spacing = float(options.get("spacing_factor", .5))
    rooms = [r for r in rooms if r.get("is_available", True) and "virtual" not in r.get("room_type", "").lower() and int(r.get("capacity", 0)) > 0]
    base = {"exam_type": options.get("exam_type", "MID_TERM_1"), "spacing_factor": spacing, "max_exams_per_day": daily_cap, "requested_papers": len(tasks)}

    def failure(reason, *, status="INFEASIBLE"):
        return {**base, "status": status, "metrics_status": "NOT_MEASURED",
                "diagnostics": [reason], "scheduled_exams": [], "total_exams_scheduled": 0,
                "hard_violations": None,
                "audit_report": {"is_valid": False, "metrics_status": "NOT_MEASURED",
                                 "hard_violations": None, "violations": [reason]}}

    preflight = exam_preflight(tasks, rooms, options)
    if preflight["shortages"]:
        return failure(" ".join(preflight["shortages"][:8]))
    model = cp_model.CpModel()
    starts, room_choices = [], []
    room_intervals, section_intervals, section_days = defaultdict(list), defaultdict(list), defaultdict(list)
    practical_days, student_intervals = defaultdict(list), defaultdict(list)
    for i, task in enumerate(tasks):
        start = model.new_int_var(0, days * 2 - 1, f"session_{i}")
        starts.append(start)
        day = model.new_int_var(0, days - 1, f"day_{i}")
        is_pm = model.new_bool_var(f"is_pm_{i}")
        model.add(start == 2 * day + is_pm)
        m_start, m_end, _, _ = resolve_session_window(
            "MORNING", task["component"], options,
            section=task.get("section"), branch_code=task.get("branch_code"),
        )
        a_start, a_end, _, _ = resolve_session_window(
            "AFTERNOON", task["component"], options,
            section=task.get("section"), branch_code=task.get("branch_code"),
        )
        clock_start = model.new_int_var(0, days * 1440, f"cstart_{i}")
        clock_end = model.new_int_var(0, days * 1440, f"cend_{i}")
        clock_dur = model.new_int_var(1, 1440, f"cdur_{i}")
        model.add(clock_start == day * 1440 + m_start + is_pm * (a_start - m_start))
        model.add(clock_end == day * 1440 + m_end + is_pm * (a_end - m_end))
        model.add(clock_dur == (m_end - m_start) + is_pm * ((a_end - a_start) - (m_end - m_start)))
        interval = model.new_interval_var(clock_start, clock_dur, clock_end, f"paper_{i}")
        section_intervals[task["section"]].append(interval)
        for student in task.get("roster", []):
            student_intervals[student["student_id"]].append(interval)
        for d in range(days):
            present = model.new_bool_var(f"on_{i}_{d}")
            model.add(day == d).only_enforce_if(present)
            model.add(day != d).only_enforce_if(present.Not())
            section_days[task["section"], d].append(present)
            if task["component"] == "PRACTICAL":
                practical_days[task["section"], d].append(present)
        choices = []
        accessible_choices = []
        for j, room in enumerate(rooms):
            kind = room.get("room_type", "").lower()
            if task["component"] == "PRACTICAL" and ("lab" not in kind or (task.get("gpu_required") and not room.get("gpu_capable"))):
                continue
            if task["component"] == "THEORY" and kind not in ExamRules.THEORY_ROOM_TYPES:
                continue
            cap = seat_capacity(room, spacing, int(options.get("practical_batch_size") or 0) if task["component"] == "PRACTICAL" else 0)
            if not cap:
                continue
            chosen = model.new_bool_var(f"room_{i}_{j}")
            room_intervals[j].append(model.new_optional_interval_var(clock_start, clock_dur, clock_end, chosen, f"venue_{i}_{j}"))
            choices.append((j, chosen, cap))
            accessible_choices.append(chosen * sum(access for _, access in room.get("layout", [])[:cap]))
        if sum(cap for _, _, cap in choices) < task["registered_students"]:
            return failure(f"Insufficient suitable seating for {task['section']} — {task['subject']} ({task['component']}, {task['registered_students']} students).")
        model.add(sum(chosen * cap for _, chosen, cap in choices) >= task["registered_students"])
        accessible_needed = sum(student["accessible"] for student in task.get("roster", []))
        if accessible_needed:
            model.add(sum(accessible_choices) >= accessible_needed)
        room_choices.append(choices)
    for intervals in [*room_intervals.values(), *section_intervals.values(), *student_intervals.values()]:
        model.add_no_overlap(intervals)
    for key, present in section_days.items():
        model.add(sum(present) <= daily_cap)
        for practical in practical_days[key]:
            model.add(sum(present) <= 1).only_enforce_if(practical)
    model.minimize(sum(c for choices in room_choices for _, c, _ in choices) * (days * len(tasks) * 2 + 1) + sum(starts))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 35
    solver.parameters.num_search_workers = 8
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return failure(
            "No feasible allocation within the window and resource limits. Increase days, reduce selected papers, or provide suitable rooms."
            if status == cp_model.INFEASIBLE else
            "The solver could not confirm a feasible allocation within its time limit.",
            status="INFEASIBLE" if status == cp_model.INFEASIBLE else "UNKNOWN",
        )

    # Match one independent invigilator per allocated room, balancing duties.
    # The database normally provides one row per faculty ID. Synthetic/legacy
    # callers may repeat an ID with spelling variants, so create only one set
    # of CP-SAT duty variables for each real identity.
    canonical_faculty_indexes = []
    seen_faculty_identities = set()
    faculty_name_to_id = _faculty_alias_index(faculty)
    for f, member in enumerate(faculty):
        identity = _faculty_record_identity(member, faculty_name_to_id)
        if identity in seen_faculty_identities:
            continue
        seen_faculty_identities.add(identity)
        canonical_faculty_indexes.append(f)
    retry_deadline = monotonic() + 20.0
    reschedule_attempts = 0
    while True:
        remaining = retry_deadline - monotonic()
        if remaining <= 0:
            return failure(
                "A feasible paper allocation was found, but invigilation could not be resolved within the bounded rescheduling budget.",
                status="UNKNOWN",
            )
        duty_status, duty_solver, allocations, duty_choices, examiner_choices, duty_error = _assign_exam_duties(
            tasks, faculty, canonical_faculty_indexes, solver, starts, room_choices, remaining, options=options,
        )
        if duty_error:
            return failure(duty_error)
        if duty_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            break
        if duty_status != cp_model.INFEASIBLE:
            return failure(
                "The solver could not confirm a feasible invigilation assignment within its time limit.",
                status="UNKNOWN",
            )
        if reschedule_attempts >= 8:
            return failure(
                "A feasible paper allocation was found, but invigilation remained infeasible after bounded rescheduling.",
                status="UNKNOWN",
            )
        attempted_start_values = [solver.value(start) for start in starts]
        model.add_forbidden_assignments(starts, [attempted_start_values])
        reschedule_attempts += 1
        remaining = retry_deadline - monotonic()
        if remaining <= 0:
            return failure(
                "A feasible paper allocation was found, but invigilation could not be resolved within the bounded rescheduling budget.",
                status="UNKNOWN",
            )
        solver.parameters.max_time_in_seconds = remaining
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE:
            return failure("No feasible allocation satisfies the paper, room, and invigilation constraints.")
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return failure(
                "The solver could not confirm an alternate paper allocation within its time limit.",
                status="UNKNOWN",
            )
    if duty_solver is None or allocations is None or duty_choices is None or examiner_choices is None:
        return failure("Exam duty solver did not return assignments.")
    exams = []
    for i, task in enumerate(tasks):
        when = solver.value(starts[i])
        remaining, seats = task["registered_students"], []
        for j, cap in allocations[i]:
            invigilator_index = next(f for f, chosen in duty_choices[i, j] if duty_solver.value(chosen))
            invigilator = faculty[invigilator_index]
            inv = invigilator["name"]
            count = min(remaining, cap)
            remaining -= count
            seats.append({"room": rooms[j]["code"], "exam_capacity": cap, "students_allocated": count,
                          "invigilator": inv, "invigilator_id": invigilator.get("id"),
                          "room_type": rooms[j]["room_type"], "gpu_capable": rooms[j].get("gpu_capable", False),
                          "is_available": True})
        if task["component"] == "PRACTICAL":
            for number, allocation in enumerate(seats, 1):
                allocation["batch"] = number
        roster = task.get("roster", [])
        if roster:
            usable = [(index, label, accessible) for index, (j, cap) in enumerate(allocations[i])
                      for label, accessible in rooms[j]["layout"][:cap]]
            usable.sort(key=lambda place: (not place[2], place[0], place[1]))
            ordered = sorted(roster, key=lambda student: (not student["accessible"], student["student_id"]))
            for room in seats:
                room["students_allocated"] = 0
                room["student_seats"] = []
            for student, (index, label, _) in zip(ordered, usable):
                seats[index]["students_allocated"] += 1
                seats[index]["student_seats"].append({"student_id": student["student_id"], "name": student["name"],
                                                      "seat": label, "accessible": bool(student.get("accessible", False))})
        session_name = "MORNING" if when % 2 == 0 else "AFTERNOON"
        start_min, end_min, window, timing_source = resolve_session_window(
            session_name, task["component"], options,
            section=task.get("section"), branch_code=task.get("branch_code"),
        )
        examiner_index = next((f for f, selected in examiner_choices.get(i, []) if duty_solver.value(selected)), None)
        examiner = faculty[examiner_index] if examiner_index is not None else None
        exams.append({**{k: v for k, v in task.items() if k not in ("roster", "approved_examiners")},
                      "examiner": examiner["name"] if examiner else "",
                      "examiner_id": examiner.get("id") if examiner else None,
                      "exam_id": f"EXAM_{i}", "date": dates[when // 2].isoformat(), "session": session_name,
                      "period": when % 2, "time_window": window,
                      "start_minutes": start_min, "end_minutes": end_min, "timing_source": timing_source,
                      "allocated_rooms": [r["room"] for r in seats],
                      "invigilators": [r["invigilator"] for r in seats],
                      "invigilator_ids": [r.get("invigilator_id") for r in seats],
                      "room_allocations": seats, "seats_allocated": sum(r["students_allocated"] for r in seats),
                      "available_seats": sum(r["exam_capacity"] for r in seats)})
    exams.sort(key=lambda e: (e["date"], e["period"], e["section"], e["subject"]))
    room_inventory = {
        room["code"]: {label: bool(accessible) for label, accessible in room.get("layout", [])}
        for room in rooms if "layout" in room
    }
    audit = audit_exams(exams, daily_cap, len(tasks), room_inventory=room_inventory)
    if not audit["is_valid"]:
        return failure("Generated plan failed independent validation: " + "; ".join(audit["violations"]))
    invigilators_list = [
        inv for ex in exams
        if isinstance(ex.get("invigilators"), list)
        for inv in ex["invigilators"]
    ]
    return {**base, "status": "COMPLETED", "metrics_status": "MEASURED",
            "total_exams_scheduled": len(exams), "hard_violations": 0, "scheduled_exams": exams,
            "audit_report": audit, "diagnostics": [],
            "invigilator_duty_summary": dict(Counter(invigilators_list))}
