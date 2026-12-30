"""Negative regression tests for read-only faculty advice and evidence gaps."""
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.services.faculty_shortage_diagnostics import (
    faculty_profile, apply_observed_version_load, evaluate_candidate, component_diagnostic, require_institution,
    load_diagnostic_context,
)
from app.services.faculty_workload_rebalancer import propose_rebalances
from app.api.v1.master_data_preflight import _required_institution

pytestmark = pytest.mark.no_db


def profile(fid=1, cap=16, relief=0, assigned=0, daily=5, availability=None,
            workload_units_comparable=True):
    return faculty_profile({"id":fid,"name":f"Faculty {fid}","max_hours_per_week":cap,
        "relief_hours":relief,"max_daily_classes":daily,
        "availability":availability if availability is not None else {"MON":[1,2,3,4,5]}},assigned,
        workload_units_comparable=workload_units_comparable)


def source(**changes):
    return {"id":10,"section_id":20,"subject_id":30,"section_name":"II A",
        "subject_code":"22CS201","subject_name":"Database Management Systems",
        "lecture_slots_needed":2,"tutorial_slots_needed":0,"lab_slots_needed":0,
        "lecture_faculty_id":None,"tutorial_faculty_id":None,"lab_lead_faculty_id":None,**changes}


def placements():
    return [{"day":"MON","period":1},{"day":"MON","period":2}]


def context():
    return {"sources":[source()],"profiles":{1:profile()},
        "competency":{1:{("22CS201","L")}},"placements":{(10,"L"):placements()},
        "faculty_busy":defaultdict(set),"section_conflicts":defaultdict(set),
        "timing_status":"SOURCE_MAPPED_FIXED_PLACEMENTS"}


@pytest.mark.parametrize("cap",[1,3,16,30,31,60])
def test_stored_caps_are_preserved(cap):
    p=profile(cap=cap)
    assert p["configuration_status"]=="VALID"
    assert p["effective_cap"]==cap


@pytest.mark.parametrize("cap",[None,0,61,True])
def test_invalid_caps_are_unverified_not_replaced_with_16(cap):
    p=profile(cap=cap)
    assert p["configuration_status"]=="UNVERIFIED"
    assert p["effective_cap"] is None
    assert evaluate_candidate(p,2,placements(),set())["status"]=="NOT_EVALUATED"


def test_relief_can_leave_zero_capacity():
    p=profile(cap=3,relief=4)
    assert p["effective_cap"]==0
    assert evaluate_candidate(p,2,placements(),set())["reasons"]==["weekly_cap_reached"]


def test_hour_cap_is_not_compared_to_periods_without_approved_conversion():
    p=profile(cap=1,assigned=100,workload_units_comparable=False)
    result=evaluate_candidate(p,2,placements(),set())
    assert result["status"]=="NOT_EVALUATED"
    assert result["reasons"]==[]
    assert "workload_unit_conversion_unverified" in result["not_evaluated"]
    assert p["surplus"] is None


def test_version_occupancy_does_not_reintroduce_unapproved_hour_period_comparison():
    p = profile(cap=16, assigned=4, workload_units_comparable=False)
    apply_observed_version_load(p, 20)
    assert p["assigned"] == 20
    assert p["surplus"] is None


def test_version_occupancy_updates_surplus_when_units_are_approved_comparable():
    p = profile(cap=16, assigned=4, workload_units_comparable=True)
    apply_observed_version_load(p, 6)
    assert p["assigned"] == 6
    assert p["surplus"] == 10


def test_unknown_target_times_never_count_as_eligible():
    result=evaluate_candidate(profile(),2,None,set())
    assert result["status"]=="NOT_EVALUATED"
    assert "target_placements_unverified" in result["not_evaluated"]


@pytest.mark.parametrize("availability",[None,{}, {"MON":None}, {"MON":[True]}])
def test_unknown_or_invalid_availability_is_unverified(availability):
    p = profile()
    p["availability"] = availability
    result=evaluate_candidate(p,2,placements(),set())
    assert result["status"]=="NOT_EVALUATED"
    assert "availability_unverified" in result["not_evaluated"]


