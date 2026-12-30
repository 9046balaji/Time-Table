"""
backend/app/services/react_solver_agent.py
ReAct (Reasoning + Acting) and Reflexion Solver Agent for Autonomous Timetable Scheduling.

Executes a disciplined Thought -> Action -> Observation cognitive cycle:
- Consults Episodic Memory for historical conflict signatures and failure critiques.
- Reasons explicitly about hard constraints (HC-01 to HC-15) and statutory policies.
- Selects and executes targeted solver tools (Room Availability, Faculty Checks, Bounded LNS Repair).
- Performs verbal Reflexion on unexpected failures or constraint breaches, persisting lessons to episodic memory.
- Enforces an absolute zero-clash verification gate via ConflictChecker before completing any plan.
"""

import logging
import uuid
from enum import Enum
from typing import Dict, List, Any, Optional, Set, Tuple
from pydantic import BaseModel, Field

from backend.solver.conflict_checker import ConflictChecker, ClashReport, faculty_identity_key
from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
from app.services.episodic_memory import (
    EpisodicMemoryBuffer,
    EpisodicMemoryRecord,
    get_episodic_memory_buffer,
)

logger = logging.getLogger(__name__)


class ReActActionType(str, Enum):
    RECALL_EPISODIC_MEMORY = "RECALL_EPISODIC_MEMORY"
    EVALUATE_CONFLICT_CORE = "EVALUATE_CONFLICT_CORE"
    QUERY_ROOM_AVAILABILITY = "QUERY_ROOM_AVAILABILITY"
    QUERY_FACULTY_AVAILABILITY = "QUERY_FACULTY_AVAILABILITY"
    EXECUTE_BOUNDED_LNS = "EXECUTE_BOUNDED_LNS"
    DIRECT_SLOT_MUTATION = "DIRECT_SLOT_MUTATION"
    VERIFY_SCHEDULE_INTEGRITY = "VERIFY_SCHEDULE_INTEGRITY"
    REFLEXION_CRITIQUE = "REFLEXION_CRITIQUE"
    FINISH = "FINISH"


class ReActStep(BaseModel):
    step_number: int
    thought: str
    action: ReActActionType
    action_input: Dict[str, Any] = Field(default_factory=dict)
    observation: str
    verbal_critique: Optional[str] = None


from backend.solver.dispatch_outcome import RepairOutcome, measured

class ReActExecutionTrace(RepairOutcome):
    accepted: bool = False
    persistence_status: str = "NOT_ATTEMPTED"
    # A clash-free preview alone never grants authority to persist a repair.
    validation_status: str = "NOT_EVALUATED"
    acceptance_reason: str = "Authoritative repair inputs are required"
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    goal: str
    status: str  # "RESOLVED", "PARTIAL", "FAILED", "MAX_STEPS_EXCEEDED"
    steps: List[ReActStep] = Field(default_factory=list)
    initial_violations: int = 0
    final_violations: int = 0
    repaired_entries: List[Dict[str, Any]] = Field(default_factory=list)
    lessons_persisted: List[str] = Field(default_factory=list)
    runtime_ms: float = 0.0


