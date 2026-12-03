"""P16 regression checks: no random or untrained policy can steer repair."""

import pytest

from backend.solver import adaptive_lns_rl
from backend.solver.adaptive_lns_rl import DestroyOperatorType, RepairOperatorType, RLAdaptiveLNS
from backend.solver import neural_warm_start
from backend.solver import preference_learning
from backend.solver.conflict_checker import ClashDetail


@pytest.mark.parametrize("torch_available", [True, False])
def test_policy_is_unavailable_and_mab_remains_active(monkeypatch, torch_available):
    """Both runtime configurations use the adaptive MAB without model inference."""
    monkeypatch.setattr(adaptive_lns_rl, "HAS_TORCH", torch_available)

    engine = RLAdaptiveLNS()

    assert engine.policy_net is None
    assert engine.optimizer is None
    assert engine.policy_status["available"] is False
    assert engine.policy_status["fallback"] == "adaptive_multi_armed_bandit"
    assert engine.policy_status["status"] == (
        "disabled_untrained" if torch_available else "unavailable_torch_missing"
    )

    # Make the final operator dominate the roulette wheel. The selector must
    # honor these explicit MAB weights, even when a clash state is supplied.
    operators = list(DestroyOperatorType)
    for operator in operators:
        engine.destroy_weights[operator] = 1.0
    expected = operators[-1]
    engine.destroy_weights[expected] = 100.0
    monkeypatch.setattr(engine._rng, "uniform", lambda _low, _high: 50.0)

    selected = engine.select_destroy_operator(
        clash_report=adaptive_lns_rl.ClashReport(total_hard_violations=1),
        schedule=[{"id": "synthetic", "day": "MON", "period": 1}],
    )
    assert selected is expected


def test_same_seed_repeats_mab_operator_trace():
    first = RLAdaptiveLNS(seed=1729)
    second = RLAdaptiveLNS(seed=1729)

    first_trace = [
        (first.select_destroy_operator(), first.select_repair_operator())
        for _ in range(20)
    ]
    second_trace = [
        (second.select_destroy_operator(), second.select_repair_operator())
        for _ in range(20)
    ]

    assert first_trace == second_trace
    assert all(destroy in list(DestroyOperatorType) for destroy, _repair in first_trace)
    assert all(repair in list(RepairOperatorType) for _destroy, repair in first_trace)


def test_state_features_normalize_sunday_and_period_sixteen():
    report = adaptive_lns_rl.ClashReport(details=[ClashDetail(
        clash_type="ROOM", day="SUN", period=16, key="SYNTH",
        section_a="A", subject_a="X", section_b="B", subject_b="Y",
        message="Synthetic room conflict",
    )])

    state = RLAdaptiveLNS.extract_state_features(report, [])

    assert state[8] == 1.0
    assert state[9] == 1.0


def test_policy_status_explains_untrained_disable(monkeypatch):
    monkeypatch.setattr(adaptive_lns_rl, "HAS_TORCH", True)
    status = RLAdaptiveLNS().policy_status

    assert status["status"] == "disabled_untrained"
    assert "checkpoint" in status["reason"]
    assert "provenance" in status["reason"]


