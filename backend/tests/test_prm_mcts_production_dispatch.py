from types import SimpleNamespace
from typing import Any

import pytest

from app.services import tool_registry
from app.services.tool_registry import ToolRegistry


def _room_outage_fixture():
    entries = [{
        "id": 101, "section_id": 7, "section": "II SYNTH-A",
        "subject_id": 901, "subject_code": "SYNTH101", "entry_type": "L",
        "day": "MON", "period": 3, "room": "ROOM-OUT", "roomCode": "ROOM-OUT",
        "faculty": ["Synthetic Faculty"], "span_periods": 1,
    }]
    rooms = [
        {"code": "ROOM-OUT", "room_type": "classroom", "capacity": 60, "is_available": True},
        {"code": "ROOM-ALT", "room_type": "classroom", "capacity": 60, "is_available": True},
        {"code": "ROOM-TOO-SMALL", "room_type": "classroom", "capacity": 20, "is_available": True},
    ]
    return entries, rooms


class _Database:
    async def get(self, model, section_id):
        assert section_id == 7
        return SimpleNamespace(strength=50)


@pytest.mark.asyncio
async def test_mcts_single_room_repair_is_canonical_demand_gated_and_nonpublishable(monkeypatch):
    entries, rooms = _room_outage_fixture()
    calls: dict[str, Any] = {}

    class CandidateMCTS:
        def search(self, **kwargs):
            calls["search"] = kwargs
            candidate = [dict(entry) for entry in kwargs["base_schedule"]]
            candidate[0]["room"] = "ROOM-ALT"
            candidate[0]["roomCode"] = "ROOM-ALT"
            return {"resolved": True, "repaired_schedule": candidate}

    async def accept_candidate(db, version_id, candidate):
        calls["acceptance"] = (db, version_id, candidate)
        return {"demand": {"is_complete": True, "total_normalized_demand": 1},
                "matrix": {"is_valid": True}, "hard_violations": 0}

    monkeypatch.setattr("backend.solver.prm_mcts_scheduler.MCTSLookaheadScheduler", CandidateMCTS)
    monkeypatch.setattr(tool_registry._write_tools, "_validate_repair_acceptance", accept_candidate)

    result = await ToolRegistry._try_mcts_single_room_outage_repair(
        _Database(), version_id=44, original_entries=entries, rooms=rooms,
        room_code="ROOM-OUT", affected_sections=["II SYNTH-A"],
    )

    assert isinstance(result, dict)
    assert result["status"] == "FEASIBLE"
    assert result["class_coverage_status"] == "PASS"
    assert result["demand_report"]["total_normalized_demand"] == 1
    assert result["algorithm"] == "PRM_MCTS_SINGLE_ROOM_OUTAGE"
    assert result["accepted"] is False
    assert result["is_validated"] is False
    assert result["persistence_status"] == "NOT_ATTEMPTED"
    assert result["publication_status"] == "NOT_APPLICABLE"
    search_kwargs: dict[str, Any] = calls["search"]
    acceptance_args: tuple = calls["acceptance"]
    assert search_kwargs["allow_period_moves"] is False
    assert [room["code"] for room in search_kwargs["available_rooms"]] == ["ROOM-ALT"]
    assert acceptance_args[1] == 44


@pytest.mark.asyncio
async def test_mcts_candidate_is_not_feasible_when_canonical_demand_gate_rejects(monkeypatch):
    entries, rooms = _room_outage_fixture()

    class CandidateMCTS:
        def search(self, **kwargs):
            candidate = [dict(entry) for entry in kwargs["base_schedule"]]
            candidate[0]["room"] = "ROOM-ALT"
            return {"resolved": True, "repaired_schedule": candidate}

    async def reject_candidate(*args, **kwargs):
        raise ValueError("canonical demand incomplete")

    monkeypatch.setattr("backend.solver.prm_mcts_scheduler.MCTSLookaheadScheduler", CandidateMCTS)
    monkeypatch.setattr(tool_registry._write_tools, "_validate_repair_acceptance", reject_candidate)

    result = await ToolRegistry._try_mcts_single_room_outage_repair(
        _Database(), version_id=44, original_entries=entries, rooms=rooms,
        room_code="ROOM-OUT",
    )

    assert result is None


@pytest.mark.asyncio
async def test_mcts_single_slot_interface_skips_multi_entry_outage(monkeypatch):
    entries, rooms = _room_outage_fixture()
    entries.append({**entries[0], "id": 102, "section_id": 8, "section": "II SYNTH-B"})

    class MustNotSearch:
        def search(self, **kwargs):
            raise AssertionError("MCTS only supports one disrupted entry today")

    monkeypatch.setattr("backend.solver.prm_mcts_scheduler.MCTSLookaheadScheduler", MustNotSearch)
    result = await ToolRegistry._try_mcts_single_room_outage_repair(
        _Database(), version_id=44, original_entries=entries, rooms=rooms,
        room_code="ROOM-OUT",
    )
    assert result is None


@pytest.mark.asyncio
async def test_mcts_room_repair_skips_practical_sessions_until_lab_action_model_exists(monkeypatch):
    entries, rooms = _room_outage_fixture()
    entries[0]["entry_type"] = "P"

    class MustNotSearch:
        def search(self, **kwargs):
            raise AssertionError("MCTS has no lab continuity-aware repair action model")

    monkeypatch.setattr("backend.solver.prm_mcts_scheduler.MCTSLookaheadScheduler", MustNotSearch)
    result = await ToolRegistry._try_mcts_single_room_outage_repair(
        _Database(), version_id=44, original_entries=entries, rooms=rooms,
        room_code="ROOM-OUT",
    )
    assert result is None


