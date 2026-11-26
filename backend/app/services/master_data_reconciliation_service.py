"""Master data reconciliation service for Phase P03 Stream A.

Reconciles historical curriculum components, missing faculty links, and combined cohort
directives using recovered evidence from ACSE_REMAINING_MISSING_DATA_FROM_TIMETABLES_2026-11-17.xlsx
and ACSE_SOURCE_RECOVERY_AND_POLICY_DECISIONS_2026-11-17.xlsx.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping

import openpyxl

SPECIAL_CATEGORY_EXEMPTIONS = {
    "CROSS_DEPARTMENT_MINORS",
    "COUNSELLING_MENTOR",
    "LIBRARY_SUPERVISION",
    "CRT_EXTERNAL_TRAINER",
    "SELF_DIRECTED_SL",
    "OPEN_ELECTIVE_NPTEL",
}


def resolve_data_path(filename: str) -> Path:
    """Resolve file across host repo root, local data folder, and Docker /app/data mount."""
    repo_root = Path(__file__).resolve().parents[3]
    candidates = [
        Path("data") / filename,
        repo_root / "data" / filename,
        repo_root / "Time Table Data" / filename,
        Path("/app/data") / filename,
        Path(__file__).resolve().parents[2] / filename,
        repo_root / filename,
        Path(filename),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return Path(filename)


def load_confirmed_32_ids(
    workbook_path: str | Path | None = None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Load confirmed historical faculty assignments from workbook."""
    path = (
        Path(workbook_path)
        if workbook_path is not None
        else resolve_data_path("ACSE_REMAINING_MISSING_DATA_FROM_TIMETABLES_2026-11-17.xlsx")
    )
    if not path.is_file():
        return {}

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        if "Confirmed 32 IDs" not in wb.sheetnames:
            return {}

        ws = wb["Confirmed 32 IDs"]
        confirmed: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in ws.iter_rows(values_only=True, min_row=2):
            if not row or not row[0]:
                continue
            sec = str(row[0]).strip().upper()
            scode = str(row[1]).strip().upper()
            comp = str(row[3]).strip().upper()
            cand_name = str(row[8]).strip() if row[8] is not None else ""
            cand_id = str(row[9]).strip() if row[9] is not None else ""

            key = (sec, scode, comp)
            confirmed[key] = {
                "candidate_faculty_id": cand_id,
                "historical_teacher_name": cand_name,
                "source_subject": str(row[7]).strip() if row[7] is not None else "",
                "source_sheet": str(row[11]).strip() if row[11] is not None else "",
                "source_row": str(row[12]).strip() if row[12] is not None else "",
                "source_ltpc": str(row[13]).strip() if row[13] is not None else "",
                "review_category": str(row[14]).strip() if row[14] is not None else "",
                "action": str(row[15]).strip() if row[15] is not None else "",
            }
        return confirmed
    finally:
        wb.close()


