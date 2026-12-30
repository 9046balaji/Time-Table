import pytest
from app.services.mus_synthesizer import MUSSynthesizer
from app.services.adaptive_lns_engine import AdaptiveLNSEngine
from app.services.colmad_debate_engine import ColMADDebateEngine
from app.services.a2a_protocol_engine import A2AProtocolEngine
from app.services.campus_digital_twin_service import CampusDigitalTwinService
from app.services.tool_registry import ToolRegistry


def test_mus_synthesizer_room_and_faculty_conflicts():
    # 1. Room Clash
    clash_room = {
        "type": "ROOM_CLASH",
        "day": "MON",
        "period": 3,
        "room": "604",
        "sec1": "II AIML-A",
        "sec2": "II AIML-B"
    }
    exp_room = MUSSynthesizer.synthesize_conflict_explanation(clash_room)
    assert exp_room.conflict_type == "ROOM_COLLISION"
    assert exp_room.severity == "CRITICAL"
    assert "Room 604" in exp_room.primary_entity
    assert exp_room.conflicting_entity is not None and "II AIML-A vs II AIML-B" in exp_room.conflicting_entity
    assert len(exp_room.actionable_remedies) >= 2
    assert "Relocate" in exp_room.actionable_remedies[0]

    # 2. Faculty Clash
    clash_fac = {
        "type": "FACULTY_CLASH",
        "day": "WED",
        "period": 5,
        "faculty": "Dr. S. Srikantha Reddy",
        "sec1": "III CSE-A",
        "sec2": "III CSE-B"
    }
    exp_fac = MUSSynthesizer.synthesize_conflict_explanation(clash_fac)
    assert exp_fac.conflict_type == "FACULTY_COLLISION"
    assert exp_fac.severity == "CRITICAL"
    assert "Dr. S. Srikantha Reddy" in exp_fac.primary_entity
    assert any("substitute" in r.lower() for r in exp_fac.actionable_remedies)


def test_mus_synthesizer_capacity_and_lunch_guard():
    # Capacity breach
    clash_cap = {
        "type": "CAPACITY_BREACH",
        "day": "THU",
        "period": 2,
        "room": "619",
        "capacity": 60,
        "enrollment": 72,
        "section": "II DS-A"
    }
    exp_cap = MUSSynthesizer.synthesize_conflict_explanation(clash_cap)
    assert exp_cap.conflict_type == "CAPACITY_BREACH"
    assert exp_cap.severity == "HIGH"
    assert "HC-05" in exp_cap.violated_rule

    # Lunch guard breach
    clash_lunch = {
        "type": "LAB_SPLIT",
        "day": "FRI",
        "period": 4,
        "section": "II CSBS"
    }
    exp_lunch = MUSSynthesizer.synthesize_conflict_explanation(clash_lunch)
    assert exp_lunch.conflict_type == "LAB_LUNCH_GUARD_VIOLATION"
    assert exp_lunch.severity == "CRITICAL"
    assert "HC-08" in exp_lunch.violated_rule

    # Unified report
    report = MUSSynthesizer.synthesize_mus_report([clash_cap, clash_lunch])
    assert report["status"] == "CONFLICT_EXPLANATION_SYNTHESIZED"
    assert report.get("is_minimal_unsat_core") is False
    assert report["total_conflicts"] == 2
    assert report["critical_count"] == 1
    assert len(report["recommended_actions"]) >= 2


