#!/usr/bin/env python3
"""
VFSTR ACSE Automated Timetable Scheduler
Multi-Scale Timetable Generation Test Suite (1 Section, 3 Sections, 8 Sections)

This script tests the exact frontend flow across multiple operational scales:
  Test A: 1 Section  - Single section generation (e.g. III AIML-A)
  Test B: 3 Sections - Multi-section cohort generation (e.g. III AIML-A, III AIML-B, III CS)
  Test C: 8 Sections - Large cross-branch cohort (AIML, CS, CSBS, DS)

For each scale, it:
  1. Retrieves real section curricula from GET /api/v1/configure/wizard-defaults
  2. Verifies that every section only has 4 to 6 core academic subjects
  3. Dispatches POST /api/v1/solve/generate-from-wizard with exact frontend payload
  4. Audits the resulting timetable with ConflictChecker (0 room/faculty/student/break clashes)
  5. Exports the binary Excel file via POST /api/v1/export/excel?version_id=...
  6. Saves the .xlsx file to disk and validates all section sheets exist and contain data
"""

import sys
import os
import json
import time
import io
import urllib.request
import urllib.error
from typing import Optional, Dict, Any

sys.path.insert(0, "/app")

API_BASE = os.environ.get("API_BASE", "http://localhost:8000/api/v1")