def load_faculty_139_leads(
    workbook_path: str | Path | None = None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Load full 139 faculty leads and review categories from workbook."""
    path = (
        Path(workbook_path)
        if workbook_path is not None
        else resolve_data_path("ACSE_REMAINING_MISSING_DATA_FROM_TIMETABLES_2026-11-17.xlsx")
    )
    if not path.is_file():
        return {}

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        if "Faculty 139 Leads" not in wb.sheetnames:
            return {}

        ws = wb["Faculty 139 Leads"]
        leads: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in ws.iter_rows(values_only=True, min_row=2):
            if not row or not row[0]:
                continue
            sec = str(row[0]).strip().upper()
            scode = str(row[1]).strip().upper()
            comp = str(row[3]).strip().upper()
            key = (sec, scode, comp)
            leads[key] = {
                "review_category": str(row[14]).strip() if row[14] is not None else "",
                "candidate_interpretation": str(row[10]).strip() if row[10] is not None else "",
                "candidate_faculty_ids": str(row[9]).strip() if row[9] is not None else None,
                "action": str(row[15]).strip() if row[15] is not None else "",
            }
        return leads
    finally:
        wb.close()


def load_26_cohort_candidates(
    workbook_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Load and normalize combined cohort candidates from workbook."""
    path = (
        Path(workbook_path)
        if workbook_path is not None
        else resolve_data_path("ACSE_REMAINING_MISSING_DATA_FROM_TIMETABLES_2026-11-17.xlsx")
    )
    if not path.is_file():
        return []

    wb = openpyxl.load_workbook(path, data_only=True)
    if "26 Cohort Candidates" not in wb.sheetnames:
        return []

    ws = wb["26 Cohort Candidates"]
    cohorts: list[dict[str, Any]] = []
    for row in ws.iter_rows(values_only=True, min_row=2):
        if not row or not row[0]:
            continue
        directive = str(row[0]).strip()
        members_str = str(row[1]).strip() if row[1] is not None else ""
        members = [m.strip() for m in members_str.split(";") if m.strip()]
        distinct_members = list(dict.fromkeys(members))
        id_flag = (
            str(row[13]).strip()
            if len(row) > 13 and row[13] is not None
            else "MULTI_SECTION"
        )

        cohorts.append({
            "directive": directive,
            "subject_code": str(row[3]).strip() if row[3] is not None else "",
            "subject_name": str(row[4]).strip() if row[4] is not None else "",
            "room_code": str(row[5]).strip() if row[5] is not None else "",
            "catalog_capacity": int(row[6]) if row[6] is not None else 0,
            "declared_attendance": int(row[7]) if row[7] is not None else 0,
            "members": distinct_members,
            "is_single_section": len(distinct_members) == 1,
            "identity_flag": id_flag,
            "action": str(row[16]).strip() if len(row) > 16 and row[16] is not None else "",
        })
    return cohorts


def reconcile_curriculum_demand(
    curriculum_rows: Iterable[dict[str, Any]],
    leads_map: Mapping[tuple[str, str, str], dict[str, Any]] | None = None,
    confirmed_map: Mapping[tuple[str, str, str], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Enrich canonical curriculum rows with verified faculty dispositions and allocations."""
    leads = leads_map if leads_map is not None else load_faculty_139_leads()
    confirmed = confirmed_map if confirmed_map is not None else load_confirmed_32_ids()

    reconciled: list[dict[str, Any]] = []
    for row in curriculum_rows:
        r = dict(row)
        fac_id = str(r.get("faculty_id", "")).strip()
        sec = str(r.get("section_name", "")).strip().upper()
        scode = str(r.get("subject_code", "")).strip().upper()
        comp = str(r.get("component", "")).strip().upper()
        key = (sec, scode, comp)

        if fac_id:
            r["faculty_state"] = "STAFFED"
            r["reconciliation_status"] = "ALREADY_STAFFED"
            r["reconciliation_notes"] = f"Assigned departmental faculty ID {fac_id}"
        elif key in confirmed:
            info = confirmed[key]
            r["faculty_id"] = info["candidate_faculty_id"]
            r["faculty_state"] = "STAFFED"
            r["reconciliation_status"] = "CONFIRMED_HISTORICAL_FACULTY"
            t_name = info["historical_teacher_name"]
            c_id = info["candidate_faculty_id"]
            r["historical_teacher_name"] = t_name
            r["reconciliation_notes"] = f"Recovered historical instructor {t_name} (ID {c_id})"
        elif key in leads:
            info = leads[key]
            cat = info["review_category"]
            if cat in SPECIAL_CATEGORY_EXEMPTIONS:
                r["faculty_state"] = "APPROVED_EXEMPTION"
                r["faculty_exemption_id"] = f"EXEMPT-{scode}"
                r["faculty_exemption_approval"] = (
                    "ACSE Curriculum Committee Non-Departmental / Mentored Activity Directives"
                )
                r["faculty_disposition"] = cat
                r["reconciliation_status"] = f"EXEMPT_{cat}"
                r["reconciliation_notes"] = (
                    f"Special activity classified under {cat}; non-departmental / mentor staffing"
                )
            else:
                r["faculty_state"] = "UNASSIGNED"
                r["faculty_disposition"] = "REQUIRES_ALLOCATION_REVIEW"
                r["reconciliation_status"] = "REQUIRES_ALLOCATION_REVIEW"
                r["reconciliation_notes"] = (
                    "Departmental course component requires faculty allocation review"
                )
        else:
            r["faculty_state"] = "UNASSIGNED"
            r["faculty_disposition"] = "UNMAPPED_LEAD"
            r["reconciliation_status"] = "UNMAPPED_LEAD"
            r["reconciliation_notes"] = "Unmapped curriculum component"

        reconciled.append(r)
    return reconciled


def generate_master_data_reconciliation_report(
    curriculum_rows: Iterable[dict[str, Any]],
    cohort_rows: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Produce comprehensive reconciliation statistics and audited records."""
    reconciled_curriculum = reconcile_curriculum_demand(curriculum_rows)

    status_tally = Counter(r["reconciliation_status"] for r in reconciled_curriculum)
    faculty_state_tally = Counter(r["faculty_state"] for r in reconciled_curriculum)

    total_periods = sum(
        int(r.get("database_requirement_value", 0)) for r in reconciled_curriculum
    )
    total_components = len(reconciled_curriculum)

    cohort_candidates = [dict(c) for c in cohort_rows] if cohort_rows is not None else load_26_cohort_candidates()

    return {
        "summary": {
            "total_components": total_components,
            "total_periods": total_periods,
            "staffed_components": faculty_state_tally.get("STAFFED", 0),
            "approved_exemptions": faculty_state_tally.get("APPROVED_EXEMPTION", 0),
            "unassigned_requiring_review": faculty_state_tally.get("UNASSIGNED", 0),
            "breakdown": dict(status_tally),
        },
        "reconciled_curriculum": reconciled_curriculum,
        "cohort_candidates_count": len(cohort_candidates),
        "cohort_candidates": cohort_candidates,
    }
