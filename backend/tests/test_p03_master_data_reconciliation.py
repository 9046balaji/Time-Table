"""Test suite for master data reconciliation service (Phase P03 Stream A)."""
import csv
import json
from pathlib import Path
import pytest

from app.services.master_data_reconciliation_service import (
    resolve_data_path,
    load_confirmed_32_ids,
    load_faculty_139_leads,
    load_26_cohort_candidates,
    reconcile_curriculum_demand,
    generate_master_data_reconciliation_report,
)
from app.services.p03_master_data_preflight import audit_master_data

pytestmark = pytest.mark.no_db


def test_load_confirmed_32_ids():
    confirmed = load_confirmed_32_ids()
    assert len(confirmed) == 32
    # Verify specific known historical instructors
    dl_msc = confirmed.get(("II MSC(DS)", "22AM301", "L"))
    assert dl_msc is not None
    assert dl_msc["candidate_faculty_id"] == "786"
    assert "Brundavanam Satya Sai" in dl_msc["historical_teacher_name"]

    ml_bs = confirmed.get(("III BS(DS)", "22AM204", "L"))
    assert ml_bs is not None
    assert ml_bs["candidate_faculty_id"] == "764"
    assert "Vinod Kumar" in ml_bs["historical_teacher_name"]


def test_load_faculty_139_leads():
    leads = load_faculty_139_leads()
    assert len(leads) == 139
    categories = {info["review_category"] for info in leads.values()}
    assert "CROSS_DEPARTMENT_MINORS" in categories
    assert "COUNSELLING_MENTOR" in categories
    assert "LIBRARY_SUPERVISION" in categories
    assert "CRT_EXTERNAL_TRAINER" in categories
    assert "SELF_DIRECTED_SL" in categories
    assert "OPEN_ELECTIVE_NPTEL" in categories
    assert "REQUIRES_ALLOCATION_REVIEW" in categories


def test_load_26_cohort_candidates():
    cohorts = load_26_cohort_candidates()
    assert len(cohorts) == 26
    single_section_cohorts = [c for c in cohorts if c["is_single_section"]]
    assert len(single_section_cohorts) >= 6
    directives = {c["directive"] for c in single_section_cohorts}
    assert "COMB_08" in directives
    assert "COMB_10" in directives
    assert "COMB_12" in directives
    assert "COMB_22" in directives


def test_reconcile_curriculum_demand():
    demand_path = resolve_data_path("TIMETABLE_CANONICAL_CURRICULUM_DEMAND.csv")
    assert demand_path.is_file(), f"Demand CSV not found at {demand_path}"

    with demand_path.open("r", encoding="utf-8-sig") as f:
        curriculum = list(csv.DictReader(f))

    assert len(curriculum) == 680

    reconciled = reconcile_curriculum_demand(curriculum)
    assert len(reconciled) == 680

    staffed = [r for r in reconciled if r["faculty_state"] == "STAFFED"]
    exempt = [r for r in reconciled if r["faculty_state"] == "APPROVED_EXEMPTION"]
    unassigned = [r for r in reconciled if r["faculty_state"] == "UNASSIGNED"]
    unmapped = [r for r in reconciled if r["reconciliation_status"] == "UNMAPPED_LEAD"]

    assert len(staffed) == 573  # 541 already staffed + 32 historical verified
    assert len(exempt) == 83   # 83 special-category activities
    assert len(unassigned) == 24  # 24 courses requiring allocation review
    assert len(unmapped) == 0  # 0 unmapped components!


def test_reconciled_curriculum_passes_p03_preflight():
    demand_path = resolve_data_path("TIMETABLE_CANONICAL_CURRICULUM_DEMAND.csv")
    with demand_path.open("r", encoding="utf-8-sig") as f:
        curriculum = list(csv.DictReader(f))

    reconciled = reconcile_curriculum_demand(curriculum)

    cohort_row = {
        "code": "COMB_01",
        "institution_id": "1",
        "subject_code": "22ST203",
        "sections": json.dumps(["II CSBS", "II DS-A"]),
        "room_id": "439",
        "room_code": "607",
        "declared_attendance": "72",
        "recorded_capacity": "66",
        "shortfall": "6",
        "status": "NEEDS_ACADEMIC_APPROVAL",
        "source": "cohort and room catalog",
        "owner": "Timetable committee",
        "next_action": "Verify capacity fit",
        "acceptance": "Attendance does not exceed room capacity",
    }

    report = audit_master_data(reconciled, [cohort_row])
    assert report["source_counts"]["curriculum_component_rows"] == 680
    assert report["faculty_counts"]["STAFFED_REFERENCE"] == 573
    assert report["faculty_counts"]["APPROVED_EXEMPTION"] == 83
    assert report["faculty_counts"]["UNASSIGNED"] == 24
    # All 24 unresolved faculty are explicit UNASSIGNED rows, none are UNRESOLVED_EXEMPTION_EVIDENCE or malformed
    assert all(r["faculty_state"] == "UNASSIGNED" for r in report["unresolved_faculty"])
