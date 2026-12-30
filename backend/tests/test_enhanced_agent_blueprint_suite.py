import pytest
import hmac
import hashlib
from httpx import AsyncClient, ASGITransport
from main import app

from app.services.enhanced_agent_blueprints import (
    EnhancedSectionCurriculumAgent,
    ModularSectionSpec,
    ElectiveBasket,
    EnhancedFacultyWorkloadAgent,
    FacultyProfile,
    EnhancedVenueBlockAgent,
    RoomSpec,
    EnhancedTemporalFlowAgent,
    EnhancedStudentWelfareAgent,
    EnhancedLabTechInfraAgent,
    MaintenanceWindow,
    EnhancedValidatorAgent,
    EnhancedMasterArbiterAgent,
    EnhancedMultiAgentConsensusEngine,
    CryptographicBallot,
    ContractNetNegotiator,
    ContractorBid
)
from app.services.mcp_timetable_server import MCPTimetableServer, MCPRequest
from app.services.ephemeral_branch_engine import EphemeralBranchEngine
from app.services.enhanced_agent_service import EnhancedAgentService


# ============================================================================
# 1. Agent 1: SectionCurriculumAgent Tests
# ============================================================================

def test_enhanced_section_curriculum_agent():
    spec = ModularSectionSpec(
        section_id="III AIML A",
        year=3,
        target_teaching_slots=45,
        elective_baskets=[
            ElectiveBasket(
                basket_id="B1_AI_TRACK",
                track_subjects=["GENAI", "CV", "MLOPS"],
                credit_hours=3,
                is_parallel_locked=True
            )
        ],
        prerequisite_pairs=[("OS", "OS_LAB")]
    )

    agent = EnhancedSectionCurriculumAgent({"III AIML A": spec})

    # Test prerequisite ordering violation: OS_LAB on MON P1, OS on TUE P3
    bad_entries = [
        {"section": "III AIML A", "subject": "OS_LAB", "day": "MON", "period": 1},
        {"section": "III AIML A", "subject": "OS", "day": "TUE", "period": 3},
    ]
    report = agent.audit_curriculum_integrity(bad_entries)
    assert not report["passed"] or report["soft_penalties"] > 0
    viol_rules = [v["rule"] for v in report["violations"]]
    assert "PREREQUISITE_ORDER_VIOLATION" in viol_rules
    assert "SECTION_QUOTA_BREACH" in viol_rules


# ============================================================================
# 2. Agent 2: FacultyWorkloadAgent Tests (ALI, Circadian Rest, Prep Diversity)
# ============================================================================

def test_enhanced_faculty_workload_agent():
    prof = FacultyProfile(
        faculty_id="Dr. Dean",
        designation="Dean",
        max_teaching_hours=12,
        admin_load_equivalent=8  # ALI total = teaching + 8
    )

    agent = EnhancedFacultyWorkloadAgent({"Dr. Dean": prof})

    # Teaching 6 hours + 8 admin = 14 hours > 12 max
    # Also Friday P8 followed by Saturday P1 (circadian violation)
    # Also 4 distinct courses (excessive prep diversity)
    entries = [
        {"faculty": "Dr. Dean", "day": "MON", "period": 1, "subject": "AI"},
        {"faculty": "Dr. Dean", "day": "TUE", "period": 1, "subject": "ML"},
        {"faculty": "Dr. Dean", "day": "WED", "period": 1, "subject": "DL"},
        {"faculty": "Dr. Dean", "day": "THU", "period": 1, "subject": "NLP"},
        {"faculty": "Dr. Dean", "day": "FRI", "period": 8, "subject": "AI"},
        {"faculty": "Dr. Dean", "day": "SAT", "period": 1, "subject": "AI"},
    ]
    report = agent.audit_faculty_welfare(entries)
    assert not report["passed"]  # ALI exceeded
    viol_rules = [v["rule"] for v in report["violations"]]
    assert "ALI_CAP_EXCEEDED" in viol_rules
    assert "CIRCADIAN_FATIGUE_WARNING" in viol_rules
    assert "EXCESSIVE_PREP_DIVERSITY" in viol_rules


