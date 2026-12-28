from types import SimpleNamespace
import time

import pytest


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_durable_approval_requires_context_and_unanimous_clean_candidate(monkeypatch):
    from unittest.mock import AsyncMock, Mock
    from fastapi import HTTPException
    from app.api.v1 import agent
    from app.services import agent_workflow_store as store, repair_inputs
    from app.services.tool_registry import ToolRegistry
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver

    rows = [dict(id=1, subject_id=8, entry_type="L", subject="Lab theory")]
    snapshot = SimpleNamespace(base_timetable_version_id=9, candidate_entries=rows)
    policy = {"MINORS":{"parameters":{}}, "YEAR4_SL":{"parameters":{"applicable":False}}}
    ctx = dict(approved_policy_snapshot=policy, subject_codes={8:"A"},
               faculty_daily_caps={"Teacher":4}, section_years_by_id={1:2},
               minors_honors_scope_mode="section_enrollment", minors_honors_participating_sections=[])
    inputs = SimpleNamespace(time_slots=[{"id":1}], acceptance_context=ctx,
                             occupied_rows=lambda x:x, check=lambda *_:{"status":"VALIDATED"})
    monkeypatch.setattr(ToolRegistry,"get_current_timetable",AsyncMock(return_value={"entries":rows}))
    monkeypatch.setattr(ToolRegistry,"get_rooms",AsyncMock(return_value=[]))
    monkeypatch.setattr(repair_inputs,"load_repair_inputs",AsyncMock(return_value=inputs))
    monkeypatch.setattr(LearnedLNSRepairSolver,"_expanded_for_audit",lambda rows,**kw:[dict(e) for e in rows])
    monkeypatch.setattr(agent,"_validate_builder_candidate_coverage",AsyncMock())
    vote=Mock(return_value={"unanimous":True})
    monkeypatch.setattr(agent,"_evaluate_multi_agent_entries",vote)
    report=SimpleNamespace(total_hard_violations=0,candidate_coordinate_unevaluated_items=0)
    detect=Mock(return_value=report)
    monkeypatch.setattr(store,"ConflictChecker",lambda **kw:SimpleNamespace(detect=detect))
    await store._validate_approval_candidate(None,snapshot)
    assert detect.call_args.kwargs["context"]["approved_policy_snapshot"] is policy
    assert vote.call_args.kwargs["context"]["time_slots"] == inputs.time_slots
    assert vote.call_args.args[0][0]["subject"] == "A" and rows[0]["subject"] == "Lab theory"
    for case in ("split","hard","calendar","policy"):
        vote.return_value={"unanimous":case!="split"}
        report.total_hard_violations=int(case=="hard")
        inputs.time_slots=[] if case=="calendar" else [{"id":1}]
        ctx["approved_policy_snapshot"]=None if case=="policy" else policy
        with pytest.raises(HTTPException) as error:
            await store._validate_approval_candidate(None,snapshot)
        assert error.value.status_code==409


@pytest.mark.no_db
def test_recovered_stage_requires_complete_ledger_and_global_check():
    from backend.solver.csat_solver import _recovered_stage_coverage
    complete = SimpleNamespace(is_complete=True)
    clean = SimpleNamespace(total_hard_violations=0)
    assert _recovered_stage_coverage(complete, clean, [])
    assert not _recovered_stage_coverage(complete, None, [])
    assert not _recovered_stage_coverage(complete, clean, ["conflict"])
    assert not _recovered_stage_coverage(SimpleNamespace(is_complete=False), clean, [])


@pytest.mark.no_db
def test_period_row_projection_preserves_canonical_sessions():
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as LNS
    from backend.solver.repair_pipeline import RepairInputs
    rows = [dict(id=i, section_id=1, subject_id=2, entry_type="P", span_periods=2)
            for i in (1, 2)]
    inputs = RepairInputs([], {}, {"period_rows": {"1": 2, "2": 2}})
    assert sum(LNS._actual_demand(inputs.occupied_rows(rows)).values()) == 2
    assert sum(LNS._actual_demand(rows[:1]).values()) == 2


