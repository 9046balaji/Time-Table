import pytest
import sys, os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer


def test_phase10_ga_validation_gate():
    # Test GA Optimizer zero-hard-violation ConflictChecker validation gate (Risk D)
    ga = GeneticAlgorithmOptimizer(population_size=10, generations=5)
    initial_entries = [
        {
            "section": "SEC-A", "subject": "DS", "subject_type": "L",
            "room": "NB601", "room_type": "CLASSROOM", "room_capacity": 40,
            "student_count": 20, "day": "MON", "period": 1, "faculty": ["Dr. Reddy"],
        }
    ]
    res = ga.optimize(
        initial_entries,
        validation_context={
            "sections": [{"id": "SEC-A", "name": "SEC-A", "student_count": 20}],
            "rooms": [{"code": "NB601", "room_type": "CLASSROOM", "capacity": 40}],
        },
    )

    assert res["algorithm"] == "GeneticAlgorithm"
    assert "is_validated" in res
    assert "validation_passed" in res
    assert res["is_validated"] is True
