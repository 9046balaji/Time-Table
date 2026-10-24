"""
backend/solver/adaptive_lns_rl.py
Reinforcement Learning-Guided Adaptive Large Neighborhood Search (RL-ALNS).

Combines:
1. Multi-Armed Bandit (MAB) roulette-wheel operator selection with online credit assignment.
2. Five specialized destroy operators (Room, Faculty, Temporal, Worst-Penalty, MUS-Core).
3. Two repair operators (CP-SAT Bounded LNS Repair and Heuristic Greedy Best-Fit Insert).
4. Exponential moving average reward updates (decay lambda = 0.85).
5. Ground-truth ConflictChecker validation gating every state transition.
"""

import copy
import logging
import random
from enum import Enum
from typing import Dict, List, Any, Set, Tuple, Optional
from pydantic import BaseModel, Field

from backend.solver.conflict_checker import ConflictChecker, ClashReport
from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
from backend.solver.quickxplain import QuickXplain

logger = logging.getLogger(__name__)


class DestroyOperatorType(str, Enum):
    ROOM_NEIGHBORHOOD_DESTROY = "ROOM_NEIGHBORHOOD_DESTROY"
    FACULTY_ROTATION_DESTROY = "FACULTY_ROTATION_DESTROY"
    TEMPORAL_WINDOW_SHIFT = "TEMPORAL_WINDOW_SHIFT"
    WORST_PENALTY_DESTROY = "WORST_PENALTY_DESTROY"
    CONFLICT_CORE_MUS_DESTROY = "CONFLICT_CORE_MUS_DESTROY"


class RepairOperatorType(str, Enum):
    CPSAT_BOUNDED_REPAIR = "CPSAT_BOUNDED_REPAIR"
    GREEDY_BEST_FIT_INSERT = "GREEDY_BEST_FIT_INSERT"


class ALNSIterationRecord(BaseModel):
    iteration: int
    selected_destroy: str
    selected_repair: str
    unfrozen_slots: List[str]
    clashes_before: int
    clashes_after: int
    reward_assigned: float
    accepted: bool


