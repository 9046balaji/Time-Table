"""
Comprehensive Integration Test Suite for Google Gemini System 2 Cognitive Engine
and Multi-Agent Timetable Scheduling Architecture.
"""

import os
import sys
import pytest
import asyncio
from typing import Dict, Any, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.gemini_service import gemini_system2, GeminiSystem2Service
from app.services.react_solver_agent import ReActTimetableAgent
from app.services.graph_of_thoughts_arbiter import GraphOfThoughtsArbiter
from app.services.enhanced_agent_service import EnhancedAgentService, AgentWorkflowState
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver


@pytest.mark.asyncio
async def test_gemini_system2_response_and_telemetry(monkeypatch):
    """Verify Gemini response parsing and telemetry without requiring external network access."""
    import httpx
    import app.services.gemini_service as gemini_service_module

    # The test uses a mocked transport and must not depend on deployment
    # credentials or enable a real external provider call.
    monkeypatch.setattr(gemini_system2, "api_key", "test-only-mocked-provider-key")
    monkeypatch.setattr(gemini_system2, "_is_available", True)
    assert gemini_system2.is_available is True

    def response_handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert ":generateContent" in request.url.path
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": "CONFIRMED"}]}}],
            "usageMetadata": {
                "totalTokenCount": 5,
                "promptTokenCount": 3,
                "candidatesTokenCount": 2,
            },
        })

    original_client = httpx.AsyncClient

    def mock_async_client(*, timeout):
        return original_client(transport=httpx.MockTransport(response_handler), timeout=timeout)

    monkeypatch.setattr(gemini_service_module.httpx, "AsyncClient", mock_async_client)

    from app.services.telemetry_service import agent_runtime_counters
    tokens_before = agent_runtime_counters.gemini_tokens_burned_session
    res = await gemini_system2.generate_content(
        prompt="Reply with the single word: CONFIRMED",
        temperature=0.1,
    )

    assert res.get("status") == "SUCCESS", f"Gemini connection failed: {res.get('error')}"
    assert "text" in res
    assert "CONFIRMED" in res["text"].upper()
    assert res["latency_ms"] > 0
    assert res["tokens"] > 0
    assert agent_runtime_counters.gemini_tokens_burned_session > tokens_before


@pytest.mark.asyncio
async def test_gemini_is_disabled_without_configured_key(monkeypatch):
    import app.services.gemini_service as gemini_service_module

    monkeypatch.setattr(gemini_service_module.settings, "GEMINI_API_KEY", None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    service = GeminiSystem2Service()

    assert service.is_available is False
    assert await service.generate_content("This must not make a provider request") == {
        "error": "Gemini API key is not configured"
    }


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_PROVIDER_TESTS") != "1",
    reason="Set RUN_LIVE_PROVIDER_TESTS=1 to run the genuine external Gemini integration check.",
)
async def test_gemini_system2_live_connection():
    """Verify connectivity to Gemini in explicit provider integration runs."""
    assert gemini_system2.is_available is True
    result = await gemini_system2.generate_content(
        prompt="Reply with the single word: CONFIRMED",
        temperature=0.1,
    )
    assert result.get("status") == "SUCCESS", f"Gemini connection failed: {result.get('error')}"
    assert "CONFIRMED" in result.get("text", "").upper()
    assert result.get("latency_ms", 0) > 0
    assert result.get("tokens", 0) > 0