# ============================================================================
# 3. Agent 3: VenueBlockAgent Tests (3D Campus Transit Graph)
# ============================================================================

def test_enhanced_venue_block_agent():
    rooms = {
        "NB201": RoomSpec(room_code="NB201", floor=2, block="New Block"),
        "AF601": RoomSpec(room_code="AF601", floor=6, block="Applied Facilities")
    }
    agent = EnhancedVenueBlockAgent(rooms)

    # Inter-block + 4 floor difference = 50 + 4*15 = 110 transit penalty
    cost = agent.calculate_transit_cost("NB201", "AF601")
    assert cost == 110

    # Audit section moving between these rooms in consecutive periods
    entries = [
        {"section": "II CSE A", "day": "MON", "period": 1, "room": "NB201", "subject": "DS"},
        {"section": "II CSE A", "day": "MON", "period": 2, "room": "AF601", "subject": "OOP"},
    ]
    res = agent.audit_venue_flow(entries)
    assert res["soft_penalties"] == 110
    assert any(v["rule"] == "EXCESSIVE_TRANSIT_DELAY" for v in res["violations"])


# ============================================================================
# 4. Agent 4: TemporalFlowAgent Tests (Post-Lunch Cognitive Slump)
# ============================================================================

def test_enhanced_temporal_flow_agent():
    agent = EnhancedTemporalFlowAgent()
    entries = [
        {"section": "III CSBS", "subject": "ML", "day": "MON", "period": 6},  # Period 6 post-lunch
        {"section": "III CSBS", "subject": "ENGLISH", "day": "MON", "period": 7}
    ]
    report = agent.audit_pedagogical_flow(
        entries,
        heavy_theory_courses={"ML"},
        post_lunch_period=6,
    )
    assert any(v["rule"] == "POST_LUNCH_COGNITIVE_SLUMP" for v in report["violations"])
    assert report["soft_penalties"] >= 20


# ============================================================================
# 5. Agent 5: StudentWelfareAgent Tests (Continuous Cognitive Marathon)
# ============================================================================

def test_enhanced_student_welfare_agent():
    agent = EnhancedStudentWelfareAgent()
    # Periods 6, 7, 8 in afternoon is only 3 consecutive; let's do periods 6, 7, 8 + virtual 9 or 3, 4, 5
    # Periods 2 is break, 5 is lunch. Let's place Periods 6, 7, 8 and an extra consecutive block.
    # If a section has 4 consecutive periods without break (e.g. Periods 1, 2, 3, 4 where break is ignored in simulation)
    entries = [
        {"section": "II DS A", "day": "MON", "period": 6},
        {"section": "II DS A", "day": "MON", "period": 7},
        {"section": "II DS A", "day": "MON", "period": 8},
        {"section": "II DS A", "day": "MON", "period": 9},  # 4-hour marathon
    ]
    report = agent.audit_mental_wellbeing(entries)
    assert any(v["rule"] == "CONTINUOUS_STUDENT_MARATHON" for v in report["violations"])


# ============================================================================
# 6. Agent 6: LabTechInfraAgent Tests (Planned Maintenance Collisions)
# ============================================================================

def test_enhanced_lab_tech_infra_agent():
    m = MaintenanceWindow(room_code="NB601", day="SAT", periods=[6, 7, 8], reason="OS Imaging")
    agent = EnhancedLabTechInfraAgent([m])

    entries = [
        {"room": "NB601", "day": "SAT", "period": 6, "section": "IV AI"}
    ]
    report = agent.audit_hardware_availability(entries)
    assert not report["passed"]
    assert any(v["rule"] == "PLANNED_MAINTENANCE_COLLISION" for v in report["violations"])


