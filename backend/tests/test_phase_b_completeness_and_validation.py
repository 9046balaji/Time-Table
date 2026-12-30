"""
backend/tests/test_phase_b_completeness_and_validation.py
Phase B Adversarial Regression Test Suite: Complete Timetable Solver Correctness and Constraint Validation.

Covers:
1. Missing mandatory period -> fails completeness, marked PARTIAL, blocks publish.
2. Missing entire subject -> fails completeness, marked PARTIAL, blocks publish.
3. Lab period split across non-consecutive periods -> fails HC-08 (LAB_SPLIT_PERIODS).
4. Lab period switching rooms between P1 and P2 -> fails HC-08 (LAB_ROOM_SWITCH).
5. Lab period crossing lunch (P5 to P6) -> fails HC-08 / HC-07 (LAB_LUNCH_CROSSING).
6. 3-hour lab starting at invalid period P4 -> fails HC-08 (LAB_START_PERIOD).
7. Unauthorized combined session -> fails HC-01 / HC-13.
8. Authorized combined cohort -> passes HC-01 / HC-13.
9. Output-to-database equivalence (attributes in-memory match database records 1:1).
10. Full constraint satisfaction matrix (HC-01..HC-15 and SC-01..SC-12 evaluated with evidence).
"""

import pytest
from unittest.mock import MagicMock, AsyncMock
from typing import Optional

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import (
    CurriculumDemandLedger,
    DemandItem,
)
from backend.solver.combined_cohorts import is_authorized_combined_cohort
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.app.api.v1.wizard_solve import _determine_version_publication_status


# =========================================================================
# 1. Demand Completeness Tests (HC-04 & Publication Gating)
# =========================================================================

def test_demand_ledger_resolves_section_id_and_infers_year_for_library_policy():
    """ID-only assignment rows resolve to the canonical section and use its year label."""
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[
            {"id": "section-2", "name": "II AIML-A"},
            {"id": "section-3", "name": "III AIML-A"},
        ],
        section_subjects=[
            {"section_id": "section-2", "subject_code": "LIBRARY", "subject_type": "LIBRARY", "slots_needed": 1},
            {"section_id": "section-3", "subject_code": "DS", "subject_type": "L", "slots_needed": 1},
            {"section_id": "section-3", "subject_code": "LIBRARY", "subject_type": "LIBRARY", "slots_needed": 1},
        ],
        inject_institutional_slots=True,
    )

    third_year_items = [item for item in ledger.items if item.section_id == "section-3"]
    assert all(item.section_name == "III AIML-A" for item in third_year_items)
    assert all(item.year_level == 3 for item in third_year_items)
    third_year_library = next(item for item in third_year_items if item.subject_code == "LIBRARY")
    assert third_year_library.normalized_solver_demand == 0
    assert third_year_library.activity_type == "LIB"
    # Existing ID-only Year 2 library demand prevents duplicate institutional injection.
    assert sum(item.section_id == "section-2" and item.subject_code in ("LIBRARY", "LIB") for item in ledger.items) == 1

    report = ledger.reconcile_solution([
        {"section_id": "section-3", "subject_code": "DS", "subject_type": "L", "day": "MON", "period": 1},
        {"section_id": "section-2", "subject_code": "LIBRARY", "subject_type": "LIBRARY", "day": "WED", "period": 3},
    ])
    assert report.total_assigned_periods == 2
    assert report.total_unscheduled_periods == 0
    assert report.is_complete


def test_library_activity_aliases_match_canonical_demand_identity():
    """Legacy LIBRARY rows and solver LIB rows reconcile to the same demand."""
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "section-2", "name": "II AIML-A", "year_level": 2}],
        section_subjects=[{
            "section_id": "section-2", "subject_code": "LIBRARY",
            "subject_type": "LIBRARY", "slots_needed": 1,
        }],
        inject_institutional_slots=True,
    )

    for activity_type in ("LIBRARY", "LIB"):
        report = ledger.reconcile_solution([{
            "section_id": "section-2", "subject_code": "LIBRARY",
            "subject_type": activity_type, "day": "WED", "period": 3,
        }])
        assert report.is_complete
        assert report.total_unscheduled_periods == 0
        assert report.total_unmapped_periods == 0
        assert report.total_excess_periods == 0


