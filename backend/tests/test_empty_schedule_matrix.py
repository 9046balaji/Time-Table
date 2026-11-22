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
    assert matrix["hard_violation_count_semantics"] == "SUM_OF_RULE_LEVEL_COUNTS_NOT_DEDUPLICATED"
    assert matrix["total_hard_violations"] == sum(
        rule["violations_count"]
        for rule in matrix["rules"].values()
        if rule["category"] == "HARD"
    )
    markdown = ConflictChecker().format_matrix_markdown(matrix)
    assert "summed across rules; not deduplicated" in markdown
    assert "not a unique clash or unique-record count" in markdown
    # HC-04 is a known FAIL (the ledger has three unmet periods); all other
    # hard rules, including the independent policy gates, remain unevaluated.
    hard_rules = [rule for rule in matrix["rules"].values() if rule["category"] == "HARD"]
    assert matrix["hard_rules_summary"]["total"] == len(hard_rules)
    assert matrix["hard_rules_summary"]["not_evaluated"] == sum(
        rule["status"] == "NOT_EVALUATED" for rule in hard_rules
    )
    assert matrix["hard_rules_summary"]["not_evaluated"] == len(hard_rules) - 1
    assert matrix["soft_rules_summary"]["not_evaluated"] == 12
