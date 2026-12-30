"""Cross-implementation parity and evidence boundaries for component reuse."""
from itertools import permutations

import pytest

from app.services.mus_synthesizer import MUSSynthesizer
from backend.solver import campus_spatial_matrix as spatial
from backend.solver.dsu_cohorts import cohort_root, link_to_primary
from backend.solver.quickxplain import CoreNotVerified, QuickXplain


def test_directed_cohorts_preserve_typed_ids_and_primary():
    nodes = [(1, "a"), ("1", "a"), (1, "A"), (2, "b")]
    parents = {k: k for k in nodes}
    link_to_primary(parents, nodes[1], nodes[0])
    link_to_primary(parents, nodes[2], nodes[1])
    link_to_primary(parents, nodes[0], nodes[2])
    assert [cohort_root(parents, x) for x in nodes] == [nodes[2]] * 3 + [nodes[3]]
    with pytest.raises(KeyError):
        cohort_root(parents, (3, "missing"))


@pytest.mark.parametrize("accelerated", [True, False])
def test_transit_parity_across_updates_and_fallback(monkeypatch, accelerated):
    if not accelerated:
        monkeypatch.setattr(spatial, "HAS_NUMPY", False)
    source = spatial.CampusSpatialMatrix(enable_legacy_room_aliases=False)
    source._use_tenant_transit = True
    source._transit_cost = {("WEST", "EAST"): 27, ("EAST", "WEST"): 41}
    source.register_room("a", "West", floor=1)
    source.register_room("b", "East", floor=3)
    source.register_room("c", "East", floor=4)
    dense = spatial.NumPyCampusSpatialMatrix(["A", "B"], source=source)
    assert dense.get_cost(" a ", "B") == 27
    assert dense.get_cost("B", "a") == 41
    assert dense.get_cost("C", "A") == 41
    assert dense.get_cost("unknown", "A") == 0
    source.register_room("B", "West", floor=3)
    assert dense.get_cost("A", "B") == 20
    source.register_room("B", "West", floor=2)
    assert dense.get_cost("A", "B") == 0
    source.register_room("B", "East", floor=2)
    source._transit_cost[("WEST", "EAST")] = 90000
    source.invalidate_cache()
    assert dense.get_cost("A", "B") == 90000


def test_conflict_labels_and_incomplete_coordinates():
    explain = MUSSynthesizer.synthesize_conflict_explanation
    capacity = explain(dict(type="ROOM_CAPACITY", coordinate=["SUN", 9], section="Alpha"))
    assert capacity.conflict_type == "CAPACITY_BREACH"
    assert "0 students" not in capacity.human_explanation
    for rule in ["ROOM_TYPE", "FACULTY_CONSECUTIVE_LIMIT", "HC-09", "HC-10"]:
        assert explain(dict(type=rule, coordinate=[])).violated_rule == rule
    clash = explain(dict(type="ROOM", section="Alpha", other_section="Beta", coordinate=["SUN"]))
    assert clash.conflicting_entity == "Alpha vs Beta"


def test_minimality_across_all_permutations_and_budget(monkeypatch):
    q = QuickXplain()
    calls = []

    def consistent(items):
        calls.append(1)
        ids = {e["id"] for e in items}
        return not ({1, 2} <= ids or {2, 3, 4} <= ids)

    monkeypatch.setattr(q, "is_consistent", consistent)
    entries = [{"id": n} for n in range(1, 5)]
    for order in permutations(entries):
        core = q.find_minimal_unsatisfiable_subset([], list(order))
        assert not consistent(core)
        assert all(consistent(core[:i] + core[i+1:]) for i in range(len(core)))
    assert q.find_minimal_unsatisfiable_subset(entries[:1], entries[1:2]) == entries[1:2]
    calls.clear()
    with pytest.raises(CoreNotVerified, match="budget"):
        q.find_minimal_unsatisfiable_subset([], entries, max_checks=2)
    assert len(calls) == 2


def test_false_core_is_rejected(monkeypatch):
    q = QuickXplain()
    monkeypatch.setattr(q, "is_consistent", lambda entries: len(entries) < 2)
    monkeypatch.setattr(q, "_qx", lambda b, c, consistent: c)
    with pytest.raises(CoreNotVerified, match="single-deletion"):
        q.find_minimal_unsatisfiable_subset([], [{"id": i} for i in range(3)])