class RLAdaptiveLNS:
    """
    Reinforcement Learning-Guided Adaptive Large Neighborhood Search Engine.
    """

    MAX_UNFROZEN: int = 6  # Strictly bounded to prevent ripple cascades
    DECAY_LAMBDA: float = 0.85
    MIN_WEIGHT: float = 1.0

    # Rewards
    REWARD_NEW_BEST: float = 10.0
    REWARD_IMPROVEMENT: float = 5.0
    REWARD_ACCEPT: float = 1.0
    REWARD_REJECT: float = -2.0

    def __init__(self, checker: Optional[ConflictChecker] = None):
        self.checker = checker or ConflictChecker()
        self.quickxplain = QuickXplain(checker=self.checker)

        # Multi-Armed Bandit weights
        self.destroy_weights: Dict[DestroyOperatorType, float] = {
            op: 10.0 for op in list(DestroyOperatorType)
        }
        self.repair_weights: Dict[RepairOperatorType, float] = {
            op: 10.0 for op in list(RepairOperatorType)
        }

        self.operator_call_counts: Dict[str, int] = {
            op.value: 0 for op in list(DestroyOperatorType) + list(RepairOperatorType)
        }
        self.operator_success_counts: Dict[str, int] = {
            op.value: 0 for op in list(DestroyOperatorType) + list(RepairOperatorType)
        }
        self.history: List[ALNSIterationRecord] = []

    def select_destroy_operator(self) -> DestroyOperatorType:
        """Roulette-wheel selection of destroy operator proportional to current weight."""
        total = sum(self.destroy_weights.values())
        r = random.uniform(0, total)
        cum = 0.0
        for op, weight in self.destroy_weights.items():
            cum += weight
            if cum >= r:
                return op
        return DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY

    def select_repair_operator(self) -> RepairOperatorType:
        """Roulette-wheel selection of repair operator."""
        total = sum(self.repair_weights.values())
        r = random.uniform(0, total)
        cum = 0.0
        for op, weight in self.repair_weights.items():
            cum += weight
            if cum >= r:
                return op
        return RepairOperatorType.CPSAT_BOUNDED_REPAIR

    def apply_destroy_operator(
        self,
        operator: DestroyOperatorType,
        schedule: List[Dict[str, Any]],
        clash_report: ClashReport
    ) -> Set[str]:
        """
        Executes selected destroy operator, returning unfrozen slot IDs (bounded <= MAX_UNFROZEN).
        """
        unfrozen: Set[str] = set()

        if operator == DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY:
            # Isolate exact minimal conflict core via QuickXplain
            if clash_report.details:
                mus = self.quickxplain.find_minimal_unsatisfiable_subset([], schedule)
                for e in mus:
                    if len(unfrozen) >= self.MAX_UNFROZEN:
                        break
                    unfrozen.add(str(e.get("id", "")))

        elif operator == DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY:
            # Unfreeze slots sharing the room of the first reported clash
            if clash_report.details:
                clash = clash_report.details[0]
                target_room = clash.key if clash.clash_type == "ROOM" else ""
                for e in schedule:
                    if len(unfrozen) >= self.MAX_UNFROZEN:
                        break
                    e_rm = str(e.get("room") or e.get("roomCode") or "").upper()
                    if e_rm and e_rm == target_room.upper():
                        unfrozen.add(str(e.get("id", "")))

        elif operator == DestroyOperatorType.FACULTY_ROTATION_DESTROY:
            # Unfreeze slots for clashing faculty
            if clash_report.details:
                clash = clash_report.details[0]
                target_fac = clash.key if clash.clash_type == "FACULTY" else ""
                for e in schedule:
                    if len(unfrozen) >= self.MAX_UNFROZEN:
                        break
                    e_fac = str(e.get("faculty") or e.get("facultyName") or "").upper()
                    if target_fac and target_fac.upper() in e_fac:
                        unfrozen.add(str(e.get("id", "")))

        elif operator == DestroyOperatorType.TEMPORAL_WINDOW_SHIFT:
            # Unfreeze consecutive periods on the day of the clash
            if clash_report.details:
                clash = clash_report.details[0]
                target_day = clash.day.upper()
                target_sec = clash.section_a
                for e in schedule:
                    if len(unfrozen) >= self.MAX_UNFROZEN:
                        break
                    if str(e.get("day", "")).upper() == target_day and str(e.get("section", "")) == target_sec:
                        unfrozen.add(str(e.get("id", "")))

        elif operator == DestroyOperatorType.WORST_PENALTY_DESTROY:
            # Unfreeze oversized rooms or late theory
            for e in schedule:
                if len(unfrozen) >= self.MAX_UNFROZEN:
                    break
                cap = int(e.get("room_capacity") or 70)
                enrollment = int(e.get("enrollment") or 60)
                if cap >= 100 and enrollment <= 60:
                    unfrozen.add(str(e.get("id", "")))

        # Fallback if operator didn't identify slots
        if not unfrozen and clash_report.details:
            clash = clash_report.details[0]
            for e in schedule:
                if len(unfrozen) >= self.MAX_UNFROZEN:
                    break
                if str(e.get("day", "")).upper() == clash.day and int(e.get("period", 1)) == clash.period:
                    unfrozen.add(str(e.get("id", "")))

        return unfrozen

    def apply_repair_operator(
        self,
        operator: RepairOperatorType,
        schedule: List[Dict[str, Any]],
        unfrozen_ids: Set[str],
        available_rooms: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Executes selected repair operator."""
        if not unfrozen_ids:
            return list(schedule)

        if operator == RepairOperatorType.CPSAT_BOUNDED_REPAIR:
            res = LearnedLNSRepairSolver.solve_bounded_local_repair(
                all_entries=schedule,
                unfrozen_slot_ids=unfrozen_ids,
                available_rooms=available_rooms,
                timeout_seconds=3.0,
                max_displacement_radius=3,
            )
            if res.get("status") in ("OPTIMAL", "FEASIBLE") and res.get("entries"):
                return res["entries"]
            # If CP-SAT fails, fall through to greedy heuristic
            pass

        # GREEDY_BEST_FIT_INSERT
        repaired = [dict(e) for e in schedule]
        occupied_rooms: Set[Tuple[str, int, str]] = {
            (str(e.get("day", "")).upper(), int(e.get("period", 1)), str(e.get("room") or e.get("roomCode") or "").upper())
            for e in repaired
            if str(e.get("id", "")) not in unfrozen_ids
        }

        for e in repaired:
            if str(e.get("id", "")) in unfrozen_ids:
                day = str(e.get("day", "MON")).upper()
                period = int(e.get("period", 1))
                is_lab = bool(e.get("is_lab"))
                enrollment = int(e.get("enrollment") or 60)

                # Search free room
                for r in available_rooms:
                    r_code = str(r.get("code") or r.get("roomCode") or "").upper()
                    if r_code in ConflictChecker.IGNORED_ROOM_CODES:
                        continue
                    if (day, period, r_code) not in occupied_rooms:
                        r_type = str(r.get("room_type") or r.get("type", "CLASSROOM")).upper()
                        if is_lab and "LAB" not in r_type:
                            continue
                        if not is_lab and "LAB" in r_type:
                            continue
                        if int(r.get("capacity", 70)) >= enrollment:
                            e["room"] = r_code
                            e["roomCode"] = r_code
                            occupied_rooms.add((day, period, r_code))
                            break

        return repaired

    def update_operator_weights(
        self,
        destroy_op: DestroyOperatorType,
        repair_op: RepairOperatorType,
        reward: float
    ) -> None:
        """RL Credit Assignment: updates weights via exponential moving average decay."""
        self.operator_call_counts[destroy_op.value] += 1
        self.operator_call_counts[repair_op.value] += 1

        if reward > 0:
            self.operator_success_counts[destroy_op.value] += 1
            self.operator_success_counts[repair_op.value] += 1

        # Destroy weight update
        old_dw = self.destroy_weights[destroy_op]
        new_dw = max(self.MIN_WEIGHT, self.DECAY_LAMBDA * old_dw + (1.0 - self.DECAY_LAMBDA) * (old_dw + reward))
        self.destroy_weights[destroy_op] = new_dw

        # Repair weight update
        old_rw = self.repair_weights[repair_op]
        new_rw = max(self.MIN_WEIGHT, self.DECAY_LAMBDA * old_rw + (1.0 - self.DECAY_LAMBDA) * (old_rw + reward))
        self.repair_weights[repair_op] = new_rw

    def optimize_schedule(
        self,
        initial_schedule: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        max_iterations: int = 10,
    ) -> Dict[str, Any]:
        """
        Executes RL-ALNS optimization loop until 0 clashes or max_iterations reached.
        """
        current_schedule = [dict(e) for e in initial_schedule]
        best_schedule = list(current_schedule)

        initial_report = self.checker.detect(current_schedule)
        current_clashes = initial_report.total_hard_violations
        best_clashes = current_clashes

        for it in range(1, max_iterations + 1):
            if best_clashes == 0:
                break

            destroy_op = self.select_destroy_operator()
            repair_op = self.select_repair_operator()

            report = self.checker.detect(current_schedule)
            unfrozen = self.apply_destroy_operator(destroy_op, current_schedule, report)

            candidate_schedule = self.apply_repair_operator(
                repair_op, current_schedule, unfrozen, available_rooms
            )

            cand_report = self.checker.detect(candidate_schedule)
            cand_clashes = cand_report.total_hard_violations

            # Determine reward & acceptance
            if cand_clashes < best_clashes:
                reward = self.REWARD_NEW_BEST
                best_clashes = cand_clashes
                best_schedule = list(candidate_schedule)
                current_schedule = list(candidate_schedule)
                current_clashes = cand_clashes
                accepted = True
            elif cand_clashes < current_clashes:
                reward = self.REWARD_IMPROVEMENT
                current_schedule = list(candidate_schedule)
                current_clashes = cand_clashes
                accepted = True
            elif cand_clashes == current_clashes:
                reward = self.REWARD_ACCEPT
                accepted = True
            else:
                reward = self.REWARD_REJECT
                accepted = False

            # Credit assignment
            self.update_operator_weights(destroy_op, repair_op, reward)

            record = ALNSIterationRecord(
                iteration=it,
                selected_destroy=destroy_op.value,
                selected_repair=repair_op.value,
                unfrozen_slots=list(unfrozen),
                clashes_before=current_clashes,
                clashes_after=cand_clashes,
                reward_assigned=reward,
                accepted=accepted
            )
            self.history.append(record)

        final_report = self.checker.detect(best_schedule)

        return {
            "resolved": final_report.total_hard_violations == 0,
            "initial_clashes": initial_report.total_hard_violations,
            "final_clashes": final_report.total_hard_violations,
            "iterations_executed": len(self.history),
            "repaired_schedule": best_schedule,
            "destroy_weights": {k.value: round(v, 2) for k, v in self.destroy_weights.items()},
            "repair_weights": {k.value: round(v, 2) for k, v in self.repair_weights.items()},
            "operator_call_counts": self.operator_call_counts,
            "operator_success_counts": self.operator_success_counts,
        }
