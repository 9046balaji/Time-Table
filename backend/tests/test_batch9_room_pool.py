"""A room blocked at a different hour can be the only legal candidate."""
import pytest
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
@pytest.mark.parametrize("count", [10, 42])
def test_only_unblocked_room_survives_pool_ranking(count):
    rooms = [dict(id=i, code=f"SPACE{i:03}", room_type="classroom", capacity=30,
                  is_available=True) for i in range(1,count+1)]
    slots = [dict(id=f"MON_{p}",day="MON",period=p,shift_id="REGULAR",
                  start_time=f"{8+p:02}:00",end_time=f"{9+p:02}:00",is_blocked=False)
             for p in (1,2)]
    cfg = SolverConfig(solver_mode="boolean",total_sections=40,algorithm="CP-SAT",
                       use_hierarchical=False,allow_dynamic_calendar=True,
                       inject_institutional_slots=False,auto_warm_start=False,
                       timeout_seconds=5,num_search_workers=1,random_seed=1)
    data = dict(sections=[dict(id=1,name="Group",section_record_id=1,student_count=30,
                              strength=30,year_level=2,shift_id="REGULAR")],
                section_subjects=[dict(section_id=1,subject_id=1,subject_code="MOD",
                                       subject_type="L",activity_type="L",total_slots_needed=1,
                                       faculty_name="Tutor",co_faculty=[])],
                time_slots=slots,rooms=rooms,
                blocked_room_slots={(r["code"],"MON_1" if r!=rooms[-1] else "MON_2") for r in rooms},
                blocked_faculty_slots={("Tutor","MON_2")})
    result = CPSATSolver(cfg).solve(**data)
    assert [(r["period"],r["room"]) for r in result["entries"]] == [(1,rooms[-1]["code"])]


@pytest.mark.no_db
def test_accessibility_required_filtering_and_pool_tail_retention():
    from backend.solver.dynamic_constraint_compiler import is_room_eligible_for_profile
    from backend.solver.repair_resources import physical_venue_allowed

    acc_room = dict(id=99, code="ACC99", room_type="classroom", capacity=30, is_available=True)
    inacc_room = dict(id=1, code="STAIR01", room_type="classroom", capacity=30, is_available=True)
    unknown_room = dict(id=2, code="UNK02", room_type="classroom", capacity=30, is_available=True)
    room_profiles = {99: {"is_ada_accessible": True}, 1: {"is_ada_accessible": False}}
    req_sec_profiles = {1: {"requires_ada_accessible": True}}

    # Positive: accessible room kept; unset requirement remains permissive
    assert is_room_eligible_for_profile(
        section_id=1, subject_id=1, room=acc_room, section_strength=30,
        room_profiles=room_profiles, section_profiles=req_sec_profiles,
    ) is True
    assert is_room_eligible_for_profile(
        section_id=1, subject_id=1, room=inacc_room, section_strength=30,
        room_profiles=room_profiles, section_profiles={},
    ) is True
    assert physical_venue_allowed("L", "classroom", "ACC99", capacity=30, enrollment=30,
                                  requires_accessible=True, is_accessible=True) is True

    # Negative: inaccessible or unknown room rejected when accessibility is required
    assert is_room_eligible_for_profile(
        section_id=1, subject_id=1, room=inacc_room, section_strength=30,
        room_profiles=room_profiles, section_profiles=req_sec_profiles,
    ) is False
    assert is_room_eligible_for_profile(
        section_id=1, subject_id=1, room=unknown_room, section_strength=30,
        room_profiles=room_profiles, section_profiles=req_sec_profiles,
    ) is False
    assert physical_venue_allowed("L", "classroom", "STAIR01", capacity=30, enrollment=30,
                                  requires_accessible=True, is_accessible=False) is False
    assert physical_venue_allowed("L", "classroom", "UNK02", capacity=30, enrollment=30,
                                  requires_accessible=True, is_accessible=None) is False

    # End-to-end CP-SAT with >36 rooms: tail accessible room is preserved, never dropped
    rooms = [dict(id=i, code=f"SPACE{i:03}", room_type="classroom", capacity=30,
                  is_available=True, is_ada_accessible=(i == 42)) for i in range(1, 43)]
    slots = [dict(id="MON_1", day="MON", period=1, shift_id="REGULAR",
                  start_time="09:00", end_time="10:00", is_blocked=False)]
    cfg = SolverConfig(solver_mode="boolean", total_sections=40, algorithm="CP-SAT",
                       use_hierarchical=False, allow_dynamic_calendar=True,
                       inject_institutional_slots=False, auto_warm_start=False,
                       timeout_seconds=5, num_search_workers=1, random_seed=1)
    data = dict(
        sections=[dict(id=1, name="Group", section_record_id=1, student_count=30,
                       strength=30, year_level=2, shift_id="REGULAR")],
        section_subjects=[dict(section_id=1, subject_id=1, subject_code="MOD",
                               subject_type="L", activity_type="L", total_slots_needed=1,
                               faculty_name="Tutor", co_faculty=[])],
        time_slots=slots, rooms=rooms,
        section_profiles=req_sec_profiles,
        room_profiles={r["id"]: {"is_ada_accessible": r["is_ada_accessible"]} for r in rooms},
    )
    res = CPSATSolver(cfg).solve(**data)
    assert [(e["period"], e["room"]) for e in res["entries"]] == [(1, "SPACE042")]

    # Negative end-to-end: zero accessible rooms fails closed (never assigns incompatible room)
    data["room_profiles"] = {r["id"]: {"is_ada_accessible": False} for r in rooms}
    data["rooms"] = [dict(r, is_ada_accessible=False) for r in rooms]
    try:
        res_neg = CPSATSolver(cfg).solve(**data)
    except ValueError:
        res_neg = {"entries": [], "status": "INFEASIBLE"}
    assert not res_neg.get("entries")
