import sys
import json
import urllib.request
import os

sys.path.insert(0, "/app")

from solver.csat_solver import CPSATSolver, SolverConfig

API_BASE = "http://localhost:8000/api/v1"

def http_get(endpoint: str):
    url = f"{API_BASE}{endpoint}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))

status, defaults = http_get("/configure/wizard-defaults")
section_curricula = defaults.get("section_curricula", {})

# Let's test with 8 sections
target_sections = [
    "III AIML-A",
    "III AIML-B",
    "III AIML-C",
    "III AIML-D",
    "III CS",
    "III CSBS",
    "III DS-A",
    "III DS-B"
]

rooms = defaults.get("rooms", [])
room_list = [{"id": r["code"], "code": r["code"], "capacity": r.get("capacity", 66), "room_type": r.get("room_type", "classroom"), "building": r.get("block", "U-Block")} for r in rooms]
sections_list = [{"id": s, "student_count": 60} for s in target_sections]

time_slots = []
for day in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
    for period in range(1, 9):
        time_slots.append({
            "id": f"{day}_{period}",
            "day": day,
            "period": period,
            "is_blocked": False
        })

section_subjects = []
faculty_map = {}
for sec_idx, sec in enumerate(target_sections, start=1):
    curs = section_curricula.get(sec, [])
    for idx, c_item in enumerate(curs, start=101):
        sub_id = f"{sec}_{c_item['subject_code']}_{sec_idx:02d}_{idx}"
        fac_name = c_item.get("faculty_name")
        c_slots = 3 if c_item.get("subject_type") == "P" and c_item.get("weekly_hours", 0) >= 3 else (2 if c_item.get("subject_type") == "P" else 1)
        section_subjects.append({
            "section_id": sec,
            "subject_id": sub_id,
            "subject_code": c_item["subject_code"],
            "subject_type": c_item["subject_type"],
            "total_slots_needed": c_item["weekly_hours"],
            "faculty_name": fac_name,
            "co_faculty": c_item.get("co_faculty", []),
            "continuous_slots": c_slots
        })
        if fac_name:
            faculty_map.setdefault(fac_name, []).append(c_item["subject_code"])

# Let's check candidate variable count for each subject in section_subjects
# Run solver with output enabled to see where it conflicts
from ortools.sat.python import cp_model

# Let's inspect each section individually to see which sections are FEASIBLE and which are INFEASIBLE!
solver = CPSATSolver(SolverConfig(timeout_seconds=30))
for sec in target_sections:
    sec_subjs = [ss for ss in section_subjects if ss["section_id"] == sec]
    s_list = [{"id": sec, "student_count": 60}]
    res = solver.solve(
        sections=s_list,
        section_subjects=sec_subjs,
        rooms=room_list,
        time_slots=time_slots,
        faculty_subject_map=faculty_map,
        max_classes_per_teacher_per_day=5,
    )
    print(f"Section {sec:15} -> Status: {res.get('status')} (runtime: {res.get('runtime_seconds')}s)")

