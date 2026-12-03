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
        c_slots = 3 if c_item.get("subject_type") == "P" and c_item.get("weekly_hours", 0) == 3 else (2 if c_item.get("subject_type") == "P" else 1)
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

# Test batch decomposition solving
print("Testing batch decomposition solving for 8 sections...")
from collections import defaultdict
from solver.conflict_checker import ConflictChecker

batches = [
    ["III AIML-A", "III AIML-B"],
    ["III AIML-C", "III AIML-D"],
    ["III CS", "III CSBS"],
    ["III DS-A", "III DS-B"]
]

solver = CPSATSolver(SolverConfig(timeout_seconds=30))
occupied_rooms = set()
occupied_facs = set()
all_entries = []

import time
t0 = time.time()
for b_idx, batch_secs in enumerate(batches, 1):
    b_slist = [{"id": s, "student_count": 60} for s in batch_secs]
    b_subs = [ss for ss in section_subjects if ss["section_id"] in batch_secs]
    print(f"Solving Batch {b_idx} ({', '.join(batch_secs)})...")
    res = solver.solve(
        sections=b_slist,
        section_subjects=b_subs,
        rooms=room_list,
        time_slots=time_slots,
        faculty_subject_map=faculty_map,
        max_classes_per_teacher_per_day=5,
        blocked_room_slots=occupied_rooms,
        blocked_faculty_slots=occupied_facs
    )
    print(f"  Batch {b_idx} Status: {res.get('status')} in {res.get('runtime_seconds')}s, Entries: {res.get('entries_count')}")
    entries = res.get("entries", [])
    all_entries.extend(entries)
    for e in entries:
        r = str(e.get("room") or "")
        t = f"{e.get('day')}_{e.get('period')}".upper()
        if r and r != "VIRTUAL_LIBRARY":
            occupied_rooms.add((r, t))
        fac = e.get("faculty")
        if fac:
            if isinstance(fac, list):
                for f in fac:
                    occupied_facs.add((str(f).strip().upper(), t))
            else:
                occupied_facs.add((str(fac).strip().upper(), t))

total_elapsed = time.time() - t0
print(f"\nAll 4 Batches solved in {total_elapsed:.2f}s! Total Scheduled Slots: {len(all_entries)}")

# ConflictChecker audit
checker = ConflictChecker()
report = checker.detect(all_entries)
print("\n--- ConflictChecker Audit on Combined 8 Sections ---")
print(f"Physical Room Clashes:  {report.physical_room_clashes}")
print(f"Faculty Clashes:        {report.faculty_clashes}")
print(f"Student Clashes:        {report.student_clashes}")
print(f"Break Clashes:          {report.break_clashes}")
print(f"Total Hard Violations:  {report.total_hard_violations}")
print(f"Is Valid:               {report.is_valid}")
