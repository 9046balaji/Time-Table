"""Small calendar, resource and outage controls, independent of persisted tenant records."""
import asyncio
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from contextlib import ExitStack
import time

import pytest
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.lns_repair_solver import LearnedLNSRepairSolver


def test_rank_outage_at_cap():
    rows = [dict(id=str(i), day="SUN", room="A", faculty_ids=[i]) for i in range(405)]
    rows[-1]["faculty_ids"] = [0]
    ctx = {"rooms": [dict(code="A", room_type="classroom")]}
    graph = {r["id"] for r in rows}
    def select(items):
        return LearnedLNSRepairSolver._rank_outage(items, {"0", "403"}, {"0"}, graph, ctx)
    chosen = select(rows)
    assert len(chosen) == 400 and {"0", "403", "404"} <= chosen
    assert chosen == select(rows[::-1])


def test_hybrid_sunday_ten_periods():
    from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
    data = workload(False)
    data["sections"] = data["sections"][:1]
    data["section_subjects"] = data["section_subjects"][:1]
    data["time_slots"] = [dict(id=f"{d}_{p}", day=d, period=p,
                               is_blocked=(d, p) != ("SUN", 10))
                          for d in "SUN MON TUE WED THU".split() for p in range(1, 11)]
    result = HybridCPSATSolver(timeout_seconds=3).solve(**data)
    assert [(e["day"], e["period"]) for e in result["entries"]] == [("SUN", 10)]


def test_interval_lab_overlap_extended():
    data = workload(True)
    data["time_slots"] = data["time_slots"][2:6]
    data["section_subjects"][0].update(subject_type="P", activity_type="P",
                                      total_slots_needed=2, continuous_slots=2)
    data["section_subjects"][1]["faculty_name"] = "Lecturer 1"
    data["rooms"][0]["room_type"] = "computer_lab"
    rows = CPSATSolver(config("interval_v2")).solve(**data)["entries"]
    assert sorted(e["period"] for e in rows) == [3, 4, 6]
    checker = ConflictChecker(time_slots=data["time_slots"], allow_dynamic_calendar=True)
    assert checker.detect(rows, check_extended_rules=True, context=data).total_hard_violations == 0


def test_benders_rejects_unrepresentable_sessions():
    from backend.solver.benders_decomposer import LBBDTimetableSolver
    for dual in (True, False):
        data = workload(dual)
        if not dual:
            data["section_subjects"][0].update(subject_type="P",continuous_slots=3,total_slots_needed=3)
        answer = LBBDTimetableSolver().solve(**data)
        assert answer["status"] == "REJECTED"
        assert not answer["entries"] and not answer["class_coverage_accepted"]


def test_benders_pinned_assignment():
    from backend.solver.benders_decomposer import LBBDTimetableSolver
    data = workload(False)
    data["sections"] = data["sections"][:1]
    data["section_subjects"] = data["section_subjects"][:1]
    data["time_slots"] = data["time_slots"][:2]
    pin = dict(section_id=1, subject_id=41, slot_id="MON_2", room="STUDIO2")
    solver = LBBDTimetableSolver()
    def solve():
        return solver.solve(**data, locked_entries=[pin])
    assert [{k: e[k] for k in pin} for e in solve()["schedule"]] == [pin]
    data["rooms"][1]["is_available"] = False
    assert solve()["status"] not in ("OPTIMAL", "FEASIBLE")


def clock(m):
    return f"{m//60:02}:{m%60:02}"


