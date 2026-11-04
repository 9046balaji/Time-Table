"""Pure interval-based examination planner. No persistence or forced fallback."""
from collections import Counter, defaultdict
from datetime import date, time, timedelta
from ortools.sat.python import cp_model
from backend.solver.constraints import ExamRules


def validate_options(options):
    date.fromisoformat(options.get("start_date", "2026-10-12"))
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
    windows = {}
    for name, default in (("morning_start", "09:30"), ("morning_end", "12:30"),
                          ("afternoon_start", "13:30"), ("afternoon_end", "16:30")):
        try:
            parsed = time.fromisoformat(options.get(name, default))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be a valid 24-hour time") from exc
        if parsed.second or parsed.microsecond:
            raise ValueError("Examination times must use 15-minute increments")
        minutes = parsed.hour * 60 + parsed.minute
        if minutes % 15:
            raise ValueError("Examination times must use 15-minute increments")
        windows[name] = minutes
    if not (windows["morning_start"] < windows["morning_end"] <= windows["afternoon_start"] < windows["afternoon_end"]):
        raise ValueError("Morning and afternoon sessions must be ordered and must not overlap")
    practical_minutes = int(180 if options.get("practical_minutes") is None else options.get("practical_minutes"))
    if practical_minutes > min(windows["morning_end"] - windows["morning_start"], windows["afternoon_end"] - windows["afternoon_start"]):
        raise ValueError("Practical duration must fit inside both examination sessions")
    excluded = options.get("excluded_dates") or []
    if not isinstance(excluded, list) or len(excluded) > 31 or any(not isinstance(day, str) for day in excluded):
        raise ValueError("Provide up to 31 excluded dates in YYYY-MM-DD format")
    for day in excluded:
        date.fromisoformat(day)


def exam_dates(options):
    start = date.fromisoformat(options.get("start_date", "2026-10-12"))
    excluded = options.get("excluded_dates") or []
    if not isinstance(excluded, list) or len(excluded) > 31:
        raise ValueError("Provide up to 31 excluded dates")
    blocked = {date.fromisoformat(day) for day in excluded}
    return [day for i in range(int(options.get("num_days", 6)))
            if (day := start + timedelta(days=i)) not in blocked]


def session_window(session, component, options):
    if session == "MORNING":
        start_key, end_key = "morning_start", "morning_end"
    else:
        start_key, end_key = "afternoon_start", "afternoon_end"
    start = time.fromisoformat(options.get(start_key, "09:30" if session == "MORNING" else "13:30"))
    end = time.fromisoformat(options.get(end_key, "12:30" if session == "MORNING" else "16:30"))
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    if component == "PRACTICAL":
        end_minutes = start_minutes + int(options.get("practical_minutes") or 180)
    return f"{start_minutes // 60:02d}:{start_minutes % 60:02d}–{end_minutes // 60:02d}:{end_minutes % 60:02d}"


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


def audit_exams(exams, max_per_day=1, expected_count=None):
    violations = []
    counters = Counter()
    days, rooms, teachers, sessions, students = defaultdict(list), set(), set(), set(), set()
    for ex in exams:
        key = (ex["section"], ex["date"])
        days[key].append(ex)
        sk = (*key, ex["session"])
        if sk in sessions:
            counters["student_clashes"] += 1
            violations.append(f"EC-01 overlapping section session: {sk}")
        sessions.add(sk)
        for room in ex.get("allocated_rooms", []):
            rk = (ex["date"], ex["session"], room)
            if rk in rooms:
                counters["room_clashes"] += 1
                violations.append(f"EC-03 room clash: {rk}")
            rooms.add(rk)
        for inv in ex.get("invigilators", []):
            ik = (ex["date"], ex["session"], inv)
            if ik in teachers:
                counters["invigilator_clashes"] += 1
                violations.append(f"EC-04 invigilator clash: {ik}")
            teachers.add(ik)
            if inv in ex.get("course_teachers", []):
                counters["self_invigilation_clashes"] += 1
                violations.append(f"EC-05 self-invigilation: {inv}")
        allocations = ex.get("room_allocations")
        if allocations is not None:
            if sum(r["students_allocated"] for r in allocations) != ex["registered_students"] or any(r["students_allocated"] > r["exam_capacity"] for r in allocations):
                counters["capacity_violations"] += 1
                violations.append(f"EC-03 insufficient seating: {key}")
            if len(ex.get("invigilators", [])) != len(allocations):
                counters["invigilator_clashes"] += 1
                violations.append(f"EC-04 missing room invigilator: {key}")
            for room in allocations:
                seat_labels = set()
                for student in room.get("student_seats", []):
                    student_key = (ex["date"], ex["session"], student["student_id"])
                    if student_key in students or student["seat"] in seat_labels:
                        counters["student_clashes"] += 1
                        violations.append(f"EC-08 overlapping student or assigned seat in {key}")
                    students.add(student_key)
                    seat_labels.add(student["seat"])
                if not room.get("is_available", True) or "virtual" in room.get("room_type", "") or (ex.get("component") == "THEORY" and room.get("room_type") not in ExamRules.THEORY_ROOM_TYPES) or (ex.get("component") == "PRACTICAL" and ("lab" not in room.get("room_type", "") or (ex.get("gpu_required") and not room.get("gpu_capable")))):
                    counters["venue_violations"] += 1
                    violations.append(f"EC-06 unsuitable venue: {room['room']}")
        if ex.get("examiner"):
            examiner_key = (ex["date"], ex["session"], ex["examiner"])
            if examiner_key in teachers:
                counters["invigilator_clashes"] += 1
                violations.append(f"EC-09 examiner has overlapping duties: {ex['examiner']}")
            teachers.add(examiner_key)
    for key, values in days.items():
        cap = 1 if any(e.get("component") == "PRACTICAL" for e in values) else max_per_day
        if len(values) > cap:
            counters["student_clashes"] += len(values) - cap
            violations.append(f"EC-01 daily paper limit: {key}")
    if expected_count is not None and len(exams) != expected_count:
        counters["missing_papers"] += abs(expected_count - len(exams))
        violations.append("EC-07 incomplete paper allocation")
    for key in ("student_clashes", "room_clashes", "invigilator_clashes", "self_invigilation_clashes"):
        counters.setdefault(key, 0)
    total = sum(counters.values())
    return {**counters, "hard_violations": total, "is_valid": total == 0, "violations": violations}