@pytest.mark.no_db
def test_repair_manifest_distinguishes_schedule_and_credit_identity():
    from app.services.repair_inputs import component_projection
    from app.services.academic_policy_solver_bridge import credits_manifest_sha256
    req = [SimpleNamespace(section_id=1, subject_id=i, lecture_slots_needed=int(i==1),
                           tutorial_slots_needed=0, lab_slots_needed=2 if i==2 else 0) for i in (1,2)]
    demand, manifest = component_projection(req, {1: ("A", "LIBRARY", "Library"), 2: ("B", "IDP", "IDP")})
    assert demand == {("1","1","LIBRARY"):1, ("1","2","IDP"):2}
    expected = [dict(section_id=1, subject_code="A", component_type="LIBRARY", weekly_periods=1),
                dict(section_id=1, subject_code="B", component_type="P", weekly_periods=2)]
    assert credits_manifest_sha256(manifest) == credits_manifest_sha256(expected)


@pytest.mark.no_db
def test_repair_room_scope_binds_virtual_identity_and_rejects_outage():
    from backend.solver.repair_pipeline import check_repair_scope
    row = dict(id=1, institution_id=3, room="Remote", room_id=7, day="MON", period=1)
    ctx = dict(institution_id=3, academic_year_id=1, virtual_assignments={"1": ("Remote",7)},
               approved_policy_snapshot=SimpleNamespace(institution_id=3,academic_year_id=1,policy_sha256="digest"),
               rooms=[dict(code="Lab", id=8, is_available=False)])
    assert check_repair_scope(ctx,[row],[row]) is None
    physical = dict(row, id=2, room="Lab", room_id=8)
    assert check_repair_scope(ctx,[physical],[physical])["reason"] == "Room unavailable"


@pytest.mark.no_db
def test_blank_morning_reservation_requires_explicit_policy_release():
    from app.services.multi_agent_scheduler import SectionCurriculumAgent

    def veto(params, code="MATH", activity="L"):
        row = dict(section="I MSC(DS)", day="MON", period=1, subject=code, activity_type=activity)
        return any(c.rule_id == "HC-10_SL_EL" and c.severity == "HARD_VETO"
                   for c in SectionCurriculumAgent.audit([row], year4_sl_parameters=params))

    assert veto(None)
    assert veto({"applicable": True})
    assert not veto({"applicable": False})
    assert veto({"applicable": False}, "SL_EL")
    assert veto({"applicable": False}, "X", "SL_EL")

from backend.solver.repair_pipeline import RepairInputs, check_repair_scope
from backend.solver.strategy_selector import resolve_dispatch, wizard_solver_mode
from backend.solver.csat_solver import SolverConfig
from app.services.repair_inputs import load_repair_inputs


def test_relief_registry_includes_eligible_faculty_without_current_assignments():
    from app.api.v1.wizard_solve import _relief_registry
    from app.services.academic_policy_solver_bridge import build_relief_faculty_manifest, relief_manifest_sha256
    registry = _relief_registry({1: "Alex", 2: "Alex"}, {1: "A", 2: "B"}, {1: 0, 2: 2})
    manifest = build_relief_faculty_manifest(registry)
    assert manifest == [
        {"faculty_id": 1, "cadre": "A", "relief_periods": 0},
        {"faculty_id": 2, "cadre": "B", "relief_periods": 2},
    ]
    assert relief_manifest_sha256(manifest) != relief_manifest_sha256(manifest[:1])


def test_self_learning_demand_tracks_only_applicable_approved_slots():
    from app.api.v1.wizard_solve import _year4_self_learning_count
    from fastapi import HTTPException
    params = {"applicable": False}
    snapshot = {"YEAR4_SL": {"parameters": params}}
    assert _year4_self_learning_count(snapshot) is None
    params["applicable"] = True
    with pytest.raises(HTTPException):
        _year4_self_learning_count(snapshot)
    params["allowed_slots"] = [{"day": "MON", "period": 3}]
    assert _year4_self_learning_count(snapshot) == 1


def test_overlap_and_fallback():
    cfg = SolverConfig(use_hierarchical=True, solver_mode=wizard_solver_mode(None, 21, False), use_beam_search=True)
    for locks, rules, expected in [(False, False, "TWO_STAGE"), (True, False, "HIERARCHICAL"), (False, True, "HIERARCHICAL")]:
        route = resolve_dispatch(cfg, locks=locks, custom_rules=rules, dynamic=True, availability=False, blocked=False)
        assert route["selected"] == expected
        assert route["reasons"]
    assert wizard_solver_mode(None, 21, True) == "boolean"


@pytest.mark.asyncio
async def test_foreign_snapshot_never_loads():
    db = SimpleNamespace(info={"institution_id": 4})
    assert await load_repair_inputs(db, 2, [{"institution_id": 5}], [{}], deadline=time.monotonic()+1) is None