def workload(dual):
    slots = []
    for day in "MON TUE WED THU FRI SAT".split()[:5 if dual else 6]:
        start = 480
        for p in range(1,9):
            if dual and p == 5:
                start = 630
            width = (45 if p <= 4 else 60) if dual else 50
            shift = ("MORNING" if p <= 4 else "EVENING") if dual else "REGULAR"
            slots.append(dict(id=f"{day}_{p}",day=day,period=p,shift_id=shift,
                              start_time=clock(start),end_time=clock(start+width),is_blocked=False))
            start += width + (0 if dual else {2:10,4:50}.get(p,0))
    sections = [dict(id=i,section_record_id=i,name=f"Group {i}",year_level=2,
                     student_count=20,strength=20,shift_id=slots[4*(i-1)]["shift_id"]) for i in (1,2)]
    for section in sections:
        section["shift_code"] = section["shift_id"]
    subjects = [dict(section_id=i,section_record_id=i,subject_id=40+i,subject_code=f"MOD{i}",
                     subject_name=f"Logic {i}",subject_type="L",activity_type="L",continuous_slots=1,
                     total_slots_needed=1,faculty_name=f"Lecturer {i}",co_faculty=[]) for i in (1,2)]
    rooms = [dict(id=i,code=("HALL" if dual else "STUDIO")+str(i),room_type="classroom",
                  capacity=25+i if dual else 45+i,is_available=True) for i in (1,2,3)]
    return dict(sections=sections,section_subjects=subjects,rooms=rooms,time_slots=slots)


def config(mode):
    return SolverConfig(algorithm="CP-SAT",solver_mode=mode,use_hierarchical=False,
                        allow_dynamic_calendar=True,inject_institutional_slots=False,
                        timeout_seconds=5,num_search_workers=1,random_seed=42,auto_warm_start=False)


def interval(lab, conflict):
    data = workload(not lab)
    slots = data["time_slots"]
    if lab:
        data["time_slots"] = slots[3:5] if conflict else slots[:2]
        data["sections"] = data["sections"][:1]
        data["section_subjects"] = data["section_subjects"][:1]
        data["section_subjects"][0].update(subject_type="P",activity_type="P",total_slots_needed=2,continuous_slots=2)
        data["rooms"][0]["room_type"] = "computer_lab"
    else:
        data["time_slots"] = [slots[3],slots[4 if conflict else 5]]
    data["rooms"] = data["rooms"][:1]
    raw = CPSATSolver(config("interval_v2")).solve(**data)
    return raw["status"],len(raw.get("entries") or [])


@pytest.mark.parametrize("lab",[True,False])
def test_interval_controls(lab):
    assert interval(lab,False)[1] == 2
    assert interval(lab,True)[1] < 2


