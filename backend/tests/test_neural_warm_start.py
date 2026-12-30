"""
backend/tests/test_neural_warm_start.py
Tests for Heterogeneous GNN Warm-Start Engine and Laya Integration.
"""

import pytest
import solver.neural_warm_start as neural_warm_start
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


@pytest.mark.parametrize(
    ("remote_enabled", "checkpoint_path"),
    [("", "/app/models/verified-timetable-gnn.pt"), ("true", ""), ("", "")],
)
def test_remote_gnn_is_not_called_without_explicit_verified_checkpoint(
    monkeypatch, remote_enabled, checkpoint_path
):
    monkeypatch.setattr(neural_warm_start, "HAS_TORCH", False)
    monkeypatch.setenv("LAYA_SERVICE_URL", "http://laya_gpu:8001")
    monkeypatch.setenv("GNN_REMOTE_WARM_START_ENABLED", remote_enabled)
    monkeypatch.setenv("GNN_REMOTE_CHECKPOINT_PATH", checkpoint_path)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("remote GNN must stay disabled without an explicit checkpoint")

    monkeypatch.setattr(HeterogeneousGNNWarmStarter, "_try_remote_gpu_warm_start", fail_if_called)
    starter = HeterogeneousGNNWarmStarter()
    hints = starter.generate_warm_start_hints(
        sections=[{"id": "S1", "name": "II CS-A"}],
        section_subjects=[{"section_id": "S1", "subject_id": "MINOR1", "subject_code": "22MH_MINOR", "subject_type": "M_H"}],
        rooms=[{"id": "R1", "code": "601", "room_type": "classroom"}],
        time_slots=[{"id": "WED7", "day": "WED", "period": 7}],
    )

    assert hints
    assert starter.policy_status["status"] == "unavailable_torch_missing"
    assert starter._remote_request_attempted is False


def test_warm_start_log_includes_run_caller_and_source(caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="app.services.laya_cpsat_integrator"):
        hints = LayaCPSATIntegrator.generate_warm_start_hints(
            sections=[{"id": "S1", "name": "II CS-A"}],
            section_subjects=[{"section_id": "S1", "subject_id": "MINOR1", "subject_code": "22MH_MINOR", "subject_type": "M_H"}],
            rooms=[{"id": "R1", "code": "601", "room_type": "classroom"}],
            time_slots=[{"id": "WED7", "day": "WED", "period": 7}],
            run_id="solve-123",
            caller="test_solver",
        )

    assert hints
    assert "solver_warm_start run_id=solve-123 caller=test_solver source=heuristic_rotation" in caplog.text
    assert "hint_count=" in caplog.text
    assert "duration_ms=" in caplog.text