def test_scope_and_unavailability():
    row = dict(id=1, institution_id=4, faculty_ids=[9], day="SUN", period=10, room="Z")
    ctx = dict(institution_id=4, academic_year_id=2, rooms=[dict(code="Z")],
               approved_policy_snapshot=SimpleNamespace(institution_id=4, academic_year_id=2, policy_sha256="test"),
               faculty_availability={"9": {"SUN": {"11":"UNAVAILABLE"}}})
    assert check_repair_scope(ctx, [row], [row]) is None
    for change in (dict(institution_id=5), dict(period=11), dict(faculty_ids=[]), dict(room="foreign")):
        assert check_repair_scope(ctx, [row], [{**row, **change}])["status"] == "REJECTED"
    assert check_repair_scope({}, [row], [row])["status"] == "NOT_EVALUATED"
    assert RepairInputs([], {}, {}).check([row], [row])["status"] == "NOT_EVALUATED"


def test_expired_two_stage_cannot_reset_budget():
    from backend.solver.csat_solver import CPSATSolver
    result = CPSATSolver(SolverConfig(solver_mode="two_stage", use_hierarchical=True,
                                      use_beam_search=True, allow_dynamic_calendar=True)).solve(
        sections=[], section_subjects=[], rooms=[], time_slots=[dict(id=1, day="SUN", period=1)],
        deadline_monotonic=time.monotonic()-1,
    )
    assert result["status"] == "TIMEOUT"
    assert not result["is_complete"]
    assert result["solver_diagnostics"]["dispatch"]["actual_executed_solver"] == "TWO_STAGE"


