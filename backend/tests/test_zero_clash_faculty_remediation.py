import pytest
import re
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.conflict_checker import ConflictChecker, ClashDetail, ClashReport


def test_has_faculty_comprehensive_field_and_placeholder_handling():
    """Validates that _has_faculty checks multiple keys and rejects placeholder strings."""
    assert CPSATSolver._has_faculty({"faculty_name": "Dr. P. Kalpana"}) is True
    assert CPSATSolver._has_faculty({"faculty": "Mr. Siva Kumar"}) is True
    assert CPSATSolver._has_faculty({"facultyName": "Ms. P Seetha Lakshmi"}) is True
    assert CPSATSolver._has_faculty({"faculty_id": "FAC_101"}) is True

    # Negative / placeholder cases
    assert CPSATSolver._has_faculty({}) is False
    assert CPSATSolver._has_faculty({"faculty_name": ""}) is False
    assert CPSATSolver._has_faculty({"faculty_name": "   "}) is False
    assert CPSATSolver._has_faculty({"faculty_name": "NONE"}) is False
    assert CPSATSolver._has_faculty({"faculty": "NULL"}) is False
    assert CPSATSolver._has_faculty({"facultyName": "UNASSIGNED"}) is False
    assert CPSATSolver._has_faculty({"faculty_id": "TBD"}) is False
    assert CPSATSolver._has_faculty({"faculty_name": "--"}) is False


def test_base_subject_code_extraction():
    """Validates get_base_subject_code strips modalities accurately."""
    assert CPSATSolver.get_base_subject_code("24CS202(P)") == "24CS202"
    assert CPSATSolver.get_base_subject_code("24CS202(T)") == "24CS202"
    assert CPSATSolver.get_base_subject_code("CS201-LAB") == "CS201"
    assert CPSATSolver.get_base_subject_code("DBMS(TUT)") == "DBMS"
    assert CPSATSolver.get_base_subject_code("AI_THEORY") == "AI"


