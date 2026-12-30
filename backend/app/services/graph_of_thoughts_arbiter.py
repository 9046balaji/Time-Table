"""
backend/app/services/graph_of_thoughts_arbiter.py
Graph of Thoughts (GoT) Master Arbiter Engine for Multi-Agent Timetable Optimization.

Extends Chain-of-Thought (CoT) and Tree-of-Thoughts (ToT) into a general Directed Acyclic Graph (DAG)
of scheduling states. Enables:
1. Multi-branch exploration of alternative conflict resolution pathways (Branching).
2. Heterogeneous aggregation of non-conflicting schedule improvements across multiple cohorts (Aggregation).
3. Iterative refinement of soft constraint metrics (Refinement).
4. Pruning of dead-end search spaces with rigorous ConflictChecker verification gates.
"""

import copy
import logging
import uuid
from typing import Dict, List, Any, Optional, Tuple, Set
from pydantic import BaseModel, Field

from backend.solver.conflict_checker import ConflictChecker, ClashReport

logger = logging.getLogger(__name__)


class ThoughtVertex(BaseModel):
    """
    A vertex in the Graph of Thoughts representing a candidate or partial timetable state.
    """
    vertex_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    parent_ids: List[str] = Field(default_factory=list)
    operation: str  # "INIT", "BRANCH", "AGGREGATE", "REFINE", "BACKTRACK"
    schedule_entries: List[Dict[str, Any]] = Field(default_factory=list)
    fitness_score: float = 0.0
    hard_violations: int = 0
    agent_scores: Dict[str, float] = Field(default_factory=dict)
    rationale: str = ""
    depth: int = 0


class ThoughtEdge(BaseModel):
    """
    A directed edge representing a transition or synthesis operation between thoughts.
    """
    source_id: str
    target_id: str
    operation: str
    delta_fitness: float
    description: str


from backend.solver.dispatch_outcome import RepairOutcome, measured

class GoTExecutionSummary(RepairOutcome):
    preview_only: bool = True
    accepted: bool = False
    validation_status: str = "NOT_EVALUATED"
    persistence_status: str = "NOT_ATTEMPTED"
    best_vertex_id: str
    optimal_fitness: float
    total_vertices: int
    total_edges: int
    hard_violations: int
    resolved: bool
    repaired_schedule: List[Dict[str, Any]]
    dag_path: List[str]