def test_gnn_random_weights_are_not_constructed_or_used(monkeypatch):
    """Torch availability must not make a fresh random GNN influence CP-SAT hints."""
    monkeypatch.setattr(neural_warm_start, "HAS_TORCH", True)

    def forbidden_random_model(*_args, **_kwargs):
        raise AssertionError("untrained GNN model construction must stay disabled")

    monkeypatch.setattr(
        neural_warm_start, "BipartiteGraphMessagePassing", forbidden_random_model, raising=False,
    )
    first = neural_warm_start.HeterogeneousGNNWarmStarter()
    assert first.model is None
    assert first._inference_enabled is False
    assert first.policy_status["available"] is False
    assert first.policy_status["status"] == "disabled_untrained"
    assert first.policy_status["fallback"] == "deterministic_rule_based"

    sections = [{"id": "SYNTH-A", "name": "II SYNTH-A", "student_count": 30}]
    demand = [{
        "section_id": "SYNTH-A", "subject_id": "SUB-1", "subject_code": "SYNTH101_MINOR",
        "subject_type": "M_H", "total_slots_needed": 1,
    }]
    rooms = [{"id": "ROOM-1", "code": "ROOM-1", "capacity": 40, "room_type": "classroom"}]
    slots = [{"id": "WED_7", "day": "WED", "period": 7}]

    first_hints = first.generate_warm_start_hints(sections, demand, rooms, slots)
    second_hints = neural_warm_start.HeterogeneousGNNWarmStarter().generate_warm_start_hints(
        sections, demand, rooms, slots,
    )
    assert first_hints == second_hints
    assert first_hints
    assert first_hints[0]["day"] == "WED" and first_hints[0]["period"] == 7


def test_gnn_status_reports_torch_unavailable(monkeypatch):
    monkeypatch.setattr(neural_warm_start, "HAS_TORCH", False)
    starter = neural_warm_start.HeterogeneousGNNWarmStarter()

    assert starter.model is None
    assert starter.policy_status["available"] is False
    assert starter.policy_status["status"] == "unavailable_torch_missing"
    assert starter.policy_status["fallback"] == "deterministic_rule_based"


@pytest.mark.parametrize("torch_available", [True, False])
def test_untrained_neumf_uses_only_explicit_prior(monkeypatch, torch_available):
    """Random NeuMF weights must not alter preferences before any training."""
    monkeypatch.setattr(preference_learning, "TORCH_AVAILABLE", torch_available)

    engine = preference_learning.DynamicPreferenceEngine()
    engine.register_entities(["SYNTH FACULTY"], ["SYNTH101"])
    engine.set_explicit_prior("SYNTH FACULTY", "SYNTH101", 0.91)

    assert engine._has_trained_interactions is False
    assert engine.get_affinity("SYNTH FACULTY", "SYNTH101") == 0.91

    cold_start = preference_learning.DynamicPreferenceEngine()
    cold_start.register_entities(["SYNTH FACULTY"], ["SYNTH101"])
    assert cold_start._has_trained_interactions is False
    assert cold_start.get_affinity("SYNTH FACULTY", "SYNTH101") == 0.5


def test_neumf_capability_flag_without_optional_model_class_fails_closed(monkeypatch):
    """A stale Torch-available flag must not activate an absent optional class."""
    monkeypatch.setattr(preference_learning, "TORCH_AVAILABLE", True)
    monkeypatch.setattr(preference_learning, "NeuMFCore", None, raising=False)

    engine = preference_learning.DynamicPreferenceEngine()
    engine.register_entities(["SYNTH FACULTY"], ["SYNTH101"])
    engine.set_explicit_prior("SYNTH FACULTY", "SYNTH101", 0.91)

    assert engine.model is None
    assert engine.optimizer is None
    assert engine.model_status == "unavailable_neumf_model_class"
    assert engine._has_trained_interactions is False
    assert engine.get_affinity("SYNTH FACULTY", "SYNTH101") == 0.91


@pytest.mark.parametrize("rating", [float("nan"), float("inf"), -0.01, 1.01, True, "not-a-rating"])
def test_neumf_rejects_invalid_training_ratings_before_mutating_state(rating):
    engine = preference_learning.DynamicPreferenceEngine()

    with pytest.raises(ValueError, match=r"finite number in \[0, 1\]"):
        engine.train_on_interaction_logs(
            [{"faculty": "SYNTH FACULTY", "course": "SYNTH101", "rating": rating}],
            epochs=1,
        )

    assert engine._has_trained_interactions is False
    assert engine.model is None
    assert engine.optimizer is None
    assert engine.faculty_to_idx == {}
    assert engine.course_to_idx == {}
    assert engine.model_status != "trained_interactions"
