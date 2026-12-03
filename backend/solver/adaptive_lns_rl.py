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

    def __init__(
        self,
        checker: Optional[ConflictChecker] = None,
        seed: int = 0,
        state_path: Optional[str] = None,
    ):
        import os

        self.checker = checker or ConflictChecker()
        self.quickxplain = QuickXplain(checker=self.checker)
        # Seeded per instance so roulette exploration is repeatable for a given
        # seed and call sequence. The default seed is 0; callers may pass a
        # run-specific seed when independent reproducible traces are needed.
        self._rng = random.Random(seed)
        self.state_path: Optional[str] = state_path or os.environ.get("RL_ALNS_STATE_PATH") or None
        self.episode_rewards: List[float] = []
        self.resolved_episodes: int = 0
        self.total_episodes: int = 0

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

        # Keep the actor/critic architecture available for future experiments,
        # but do not initialize random weights into the live operator-selection
        # path. No verified checkpoint or training provenance is configured.
        # The online MAB remains the active state-based adaptive selector until
        # a separately evaluated neural policy is available.
        self.policy_net: Optional[Any] = None
        self.optimizer: Optional[Any] = None
        if self.state_path:
            self.load_state(self.state_path)

    @property
    def policy_status(self) -> Dict[str, Any]:
        """Truthful status for the experimental neural policy path."""
        if not HAS_TORCH:
            return {
                "status": "unavailable_torch_missing",
                "available": False,
                "fallback": "adaptive_multi_armed_bandit",
            }
        return {
            "status": "disabled_untrained",
            "available": False,
            "fallback": "adaptive_multi_armed_bandit",
            "reason": "No verified policy checkpoint or training provenance is configured.",
        }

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

            days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
            d_str = first.day.upper()[:3]
            if d_str in days:
                state[8] = float(days.index(d_str)) / (len(days) - 1)

            # Calendar topology supports up to sixteen periods per day. Keep
            # this feature bounded and comparable across 8- and 16-period grids.
            state[9] = min(max(float(first.period), 0.0), 16.0) / 16.0
            target_key = first.key or ""
            state[10] = float("LAB" in target_key.upper() or "AFTF" in target_key.upper())

        return state

    def select_destroy_operator(
        self,
        clash_report: Optional[ClashReport] = None,
        schedule: Optional[List[Dict[str, Any]]] = None,
    ) -> DestroyOperatorType:
        """
        Adaptive MAB operator selection. The untrained neural policy architecture is
        intentionally excluded until a verified checkpoint and evaluation exist.
        """
        # MAB roulette-wheel selection
        total = sum(self.destroy_weights.values())
        r = self._rng.uniform(0, total)
        cum = 0.0
        for op, weight in self.destroy_weights.items():
            cum += weight
            if cum >= r:
                return op
        return DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY

    def select_repair_operator(self) -> RepairOperatorType:
        """Roulette-wheel selection of repair operator."""
        total = sum(self.repair_weights.values())
        r = self._rng.uniform(0, total)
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
        """Updates adaptive MAB weights using exponential moving average rewards."""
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

        # Neural actor/critic training is intentionally not performed here.
        # Online reward updates alone are not sufficient training provenance or
        # held-out evidence to make a randomly initialized model safe to use.

    def optimize_schedule(
        self,
        initial_schedule: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        max_iterations: int = 10,
        *,
        required_demand: Optional[Dict[Any, Any]] = None,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        acceptance_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Executes experimental RL-ALNS search.

        A candidate is accepted only when exact demand and the independent hard-rule
        matrix both pass. Without those authoritative inputs, candidates remain
        NOT_EVALUATED and the original schedule is returned unchanged.
        """
        current_schedule = [dict(e) for e in initial_schedule]
        best_schedule = [dict(e) for e in initial_schedule]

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

            try:
                cand_report = self.checker.detect(candidate_schedule)
                cand_clashes = cand_report.total_hard_violations
            except Exception:
                logger.exception("ALNS candidate clash evaluation failed")
                cand_clashes = None

            validation = self._validate_candidate(
                candidate_schedule,
                required_demand=required_demand,
                time_slots=time_slots,
                acceptance_context=acceptance_context,
            )

            # Determine reward & acceptance
            if validation["status"] == "VALIDATED" and cand_clashes == 0 and cand_clashes < best_clashes:
                reward = self.REWARD_NEW_BEST
                best_clashes = cand_clashes
                best_schedule = list(candidate_schedule)
                current_schedule = list(candidate_schedule)
                current_clashes = cand_clashes
                accepted = True
            elif validation["status"] == "VALIDATED" and cand_clashes == 0 and cand_clashes < current_clashes:
                reward = self.REWARD_IMPROVEMENT
                current_schedule = list(candidate_schedule)
                current_clashes = cand_clashes
                accepted = True
            elif validation["status"] == "VALIDATED" and cand_clashes == 0 and cand_clashes == current_clashes:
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
                clashes_after=cand_clashes if cand_clashes is not None else -1,
                reward_assigned=reward,
                accepted=accepted
            )
            self.history.append(record)

        try:
            final_report = self.checker.detect(best_schedule)
            final_clashes = final_report.total_hard_violations
        except Exception:
            logger.exception("ALNS final schedule evaluation failed")
            final_clashes = None

        final_validation = self._validate_candidate(
            best_schedule,
            required_demand=required_demand,
            time_slots=time_slots,
            acceptance_context=acceptance_context,
        )
        accepted = final_validation["status"] == "VALIDATED" and final_clashes == 0
        final_status = final_validation["status"]
        final_reason = final_validation["reason"]
        if final_status == "VALIDATED" and final_clashes != 0:
            final_status = "REJECTED"
            final_reason = "ConflictChecker reports hard violations in the returned schedule"

        self.total_episodes += 1
        if accepted:
            self.resolved_episodes += 1
        if self.state_path:
            self.save_state(self.state_path)

        return {
            "resolved": accepted,
            "status": "VALIDATED_EXPERIMENTAL" if accepted else final_status,
            "accepted": accepted,
            "validation_status": final_status,
            "acceptance_reason": final_reason,
            "initial_clashes": initial_report.total_hard_violations,
            "final_clashes": final_clashes,
            "iterations_executed": len(self.history),
            "repaired_schedule": best_schedule,
            "destroy_weights": {k.value: round(v, 2) for k, v in self.destroy_weights.items()},
            "repair_weights": {k.value: round(v, 2) for k, v in self.repair_weights.items()},
            "operator_call_counts": self.operator_call_counts,
            "operator_success_counts": self.operator_success_counts,
        }

    def _validate_candidate(
        self,
        schedule: List[Dict[str, Any]],
        *,
        required_demand: Optional[Dict[Any, Any]],
        time_slots: Optional[List[Dict[str, Any]]],
        acceptance_context: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Fail-closed exact-demand and independent hard-rule acceptance gate."""
        if not required_demand or not time_slots or not acceptance_context:
            return {"status": "NOT_EVALUATED", "reason": "Exact demand, tenant time-slot calendar, and independent hard-rule context are required"}
        try:
            expected = LearnedLNSRepairSolver._expected_demand(required_demand)
            actual = LearnedLNSRepairSolver._actual_demand(schedule)
            if expected is None:
                return {"status": "NOT_EVALUATED", "reason": "Exact required demand is malformed"}
            if actual != expected:
                return {"status": "REJECTED", "reason": "Candidate does not match exact section/subject/component demand"}

            calendar, calendar_error = LearnedLNSRepairSolver._calendar(time_slots)
            if calendar_error:
                return {"status": "NOT_EVALUATED", "reason": calendar_error}
            for entry in schedule:
                day = LearnedLNSRepairSolver._day(entry.get("day"))
                period = entry.get("period")
                span = LearnedLNSRepairSolver._span(entry)
                if day not in LearnedLNSRepairSolver.DAYS or type(period) is not int or span is None:
                    return {"status": "REJECTED", "reason": "Candidate contains an invalid calendar coordinate or session span"}
                for occupied_period in range(period, period + span):
                    if (day, occupied_period) not in calendar:
                        return {
                            "status": "REJECTED",
                            "reason": (
                                "Candidate occupies a period absent from or blocked by the supplied tenant calendar: "
                                f"{day} P{occupied_period}"
                            ),
                        }

            expanded = LearnedLNSRepairSolver._expanded_for_audit(schedule)
            if not expanded:
                return {"status": "NOT_EVALUATED", "reason": "Candidate sessions could not be expanded for independent audit"}
            demand_total = sum(expected.values())
            ledger = {
                "total_unscheduled_periods": 0,
                "overall_completion_rate": 100.0,
                "total_normalized_demand": demand_total,
                "total_assigned_periods": demand_total,
                "total_required_periods": demand_total,
                "total_scheduled_periods": demand_total,
                "total_excess_periods": 0,
                "total_unmapped_periods": 0,
                "total_duplicate_periods": 0,
                "is_complete": True,
            }
            matrix = self.checker.generate_constraint_satisfaction_matrix(
                expanded,
                demand_ledger=ledger,
                context={**acceptance_context, "time_slots": time_slots},
            )
            rules = [rule for rule in matrix.get("rules", {}).values() if rule.get("category") == "HARD"]
            summary = matrix.get("hard_rules_summary", {})
            if not matrix.get("is_valid") or not rules or any(
                rule.get("status") not in {"PASS", "NOT_APPLICABLE"} for rule in rules
            ):
                unknown = summary.get("not_evaluated", 0) or summary.get("partial", 0)
                status = "NOT_EVALUATED" if unknown and not summary.get("failed", 0) else "REJECTED"
                return {"status": status, "reason": "Independent hard-rule matrix did not pass every applicable rule"}
            return {"status": "VALIDATED", "reason": "Exact demand matched and every applicable independent hard rule passed"}
        except Exception:
            logger.exception("ALNS candidate acceptance evaluation failed")
            return {"status": "NOT_EVALUATED", "reason": "Candidate acceptance evaluator failed"}

    def save_state(self, state_path: str) -> bool:
        """Persist MAB operator weights and counters to JSON (and optional policy weights)."""
        if not state_path:
            return False
        import json
        from pathlib import Path

        target = Path(state_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "destroy_weights": {op.value: float(w) for op, w in self.destroy_weights.items()},
            "repair_weights": {op.value: float(w) for op, w in self.repair_weights.items()},
            "operator_call_counts": dict(self.operator_call_counts),
            "operator_success_counts": dict(self.operator_success_counts),
        }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        if HAS_TORCH and self.policy_net is not None:
            torch.save(self.policy_net.state_dict(), f"{state_path}.pt")
        return True

    def load_state(self, state_path: str) -> bool:
        """Restore persisted MAB operator weights and counters (and optional policy weights)."""
        if not state_path:
            return False
        import json
        from pathlib import Path

        target = Path(state_path)
        if not target.is_file():
            return False
        payload = json.loads(target.read_text(encoding="utf-8"))
        for op in DestroyOperatorType:
            if op.value in payload.get("destroy_weights", {}):
                self.destroy_weights[op] = max(self.MIN_WEIGHT, float(payload["destroy_weights"][op.value]))
        for op in RepairOperatorType:
            if op.value in payload.get("repair_weights", {}):
                self.repair_weights[op] = max(self.MIN_WEIGHT, float(payload["repair_weights"][op.value]))
        for k, v in payload.get("operator_call_counts", {}).items():
            if k in self.operator_call_counts:
                self.operator_call_counts[k] = int(v)
        for k, v in payload.get("operator_success_counts", {}).items():
            if k in self.operator_success_counts:
                self.operator_success_counts[k] = int(v)
        pt_path = Path(f"{state_path}.pt")
        if HAS_TORCH and self.policy_net is not None and pt_path.is_file():
            state = torch.load(str(pt_path), map_location="cpu", weights_only=True)
            self.policy_net.load_state_dict(state)
        return True

    def train_offline(
        self,
        episodes: List[Dict[str, Any]],
        epochs: int = 3,
        lr: float = 1e-3,
    ) -> Dict[str, Any]:
        """
        Offline training over historical clash-repair episodes:
        each episode dict provides {"state": List[float](16), "operator": str, "reward": float}.
        Updates MAB weights and, when PyTorch is available, trains NeuLNSPolicyNetwork.
        """
        if not episodes:
            return {"trained": False, "samples": 0, "final_loss": 0.0}

        destroy_ops = list(DestroyOperatorType)
        op_to_idx = {op.value: idx for idx, op in enumerate(destroy_ops)}
        samples = 0
        final_loss = 0.0

        if HAS_TORCH and self.policy_net is None:
            self.policy_net = NeuLNSPolicyNetwork(in_features=16, num_actions=len(destroy_ops))
            self.optimizer = torch.optim.Adam(self.policy_net.parameters(), lr=lr)

        for _ in range(max(1, epochs)):
            epoch_loss = 0.0
            for ep in episodes:
                op_name = str(ep.get("operator") or "")
                reward = float(ep.get("reward", 0.0))
                if op_name in op_to_idx:
                    op_enum = destroy_ops[op_to_idx[op_name]]
                    self.destroy_weights[op_enum] = max(
                        self.MIN_WEIGHT,
                        self.DECAY_LAMBDA * self.destroy_weights[op_enum] + (1.0 - self.DECAY_LAMBDA) * max(0.0, reward),
                    )
                    self.operator_call_counts[op_name] = self.operator_call_counts.get(op_name, 0) + 1
                    if reward > 0:
                        self.operator_success_counts[op_name] = self.operator_success_counts.get(op_name, 0) + 1

                if HAS_TORCH and self.policy_net is not None and self.optimizer is not None and op_name in op_to_idx:
                    feat = [float(x) for x in (ep.get("state") or [0.0] * 16)[:16]]
                    if len(feat) < 16:
                        feat.extend([0.0] * (16 - len(feat)))
                    state_t = torch.tensor(feat, dtype=torch.float32).unsqueeze(0)
                    action_t = torch.tensor([op_to_idx[op_name]], dtype=torch.long)
                    reward_t = torch.tensor([reward], dtype=torch.float32)

                    self.optimizer.zero_grad()
                    logits, value = self.policy_net(state_t)
                    log_probs = F.log_softmax(logits, dim=-1)
                    advantage = reward_t - value.squeeze(-1).detach()
                    actor_loss = -(log_probs[0, action_t[0]] * advantage).mean()
                    critic_loss = F.mse_loss(value.squeeze(-1), reward_t)
                    loss = actor_loss + 0.5 * critic_loss
                    loss.backward()
                    self.optimizer.step()
                    epoch_loss += float(loss.item())
                samples += 1
            if episodes:
                final_loss = round(epoch_loss / len(episodes), 5)

        return {"trained": samples > 0, "epochs": epochs, "samples": samples, "final_loss": final_loss}

    def record_episode(
        self,
        state_features: List[float],
        operator_name: str,
        reward: float,
        clashes_before: int,
        clashes_after: int,
        auto_save: bool = True,
    ) -> Dict[str, Any]:
        """Record one live or simulated repair episode, update RL/MAB, and optionally persist."""
        self.total_episodes += 1
        self.episode_rewards.append(float(reward))
        if len(self.episode_rewards) > 5000:
            self.episode_rewards = self.episode_rewards[-5000:]
        if clashes_before > 0 and clashes_after == 0:
            self.resolved_episodes += 1
        stats = self.train_offline(
            [{"state": state_features, "operator": operator_name, "reward": reward}],
            epochs=1,
        )
        if auto_save and self.state_path:
            self.save_state(self.state_path)
        return stats

    def get_monitoring_metrics(self) -> Dict[str, Any]:
        """Return live telemetry for monitoring RL operator learning & performance."""
        op_stats = {}
        for op in DestroyOperatorType:
            calls = self.operator_call_counts.get(op.value, 0)
            succ = self.operator_success_counts.get(op.value, 0)
            op_stats[op.value] = {
                "weight": round(float(self.destroy_weights.get(op, 10.0)), 3),
                "calls": calls,
                "successes": succ,
                "success_rate": round(succ / calls, 4) if calls > 0 else 0.0,
            }
        avg_reward = (
            round(sum(self.episode_rewards) / len(self.episode_rewards), 4)
            if self.episode_rewards
            else 0.0
        )
        return {
            "total_episodes": self.total_episodes,
            "resolved_episodes": self.resolved_episodes,
            "clash_resolution_rate": round(self.resolved_episodes / self.total_episodes, 4)
            if self.total_episodes > 0
            else 0.0,
            "avg_reward": avg_reward,
            "operator_stats": op_stats,
            "policy_status": self.policy_status,
            "state_path": self.state_path,
        }
