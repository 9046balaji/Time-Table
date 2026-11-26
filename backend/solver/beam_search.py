"""
Hierarchical Beam Search Coordinator for CP-SAT Timetabling.

Retains the top-k (beam_width) partial schedules across hierarchical stages
instead of committing greedily to a single branch, mitigating stage starvation
when early stages share faculty or rooms with later stages.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.solver.constraints import ConstraintRules

logger = logging.getLogger(__name__)


@dataclass
class BeamState:
    """Represents one partial schedule branch across hierarchical stages."""

    entries: List[Dict[str, Any]] = field(default_factory=list)
    occupied_room_slots: Set[Tuple[str, str]] = field(default_factory=set)
    occupied_faculty_slots: Set[Tuple[str, str]] = field(default_factory=set)
    failed_stages: int = 0
    total_penalty: float = 0.0
    stage_statuses: List[str] = field(default_factory=list)

    def score_key(self) -> Tuple[int, int, float]:
        """Higher is better: fewer failed stages, more scheduled entries, lower soft penalty."""
        return (-self.failed_stages, len(self.entries), -self.total_penalty)


def _reserve_entries_into_state(
    state: BeamState,
    new_entries: List[Dict[str, Any]],
) -> None:
    """Record room and faculty occupancy for new_entries into a BeamState."""
    for entry in new_entries:
        day_val = str(entry.get("day") or "").strip().upper()[:3]
        try:
            p_start = int(entry.get("period") or 1)
        except (TypeError, ValueError):
            p_start = 1
        try:
            span = max(1, int(entry.get("span_periods") or entry.get("duration_periods") or 1))
        except (TypeError, ValueError):
            span = 1

        time_val = str(entry.get("time_slot_id") or entry.get("slot_id") or "")
        room_val = str(
            entry.get("room") or entry.get("room_id") or entry.get("roomCode") or entry.get("room_code") or ""
        ).strip()
        room_keys = {
            room_val,
            room_val.upper(),
            ConstraintRules.canonical_room_code(room_val),
            ConstraintRules.normalize_string(room_val) if room_val else "",
        } - {None, ""}

        facs: Set[str] = set()
        for key in ("faculty", "faculty_name", "facultyName", "facultyNames", "faculty_ids", "co_faculty"):
            val = entry.get(key)
            if isinstance(val, (list, tuple, set)):
                facs.update(str(item).strip() for item in val if item)
            elif val:
                facs.add(str(val).strip())

        for offset in range(span):
            p_curr = p_start + offset
            day_period = f"{day_val}_{p_curr}" if day_val else ""
            for rk in room_keys:
                if day_period:
                    state.occupied_room_slots.add((rk, day_period))
                if offset == 0 and time_val:
                    state.occupied_room_slots.add((rk, time_val))
            for fv in facs:
                fu = fv.upper()
                f_keys = {
                    fu,
                    ConstraintRules.normalize_string(fu),
                    re.sub(r"[^A-Z0-9]", "", fu),
                } - {""}
                for fk in f_keys:
                    if day_period:
                        state.occupied_faculty_slots.add((fk, day_period))
                    if offset == 0 and time_val:
                        state.occupied_faculty_slots.add((fk, time_val))


class HierarchicalBeamSearch:
    """Bounded beam search over pre-partitioned hierarchical solver stages."""

    def __init__(self, beam_width: int = 2, branch_seeds: int = 2):
        self.beam_width = max(1, int(beam_width))
        self.branch_seeds = max(1, int(branch_seeds))

    def solve(
        self,
        solver_cls: Any,
        base_config: Any,
        stages: List[List[Dict[str, Any]]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_subject_map: Optional[Dict[str, Any]] = None,
        combined_groups: Optional[List[Dict[str, Any]]] = None,
        initial_blocked_rooms: Optional[Set[Tuple[str, str]]] = None,
        initial_blocked_faculty: Optional[Set[Tuple[str, str]]] = None,
        timeout_seconds: float = 30.0,
    ) -> Dict[str, Any]:
        """Run stage-by-stage beam search and return the best assembled schedule."""
        start_t = time.monotonic()
        deadline = start_t + max(1.0, float(timeout_seconds))

        beams: List[BeamState] = [
            BeamState(
                occupied_room_slots=set(initial_blocked_rooms or ()),
                occupied_faculty_slots=set(initial_blocked_faculty or ()),
            )
        ]

        base_seed = int(getattr(base_config, "random_seed", 42) or 42)
        for stage_idx, stage_secs in enumerate(stages):
            stage_sec_ids = {str(s.get("id") or s.get("name") or "").strip() for s in stage_secs}
            stage_subjs = [
                ss for ss in section_subjects
                if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in stage_sec_ids
            ]
            if not stage_subjs:
                for b in beams:
                    b.stage_statuses.append("SKIPPED")
                continue

            next_beams: List[BeamState] = []
            stages_left = max(1, len(stages) - stage_idx)
            for b_idx, beam in enumerate(beams):
                for s_idx in range(self.branch_seeds):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.2:
                        break
                    per_solve_budget = max(0.5, min(remaining / stages_left, 10.0))
                    seed = base_seed + stage_idx * 101 + b_idx * 17 + s_idx
                    stage_cfg = base_config.model_copy(
                        update={
                            "algorithm": "CP-SAT",
                            "use_hierarchical": False,
                            "timeout_seconds": per_solve_budget,
                            "random_seed": seed,
                            "enable_multi_start": False,
                        }
                    )
                    res = solver_cls(stage_cfg).solve(
                        sections=stage_secs,
                        section_subjects=stage_subjs,
                        rooms=rooms,
                        time_slots=time_slots,
                        faculty_subject_map=faculty_subject_map or {},
                        combined_groups=combined_groups,
                        blocked_room_slots=beam.occupied_room_slots,
                        blocked_faculty_slots=beam.occupied_faculty_slots,
                    )
                    st = res.get("status", "UNKNOWN")
                    new_entries = res.get("entries", []) or []
                    penalty = float(res.get("soft_violations", 0) or 0.0)

                    child = BeamState(
                        entries=[dict(e) for e in beam.entries] + [dict(e) for e in new_entries],
                        occupied_room_slots=set(beam.occupied_room_slots),
                        occupied_faculty_slots=set(beam.occupied_faculty_slots),
                        failed_stages=beam.failed_stages + (0 if st in ("OPTIMAL", "FEASIBLE") else 1),
                        total_penalty=beam.total_penalty + penalty,
                        stage_statuses=list(beam.stage_statuses) + [st],
                    )
                    if new_entries:
                        _reserve_entries_into_state(child, new_entries)
                    next_beams.append(child)

            if next_beams:
                next_beams.sort(key=lambda b: b.score_key(), reverse=True)
                beams = next_beams[: self.beam_width]

        best = max(beams, key=lambda b: b.score_key())
        overall_status = (
            "OPTIMAL" if best.failed_stages == 0 and best.entries
            else "PARTIAL" if best.entries
            else "INFEASIBLE"
        )
        return {
            "status": overall_status,
            "entries": best.entries,
            "failed_stages": best.failed_stages,
            "stage_statuses": best.stage_statuses,
            "beam_width": self.beam_width,
            "runtime_seconds": round(time.monotonic() - start_t, 3),
        }
