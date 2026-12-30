import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar

from backend.solver.csat_solver import CPSATSolver, _recovery_groups


def test_lab_bound_counts_only_contiguous_windows_and_matching_rooms():
    from backend.solver.repair_resources import lab_block_deficit
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as LNS
    for duration, day in [(2, "SUN"), (3, "WED")]:
        slots = {(day,p):dict(start_time=p,end_time=p+1) for p in range(1,2*duration+1)}
        rows = [dict(id=f"{i}-{p}",section_id=i,subject_id=1,day=day,period=p,
                     entry_type="P",span_periods=1) for i in range(1,4) for p in range(1,duration+1)]
        rooms = [dict(code="A",room_type="computer_lab"),dict(code="B",room_type="classroom"),
                 dict(code="C",room_type="computer_lab")]
        ctx = dict(period_rows={r["id"]:1 for r in rows},unavailable_rooms=["C"])
        def check():
            return lab_block_deficit(rows,rooms,slots,ctx,LNS.PRACTICAL_TYPES,LNS._faculty_keys)
        proof = check()
        assert (proof["required_blocks"],proof["maximum_blocks"],proof["deficit"]) == (3,2,1)
        ctx["unavailable_rooms"] = []
        assert check() is None
        ctx["period_rows"] = {}
        assert check() is None


def test_oversize_room_graph_escalates_without_unlocking(monkeypatch):
    from types import SimpleNamespace
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as LNS
    rows = [dict(id=i, day="MON", period=1+i%2, room="out" if i<2 else "other",
                 entry_type="L") for i in range(430)]
    ctx = dict(locked_entry_ids={"20"}, unavailable_rooms=["out"],
               approved_policy_snapshot=SimpleNamespace(policy_sha256="verified"),
               rooms=[dict(code=k, room_type="classroom") for k in ("out","other")])
    calls = []
    def search(entries, ids, rooms, **kw):
        calls.append(ids)
        return {"status":"INFEASIBLE"}
    monkeypatch.setattr(LNS,"_solve_neighborhood",staticmethod(search))
    LNS.solve_bounded_local_repair(rows,{"0","1"},[],time_slots=[{}],required_demand={"x":1},
                                   acceptance_context=ctx)
    assert len(calls)==2 and calls[0] < calls[1] and len(calls[1])<=400
    assert "20" not in calls[1]


def test_outage_compact_then_full_under_one_cap(monkeypatch):
    from types import SimpleNamespace
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver as LNS
    rows = [dict(id=i, day="MON", period=1, room=str(min(i, 2)), entry_type="L")
            for i in range(405)]
    ctx = dict(locked_entry_ids={"3"}, unavailable_rooms=["0", "1"],
               approved_policy_snapshot=SimpleNamespace(policy_sha256="verified"),
               rooms=[dict(code=str(i), room_type="classroom") for i in range(3)])
    attempts = []
    def search(entries, ids, rooms, **kw):
        attempts.append((ids, kw["room_only_neighbors"]))
        return {"status": "INFEASIBLE"}
    monkeypatch.setattr(LNS, "_solve_neighborhood", staticmethod(search))
    LNS.solve_bounded_local_repair(rows, {"0","1"}, [], time_slots=[{}],
                                   required_demand={"x":1}, acceptance_context=ctx)
    assert len(attempts) == 3
    assert attempts[1][1] == attempts[2][0] - {"0","1"}
    assert attempts[2][1] is None and "3" not in attempts[2][0]


def test_only_curriculum_bound_exemption_skips_qualification():
    from backend.solver.automated_faculty_allocator import AutomatedFacultyAllocator
    solver = AutomatedFacultyAllocator(2)
    req = dict(subject_id=7, subject_type="L", subject_code="PROJECT-X", weekly_hours=1)
    pool = [dict(name="Instructor", max_hours=3, qualified_subjects=[])]
    def run(ids):
        return solver.allocate([dict(id=1)], [req], pool, exempt_subject_ids=frozenset(ids))
    assert run([8])["status"] == "INFEASIBLE"
    result = run([7])
    assert result["status"] in ("FEASIBLE", "OPTIMAL")
    assert not result["section_subjects"][0]["faculty_name"]


