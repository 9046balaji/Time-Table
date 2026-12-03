"""Compare a dated component CSV export with current active PostgreSQL demand.

This is a read-only diagnostic. It does not decide which snapshot is authoritative.
Run from the repository root in the heart environment. No timetable is generated.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

SQL = r"""
BEGIN TRANSACTION READ ONLY;
SELECT COALESCE(json_agg(row_to_json(x) ORDER BY x.section_subject_id,x.activity),'[]'::json)::text
FROM (
 SELECT s.name AS section, ss.id AS section_subject_id, sub.code AS subject_code,
        component.activity, component.periods, component.faculty_id
 FROM section_subjects ss
 JOIN sections s ON s.id=ss.section_id AND s.institution_id=ss.institution_id
 JOIN subjects sub ON sub.id=ss.subject_id AND sub.institution_id=ss.institution_id
 CROSS JOIN LATERAL (VALUES
   ('L',ss.lecture_slots_needed,ss.lecture_faculty_id),
   ('T',ss.tutorial_slots_needed,ss.tutorial_faculty_id),
   ('P',ss.lab_slots_needed,ss.lab_lead_faculty_id)
 ) AS component(activity,periods,faculty_id)
 WHERE ss.institution_id=1 AND s.is_active=true AND component.periods>0
) x;
ROLLBACK;
"""
FIELDS = ("section", "subject_code", "periods", "faculty_id")


def normalize(row):
    activity = str(row["activity"]).strip().upper()
    if activity not in {"L", "T", "P"}:
        raise ValueError(f"Unsupported component: {activity!r}")
    faculty = row.get("faculty_id")
    return {"section_subject_id": int(row["section_subject_id"]), "activity": activity,
            "section": str(row["section"]).strip(), "subject_code": str(row["subject_code"]).strip(),
            "periods": int(row["periods"]), "faculty_id": int(faculty) if faculty not in (None, "", "NULL") else None}


def indexed(rows):
    result = {}
    for raw in rows:
        row = normalize(raw)
        key = (row["section_subject_id"], row["activity"])
        if key in result:
            raise ValueError(f"Duplicate component key: {key}")
        if row["periods"] <= 0:
            raise ValueError(f"Non-positive component: {key}")
        result[key] = row
    return result


def compare(export_rows, live_rows):
    export, live = indexed(export_rows), indexed(live_rows)
    differences = []
    for key in sorted(export.keys() | live.keys()):
        before, current = export.get(key), live.get(key)
        if before is None:
            status = "LIVE_ONLY"
        elif current is None:
            status = "EXPORT_ONLY"
        elif any(before[field] != current[field] for field in FIELDS):
            status = "CHANGED"
        else:
            continue
        differences.append({"section_subject_id": key[0], "activity": key[1], "status": status,
                            "export": before, "live": current,
                            "changed_fields": [f for f in FIELDS if before and current and before[f] != current[f]]})
    return {"export_components": len(export), "live_components": len(live),
            "export_periods": sum(r["periods"] for r in export.values()),
            "live_periods": sum(r["periods"] for r in live.values()),
            "difference_counts": dict(Counter(d["status"] for d in differences)), "differences": differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", default="03_faculty_mapping_and_type_flags.csv")
    args = parser.parse_args()
    path = Path(args.export)
    raw = path.read_bytes()
    with path.open(encoding="utf-8-sig", newline="") as file:
        export = list(csv.DictReader(file))
    query = subprocess.run(["docker", "exec", "-i", "vfstr_postgres", "psql", "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-U", "vfstr", "-d", "timetable_db"],
                           input=SQL, capture_output=True, text=True, timeout=30, check=True)
    live = json.loads(query.stdout.strip())
    report = compare(export, live)
    report.update({"export_file": str(path), "export_sha256": hashlib.sha256(raw).hexdigest(),
                   "database": "vfstr_postgres/timetable_db", "institution_id": 1,
                   "database_query_sha256": hashlib.sha256(query.stdout.encode()).hexdigest(),
                   "authority": "UNDETERMINED", "database_access": "READ_ONLY_TRANSACTION"})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
