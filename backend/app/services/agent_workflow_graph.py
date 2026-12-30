"""
backend/app/services/agent_workflow_graph.py
LangGraph-inspired in-process state machine for timetable disruption and repair.

Implements the in-memory candidate-processing graph used by the durable
workflow service:
[OBSERVE] -> [ORIENT] -> [REACT_SOLVE] -> (if complex) [GOT_ARBITRATE] -> (if needed) [RL_ALNS_OPTIMIZE]
    -> [CONSENSUS_AUDIT] -> [APPROVAL_GATE] -> [FINAL_VALIDATION] -> [COMPLETED]

The graph itself does not persist checkpoints or timetable rows. The durable
workflow service snapshots and approves candidates in PostgreSQL, runs this
graph for final candidate validation, and then applies the repair in the same
transaction as its durable outcome event.

Features:
- Volatile in-memory checkpoints for pause/resume within this graph instance.
- Human-in-the-Loop breakpoint interrupts at APPROVAL_GATE for high-risk modifications.
- Multi-tier solver fallback (System 1 Episodic Memory -> ReAct -> GoT -> RL-ALNS).
- ConflictChecker candidate validation; persistence is owned by the durable service.
"""

import copy
import logging
import uuid
import time
from enum import Enum
from typing import Dict, List, Any, Optional, Set, Tuple
from pydantic import BaseModel, Field

from backend.solver.conflict_checker import ConflictChecker, ClashReport
from app.services.episodic_memory import get_episodic_memory_buffer, EpisodicMemoryBuffer
from app.services.react_solver_agent import ReActTimetableAgent, ReActExecutionTrace
from app.services.graph_of_thoughts_arbiter import GraphOfThoughtsArbiter, GoTExecutionSummary
from backend.solver.adaptive_lns_rl import RLAdaptiveLNS

logger = logging.getLogger(__name__)


class WorkflowPhase(str, Enum):
    OBSERVE = "OBSERVE"
    ORIENT = "ORIENT"
    REACT_SOLVE = "REACT_SOLVE"
    GOT_ARBITRATE = "GOT_ARBITRATE"
    RL_ALNS_OPTIMIZE = "RL_ALNS_OPTIMIZE"
    CONSENSUS_AUDIT = "CONSENSUS_AUDIT"
    APPROVAL_GATE = "APPROVAL_GATE"
    FINAL_VALIDATION = "FINAL_VALIDATION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class WorkflowState(BaseModel):
    workflow_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    phase: WorkflowPhase = WorkflowPhase.OBSERVE
    current_schedule: List[Dict[str, Any]] = Field(default_factory=list)
    disrupted_slot: Dict[str, Any] = Field(default_factory=dict)
    available_rooms: List[Dict[str, Any]] = Field(default_factory=list)
    hard_violations: int = 0
    episodic_guidance: str = ""
    audit_logs: List[str] = Field(default_factory=list)
    repaired_schedule: List[Dict[str, Any]] = Field(default_factory=list)
    is_interrupted: bool = False
    requires_human_approval: bool = False
    human_decision: Optional[str] = None  # "APPROVED", "REJECTED"
    checkpoint_history: List[Dict[str, Any]] = Field(default_factory=list)
    completion_status: str = "IN_PROGRESS"
    persistence_status: str = "NOT_ATTEMPTED"
    total_runtime_ms: float = 0.0