# ============================================================================
# 7. Agent 7: ValidatorAgent Tests (Bounded Conflict Summary)
# ============================================================================

def test_enhanced_validator_agent():
    agent = EnhancedValidatorAgent()
    clean_entries = [
        {"day": "MON", "period": 1, "room": "601", "section": "II A", "faculty": "Dr. A"},
        {"day": "MON", "period": 1, "room": "602", "section": "II B", "faculty": "Dr. B"},
    ]
    cert_clean = agent.summarize_candidate_conflicts(clean_entries)
    assert cert_clean["validation_status"] == "NO_CHECKED_CONFLICTS"
    assert cert_clean["is_conflict_free"] is True
    assert cert_clean["formal_proof_generated"] is False
    assert cert_clean["accreditation_ready"] is False
    assert cert_clean["content_sha256"]

    clash_entries = [
        {"day": "MON", "period": 1, "room": "601", "section": "II A", "faculty": "Dr. A"},
        {"day": "MON", "period": 1, "room": "601", "section": "II B", "faculty": "Dr. B"},  # Room clash
    ]
    cert_clash = agent.summarize_candidate_conflicts(clash_entries)
    assert cert_clash["validation_status"] == "CONFLICTS_FOUND"
    assert cert_clash["clash_count"] == 1
    assert cert_clash["accreditation_ready"] is False

    duplicate_section_slot = [
        {"day": "MON", "period": 2, "room": "601", "section": "II A", "faculty": "Dr. A"},
        {"day": "MON", "period": 2, "room": "602", "section": "II A", "faculty": "Dr. B"},
    ]
    cert_section_clash = agent.summarize_candidate_conflicts(duplicate_section_slot)
    assert cert_section_clash["validation_status"] == "CONFLICTS_FOUND"
    assert cert_section_clash["clashes"][0]["type"] == "SECTION_CLASH"


# ============================================================================
# 8. Agent 8: MasterArbiterAgent Tests (Root-Cause Structural Triage)
# ============================================================================

def test_enhanced_master_arbiter():
    arbiter = EnhancedMasterArbiterAgent()
    vetoes = [
        {"rule": "SECTION_QUOTA_BREACH", "section": "II A"},
        {"rule": "ROOM_COLLISION", "room": "601"},  # Priority 1
        {"rule": "PLANNED_MAINTENANCE_COLLISION", "room": "602"}
    ]
    res = arbiter.arbitrate_root_cause_vetoes(vetoes)
    assert res["status"] == "TRIAGED"
    assert res["root_cause"]["rule"] == "ROOM_COLLISION"


# ============================================================================
# 9. Agent 9: MultiAgentConsensusEngine Tests (Cryptographic Ballots)
# ============================================================================

def test_enhanced_consensus_engine():
    engine = EnhancedMultiAgentConsensusEngine()
    secret = "VFSTR_TOP_SECRET"
    digest = "sha256_canonical_timetable_v6"

    # Senate 40%, HOD 35%, Student 25%
    sig_senate = engine.sign_ballot("Academic Senate", digest, secret)
    sig_hod = engine.sign_ballot("HOD Council", digest, secret)
    sig_student = engine.sign_ballot("Student Council", digest, secret)

    ballots = [
        CryptographicBallot(role="Academic Senate", stake_weight=40.0, vote="APPROVE", timestamp="2026-09-27T00:00:00", signature=sig_senate),
        CryptographicBallot(role="HOD Council", stake_weight=35.0, vote="APPROVE", timestamp="2026-09-27T00:00:00", signature=sig_hod),
        CryptographicBallot(role="Student Council", stake_weight=25.0, vote="REJECT", timestamp="2026-09-27T00:00:00", signature=sig_student)
    ]

    # Total approved = 40 + 35 = 75% -> passes 75% supermajority
    eval_res = engine.evaluate_weighted_consensus(ballots, digest, secret)
    assert eval_res["status"] == "APPROVED"
    assert eval_res["stake_percentage"] == 75.0
    assert eval_res["verified_ballots"] == 3


