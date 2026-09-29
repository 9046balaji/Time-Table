import urllib.request
import io
import zipfile
import sys
import time

BASE_URL = "http://127.0.0.1:8000"

test_cases = [
    # 1. Master & Section Bundle
    {"name": "Master Timetable Excel (V5)", "path": "/api/v1/export/excel?version_id=5", "type": "excel"},
    {"name": "All Sections Master PDF (V5)", "path": "/api/v1/export/pdf/sections?version_id=5", "type": "pdf"},
    {"name": "All Sections ZIP Bundle (V5)", "path": "/api/v1/export/zip/sections?version_id=5", "type": "zip"},

    # 2. Year-Wise (Year 2, 3, 4)
    {"name": "Year 2 Timetable Excel", "path": "/api/v1/export/excel/year/2?version_id=5", "type": "excel"},
    {"name": "Year 2 Timetable PDF", "path": "/api/v1/export/pdf/year/2?version_id=5", "type": "pdf"},
    {"name": "Year 3 Timetable Excel", "path": "/api/v1/export/excel/year/3?version_id=5", "type": "excel"},
    {"name": "Year 3 Timetable PDF", "path": "/api/v1/export/pdf/year/3?version_id=5", "type": "pdf"},
    {"name": "Year 4 Timetable Excel", "path": "/api/v1/export/excel/year/4?version_id=5", "type": "excel"},
    {"name": "Year 4 Timetable PDF", "path": "/api/v1/export/pdf/year/4?version_id=5", "type": "pdf"},

    # 3. Branch / Cohort-Wise
    {"name": "Cohort II AIML Excel", "path": "/api/v1/export/excel/cohort/II_AIML?version_id=5", "type": "excel"},
    {"name": "Cohort II AIML PDF", "path": "/api/v1/export/pdf/cohort/II_AIML?version_id=5", "type": "pdf"},
    {"name": "Cohort III AIML Excel", "path": "/api/v1/export/excel/cohort/III_AIML?version_id=5", "type": "excel"},
    {"name": "Cohort III AIML PDF", "path": "/api/v1/export/pdf/cohort/III_AIML?version_id=5", "type": "pdf"},
    {"name": "Cohort IV AIML Excel", "path": "/api/v1/export/excel/cohort/IV_AIML?version_id=5", "type": "excel"},
    {"name": "Cohort IV AIML PDF", "path": "/api/v1/export/pdf/cohort/IV_AIML?version_id=5", "type": "pdf"},
    {"name": "Cohort CS & DS Excel", "path": "/api/v1/export/excel/cohort/CS_DS?version_id=5", "type": "excel"},
    {"name": "Cohort CS & DS PDF", "path": "/api/v1/export/pdf/cohort/CS_DS?version_id=5", "type": "pdf"},
    {"name": "Cohort CSBS & IOT Excel", "path": "/api/v1/export/excel/cohort/CSBS_IOT?version_id=5", "type": "excel"},
    {"name": "Cohort CSBS & IOT PDF", "path": "/api/v1/export/pdf/cohort/CSBS_IOT?version_id=5", "type": "pdf"},
    {"name": "Cohort Special & Minors Excel", "path": "/api/v1/export/excel/cohort/SPECIAL_PG?version_id=5", "type": "excel"},
    {"name": "Cohort Special & Minors PDF", "path": "/api/v1/export/pdf/cohort/SPECIAL_PG?version_id=5", "type": "pdf"},

    # 4. Individual Sections
    {"name": "Single Section II CSBS Excel", "path": "/api/v1/export/excel/section/II%20CSBS?version_id=5", "type": "excel"},
    {"name": "Single Section II CSBS PDF", "path": "/api/v1/export/pdf/section/II%20CSBS?version_id=5", "type": "pdf"},
    {"name": "Single Section II AIML-A Excel", "path": "/api/v1/export/excel/section/II%20AIML-A?version_id=5", "type": "excel"},
    {"name": "Single Section II AIML-A PDF", "path": "/api/v1/export/pdf/section/II%20AIML-A?version_id=5", "type": "pdf"},
    {"name": "Single Section III CS Excel", "path": "/api/v1/export/excel/section/III%20CS?version_id=5", "type": "excel"},
    {"name": "Single Section III CS PDF", "path": "/api/v1/export/pdf/section/III%20CS?version_id=5", "type": "pdf"},
    {"name": "Single Section IV DS Excel", "path": "/api/v1/export/excel/section/IV%20DS?version_id=5", "type": "excel"},
    {"name": "Single Section IV DS PDF", "path": "/api/v1/export/pdf/section/IV%20DS?version_id=5", "type": "pdf"},

    # 5. Faculty All & Individual
    {"name": "All Faculty Workload Directory Excel", "path": "/api/v1/export/excel/faculty?version_id=5", "type": "excel"},
    {"name": "All Faculty Roster Booklet PDF", "path": "/api/v1/export/pdf/faculty?version_id=5", "type": "pdf"},
    {"name": "Faculty 1 Schedule Excel", "path": "/api/v1/export/excel/faculty/1?version_id=5", "type": "excel"},
    {"name": "Faculty 1 Schedule PDF", "path": "/api/v1/export/pdf/faculty/1?version_id=5", "type": "pdf"},
    {"name": "Faculty 2 Schedule Excel", "path": "/api/v1/export/excel/faculty/2?version_id=5", "type": "excel"},
    {"name": "Faculty 2 Schedule PDF", "path": "/api/v1/export/pdf/faculty/2?version_id=5", "type": "pdf"},

    # 6. Room & Venue All & Individual
    {"name": "All Rooms Utilization Excel", "path": "/api/v1/export/excel/rooms?version_id=5", "type": "excel"},
    {"name": "All Rooms Schedule Booklet PDF", "path": "/api/v1/export/pdf/rooms?version_id=5", "type": "pdf"},
    {"name": "Room Utilization Matrix Excel", "path": "/api/v1/export/room-utilization?version_id=5", "type": "excel"},
    {"name": "Room 601 Schedule Excel", "path": "/api/v1/export/excel/room/601?version_id=5", "type": "excel"},
    {"name": "Room 601 Schedule PDF", "path": "/api/v1/export/pdf/room/601?version_id=5", "type": "pdf"},
    {"name": "Room 604 Lab Excel", "path": "/api/v1/export/excel/room/604?version_id=5", "type": "excel"},
    {"name": "Room 604 Lab PDF", "path": "/api/v1/export/pdf/room/604?version_id=5", "type": "pdf"},
    {"name": "Room AFTF-12 GPU Lab Excel", "path": "/api/v1/export/excel/room/AFTF-12?version_id=5", "type": "excel"},
    {"name": "Room AFTF-12 GPU Lab PDF", "path": "/api/v1/export/pdf/room/AFTF-12?version_id=5", "type": "pdf"},

    # 7. Special Minors & Honors
    {"name": "Minors & Honors Master Excel", "path": "/api/v1/export/excel/minors-honors?version_id=5", "type": "excel"},

    # 8. Calendar Feeds (.ics)
    {"name": "Faculty 1 iCal (.ics)", "path": "/api/v1/export/ical/faculty/1?version_id=5", "type": "ics"},
    {"name": "Section II CSBS iCal (.ics)", "path": "/api/v1/export/ical/section/II%20CSBS?version_id=5", "type": "ics"},
    {"name": "Cohort Year 2 iCal (.ics)", "path": "/api/v1/export/ical/cohort/YEAR_2?version_id=5", "type": "ics"},
    {"name": "Department Master iCal (.ics)", "path": "/api/v1/export/ical/master?version_id=5", "type": "ics"},
]