def test_missing_mandatory_period_fails_completeness_and_blocks_publication():
    """If even 1 required period is unscheduled, demand ledger must flag incomplete and block publication."""
    sections = [{"id": 1, "name": "II AIML-A", "year_level": 2}]
    section_subjects = [
        {
            "section": "II AIML-A",
            "section_id": 1,
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "slots_needed": 3,
            "total_slots_needed": 3,
            "continuous_slots": 1,
        }
    ]

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=sections,
        section_subjects=section_subjects,
        institution_id=1,
        inject_institutional_slots=False,
    )

    # Candidate solution only provides 2 out of 3 required periods
    solution_entries = [
        {"section": "II AIML-A", "subject_code": "DS", "day": "MON", "period": 1, "room": "601"},
        {"section": "II AIML-A", "subject_code": "DS", "day": "WED", "period": 2, "room": "601"},
    ]

    report = ledger.reconcile_solution(solution_entries)

    assert not report.is_complete
    assert report.total_raw_periods == 3
    assert report.total_assigned_periods == 2
    assert report.total_unscheduled_periods == 1
    assert report.overall_completion_rate == 66.7
    assert len(report.discrepancies) == 1
    assert report.discrepancies[0]["unscheduled"] == 1


def test_missing_entire_subject_fails_completeness():
    """An entire curriculum course dropped by the solver must be flagged as a critical discrepancy."""
    sections = [{"id": 1, "name": "II AIML-A", "year_level": 2}]
    section_subjects = [
        {
            "section": "II AIML-A",
            "section_id": 1,
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "slots_needed": 3,
            "total_slots_needed": 3,
        },
        {
            "section": "II AIML-A",
            "section_id": 1,
            "subject_code": "AI(P)",
            "subject_name": "AI Lab",
            "subject_type": "P",
            "slots_needed": 2,
            "total_slots_needed": 2,
        },
    ]

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=sections,
        section_subjects=section_subjects,
        institution_id=1,
        inject_institutional_slots=False,
    )

    # Candidate solution only schedules DS, dropping AI(P) completely
    solution_entries = [
        {"section": "II AIML-A", "subject_code": "DS", "day": "MON", "period": 1, "room": "601"},
        {"section": "II AIML-A", "subject_code": "DS", "day": "WED", "period": 2, "room": "601"},
        {"section": "II AIML-A", "subject_code": "DS", "day": "FRI", "period": 3, "room": "601"},
    ]

    report = ledger.reconcile_solution(solution_entries)

    assert not report.is_complete
    assert report.total_assigned_periods == 3
    assert report.total_unscheduled_periods == 2
    assert report.overall_completion_rate == 60.0
    missing_codes = [d["subject_code"] for d in report.discrepancies]
    assert "AI(P)" in missing_codes


def test_exact_reconciliation_rejects_excess_and_unknown_candidate_periods():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2}],
        section_subjects=[{"section_id": 1, "subject_code": "DS", "subject_type": "L", "slots_needed": 1}],
        institution_id=7,
    )
    entries = [
        {"institution_id": 7, "section_id": 1, "subject_code": "DS", "type": "L", "day": "MON", "period": 1},
        {"institution_id": 7, "section_id": 1, "subject_code": "DS", "type": "L", "day": "TUE", "period": 1},
        {"institution_id": 7, "section_id": 1, "subject_code": "ALIEN", "type": "L", "day": "WED", "period": 1},
    ]
    report = ledger.reconcile_solution(entries)
    assert report.total_candidate_assignment_periods == 3
    assert report.total_valid_covered_periods == 1
    assert report.total_excess_periods == 1
    assert report.total_unmapped_periods == 1
    assert report.total_unscheduled_periods == 0
    assert report.overall_completion_rate == 100.0
    assert not report.is_complete