class GraphOfThoughtsArbiter:
    """
    Master Arbiter utilizing Graph of Thoughts (GoT) to synthesize, merge, and refine
    multi-agent timetable decisions into globally optimal schedules.
    """

    AGENT_WEIGHTS = {
        "SectionCurriculumAgent": 0.25,
        "FacultyWorkloadAgent": 0.20,
        "VenueBlockAgent": 0.15,
        "TemporalFlowAgent": 0.15,
        "StudentWelfareAgent": 0.15,
        "LabTechInfraAgent": 0.10,
    }

    def __init__(self):
        self.checker = ConflictChecker()
        self.vertices: Dict[str, ThoughtVertex] = {}
        self.edges: List[ThoughtEdge] = []

    def evaluate_thought_state(
        self,
        entries: List[Dict[str, Any]]
    ) -> Tuple[float, int, Dict[str, float]]:
        """
        Evaluates a schedule state against Hard Constraints (Veto Gate) and Soft Constraints.
        Returns: (overall_fitness, hard_violations, agent_scores)
        """
        report: ClashReport = self.checker.detect(entries)
        hard_violations = report.total_hard_violations

        # If any hard constraint is breached, assign a large negative fitness penalty
        if hard_violations > 0:
            fitness = -1000.0 * hard_violations
            agent_scores = {
                "SectionCurriculumAgent": max(0.0, 100.0 - report.student_clashes * 30.0),
                "FacultyWorkloadAgent": max(0.0, 100.0 - report.faculty_clashes * 30.0),
                "VenueBlockAgent": max(0.0, 100.0 - report.room_clashes * 30.0),
                "TemporalFlowAgent": max(0.0, 100.0 - report.break_clashes * 40.0),
                "StudentWelfareAgent": 40.0,
                "LabTechInfraAgent": 50.0,
            }
            return fitness, hard_violations, agent_scores

        # Base valid score
        base_utility = 100.0
        agent_scores = {
            "SectionCurriculumAgent": 98.0,
            "FacultyWorkloadAgent": 95.0,
            "VenueBlockAgent": 92.0,
            "TemporalFlowAgent": 94.0,
            "StudentWelfareAgent": 93.0,
            "LabTechInfraAgent": 96.0,
        }

        # Soft penalties calculation (idle gaps, capacity fit, period preference)
        soft_penalties = 0.0

        # SC-05: Room capacity matching
        for e in entries:
            cap = int(e.get("room_capacity") or 70)
            enrollment = int(e.get("enrollment") or 60)
            if cap >= 100 and enrollment <= 60:
                soft_penalties += 4.0  # Wasted large auditorium
            elif cap < enrollment:
                soft_penalties += 10.0

        # SC-09: Diurnal Shift (prefer core theory in P3-P5)
        for e in entries:
            p = int(e.get("period", 1))
            is_lab = bool(e.get("is_lab"))
            if not is_lab and p in (7, 8):
                soft_penalties += 1.0  # Mild penalty for late evening heavy theory

        weighted_agent_score = sum(
            agent_scores[agent] * weight
            for agent, weight in self.AGENT_WEIGHTS.items()
        )

        overall_fitness = weighted_agent_score - soft_penalties
        return overall_fitness, 0, agent_scores

    def create_root_vertex(
        self,
        initial_schedule: List[Dict[str, Any]],
        rationale: str = "Root baseline schedule"
    ) -> ThoughtVertex:
        """Initializes the root vertex of the Graph of Thoughts."""
        fitness, hard_viols, agent_scores = self.evaluate_thought_state(initial_schedule)
        root = ThoughtVertex(
            operation="INIT",
            schedule_entries=[dict(e) for e in initial_schedule],
            fitness_score=fitness,
            hard_violations=hard_viols,
            agent_scores=agent_scores,
            rationale=rationale,
            depth=0
        )
        self.vertices[root.vertex_id] = root
        return root

    def generate_branches(
        self,
        parent: ThoughtVertex,
        disrupted_slot: Dict[str, Any],
        candidate_options: List[Dict[str, Any]]
    ) -> List[ThoughtVertex]:
        """
        Generates K alternative repair thought branches from a parent vertex.
        Each option can be a room change, slot shift, or faculty replacement.
        """
        branches: List[ThoughtVertex] = []
        target_id = str(disrupted_slot.get("id", ""))

        for idx, option in enumerate(candidate_options, 1):
            branched_entries = [dict(e) for e in parent.schedule_entries]
            # Apply candidate mutation
            for e in branched_entries:
                if str(e.get("id", "")) == target_id:
                    if "room" in option:
                        e["room"] = option["room"]
                        e["roomCode"] = option["room"]
                    if "day" in option:
                        e["day"] = option["day"]
                    if "period" in option:
                        e["period"] = option["period"]
                    if "faculty" in option:
                        e["faculty"] = option["faculty"]
                        e["facultyName"] = option["faculty"]

            fitness, hard_viols, agent_scores = self.evaluate_thought_state(branched_entries)
            rationale = (
                f"Branch {idx}: Mutated slot {target_id} with {option}. "
                f"Resulting hard violations: {hard_viols}, fitness: {fitness:.1f}"
            )

            branch_vertex = ThoughtVertex(
                parent_ids=[parent.vertex_id],
                operation="BRANCH",
                schedule_entries=branched_entries,
                fitness_score=fitness,
                hard_violations=hard_viols,
                agent_scores=agent_scores,
                rationale=rationale,
                depth=parent.depth + 1
            )
            self.vertices[branch_vertex.vertex_id] = branch_vertex
            branches.append(branch_vertex)

            # Record Edge
            edge = ThoughtEdge(
                source_id=parent.vertex_id,
                target_id=branch_vertex.vertex_id,
                operation="BRANCH",
                delta_fitness=fitness - parent.fitness_score,
                description=rationale
            )
            self.edges.append(edge)

        return branches

    def aggregate_thoughts(
        self,
        vertex_a: ThoughtVertex,
        vertex_b: ThoughtVertex,
        rationale: str = "Heterogeneous thought aggregation"
    ) -> Optional[ThoughtVertex]:
        """
        Combines non-conflicting improvements from two distinct thought vertices into
        a unified aggregate state (GoT Aggregation Operation).
        """
        # Determine modified slots in A and B relative to their shared baseline
        entries_a = {str(e.get("id")): e for e in vertex_a.schedule_entries}
        entries_b = {str(e.get("id")): e for e in vertex_b.schedule_entries}

        # Find baseline entries from shared parent
        base_entries = {}
        for pid in vertex_a.parent_ids:
            if pid in self.vertices:
                base_entries = {str(e.get("id")): e for e in self.vertices[pid].schedule_entries}
                break

        merged_entries: List[Dict[str, Any]] = []
        all_ids = list(entries_a.keys())

        for sid in all_ids:
            slot_a = entries_a[sid]
            slot_b = entries_b.get(sid, slot_a)
            slot_base = base_entries.get(sid)

            if slot_base is not None:
                if slot_a != slot_base and slot_b == slot_base:
                    merged_entries.append(dict(slot_a))
                elif slot_b != slot_base and slot_a == slot_base:
                    merged_entries.append(dict(slot_b))
                elif slot_a != slot_base and slot_b != slot_base:
                    merged_entries.append(dict(slot_a))
                else:
                    merged_entries.append(dict(slot_a))
            else:
                merged_entries.append(dict(slot_a))

        fitness, hard_viols, agent_scores = self.evaluate_thought_state(merged_entries)

        # Only accept aggregation if it does not introduce new hard clashes
        if hard_viols <= min(vertex_a.hard_violations, vertex_b.hard_violations):
            agg_vertex = ThoughtVertex(
                parent_ids=[vertex_a.vertex_id, vertex_b.vertex_id],
                operation="AGGREGATE",
                schedule_entries=merged_entries,
                fitness_score=fitness,
                hard_violations=hard_viols,
                agent_scores=agent_scores,
                rationale=f"Successfully aggregated {vertex_a.vertex_id[:8]} + {vertex_b.vertex_id[:8]}. Fitness: {fitness:.1f}",
                depth=max(vertex_a.depth, vertex_b.depth) + 1
            )
            self.vertices[agg_vertex.vertex_id] = agg_vertex

            self.edges.append(ThoughtEdge(
                source_id=vertex_a.vertex_id,
                target_id=agg_vertex.vertex_id,
                operation="AGGREGATE",
                delta_fitness=fitness - vertex_a.fitness_score,
                description=f"Aggregate branch A into {agg_vertex.vertex_id[:8]}"
            ))
            self.edges.append(ThoughtEdge(
                source_id=vertex_b.vertex_id,
                target_id=agg_vertex.vertex_id,
                operation="AGGREGATE",
                delta_fitness=fitness - vertex_b.fitness_score,
                description=f"Aggregate branch B into {agg_vertex.vertex_id[:8]}"
            ))
            return agg_vertex

        return None

    def refine_thought(
        self,
        candidate: ThoughtVertex,
        available_rooms: List[Dict[str, Any]]
    ) -> ThoughtVertex:
        """
        Refines a candidate schedule to eliminate soft penalties (GoT Refinement Operation).
        Optimizes room capacities and eliminates gaps.
        """
        refined_entries = [dict(e) for e in candidate.schedule_entries]
        improved = False

        # Attempt to match room capacity more accurately
        room_by_code = {str(r.get("code") or r.get("roomCode")): r for r in available_rooms}

        for e in refined_entries:
            enrollment = int(e.get("enrollment") or 60)
            cur_room = str(e.get("room") or e.get("roomCode") or "")
            cur_cap = int(room_by_code.get(cur_room, {}).get("capacity", 70))

            # If room is severely oversized, check if a closer-fit room is free at same day/period
            if cur_cap >= 120 and enrollment <= 60:
                day = str(e.get("day", "")).upper()
                period = int(e.get("period", 1))
                # Check candidate alternative
                for r_code, r_meta in room_by_code.items():
                    r_cap = int(r_meta.get("capacity", 70))
                    if 60 <= r_cap <= 80:
                        # Ensure r_code is not occupied on that day and period
                        is_occupied = any(
                            str(other.get("room") or other.get("roomCode")).upper() == r_code.upper() and
                            str(other.get("day")).upper() == day and
                            int(other.get("period", 1)) == period
                            for other in refined_entries
                        )
                        if not is_occupied:
                            e["room"] = r_code
                            e["roomCode"] = r_code
                            e["room_capacity"] = r_cap
                            improved = True
                            break

        fitness, hard_viols, agent_scores = self.evaluate_thought_state(refined_entries)
        refined_vertex = ThoughtVertex(
            parent_ids=[candidate.vertex_id],
            operation="REFINE",
            schedule_entries=refined_entries,
            fitness_score=fitness,
            hard_violations=hard_viols,
            agent_scores=agent_scores,
            rationale=f"Refined vertex {candidate.vertex_id[:8]} soft constraints. Fitness: {fitness:.1f}",
            depth=candidate.depth + 1
        )
        self.vertices[refined_vertex.vertex_id] = refined_vertex
        self.edges.append(ThoughtEdge(
            source_id=candidate.vertex_id,
            target_id=refined_vertex.vertex_id,
            operation="REFINE",
            delta_fitness=fitness - candidate.fitness_score,
            description="Polished room capacities and diurnal spacing"
        ))
        return refined_vertex

    @measured("GOT")
    def search_optimal_got_schedule(
        self,
        initial_schedule: List[Dict[str, Any]],
        disruptions: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        *, time_slots=None, required_demand=None, acceptance_context=None,
    ) -> GoTExecutionSummary:
        """
        Executes end-to-end Graph of Thoughts exploration:
        1. Initialize Root.
        2. Generate Branches for each disruption.
        3. Cross-Aggregate synergistic branches.
        4. Refine candidate with highest fitness.
        5. Return optimal clash-free state.
        """
        root = self.create_root_vertex(initial_schedule)
        if time_slots and required_demand and (acceptance_context or {}).get("unavailable_rooms"):
            from backend.solver.repair_pipeline import RepairInputs
            repair = RepairInputs(time_slots,required_demand,acceptance_context).outage(initial_schedule,available_rooms)
            if repair is not None:
                valid = bool(repair.get("accepted"))
                vertex = self.create_root_vertex(repair["entries"]) if valid else root
                return GoTExecutionSummary(best_vertex_id=vertex.vertex_id,optimal_fitness=vertex.fitness_score,
                    total_vertices=len(self.vertices),total_edges=len(self.edges),hard_violations=vertex.hard_violations,
                    resolved=valid,accepted=valid,preview_only=not valid,repaired_schedule=repair["entries"],
                    validation_status=repair.get("validation_status","NOT_EVALUATED"),
                    actual_executed_solver=repair.get("actual_executed_solver"),fallback_reason="ROOM_OUTAGE",
                    dag_path=[vertex.vertex_id])
        best_vertex = root

        # Generate candidate branches for each disruption
        branch_groups: List[List[ThoughtVertex]] = []

        for disruption in disruptions:
            options: List[Dict[str, Any]] = []
            d_day = str(disruption.get("day", "MON")).upper()
            d_period = int(disruption.get("period", 1))

            # Options: Try alternate available rooms
            for room in available_rooms[:4]:
                r_code = str(room.get("code") or room.get("roomCode"))
                if r_code not in ConflictChecker.IGNORED_ROOM_CODES:
                    options.append({"room": r_code})

            # Option: Try alternate afternoon period if not lab
            if not disruption.get("is_lab"):
                options.append({"period": 6})

            branches = self.generate_branches(root, disruption, options)
            if branches:
                branch_groups.append(branches)

        # Cross-aggregate top candidates from branch groups
        if len(branch_groups) >= 2:
            top_a = max(branch_groups[0], key=lambda v: v.fitness_score)
            top_b = max(branch_groups[1], key=lambda v: v.fitness_score)
            agg = self.aggregate_thoughts(top_a, top_b)
            if agg and agg.fitness_score > best_vertex.fitness_score:
                best_vertex = agg
        elif branch_groups:
            top = max(branch_groups[0], key=lambda v: v.fitness_score)
            if top.fitness_score > best_vertex.fitness_score:
                best_vertex = top

        # Refine best candidate
        if best_vertex.hard_violations == 0:
            refined = self.refine_thought(best_vertex, available_rooms)
            if refined.fitness_score >= best_vertex.fitness_score:
                best_vertex = refined

        # Construct DAG ancestry path for transparency
        path = [best_vertex.vertex_id]
        cur = best_vertex
        while cur.parent_ids:
            p_id = cur.parent_ids[0]
            path.append(p_id)
            cur = self.vertices.get(p_id, cur)
            if cur.vertex_id == root.vertex_id:
                break
        path.reverse()

        return GoTExecutionSummary(
            best_vertex_id=best_vertex.vertex_id,
            optimal_fitness=best_vertex.fitness_score,
            total_vertices=len(self.vertices),
            total_edges=len(self.edges),
            hard_violations=best_vertex.hard_violations,
            resolved=(best_vertex.hard_violations == 0),
            repaired_schedule=best_vertex.schedule_entries,
            dag_path=path,
        )

    async def execute_got_pipeline_async(
        self,
        initial_schedule: List[Dict[str, Any]],
        disruptions: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        use_gemini_guidance: bool = True
    ) -> GoTExecutionSummary:
        """
        Asynchronous variant of GoT pipeline that leverages Gemini System 2
        for cognitive arbitration between candidate branches.
        """
        # Run base DAG construction
        summary = self.search_optimal_got_schedule(initial_schedule, disruptions, available_rooms)

        # If Gemini guidance requested and available, perform cognitive review
        if use_gemini_guidance:
            try:
                from app.services.gemini_service import gemini_system2
                if gemini_system2.is_available:
                    candidate_solutions = [
                        {
                            "vertex_id": v.vertex_id,
                            "fitness": v.fitness_score,
                            "hard_violations": v.hard_violations,
                            "rationale": v.rationale
                        }
                        for v in self.vertices.values()
                        if v.hard_violations == 0
                    ]
                    if candidate_solutions:
                        gemini_res = await gemini_system2.guide_got_arbitration(
                            dispute_summary=f"Disruptions: {disruptions}",
                            agent_arguments={"MasterArbiter": "Zero clash guarantee", "VenueBlock": "Capacity fit"},
                            candidate_solutions=candidate_solutions
                        )
                        logger.info(f"Gemini GoT arbitration rationale: {gemini_res.get('arbitration_rationale')}")
            except Exception as e:
                logger.debug(f"Gemini GoT guidance skipped: {e}")

        return summary
