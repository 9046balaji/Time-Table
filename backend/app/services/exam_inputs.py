from collections import defaultdict


def attach_exam_inputs(tasks, rooms, inputs):
    """Validate optional run-specific records without inferring enrolments or seats."""
    if inputs is None:
        return tasks, rooms
    if not isinstance(inputs, dict):
        raise ValueError("Exam inputs must be a JSON object")
    students = inputs.get("enrolments")
    layouts = inputs.get("seats")
    if not isinstance(students, list) or not isinstance(layouts, list) or not students or not layouts:
        raise ValueError("Provide both enrolments and usable seats")
    if len(students) > 30000 or len(layouts) > 10000:
        raise ValueError("The enrolment or seat inventory exceeds the import limit")
    papers = defaultdict(dict)
    student_sections = {}
    for row in students:
        if not isinstance(row, dict):
            raise ValueError("Each enrolment must be an object")
        keys = ("section", "subject", "component", "student_id", "name")
        if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > 160 for k in keys):
            raise ValueError("Each enrolment requires section, subject, component, student_id and name")
        if row["component"] not in ("THEORY", "PRACTICAL") or not isinstance(row.get("accessible", False), bool):
            raise ValueError("Invalid paper component or accessibility flag")
        key = tuple(row[k].strip() for k in keys[:3])
        identifier = row["student_id"].strip()
        if identifier in papers[key]:
            raise ValueError("Duplicate student enrolment for a paper")
        profile = (row["name"].strip(), row.get("accessible", False))
        if student_sections.setdefault(identifier, profile) != profile:
            raise ValueError("Conflicting student details across enrolments")
        papers[key][identifier] = {"student_id": identifier, "name": profile[0], "accessible": profile[1]}
    seat_map = defaultdict(dict)
    known = {r["code"] for r in rooms}
    for row in layouts:
        if not isinstance(row, dict) or not isinstance(row.get("room"), str) or row["room"] not in known:
            raise ValueError("Every seat must reference a known room code")
        if not isinstance(row.get("seat"), str) or not row["seat"].strip() or len(row["seat"]) > 40:
            raise ValueError("Every seat needs an explicit label")
        seat = row["seat"].strip()
        if seat in seat_map[row["room"]] or not isinstance(row.get("accessible", False), bool):
            raise ValueError("Duplicate seat or invalid accessibility flag")
        seat_map[row["room"]][seat] = row.get("accessible", False)
    prepared = []
    for task in tasks:
        roster = list(papers.get((task["section"], task["subject"], task["component"]), {}).values())
        if not roster:
            raise ValueError(f"Enrolments missing for {task['section']} / {task['subject']} ({task['component']})")
        prepared.append({**task, "roster": roster, "registered_students": len(roster)})
    return prepared, [{**r, "layout": sorted(seat_map[r["code"]].items(), key=lambda seat: (not seat[1], seat[0]))}
                      for r in rooms if seat_map[r["code"]]]
