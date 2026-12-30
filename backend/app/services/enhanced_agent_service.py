import logging
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field
try:
    from langgraph.graph import StateGraph, END
    LANGGRAPH_AVAILABLE = True
except ImportError:
    LANGGRAPH_AVAILABLE = False
    StateGraph = None
    END = None

logger = logging.getLogger(__name__)


class AgentWorkflowState(BaseModel):
    session_id: str
    user_intent: str
    parsed_action: Optional[Dict[str, Any]] = None
    audit_results: Dict[str, Any] = Field(default_factory=dict)
    repair_candidate: Optional[List[Dict[str, Any]]] = None
    consensus_status: str = "PENDING"
    publication_authorized: bool = False


class EnhancedAgentService:
    """
    Agent 13: Enhanced Agent Service from Future State Blueprint §2.
    Builds resilient, cyclic LangGraph workflows with dual-speed cognitive routing:
    - Tier 2: Fast Local Laya System 1 Model (33ms GPU)
    - Tier 3: Deep System 2 LLM Fallback (Gemini / Claude)
    """

    @classmethod
    def build_resilient_workflow(cls):
        """Constructs and compiles the cyclic multi-agent state graph."""
        if not LANGGRAPH_AVAILABLE or StateGraph is None or END is None:
            return None

        workflow = StateGraph(AgentWorkflowState)

        # Register graph nodes
        workflow.add_node("cognitive_parse", cls._cognitive_parse_node)
        workflow.add_node("multi_agent_audit", cls._audit_node)
        workflow.add_node("cp_sat_repair", cls._repair_node)
        workflow.add_node("consensus_vote", cls._consensus_node)

        # Graph control flow & conditional routing
        workflow.set_entry_point("cognitive_parse")
        workflow.add_edge("cognitive_parse", "multi_agent_audit")
        workflow.add_conditional_edges(
            "multi_agent_audit",
            lambda state: "consensus_vote" if state.audit_results.get("passed", False) else "cp_sat_repair"
        )
        # A missing solver input cannot be repaired by repeating the same audit.
        workflow.add_conditional_edges(
            "cp_sat_repair",
            lambda state: "multi_agent_audit" if state.consensus_status == "PENDING" else END,
        )
        workflow.add_edge("consensus_vote", END)

        return workflow.compile()

    @classmethod
    async def _cognitive_parse_node(cls, state: AgentWorkflowState) -> Dict[str, Any]:
        """Classifies intent using local Laya System 1 or System 2 fallback."""
        intent = state.user_intent
        try:
            from app.services.laya_service import laya_engine
            if laya_engine and laya_engine.is_available:
                classified = laya_engine.classify_intent(intent)
                if classified.get("confidence", 0) >= 0.70:
                    return {
                        "parsed_action": {
                            "type": classified.get("action", "RESOLVE_CLASH"),
                            "confidence": classified.get("confidence"),
                            "engine": "laya_system_1"
                        }
                    }
        except Exception as e:
            logger.debug(f"Laya engine bypass: {e}")

        # Tier 3 System 2 Fallback with Gemini
        try:
            from app.services.gemini_service import gemini_system2
            if gemini_system2.is_available:
                gemini_res = await gemini_system2.reason_disruption(intent)
                return {
                    "parsed_action": {
                        "type": gemini_res.get("action_type", "RELOCATE_OR_REPAIR"),
                        "target_entity": gemini_res.get("target_entity", "GENERAL"),
                        "constraint_codes": gemini_res.get("constraint_codes", ["HC-01"]),
                        "reasoning": gemini_res.get("reasoning", ""),
                        "confidence": gemini_res.get("confidence", 0.85),
                        "engine": f"gemini_system_2 ({gemini_res.get('model', 'gemini-3.5-flash')})"
                    }
                }
        except Exception as e:
            logger.debug(f"Gemini System 2 fallback error: {e}")

        return {
            "parsed_action": {
                "type": "RELOCATE_OR_REPAIR",
                "intent_summary": intent,
                "engine": "system_2_fallback"
            }
        }

    @classmethod
    async def _audit_node(cls, state: AgentWorkflowState) -> Dict[str, Any]:
        """Reuse the scheduler's veto screen without claiming a full agent vote."""
        if not state.repair_candidate:
            return {"audit_results": {"passed": False, "status": "NO_CANDIDATE", "audited_by": []}}
        from app.services.multi_agent_scheduler import ValidatorAgent

        vote = ValidatorAgent.cast_vote(state.repair_candidate)
        return {"audit_results": {
            "passed": vote.vote == "APPROVE",
            "status": "CONFLICT_SCREEN",
            "audited_by": [ValidatorAgent.AGENT_NAME],
            "total_vetoes": int(vote.vote != "APPROVE"),
        }}

    @classmethod
    async def _repair_node(cls, state: AgentWorkflowState) -> Dict[str, Any]:
        """Preserve the candidate until scoped solver inputs are available."""
        return {"consensus_status": "REPAIR_REQUIRED" if state.repair_candidate else "NOT_EVALUATED"}

    @classmethod
    async def _consensus_node(cls, state: AgentWorkflowState) -> Dict[str, Any]:
        """A single conflict screen cannot establish consensus."""
        ready = bool(state.repair_candidate) and state.audit_results.get("passed") is True
        return {"consensus_status": "REVIEW_REQUIRED" if ready else "NOT_EVALUATED",
                "publication_authorized": False}

    @classmethod
    async def execute_intent_graph(cls, session_id: str, user_intent: str) -> Dict[str, Any]:
        """Executes the state machine for a user intent."""
        compiled = cls.build_resilient_workflow()
        if compiled:
            initial_state = AgentWorkflowState(session_id=session_id, user_intent=user_intent)
            result = await compiled.ainvoke(initial_state)
            return dict(result)

        # Keep the intent simulation clearly separate from approval evidence.
        return {
            "session_id": session_id,
            "user_intent": user_intent,
            "parsed_action": {"type": "RELOCATE", "engine": "simulation"},
            "audit_results": {"passed": False, "status": "NO_CANDIDATE", "audited_by": []},
            "consensus_status": "NOT_EVALUATED",
            "publication_authorized": False,
        }