def test_adaptive_lns_operator_selection():
    entries = [
        {"id": "s1", "room": "604", "day": "MON", "period": 3, "faculty": "Dr. Rao", "section": "II AIML-A"},
        {"id": "s2", "room": "604", "day": "MON", "period": 4, "faculty": "Dr. Rao", "section": "II AIML-A"},
        {"id": "s3", "room": "607", "day": "MON", "period": 5, "faculty": "Dr. Rao", "section": "II AIML-A"},
        {"id": "s4", "room": "604", "day": "TUE", "period": 3, "faculty": "Prof. Smith", "section": "II AIML-B"},
    ]

    # Room operator
    plan_rm = AdaptiveLNSEngine.select_adaptive_operator(
        disrupted_slot=entries[0],
        clash_type="ROOM_COLLISION",
        all_entries=entries,
        max_unfrozen=4
    )
    assert plan_rm.operator_name == "ROOM_NEIGHBORHOOD_DESTRUCTION"
    assert "s1" in plan_rm.unfrozen_slot_ids
    assert "s2" in plan_rm.unfrozen_slot_ids
    assert len(plan_rm.unfrozen_slot_ids) <= 4

    # Faculty operator
    plan_fac = AdaptiveLNSEngine.select_adaptive_operator(
        disrupted_slot=entries[0],
        clash_type="FACULTY_COLLISION",
        all_entries=entries,
        max_unfrozen=4
    )
    assert plan_fac.operator_name == "FACULTY_ROTATION_DESTRUCTION"
    assert "s1" in plan_fac.unfrozen_slot_ids
    assert "s3" in plan_fac.unfrozen_slot_ids  # Dr. Rao on Monday

    # Temporal operator
    plan_temp = AdaptiveLNSEngine.select_adaptive_operator(
        disrupted_slot=entries[0],
        clash_type="TEMPORAL_SLUMP",
        all_entries=entries,
        max_unfrozen=4
    )
    assert plan_temp.operator_name == "TEMPORAL_WINDOW_SHIFT"


def test_colmad_debate_pareto_consensus():
    # Both current and proposed have penalties, proposed is uniformly better or equal
    current_pen = {"SectionCurriculumAgent": 20.0, "FacultyWorkloadAgent": 15.0, "VenueBlockAgent": 10.0}
    proposed_pen = {"SectionCurriculumAgent": 10.0, "FacultyWorkloadAgent": 10.0, "VenueBlockAgent": 5.0}

    verdict = ColMADDebateEngine.evaluate_colmad_debate(current_pen, proposed_pen)
    assert verdict.verdict == "PARETO_CONSENSUS"
    assert verdict.is_pareto_improvement == True
    assert verdict.social_welfare_delta > 0


def test_colmad_debate_statutory_floor_rejection():
    # Proposed drops FacultyWorkloadAgent below statutory floor (65.0 utility => penalty > 35)
    current_pen = {"FacultyWorkloadAgent": 10.0}
    proposed_pen = {"FacultyWorkloadAgent": 45.0}  # utility = 55 < floor 65

    verdict = ColMADDebateEngine.evaluate_colmad_debate(current_pen, proposed_pen)
    assert verdict.verdict == "DEADLOCK_REJECTED"
    assert "Statutory floor breached" in verdict.rationale
    assert any(r.is_floor_breached for r in verdict.agent_reports)


def test_colmad_debate_compromise_accepted():
    # SectionCurriculumAgent gains +15 utility (penalty 20 -> 5)
    # VenueBlockAgent loses -5 utility (penalty 0 -> 5) -> both well above floors
    current_pen = {"SectionCurriculumAgent": 20.0, "VenueBlockAgent": 0.0}
    proposed_pen = {"SectionCurriculumAgent": 5.0, "VenueBlockAgent": 5.0}

    verdict = ColMADDebateEngine.evaluate_colmad_debate(current_pen, proposed_pen)
    assert verdict.verdict == "COMPROMISE_ACCEPTED"
    assert verdict.social_welfare_delta > 0
    assert verdict.is_pareto_improvement == False


def test_a2a_dual_shadow_price_auction():
    # 1. Scarcity & Dual Calculation
    scarcity_low, dual_low = A2AProtocolEngine.calculate_shadow_price(demand_hours=20.0, base_cost=10.0)
    assert scarcity_low < 0.5
    assert dual_low == 10.0

    scarcity_high, dual_high = A2AProtocolEngine.calculate_shadow_price(demand_hours=44.0, base_cost=10.0)
    assert scarcity_high > 0.7
    assert dual_high > 10.0  # Convex escalation

    # 2. Envelope Creation & Bidding
    bid1 = A2AProtocolEngine.submit_dual_bid(
        agent_name="VenueBlockAgent",
        resource_id="AFTF-12",
        proposed_cost=15.0,
        demand_hours=30.0,
        rationale="GPU requirement for Deep Learning Lab"
    )
    bid2 = A2AProtocolEngine.submit_dual_bid(
        agent_name="SectionCurriculumAgent",
        resource_id="AFTF-12",
        proposed_cost=25.0,
        demand_hours=42.0,
        rationale="Parallel Elective Track"
    )

    # 3. Clear Auction
    auction_result = A2AProtocolEngine.clear_a2a_auction("AFTF-12", [bid1, bid2])
    assert auction_result["status"] == "AUCTION_CLEARED"
    assert auction_result["winner"] == "VenueBlockAgent"  # Lower effective bid wins
    assert auction_result["total_participants"] == 2


