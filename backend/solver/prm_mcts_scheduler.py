"""
backend/solver/prm_mcts_scheduler.py
Process Reward Model (PRM) & Monte Carlo Tree Search (MCTS) Lookahead Scheduler.

Synthesized from Upgrade 2 of plan.md:
- Replaces unguided outcome reward models (ORMs) with dense step-level supervision.
- Scores every partial schedule transition s_t -> s_{t+1} with a fine-grained Process Reward [0.0, 1.0].
- Immediately prunes search branches with Reward = 0.0 whenever a hard constraint (e.g., HC-08 lunch guard,
  HC-01 room clash, HC-02 faculty clash) is breached.
- Uses UCT (Upper Confidence Bound for Trees) to steer combinatorial lookahead toward global Pareto optimality.
"""

import math
import logging
from typing import Dict, List, Any, Optional, Tuple, Set
from pydantic import BaseModel, Field

from backend.solver.conflict_checker import ConflictChecker, ClashReport

logger = logging.getLogger(__name__)


class PRMEvaluationResult(BaseModel):
    is_valid: bool
    reward: float  # [0.0, 1.0]
    rationale: str
    hard_violations: int = 0
    penalties: Dict[str, float] = Field(default_factory=dict)


class ProcessRewardModel:
    """
    Process Reward Model (PRM) for dense step-level timetable verification.
    """

    def __init__(self, checker: Optional[ConflictChecker] = None):
        self.checker = checker or ConflictChecker()

    def evaluate_step(
        self,
        current_schedule: List[Dict[str, Any]],
        candidate_slot: Dict[str, Any]
    ) -> PRMEvaluationResult:
        """
        Evaluates the marginal transition of adding or modifying candidate_slot in current_schedule.
        Dense Reward Formula:
            R = 0.0 if hard constraint violated
            R = 1.0 - alpha * TransitPenalty - beta * FatiguePenalty - gamma * CapacityPenalty
        """
        # 1. Structural Pre-Checks (HC-08 Lab Lunch Guard & Period bounds)
        subject_type = str(candidate_slot.get("subject_type") or candidate_slot.get("entry_type") or candidate_slot.get("type") or "").upper()
        is_lab = bool(
            candidate_slot.get("is_lab")
            or subject_type in {"P", "LAB", "PRACTICAL"}
            or "LAB" in str(candidate_slot.get("subject", "")).upper()
        )
        raw_duration = candidate_slot.get(
            "duration",
            candidate_slot.get("span_periods", candidate_slot.get("spanPeriods", 2 if is_lab else 1)),
        )
        raw_period = candidate_slot.get("period", 1)
        try:
            duration = int(raw_duration)
            period = int(raw_period)
        except (TypeError, ValueError):
            duration, period = 0, 0

        # The institutional HC-08 contract allows practical blocks of at most
        # two periods, beginning only at these starts. A missing duration on a
        # lab means the standard two-period block; three-period labs are never
        # made valid by selecting a particular start time.
        if is_lab and (
            duration < 1
            or duration > 2
            or period not in (1, 3, 4, 6, 7)
            or period + duration - 1 > 8
        ):
            return PRMEvaluationResult(
                is_valid=False,
                reward=0.0,
                rationale=(
                    "VIOLATES HC-08 LAB CONTINUITY: practical sessions must use 1–2 periods, "
                    "start at Periods 1, 3, 4, 6, or 7, and finish by Period 8."
                ),
                hard_violations=1,
                penalties={"HC-08": 1.0},
            )

        # 2. Hard Constraint Check via ConflictChecker
        augmented = [dict(e) for e in current_schedule]
        slot_id = str(candidate_slot.get("id", ""))
        existing_idx = next((i for i, e in enumerate(augmented) if str(e.get("id", "")) == slot_id), None)
        if existing_idx is not None:
            augmented[existing_idx] = dict(candidate_slot)
        else:
            augmented.append(dict(candidate_slot))

        report: ClashReport = self.checker.detect(augmented)
        if report.total_hard_violations > 0:
            return PRMEvaluationResult(
                is_valid=False,
                reward=0.0,
                rationale=f"PRUNED: Hard clash detected ({report.total_hard_violations} violations: room={report.room_clashes}, fac={report.faculty_clashes}, sec={report.student_clashes}).",
                hard_violations=report.total_hard_violations,
                penalties={"hard_clashes": float(report.total_hard_violations)}
            )

        # 3. Dense Soft Criteria Scoring [0.1, 1.0]
        penalties: Dict[str, float] = {}
        score = 1.0

        # Room capacity fit (SC-05)
        cap = int(candidate_slot.get("room_capacity") or 70)
        enrollment = int(candidate_slot.get("enrollment") or 60)
        if cap >= 120 and enrollment <= 60:
            penalties["capacity_waste"] = 0.10
            score -= 0.10
        elif cap < enrollment:
            penalties["capacity_shortage"] = 0.25
            score -= 0.25

        # Diurnal Shift preference (SC-09: core theory in P3-P5)
        if not is_lab and period in (7, 8):
            penalties["late_evening_theory"] = 0.08
            score -= 0.08

        # Swiss-cheese gaps avoidance (SC-11)
        day = str(candidate_slot.get("day", "")).upper()
        sec = str(candidate_slot.get("section", ""))
        same_day_periods = sorted(
            int(e.get("period", 1))
            for e in augmented
            if str(e.get("day", "")).upper() == day and str(e.get("section", "")) == sec
        )
        for i in range(len(same_day_periods) - 1):
            if same_day_periods[i + 1] - same_day_periods[i] == 2:  # 1-hour idle gap
                penalties["idle_gap"] = 0.12
                score -= 0.12
                break

        dense_reward = round(max(0.1, score), 3)
        return PRMEvaluationResult(
            is_valid=True,
            reward=dense_reward,
            rationale=f"FEASIBLE: Dense PRM reward = {dense_reward}",
            hard_violations=0,
            penalties=penalties
        )