# ============================================================================
# 10. System Upgrade 1: Contract Net Protocol (CNP) Auction Tests
# ============================================================================

def test_contract_net_protocol():
    cnp = ContractNetNegotiator()
    bids = [
        ContractorBid(agent_name="SectionCurriculumAgent", proposed_cost=15.0, candidate_room="AFTF-12", rationale="3rd Year AI Lab"),
        ContractorBid(agent_name="LabTechInfraAgent", proposed_cost=45.0, candidate_room="AFTF-12", rationale="Non-critical patching"),
    ]
    award = cnp.evaluate_cfp_bids("AUCTION_01", "AFTF-12", bids)
    assert award["status"] == "AWARDED"
    assert award["awarded_to"] == "SectionCurriculumAgent"
    assert award["winning_cost"] == 15.0


# ============================================================================
# 11. Agent 14: Model Context Protocol (MCP) Standard Server Tests
# ============================================================================

@pytest.mark.asyncio
async def test_mcp_timetable_server():
    # 1. Ping
    ping_req = MCPRequest(jsonrpc="2.0", id="1", method="ping")
    ping_res = await MCPTimetableServer.process_rpc_request(ping_req)
    assert ping_res is not None
    assert ping_res["result"]["status"] == "pong"

    # 2. Tools list
    list_req = MCPRequest(jsonrpc="2.0", id="2", method="tools/list")
    list_res = await MCPTimetableServer.process_rpc_request(list_req)
    assert list_res is not None
    assert {tool["name"] for tool in list_res["result"]["tools"]} == {
        "detect_room_clashes", "validate_candidate_conflicts"
    }

    # 3. Tool call: bounded candidate conflict summary
    call_req = MCPRequest(
        jsonrpc="2.0",
        id="3",
        method="tools/call",
        params={
            "name": "validate_candidate_conflicts",
            "arguments": {
                "entries": [
                    {"day": "MON", "period": 1, "room": "601", "section": "A"}
                ]
            }
        }
    )
    call_res = await MCPTimetableServer.process_rpc_request(call_req)
    assert call_res is not None
    assert call_res["result"]["validation_status"] == "NO_CHECKED_CONFLICTS"
    assert call_res["result"]["evidence_type"] == "BOUNDED_CONFLICT_SCAN"
    assert call_res["result"]["formal_proof_generated"] is False


# ============================================================================
# 12. Agent 15: Ephemeral Sandboxed Branching Engine Tests
# ============================================================================