def plan_exams(tasks, rooms, faculty, options):
    validate_options(options)
    dates = exam_dates(options)
    days = len(dates)
    daily_cap = int(options.get("max_exams_per_day", 1))
    spacing = float(options.get("spacing_factor", .5))
    rooms = [r for r in rooms if r.get("is_available", True) and "virtual" not in r.get("room_type", "").lower() and int(r.get("capacity", 0)) > 0]
    base = {"exam_type": options.get("exam_type", "MID_TERM_1"), "spacing_factor": spacing, "max_exams_per_day": daily_cap, "requested_papers": len(tasks)}

    def failure(reason):
        return {**base, "status": "INFEASIBLE", "diagnostics": [reason], "scheduled_exams": [], "total_exams_scheduled": 0, "hard_violations": 0, "audit_report": {"is_valid": False, "hard_violations": 0, "violations": [reason]}}

    preflight = exam_preflight(tasks, rooms, options)
    if preflight["shortages"]:
        return failure(" ".join(preflight["shortages"][:8]))
    model = cp_model.CpModel()
    starts, room_choices = [], []
    room_intervals, section_intervals, section_days = defaultdict(list), defaultdict(list), defaultdict(list)
    practical_days, student_intervals = defaultdict(list), defaultdict(list)
    for i, task in enumerate(tasks):
        start = model.NewIntVar(0, days * 2 - 1, f"session_{i}")
        end = model.NewIntVar(1, days * 2, f"end_{i}")
        interval = model.NewIntervalVar(start, 1, end, f"paper_{i}")
        section_intervals[task["section"]].append(interval)
        for student in task.get("roster", []):
            student_intervals[student["student_id"]].append(interval)
        starts.append(start)
        day = model.NewIntVar(0, days - 1, f"day_{i}")
        model.AddDivisionEquality(day, start, 2)
        for d in range(days):
            present = model.NewBoolVar(f"on_{i}_{d}")
            model.Add(day == d).OnlyEnforceIf(present)
            model.Add(day != d).OnlyEnforceIf(present.Not())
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
            chosen = model.NewBoolVar(f"room_{i}_{j}")
            room_intervals[j].append(model.NewOptionalIntervalVar(start, 1, end, chosen, f"venue_{i}_{j}"))
            choices.append((j, chosen, cap))
            accessible_choices.append(chosen * sum(access for _, access in room.get("layout", [])[:cap]))
        if sum(cap for _, _, cap in choices) < task["registered_students"]:
            return failure(f"Insufficient suitable seating for {task['section']} — {task['subject']} ({task['component']}, {task['registered_students']} students).")
        model.Add(sum(chosen * cap for _, chosen, cap in choices) >= task["registered_students"])
        accessible_needed = sum(student["accessible"] for student in task.get("roster", []))
        if accessible_needed:
            model.Add(sum(accessible_choices) >= accessible_needed)
        room_choices.append(choices)
    for intervals in [*room_intervals.values(), *section_intervals.values(), *student_intervals.values()]:
        model.AddNoOverlap(intervals)
    for key, present in section_days.items():
        model.Add(sum(present) <= daily_cap)
        for practical in practical_days[key]:
            model.Add(sum(present) <= 1).OnlyEnforceIf(practical)
    model.Minimize(sum(c for choices in room_choices for _, c, _ in choices) * (days * len(tasks) * 2 + 1) + sum(starts))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 35
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return failure("No feasible allocation within the window and resource limits. Increase days, reduce selected papers, or provide suitable rooms.")

    # Match one independent invigilator per allocated room, balancing duties.
    duty_model = cp_model.CpModel()
    duty_intervals, duties = defaultdict(list), defaultdict(list)
    allocations, duty_choices, examiner_choices = [], {}, {}
    for i, task in enumerate(tasks):
        when = solver.Value(starts[i])
        selected = [(j, cap) for j, chosen, cap in room_choices[i] if solver.Value(chosen)]
        allocations.append(selected)
        for j, _ in selected:
            candidates = []
            for f, member in enumerate(faculty):
                if member["name"] in task["course_teachers"]:
                    continue
                chosen = duty_model.NewBoolVar(f"duty_{i}_{j}_{f}")
                duty_intervals[f].append(duty_model.NewOptionalIntervalVar(when, 1, when + 1, chosen, f"inv_{i}_{j}_{f}"))
                duties[f].append(chosen)
                candidates.append((f, chosen))
            if not candidates:
                return failure(f"No independent invigilator for {task['subject']}.")
            duty_model.AddExactlyOne(c for _, c in candidates)
            duty_choices[i, j] = candidates
        if "approved_examiners" in task:
            examiners = []
            for f, member in enumerate(faculty):
                if member["name"] not in task["approved_examiners"]:
                    continue
                chosen = duty_model.NewBoolVar(f"examiner_{i}_{f}")
                duty_intervals[f].append(duty_model.NewOptionalIntervalVar(when, 1, when + 1, chosen, f"assessment_{i}_{f}"))
                duties[f].append(chosen)
                examiners.append((f, chosen))
            if not examiners:
                return failure(f"No approved examiner for practical paper {task['subject']}.")
            duty_model.AddExactlyOne(choice for _, choice in examiners)
            examiner_choices[i] = examiners
    for intervals in duty_intervals.values():
        duty_model.AddNoOverlap(intervals)
    max_duties = duty_model.NewIntVar(0, len(tasks), "maximum_duty_load")
    for choices in duties.values():
        duty_model.Add(sum(choices) <= max_duties)
    duty_model.Minimize(max_duties)
    duty_solver = cp_model.CpSolver()
    duty_solver.parameters.max_time_in_seconds = 20
    duty_solver.parameters.num_search_workers = 8
    if duty_solver.Solve(duty_model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return failure("No independent, non-overlapping invigilation assignment. Reduce simultaneous papers or increase the window.")
    exams = []
    for i, task in enumerate(tasks):
        when = solver.Value(starts[i])
        remaining, seats = task["registered_students"], []
        for j, cap in allocations[i]:
            inv = next(faculty[f]["name"] for f, chosen in duty_choices[i, j] if duty_solver.Value(chosen))
            count = min(remaining, cap)
            remaining -= count
            seats.append({"room": rooms[j]["code"], "exam_capacity": cap, "students_allocated": count, "invigilator": inv, "room_type": rooms[j]["room_type"], "gpu_capable": rooms[j].get("gpu_capable", False), "is_available": True})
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
                seats[index]["student_seats"].append({"student_id": student["student_id"], "name": student["name"], "seat": label})
        session_name = "MORNING" if when % 2 == 0 else "AFTERNOON"
        window = session_window(session_name, task["component"], options)
        exams.append({**{k: v for k, v in task.items() if k not in ("roster", "approved_examiners")}, "examiner": next((faculty[f]["name"] for f, selected in examiner_choices.get(i, []) if duty_solver.Value(selected)), ""), "exam_id": f"EXAM_{i}", "date": dates[when // 2].isoformat(), "session": session_name, "period": when % 2, "time_window": window, "allocated_rooms": [r["room"] for r in seats], "invigilators": [r["invigilator"] for r in seats], "room_allocations": seats, "seats_allocated": sum(r["exam_capacity"] for r in seats)})
    exams.sort(key=lambda e: (e["date"], e["period"], e["section"], e["subject"]))
    audit = audit_exams(exams, daily_cap, len(tasks))
    if not audit["is_valid"]:
        return failure("Generated plan failed independent validation: " + "; ".join(audit["violations"]))
    return {**base, "status": "COMPLETED", "total_exams_scheduled": len(exams), "hard_violations": 0, "scheduled_exams": exams, "audit_report": audit, "diagnostics": [], "invigilator_duty_summary": dict(Counter(inv for ex in exams for inv in ex["invigilators"]))}