@pytest.mark.asyncio
async def test_consensus_preview_cannot_advance_stored_candidate(async_db_session):
    from app.models.agent import AgentSession, AgentDecision
    from app.services.multi_agent_consensus import MultiAgentConsensusEngine
    from sqlalchemy import select

    db = async_db_session
    stored = {"candidate_entries": [{"day": "SUN", "period": 2}]}
    session = AgentSession(goal="Preview isolation", current_step="repair", status="blocked", context=stored)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    result = await MultiAgentConsensusEngine.evaluate_consensus(
        db, session.id, [dict(day="MON", period=1, section="A", subject="Test", room="A")]
    )
    assert result["candidate_source"] == "preview"
    assert result["consensus_passed"] and not result["publication_authorized"]
    await db.refresh(session)
    assert session.context == stored and session.current_step == "repair" and session.status == "blocked"
    decision = (await db.execute(select(AgentDecision).where(AgentDecision.session_id == session.id))).scalar_one()
    assert decision.selected_option == "PREVIEW_PASSED"


def test_validator_vetoes_empty_and_unevaluated_inputs():
    from app.services.multi_agent_scheduler import ValidatorAgent

    for rows in ([], [{"section": "Example", "period": 1}]):
        assert ValidatorAgent.cast_vote(rows).vote == "REJECT"
        assert ValidatorAgent.audit(rows)[0].severity == "HARD_VETO"


def test_hint_source_remains_local_across_interleaved_solves(monkeypatch):
    from contextvars import Context
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator as integrator

    monkeypatch.delenv("GNN_REMOTE_CHECKPOINT_PATH", raising=False)
    monkeypatch.setenv("GNN_REMOTE_WARM_START_ENABLED", "false")
    first, second = Context(), Context()
    assert first.run(integrator.generate_warm_start_hints,
                     [{"id": "S1", "name": "Example"}],
                     [{"section_id": "S1", "subject_id": "MINOR1",
                       "subject_code": "MINOR1", "subject_type": "M_H"}],
                     [{"id": "R1", "code": "A", "room_type": "classroom"}],
                     [{"id": "WED7", "day": "WED", "period": 7}])
    assert second.run(integrator.generate_warm_start_hints, [], [], [], []) == []
    assert second.run(lambda: integrator.last_hint_source) == "none"
    assert first.run(lambda: integrator.last_hint_source) == "heuristic_rotation"


@pytest.mark.parametrize("direction", [1, -1])
def test_ordered_interval_updates_preserve_all_overlaps(direction):
    from backend.solver.interval_tree import IntervalTree

    tree = IntervalTree()
    for n in range(1500):
        tree.insert(direction * n + 2, direction * n, n)
    assert tree.size == 1500
    assert [item[2] for item in tree.find_all_overlaps(-1500, 1501)] == list(range(1500))
    for start in (-1400, -3, 0, 3, 1450):
        expected = [n for n in range(1500) if direction*n <= start <= direction*n+2]
        assert [x[2] for x in tree.find_all_overlaps(start, start)] == expected
        assert tree.has_overlap(start, start) == bool(expected)


@pytest.mark.parametrize("change", ["missing", "duplicate", "renamed", "faculty", "shift", "duration"])
def test_repair_lock_requires_unique_unchanged_assignment(change):
    from backend.solver.repair_pipeline import RepairAcceptanceGate

    original = [dict(id=i, day="MON", period=i, section="A", faculty="F") for i in (1, 2)]
    candidate = [dict(row) for row in original]
    if change == "duplicate":
        candidate[1]["id"] = 1
    elif change == "missing":
        candidate[0].pop("id")
    else:
        candidate[0].update({"renamed": {"id": 3}, "faculty": {"faculty": "G"},
                             "shift": {"shift_code": "B"}, "duration": {"span_periods": 2}}[change])
    result = RepairAcceptanceGate.evaluate(original_entries=original, candidate_entries=candidate,
                                           locked_entry_ids={"1"})
    assert not result.accepted and result.locked_violations == 1


def test_repair_preserves_baseline_during_callback_and_allows_reordering():
    from copy import deepcopy
    from backend.solver.repair_pipeline import UnifiedRepairPipeline

    rows = [dict(id=i, section_id=i, subject_id=i, day="MON", period=i,
                 room="R", faculty=["F"]) for i in (1, 2)]
    saved = deepcopy(rows)
    locks = {"1"}

    def mutate():
        rows[0]["faculty"].append("G")
        locks.clear()
        return rows

    result = UnifiedRepairPipeline.run(original_entries=rows, locked_entry_ids=locks,
                                        levels=[("mutation", mutate), ("order", lambda: saved[::-1])],
                                        validation_kwargs={
                                            "sections": [dict(id=i, strength=10) for i in (1, 2)],
                                            "rooms": [dict(code="R", capacity=20)],
                                        })
    assert result["attempts"][0]["locked_violations"] == 1
    assert result["accepted_level"] == "order"