@pytest.mark.asyncio
async def test_ephemeral_branch_engine(async_db_session, monkeypatch):
    monkeypatch.setenv("EPHEMERAL_BRANCH_DISABLE_REDIS", "true")
    monkeypatch.setenv("TIMETABLE_HMAC_SALT", "v6-test-branch-hmac-salt-0123456789")
    EphemeralBranchEngine.clear_branches()

    # Create branch
    create_res = await EphemeralBranchEngine.create_ephemeral_branch(
        db=async_db_session,
        master_version_id=5,
        branch_name="agent_fix_601"
    )
    assert create_res["status"] == "CREATED"
    b_id = create_res["branch_id"]

    # Seed an isolated clean entry into the branch directly for test
    branch = EphemeralBranchEngine.get_branch(b_id)
    assert branch is not None
    EphemeralBranchEngine._branches[b_id]["entries"] = [{
        "id": 1001,
        "day": "MON",
        "period": 1,
        "room": "601",
        "section": "II A"
    }]

    # Mutate in sandbox
    mut_res = EphemeralBranchEngine.mutate_branch_entry(
        branch_id=b_id,
        entry_id=1001,
        mutations={"room": "604"}
    )
    assert mut_res["status"] == "MUTATED"
    assert EphemeralBranchEngine.get_branch(b_id)["entries"][0]["room"] == "604"

    # Promote clean branch to master
    commit_res = await EphemeralBranchEngine.commit_branch_to_master(
        db=async_db_session,
        branch_id=b_id
    )
    assert commit_res["status"] == "VALIDATED_EPHEMERAL_READY_FOR_COMMIT"
    assert commit_res["persisted_to_db"] is False
    assert commit_res["cryptographic_proof_hmac"]

    # Verify hard clash rejection on a fresh branch
    clash_res = await EphemeralBranchEngine.create_ephemeral_branch(
        db=async_db_session,
        master_version_id=5,
        branch_name="agent_clash_604",
    )
    b_clash_id = clash_res["branch_id"]
    b_clash = EphemeralBranchEngine.get_branch(b_clash_id)
    assert b_clash is not None
    EphemeralBranchEngine._branches[b_clash_id]["entries"] = [
        {"id": 1001, "day": "MON", "period": 1, "room": "604", "section": "II A"},
        {"id": 1002, "day": "MON", "period": 1, "room": "604", "section": "II B"},  # Room clash with 1001
    ]
    with pytest.raises(ValueError, match="hard violation"):
        await EphemeralBranchEngine.commit_branch_to_master(
            db=async_db_session,
            branch_id=b_clash_id,
        )


# ============================================================================
# 13. Agent 13: Enhanced Agent Service / LangGraph Resilient State Graph Tests
# ============================================================================

@pytest.mark.asyncio
async def test_enhanced_agent_service_workflow():
    result = await EnhancedAgentService.execute_intent_graph(
        session_id="sess_test_101",
        user_intent="Relocate 3rd Year AI lab from 601 to 604"
    )
    assert result["session_id"] == "sess_test_101"
    assert result["consensus_status"] == "NOT_EVALUATED"
    assert result["audit_results"] == {"passed": False, "status": "NO_CANDIDATE", "audited_by": []}
    assert result["publication_authorized"] is False
    assert "parsed_action" in result


# ============================================================================
# 14. REST API Endpoint Integration Tests
# ============================================================================

@pytest.mark.asyncio
async def test_enhanced_agent_rest_api_endpoints():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Deprecated proof-certificate route remains a bounded summary only;
        # the canonical route is candidate-conflict-summary.
        cert_resp = await client.post(
            "/api/v1/agent/enhanced/candidate-conflict-summary",
            json={
                "entries": [
                    {"day": "MON", "period": 1, "room": "601", "section": "A", "faculty": "Dr. A"}
                ]
            }
        )
        assert cert_resp.status_code == 200, cert_resp.text
        assert cert_resp.json()["validation_status"] == "NO_CHECKED_CONFLICTS"
        assert cert_resp.json()["evidence_type"] == "BOUNDED_CONFLICT_SCAN"
        assert cert_resp.json()["formal_proof_generated"] is False
        assert cert_resp.json()["accreditation_ready"] is False

        # CNP Auction endpoint
        cnp_resp = await client.post(
            "/api/v1/agent/enhanced/cnp-auction",
            json={
                "task_id": "TEST_AUCTION",
                "resource_id": "NB601",
                "bids": [
                    {"agent_name": "AgentA", "proposed_cost": 10.0, "candidate_room": "NB601", "rationale": "High priority"}
                ]
            }
        )
        assert cnp_resp.status_code == 200, cnp_resp.text
        assert cnp_resp.json()["awarded_to"] == "AgentA"

        # MCP RPC endpoint
        mcp_resp = await client.post(
            "/api/v1/agent/mcp/rpc",
            json={
                "jsonrpc": "2.0",
                "id": "test-req",
                "method": "ping",
                "params": {}
            }
        )
        assert mcp_resp.status_code == 200, mcp_resp.text
        assert mcp_resp.json()["result"]["status"] == "pong"
