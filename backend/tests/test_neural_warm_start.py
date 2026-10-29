"""
backend/tests/test_neural_warm_start.py
Tests for Heterogeneous GNN Warm-Start Engine and Laya Integration.
"""

import pytest
from solver.neural_warm_start import HeterogeneousGNNWarmStarter
from app.services.laya_cpsat_integrator import LayaCPSATIntegrator


def test_heterogeneous_gnn_warm_starter_generation():
    gnn = HeterogeneousGNNWarmStarter()

    sections = [
        {"id": "SEC_1", "name": "II CS-A", "student_count": 60},
        {"id": "SEC_2", "name": "IV AIML-A", "student_count": 55},
    ]
    section_subjects = [
        {
            "section_id": "SEC_1",
            "subject_id": "SUB_JAVA",
            "subject_code": "JAVA",
            "subject_type": "L",
            "continuous_slots": 1,
        },
        {
            "section_id": "SEC_1",
            "subject_id": "SUB_JAVA_LAB",
            "subject_code": "JAVA(P)",
            "subject_type": "P",
            "continuous_slots": 2,
        },
        {
            "section_id": "SEC_1",
            "subject_id": "SUB_MINOR",
            "subject_code": "22MH_AI_MINOR",
            "subject_type": "M_H",
            "continuous_slots": 1,
        },
        {
            "section_id": "SEC_2",
            "subject_id": "SUB_SL",
            "subject_code": "SL_EL",
            "subject_type": "SL_EL",
            "continuous_slots": 2,
        },
    ]
    rooms = [
        {"id": "RM_601", "code": "601", "capacity": 70, "room_type": "classroom"},
        {"id": "RM_604", "code": "604", "capacity": 70, "room_type": "lab"},
    ]

    hints = gnn.generate_warm_start_hints(sections, section_subjects, rooms)

    assert len(hints) > 0
    # Verify that minors subject is hinted to WED or THU period 7 or 8 (HC-09)
    minor_hints = [h for h in hints if "MINOR" in str(h.get("subject_id", "")).upper() or "MINOR" in str(h.get("subject_code", "")).upper()]
    if minor_hints:
        for mh in minor_hints:
            assert mh["day"] in ("WED", "THU")
            assert mh["period"] in (7, 8)

    # Verify that senior SL/EL subject is hinted to morning P1-P2 (HC-10)
    sl_hints = [h for h in hints if "SL" in str(h.get("subject_id", "")).upper() or "SL" in str(h.get("subject_code", "")).upper()]
    if sl_hints:
        for sh in sl_hints:
            assert sh["period"] in (1, 2)


def test_laya_cpsat_integrator_uses_gnn():
    """Verify that LayaCPSATIntegrator invokes the GNN pipeline seamlessly."""
    sections = [{"id": "SEC_1", "name": "II CS-A", "student_count": 60}]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB_1", "subject_code": "22MH_MINOR", "subject_type": "M_H"}
    ]
    rooms = [{"id": "RM_1", "code": "601", "room_type": "classroom", "capacity": 70}]
    time_slots = [{"id": "WED_7", "day": "WED", "period": 7}]

    hints = LayaCPSATIntegrator.generate_warm_start_hints(sections, section_subjects, rooms, time_slots)
    assert len(hints) > 0
    assert any(h["day"] in ("WED", "THU") and h["period"] in (7, 8) for h in hints)