def test_whole_day_absence_is_rechecked_across_repair_levels():
    from backend.solver.repair_pipeline import UnifiedRepairPipeline

    row = dict(id=1, section_id=1, subject_id=1, day="SUN", period=2,
               faculty_ids=[17, 23], faculty_names=["One", "Two"], room="A")
    result = UnifiedRepairPipeline.run(
        original_entries=[row],
        levels=[("room_only", lambda: [dict(row, room="B")]),
                ("same_day", lambda: [dict(row, period=3)]),
                ("next_day", lambda: [dict(row, day="MON")])],
        validation_kwargs=dict(sections=[dict(id=1, strength=10)],
                               rooms=[dict(code=c, capacity=20) for c in "AB"],
                               unavailable_faculty_days=iter([("23", "Sunday")]))
    )
    assert result["accepted_level"] == "next_day"
    assert all("FACULTY_UNAVAILABLE" in a["reason"] for a in result["attempts"][:2])


def test_list_faculty_conflicts_include_one_shared_teacher():
    from backend.solver.independent_reference_validator import validate_schedule_independently
    rows = [dict(section_id=i, subject_id=i, day="MON", period=1, faculty=[str(i), "shared"])
            for i in (1, 2)]
    assert "FACULTY_OVERLAP" in validate_schedule_independently(rows).violations


@pytest.mark.asyncio
async def test_workflow_screen_is_never_equivalent_to_approval():
    from app.services.enhanced_agent_service import AgentWorkflowState, EnhancedAgentService as service
    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph, WorkflowState, WorkflowPhase

    state = AgentWorkflowState(session_id="case", user_intent="review")
    assert (await service._repair_node(state))["consensus_status"] == "NOT_EVALUATED"
    assert not (await service._audit_node(state))["audit_results"]["passed"]
    state.repair_candidate = [dict(day="MON", period=1, room="A", section="Alpha")]
    state.audit_results = (await service._audit_node(state))["audit_results"]
    assert state.audit_results["passed"] and state.audit_results["audited_by"] == ["ValidatorAgent"]
    assert await service._consensus_node(state) == {
        "consensus_status": "REVIEW_REQUIRED", "publication_authorized": False,
    }
    state.repair_candidate.append(dict(day="MON", period=1, room="A", section="Beta", subject="Other"))
    assert not (await service._audit_node(state))["audit_results"]["passed"]
    assert (await service._repair_node(state))["consensus_status"] == "REPAIR_REQUIRED"
    for rows in ([], [{"period": 1, "section": "A"}]):
        result = TimetableAgentWorkflowGraph().step_final_validation(WorkflowState(repaired_schedule=rows))
        assert result.phase == WorkflowPhase.FAILED
        assert result.persistence_status == "NOT_ATTEMPTED"
        assert result.completion_status == "NOT_EVALUATED"


def test_cache_isolates_nested_values_and_expires(monkeypatch):
    from backend.solver import redis_beam_cache as module
    from types import SimpleNamespace

    monkeypatch.setenv("DISABLE_REDIS_BEAM_CACHE", "1")
    clock = [1.0]
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    cache = module.RedisBeamCache(ttl_seconds=30)
    value = {"entries": [{"faculty": ["A"]}]}
    cache.set_stage_result("test", value)
    value["entries"][0]["faculty"].append("B")
    cache.get_stage_result("test")["entries"][0]["faculty"].append("C")
    assert cache.get_stage_result("test")["entries"] == [{"faculty": ["A"]}]
    clock[0] += 30
    assert cache.get_stage_result("test") is None


@pytest.mark.asyncio
async def test_unobserved_rooms_never_become_reclamation_candidates(monkeypatch):
    from app.services.campus_digital_twin_service import CampusDigitalTwinService as twin, CampusNode
    from app.services.tool_registry import ToolRegistry
    from unittest.mock import AsyncMock

    monkeypatch.setattr(twin, "CAMPUS_NODES", {
        code: CampusNode(room_code=code, block="X", floor=1, capacity=30) for code in "ABCDE"
    })
    monkeypatch.setattr(ToolRegistry, "log_action", AsyncMock())
    readings, _ = twin.ingest_telemetry({"A": [], "B": [float("nan")], "C": [-1]}, {})
    assert readings == {}
    result = await ToolRegistry.forecast_campus_digital_twin(
        None, 1, {"B": 0, "C": 0, "D": 0, "E": 1}, {"A": 25, "B": 20, "C": 0, "E": 0})
    assert result["unobserved_count"] == 1
    assert result["reclaimable_rooms"] == ["C"]
    assert result["advisory_only"] and "B" in result["review_rooms"]