class MCTSNode:
    """A node in the Monte Carlo Tree Search space."""

    def __init__(
        self,
        schedule: List[Dict[str, Any]],
        parent: Optional['MCTSNode'] = None,
        action: Optional[Dict[str, Any]] = None,
        prior_prm: float = 1.0,
        depth: int = 0,
    ):
        self.schedule = schedule
        self.parent = parent
        self.action = action
        self.prior_prm = prior_prm
        self.depth = depth
        self.children: List['MCTSNode'] = []
        self.visits: int = 0
        self.total_value: float = 0.0

    @property
    def q_value(self) -> float:
        return self.total_value / self.visits if self.visits > 0 else 0.0

    def uct_score(self, total_parent_visits: int, exploration_c: float = 1.414) -> float:
        if self.visits == 0:
            return float('inf')
        exploration = exploration_c * self.prior_prm * math.sqrt(math.log(total_parent_visits) / self.visits)
        return self.q_value + exploration


class MCTSLookaheadScheduler:
    """
    PRM-Guided Monte Carlo Tree Search Lookahead Scheduler.
    """

    def __init__(self, prm: Optional[ProcessRewardModel] = None):
        self.prm = prm or ProcessRewardModel()

    def search(
        self,
        base_schedule: List[Dict[str, Any]],
        disrupted_slots: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
        iterations: int = 30,
        exploration_c: float = 1.414,
        allow_period_moves: bool = True,
    ) -> Dict[str, Any]:
        """
        Executes MCTS with dense PRM guidance over candidate schedule slot repairs.
        """
        root = MCTSNode(schedule=list(base_schedule), depth=0)
        best_schedule = list(base_schedule)
        best_depth = 0
        best_score = 0.0
        pruned_branches_count = 0

        for _ in range(iterations):
            node = root

            # 1. Selection
            while node.children:
                total_visits = sum(c.visits for c in node.children) or 1
                node = max(node.children, key=lambda c: c.uct_score(total_visits, exploration_c))

            # 2. Expansion: Generate actions for the next unresolved disrupted slot
            if node.depth >= len(disrupted_slots):
                rollout_val = node.prior_prm
                curr = node
                while curr is not None:
                    curr.visits += 1
                    curr.total_value += rollout_val
                    curr = curr.parent
                continue

            target_slot = disrupted_slots[node.depth]
            # Look up the latest version of target_slot in node.schedule if present
            t_id = str(target_slot.get("id", ""))
            latest_slot = next(
                (e for e in node.schedule if t_id and str(e.get("id", "")) == t_id),
                target_slot,
            )
            candidate_actions = []

            # Generate room candidates
            for rm in available_rooms:
                r_code = str(rm.get("code") or rm.get("roomCode"))
                if r_code not in ConflictChecker.IGNORED_ROOM_CODES:
                    act = dict(latest_slot)
                    act["room"] = r_code
                    act["roomCode"] = r_code
                    act["room_capacity"] = int(rm.get("capacity", 70))
                    candidate_actions.append(act)

            # Generate period candidates
            if allow_period_moves and not latest_slot.get("is_lab"):
                for p in (1, 2, 3, 5, 6):
                    act = dict(latest_slot)
                    act["period"] = p
                    candidate_actions.append(act)

            # Evaluate each candidate action with PRM against committed/already-repaired entries
            # (exclude not-yet-repaired future disrupted slots so their pre-existing clashes
            # do not prematurely prune valid repairs for the current target slot).
            future_disrupted_ids = {
                str(s.get("id", "")) for s in disrupted_slots[node.depth + 1:] if s.get("id")
            }
            eval_base = (
                [e for e in node.schedule if str(e.get("id", "")) not in future_disrupted_ids]
                if future_disrupted_ids
                else node.schedule
            )
            for action in candidate_actions:
                eval_res = self.prm.evaluate_step(eval_base, action)

                if not eval_res.is_valid or eval_res.reward == 0.0:
                    pruned_branches_count += 1
                    continue  # Prune branch immediately!

                # Construct child node
                new_sched = [dict(e) for e in node.schedule]
                act_id = str(action.get("id", ""))
                idx = next((i for i, e in enumerate(new_sched) if str(e.get("id", "")) == act_id), None)
                if idx is not None:
                    new_sched[idx] = dict(action)
                else:
                    new_sched.append(dict(action))

                child_depth = node.depth + 1
                child = MCTSNode(
                    schedule=new_sched,
                    parent=node,
                    action=action,
                    prior_prm=eval_res.reward,
                    depth=child_depth,
                )
                node.children.append(child)

                if (child_depth, eval_res.reward) > (best_depth, best_score):
                    best_depth = child_depth
                    best_score = eval_res.reward
                    best_schedule = new_sched

            # 3. Backpropagation
            rollout_val = node.prior_prm
            curr = node
            while curr is not None:
                curr.visits += 1
                curr.total_value += rollout_val
                curr = curr.parent

        checker = ConflictChecker()
        final_check = checker.detect(best_schedule)

        return {
            "resolved": final_check.total_hard_violations == 0,
            "best_reward": best_score,
            "pruned_branches_count": pruned_branches_count,
            "total_nodes_evaluated": root.visits,
            "repaired_schedule": best_schedule,
            "final_violations": final_check.total_hard_violations,
        }
