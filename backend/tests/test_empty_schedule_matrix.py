from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import CurriculumDemandLedger


def test_absent_schedule_cannot_certify_constraint_compliance():
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([])
    assert matrix["is_valid"] is False
    assert all(rule["status"] == "NOT_EVALUATED" for rule in matrix["rules"].values())
    assert matrix["hard_rules_summary"]["passed"] == 0
    assert matrix["soft_rules_summary"]["passed"] == 0


def test_absent_schedule_preserves_missing_curriculum_evidence():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        [{"id": 1, "name": "II AIML-A", "year_level": 2}],
        [{"section_id": 1, "subject_code": "DS", "slots_needed": 3}],
    )
    report = ledger.reconcile_solution([])
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([], report)
    assert matrix["is_valid"] is False
    assert matrix["rules"]["HC-04"]["status"] == "FAIL"
    assert matrix["rules"]["HC-04"]["violations_count"] == 3
    assert matrix["hard_rules_summary"]["not_evaluated"] == 14
    assert matrix["soft_rules_summary"]["not_evaluated"] == 12