def test_known_unavailable_target_is_rejected():
    result=evaluate_candidate(profile(availability={"MON":[3,4]}),2,placements(),set())
    assert "unavailable_time" in result["reasons"]


def test_state_map_unavailability_rejects_only_explicitly_unavailable_coordinates():
    result = evaluate_candidate(
        profile(availability={"MON": {"1": "unavailable", "2": "PREFERRED"}}),
        2,
        placements(),
        set(),
    )

    assert result["status"] == "REJECTED"
    assert result["reasons"] == ["unavailable_time"]
    assert result["not_evaluated"] == []


def test_preferred_and_discouraged_state_maps_remain_feasible_for_fixed_placements():
    result = evaluate_candidate(
        profile(availability={"MON": {"1": "PREFERRED", "2": "DISCOURAGED"}}),
        2,
        placements(),
        set(),
    )

    assert result["status"] == "FEASIBLE_FOR_FIXED_PLACEMENTS"
    assert result["reasons"] == []
    assert result["not_evaluated"] == []


@pytest.mark.parametrize("availability", [
    {"MON": {"1": "MAYBE"}},
    {"MON": {"17": "UNAVAILABLE"}},
])
def test_invalid_state_map_is_unverified_in_candidate_diagnostics(availability):
    result = evaluate_candidate(profile(availability=availability), 2, placements(), set())

    assert result["status"] == "NOT_EVALUATED"
    assert "availability_unverified" in result["not_evaluated"]


def test_omitted_weekday_is_unrestricted_when_another_day_is_explicit():
    ps=[{"day":"TUE","period":1},{"day":"TUE","period":2}]
    result=evaluate_candidate(profile(availability={"MON":[3,4]}),2,ps,set())
    assert result["status"]=="FEASIBLE_FOR_FIXED_PLACEMENTS"
    assert result["reasons"]==[]
    assert result["not_evaluated"]==[]


def test_daily_limit_includes_existing_periods():
    result=evaluate_candidate(profile(daily=2),2,placements(),{("MON",3)})
    assert "daily_limit_reached" in result["reasons"]


def test_weekly_demand_is_not_mistaken_for_one_continuous_block():
    ps=[{"day":"MON","period":1},{"day":"TUE","period":1}]
    p=profile(daily=1,availability={"MON":[1],"TUE":[1]})
    assert evaluate_candidate(p,2,ps,set())["status"]=="FEASIBLE_FOR_FIXED_PLACEMENTS"


def test_faculty_and_section_conflicts_report_actual_coordinates():
    result=evaluate_candidate(profile(),2,placements(),{("MON",1)},{("MON",2)})
    assert set(result["reasons"])=={"faculty_conflict","section_conflict"}


def test_mixed_rejections_do_not_claim_all_candidates_exceed_weekly_cap():
    c = context()
    c["profiles"] = {1: profile(assigned=16), 2: profile(2, availability={"MON": []})}
    c["competency"][2]={("22CS201","L")}
    result=component_diagnostic(source(),"L",c)
    assert result["primary_rejection_reason"]=="multiple_candidate_constraints"


@pytest.mark.parametrize("code",["22TP303","22MH301","22CN001","22OE301","22MT101","IIC101","CC&CL"])
def test_non_exception_courses_require_faculty_ownership_review(code):
    c = context()
    c["competency"] = {}
    d=component_diagnostic(source(subject_code=code),"L",c)
    assert d["category"]=="REQUIRES_FACULTY_OWNERSHIP_REVIEW"
    assert d["staffing_requirement"]=="TEACHER_REQUIRED_UNLESS_SEPARATELY_APPROVED_POLICY_SAYS_OTHERWISE"
    assert d["primary_rejection_reason"]=="no_recorded_course_component_candidate"
    assert d["eligible_candidates_count"]==0