def test_campus_digital_twin_occupancy_and_ghost_reclamation(monkeypatch):
    from app.services.campus_digital_twin_service import CampusNode

    monkeypatch.setattr(
        CampusDigitalTwinService,
        "CAMPUS_NODES",
        {
            "601": CampusNode(room_code="601", block="NB", floor=6, capacity=60),
            "602": CampusNode(room_code="602", block="NB", floor=6, capacity=60),
            "604": CampusNode(room_code="604", block="NB", floor=6, capacity=60),
            "AFTF-12": CampusNode(room_code="AFTF-12", block="AF", floor=3, capacity=40, is_lab=True),
        },
    )
    # 1. Distance Calculation
    d_same = CampusDigitalTwinService.get_spatial_distance("601", "601")
    assert d_same == 0.0

    d_intra = CampusDigitalTwinService.get_spatial_distance("601", "604")
    assert 0.0 < d_intra < 100.0

    d_inter = CampusDigitalTwinService.get_spatial_distance("601", "AFTF-12")
    assert d_inter >= 350.0  # Cross-campus walk

    # 2. Occupancy Diffusion & Ghost Reclamation
    headcounts = {"601": 2.0, "602": 3.0, "604": 55.0, "AFTF-12": 38.0}
    scheduled = {"601": 60, "604": 60, "AFTF-12": 40}  # Room 601 scheduled for 60 students but only 2 present

    forecasts = CampusDigitalTwinService.forecast_occupancy(headcounts, scheduled)
    f_601 = next(f for f in forecasts if f.room_code == "601")
    assert f_601.status == "GHOST_PREDICTED"
    assert "reclamation" in f_601.recommendation.lower()

    f_604 = next(f for f in forecasts if f.room_code == "604")
    assert f_604.status == "OPTIMAL"


@pytest.mark.asyncio
async def test_tool_registry_sota_methods(async_db_session):
    # Test ToolRegistry methods
    # 1. MUS explanation
    mus_res = await ToolRegistry.synthesize_mus_explanation(
        async_db_session,
        session_id=1,
        clashes=[{"type": "ROOM_CLASH", "day": "MON", "period": 1, "room": "601", "sec1": "A", "sec2": "B"}]
    )
    assert mus_res["status"] == "CONFLICT_EXPLANATION_SYNTHESIZED"
    assert mus_res.get("is_minimal_unsat_core") is False

    # 2. Adaptive LNS
    lns_res = await ToolRegistry.select_adaptive_lns_operator(
        async_db_session,
        session_id=1,
        disrupted_slot={"id": "x1", "room": "601", "day": "MON", "period": 1},
        clash_type="ROOM_CLASH",
        all_entries=[{"id": "x1", "room": "601", "day": "MON", "period": 1}]
    )
    assert "operator_name" in lns_res

    # 3. ColMAD debate
    colmad_res = await ToolRegistry.evaluate_colmad_debate(
        async_db_session,
        session_id=1,
        current_penalties={"SectionCurriculumAgent": 10.0},
        proposed_penalties={"SectionCurriculumAgent": 5.0}
    )
    assert colmad_res["verdict"] == "PARETO_CONSENSUS"

    # 4. A2A auction
    a2a_res = await ToolRegistry.run_a2a_dual_auction(
        async_db_session,
        session_id=1,
        resource_id="601",
        bids_data=[{"agent_name": "Ag1", "effective_bid": 20.0, "dual_shadow_price": 5.0}]
    )
    assert a2a_res["status"] == "AUCTION_CLEARED"

    # 5. Campus Digital Twin
    twin_res = await ToolRegistry.forecast_campus_digital_twin(
        async_db_session,
        session_id=1,
        current_headcounts={"601": 2.0},
        scheduled_enrollments={"601": 60}
    )
    assert "ghost_predicted_count" in twin_res