print(f"=== STARTING COMPREHENSIVE DOWNLOAD TEST SUITE ({len(test_cases)} TARGETS) ===")
passed = 0
failed = 0

for idx, tc in enumerate(test_cases, start=1):
    url = BASE_URL + tc["path"]
    t0 = time.time()
    try:
        req = urllib.request.Request(url)
        resp = urllib.request.urlopen(req, timeout=60)
        data = resp.read()
        dur = round(time.time() - t0, 2)
        status = resp.status
        content_type = resp.headers.get("Content-Type", "")
        content_disp = resp.headers.get("Content-Disposition", "")
        size = len(data)

        # Integrity Validation
        valid = False
        val_note = ""
        if tc["type"] == "pdf":
            if data.startswith(b"%PDF") and size > 1000:
                valid = True
                val_note = "Valid PDF Document"
            else:
                val_note = f"Invalid PDF signature or empty: {data[:15]}"
        elif tc["type"] in ("excel", "zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    names = zf.namelist()
                    if tc["type"] == "excel":
                        if any("workbook" in n.lower() or "sheet" in n.lower() for n in names):
                            valid = True
                            val_note = f"Valid OpenXML Workbook ({len(names)} parts)"
                        else:
                            val_note = f"Not Excel OpenXML: {names[:3]}"
                    else:
                        valid = True
                        val_note = f"Valid Zip Archive ({len(names)} files)"
            except Exception as ze:
                val_note = f"Corrupted zip/xlsx structure: {ze}"
        elif tc["type"] == "ics":
            ics_text = data.decode("utf-8", errors="ignore")
            if "BEGIN:VCALENDAR" in ics_text and "END:VCALENDAR" in ics_text:
                valid = True
                event_count = ics_text.count("BEGIN:VEVENT")
                val_note = f"Valid RFC 5545 iCalendar ({event_count} events)"
            else:
                val_note = "Missing VCALENDAR tags"

        if status == 200 and valid:
            print(f"[{idx:02d}/{len(test_cases)}] PASS: {tc['name']} -> {size:,} bytes in {dur}s | {val_note}")
            passed += 1
        else:
            print(f"[{idx:02d}/{len(test_cases)}] FAIL: {tc['name']} -> Status {status}, Size {size} | {val_note}")
            failed += 1
    except Exception as e:
        dur = round(time.time() - t0, 2)
        print(f"[{idx:02d}/{len(test_cases)}] FAIL: {tc['name']} -> Exception in {dur}s: {e}")
        failed += 1

print("\n" + "="*70)
print(f"TEST SUMMARY: {passed} PASSED, {failed} FAILED out of {len(test_cases)} tests.")
print("="*70)
if failed > 0:
    sys.exit(1)