def test_sister_stage_coupling_csbs_iot():
    """Official legacy combined-class pairs stay together within bounded stages."""
    solver = CPSATSolver()
    sections = [
        {"id": "II CSBS", "name": "II CSBS", "year_level": 2},
        {"id": "II IOT", "name": "II IOT", "year_level": 2},
        {"id": "II CS-A", "name": "II CS-A", "year_level": 2},
        {"id": "II CS-B", "name": "II CS-B", "year_level": 2},
    ]
    # We can inspect stage partitioning by running solve_hierarchically with simple data
    rooms = [{"id": "NB-601", "code": "NB-601", "capacity": 68, "room_type": "classroom"}]
    time_slots = [{"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False}]
    section_subjects = []

    res = solver.solve_hierarchically(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        config=SolverConfig(timeout_seconds=5)
    )
    # Current official directives connect CSBS–CS-A, CS-A–CS-B, and
    # CS-B–IOT. Legacy combined groups preserve each direct pair while bounding
    # transitive merges to two sections per stage. With no subjects, this test
    # isolates partitioning and the missing-subject preflight in each stage.
    assert res.get("decomposition_stages") == 2
    assert len(res["manifest"]) == 2
    stages = {frozenset(row["sections"]) for row in res["manifest"]}
    assert stages == {
        frozenset({"II CSBS", "II CS-A"}),
        frozenset({"II CS-B", "II IOT"}),
    }
    assert all(row["preflight_proof_code"] == "MISSING_SUBJECTS" for row in res["manifest"])


def test_multi_period_span_accumulation_and_prevention():
    """
    Validates that a multi-period lab session scheduled in Stage 1 blocks BOTH its
    starting period and subsequent span periods against other stages sharing room/faculty.
    """
    solver = CPSATSolver()
    cfg = SolverConfig(timeout_seconds=10)

    # Stage 1: II CS-A with a 2-hour lab taught by Ms. Seetha in Room LAB-1
    # Stage 2: II DS-A with a class taught by Ms. Seetha
    sections = [
        {"id": "II CS-A", "name": "II CS-A", "year_level": 2, "student_count": 60},
        {"id": "II DS-A", "name": "II DS-A", "year_level": 2, "student_count": 60},
    ]
    section_subjects = [
        # Lab session for II CS-A (continuous_slots = 2)
        {
            "section_id": "II CS-A",
            "subject_id": "SUB_DBMS_LAB",
            "subject_code": "DBMS(P)",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": "Ms. P Seetha Lakshmi"
        },
        # Theory class for II DS-A
        {
            "section_id": "II DS-A",
            "subject_id": "SUB_DBMS_TH",
            "subject_code": "DBMS",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Ms. P Seetha Lakshmi"
        }
    ]
    rooms = [
        {"id": "LAB-1", "code": "LAB-1", "capacity": 68, "room_type": "lab"},
        {"id": "NB-601", "code": "NB-601", "capacity": 68, "room_type": "classroom"}
    ]
    # Provide periods 3 and 4 (2 consecutive periods for lab) plus period 6
    time_slots = [
        {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        {"id": "MON_4", "day": "MON", "period": 4, "is_blocked": False},
        {"id": "MON_6", "day": "MON", "period": 6, "is_blocked": False},
    ]

    res = solver.solve_hierarchically(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        config=cfg
    )

    assert res["status"] in ("FEASIBLE", "OPTIMAL")
    entries = res["entries"]

    # Verify ConflictChecker detects ZERO faculty clashes and ZERO room clashes
    checker = ConflictChecker()
    report = checker.detect(entries)
    assert report.faculty_clashes == 0, f"Expected 0 faculty clashes, got {report.faculty_clashes}"
    assert report.physical_room_clashes == 0, f"Expected 0 room clashes, got {report.physical_room_clashes}"


def test_repair_hierarchical_clashes_zero_clash_resolution():
    """
    Validates that _repair_hierarchical_clashes automatically resolves an artificially
    introduced collision between two sections sharing a faculty at the same slot.
    """
    entries = [
        {
            "id": "entry_1",
            "section": "II CS-A",
            "section_id": "II CS-A",
            "subject": "DBMS",
            "subject_code": "DBMS",
            "room": "NB-601",
            "room_code": "NB-601",
            "day": "MON",
            "period": 3,
            "time_slot_id": "MON_3",
            "faculty": "Ms. P Seetha Lakshmi",
            "facultyName": "Ms. P Seetha Lakshmi",
            "type": "L",
            "student_count": 60
        },
        # Colliding entry at same MON P3
        {
            "id": "entry_2",
            "section": "II DS-A",
            "section_id": "II DS-A",
            "subject": "DBMS",
            "subject_code": "DBMS",
            "room": "NB-602",
            "room_code": "NB-602",
            "day": "MON",
            "period": 3,
            "time_slot_id": "MON_3",
            "faculty": "Ms. P Seetha Lakshmi",
            "facultyName": "Ms. P Seetha Lakshmi",
            "type": "L",
            "student_count": 60
        }
    ]

    rooms = [
        {"id": "NB-601", "code": "NB-601", "room_type": "classroom", "capacity": 60},
        {"id": "NB-602", "code": "NB-602", "room_type": "classroom", "capacity": 60},
        {"id": "NB-603", "code": "NB-603", "room_type": "classroom", "capacity": 60},
    ]
    time_slots = [
        {"id": "MON_3", "day": "MON", "period": 3},
        {"id": "MON_4", "day": "MON", "period": 4},
        {"id": "TUE_3", "day": "TUE", "period": 3}
    ]

    checker = ConflictChecker()
    initial_report = checker.detect(entries)
    assert initial_report.faculty_clashes == 1

    repaired_entries = CPSATSolver._repair_hierarchical_clashes(
        entries=entries,
        rooms=rooms,
        time_slots=time_slots,
        clash_report=initial_report
    )

    final_report = checker.detect(repaired_entries)
    assert final_report.faculty_clashes == 0
    assert final_report.physical_room_clashes == 0