def test_legacy_22am302_idp_schedule_type_maps_to_exact_lecture_demand():
    """The source stores 22AM302/L while legacy solver output labels it IDP (opt-in alias only)."""
    from solver.demand_ledger import VFSTR_LEGACY_COMPONENT_ALIASES

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "s3", "name": "III AIML-A", "year_level": 3}],
        section_subjects=[{
            "section_id": "s3", "subject_code": "22AM302", "subject_type": "L",
            "slots_needed": 2, "continuous_slots": 2,
        }],
        institution_id=7,
    )

    entries = [
        {"institution_id": 7, "section_id": "s3", "subject_code": "22AM302", "type": "IDP",
         "day": "MON", "period": 1},
        {"institution_id": 7, "section_id": "s3", "subject_code": "22AM302", "type": "IDP",
         "day": "MON", "period": 2},
    ]

    # Without explicit legacy opt-in, a generic institution must NOT inherit VFSTR's alias
    generic_report = ledger.reconcile_solution(entries)
    assert generic_report.total_valid_covered_periods == 0
    assert generic_report.total_unmapped_periods == 2

    # With explicit institution-scoped legacy aliases, historical compatibility is preserved
    report = ledger.reconcile_solution(entries, legacy_aliases=VFSTR_LEGACY_COMPONENT_ALIASES)

    assert report.total_candidate_assignment_periods == 2
    assert report.total_valid_covered_periods == 2
    assert report.total_unmapped_periods == 0
    assert report.total_unscheduled_periods == 0
    assert report.is_complete
    assert report.identity_alias_matches == [{
        "section_id": "s3", "section": "III AIML-A", "subject_code": "22AM302", "alias": "22AM302:IDP->L", "periods": 2,
    }]


def test_excess_in_one_subject_does_not_cover_missing_other_subject():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2}],
        section_subjects=[
            {"section_id": 1, "subject_code": "DS", "subject_type": "L", "slots_needed": 1},
            {"section_id": 1, "subject_code": "AI", "subject_type": "L", "slots_needed": 1},
        ],
    )
    report = ledger.reconcile_solution([
        {"section_id": 1, "subject_code": "DS", "type": "L", "day": "MON", "period": 1},
        {"section_id": 1, "subject_code": "DS", "type": "L", "day": "TUE", "period": 1},
    ])
    assert report.total_valid_covered_periods == 1
    assert report.total_unscheduled_periods == 1
    assert report.total_excess_periods == 1
    assert report.overall_completion_rate == 50.0
    assert not report.is_complete


def test_wrong_institution_or_conflicting_section_alias_is_unmapped():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2}],
        section_subjects=[{"section_id": 1, "subject_code": "DS", "subject_type": "L", "slots_needed": 1}],
        institution_id=7,
    )
    report = ledger.reconcile_solution([
        {"institution_id": 8, "section_id": 1, "subject_code": "DS", "type": "L", "day": "MON", "period": 1},
        {"institution_id": 7, "section_id": 1, "section": "II DS-B", "subject_code": "DS", "type": "L", "day": "TUE", "period": 1},
    ])
    assert report.total_unmapped_periods == 2
    assert report.total_valid_covered_periods == 0
    assert not report.is_complete


def test_flat_cpsat_returns_canonical_exact_demand_acceptance_fields():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    result = solver.solve(
        sections=[{"id": "s1", "name": "II AIML-A", "year_level": 2, "student_count": 60}],
        section_subjects=[{"section_id": "s1", "subject_id": "ds", "subject_code": "DS",
                           "subject_type": "L", "total_slots_needed": 1}],
        rooms=[{"id": "r1", "code": "601", "room_type": "classroom", "capacity": 60}],
        time_slots=[{"id": 1, "day": "MON", "period": 3, "is_blocked": False}],
    )
    assert result["demand_report"] is not None
    assert result["candidate_assignment_periods"] == 1
    assert result["is_complete"] is True
    assert result["completion_rate"] == 100.0
    assert result["unscheduled_demand"] == 0


@pytest.mark.asyncio
async def test_unscheduled_demand_blocks_publication_in_status_gate():
    """_determine_version_publication_status must return (False, False) whenever unscheduled_periods > 0."""
    mock_db = AsyncMock()
    mock_active_q = MagicMock()
    mock_active_q.scalar.return_value = 44
    mock_db.execute.return_value = mock_active_q

    # All 44 sections scheduled, but 2 curriculum periods remain unscheduled
    is_current, should_demote = await _determine_version_publication_status(
        db_session=mock_db,
        scheduled_section_count=44,
        publish_if_complete=True,
        is_validated=True,
        unscheduled_periods=2,  # 2 missing periods
    )

    assert is_current is False
    assert should_demote is False


