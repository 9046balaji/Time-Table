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

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False


if HAS_TORCH:
    class NeuLNSPolicyNetwork(nn.Module):
        """
        Deep Reinforcement Learning Policy Network for NeuLNS.
        Observes the 16-dimensional schedule clash topology vector s_t and
        outputs action logits over the 5 destroy operators.
        """
        def __init__(self, in_features: int = 16, num_actions: int = 5):
            super().__init__()
            self.fc1 = nn.Linear(in_features, 32)
            self.fc2 = nn.Linear(32, 16)
            self.actor = nn.Linear(16, num_actions)
            self.critic = nn.Linear(16, 1)

        def forward(self, state: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
            x = F.relu(self.fc1(state))
            x = F.relu(self.fc2(x))
            logits = self.actor(x)
            value = self.critic(x)
            return logits, value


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

        # NeuLNS Deep RL Policy Network (Technique 2)
        self.policy_net: Optional[Any] = None
        self.optimizer: Optional[Any] = None
        if HAS_TORCH:
            try:
                self.policy_net = NeuLNSPolicyNetwork(in_features=16, num_actions=len(DestroyOperatorType))
                self.optimizer = torch.optim.Adam(self.policy_net.parameters(), lr=1e-3)
            except Exception as exc:
                logger.warning("RLAdaptiveLNS: Policy network init skipped (%s)", exc)
                self.policy_net = None

    @classmethod
    def extract_state_features(cls, clash_report: ClashReport, schedule: List[Dict[str, Any]]) -> List[float]:
        """Extracts 16-dimensional continuous state representation s_t of the clash topology."""
        state = [0.0] * 16
        state[0] = min(float(clash_report.total_hard_violations) / 10.0, 1.0)
        state[1] = min(float(clash_report.room_clashes) / 5.0, 1.0)
        state[2] = min(float(clash_report.faculty_clashes) / 5.0, 1.0)
        state[3] = min(float(clash_report.student_clashes) / 5.0, 1.0)
        state[4] = min(float(len(schedule)) / 1000.0, 1.0)

        if clash_report.details:
            first = clash_report.details[0]
            ctype = first.clash_type.upper()
            if "ROOM" in ctype:
                state[5] = 1.0
            elif "FACULTY" in ctype:
                state[6] = 1.0
            elif "STUDENT" in ctype or "SECTION" in ctype:
                state[7] = 1.0

            days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            d_str = first.day.upper()[:3]
            if d_str in days:
                state[8] = float(days.index(d_str)) / 5.0

            state[9] = float(first.period) / 8.0
            target_key = first.key or ""
            state[10] = float("LAB" in target_key.upper() or "AFTF" in target_key.upper())

        return state

    def select_destroy_operator(
        self,
        clash_report: Optional[ClashReport] = None,
        schedule: Optional[List[Dict[str, Any]]] = None,
    ) -> DestroyOperatorType:
        """
        Contextual DRL-guided operator selection (NeuLNS) when clash state is provided,
        with seamless fallback to MAB roulette-wheel selection.
        """
        if self.policy_net is not None and clash_report is not None and schedule is not None and HAS_TORCH:
            try:
                state_vec = self.extract_state_features(clash_report, schedule)
                s_t = torch.tensor(state_vec, dtype=torch.float32).unsqueeze(0)
                with torch.no_grad():
                    logits, _ = self.policy_net(s_t)
                    action_idx = int(torch.argmax(logits, dim=-1).item())
                operators = list(DestroyOperatorType)
                if 0 <= action_idx < len(operators):
                    return operators[action_idx]
            except Exception as exc:
                logger.debug("NeuLNS policy forward pass failed (%s), falling back to MAB.", exc)

        # MAB roulette-wheel selection fallback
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
        reward: float,
        state_vector: Optional[List[float]] = None,
    ) -> None:
        """RL Credit Assignment: updates weights via exponential moving average decay and DRL gradient update."""
        self.operator_call_counts[destroy_op.value] += 1
        self.operator_call_counts[repair_op.value] += 1

        if reward > 0:
            self.operator_success_counts[destroy_op.value] += 1
            self.operator_success_counts[repair_op.value] += 1

        # Destroy weight update (MAB)
        old_dw = self.destroy_weights[destroy_op]
        new_dw = max(self.MIN_WEIGHT, self.DECAY_LAMBDA * old_dw + (1.0 - self.DECAY_LAMBDA) * (old_dw + reward))
        self.destroy_weights[destroy_op] = new_dw

        # Repair weight update (MAB)
        old_rw = self.repair_weights[repair_op]
        new_rw = max(self.MIN_WEIGHT, self.DECAY_LAMBDA * old_rw + (1.0 - self.DECAY_LAMBDA) * (old_rw + reward))
        self.repair_weights[repair_op] = new_rw

        # NeuLNS Deep RL Actor-Critic Policy Gradient Update
        if self.policy_net is not None and self.optimizer is not None and state_vector is not None and HAS_TORCH:
            try:
                s_t = torch.tensor(state_vector, dtype=torch.float32).unsqueeze(0)
                logits, value = self.policy_net(s_t)
                action_idx = list(DestroyOperatorType).index(destroy_op)
                log_probs = F.log_softmax(logits, dim=-1)
                actor_loss = -log_probs[0, action_idx] * float(reward)
                critic_loss = F.mse_loss(value.squeeze(), torch.tensor(float(reward), dtype=torch.float32))
                loss = actor_loss + 0.5 * critic_loss

                self.optimizer.zero_grad()
                loss.backward()
                self.optimizer.step()
            except Exception as exc:
                logger.debug("NeuLNS gradient step skipped (%s)", exc)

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

            report = self.checker.detect(current_schedule)
            state_vec = self.extract_state_features(report, current_schedule)
            destroy_op = self.select_destroy_operator(clash_report=report, schedule=current_schedule)
            repair_op = self.select_repair_operator()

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
            self.update_operator_weights(destroy_op, repair_op, reward, state_vector=state_vec)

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