@pytest.mark.parametrize("code",["22LB001","22SL401"])
def test_library_and_sl_missing_mappings_are_reported_as_separate_exceptions(code):
    c = context()
    c["competency"] = {}
    d=component_diagnostic(source(subject_code=code),"L",c)
    assert d["category"]=="CONFIGURED_EXCEPTION_NO_TEACHER_REQUIRED"
    assert d["primary_rejection_reason"]=="library_or_self_learning_exception"
    assert d["slots_needed"]==2


def test_same_prefix_or_different_component_never_proves_eligibility():
    c = context()
    c["competency"] = {1: {("22CS202", "L"), ("22CS201", "P")}}
    assert component_diagnostic(source(),"L",c)["eligible_candidates_count"]==0


@pytest.mark.parametrize("tenant",[None,0,-1,True,"1"])
def test_services_and_routes_require_explicit_valid_tenant(tenant):
    with pytest.raises(ValueError): require_institution(tenant)
    with pytest.raises(HTTPException): _required_institution({"institution_id":tenant})


def rebalance_context():
    c=context()
    c["sources"]=[source(lecture_faculty_id=1)]
    c["profiles"]={1:profile(1,cap=1,assigned=2),2:profile(2)}
    c["competency"]={1:{("22CS201","L")},2:{("22CS201","L")}}
    return c


def test_rebalance_requires_actual_recipient_course_and_role_evidence():
    c = rebalance_context()
    c["competency"][2] = {("22CS201", "P")}
    r=propose_rebalances(c)
    assert r["over_cap_count"]==1
    assert r["recommended_moves"]==[]


def test_rebalance_does_not_recommend_unknown_availability():
    c = rebalance_context()
    c["profiles"][2]["availability"] = None
    assert propose_rebalances(c)["recommended_moves"]==[]


def test_rebalance_does_not_recommend_without_target_version():
    c = rebalance_context()
    c["placements"] = {}
    assert propose_rebalances(c)["recommended_moves"]==[]


def test_rebalancer_does_not_infer_over_cap_or_surplus_from_unconverted_periods():
    c=rebalance_context()
    for p in c["profiles"].values():
        p["workload_units_comparable"]=False
        p["surplus"]=None
    result=propose_rebalances(c)
    assert result["capacity_assessment_status"]=="NOT_EVALUATED_PERIOD_TO_HOUR_CONVERSION_UNAPPROVED"
    assert result["over_cap_count"]==0
    assert result["under_cap_count"]==0
    assert result["recommended_moves"]==[]


def test_rebalance_checks_existing_busy_periods():
    c = rebalance_context()
    c["faculty_busy"][2] = {("MON", 1)}
    assert propose_rebalances(c)["recommended_moves"]==[]


def test_rebalance_is_deterministic_review_proposal_and_reserves_new_periods():
    c=rebalance_context()
    c["profiles"][1]=profile(1,cap=1,assigned=4)
    c["sources"].append(source(id=11,lecture_faculty_id=1))
    c["placements"][(11,"L")]=placements()
    first=propose_rebalances(c)
    assert first==propose_rebalances(c)
    assert len(first["recommended_moves"])==1
    assert first["recommended_moves"][0]["status"]=="REVIEW_REQUIRED_NOT_APPLIED"
    assert c["profiles"][2]["assigned"]==0


@pytest.mark.asyncio
async def test_database_context_is_explicitly_tenant_scoped_and_active_only():
    empty=SimpleNamespace(fetchall=lambda:[])
    db=SimpleNamespace(execute=AsyncMock(side_effect=[empty,empty]))
    result=await load_diagnostic_context(db,7)
    assert result["timing_status"]=="NOT_EVALUATED_NO_VERSION"
    for call in db.execute.await_args_list:
        assert call.args[1]=={"inst":7}
        assert "SET app.current" not in str(call.args[0])
    assert "s.is_active=true" in str(db.execute.await_args_list[1].args[0])


