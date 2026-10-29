"""
backend/tests/test_preference_learning.py
Unit and Integration Tests for Neural Collaborative Filtering (NeuMF) Dynamic Faculty Preference Learning.
"""

import pytest
from solver.preference_learning import DynamicPreferenceEngine, normalize_token, TORCH_AVAILABLE
from solver.automated_faculty_allocator import AutomatedFacultyAllocator


def test_neumf_normalization_and_priors():
    engine = DynamicPreferenceEngine()
    engine.register_entities(
        faculty_names=["Dr. P. Kalpana", "Mr. K. Suresh"],
        course_codes=["JAVA (P)", "PYTHON-L", "DBMS (LAB)"],
    )

    assert "DRPKALPANA" in engine.faculty_to_idx
    assert "JAVA" in engine.course_to_idx
    assert "PYTHON" in engine.course_to_idx

    # Explicit prior
    engine.set_explicit_prior("Dr. P. Kalpana", "JAVA", 0.95)
    affinity = engine.get_affinity("Dr. P. Kalpana", "JAVA")
    assert 0.80 <= affinity <= 1.0

    # Unregistered or cold-start fallback
    neutral_affinity = engine.get_affinity("Unknown Faculty", "UNKNOWN_COURSE")
    assert 0.40 <= neutral_affinity <= 0.60


def test_neumf_training_on_interaction_logs():
    engine = DynamicPreferenceEngine()
    logs = [
        {"faculty": "Dr. A. Sharma", "course": "ML", "rating": 1.0, "swap_requested": False},
        {"faculty": "Dr. A. Sharma", "course": "ML", "rating": 1.0, "swap_requested": False},
        {"faculty": "Dr. A. Sharma", "course": "OS", "rating": 0.2, "swap_requested": True},
        {"faculty": "Prof. B. Rao", "course": "OS", "rating": 1.0, "swap_requested": False},
        {"faculty": "Prof. B. Rao", "course": "OS", "rating": 0.9, "swap_requested": False},
        {"faculty": "Prof. B. Rao", "course": "ML", "rating": 0.1, "swap_requested": True},
    ]

    metrics = engine.train_on_interaction_logs(logs, epochs=15)
    assert metrics["samples"] == len(logs)

    # Sharma should have significantly higher affinity for ML than OS
    sharma_ml = engine.get_affinity("Dr. A. Sharma", "ML")
    sharma_os = engine.get_affinity("Dr. A. Sharma", "OS")
    assert sharma_ml > sharma_os

    # Rao should have significantly higher affinity for OS than ML
    rao_os = engine.get_affinity("Prof. B. Rao", "OS")
    rao_ml = engine.get_affinity("Prof. B. Rao", "ML")
    assert rao_os > rao_ml


def test_automated_faculty_allocator_with_preference_engine():
    """
    Verifies that AutomatedFacultyAllocator takes NeuMF preference affinities
    into account during CP-SAT allocation to assign faculty to their preferred courses.
    """
    engine = DynamicPreferenceEngine()
    engine.register_entities(
        faculty_names=["FAC_JAVA_FAN", "FAC_PYTHON_FAN"],
        course_codes=["JAVA", "PYTHON"],
    )
    # Set explicit preferences
    engine.set_explicit_prior("FAC_JAVA_FAN", "JAVA", 1.0)
    engine.set_explicit_prior("FAC_JAVA_FAN", "PYTHON", 0.05)
    engine.set_explicit_prior("FAC_PYTHON_FAN", "PYTHON", 1.0)
    engine.set_explicit_prior("FAC_PYTHON_FAN", "JAVA", 0.05)

    sections = [
        {"id": "SEC_1", "name": "II CS-A", "year": 2, "strength": 60, "branch": "CS"},
    ]
    curriculum = [
        {"subject_code": "JAVA", "subject_name": "Java Programming", "subject_type": "L", "weekly_hours": 4, "continuous_slots": 1},
        {"subject_code": "PYTHON", "subject_name": "Python Programming", "subject_type": "L", "weekly_hours": 4, "continuous_slots": 1},
    ]
    faculty_pool = [
        {
            "name": "FAC_JAVA_FAN",
            "designation": "Assistant Professor",
            "cadre": "Assistant Professor",
            "max_hours": 16,
            "qualified_subjects": ["JAVA", "PYTHON"],
            "is_leadership": False,
        },
        {
            "name": "FAC_PYTHON_FAN",
            "designation": "Assistant Professor",
            "cadre": "Assistant Professor",
            "max_hours": 16,
            "qualified_subjects": ["JAVA", "PYTHON"],
            "is_leadership": False,
        },
    ]

    allocator = AutomatedFacultyAllocator(timeout_seconds=5)
    result = allocator.allocate(
        sections=sections,
        curriculum_requirements=curriculum,
        faculty_pool=faculty_pool,
        preference_engine=engine,
    )

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    matrix = result["allocation_matrix"]
    # Check that JAVA was assigned to FAC_JAVA_FAN and PYTHON to FAC_PYTHON_FAN
    assert matrix[("SEC_1", "JAVA")] == "FAC_JAVA_FAN"
    assert matrix[("SEC_1", "PYTHON")] == "FAC_PYTHON_FAN"