class TimetableAgentWorkflowGraph:
    """
    In-memory candidate-processing graph used by durable and experimental flows.

    This class keeps only volatile internal checkpoints and never writes
    database rows. The production durable checkpoint route calls it after
    persisted approval, then delegates accepted repair persistence and the
    durable outcome event to ``agent_workflow_store`` in one transaction.
    """

    _checkpoints: Dict[str, WorkflowState] = {}

    def __init__(self, memory_buffer: Optional[EpisodicMemoryBuffer] = None, *, repair_inputs=None):
        self.repair_inputs = repair_inputs
        self.checker = ConflictChecker()
        self.memory = memory_buffer or get_episodic_memory_buffer()
        self.react_agent = ReActTimetableAgent(memory_buffer=self.memory)
        self.got_arbiter = GraphOfThoughtsArbiter()
        self.rl_alns = RLAdaptiveLNS(checker=self.checker)

    def _save_checkpoint(self, state: WorkflowState) -> None:
        """Stores a volatile snapshot for same-process workflow resumption."""
        snapshot = {
            "timestamp": time.time(),
            "phase": state.phase.value,
            "violations": state.hard_violations,
            "is_interrupted": state.is_interrupted,
            "requires_approval": state.requires_human_approval,
            "human_decision": state.human_decision
        }
        state.checkpoint_history.append(snapshot)
        self._checkpoints[state.workflow_id] = copy.deepcopy(state)

    def step_observe(self, state: WorkflowState) -> WorkflowState:
        """Node 1: Evaluates ground-truth clashes."""
        report: ClashReport = self.checker.detect(state.current_schedule)
        state.hard_violations = report.total_hard_violations
        log_msg = f"[OBSERVE] Analyzed schedule: {report.total_hard_violations} hard clashes detected."
        state.audit_logs.append(log_msg)

        if report.total_hard_violations == 0:
            state.repaired_schedule = list(state.current_schedule)
            state.phase = WorkflowPhase.CONSENSUS_AUDIT
        else:
            state.phase = WorkflowPhase.ORIENT
        return state

    def step_orient(self, state: WorkflowState) -> WorkflowState:
        """Node 2: Recalls relevant episodic reflections and injects guidance into repair state."""
        conflict_type = str(state.disrupted_slot.get("clash_type") or "ROOM_CLASH")
        guidance = self.memory.synthesize_guidance_prompt(conflict_type, state.disrupted_slot) or ""
        state.episodic_guidance = guidance
        if guidance:
            state.disrupted_slot = {**state.disrupted_slot, "episodic_guidance": guidance}
            state.audit_logs.append(f"[ORIENT] Episodic memory recalled guidance for {conflict_type}: {guidance[:160]}")
        else:
            state.audit_logs.append(f"[ORIENT] Episodic memory recalled lessons for {conflict_type}.")
        state.phase = WorkflowPhase.REACT_SOLVE
        return state

    def step_react_solve(self, state: WorkflowState) -> WorkflowState:
        """Node 3: Fast single-step ReAct thought-action-observation repair."""
        trace: ReActExecutionTrace = self.react_agent.solve_disrupted_schedule(
            disrupted_slot=state.disrupted_slot,
            current_schedule=state.current_schedule,
            available_rooms=state.available_rooms,
            max_steps=5,
            **(self.repair_inputs.kwargs() if self.repair_inputs else {}),
        )
        state.audit_logs.append(f"[REACT_SOLVE] ReAct finished with status: {trace.status}. Final violations: {trace.final_violations}")

        if (trace.status == "RESOLVED" and trace.final_violations == 0
                and self._validated(state, trace.repaired_entries)):
            state.repaired_schedule = trace.repaired_entries
            state.hard_violations = 0
            state.phase = WorkflowPhase.CONSENSUS_AUDIT
        else:
            # Escalate to Graph of Thoughts DAG arbitration
            state.phase = WorkflowPhase.GOT_ARBITRATE
        return state

    def _validated(self, state, candidate):
        return bool(self.repair_inputs and candidate and self.repair_inputs.check(
            state.current_schedule, candidate)["status"] == "VALIDATED")

    def step_got_arbitrate(self, state: WorkflowState) -> WorkflowState:
        """Node 4: Graph of Thoughts multi-branch exploration & aggregation."""
        summary: GoTExecutionSummary = self.got_arbiter.search_optimal_got_schedule(
            initial_schedule=state.current_schedule,
            disruptions=[state.disrupted_slot],
            available_rooms=state.available_rooms
        )
        state.audit_logs.append(
            f"[GOT_ARBITRATE] Explored {summary.total_vertices} states. Resolved: {summary.resolved}, Fitness: {summary.optimal_fitness:.1f}"
        )

        if summary.resolved and self._validated(state, summary.repaired_schedule):
            state.repaired_schedule = summary.repaired_schedule
            state.hard_violations = 0
            state.phase = WorkflowPhase.CONSENSUS_AUDIT
        else:
            state.phase = WorkflowPhase.RL_ALNS_OPTIMIZE
        return state

    def step_rl_alns_optimize(self, state: WorkflowState) -> WorkflowState:
        """Node 5: Reinforcement Learning-Guided ALNS with MUS Destroy."""
        res = self.rl_alns.optimize_schedule(
            initial_schedule=state.current_schedule,
            available_rooms=state.available_rooms,
            max_iterations=6,
            **(self.repair_inputs.kwargs() if self.repair_inputs else {}),
        )
        state.audit_logs.append(
            f"[RL_ALNS_OPTIMIZE] Completed {res['iterations_executed']} iterations. Resolved: {res['resolved']}"
        )

        if res["resolved"] and self._validated(state, res["repaired_schedule"]):
            state.repaired_schedule = res["repaired_schedule"]
            state.hard_violations = 0
            state.phase = WorkflowPhase.CONSENSUS_AUDIT
        else:
            state.phase = WorkflowPhase.FAILED
            state.completion_status = "REJECTED" if self.repair_inputs else "NOT_EVALUATED"
        return state

    def step_consensus_audit(self, state: WorkflowState) -> WorkflowState:
        """Node 6: 7-Agent Consensus & Risk Evaluation."""
        candidate = state.repaired_schedule if state.repaired_schedule else state.current_schedule
        
        # Peer Consensus Audit across domain agents
        veto_detected = False
        rejection_reasons = []
        try:
            from app.services.multi_agent_scheduler import (
                SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent, ValidatorAgent
            )
            v_val = ValidatorAgent.cast_vote(candidate)
            v_cur = SectionCurriculumAgent.cast_vote(candidate)
            v_fac = FacultyWorkloadAgent.cast_vote(candidate)
            v_ven = VenueBlockAgent.cast_vote(candidate)

            for vote in (v_val, v_cur, v_fac, v_ven):
                if vote.vote == "REJECT" and vote.has_veto_power:
                    veto_detected = True
                    rejection_reasons.append(f"{vote.agent_name}: {vote.rationale}")

            consensus_summary = f"Validator={v_val.vote}, Curriculum={v_cur.vote}, Faculty={v_fac.vote}, Venue={v_ven.vote}"
        except Exception as exc:
            consensus_summary = f"Degraded audit: {exc}"
            veto_detected = True
            rejection_reasons.append(f"Audit exception: {exc}")

        # Risk assessment: Multi-cohort moves, faculty substitution, or agent vetoes require operator sign-off
        is_faculty_swap = bool(state.disrupted_slot.get("is_faculty_substitute"))
        is_high_risk = is_faculty_swap or veto_detected or (len(state.current_schedule) > 20 and state.hard_violations > 0)

        state.requires_human_approval = is_high_risk
        state.audit_logs.append(
            f"[CONSENSUS_AUDIT] Autonomous peer consensus ({consensus_summary}). Veto Detected: {veto_detected}. Requires Approval: {state.requires_human_approval}"
        )
        if rejection_reasons:
            state.audit_logs.append(f"[CONSENSUS_AUDIT] Objections: {'; '.join(rejection_reasons)}")

        state.phase = WorkflowPhase.APPROVAL_GATE
        return state

    def step_approval_gate(self, state: WorkflowState) -> WorkflowState:
        """Node 7: Human-in-the-Loop breakpoint."""
        if state.requires_human_approval and state.human_decision is None:
            state.is_interrupted = True
            state.audit_logs.append(
                "[APPROVAL_GATE] Pausing for operator sign-off; checkpoint is volatile and process-local."
            )
            return state

        if state.human_decision == "REJECTED":
            state.phase = WorkflowPhase.FAILED
            state.completion_status = "REJECTED_BY_OPERATOR"
            state.is_interrupted = False
            state.audit_logs.append("[APPROVAL_GATE] Operator rejected the proposed schedule repair.")
            return state

        # Auto-approved or Operator Approved
        state.is_interrupted = False
        state.phase = WorkflowPhase.FINAL_VALIDATION
        state.audit_logs.append("[APPROVAL_GATE] Repair plan approved. Proceeding to final validation.")
        return state

    def step_final_validation(self, state: WorkflowState) -> WorkflowState:
        """Node 8: validate the candidate; this in-process graph does not persist it."""
        if self.repair_inputs is None:
            state.phase = WorkflowPhase.FAILED
            state.persistence_status = "NOT_ATTEMPTED"
            state.completion_status = "NOT_EVALUATED"
            return state
        gate = self.repair_inputs.check(state.current_schedule, state.repaired_schedule)
        if gate["status"] != "VALIDATED":
            state.phase = WorkflowPhase.FAILED
            state.persistence_status = "BLOCKED_VALIDATION_FAILED"
            state.completion_status = gate["status"]
            return state
        final_check = self.checker.detect(state.repaired_schedule)
        if state.repaired_schedule and final_check.is_valid:
            state.phase = WorkflowPhase.COMPLETED
            state.completion_status = "VALIDATED_NOT_PERSISTED"
            state.persistence_status = "NOT_ATTEMPTED"
            state.hard_violations = 0
            state.audit_logs.append(
                "[VALIDATE] Final ConflictChecker confirmed zero measured hard clashes. "
                "Candidate remains in memory; no timetable persistence was attempted."
            )
        else:
            state.phase = WorkflowPhase.FAILED
            state.completion_status = "HARD_RULE_VALIDATION_FAILED"
            state.persistence_status = "BLOCKED_VALIDATION_FAILED"
            state.hard_violations = final_check.total_hard_violations
            state.audit_logs.append(
                f"[VALIDATE] Candidate rejected with {len(state.repaired_schedule)} entries, "
                f"{final_check.total_hard_violations} hard clashes and "
                f"{final_check.candidate_coordinate_unevaluated_items + final_check.custom_rule_unevaluated_items} unchecked items."
            )
        return state

    def run(self, initial_state: WorkflowState) -> WorkflowState:
        """
        Executes until an interrupt breakpoint is reached or validation completes.
        """
        t_start = time.time()
        state = initial_state

        while state.phase not in (WorkflowPhase.COMPLETED, WorkflowPhase.FAILED) and not state.is_interrupted:
            self._save_checkpoint(state)

            if state.phase == WorkflowPhase.OBSERVE:
                state = self.step_observe(state)
            elif state.phase == WorkflowPhase.ORIENT:
                state = self.step_orient(state)
            elif state.phase == WorkflowPhase.REACT_SOLVE:
                state = self.step_react_solve(state)
            elif state.phase == WorkflowPhase.GOT_ARBITRATE:
                state = self.step_got_arbitrate(state)
            elif state.phase == WorkflowPhase.RL_ALNS_OPTIMIZE:
                state = self.step_rl_alns_optimize(state)
            elif state.phase == WorkflowPhase.CONSENSUS_AUDIT:
                state = self.step_consensus_audit(state)
            elif state.phase == WorkflowPhase.APPROVAL_GATE:
                state = self.step_approval_gate(state)
            elif state.phase == WorkflowPhase.FINAL_VALIDATION:
                state = self.step_final_validation(state)

        state.total_runtime_ms = (time.time() - t_start) * 1000.0
        self._save_checkpoint(state)
        return state

    def resume_with_human_decision(
        self,
        workflow_id: str,
        decision: str  # "APPROVED" or "REJECTED"
    ) -> WorkflowState:
        """
        Resumes an interrupted workflow from this process's in-memory checkpoint.
        """
        if workflow_id not in self._checkpoints:
            raise ValueError(f"Workflow checkpoint ID '{workflow_id}' not found.")

        normalized_decision = decision.strip().upper()
        if normalized_decision not in {"APPROVED", "REJECTED"}:
            raise ValueError("Human decision must be exactly APPROVED or REJECTED.")

        state = copy.deepcopy(self._checkpoints[workflow_id])
        state.human_decision = normalized_decision
        state.is_interrupted = False
        return self.run(state)
