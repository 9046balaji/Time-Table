"""Regression & E2E tests for Phase 2 algorithms:
1. Hierarchical Beam Search (`HierarchicalBeamSearch`)
2. Solver-Native IIS (`CPSATSolver.extract_iis_assumptions`)
3. GNN Supervised Offline Trainer (`HeterogeneousGNNWarmStarter.train_on_schedules`)
4. RL-ALNS Offline Trainer (`RLAdaptiveLNS.train_offline`)
5. 1D Discrete Kalman Filter Telemetry Ingest (`CampusDigitalTwinService.ingest_telemetry`)
6. `LayaCPSATIntegrator.compute_objective_weights()`
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.campus_digital_twin_service import CampusDigitalTwinService
from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
from solver.adaptive_lns_rl import DestroyOperatorType, RLAdaptiveLNS
from solver.beam_search import HierarchicalBeamSearch
from solver.csat_solver import CPSATSolver, SolverConfig
from solver.neural_warm_start import HAS_TORCH, HeterogeneousGNNWarmStarter


def test_hierarchical_beam_search_solves_multi_stage():
    sections = [
        {"id": 1, "name": "II CS-A", "year_level": 2, "student_count": 30},
        {"id": 2, "name": "II CS-B", "year_level": 2, "student_count": 30},
    ]
    subjects = [
        {
            "id": 11, "section_id": 1, "subject_id": 101, "subject_code": "CS201",
            "subject_name": "Data Structures", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof A",
        },
        {
            "id": 12, "section_id": 2, "subject_id": 102, "subject_code": "CS202",
            "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Prof A",
        },
    ]
    rooms = [
        {"id": 201, "code": "R101", "room_type": "classroom", "capacity": 40},
        {"id": 202, "code": "R102", "room_type": "classroom", "capacity": 40},
    ]
    slots = [
        {"id": "MON3", "day": "MON", "period": 3, "slot_type": "regular"},
        {"id": "TUE3", "day": "TUE", "period": 3, "slot_type": "regular"},
    ]

    beam = HierarchicalBeamSearch(beam_width=2, branch_seeds=2)
    res = beam.solve(
        solver_cls=CPSATSolver,
        base_config=SolverConfig(algorithm="CP-SAT", timeout_seconds=10.0),
        stages=[[sections[0]], [sections[1]]],
        section_subjects=subjects,
        rooms=rooms,
        time_slots=slots,
    )
    assert res["status"] == "OPTIMAL"
    assert res["failed_stages"] == 0
    assert len(res["entries"]) == 2
    assert res["beam_width"] == 2


def test_solver_native_iis_extracts_minimal_conflict_core():
    def _build(model, add_assumed):
        x = model.NewIntVar(0, 10, "x")
        y = model.NewIntVar(0, 10, "y")
        z = model.NewIntVar(0, 10, "z")
        add_assumed("x_gt_y", model.Add(x > y))
        add_assumed("y_gt_z", model.Add(y > z))
        add_assumed("z_gt_x", model.Add(z > x))
        add_assumed("safe_bound", model.Add(x >= 0))

    res = CPSATSolver.extract_iis_assumptions(_build, timeout_seconds=3.0)
    assert res["status"] == "INFEASIBLE"
    assert set(res["iis_core"]) == {"x_gt_y", "y_gt_z", "z_gt_x"}
    assert "safe_bound" not in res["iis_core"]


def test_gnn_offline_trainer_and_checkpoint_roundtrip(tmp_path):
    sections = [{"id": "SEC_1", "name": "II CS-A", "student_count": 60}]
    subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB_1", "subject_code": "CS201", "subject_type": "L", "continuous_slots": 1},
    ]
    rooms = [{"id": "RM_1", "code": "601", "capacity": 70, "room_type": "classroom"}]
    sample_sched = [
        {"section_id": "SEC_1", "subject_id": "SUB_1", "room_id": "RM_1", "day": "MON", "period": 3}
    ]

    gnn = HeterogeneousGNNWarmStarter()
    stats = gnn.train_on_schedules(
        schedules=[sample_sched],
        sections=sections,
        section_subjects=subjects,
        rooms=rooms,
        epochs=3,
    )
    if not HAS_TORCH:
        assert stats == {"trained": False, "reason": "torch_unavailable", "samples": 0}
        assert gnn._inference_enabled is False
        return
    assert stats["trained"] is True
    assert stats["samples"] == 3
    assert gnn._inference_enabled is True

    ckpt = tmp_path / "trained_gnn.pt"
    assert gnn.save_checkpoint(str(ckpt)) is True
    gnn_reloaded = HeterogeneousGNNWarmStarter()
    assert gnn_reloaded.load_checkpoint(str(ckpt)) is True
    assert gnn_reloaded._inference_enabled is True


def test_rl_alns_offline_trainer_and_state_roundtrip(tmp_path):
    rl = RLAdaptiveLNS(seed=7)
    episodes = [
        {"state": [0.5] * 16, "operator": DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY.value, "reward": 10.0},
        {"state": [0.2] * 16, "operator": DestroyOperatorType.FACULTY_ROTATION_DESTROY.value, "reward": 5.0},
    ]
    stats = rl.train_offline(episodes, epochs=2)
    assert stats["trained"] is True
    assert stats["samples"] == 4

    state_file = tmp_path / "trained_rl.json"
    assert rl.save_state(str(state_file)) is True
    rl2 = RLAdaptiveLNS(seed=7)
    assert rl2.load_state(str(state_file)) is True
    assert rl2.operator_call_counts[DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY.value] == 2


def test_kalman_filter_occupancy_ingest():
    # Noisy stream around 0 students -> Kalman filter smooths and flags GHOST_PREDICTED
    room_code = next(iter(CampusDigitalTwinService.CAMPUS_NODES.keys()))
    smoothed, forecasts = CampusDigitalTwinService.ingest_telemetry(
        raw_sensor_streams={room_code: [0.0, 2.0, 0.0, 1.0, 0.0]},
        scheduled_enrollments={room_code: 60},
    )
    assert 0.0 <= smoothed[room_code] < 2.0
    match = next(f for f in forecasts if f.room_code == room_code)
    assert match.status == "GHOST_PREDICTED"


def test_laya_compute_objective_weights():
    weights = LayaCPSATIntegrator.compute_objective_weights("minimize faculty fatigue and travel")
    assert isinstance(weights, dict)
    assert len(weights) > 0


def test_rl_continuous_learning_and_monitoring(tmp_path):
    state_file = tmp_path / "continuous_rl.json"
    rl = RLAdaptiveLNS(seed=7, state_path=str(state_file))
    rl.record_episode([0.5] * 16, DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value, 10.0, 2, 0)
    rl.record_episode([0.2] * 16, DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY.value, 5.0, 1, 0)
    metrics = rl.get_monitoring_metrics()
    assert metrics["total_episodes"] == 2
    assert metrics["resolved_episodes"] == 2
    assert metrics["clash_resolution_rate"] == 1.0
    assert metrics["avg_reward"] == 7.5
    assert state_file.is_file()

    rl_reloaded = RLAdaptiveLNS(seed=7, state_path=str(state_file))
    assert rl_reloaded.operator_call_counts[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value] == 1