def test_optional_telemetry_off_and_redacted(monkeypatch):
    from app.observability import otel
    monkeypatch.setenv("OTEL_ENABLED", "false")
    assert not otel.configure_opentelemetry()["configured"]
    assert "sample-value" not in str(otel.sanitize_attributes({"http.url": "https://example.invalid/?token=sample-value"}))


def test_absence_index_keeps_numeric_cofaculty_ids_separate_from_room_codes():
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as solver
    keys = solver._faculty_keys({"faculty_ids": [7, 8], "faculty_names": ["Lee", "Pat"]})
    blocked = solver._absence_index({"unavailable_faculty_days": [(8, "Sunday"), ("Lee", "TUE")]})
    assert ("SUN", "id:8") in blocked and "id:8" in keys
    assert ("TUE", "LEE") in blocked and "LEE" in keys
    assert "id:8" not in solver._faculty_keys({"room": "8"})
    for invalid in [[("X", "SundayBad")], [(None, "MON")], ["AX"]]:
        with pytest.raises(ValueError):
            solver._absence_index({"unavailable_faculty_days": invalid})


@pytest.mark.asyncio
async def test_branch_scope_owner_and_snapshot(async_db_session, monkeypatch):
    from app.services.ephemeral_branch_engine import EphemeralBranchEngine as engine
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    monkeypatch.setenv("EPHEMERAL_BRANCH_DISABLE_REDIS", "true")
    monkeypatch.setenv("TIMETABLE_HMAC_SALT", "test-only-no-persistence")
    db = async_db_session
    created = await engine.create_ephemeral_branch(db=db, master_version_id=1, branch_name="scope", owner_user_id="owner")
    bid = created["branch_id"]
    engine._branches[bid]["entries"] = [dict(id=1, section="A", day="MON", period=1, room="A")]
    engine.get_branch(bid)["entries"][0]["room"] = "Changed"
    assert engine.get_branch(bid)["entries"][0]["room"] == "A"
    for actor in (None, "foreign"):
        with pytest.raises(PermissionError):
            engine.mutate_branch_entry(bid, 1, {"room": "B"}, actor_user_id=actor)
        with pytest.raises(PermissionError):
            await engine.commit_branch_to_master(db, bid, actor_user_id=actor)
    token = set_current_institution_id(2)
    try:
        assert engine.get_branch(bid, institution_id=1) is None
        with pytest.raises(ValueError):
            engine.mutate_branch_entry(bid, 1, {"room": "B"}, institution_id=1, actor_user_id="owner")
        with pytest.raises(ValueError):
            await engine.commit_branch_to_master(db, bid, actor_user_id="owner")
    finally:
        reset_current_institution_id(token)
    engine.mutate_branch_entry(bid, 1, {"room": "B"}, actor_user_id="owner")
    assert engine.get_branch(bid)["entries"][0]["room"] == "B"


@pytest.mark.asyncio
async def test_parity_rejects_shift_and_missing_assignments_before_commit():
    from types import SimpleNamespace as NS
    from app.services.persistence_parity import verify_persistence_parity, PersistenceParityError

    row = NS(id=1, section_id=3, section=NS(name="S"), subject_id=4, raw_subject_text="TEST",
             room=NS(code="R"), room_id=5, faculty_ids=[6], faculty_assignments=[],
             time_slot=NS(day="SUN", period=9, shift_code="AM"))
    class DB:
        async def execute(self, statement):
            return NS(scalar_one_or_none=lambda: NS(id=1), scalars=lambda: NS(all=lambda: [row]))
    candidate = dict(section_id=3, section_record_id=3, subject_code="TEST", room_code="R", room_id=5,
                     day="SUN", period=9, shift_code="AM", faculty_record_ids=[6])
    args = dict(db_session=DB(), institution_id=7, db_version_id=1, all_candidate_slots=[candidate])
    assert (await verify_persistence_parity(**args))["parity_passed"]
    for obj, field, value, error in [(row.time_slot,"shift_code","PM","SHIFT_MISMATCH"),
                                      (row,"room_id",None,"ROOM_ID_MISMATCH"),
                                      (row,"faculty_ids",[], "FACULTY")]:
        old = getattr(obj, field)
        setattr(obj, field, value)
        with pytest.raises(PersistenceParityError) as exc:
            await verify_persistence_parity(**args)
        assert error in str(exc.value.report["mismatches_sample"])
        setattr(obj, field, old)
    with pytest.raises(ValueError):
        await verify_persistence_parity(**{**args, "institution_id": True})