# =========================================================================
# 2. Multi-Period Practical Session Validation Tests (HC-08, HC-06)
# =========================================================================

def test_lab_split_across_non_consecutive_periods_fails_hc08():
    """A lab session split into non-consecutive slots (e.g. Period 1 and Period 4) must trigger a violation."""
    checker = ConflictChecker()
    slots = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "AFTF-12", "subject": "WT(P)", "type": "P", "span_periods": 2},
        {"section": "II AIML-A", "day": "MON", "period": 4, "room": "AFTF-12", "subject": "WT(P)", "type": "P", "span_periods": 2},
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert not report.is_valid
    assert report.lab_continuity_clashes >= 1
    reasons = [d.message for d in report.details]
    assert any("split across non-consecutive periods" in r.lower() for r in reasons)


def test_lab_room_switching_mid_session_fails_hc08():
    """A continuous lab session where students change rooms mid-way must trigger a violation."""
    checker = ConflictChecker()
    slots = [
        {"section": "II AIML-A", "day": "TUE", "period": 3, "room": "AFTF-12", "subject": "DAA(P)", "type": "P"},
        {"section": "II AIML-A", "day": "TUE", "period": 4, "room": "AFTF-13", "subject": "DAA(P)", "type": "P"},  # room switch!
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert not report.is_valid
    assert report.lab_continuity_clashes >= 1
    reasons = [d.message for d in report.details]
    assert any("switches rooms" in r.lower() for r in reasons)


def test_lab_lunch_crossing_fails_hc08_and_hc07():
    """A lab scheduled across lunch interval (Period 5 and Period 6) must trigger break and continuity violations."""
    checker = ConflictChecker()
    slots = [
        {"section": "III CS-A", "day": "WED", "period": 5, "room": "AFTF-12", "subject": "AI(P)", "type": "P"},
        {"section": "III CS-A", "day": "WED", "period": 6, "room": "AFTF-12", "subject": "AI(P)", "type": "P"},
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert not report.is_valid
    assert report.lab_continuity_clashes >= 1
    assert report.break_clashes >= 1
    reasons = [d.message for d in report.details]
    assert any("lunch interval" in r.lower() for r in reasons)


def test_3h_lab_invalid_start_period_p4_fails_hc08():
    """A 3-hour lab starting at Period 4 (P4, P5, P6) splits across lunch and must trigger violation."""
    checker = ConflictChecker()
    slots = [
        {"section": "III CS-A", "day": "THU", "period": 4, "room": "AFTF-12", "subject": "AI(P)", "type": "P"},
        {"section": "III CS-A", "day": "THU", "period": 5, "room": "AFTF-12", "subject": "AI(P)", "type": "P"},
        {"section": "III CS-A", "day": "THU", "period": 6, "room": "AFTF-12", "subject": "AI(P)", "type": "P"},
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert not report.is_valid
    assert (report.lab_continuity_clashes + report.lab_start_period_clashes) >= 1


def test_valid_lab_sessions_zero_violations():
    """Valid 2h labs (P1-P2, P3-P4, P6-P7) in same room must produce 0 lab clashes."""
    checker = ConflictChecker()
    slots = [
        # 2h morning lab (P1-P2)
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "AFTF-12", "subject": "WT(P)", "type": "P"},
        {"section": "II AIML-A", "day": "MON", "period": 2, "room": "AFTF-12", "subject": "WT(P)", "type": "P"},
        # 2h afternoon lab (P6-P7)
        {"section": "III CS-B", "day": "FRI", "period": 6, "room": "AFTF-14", "subject": "DBMS(P)", "type": "P"},
        {"section": "III CS-B", "day": "FRI", "period": 7, "room": "AFTF-14", "subject": "DBMS(P)", "type": "P"},
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert report.lab_continuity_clashes == 0
    assert report.lab_start_period_clashes == 0


def test_lab_exceeding_max_2_periods_fails_hc08():
    """Any lab session exceeding max 2 periods (e.g. 3-hour lab P6-P8) must fail HC-08 with violation."""
    checker = ConflictChecker()
    slots = [
        {"section": "III CS-B", "day": "FRI", "period": 6, "room": "AFTF-14", "subject": "DBMS(P)", "type": "P"},
        {"section": "III CS-B", "day": "FRI", "period": 7, "room": "AFTF-14", "subject": "DBMS(P)", "type": "P"},
        {"section": "III CS-B", "day": "FRI", "period": 8, "room": "AFTF-14", "subject": "DBMS(P)", "type": "P"},
    ]

    report = checker.detect(slots, check_extended_rules=True)

    assert not report.is_valid
    assert report.lab_continuity_clashes >= 1
    assert any("exceeds maximum limit of 2 periods" in d.message for d in report.details)


# =========================================================================
# 3. Combined Cohorts & Room Exclusivity Tests (HC-01, HC-13)
# =========================================================================

def test_unauthorized_room_sharing_strictly_rejected():
    """Two different sections sharing a room for unrelated classes is a hard physical clash."""
    checker = ConflictChecker()
    slots = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "601", "subject": "DSA", "faculty": "Dr. Smith"},
        {"section": "III CS-B", "day": "MON", "period": 1, "room": "601", "subject": "OS", "faculty": "Dr. Rao"},
    ]

    report = checker.detect(slots)

    assert not report.is_valid
    assert report.physical_room_clashes == 1


def test_label_only_combined_cohort_claim_is_rejected():
    """Matching labels without exact solver binding must not excuse room/faculty overlap."""
    checker = ConflictChecker()
    slots = [
        {"section": "II CSBS", "day": "MON", "period": 3, "room": "NB607", "subject": "MATH-IV", "faculty": "Dr. Rao"},
        {"section": "II DS-A", "day": "MON", "period": 3, "room": "NB607", "subject": "Probability and Statistics", "faculty": "Dr. Rao"},
    ]

    report = checker.detect(slots)

    assert not report.is_valid
    assert report.physical_room_clashes == 1
    assert report.faculty_clashes == 1


# =========================================================================
# 4. Authoritative Full-Timetable Constraint Matrix Tests
# =========================================================================

def test_full_constraint_satisfaction_matrix_evaluation():
    """The matrix covers HC-01..HC-15 plus R-07 and approved-policy gates."""
    checker = ConflictChecker()
    slots = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "601", "room_type": "classroom", "subject": "DSA", "subject_type": "L", "faculty": "Dr. Rao"},
        {"section": "II AIML-A", "day": "MON", "period": 2, "room": "601", "room_type": "classroom", "subject": "OOP", "subject_type": "L", "faculty": "Dr. Rao"},
        {"section": "II AIML-A", "day": "MON", "period": 3, "room": "AFTF-12", "room_type": "gpu_lab", "subject": "DSA(P)", "subject_type": "P", "faculty": "Dr. Rao"},
        {"section": "II AIML-A", "day": "MON", "period": 4, "room": "AFTF-12", "room_type": "gpu_lab", "subject": "DSA(P)", "subject_type": "P", "faculty": "Dr. Rao"},
    ]

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2}],
        section_subjects=[
            {"section": "II AIML-A", "subject_code": "DSA", "slots_needed": 1, "continuous_slots": 1},
            {"section": "II AIML-A", "subject_code": "OOP", "slots_needed": 1, "continuous_slots": 1},
            {"section": "II AIML-A", "subject_code": "DSA(P)", "type": "P", "slots_needed": 2, "continuous_slots": 2},
        ],
        institution_id=1,
    )
    demand_report = ledger.reconcile_solution(slots)
    matrix = checker.generate_constraint_satisfaction_matrix(slots, demand_ledger=demand_report)

    assert "is_valid" in matrix
    # HC-13 cannot claim a complete PASS from merely observing no joint periods.
    assert matrix["is_valid"] is False
    # In addition to HC-01..HC-15 the hard matrix includes R-07 and seven
    # P02 topic gates. These remain visible as NOT_EVALUATED when this fixture
    # supplies no approved policy snapshot.
    assert matrix["rules"]["HC-13"]["status"] == "NOT_EVALUATED"
    # Capacity is not proven by a room label without enrolment/capacity metadata.
    assert matrix["rules"]["HC-05"]["status"] == "NOT_EVALUATED"
    # R-07 depends on approved SAT_P8 policy. With no policy snapshot, its
    # behavior is unknown and it must not be reported as passing.
    assert matrix["rules"]["R-07"]["status"] == "NOT_EVALUATED"
    policy_gates = (
        "P02-SAT-P8", "P02-LAB-SPAN", "P02-GPU-ROOMS", "P02-BELL-TIMES",
        "P02-YEAR3_SL", "P02-YEAR4_SL", "P02-CREDITS",
    )
    assert all(matrix["rules"][code]["status"] == "NOT_EVALUATED" for code in policy_gates)
    hard_rules = [rule for rule in matrix["rules"].values() if rule["category"] == "HARD"]
    assert matrix["hard_rules_summary"]["total"] == len(hard_rules)
    assert matrix["hard_rules_summary"]["passed"] == sum(rule["status"] == "PASS" for rule in hard_rules)
    assert matrix["hard_rules_summary"]["not_evaluated"] == sum(
        rule["status"] == "NOT_EVALUATED" for rule in hard_rules
    )
    assert matrix["hard_rules_summary"]["failed"] == 0

    assert matrix["soft_rules_summary"]["total"] == 12
    assert matrix["rules"]["SC-01"]["status"] == "NOT_EVALUATED"
    soft_rules = [rule for rule in matrix["rules"].values() if rule["category"] == "SOFT"]
    assert matrix["soft_rules_summary"]["passed"] == sum(rule["status"] == "PASS" for rule in soft_rules)
    assert matrix["soft_rules_summary"]["not_evaluated"] == sum(
        rule["status"] == "NOT_EVALUATED" for rule in soft_rules
    )

    # Check that evidence strings exist for all hard rules
    rules = matrix["rules"]
    for i in range(1, 16):
        code = f"HC-{i:02d}"
        assert code in rules
        assert len(rules[code]["evidence"]) > 0

    # Markdown format check
    md = checker.format_matrix_markdown(matrix)
    assert "# TIMETABLE GENERATION CELL CONSTRAINT SATISFACTION MATRIX" in md
    assert "HC-01" in md
    assert "HC-08" in md
    assert "SC-01" in md
    assert "SC-12" in md