def test_common_gate_preserves_locks_and_demands(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker
    rows = [dict(id=1, institution_id=4, section_id=2, subject_id=3, entry_type="L",
                 subject_code="X", section="S", student_count=20, day="SUN", period=1, room="Z", faculty="T")]
    rooms = [dict(id=i,code=k,capacity=30,room_type="classroom") for i,k in enumerate(("Z","Y"),1)]
    ctx = dict(institution_id=4, academic_year_id=2, rooms=rooms, sections=[dict(id=2,name="S",student_count=20)], locked_entry_ids={"1"},
               approved_policy_snapshot=SimpleNamespace(institution_id=4, academic_year_id=2, policy_sha256="test"),
               deadline_monotonic=time.monotonic()+5)
    inputs = RepairInputs([dict(id=7, day="SUN",period=1)],{("2","3","L"):1},ctx)
    def matrix(*args, **kwargs):
        return {"rules":{"example":{"category":"HARD","status":"PASS"}},"is_valid":True}
    monkeypatch.setattr(ConflictChecker,"generate_constraint_satisfaction_matrix",matrix)
    result = inputs.check(rows, rows)
    assert result["status"] == "VALIDATED", result
    assert inputs.check(rows, [{**rows[0],"room":"Y"}])["status"] == "REJECTED"
    assert inputs.check(rows, [])["status"] == "REJECTED"
    ctx.pop("approved_policy_snapshot")
    assert inputs.check(rows,rows)["status"] == "NOT_EVALUATED"




@pytest.mark.asyncio
async def test_repair_entrypoints_forward_context(monkeypatch):
    from unittest.mock import AsyncMock
    from app.services import repair_inputs, multi_agent_scheduler as multi
    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph, WorkflowState
    from app.services.tool_registry import ToolRegistry
    from app.services.timetable_service import TimetableService
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
    from backend.solver.adaptive_lns_rl import RLAdaptiveLNS
    rows = [dict(id=str(i), section=f"S{i}", subject_code=f"C{i}", institution_id=4,
                 type="L", day="MON",period=1,room="Z",faculty=f"T{i}") for i in (1,2)]
    rooms = [dict(id=1,code="Z",capacity=30,room_type="classroom")]
    inputs = RepairInputs([dict(day="MON",period=1,id=7)],{("S1","C1","L"):1,("S2","C2","L"):1},
                          dict(locked_entry_ids={"2"},deadline_monotonic=time.monotonic()+10,
                               institution_id=4,rooms=rooms,faculty_availability={},section_batches={},
                               approved_policy_snapshot=object()))
    db = SimpleNamespace(info={"institution_id":4})
    for cls,name,val in [(repair_inputs,"load_repair_inputs",inputs),
                         (ToolRegistry,"get_rooms",rooms),(ToolRegistry,"get_current_timetable",{"entries":rows}),
                         (TimetableService,"get_version_timetable",{"entries":rows}),
                         (ConstraintContextService,"refresh_if_needed",None),
                         (TimetableService,"_resolve_version_id",7)]:
        monkeypatch.setattr(cls,name,AsyncMock(return_value=val))
    class Capture(BaseException):
        pass
    captured = []
    def capture(**kw):
        captured.append(kw)
        raise Capture()
    monkeypatch.setattr(LearnedLNSRepairSolver,"solve_bounded_local_repair",staticmethod(capture))
    monkeypatch.setattr(multi.AgentNegotiatedLNS,"negotiate_lns_neighborhood",lambda **kw:{"1"})
    monkeypatch.setattr(multi.AgentNegotiatedLNS,"negotiate_from_critiques",lambda **kw:{"1"})
    with pytest.raises(Capture):
        await ToolRegistry.run_local_repair(db,1,room_code="Z",version_id=7)
    monkeypatch.setattr(multi.VenueBlockAgent,"audit",lambda *a:[multi.AgentCritique(
        "venue","HC-01","HARD_VETO","room",affected_slot=rows[0])])
    with pytest.raises(Capture):
        await multi.MasterArbiterAgent(db).execute_collaborative_synthesis(7,max_negotiation_rounds=1)
    graph = TimetableAgentWorkflowGraph(repair_inputs=inputs)
    state = WorkflowState(current_schedule=rows,disrupted_slot=rows[0],available_rooms=rooms)
    with pytest.raises(Capture):
        graph.step_react_solve(state)
    monkeypatch.setattr(RLAdaptiveLNS,"optimize_schedule",staticmethod(capture))
    with pytest.raises(Capture):
        graph.step_rl_alns_optimize(state)
    assert len(captured)==4
    for kw in captured:
        for name,value in inputs.kwargs().items():
            assert kw[name] is value
        assert "2" not in kw.get("unfrozen_slot_ids",set())


@pytest.mark.asyncio
async def test_builder_uses_tenant_curriculum_and_version_calendar(monkeypatch):
    from unittest.mock import AsyncMock
    from app.services import repair_inputs as loader
    from app.services.constraint_context_service import ConstraintContextService as context
    from app.services.tool_registry import ToolRegistry
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id

    section = SimpleNamespace(id=8,name="S",year_level=3,strength=24)
    requirement = SimpleNamespace(section_id=8,subject_id=12,lecture_slots_needed=3,
                                  tutorial_slots_needed=1,lab_slots_needed=0)
    def records(rows):
        return SimpleNamespace(scalars=lambda:SimpleNamespace(all=lambda: rows))
    db = SimpleNamespace(info={"institution_id":4},execute=AsyncMock(side_effect=[
        SimpleNamespace(scalar_one_or_none=lambda:6),records([section]),records([requirement])]))
    slot = SimpleNamespace(id=9,day="SUN",period=9,shift_code="PM",start_time="16:00",
                           end_time="17:00",is_blocked=False)
    from datetime import date
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    policy = ApprovedAcademicPolicySnapshot(
        institution_id=4, academic_year_id=6, as_of=date.today(), policies={}, policy_sha256="unit",
    )
    monkeypatch.setattr(loader,"resolve_all_version_calendar_slots",AsyncMock(return_value=[slot]))
    monkeypatch.setattr(loader,"compile_approved_policy_snapshot",AsyncMock(return_value=policy))
    monkeypatch.setattr(context,"refresh_if_needed",AsyncMock())
    monkeypatch.setattr(context,"get_slot_locks",lambda:[dict(day="SUN",period=9,target_year_level=3)])
    monkeypatch.setattr(ToolRegistry,"get_faculty",AsyncMock(return_value=[dict(id=11,availability={})]))
    entries=[dict(id=1,institution_id=4,section_id=8,day="SUN",period=9)]
    token=set_current_institution_id(4)
    try:
        result=await loader.load_repair_inputs(db,17,entries,[dict(code="Y")],deadline=time.monotonic()+5)
        assert result.required_demand=={("8","12","L"):3,("8","12","T"):1}
        assert result.time_slots[0]["shift_id"]=="PM"
        assert result.acceptance_context["locked_entry_ids"]=={"1"}
        assert result.acceptance_context["approved_policy_snapshot"] is policy
        assert result.acceptance_context["faculty_availability"]=={"11":{}}
        loader.resolve_all_version_calendar_slots.assert_awaited_once_with(db,institution_id=4,version_id=17)
    finally:
        reset_current_institution_id(token)