def test_practical_requires_lab_even_if_generic_compatibility_allows_project_room(monkeypatch):
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver, ConstraintRules
    monkeypatch.setattr(ConstraintRules, "is_room_compatible", staticmethod(lambda *args: True))
    eligible = LearnedLNSRepairSolver._compatible_venue
    assert not eligible("P", "project_room", "A", "LAB")
    assert eligible("P", next(iter(ConstraintRules.LAB_ROOM_TYPES)), "B", "LAB")


def test_beam_keeps_window_before_lab_pressure():
    from backend.solver.beam_search import _tight_stages
    groups = [[{"id": i}] for i in range(3)]
    subjects = [dict(section_id=1, subject_type="P", total_slots_needed=6),
                dict(section_id=2, subject_type="MINORS", total_slots_needed=2)]
    assert _tight_stages(groups, subjects, object) == [groups[2], groups[1], groups[0]]


def test_infeasible_retry_expands_without_duplicate_group():
    ranked = [(True, 1, i) for i in range(6)]
    attempts = list(_recovery_groups(ranked, "two_stage"))
    assert attempts == [[0, 1], list(range(4)), list(range(6))]
    assert list(_recovery_groups(ranked, "boolean")) == [[0, 1]]


def test_beam_branch_inherits_leadership_morning_policy():
    from backend.solver.beam_search import _submit_branch
    from backend.solver.constraints import ConstraintRules
    leaders = ContextVar("leaders", default=set())
    def audit(period):
        return ConstraintRules.audit_leadership_morning_exclusion(
            [dict(day="MON", period=period, faculty="TEST LEADER")], leaders.get()
        )["violations"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        token = leaders.set({"TEST LEADER"})
        try:
            assert len(_submit_branch(pool, audit, 1).result()) == 1
            assert not _submit_branch(pool, audit, 3).result()
        finally:
            leaders.reset(token)
        assert not pool.submit(leaders.get).result()


def test_mcts_deadline_stops_before_scoring(monkeypatch):
    from backend.solver.prm_mcts_scheduler import MCTSLookaheadScheduler
    engine = MCTSLookaheadScheduler()
    def unexpected(*args):
        raise AssertionError("expired search evaluated a move")
    monkeypatch.setattr(engine.prm, "evaluate_step", unexpected)
    entry = dict(id=1, room="OLD")
    res = engine.search([entry], [entry], [dict(code="NEW", capacity=20)],
                        deadline_monotonic=time.monotonic()-1)
    assert res["status"] == "TIMEOUT" and not res["resolved"]
    assert res["validation_status"] == "NOT_EVALUATED" and res["repaired_schedule"] == [entry]


def test_local_uses_authoritative_enrollment_and_keeps_calendar_id(monkeypatch):
    from backend.solver.repair_pipeline import RepairInputs
    entry = dict(id=1, section_id=2, section="A", day="MON", period=3,
                 time_slot_id=44, subject_code="TEST", entry_type="L", room="OLD", room_id=1)
    room = dict(id=2, code="NEW", capacity=35, room_type="classroom", is_available=True)
    context = dict(sections=[dict(id=2, student_count=30)], required_demand={})
    def check(self, source, candidate):
        assert source[0]["room"] == "OLD"
        assert (candidate[0]["room"], candidate[0]["room_id"], candidate[0]["time_slot_id"]) == ("NEW", 2, 44)
        return dict(status="VALIDATED", reason="fixture")
    monkeypatch.setattr(RepairInputs, "check", check)
    result = CPSATSolver().solve_local_repair([entry], [room], disrupted_room_code="OLD",
        time_slots=[dict(id=44, day="MON", period=3)], validation_context=context)
    assert result["accepted"] and result["validation_status"] == "VALIDATED"