@pytest.mark.asyncio
async def test_version_not_available_to_tenant_is_rejected():
    empty=SimpleNamespace(fetchall=lambda:[])
    missing=SimpleNamespace(first=lambda:None)
    db=SimpleNamespace(execute=AsyncMock(side_effect=[empty,empty,missing]))
    with pytest.raises(ValueError,match="unavailable for this institution"):
        await load_diagnostic_context(db,7,262)


def database_fixture():
    from app.services.roomless_class_placement_contract import build_roomless_class_placement_snapshot
    s=source(lecture_faculty_id=1,lab_slots_needed=2,lab_co_faculty_ids=[2])
    f=[{**profile(fid),"id":fid} for fid in (1,2)]
    entries=[{"id":101,"institution_id":7,"section_id":20,"subject_id":30,
              "time_slot_id":1,"room_id":None,"faculty_ids":None,"day":"MON","period":1},
             {"id":102,"institution_id":7,"section_id":20,"subject_id":30,
              "time_slot_id":2,"room_id":None,"faculty_ids":None,"day":"MON","period":2}]
    snapshot=build_roomless_class_placement_snapshot([
        (SimpleNamespace(**e),{"section_subject_record_id":10,"activity_type":"L",
                               "section_id":e["section_id"],"subject_id":e["subject_id"],
                               "time_slot_id":e["time_slot_id"],
                               "day":e["day"],"period":e["period"]}) for e in entries])
    return f,s,entries,snapshot


def fake_database(faculty,s,entries,snapshot):
    def result(rows):
        return SimpleNamespace(fetchall=lambda:[SimpleNamespace(_mapping=r) for r in rows])
    return SimpleNamespace(execute=AsyncMock(side_effect=[result(faculty),result([s]),
        SimpleNamespace(first=lambda:SimpleNamespace(constraint_config_snapshot={
            "roomless_class_placement_snapshot_v1":snapshot})),result(entries),
        SimpleNamespace(fetchall=lambda:[])]))


@pytest.mark.asyncio
async def test_verified_version_builds_fixed_targets_and_counts_co_instructor_demand():
    f,s,rows,snapshot=database_fixture()
    c=await load_diagnostic_context(fake_database(f,s,rows,snapshot),7,262)
    assert c["timing_status"]=="SOURCE_MAPPED_FIXED_PLACEMENTS"
    assert len(c["placements"][(10,"L")])==2
    assert c["faculty_busy"][1]=={("MON",1),("MON",2)}
    assert c["profiles"][2]["assigned"]==2
    assert ("22CS201","P") in c["competency"][2]


@pytest.mark.asyncio
async def test_tampered_digest_never_yields_timing_evidence():
    f, s, rows, snapshot = database_fixture()
    snapshot["sha256"] = "0" * 64
    with pytest.raises(ValueError,match="digest"):
        await load_diagnostic_context(fake_database(f,s,rows,snapshot),7,262)


@pytest.mark.asyncio
async def test_persisted_coordinate_mismatch_never_yields_timing_evidence():
    f, s, rows, snapshot = database_fixture()
    rows[0]["period"] = 8
    with pytest.raises(ValueError,match="identity"):
        await load_diagnostic_context(fake_database(f,s,rows,snapshot),7,262)


@pytest.mark.asyncio
async def test_api_rejects_unavailable_evidence_without_leaking_cross_tenant_details(monkeypatch):
    from app.api.v1.master_data_preflight import get_faculty_shortage_diagnostics
    from app.services.faculty_shortage_diagnostics import FacultyShortageDiagnostics
    monkeypatch.setattr(FacultyShortageDiagnostics,"diagnose_all_missing_mappings",
                        AsyncMock(side_effect=ValueError("other tenant sensitive data")))
    with pytest.raises(HTTPException) as error:
        await get_faculty_shortage_diagnostics(version_id=262,db=object(),user={"institution_id":7})
    assert error.value.status_code==422
    assert "sensitive" not in error.value.detail

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