async def pipeline(dual):
    from app.services import repair_inputs as loader
    from app.services.constraint_context_service import ConstraintContextService as context
    from app.services.tool_registry import ToolRegistry
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    tenant = 31 + int(dual)
    data = workload(dual)
    slots,rooms = data["time_slots"],data["rooms"]
    result = CPSATSolver.solve_hierarchically(config=config("two_stage"),**data)
    entries = result.get("entries") or []
    assert len(entries)==2, result["status"]
    for i,e in enumerate(entries,1):
        sid = int(e["section_id"])
        e.update(id=i,institution_id=tenant,academic_year_id=6,faculty_ids=[sid],entry_type="L",
                 room_id=next(r["id"] for r in rooms if r["code"]==e["room"]))
        assert e["subject_id"]==40+sid
        assert next(s for s in slots if (s["day"],s["period"])==(e["day"],e["period"]))["shift_id"]==data["sections"][sid-1]["shift_id"]
    def records(rows):
        return NS(scalars=lambda:NS(all=lambda:rows))
    db = NS(info={"institution_id":tenant},execute=AsyncMock(side_effect=[
        NS(scalar_one_or_none=lambda:6),records([NS(**s) for s in data["sections"]]),
        records([NS(section_id=i,subject_id=40+i,lecture_slots_needed=1,tutorial_slots_needed=0,
                    lab_slots_needed=0) for i in (1,2)])]))
    topics = "MINORS YEAR3_SL YEAR4_SL COUNSELLING LIBRARY TAS LAB_SPAN SAT_P8 GPU_ROOMS RELIEF CREDITS WEEKLY_QUOTAS BELL_TIMES"
    policies = {topic:dict(parameters=dict(applicable=False,
                not_applicable_reason="Lecture-only fixture with explicit period demand and calendar"))
                for topic in topics.split()}
    policies["WEEKLY_QUOTAS"] = dict(parameters=dict(periods_by_section={"1":1,"2":1}))
    policies["BELL_TIMES"] = dict(parameters=dict(periods=slots))
    policy = ApprovedAcademicPolicySnapshot(institution_id=tenant,academic_year_id=6,
                                            as_of=date.today(),policies=policies,policy_sha256="synthetic")
    token = set_current_institution_id(tenant)
    outage = entries[0]["room"]
    try:
        with ExitStack() as stack:
            for obj,name,value in [
                (loader,"resolve_all_version_calendar_slots",AsyncMock(return_value=[
                    NS(**dict(s,id=i,shift_code=s["shift_id"])) for i,s in enumerate(slots,1)])),
                (loader,"compile_approved_policy_snapshot",AsyncMock(return_value=policy)),
                (context,"refresh_if_needed",AsyncMock()),(context,"get_slot_locks",lambda:[]),
                (ToolRegistry,"get_faculty",AsyncMock(return_value=[dict(id=i,availability={}) for i in (1,2)]))]:
                stack.enter_context(patch.object(obj,name,value))
            inp = await loader.load_repair_inputs(db,17,entries,rooms,deadline=time.monotonic()+10,
                                                  unavailable_rooms=[outage])
        # Resolve generated coordinates against the immutable version calendar.
        for e in entries:
            e["time_slot_id"], = [s["id"] for s in inp.time_slots if
                (s["day"],s["period"],s["shift_id"])==(e["day"],e["period"],e["shift_code"])]
        checker = ConflictChecker(time_slots=inp.time_slots,allow_dynamic_calendar=True)
        assert checker.detect(entries,check_extended_rules=True,context=inp.acceptance_context).total_hard_violations==0
        proposal = inp.propose(entries,{str(e["id"]) for e in entries if e["room"]==outage},
                               [r for r in rooms if r["code"]!=outage],max_search_seconds=4)
        assert proposal["accepted"], proposal.get("acceptance_reason")
        rows = proposal["entries"]
        assert inp.check(entries,rows)["status"]=="VALIDATED"
        assert LearnedLNSRepairSolver._actual_demand(rows,max_practical_periods=2)==inp.required_demand
        assert len(rows)==sum(inp.required_demand.values())==2 and all(e["room"]!=outage for e in rows)
        assert checker.detect(rows,check_extended_rules=True,context=inp.acceptance_context).total_hard_violations==0
        return inp, entries, rooms, checker, outage
    finally:
        reset_current_institution_id(token)


@pytest.mark.parametrize("dual",[False,True])
def test_institution(dual):
    asyncio.run(pipeline(dual))


def test_adaptive_outage_without_pairwise_clash():
    from backend.solver.adaptive_lns_rl import RLAdaptiveLNS
    inp, entries, rooms, checker, outage = asyncio.run(pipeline(False))
    for locked in (False, True):
        if locked:
            inp.acceptance_context["locked_entry_ids"] = {str(entries[0]["id"])}
        answer = RLAdaptiveLNS(checker=checker, seed=42).optimize_schedule(
            entries, rooms, max_iterations=2, **inp.kwargs())
        assert answer["accepted"] is (not locked)
        if locked:
            assert answer["repaired_schedule"] == entries
        else:
            assert all(e["room"] != outage for e in answer["repaired_schedule"])
            assert inp.check(entries,answer["repaired_schedule"])["status"] == "VALIDATED"


def test_beam_preserves_scarce_window_before_flexible_competitor():
    from backend.solver.beam_search import _tight_stages
    groups = [[dict(id=i)] for i in (1,2)]
    demand = [dict(section_id=i,subject_type="MINORS",total_slots_needed=i*2) for i in (1,2)]
    demand.append(dict(section_id=2,subject_type="P",total_slots_needed=2))
    def missing(order):
        free = set(range(4))
        lost = []
        for group in order:
            if group[0]["id"]==1:
                # A flexible reservation can use a different resource.
                if len(free)==4:
                    free.clear()
            else:
                lost.append((4-len(free), 2 if not free else 0))
        return lost
    assert missing(groups)==[(4,2)]
    assert missing(_tight_stages(groups,demand,object))==[(0,0)]
