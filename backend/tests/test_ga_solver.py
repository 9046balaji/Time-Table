import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.solver.fitness import FitnessEvaluator
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer


def test_fitness_evaluator():
    sample_entries = [
        {"day": "MON", "period": 1, "faculty_list": ["Dr. P. Kalpana"]},
        {"day": "MON", "period": 2, "faculty_list": ["Dr. P. Kalpana"]},
        {"day": "MON", "period": 4, "faculty_list": ["Dr. P. Kalpana"]},
        {"day": "MON", "period": 5, "faculty_list": ["Dr. P. Kalpana"]},
        {"day": "MON", "period": 7, "faculty_list": ["Dr. P. Kalpana"]},  # 5th hour in day > 4 max cap
    ]

    res = FitnessEvaluator.evaluate(sample_entries)
    assert res["soft_penalty_points"] > 0, "Should penalize faculty teaching > 4 hours in a single day"


def test_genetic_algorithm_optimizer():
    ga = GeneticAlgorithmOptimizer(population_size=10, generations=20)
    initial = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "faculty_list": ["Dr. P. Kalpana"]},
        {"section": "II AIML-A", "day": "MON", "period": 2, "faculty_list": ["Dr. P. Kalpana"]},
    ]
    opt_result = ga.optimize(initial)

    assert opt_result["generations"] == 20
    assert "fitness_score" in opt_result


if __name__ == "__main__":
    test_fitness_evaluator()
    test_genetic_algorithm_optimizer()


def test_bound_genes_rebind_only_to_unambiguous_calendar_slots():
    from backend.solver.independent_reference_validator import validate_schedule_independently

    for day, start in [("SUN", 9), ("TUE", 2)]:
        calendar = [
            {"id": n + 101, "day": day, "period": start + n, "shift_id": "A"}
            for n in range(2)
        ]
        rows = [
            {"section_id": 1, "day": day, "period": start, "shift_id": "A",
             "time_slot_id": 101, "subject_id": n, "faculty_name": str(n)}
            for n in (1, 2)
        ]
        ga = GeneticAlgorithmOptimizer(population_size=2, generations=0)
        result = ga.optimize(rows, time_slots=calendar)
        placed = result["optimized_entries"]
        assert {(r["time_slot_id"], r["period"]) for r in placed} == {(101, start), (102, start + 1)}
        assert all(r["period"] == start for r in rows)
        assert validate_schedule_independently(placed, time_slots=calendar).valid
        stale = [dict(placed[0], time_slot_id=102 if placed[0]["time_slot_id"] == 101 else 101)]
        assert "TIME_SLOT_IDENTITY_MISMATCH" in validate_schedule_independently(stale, time_slots=calendar).violations
        extra = {"id": 103, "day": day, "period": start + 1, "shift_id": "A"}
        ambiguous = ga.optimize(rows, time_slots=calendar + [extra])
        assert ambiguous["status"] == "UNRESOLVED_BINDING"
        assert ambiguous["is_validated"] is False
        wrong_shift = ga.optimize(rows, time_slots=[calendar[0], dict(calendar[1], shift_id="B")])
        assert wrong_shift["status"] == "UNRESOLVED_BINDING"


def test_ga_does_not_replace_valid_seed_with_better_scoring_rejected_child(monkeypatch):
    from types import SimpleNamespace
    from backend.solver import genetic_algorithm as module

    seed = [{"section_id": 1, "subject_id": 3, "day": "MON", "period": 1, "room": "X"}]
    monkeypatch.setattr(module.random, "random", lambda: 0.0)
    monkeypatch.setattr(module.random, "choice", lambda options: options[-1])
    monkeypatch.setattr(module.FitnessEvaluator, "evaluate", lambda entries: {
        "fitness_score": entries[0]["period"], "soft_violations": 0,
    })
    monkeypatch.setattr(module.ConflictChecker, "detect", lambda self, entries, **kw:
                        SimpleNamespace(total_hard_violations=int(entries[0]["period"] == 2)))
    result = GeneticAlgorithmOptimizer(population_size=2, generations=1).optimize(
        seed,
        available_coordinates=[("MON", 1), ("MON", 2)],
        validation_context={"sections": [{"id": 1, "student_count": 10}], "rooms": [{"code": "X", "capacity": 20}]},
    )
    assert result["retained_valid_seed"] is True
    assert result["candidate_hard_violations"] == 1
    assert result["hard_violations"] == 0
    assert result["fitness_score"] == 1
    assert result["optimized_entries"] == seed


def test_ga_independent_room_overlap_vetoes_a_higher_scoring_child(monkeypatch):
    from types import SimpleNamespace
    from backend.solver import genetic_algorithm as module

    entries = [
        dict(section_id=i, subject_id=i, room="A", day="SUN", period=i, time_slot_id=i)
        for i in (1, 2)
    ]
    slots = [dict(id=i, day="SUN", period=i) for i in (1, 2)]
    context = {
        "sections": [dict(id=i, student_count=10) for i in (1, 2)],
        "rooms": [dict(code="A", capacity=20)],
    }
    monkeypatch.setattr(module.random, "random", lambda: 0.0)
    monkeypatch.setattr(module.random, "choice", lambda options: options[-1])
    monkeypatch.setattr(module.FitnessEvaluator, "evaluate", lambda rows: {
        "fitness_score": rows[0]["period"], "soft_violations": 0,
    })
    monkeypatch.setattr(module.ConflictChecker, "detect", lambda *args, **kw:
                        SimpleNamespace(total_hard_violations=0))
    result = GeneticAlgorithmOptimizer(population_size=2, generations=1).optimize(
        entries, time_slots=slots, validation_context=context
    )
    assert result["candidate_reference_violations"] == 1
    assert result["retained_valid_seed"] is True
    assert result["optimized_entries"] == entries


def test_native_ga_checks_share_explicit_calendar_without_mutating_context(monkeypatch):
    from backend.solver import genetic_algorithm as module

    detect = module.ConflictChecker.detect
    observed = []

    def record(self, entries, **kwargs):
        if kwargs.get("check_extended_rules"):
            observed.append(kwargs["context"])
        return detect(self, entries, **kwargs)

    monkeypatch.setattr(module.ConflictChecker, "detect", record)
    for day, period in [("SUN", 9), ("TUE", 2)]:
        slots = [dict(id=101, day=day, period=period)]
        context = {"time_slots": [], "rooms": [dict(code="A", capacity=20, room_type="classroom")],
                   "sections": [dict(id=1, student_count=10)]}
        entries = [dict(section_id=1, subject_id=1, room="A", day=day,
                        subject_type="L", room_type="classroom",
                        faculty_name="Example", period=period, time_slot_id=101)]
        result = GeneticAlgorithmOptimizer(population_size=2, generations=0).optimize(
            entries, time_slots=slots, validation_context=context
        )
        assert observed[-1] == {**context, "time_slots": slots}
        assert context["time_slots"] == []
        assert result["hard_violations"] == 0