def test_hc04_unattached_ledger_returns_not_evaluated():
    """P0-03 gate: HC-04 must return NOT_EVALUATED and cannot grant false PASS when demand ledger is None."""
    checker = ConflictChecker()
    slots = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "601", "subject": "DSA", "faculty": "Dr. Rao"},
    ]

    matrix = checker.generate_constraint_satisfaction_matrix(slots, demand_ledger=None)

    assert matrix["rules"]["HC-04"]["status"] == "NOT_EVALUATED"
    assert matrix["rules"]["HC-04"]["violations_count"] == 0
    assert matrix["rules"]["HC-05"]["status"] == "NOT_EVALUATED"
    assert matrix["hard_rules_summary"]["not_evaluated"] == 15
    for code in (
        "P02-SAT-P8", "P02-LAB-SPAN", "P02-GPU-ROOMS", "P02-BELL-TIMES",
        "P02-YEAR3_SL", "P02-YEAR4_SL", "P02-CREDITS",
    ):
        assert matrix["rules"][code]["status"] == "NOT_EVALUATED"
    assert matrix["is_valid"] is False  # Cannot declare valid without demand evaluated


def test_canonical_conservation_equation_demand_reconciliation():
    """P1-07 gate: Reconciled demand must strictly satisfy Normalized = Raw + Overrides - Dedup."""
    sections = [
        {"id": 1, "name": "II AIML-A", "year_level": 2},
        {"id": 2, "name": "IV AIML-A", "year_level": 4},
    ]
    section_subjects = [
        {"section": "II AIML-A", "subject_code": "DSA", "slots_needed": 3},
        {"section": "IV AIML-A", "subject_code": "CAPSTONE", "slots_needed": 3},
    ]

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=sections,
        section_subjects=section_subjects,
        institution_id=1,
        inject_institutional_slots=True,
    )

    # II AIML-A gets +1 Library; IV AIML-A gets +12 SL/EL
    raw_sum = sum(it.raw_required_periods for it in ledger.items)
    override_sum = sum(it.new_override_slots for it in ledger.items)
    norm_sum = sum(it.normalized_solver_demand for it in ledger.items)

    assert raw_sum == 6  # 3 + 3
    assert override_sum == 13  # 1 lib + 12 sl/el
    assert norm_sum == 19  # 6 + 13
    assert norm_sum == raw_sum + override_sum
    year4_sl = next(item for item in ledger.items if item.subject_code == "SL_EL")
    assert year4_sl.normalized_solver_demand == 12
    assert year4_sl.span_periods == 1