@pytest.mark.asyncio
async def test_gemini_reason_disruption_room_clash(monkeypatch):
    """Verify Gemini cognitive parse of a timetable room double-booking incident (mocked offline transport)."""
    import httpx
    import json
    import app.services.gemini_service as gemini_service_module

    monkeypatch.setattr(gemini_system2, "api_key", "test-only-mocked-provider-key")
    monkeypatch.setattr(gemini_system2, "_is_available", True)

    mock_payload = json.dumps({
        "root_cause": "Room NB-604 is double-booked by II-AIML-A and II-AIML-B at MON Period 3",
        "action_type": "RELOCATE_ROOM",
        "constraint_codes": ["HC-01"],
        "confidence": 0.92,
    })

    def response_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": mock_payload}]}}],
            "usageMetadata": {"totalTokenCount": 42, "promptTokenCount": 20, "candidatesTokenCount": 22},
        })

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        gemini_service_module.httpx,
        "AsyncClient",
        lambda *, timeout: original_client(transport=httpx.MockTransport(response_handler), timeout=timeout),
    )

    command = "Emergency in NB-604: Both II-AIML-A and II-AIML-B are scheduled at Monday Period 3"
    reasoning = await gemini_system2.reason_disruption(command)

    assert "root_cause" in reasoning
    assert "action_type" in reasoning
    assert reasoning.get("confidence", 0) > 0.6
    # Ensure constraint identification recognizes room exclusivity
    codes = reasoning.get("constraint_codes", [])
    assert any("HC-01" in str(c).upper() or "ROOM" in str(c).upper() for c in codes) or "RELOCATE" in reasoning.get("action_type", "")


@pytest.mark.asyncio
async def test_gemini_react_agent_end_to_end_room_repair():
    """Verify ReAct agent augmented with Gemini System 2 solves room collisions to 0 clashes."""
    clashing_schedule = [
        {"id": "slot_1", "day": "MON", "period": 3, "room": "NB-604", "section": "II AIML-A", "subject": "DS", "faculty": "Dr. Rao", "enrollment": 60, "is_lab": False},
        {"id": "slot_2", "day": "MON", "period": 3, "room": "NB-604", "section": "II AIML-B", "subject": "AI", "faculty": "Dr. Reddy", "enrollment": 60, "is_lab": False},
        {"id": "slot_3", "day": "MON", "period": 4, "room": "NB-605", "section": "II AIML-A", "subject": "WT", "faculty": "Dr. Anita", "enrollment": 60, "is_lab": False},
    ]

    available_rooms = [
        {"code": "NB-604", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB-605", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB-606", "capacity": 70, "room_type": "CLASSROOM"},
    ]

    agent = ReActTimetableAgent()
    trace = await agent.solve_disrupted_schedule_async(
        disrupted_slot=clashing_schedule[1],
        current_schedule=clashing_schedule,
        available_rooms=available_rooms,
        max_steps=4,
        use_gemini=True
    )

    assert trace.status == "RESOLVED"
    assert trace.final_violations == 0

    # Mathematical integrity check via ConflictChecker
    checker = ConflictChecker()
    report = checker.detect(trace.repaired_entries)
    assert report.total_hard_violations == 0


@pytest.mark.asyncio
async def test_gemini_got_arbitration_integration():
    """Verify Graph of Thoughts Arbiter with asynchronous Gemini System 2 guidance."""
    arbiter = GraphOfThoughtsArbiter()
    
    clashing_schedule = [
        {"id": "c1", "day": "TUE", "period": 2, "room": "NB-601", "section": "II AIML-A", "subject": "DS", "faculty": "Dr. Rao", "enrollment": 60, "is_lab": False},
        {"id": "c2", "day": "TUE", "period": 2, "room": "NB-601", "section": "II AIML-B", "subject": "AI", "faculty": "Dr. Suresh", "enrollment": 60, "is_lab": False},
    ]

    available_rooms = [
        {"code": "NB-601", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB-602", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB-603", "capacity": 70, "room_type": "CLASSROOM"},
    ]

    summary = await arbiter.execute_got_pipeline_async(
        initial_schedule=clashing_schedule,
        disruptions=[clashing_schedule[1]],
        available_rooms=available_rooms,
        use_gemini_guidance=True
    )

    assert summary.resolved is True
    assert summary.hard_violations == 0
    assert len(summary.dag_path) >= 2


