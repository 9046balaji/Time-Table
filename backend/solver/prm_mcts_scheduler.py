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

    def __init__(
        self,
        checker: Optional[ConflictChecker] = None,
        *,
        max_period: int = 8,
        allowed_lab_starts: Optional[Tuple[int, ...]] = None,
        max_lab_duration: Optional[int] = None,
        late_periods: Optional[Tuple[int, ...]] = None,
        operating_days: Optional[Tuple[str, ...]] = None,
    ):
        self.max_period = max(1, int(max_period))
        self.allowed_lab_starts = tuple(allowed_lab_starts) if allowed_lab_starts is not None else tuple(range(1, self.max_period + 1))
        self.max_lab_duration = int(max_lab_duration) if max_lab_duration is not None else self.max_period
        self.late_periods = set(late_periods) if late_periods is not None else set()
        self.operating_days = operating_days
        self.checker = checker or ConflictChecker(
            operating_days=operating_days,
            max_period=self.max_period,
            allow_dynamic_calendar=True,
        )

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

        # Enforce configured lab continuity bounds (no hardcoded P1/3/4/6/7 or P8 cap).
        if is_lab and (
            duration < 1
            or duration > self.max_lab_duration
            or period not in self.allowed_lab_starts
            or period + duration - 1 > self.max_period
        ):
            return PRMEvaluationResult(
                is_valid=False,
                reward=0.0,
                rationale=(
                    f"VIOLATES HC-08 LAB CONTINUITY: practical session start={period}, "
                    f"duration={duration} outside configured allowed starts/max_period={self.max_period}."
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

        # Late-period preference only when configured (no hardcoded P7-P8 assumption).
        if not is_lab and self.late_periods and period in self.late_periods:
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
        valid_move_periods: Optional[Tuple[int, ...]] = None,
        deadline_monotonic: Optional[float] = None,
        max_time_s: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Executes MCTS with dense PRM guidance over candidate schedule slot repairs.
        """
        root = MCTSNode(schedule=list(base_schedule), depth=0)
        best_schedule = list(base_schedule)
        best_depth = 0
        best_score = 0.0
        pruned_branches_count = 0

        import time
        end = deadline_monotonic if deadline_monotonic is not None else float("inf")
        if max_time_s is not None:
            end = min(end, time.monotonic() + max(0.0, max_time_s))
        def timeout():
            return dict(resolved=False, status="TIMEOUT", validation_status="NOT_EVALUATED",
                        actions_scored=scored, busy_pruned=skipped_busy,
                        repaired_schedule=list(base_schedule), best_reward=best_score,
                        pruned_branches_count=pruned_branches_count, total_nodes_evaluated=root.visits,
                        final_violations=None)
        estimate = 0.0
        scored = 0
        skipped_busy = 0
        for _ in range(iterations):
            if time.monotonic() >= end:
                return timeout()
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
            future_disrupted_ids = {
                str(s["id"]) for s in disrupted_slots[node.depth + 1:] if s.get("id")
            }
            # Cheap rejection only for the exact same physical slot. All
            # survivors still pass through the full PRM and final checker.
            busy = set()
            if latest_slot.get("time_slot_id") is not None:
                busy = {str(e["room_id"]) for e in node.schedule
                        if e.get("room_id") is not None
                        and e.get("time_slot_id") == latest_slot["time_slot_id"]
                        and str(e.get("id")) != t_id
                        and str(e.get("id")) not in future_disrupted_ids}

            # Generate room candidates
            for rm in available_rooms:
                if rm.get("id") is not None and str(rm["id"]) in busy:
                    skipped_busy += 1
                    pruned_branches_count += 1
                    continue
                r_code = str(rm.get("code") or rm.get("roomCode"))
                if r_code not in ConflictChecker.IGNORED_ROOM_CODES:
                    act = dict(latest_slot)
                    act["room"] = r_code
                    act["roomCode"] = r_code
                    if rm.get("id") is not None:
                        act["room_id"] = rm["id"]
                    if rm.get("room_type"):
                        act["room_type"] = rm["room_type"]
                    act["room_capacity"] = int(rm.get("capacity", 70))
                    candidate_actions.append(act)

            # Generate period candidates from configured calendar bounds (not hardcoded 1,2,3,5,6).
            if allow_period_moves and not latest_slot.get("is_lab"):
                move_periods = valid_move_periods if valid_move_periods is not None else tuple(range(1, self.prm.max_period + 1))
                for p in move_periods:
                    act = dict(latest_slot)
                    act["period"] = p
                    candidate_actions.append(act)

            # Evaluate each candidate action with PRM against committed/already-repaired entries
            # (exclude not-yet-repaired future disrupted slots so their pre-existing clashes
            # do not prematurely prune valid repairs for the current target slot).
            eval_base = (
                [e for e in node.schedule if str(e.get("id", "")) not in future_disrupted_ids]
                if future_disrupted_ids
                else node.schedule
            )
            for action in candidate_actions:
                start = time.monotonic()
                if start + estimate >= end:
                    return timeout()
                eval_res = self.prm.evaluate_step(eval_base, action)
                scored += 1
                estimate = max(estimate, (time.monotonic() - start) * 1.25)
                if time.monotonic() >= end:
                    return timeout()

                if not eval_res.is_valid or eval_res.reward == 0.0:
                    pruned_branches_count += 1
                    continue  # Prune branch immediately!

                # Construct child node
                # Descendants replace the changed row, never mutate siblings.
                new_sched = list(node.schedule)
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
        if time.monotonic() + estimate >= end:
            return timeout()
        final_check = checker.detect(best_schedule)
        if time.monotonic() >= end:
            return timeout()

        return {
            "resolved": final_check.total_hard_violations == 0,
            "best_reward": best_score,
            "pruned_branches_count": pruned_branches_count,
            "total_nodes_evaluated": root.visits,
            "actions_scored": scored, "busy_pruned": skipped_busy,
            "repaired_schedule": best_schedule,
            "final_violations": final_check.total_hard_violations,
        }
