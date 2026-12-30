import logging
from typing import Dict, List, Any, Set, Optional, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class DestructionOperatorPlan(BaseModel):
    operator_name: str
    target_slot_id: str
    rationale: str
    unfrozen_slot_ids: List[str]
    freeze_boundary: Dict[str, Any] = Field(default_factory=dict)
    estimated_solver_scope_pct: float = 1.0


class AdaptiveLNSEngine:
    """
    LLM & Laya-Guided Adaptive Large Neighborhood Search (AdaptiveLNS) Engine.
    
    Dynamically analyzes the structural clash topology and formulates the minimal
    destructive neighborhood operator (Room, Faculty, Temporal, or Hybrid) to repair
    conflicts in sub-150ms without creating ripple cascades across the university schedule.
    """

    MAX_NEIGHBORHOOD_SIZE = 8

    @classmethod
    def select_adaptive_operator(
        cls,
        disrupted_slot: Dict[str, Any],
        clash_type: str,
        all_entries: List[Dict[str, Any]],
        max_unfrozen: int = MAX_NEIGHBORHOOD_SIZE
    ) -> DestructionOperatorPlan:
        """
        Selects the optimal destruction operator based on the clash structural signature.
        """
        slot_id = str(disrupted_slot.get("id") or "")
        unfrozen: Set[str] = {slot_id} if slot_id else set()

        target_rm = str(disrupted_slot.get("room") or disrupted_slot.get("roomCode") or "").upper()
        target_day = str(disrupted_slot.get("day") or "").upper()
        target_period = int(disrupted_slot.get("period") or 1)
        target_fac = str(disrupted_slot.get("faculty") or disrupted_slot.get("facultyName") or "").upper()
        target_sec = str(disrupted_slot.get("section") or "").upper()

        clash_norm = clash_type.upper()

        # 1. Room-Centric Conflict -> ROOM_DESTRUCTION Operator
        if "ROOM" in clash_norm or "CAPACITY" in clash_norm:
            # Unfreeze slots sharing the same physical venue on the same day
            for e in all_entries:
                if len(unfrozen) >= max_unfrozen:
                    break
                e_id = str(e.get("id", ""))
                e_rm = str(e.get("room") or e.get("roomCode") or "").upper()
                e_day = str(e.get("day") or "").upper()
                if e_id not in unfrozen and e_rm == target_rm and e_day == target_day:
                    unfrozen.add(e_id)

            observed_days = sorted({str(e.get("day") or "").strip().upper() for e in all_entries if e.get("day")})
            return DestructionOperatorPlan(
                operator_name="ROOM_NEIGHBORHOOD_DESTRUCTION",
                target_slot_id=slot_id,
                rationale=f"Localized room destruction around {target_rm} on {target_day} to find alternate vacant venue.",
                unfrozen_slot_ids=sorted(list(unfrozen)),
                freeze_boundary={"locked_days": [d for d in observed_days if d != target_day]},
                estimated_solver_scope_pct=round((len(unfrozen) / max(len(all_entries), 1)) * 100, 2)
            )

        # 2. Faculty-Centric Conflict -> FACULTY_ROTATION Operator
        elif "FACULTY" in clash_norm or "ALI" in clash_norm or "WORKLOAD" in clash_norm:
            # Unfreeze slots where the instructor is scheduled on the same day to allow intraday rotation
            for e in all_entries:
                if len(unfrozen) >= max_unfrozen:
                    break
                e_id = str(e.get("id", ""))
                e_fac = str(e.get("faculty") or e.get("facultyName") or "").upper()
                e_day = str(e.get("day") or "").upper()
                if e_id not in unfrozen and target_fac and target_fac in e_fac and e_day == target_day:
                    unfrozen.add(e_id)

            return DestructionOperatorPlan(
                operator_name="FACULTY_ROTATION_DESTRUCTION",
                target_slot_id=slot_id,
                rationale=f"Unfreezing schedule for instructor {target_fac} on {target_day} to balance intraday periods.",
                unfrozen_slot_ids=sorted(list(unfrozen)),
                freeze_boundary={"target_faculty": target_fac, "target_day": target_day},
                estimated_solver_scope_pct=round((len(unfrozen) / max(len(all_entries), 1)) * 100, 2)
            )

        # 3. Temporal / Diurnal / Marathon Conflict -> TEMPORAL_WINDOW_SHIFT Operator
        elif "TEMPORAL" in clash_norm or "SLUMP" in clash_norm or "MARATHON" in clash_norm or "QUOTA" in clash_norm:
            # Unfreeze the section's adjacent periods on the target day
            for e in all_entries:
                if len(unfrozen) >= max_unfrozen:
                    break
                e_id = str(e.get("id", ""))
                e_sec = str(e.get("section") or "").upper()
                e_day = str(e.get("day") or "").upper()
                e_per = int(e.get("period") or 1)
                if e_id not in unfrozen and e_sec == target_sec and e_day == target_day and abs(e_per - target_period) <= 2:
                    unfrozen.add(e_id)

            return DestructionOperatorPlan(
                operator_name="TEMPORAL_WINDOW_SHIFT",
                target_slot_id=slot_id,
                rationale=f"Temporal window shift for {target_sec} on {target_day} around P{target_period} to eliminate cognitive strain.",
                unfrozen_slot_ids=sorted(list(unfrozen)),
                freeze_boundary={"target_section": target_sec, "target_day": target_day},
                estimated_solver_scope_pct=round((len(unfrozen) / max(len(all_entries), 1)) * 100, 2)
            )

        # 4. Default -> HYBRID_BIPARTITE_DESTROY Operator
        else:
            # Unfreeze immediate colliding room + colliding section slot
            for e in all_entries:
                if len(unfrozen) >= max_unfrozen:
                    break
                e_id = str(e.get("id", ""))
                e_day = str(e.get("day") or "").upper()
                e_per = int(e.get("period") or 1)
                if e_id not in unfrozen and e_day == target_day and e_per == target_period:
                    unfrozen.add(e_id)

            return DestructionOperatorPlan(
                operator_name="HYBRID_BIPARTITE_DESTROY",
                target_slot_id=slot_id,
                rationale=f"Hybrid destruction of time coordinate ({target_day} P{target_period}) to decouple mutual dependencies.",
                unfrozen_slot_ids=sorted(list(unfrozen)),
                freeze_boundary={"target_day": target_day, "target_period": target_period},
                estimated_solver_scope_pct=round((len(unfrozen) / max(len(all_entries), 1)) * 100, 2)
            )