@pytest.mark.asyncio
async def test_full_agent_timetable_creation_with_gemini_audit(monkeypatch):
    """
    Test full end-to-end timetable creation lifecycle:
    Multi-Agent peer audit + Gemini System 2 parsing + CP-SAT candidate repair.

    Provider transport is stubbed here for deterministic contract coverage;
    the explicit live-provider test in this module owns external connectivity.
    """
    import json

    async def synthetic_gemini_response(prompt, **_kwargs):
        if str(prompt).startswith("Given "):
            response = {"clash_summary": "One room clash", "highest_severity_clashes": [],
                        "suggested_relocations": [], "zero_clash_guidance": "Use hard room exclusivity."}
        else:
            response = {"root_cause": "Room collision", "action_type": "REPAIR_SCHEDULE",
                        "target_entity": "NB-601", "constraint_codes": ["HC-01"],
                        "reasoning": "Move one entry to another room.", "confidence": 0.9,
                        "recommended_parameters": {}}
        return {"status": "SUCCESS", "text": json.dumps(response), "model": "synthetic-test",
                "latency_ms": 1, "tokens": 1}

    monkeypatch.setattr(gemini_system2, "generate_content", synthetic_gemini_response)
    # 1. Candidate initial schedule with an intentional physical clash
    raw_schedule = [
        {"id": "e1", "day": "WED", "period": 3, "room": "NB-601", "section": "II AIML-A", "subject": "DS", "faculty": "Dr. Rao", "enrollment": 50, "is_lab": False},
        {"id": "e2", "day": "WED", "period": 3, "room": "NB-601", "section": "II AIML-C", "subject": "DMS", "faculty": "Dr. Sharma", "enrollment": 50, "is_lab": False},
        {"id": "e3", "day": "WED", "period": 4, "room": "NB-602", "section": "II AIML-A", "subject": "AI", "faculty": "Dr. Suresh", "enrollment": 50, "is_lab": False},
    ]

    checker = ConflictChecker()
    initial_report = checker.detect(raw_schedule)
    assert initial_report.total_hard_violations > 0  # e1 and e2 clash in NB-601

    # 2. Invoke Gemini System 2 for cognitive clash audit
    gemini_audit = await gemini_system2.audit_schedule_clashes(
        conflicts=[{"room": "NB-601", "day": "WED", "period": 3, "sections": ["II AIML-A", "II AIML-C"]}]
    )
    assert "clash_summary" in gemini_audit or "highest_severity_clashes" in gemini_audit

    # 3. EnhancedAgentService LangGraph cognitive parse
    state = AgentWorkflowState(
        session_id="session-gemini-test-1",
        user_intent="Resolve room collision in NB-601 between II AIML-A and II AIML-C on Wednesday Period 3"
    )
    parsed = await EnhancedAgentService._cognitive_parse_node(state)
    assert parsed["parsed_action"]["type"] is not None

    # 4. Deterministic CP-SAT interval repair
    available_rooms = [
        {"id": 1, "code": "NB-601", "room_type": "classroom", "capacity": 70},
        {"id": 2, "code": "NB-602", "room_type": "classroom", "capacity": 70},
        {"id": 3, "code": "NB-603", "room_type": "classroom", "capacity": 70},
    ]

    repair_res = CPSATSolver.solve_lns_repair(
        current_entries=raw_schedule,
        unfrozen_slot_ids={"e2"},
        available_rooms=available_rooms,
        time_slots=[
            {"id": 1, "day": "WED", "period": 3, "is_blocked": False},
            {"id": 2, "day": "WED", "period": 4, "is_blocked": False},
        ],
        timeout_seconds=4.0
    )

    # This integration fixture has no exact curriculum demand or approved
    # policy snapshot. It can prove the solver found a zero-clash candidate,
    # but the acceptance gate must correctly report NOT_EVALUATED.
    assert repair_res["status"] == "NOT_EVALUATED"
    assert repair_res["candidate_status"] in ("OPTIMAL", "FEASIBLE")
    assert repair_res["accepted"] is False
    assert repair_res["validation_status"] == "NOT_EVALUATED"
    final_schedule = repair_res["entries"]

    # 5. Verify the collision detector on this candidate (the full acceptance
    # matrix remains NOT_EVALUATED without exact demand and policy evidence).
    final_report = checker.detect(final_schedule)
    assert final_report.total_hard_violations == 0
    assert final_report.physical_room_clashes == 0
    assert final_report.faculty_clashes == 0