def http_get(endpoint: str):
    url = f"{API_BASE}{endpoint}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def http_post(endpoint: str, data: dict):
    url = f"{API_BASE}{endpoint}"
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def http_post_binary(endpoint: str, data: Optional[Dict[Any, Any]] = None):
    url = f"{API_BASE}{endpoint}"
    body = json.dumps(data or {}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read(), resp.headers.get("Content-Disposition")


def print_banner(text: str, char="="):
    line = char * 72
    print(f"\n{line}\n  {text}\n{line}")


def audit_version_zero_clash(version_id: int):
    """Audits a version using ConflictChecker on entries fetched via HTTP to avoid event loop conflicts."""
    from solver.conflict_checker import ConflictChecker
    status, tt_data = http_get(f"/timetable/?version_id={version_id}&section_name=ALL")
    assert status == 200, f"Failed to get timetable for version {version_id}"
    entries = tt_data.get("entries", [])
    checker = ConflictChecker()
    report = checker.detect(entries)
    return report, len(entries)


def run_scale_test(test_name: str, target_sections: list, output_filename: str, defaults: dict):
    print_banner(f"TEST: {test_name} ({len(target_sections)} Section{'s' if len(target_sections) > 1 else ''})")
    print(f"Target Sections: {', '.join(target_sections)}")

    section_curricula = defaults.get("section_curricula", {})
    section_core_counts = defaults.get("section_core_counts", {})

    # 1. Audit core course count for each section
    total_assignments = []
    print("\nAuditing Course Allocations per Section:")
    for sec in target_sections:
        core_cnt = section_core_counts.get(sec, 5)
        sec_curriculum = section_curricula.get(sec, [])
        assert len(sec_curriculum) > 0, f"No curriculum found for section {sec}!"
        assert 4 <= core_cnt <= 6, f"Section {sec} has {core_cnt} core subjects (expected 4 to 6)!"
        
        # Extract core course names
        core_names = [
            c["subject_code"] for c in sec_curriculum
            if not c["subject_code"].endswith("(P)") and c["subject_code"] not in (
                "SL", "LIB", "COUNSELLING", "MINORS/HONORS", "CRT", "CRT-FSD", "OE", "IDP"
            )
        ]
        print(f"  - {sec:15} -> {core_cnt} Core Courses ({', '.join(core_names[:6])}) | Total Slots: {sum(c['weekly_hours'] for c in sec_curriculum)}")
        total_assignments.extend(sec_curriculum)

    # 2. Build payload identical to frontend ScheduleSetupWizard.tsx handleGenerate()
    payload = {
        "branch": "ALL" if len(target_sections) > 1 else (target_sections[0].split()[1].split("-")[0] if len(target_sections[0].split()) > 1 else "ALL"),
        "year_level": "Entire Department" if len(target_sections) >= 8 else "III Year",
        "sections": target_sections,
        "preferred_block": "Block-VI (601-619)",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "enforce_ltp_bundling": True,
        "p1_lab_priority": True,
        "gpu_lab_routing": True,
        "assignments": total_assignments,
        "generation_mode": "fresh",
        "is_incremental": False,
        "target_version_id": None,
        "branch_new_version": True
    }

    # 3. Dispatch generation request to solver
    print(f"\nSubmitting generation request to POST /api/v1/solve/generate-from-wizard...")
    t0 = time.time()
    status, gen_resp = http_post("/solve/generate-from-wizard", payload)
    elapsed = time.time() - t0

    assert status == 200, f"Generation failed: {gen_resp}"
    solver_status = gen_resp.get("status")
    version_id = gen_resp.get("version_id")
    entries_count = gen_resp.get("entries_count")
    hard_violations = gen_resp.get("hard_violations")

    print(f"✓ Solver Status:          {solver_status} (Solved in {elapsed:.2f}s)")
    print(f"✓ Created Version ID:     #{version_id}")
    print(f"✓ Total Scheduled Slots:  {entries_count}")
    print(f"✓ Reported Hard Clashes:  {hard_violations}")
    assert solver_status in ("OPTIMAL", "FEASIBLE"), f"Expected OPTIMAL/FEASIBLE, got {solver_status}"
    assert hard_violations == 0, f"Solver reported {hard_violations} hard violations!"

    # Multi-Agent Society Consensus Telemetry
    agent_audit = gen_resp.get("agent_audit", {})
    print(f"\nMulti-Agent Society Consensus Audit:")
    print(f"  - Consensus:    {agent_audit.get('consensus')} ({agent_audit.get('agents_passed', 0)}/{agent_audit.get('total_agents', 7)} agents passed)")
    print(f"  - Status:       {agent_audit.get('status')}")
    print(f"  - Hard Vetoes:  {agent_audit.get('hard_vetoes', 0)}")
    for v in agent_audit.get("votes", []):
        print(f"    * [{v.get('vote')}] {v.get('agent'):<25}: {v.get('rationale')}")

    # 4. Strict ConflictChecker Audit
    print(f"\nRunning ConflictChecker Mathematical Zero-Clash Audit on Version #{version_id}...")
    report, db_entries_count = audit_version_zero_clash(version_id)
    print(f"  - Database Scheduled Slots: {db_entries_count}")
    print(f"  - Physical Room Clashes:    {report.physical_room_clashes}")
    print(f"  - Faculty Clashes:          {report.faculty_clashes}")
    print(f"  - Student Cohort Clashes:   {report.student_clashes}")
    print(f"  - Break / Lunch Clashes:    {report.break_clashes}")
    print(f"  - Total Hard Violations:    {report.total_hard_violations}")
    print(f"  - Zero-Clash Integrity:     {report.is_valid}")

    assert db_entries_count > 0, f"Expected DB entries > 0 for version {version_id}, got {db_entries_count}"
    assert report.physical_room_clashes == 0, f"Found {report.physical_room_clashes} physical room clashes!"
    assert report.faculty_clashes == 0, f"Found {report.faculty_clashes} faculty clashes!"
    assert report.student_clashes == 0, f"Found {report.student_clashes} student clashes!"
    assert report.break_clashes == 0, f"Found {report.break_clashes} break clashes!"
    assert report.total_hard_violations == 0, f"Found {report.total_hard_violations} total hard violations!"
    assert report.is_valid is True, "ConflictChecker marked timetable invalid!"

    # 5. Export binary Excel file exactly like frontend triggerExcelDownload()
    print(f"\nExporting Production Excel spreadsheet via POST /api/v1/export/excel?version_id={version_id}...")
    status, excel_bytes, disposition = http_post_binary(f"/export/excel?version_id={version_id}")
    assert status == 200, f"Export failed with HTTP {status}"
    assert len(excel_bytes) > 2000, f"File too small ({len(excel_bytes)} bytes)"
    print(f"✓ Exported Excel Binary:   {len(excel_bytes):,} bytes")
    print(f"✓ Content-Disposition:     {disposition}")

    # 6. Save .xlsx file to disk
    save_dirs = ["/app/scripts", "/tmp", "."]
    saved_path = None
    for d in save_dirs:
        try:
            target_path = os.path.join(d, output_filename)
            with open(target_path, "wb") as f:
                f.write(excel_bytes)
            if not saved_path:
                saved_path = target_path
        except Exception:
            pass

    print(f"✓ Saved .xlsx File to Disk: {saved_path}")

    # 7. Validate Workbook Sheets
    import openpyxl  # type: ignore
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
    print(f"✓ Total Sheets in Workbook: {len(wb.sheetnames)}")
    
    missing_sheets = []
    for sec in target_sections:
        norm_target = sec.replace(" ", "").upper()
        found = any(norm_target in s.replace(" ", "").upper() for s in wb.sheetnames)
        if not found:
            missing_sheets.append(sec)
        else:
            sheet_title = next(s for s in wb.sheetnames if norm_target in s.replace(" ", "").upper())
            ws = wb[sheet_title]
            filled_cells = sum(1 for row in ws.iter_rows(values_only=True) for cell in row if cell is not None and str(cell).strip() != "")
            print(f"    [Sheet Verified] {sec:15} -> Sheet '{sheet_title}' ({ws.max_row} rows, {ws.max_column} cols, {filled_cells} filled data cells)")
            # Strict V7 Realism Audit: Verify VIRTUAL_LIBRARY is NEVER printed in any cell!
            vl_count = sum(1 for row in ws.iter_rows(values_only=True) for cell in row if cell is not None and "VIRTUAL_LIBRARY" in str(cell))
            print(f"    [Zero 'VIRTUAL_LIBRARY' Audit] Found {vl_count} occurrences of 'VIRTUAL_LIBRARY' (Expected 0)")
            assert vl_count == 0, f"Sheet '{sheet_title}' still contains {vl_count} occurrences of 'VIRTUAL_LIBRARY'!"

    assert len(missing_sheets) == 0, f"Missing section sheets in export: {missing_sheets}"

    return {
        "scale": len(target_sections),
        "version_id": version_id,
        "runtime": elapsed,
        "entries": entries_count,
        "excel_size": len(excel_bytes),
        "excel_path": saved_path,
        "status": solver_status
    }


def main():
    print_banner("VFSTR TIMETABLE GENERATION SUITE — MULTI-SCALE EXPERIMENT", "#")

    # Fetch defaults
    print("Fetching Wizard Defaults from GET /api/v1/configure/wizard-defaults...")
    status, defaults = http_get("/configure/wizard-defaults")
    assert status == 200, f"Failed to get defaults: {status}"
    print(f"✓ Defaults loaded. Sections: {len(defaults.get('sections', []))}, Curricula: {len(defaults.get('section_curricula', {}))}")

    results = []

    # =========================================================================
    # SCENARIO A: 1 Section (Single section generation)
    # =========================================================================
    res_1 = run_scale_test(
        test_name="Single Section Generation",
        target_sections=["III AIML-A"],
        output_filename="VFSTR_Timetable_1_Section.xlsx",
        defaults=defaults
    )
    results.append(res_1)

    # =========================================================================
    # SCENARIO B: 3 Sections (Multi-section cohort)
    # =========================================================================
    res_3 = run_scale_test(
        test_name="3 Sections Multi-Cohort Generation",
        target_sections=["III AIML-A", "III AIML-B", "III CS"],
        output_filename="VFSTR_Timetable_3_Sections.xlsx",
        defaults=defaults
    )
    results.append(res_3)

    # =========================================================================
    # SCENARIO C: 8 Sections (Large cross-branch cohort: AIML, CS, CSBS, DS)
    # =========================================================================
    res_8 = run_scale_test(
        test_name="8 Sections Cross-Branch Cohort Generation",
        target_sections=[
            "III AIML-A",
            "III AIML-B",
            "III AIML-C",
            "III AIML-D",
            "III CS",
            "III CSBS",
            "III DS-A",
            "III DS-B"
        ],
        output_filename="VFSTR_Timetable_8_Sections.xlsx",
        defaults=defaults
    )
    results.append(res_8)

    # =========================================================================
    # MULTI-SCALE SUMMARY SCOREBOARD
    # =========================================================================
    print_banner("MULTI-SCALE TIMETABLE GENERATION SCOREBOARD", "*")
    print(f"{'Test Scale':<15} | {'Version':<9} | {'Solver Status':<14} | {'Runtime':<10} | {'Slots':<8} | {'Excel Size':<12} | {'Clashes'}")
    print("-" * 88)
    for r in results:
        print(f"{r['scale']} Section(s)   | #{r['version_id']:<7} | {r['status']:<14} | {r['runtime']:.2f}s     | {r['entries']:<8} | {r['excel_size']:,} B   | 0 Hard Clashes (100% Zero-Clash)")

    print("\nGenerated Production Excel Files:")
    for r in results:
        print(f"  - [{r['scale']} Sections]: {r['excel_path']}")

    print("\n✓ ALL 3 SCALES (1, 3, 8 SECTIONS) COMPLETED SUCCESSFULLY WITH ZERO HARD CLASHES!")


if __name__ == "__main__":
    main()