@pytest.mark.asyncio
async def test_mcts_room_repair_never_assigns_room_to_library_or_self_directed_class(monkeypatch):
    entries, rooms = _room_outage_fixture()
    entries[0]["entry_type"] = "LIBRARY"
    entries[0]["subject_code"] = "22LB001"

    class MustNotSearch:
        def search(self, **kwargs):
            raise AssertionError("Self-directed class rows remain roomless")

    monkeypatch.setattr("backend.solver.prm_mcts_scheduler.MCTSLookaheadScheduler", MustNotSearch)
    result = await ToolRegistry._try_mcts_single_room_outage_repair(
        _Database(), version_id=44, original_entries=entries, rooms=rooms,
        room_code="ROOM-OUT",
    )
    assert result is None


@pytest.mark.asyncio
async def test_local_repair_dispatch_tries_mcts_after_lns_before_cpsat(monkeypatch):
    entries, rooms = _room_outage_fixture()
    calls = []

    async def resolve_version(db, version_id):
        return version_id

    async def load_timetable(db, version_id=None):
        return {"entries": entries}

    async def load_rooms(db):
        return rooms

    async def load_sections(db):
        return [{"id": 7, "name": "II SYNTH-A", "student_count": 50}]

    async def mcts_candidate(db, **kwargs):
        calls.append(kwargs)
        candidate = [dict(entry) for entry in entries]
        candidate[0].update(room="ROOM-ALT", roomCode="ROOM-ALT")
        return {"status": "FEASIBLE", "entries": candidate,
                "class_coverage_status": "PASS", "accepted": False}

    async def no_conflicts(db, candidate):
        return {"hard_violations": 0, "has_clashes": False}

    async def metrics(*args, **kwargs):
        return {"moved_entries": 1, "displaced_sections": [], "displaced_faculty": [],
                "stability_score": 90, "weighted_change_cost": 1, "risk_level": "low"}

    async def quality(candidate):
        return {"quality_score": 100}

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(tool_registry.TimetableService, "_resolve_version_id", staticmethod(resolve_version))
    monkeypatch.setattr(ToolRegistry, "get_current_timetable", staticmethod(load_timetable))
    monkeypatch.setattr(ToolRegistry, "get_rooms", staticmethod(load_rooms))
    monkeypatch.setattr(ToolRegistry, "get_sections", staticmethod(load_sections))
    monkeypatch.setattr(ToolRegistry, "_try_mcts_single_room_outage_repair", staticmethod(mcts_candidate))
    monkeypatch.setattr(ToolRegistry, "detect_conflicts", staticmethod(no_conflicts))
    monkeypatch.setattr(ToolRegistry, "calculate_disruption_metrics", staticmethod(metrics))
    monkeypatch.setattr(ToolRegistry, "calculate_schedule_quality", staticmethod(quality))
    monkeypatch.setattr(ToolRegistry, "save_schedule_snapshot", staticmethod(noop))
    monkeypatch.setattr(ToolRegistry, "log_action", staticmethod(noop))
    monkeypatch.setattr(
        "app.services.agent_lns_negotiator.AgentNegotiatedLNS.negotiate_lns_neighborhood",
        lambda **kwargs: {"101"},
    )
    monkeypatch.setattr(
        "backend.solver.lns_repair_solver.LearnedLNSRepairSolver.solve_bounded_local_repair",
        lambda **kwargs: {"status": "INFEASIBLE", "entries": []},
    )

    result = await ToolRegistry.run_local_repair(
        db=object(), session_id=9, room_code="ROOM-OUT", affected_sections=["II SYNTH-A"],
        version_id=44,
    )

    assert calls and calls[0]["room_code"] == "ROOM-OUT"
    assert result["acceptance"]["accepted"] is True, result["acceptance"]
    assert result["status"] == "FEASIBLE"
    assert result["entries"][0]["room"] == "ROOM-ALT"
    assert result["accepted"] is False
    assert result["validation_status"] == "NOT_EVALUATED"
    assert result["repair_validation"]["status"] == "NOT_EVALUATED"
    assert result["is_validated"] is False

    # A native validation claim cannot override the authoritative room capacity.
    invalid = dict(entries[0], room="ROOM-TOO-SMALL", roomCode="ROOM-TOO-SMALL")
    monkeypatch.setattr(
        "backend.solver.lns_repair_solver.LearnedLNSRepairSolver.solve_bounded_local_repair",
        lambda **kwargs: {
            "status": "FEASIBLE", "accepted": True, "validation_status": "VALIDATED",
            "is_validated": True, "moved_count": 1, "entries": [invalid],
        },
    )
    denied = await ToolRegistry.run_local_repair(
        db=object(), session_id=9, room_code="ROOM-OUT", affected_sections=["II SYNTH-A"],
        version_id=44,
    )
    assert denied["entries"][0]["room"] == "ROOM-TOO-SMALL"
    assert denied["acceptance"]["accepted"] is False
    assert denied["status"] == "REJECTED"
    assert denied["accepted"] is False
    assert denied["is_validated"] is False