class ReActTimetableAgent:
    """
    Autonomous ReAct (Reasoning + Acting) + Reflexion Agent for Timetable Repair.
    Integrates System 1 memory recall, tool invocation, and CP-SAT bounded repair.
    """

    DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    PERIODS = tuple(range(1, 9))

    def __init__(
        self,
        memory_buffer: Optional[EpisodicMemoryBuffer] = None,
        *,
        operating_days: Optional[Tuple[str, ...]] = None,
        max_period: Optional[int] = None,
        allow_dynamic_calendar: bool = True,
    ):
        self.memory = memory_buffer or get_episodic_memory_buffer()
        self.operating_days = tuple(str(d).upper() for d in operating_days) if operating_days else self.DAYS
        self.max_period = int(max_period) if max_period is not None and int(max_period) >= 1 else 8
        self.checker = ConflictChecker(
            operating_days=self.operating_days,
            max_period=self.max_period,
            allow_dynamic_calendar=allow_dynamic_calendar,
        )

    @measured("REACT")
    def solve_disrupted_schedule(
        self,
        disrupted_slot: Dict[str, Any],
        current_schedule: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        max_steps: int = 8,
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        required_demand: Optional[Dict[Any, Any]] = None,
        acceptance_context: Optional[Dict[str, Any]] = None,
    ) -> ReActExecutionTrace:
        """
        Executes the autonomous ReAct cycle to repair the schedule.
        """
        import time
        t_start = time.monotonic()

        # A multi-entry caller shares one deadline. Avoid starting another
        # full-schedule audit if only the return/validation reserve remains.
        remaining = (acceptance_context or {}).get("deadline_monotonic", float("inf")) - t_start
        initial_report = self.checker.detect(current_schedule) if remaining > 1.0 else None
        trace = ReActExecutionTrace(
            goal=f"Repair disruption for slot {disrupted_slot.get('id', 'unknown')} ({disrupted_slot.get('subject', 'subject')})",
            status="IN_PROGRESS",
            initial_violations=initial_report.total_hard_violations if initial_report is not None else 0,
            repaired_entries=list(current_schedule),
        )

        # Reserve time for the final independent check and returning the trace.
        deadline = (acceptance_context or {}).get("deadline_monotonic", float("inf"))
        if deadline != float("inf"):
            deadline -= min(0.6, max(0.0, deadline - t_start) * 0.15)
        def expired():
            return time.monotonic() >= deadline
        def timed_out():
            trace.status = trace.validation_status = "NOT_EVALUATED"
            trace.acceptance_reason = "Repair deadline expired"
            trace.repaired_entries = list(current_schedule)
            trace.runtime_ms = (time.monotonic() - t_start) * 1000
            return trace
        if initial_report is None or expired():
            return timed_out()
        working_schedule = [dict(e) for e in current_schedule]
        slot_id = str(disrupted_slot.get("id", ""))
        conflict_type = str(disrupted_slot.get("clash_type") or "ROOM_CLASH")
        locked = {str(x) for x in (acceptance_context or {}).get("locked_entry_ids", ())}
        scoped = any(value is not None for value in (time_slots, required_demand, acceptance_context))
        if scoped and not (time_slots and required_demand and acceptance_context):
            trace.status = "NOT_EVALUATED"
            trace.final_violations = trace.initial_violations
            trace.runtime_ms = (time.monotonic() - t_start) * 1000.0
            return trace

        if scoped and acceptance_context is not None and acceptance_context.get("unavailable_rooms"):
            from backend.solver.repair_pipeline import RepairInputs
            repair = RepairInputs(time_slots,required_demand,acceptance_context).outage(current_schedule,available_rooms)
            if repair is not None:
                trace.accepted = bool(repair.get("accepted"))
                trace.status = "RESOLVED" if trace.accepted else repair["status"]
                trace.validation_status = repair.get("validation_status","NOT_EVALUATED")
                trace.acceptance_reason = repair.get("acceptance_reason") or trace.validation_status
                trace.repaired_entries = repair["entries"]
                trace.actual_executed_solver = repair.get("actual_executed_solver")
                trace.fallback_reason = "ROOM_OUTAGE"
                trace.runtime_ms = (time.monotonic()-t_start)*1000
                return trace

        def valid_candidate(entries: List[Dict[str, Any]]) -> bool:
            if not scoped:
                return True  # preview only, validation_status remains NOT_EVALUATED
            from backend.solver.repair_pipeline import RepairInputs
            result = RepairInputs(time_slots, required_demand, acceptance_context).check(current_schedule, entries)
            trace.validation_status = result["status"]
            trace.acceptance_reason = result["reason"]
            return not expired() and result["status"] == "VALIDATED"

        # Step 1: Recall past lessons and reflections from Episodic Memory
        prior_guidance = self.memory.synthesize_guidance_prompt(conflict_type, disrupted_slot)
        step1 = ReActStep(
            step_number=1,
            thought=f"I must resolve {conflict_type} for slot {slot_id}. First, recall episodic reflections to avoid repeating past scheduling mistakes.",
            action=ReActActionType.RECALL_EPISODIC_MEMORY,
            action_input={"conflict_type": conflict_type, "slot": disrupted_slot},
            observation=prior_guidance,
        )
        trace.steps.append(step1)

        # Main ReAct loop
        current_step_num = 2
        resolved = False

        while current_step_num <= max_steps and not resolved:
            if expired(): return timed_out()
            # Analyze current conflict status
            check = self.checker.detect(working_schedule)
            if check.is_valid and valid_candidate(working_schedule):
                # Schedule is already valid!
                finish_step = ReActStep(
                    step_number=current_step_num,
                    thought="No measured clashes. Check validation status before using this candidate.",
                    action=ReActActionType.FINISH,
                    action_input={"violations": 0},
                    observation="Schedule verified valid with 0 hard constraint violations.",
                )
                trace.steps.append(finish_step)
                trace.status = "RESOLVED"
                trace.final_violations = 0
                trace.repaired_entries = working_schedule
                resolved = True
                break

            # If room clash, query free rooms matching requirements
            if "ROOM" in conflict_type.upper() or check.room_clashes > 0:
                day = str(disrupted_slot.get("day", "MON")).upper()
                period = int(disrupted_slot.get("period", 1))
                is_lab = bool(disrupted_slot.get("is_lab") or "LAB" in str(disrupted_slot.get("subject", "")).upper())
                min_cap = int(disrupted_slot.get("enrollment") or 60)

                # Find candidate free rooms at that day and period
                occupied_rooms = {
                    str(e.get("room") or e.get("roomCode", "")).upper()
                    for e in working_schedule
                    if str(e.get("day", "")).upper() == day and int(e.get("period", 1)) == period
                }

                candidate_rooms = []
                for r in available_rooms:
                    if expired(): return timed_out()
                    r_code = str(r.get("code") or r.get("roomCode", "")).upper()
                    if r_code in ConflictChecker.IGNORED_ROOM_CODES or r_code in occupied_rooms:
                        continue
                    r_cap = int(r.get("capacity", 70))
                    r_type = str(r.get("room_type") or r.get("type", "CLASSROOM")).upper()

                    # Type check: lab vs classroom
                    if is_lab and "LAB" not in r_type:
                        continue
                    if not is_lab and "LAB" in r_type and "TUT" not in str(disrupted_slot.get("subject", "")).upper():
                        continue
                    if r_cap >= min_cap:
                        candidate_rooms.append(r_code)

                step_thought = (
                    f"Identified room conflict on {day} Period {period}. "
                    f"Occupied rooms: {len(occupied_rooms)}. Candidate free suitable rooms: {candidate_rooms[:4]}."
                )
                step_obs = f"Found {len(candidate_rooms)} candidate rooms: {candidate_rooms[:4]}"
                trace.steps.append(ReActStep(
                    step_number=current_step_num,
                    thought=step_thought,
                    action=ReActActionType.QUERY_ROOM_AVAILABILITY,
                    action_input={"day": day, "period": period, "is_lab": is_lab, "min_cap": min_cap},
                    observation=step_obs,
                ))
                current_step_num += 1

                if candidate_rooms and slot_id not in locked:
                    best_room = candidate_rooms[0]
                    # Apply candidate room swap
                    step_thought = f"Assigning candidate room {best_room} to slot {slot_id} and checking validity."
                    # Mutate working schedule
                    for entry in working_schedule:
                        if str(entry.get("id", "")) == slot_id:
                            entry["room"] = best_room
                            entry["roomCode"] = best_room

                    # Verify integrity
                    post_swap_report = self.checker.detect(working_schedule)
                    if post_swap_report.is_valid and valid_candidate(working_schedule):
                        obs = f"Room swap to {best_room} completely resolved all clashes (violations: 0)."
                        trace.steps.append(ReActStep(
                            step_number=current_step_num,
                            thought=step_thought,
                            action=ReActActionType.DIRECT_SLOT_MUTATION,
                            action_input={"target_room": best_room},
                            observation=obs,
                        ))
                        # Persist successful experience
                        self._persist_reflexion(
                            conflict_type=conflict_type,
                            slot=disrupted_slot,
                            action="DIRECT_ROOM_SWAP",
                            params={"target_room": best_room},
                            success=True,
                            before_count=initial_report.total_hard_violations,
                            after_count=0,
                            critique=f"Successfully resolved room collision by swapping to free room {best_room} with matching capacity.",
                            rule="Direct room swap to same-tier classroom resolves single-venue clashes instantaneously.",
                        )
                        resolved = True
                        trace.status = "RESOLVED"
                        trace.final_violations = 0
                        trace.repaired_entries = working_schedule
                        break
                    else:
                        critique_text = (
                            f"Room swap to {best_room} did not fully resolve clashes (violations remaining: {post_swap_report.total_hard_violations}). "
                            "Will escalate to Bounded Learned LNS Repair."
                        )
                        trace.steps.append(ReActStep(
                            step_number=current_step_num,
                            thought=step_thought,
                            action=ReActActionType.DIRECT_SLOT_MUTATION,
                            action_input={"target_room": best_room},
                            observation=f"Remaining violations: {post_swap_report.total_hard_violations}",
                            verbal_critique=critique_text,
                        ))
                        current_step_num += 1
                        if scoped:
                            working_schedule = [dict(e) for e in current_schedule]

            # Escalate to Learned LNS bounded local repair
            step_thought = "Escalating to CP-SAT Learned Bounded LNS Repair. Freezing 95%+ background schedule."
            unfrozen = {slot_id}
            # Add clashing entries if any to unfrozen set
            for d in check.details:
                if expired(): return timed_out()
                for e in working_schedule:
                    if (str(e.get("day", "")).upper() == d.day and
                            int(e.get("period", 1)) == d.period and
                            len(unfrozen) < 6):
                        e_sec = str(e.get("section") or "")
                        if e_sec in (d.section_a, d.section_b):
                            unfrozen.add(str(e.get("id", "")))

            from backend.solver.repair_pipeline import RepairInputs
            lns_res = (RepairInputs(time_slots, required_demand, acceptance_context).propose(
                working_schedule, unfrozen - locked, available_rooms, deadline_monotonic=deadline
            ) if scoped else LearnedLNSRepairSolver.solve_bounded_local_repair(
                all_entries=working_schedule,
                unfrozen_slot_ids=unfrozen - locked,
                available_rooms=available_rooms,
                time_slots=time_slots,
                required_demand=required_demand,
                acceptance_context=acceptance_context,
                max_practical_periods=(acceptance_context or {}).get("max_practical_periods"),
                timeout_seconds=min(4.0, deadline - time.monotonic()),
                max_displacement_radius=3,
            ))

            status = lns_res.get("status", "FAILED")
            if LearnedLNSRepairSolver.is_accepted_repair(lns_res):
                candidate_entries = lns_res.get("entries", working_schedule)
                lns_check = self.checker.detect(candidate_entries)
                if lns_check.is_valid and valid_candidate(candidate_entries):
                    working_schedule = candidate_entries
                    trace.steps.append(ReActStep(
                        step_number=current_step_num,
                        thought="CP-SAT Bounded LNS returned a mathematically feasible solution.",
                        action=ReActActionType.EXECUTE_BOUNDED_LNS,
                        action_input={"unfrozen_count": len(unfrozen), "status": status},
                        observation=f"LNS repair succeeded with 0 clashes. Moved entries: {lns_res.get('moved_count', 0)}.",
                    ))
                    self._persist_reflexion(
                        conflict_type=conflict_type,
                        slot=disrupted_slot,
                        action="EXECUTE_BOUNDED_LNS",
                        params={"unfrozen_ids": list(unfrozen)},
                        success=True,
                        before_count=initial_report.total_hard_violations,
                        after_count=0,
                        critique="Learned LNS bounded repair re-routed clashing cohort without causing ripple cascades.",
                        rule="Bounded LNS with displacement radius <= 3 isolates repairs to local cohort neighborhoods.",
                    )
                    trace.status = "RESOLVED"
                    trace.final_violations = 0
                    trace.repaired_entries = working_schedule
                    resolved = True
                    break
                else:
                    critique_text = f"CP-SAT solver produced a solution with {lns_check.total_hard_violations} lingering violations."
                    trace.steps.append(ReActStep(
                        step_number=current_step_num,
                        thought="LNS solution had remaining violations.",
                        action=ReActActionType.EXECUTE_BOUNDED_LNS,
                        action_input={"unfrozen_count": len(unfrozen)},
                        observation=f"LNS produced {lns_check.total_hard_violations} residual violations.",
                        verbal_critique=critique_text,
                    ))
                    self._persist_reflexion(
                        conflict_type=conflict_type,
                        slot=disrupted_slot,
                        action="EXECUTE_BOUNDED_LNS",
                        params={"unfrozen_ids": list(unfrozen)},
                        success=False,
                        before_count=check.total_hard_violations,
                        after_count=lns_check.total_hard_violations,
                        critique=critique_text,
                        rule="When LNS leaves residual violations, widen candidate room availability or expand unfrozen cohort.",
                    )
            else:
                if status in ("OPTIMAL", "FEASIBLE"):
                    validation_status = lns_res.get("validation_status", "NOT_EVALUATED")
                    reason = lns_res.get("acceptance_reason") or "Independent acceptance evidence was not provided."
                    critique_text = (
                        f"CP-SAT produced a {status} candidate, but it was not accepted "
                        f"(validation={validation_status}): {reason}"
                    )
                else:
                    critique_text = f"CP-SAT LNS returned {status}. No feasible local candidate was established."
                trace.steps.append(ReActStep(
                    step_number=current_step_num,
                    thought="Bounded LNS did not produce an independently accepted repair.",
                    action=ReActActionType.EXECUTE_BOUNDED_LNS,
                    action_input={
                        "status": status,
                        "validation_status": lns_res.get("validation_status", "NOT_EVALUATED"),
                    },
                    observation=critique_text,
                    verbal_critique=critique_text,
                ))
                self._persist_reflexion(
                    conflict_type=conflict_type,
                    slot=disrupted_slot,
                    action="EXECUTE_BOUNDED_LNS",
                    params={"status": status},
                    success=False,
                    before_count=check.total_hard_violations,
                    after_count=check.total_hard_violations,
                    critique=critique_text,
                    rule="Over-constrained slots require faculty or day rescheduling rather than pure venue swap.",
                )

            current_step_num += 1

        if expired(): return timed_out()
        final_check = self.checker.detect(working_schedule)
        trace.final_violations = final_check.total_hard_violations
        trace.runtime_ms = (time.monotonic() - t_start) * 1000.0

        if not resolved:
            trace.status = "MAX_STEPS_EXCEEDED" if current_step_num > max_steps else "FAILED"
            if scoped and trace.validation_status == "NOT_EVALUATED":
                trace.status = "NOT_EVALUATED"

        return trace

    async def solve_disrupted_schedule_async(
        self,
        disrupted_slot: Dict[str, Any],
        current_schedule: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        max_steps: int = 8,
        use_gemini: bool = True,
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        required_demand: Optional[Dict[Any, Any]] = None,
        acceptance_context: Optional[Dict[str, Any]] = None,
    ) -> ReActExecutionTrace:
        """
        Asynchronous variant of ReAct solver augmented with Google Gemini System 2
        for cognitive thought generation and optimal room/slot selection.
        """
        # Execute base deterministic ReAct steps
        trace = self.solve_disrupted_schedule(
            disrupted_slot, current_schedule, available_rooms, max_steps,
            time_slots=time_slots, required_demand=required_demand, acceptance_context=acceptance_context,
        )

        # If Gemini is enabled, perform post-resolution cognitive audit and reflexion synthesis
        if use_gemini and time_slots is None and required_demand is None and acceptance_context is None:
            try:
                from app.services.gemini_service import gemini_system2
                if gemini_system2.is_available:
                    gemini_analysis = await gemini_system2.reason_disruption(
                        f"Resolved disruption for slot {disrupted_slot.get('id')} ({disrupted_slot.get('section')}, {disrupted_slot.get('subject')}). Final violations: {trace.final_violations}."
                    )
                    trace.steps.append(ReActStep(
                        step_number=len(trace.steps) + 1,
                        thought="System 2 Gemini cognitive audit completed.",
                        action=ReActActionType.DIRECT_SLOT_MUTATION,
                        action_input={"system_2_status": "CONFIRMED"},
                        observation=f"Gemini reasoning: {gemini_analysis.get('reasoning', 'Schedule compliant')}",
                    ))
            except Exception as e:
                logger.debug(f"Gemini async step skipped: {e}")

        return trace

    def _persist_reflexion(
        self,
        conflict_type: str,
        slot: Dict[str, Any],
        action: str,
        params: Dict[str, Any],
        success: bool,
        before_count: int,
        after_count: int,
        critique: str,
        rule: str,
    ) -> None:
        """Helper to create and persist an episodic memory record with verbal critique."""
        try:
            record = EpisodicMemoryRecord(
                conflict_type=conflict_type,
                signature=f"{slot.get('day', '')}_{slot.get('period', '')}_{slot.get('room', '')}_{slot.get('section', '')}",
                disrupted_slot=slot,
                attempted_action=action,
                action_parameters=params,
                success=success,
                clash_count_before=before_count,
                clash_count_after=after_count,
                verbal_critique=critique,
                generalized_rule=rule,
                context_tags=[str(slot.get("section", "")), str(slot.get("room", "")), conflict_type.lower()]
            )
            self.memory.record_experience(record)
        except Exception as e:
            logger.warning(f"Could not persist reflexion record: {e}")