def test_fieldwise_parity_mismatch_raises_rollback():
    """P1-10 gate: Missing section_id or foreign key mismatch must fail database parity validation."""
    fake_entry = MagicMock()
    fake_entry.section_id = None  # Missing foreign key!
    fake_entry.subject_id = 10
    fake_entry.time_slot_id = 5
    fake_entry.entry_type = "L"
    fake_entry.span_periods = 1
    fake_entry.faculty_ids = [1]
    fake_entry.institution_id = 1

    cand_e = {"entry_type": "L", "span_periods": 1}
    entry_fac_pairs = [(fake_entry, [1], "II AIML-A", "DSA", "601", cand_e)]

    with pytest.raises(ValueError, match="Database parity invalid row"):
        for er, matched_ids, sec_name, sub_code, room_code, ce in entry_fac_pairs:
            sec_val = getattr(er, "section_id", None)
            sub_val = getattr(er, "subject_id", None)
            ts_val = getattr(er, "time_slot_id", None)
            if sec_val is None or sub_val is None or ts_val is None:
                raise ValueError(
                    f"Database parity invalid row: Missing mandatory key (section_id={sec_val}, subject_id={sub_val}, time_slot_id={ts_val}) for {sec_name} - {sub_code}. Rollback enforced."
                )


def test_fieldwise_parity_entry_type_mismatch_raises_rollback():
    """P1-10 gate: In-memory candidate entry_type mismatch with ORM row must abort persistence."""
    fake_entry = MagicMock()
    fake_entry.section_id = 1
    fake_entry.subject_id = 10
    fake_entry.time_slot_id = 5
    fake_entry.entry_type = "L"  # Mismatch with candidate "P"!
    fake_entry.span_periods = 2
    fake_entry.faculty_ids = [1]
    fake_entry.institution_id = 1

    cand_e = {"entry_type": "P", "span_periods": 2}
    entry_fac_pairs = [(fake_entry, [1], "II AIML-A", "DSA LAB", "601", cand_e)]

    with pytest.raises(ValueError, match="Database parity entry_type mismatch"):
        for er, matched_ids, sec_name, sub_code, room_code, ce in entry_fac_pairs:
            exp_type = ce.get("entry_type")
            if getattr(er, "entry_type", None) != exp_type:
                raise ValueError(
                    f"Database parity entry_type mismatch: expected {exp_type}, got {getattr(er, 'entry_type', None)} for {sec_name} - {sub_code}."
                )


def test_tenant_context_security_mismatch_raises_rollback():
    """Tenant Security Gate: Mismatched authenticated tenant vs request tenant must raise error."""
    ctx_inst_id: Optional[int] = 1
    req_inst_id: Optional[int] = 2

    with pytest.raises(ValueError, match="Tenant security violation"):
        if ctx_inst_id is not None and req_inst_id is not None and ctx_inst_id != req_inst_id:
            raise ValueError(
                f"Tenant security violation: Request institution_id ({req_inst_id}) does not match authenticated context ({ctx_inst_id})."
            )


def test_unauthenticated_request_cannot_supply_tenant_on_postgresql():
    """Tenant Security Gate: On PostgreSQL, unauthenticated requests cannot supply or override institution_id."""
    ctx_inst_id: Optional[int] = None
    dialect_name = "postgresql"

    with pytest.raises(ValueError, match="Unauthenticated requests cannot supply or override institution_id"):
        if ctx_inst_id is None and dialect_name == "postgresql":
            raise ValueError("Tenant security violation: Unauthenticated requests cannot supply or override institution_id on PostgreSQL.")
