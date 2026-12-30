"""
Hierarchical Beam Search Coordinator for CP-SAT Timetabling.

Retains the top-k (beam_width) partial schedules across hierarchical stages
instead of committing greedily to a single branch, mitigating stage starvation
when early stages share faculty or rooms with later stages.
"""

from __future__ import annotations

import logging
import os
import re
import time
from backend.solver.dispatch_outcome import measured
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.redis_beam_cache import RedisBeamCache
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.redis_beam_cache import RedisBeamCache

logger = logging.getLogger(__name__)


@dataclass
class BeamState:
    """Represents one partial schedule branch across hierarchical stages."""

    entries: List[Dict[str, Any]] = field(default_factory=list)
    occupied_room_slots: Set[Tuple[str, str]] = field(default_factory=set)
    occupied_faculty_slots: Set[Tuple[str, str]] = field(default_factory=set)
    occupied_section_slots: Set[Tuple[str, str]] = field(default_factory=set)
    locked_slot_assignments: List[Dict[str, Any]] = field(default_factory=list)
    failed_stages: int = 0
    total_penalty: float = 0.0
    stage_statuses: List[str] = field(default_factory=list)

    def score_key(self) -> Tuple[int, int, float]:
        """Higher is better: fewer failed stages, more scheduled entries, lower soft penalty."""
        return (-self.failed_stages, len(self.entries), -self.total_penalty)


def _tight_stages(stages, subjects, solver_cls):
    """Keep cohorts intact and schedule constrained resource demand first."""
    loads = {}
    for row in subjects:
        key = str(row.get("section_id") or row.get("sectionId") or "").strip()
        load = loads.setdefault(key, [0, 0, 0])
        count = int(row.get("total_slots_needed") or 0)
        typ = str(row.get("subject_type") or row.get("activity_type") or "").upper()
        classify = getattr(solver_cls, "is_minors_subject", None)
        if typ in {"MINORS", "HONORS", "M_H", "MINOR", "HONOR"} or (
            classify and classify(row.get("subject_code"), typ, row.get("name") or row.get("subject_name"))
        ):
            load[0] += count
        if row.get("activity_type") == "P" or typ in ("P", "LAB", "IDP"):
            load[1] += count
        load[2] += count
    def priority(stage):
        values = [loads.get(str(s.get("id") or s.get("name") or "").strip(), (0, 0, 0)) for s in stage]
        # Place the least flexible protected cohorts before competing
        # cohorts can reserve their room or faculty coordinates.
        if any(v[0] for v in values):
            return (0, -sum(v[0] for v in values), -sum(v[1] for v in values))
        return (1, -sum(v[1] for v in values))
    return sorted(stages, key=priority)


def _reserve_entries_into_state(
    state: BeamState,
    new_entries: List[Dict[str, Any]],
    overlaps=None,
) -> None:
    """Record room and faculty occupancy for new_entries into a BeamState."""
    # CP-SAT emits one row per occupied period (so a 2-period lab appears as
    # two rows e.g. p=3 and p=4 both carrying span_periods=2). Only expand a
    # row across ``range(span)`` when adjacent rows of that block are absent
    # (e.g. compact/synthetic summary entries), never double-expanding into p+1.
    emitted_block_periods: Dict[Tuple[str, str, str, str], Set[int]] = {}
    for entry in new_entries:
        day_val = str(entry.get("day") or "").strip().upper()[:3]
        sec_val = str(entry.get("section") or entry.get("section_id") or "").strip().upper()
        room_val = str(
            entry.get("room") or entry.get("room_id") or entry.get("roomCode") or entry.get("room_code") or ""
        ).strip().upper()
        sub_val = str(
            entry.get("subject_code") or entry.get("subjectCode") or entry.get("subject_id") or ""
        ).strip().upper()
        try:
            p_start = int(entry.get("period") or 1)
        except (TypeError, ValueError):
            p_start = 1
        if day_val:
            emitted_block_periods.setdefault((sec_val, sub_val, room_val, day_val), set()).add(p_start)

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

        sec_val = str(entry.get("section") or entry.get("section_id") or "").strip().upper()
        room_val = str(
            entry.get("room") or entry.get("room_id") or entry.get("roomCode") or entry.get("room_code") or ""
        ).strip()
        room_upper = room_val.upper()
        sub_val = str(
            entry.get("subject_code") or entry.get("subjectCode") or entry.get("subject_id") or ""
        ).strip().upper()
        entry_type_u = str(
            entry.get("entry_type") or entry.get("type") or entry.get("subject_type") or ""
        ).strip().upper()
        has_explicit_slot = entry.get("time_slot_id") is not None or entry.get("slot_id") is not None
        if has_explicit_slot or entry_type_u in ("L", "T", "LIB", "LIBRARY", "COUNSELLING", "SL", "SL_EL", "CRT", "OE"):
            span = 1
        elif span > 1 and day_val:
            siblings = emitted_block_periods.get((sec_val, sub_val, room_upper, day_val), set())
            if ((p_start + 1) in siblings) or ((p_start - 1) in siblings):
                span = 1

        time_val = str(entry.get("time_slot_id") or entry.get("slot_id") or "")
        is_virtual_room = (
            not room_val
            or "VIRTUAL" in room_upper
            or "__CLASS_ONLY__" in room_upper
            or room_upper.startswith("ROOM-PENDING")
        )
        room_keys = (
            set()
            if is_virtual_room
            else {
                room_val,
                room_upper,
                ConstraintRules.canonical_room_code(room_val),
                ConstraintRules.normalize_string(room_val),
            }
            - {None, ""}
        )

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
            if sec_val and day_period:
                state.occupied_section_slots.add((sec_val, day_period))
            for rk in room_keys:
                if day_period:
                    state.occupied_room_slots.add((rk, day_period))
                if offset == 0 and time_val:
                    state.occupied_room_slots.add((rk, time_val))
                    for other in (overlaps or {}).get(time_val, ()):
                        state.occupied_room_slots.add((rk, other))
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
                        for other in (overlaps or {}).get(time_val, ()):
                            state.occupied_faculty_slots.add((fk, other))


class HierarchicalBeamSearch:
    """Bounded beam search over pre-partitioned hierarchical solver stages."""

    def __init__(self, beam_width: int = 2, branch_seeds: int = 2):
        self.beam_width = max(1, int(beam_width))
        self.branch_seeds = max(1, int(branch_seeds))

    @measured("BEAM")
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
        global_minors_honors_scope: bool = False,
        extra_solver_kwargs: Optional[Dict[str, Any]] = None,
        warm_start_hints: Optional[List[Dict[str, Any]]] = None,
        *, _allow_frontier_restart: bool = True,
    ) -> Dict[str, Any]:
        """Run stage-by-stage beam search and return the best assembled schedule."""
        start_t = time.monotonic()
        deadline = start_t + max(0.0, float(timeout_seconds))
        extra_kw = dict(extra_solver_kwargs or {})
        if extra_kw.get("deadline_monotonic") is not None:
            deadline = min(deadline, float(extra_kw["deadline_monotonic"]))
        extra_kw["deadline_monotonic"] = deadline
        cancel = extra_kw.get("cancel_check")
        def cancelled():
            return callable(cancel) and cancel()

        def interrupted():
            return dict(status="CANCELLED", entries=[], beam_width=self.beam_width,
                        is_complete=False, optimality_scope="NONE",
                        solver_diagnostics={"dispatch":dict(actual_executed_solver="BEAM",fallback_reason=None)})
        if cancelled():
            return interrupted()
        if warm_start_hints == []:
            # Retry and per-section fallback solves inherit this setting too.
            base_config = base_config.model_copy(update={"auto_warm_start": False})
        cache = RedisBeamCache()
        run_id = uuid.uuid4().hex[:12]
        cpu_total = os.cpu_count() or 8

        beams: List[BeamState] = [
            BeamState(
                occupied_room_slots=set(initial_blocked_rooms or ()),
                occupied_faculty_slots=set(initial_blocked_faculty or ()),
            )
        ]

        # Beam owns decomposition. Children solve flat models by design.
        base_config = base_config.model_copy(update={"use_beam_search": False})
        base_seed = int(getattr(base_config, "random_seed", 42) or 42)
        from .csat_solver import _cross_shift_overlap_pairs
        overlaps = {}
        for left, right in _cross_shift_overlap_pairs(time_slots):
            overlaps.setdefault(str(left), set()).add(str(right))
            overlaps.setdefault(str(right), set()).add(str(left))
        # The hint generator does not use a router. Importing the service here
        # eagerly probes remote endpoints before the first stage can run.
        hints_by_section: Dict[str, List[Dict[str, Any]]] = {}
        global_hints = warm_start_hints
        if global_hints is None and getattr(base_config, "auto_warm_start", True) and deadline - time.monotonic() > 1:
            try:
                from app.services.laya_cpsat_integrator import LayaCPSATIntegrator

                global_hints = LayaCPSATIntegrator.generate_warm_start_hints(
                    sections=[s for stg in stages for s in stg],
                    section_subjects=section_subjects,
                    rooms=rooms,
                    time_slots=time_slots,
                    run_id=run_id,
                    caller="beam_search",
                )
            except Exception:
                logger.debug("Beam hint generation failed", exc_info=True)
        for hint in global_hints or []:
            hints_by_section.setdefault(str(hint.get("section_id")), []).append(hint)

        total_sections_count = getattr(base_config, "total_sections", None) or sum(len(s) for s in stages)
        inject_inst_cfg = getattr(base_config, "inject_institutional_slots", None)
        stages = _tight_stages(stages, section_subjects, solver_cls)
        stage_subj_counts: List[int] = []
        for _stg in stages:
            _ids = {str(s.get("id") or s.get("name") or "").strip() for s in _stg}
            _cnt = sum(
                1 for ss in section_subjects
                if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in _ids
            )
            stage_subj_counts.append(max(1, _cnt))

        def _filter_combined_groups_for_secs(secs_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            if not combined_groups:
                return []
            tokens: Set[str] = set()
            for s_obj in secs_list:
                for raw_tok in (s_obj.get("name"), s_obj.get("id")):
                    if raw_tok is not None:
                        u_tok = str(raw_tok).strip().upper()
                        tokens.add(u_tok)
                        tokens.add(u_tok.replace("-A", ""))
            out_grps: List[Dict[str, Any]] = []
            for grp in combined_groups:
                if isinstance(grp, dict):
                    g_secs = grp.get("section_ids") or []
                else:
                    g_secs = getattr(grp, "section_ids", None) or []
                g_tokens = set()
                for g_s in g_secs:
                    if g_s is not None:
                        ug = str(g_s).strip().upper()
                        g_tokens.add(ug)
                        g_tokens.add(ug.replace("-A", ""))
                if tokens & g_tokens:
                    out_grps.append(grp)
            return out_grps

        def _collect_combined_locks(
            emitted_entries: List[Dict[str, Any]],
            source_sec_names_u: Set[str],
            excluded_partner_names_u: Set[str],
        ) -> List[Dict[str, Any]]:
            if not combined_groups or not emitted_entries:
                return []
            emitted_locks: List[Dict[str, Any]] = []
            for grp in combined_groups:
                if isinstance(grp, dict):
                    raw_p = grp.get("primary_section")
                    raw_refs = grp.get("section_ids") or []
                    sec_partners = grp.get("secondary_sections") or (raw_refs[1:] if len(raw_refs) >= 2 else [])
                    raw_subj_tokens = list(grp.get("subject_ids") or [])
                    if not raw_subj_tokens:
                        raw_subj_tokens = [k for k in (grp.get("subject_code"), grp.get("subject_name")) if k]
                    grp_room = str(grp.get("room_id") or "").strip().upper()
                    is_exact_group = grp.get("policy_exact_binding") is True
                else:
                    raw_p = getattr(grp, "primary_section", None)
                    raw_refs = getattr(grp, "section_ids", None) or []
                    sec_partners = getattr(grp, "secondary_sections", None) or (raw_refs[1:] if len(raw_refs) >= 2 else [])
                    raw_subj_tokens = [k for k in (getattr(grp, "subject_code", None), getattr(grp, "subject_name", None)) if k]
                    grp_room = str(getattr(grp, "room_id", None) or "").strip().upper()
                    is_exact_group = False
                refs = [str(r).strip().upper() for r in raw_refs if r is not None]
                primary_ref = str(raw_p).strip().upper() if raw_p else (refs[0] if refs else "")
                if not primary_ref or not sec_partners:
                    continue
                out_partners = [
                    str(r).strip().upper()
                    for r in sec_partners
                    if r is not None and not any(
                        str(r).strip().upper() == ex or str(r).strip().upper().replace("-A", "") == ex.replace("-A", "")
                        for ex in excluded_partner_names_u
                    )
                ]
                primary_in_src = any(
                    primary_ref == sn or primary_ref.replace("-A", "") == sn.replace("-A", "")
                    for sn in source_sec_names_u
                )
                if not (primary_in_src and out_partners):
                    continue
                subj_tokens = {str(sk).strip().upper() for sk in raw_subj_tokens if sk}
                subj_base_tokens = {solver_cls.get_base_subject_code(tok) for tok in subj_tokens if tok}
                for ent in emitted_entries:
                    e_sec = str(ent.get("section") or ent.get("section_id") or "").strip().upper()
                    if not (e_sec == primary_ref or e_sec.replace("-A", "") == primary_ref.replace("-A", "")):
                        continue
                    is_lab_entry = (
                        str(ent.get("entry_type") or ent.get("type") or "").upper() in ("P", "LAB", "IDP")
                        or int(ent.get("span_periods") or ent.get("spanPeriods") or 1) >= 2
                    )
                    if is_lab_entry and not is_exact_group:
                        continue
                    e_sub = str(ent.get("subject_code") or ent.get("subject_id") or "").strip().upper()
                    e_sub_name = str(ent.get("subject_name") or ent.get("subject") or "").strip().upper()
                    e_base = solver_cls.get_base_subject_code(e_sub)
                    sub_match = (
                        not subj_tokens
                        or e_sub in subj_tokens
                        or e_sub_name in subj_tokens
                        or (e_base and (e_base in subj_tokens or e_base in subj_base_tokens))
                    )
                    if not sub_match:
                        continue
                    e_room = str(ent.get("room") or ent.get("room_id") or ent.get("room_code") or "").strip().upper()
                    if not is_lab_entry and grp_room and e_room:
                        if ConstraintRules.canonical_room_code(grp_room) != ConstraintRules.canonical_room_code(e_room):
                            continue
                    for partner in out_partners:
                        emitted_locks.append({
                            "section_id": partner,
                            "subject_code": ent.get("subject_code"),
                            "subject_name": ent.get("subject_name"),
                            "subject_id": ent.get("subject_id"),
                            "room_id": ent.get("room") or ent.get("room_id"),
                            "slot_id": ent.get("time_slot_id") or ent.get("slot_id"),
                            "day": ent.get("day"),
                            "period": ent.get("period"),
                            "faculty": ent.get("faculty") or ent.get("facultyName") or "",
                            "faculty_name": ent.get("faculty") or ent.get("facultyName") or "",
                            "entry_type": ent.get("entry_type"),
                        })
            return emitted_locks

        for stage_idx, stage_secs in enumerate(stages):
            if cancelled():
                return interrupted()
            stage_sec_ids = {str(s.get("id") or s.get("name") or "").strip() for s in stage_secs}
            stage_sec_names_u = {
                str(tok).strip().upper()
                for s in stage_secs
                for tok in (s.get("name"), s.get("id"))
                if tok is not None
            }
            stage_sec_tokens = set(stage_sec_names_u) | {t.replace("-A", "") for t in stage_sec_names_u}
            stage_combined_groups = _filter_combined_groups_for_secs(stage_secs)
            stage_subjs = [
                ss for ss in section_subjects
                if str(ss.get("section_id") or ss.get("sectionId") or "").strip() in stage_sec_ids
            ]
            if not stage_subjs:
                for b in beams:
                    b.stage_statuses.append("SKIPPED")
                continue

            stage_hints: List[Dict[str, Any]] = []
            for s in stage_secs:
                stage_hints.extend(hints_by_section.get(str(s.get("id")), []))
            cache_context = {
                **{k: v for k, v in extra_kw.items() if k not in {"deadline_monotonic", "cancel_check"}},
                "auto_warm_start": getattr(base_config, "auto_warm_start", True),
                "stage_hints": stage_hints,
            }

            stages_left = max(1, len(stages) - stage_idx)
            rem_now = max(0.0, deadline - time.monotonic())
            if rem_now <= 0.2:
                break

            # Branches run in parallel across threads (OR-Tools C++ releases the GIL),
            # so each branch receives the full per-stage wall-clock slice.
            stage_slice = rem_now / stages_left
            rem_subj_weight = max(1, sum(stage_subj_counts[stage_idx:]))
            weighted_slice = rem_now * (stage_subj_counts[stage_idx] / rem_subj_weight)
            effective_seeds = 1 if stage_slice < 12.0 else self.branch_seeds
            staged = getattr(base_config, "solver_mode", None) == "two_stage"
            if staged:
                # A small cohort can still consume the last legal faculty or
                # room window. Keep distinct histories even on cheap stages.
                # Replenish width without changing fan-out at a wall-clock threshold.
                effective_seeds = min(self.branch_seeds, max(1, (self.beam_width + len(beams) - 1) // len(beams)))
            active_beams = beams[:1] if (not staged and len(stage_secs) == 1 and len(stage_subjs) <= 6) else beams
            active_branches = max(1, len(active_beams) * effective_seeds)
            max_stage_cap = 24.0 if len(stage_secs) >= 4 else (18.0 if len(stage_secs) >= 2 else 12.0)
            per_solve_budget = max(0.5, min(max(stage_slice, weighted_slice), max_stage_cap))
            per_branch_workers = max(2, min(8, cpu_total // active_branches))

            solver_name = getattr(solver_cls, "__name__", str(solver_cls))
            solver_tag = solver_name if solver_name in ("CPSATSolver", "CSATSolver") else f"{solver_name}:{id(solver_cls)}"

            def _expand_branch(b_idx: int, beam: BeamState, s_idx: int) -> BeamState:
                if cancelled() or time.monotonic() >= deadline:
                    return beam
                seed = base_seed + stage_idx * 101 + b_idx * 17 + s_idx
                if staged:
                    seed = base_seed + b_idx + s_idx
                stage_locks = [
                    lk for lk in beam.locked_slot_assignments
                    if str(lk.get("section_id") or "").strip().upper() in stage_sec_tokens
                    or str(lk.get("section_id") or "").strip().upper().replace("-A", "") in stage_sec_tokens
                ]
                cache_key = cache.build_stage_key(
                    stage_secs=stage_secs,
                    stage_subjs=stage_subjs,
                    blocked_rooms=beam.occupied_room_slots,
                    blocked_faculty=beam.occupied_faculty_slots,
                    seed=seed,
                    global_minors_scope=global_minors_honors_scope,
                    soft_slack=False,
                    locked_assignments=stage_locks,
                    solver_tag=solver_tag,
                    extra_sig=cache_context,
                )
                cached = cache.get_stage_result(cache_key)
                if cached is not None:
                    res = cached
                else:
                    stage_cfg = base_config.model_copy(
                        update={
                            "algorithm": "CP-SAT",
                            "use_hierarchical": False,
                            "timeout_seconds": per_solve_budget,
                            "random_seed": seed,
                            "enable_multi_start": False,
                            "total_sections": total_sections_count,
                            "inject_institutional_slots": inject_inst_cfg,
                            "global_minors_honors_scope": global_minors_honors_scope,
                            "num_search_workers": per_branch_workers,
                        }
                    )
                    res = solver_cls(stage_cfg).solve(
                        sections=stage_secs,
                        section_subjects=stage_subjs,
                        rooms=rooms,
                        time_slots=time_slots,
                        faculty_subject_map=faculty_subject_map or {},
                        combined_groups=stage_combined_groups,
                        blocked_room_slots=beam.occupied_room_slots,
                        blocked_faculty_slots=beam.occupied_faculty_slots,
                        locked_slot_assignments=stage_locks or None,
                        warm_start_hints=stage_hints,
                        **extra_kw,
                    )
                    if res.get("status") in ("OPTIMAL", "FEASIBLE"):
                        cache.set_stage_result(cache_key, res)

                st = res.get("status", "UNKNOWN")
                new_entries = res.get("entries", []) or []

                # If a multi-section stage hits UNKNOWN (timeout) with 0 entries,
                # decompose into 1-section sub-stages so CP-SAT solves smaller models.
                if st == "UNKNOWN" and not new_entries and len(stage_secs) >= 2 and (deadline - time.monotonic()) > 2.0:
                    logger.warning(
                        "[BeamSearch] Stage %d (%s) hit UNKNOWN (budget=%.2fs); decomposing into %d 1-section sub-stages.",
                        stage_idx + 1,
                        [str(s.get("name") or s.get("id")) for s in stage_secs],
                        per_solve_budget,
                        len(stage_secs),
                    )
                    sub_entries: List[Dict[str, Any]] = []
                    sub_rooms = set(beam.occupied_room_slots)
                    sub_facs = set(beam.occupied_faculty_slots)
                    sub_locks = list(stage_locks)
                    done_sub_names_u: Set[str] = set()
                    sub_pen = 0.0
                    sub_ok = True
                    for sub_idx, sec_single in enumerate(stage_secs):
                        if cancelled():
                            return beam
                        sub_rem = deadline - time.monotonic()
                        if sub_rem <= 0.5:
                            sub_ok = False
                            break
                        sec_id_single = str(sec_single.get("id") or sec_single.get("name") or "").strip()
                        sec_single_names_u = {
                            str(tok).strip().upper()
                            for tok in (sec_single.get("name"), sec_single.get("id"))
                            if tok is not None
                        }
                        sec_single_locks = [
                            lk for lk in sub_locks
                            if str(lk.get("section_id") or "").strip().upper() in sec_single_names_u
                            or str(lk.get("section_id") or "").strip().upper().replace("-A", "") in {t.replace("-A", "") for t in sec_single_names_u}
                        ]
                        sec_subjs_single = [
                            ss for ss in stage_subjs
                            if str(ss.get("section_id") or ss.get("sectionId") or "").strip() == sec_id_single
                        ]
                        if not sec_subjs_single:
                            done_sub_names_u.update(sec_single_names_u)
                            continue
                        sub_budget = max(1.0, min(sub_rem / max(1, len(stage_secs) - sub_idx), 10.0))
                        sub_cfg = base_config.model_copy(
                            update={
                                "algorithm": "CP-SAT",
                                "use_hierarchical": False,
                                "timeout_seconds": sub_budget,
                                "random_seed": seed + sub_idx * 7,
                                "enable_multi_start": False,
                                "total_sections": total_sections_count,
                                "inject_institutional_slots": inject_inst_cfg,
                                "global_minors_honors_scope": global_minors_honors_scope,
                                "num_search_workers": per_branch_workers,
                            }
                        )
                        sub_res = solver_cls(sub_cfg).solve(
                            sections=[sec_single],
                            section_subjects=sec_subjs_single,
                            rooms=rooms,
                            time_slots=time_slots,
                            faculty_subject_map=faculty_subject_map or {},
                            combined_groups=_filter_combined_groups_for_secs([sec_single]),
                            blocked_room_slots=sub_rooms,
                            blocked_faculty_slots=sub_facs,
                            locked_slot_assignments=sec_single_locks or None,
                            **extra_kw,
                        )
                        s_ents = sub_res.get("entries", []) or []
                        if not s_ents and sub_res.get("status") == "INFEASIBLE" and (deadline - time.monotonic()) > 1.5:
                            logger.warning(
                                "[BeamSearch] Sub-stage %s hit INFEASIBLE; retrying with soft_quota_slack=True (daily cap frozen).",
                                sec_single.get("name") or sec_id_single,
                            )
                            sub_res = solver_cls(sub_cfg).solve(
                                sections=[sec_single],
                                section_subjects=sec_subjs_single,
                                rooms=rooms,
                                time_slots=time_slots,
                                faculty_subject_map=faculty_subject_map or {},
                                combined_groups=_filter_combined_groups_for_secs([sec_single]),
                                blocked_room_slots=sub_rooms,
                                blocked_faculty_slots=sub_facs,
                                locked_slot_assignments=sec_single_locks or None,
                                allow_soft_quota_slack=True,
                                **extra_kw,
                            )
                            s_ents = sub_res.get("entries", []) or []
                        done_sub_names_u.update(sec_single_names_u)
                        if s_ents:
                            sub_entries.extend(s_ents)
                            sub_pen += float(sub_res.get("soft_violations", 0) or 0.0)
                            tmp_state = BeamState(occupied_room_slots=sub_rooms, occupied_faculty_slots=sub_facs)
                            _reserve_entries_into_state(tmp_state, s_ents, overlaps)
                            sub_rooms = tmp_state.occupied_room_slots
                            sub_facs = tmp_state.occupied_faculty_slots
                            sub_locks.extend(_collect_combined_locks(s_ents, sec_single_names_u, done_sub_names_u))
                        else:
                            sub_ok = False
                    if sub_entries:
                        new_entries = sub_entries
                        st = "FEASIBLE" if sub_ok else "PARTIAL"
                        res = {"status": st, "entries": new_entries, "soft_violations": sub_pen}

                # Daily faculty cap stays strictly frozen across retries (no hardcoded override to 8).
                if st == "INFEASIBLE" and not new_entries and (deadline - time.monotonic()) > 1.5:
                    logger.warning(
                        "[BeamSearch] Stage %d (%s) hit INFEASIBLE; retrying with allow_soft_quota_slack=True (daily cap frozen).",
                        stage_idx + 1,
                        [str(s.get("name") or s.get("id")) for s in stage_secs],
                    )
                    fb_key = cache.build_stage_key(
                        stage_secs=stage_secs,
                        stage_subjs=stage_subjs,
                        blocked_rooms=beam.occupied_room_slots,
                        blocked_faculty=beam.occupied_faculty_slots,
                        seed=seed,
                        global_minors_scope=global_minors_honors_scope,
                        soft_slack=True,
                        locked_assignments=stage_locks,
                        solver_tag=solver_tag,
                        extra_sig=cache_context,
                    )
                    res_fb = cache.get_stage_result(fb_key)
                    if res_fb is None:
                        fb_cfg = base_config.model_copy(
                            update={
                                "algorithm": "CP-SAT",
                                "use_hierarchical": False,
                                "timeout_seconds": max(0.5, min(per_solve_budget, deadline - time.monotonic())),
                                "random_seed": seed,
                                "enable_multi_start": False,
                                "total_sections": total_sections_count,
                                "inject_institutional_slots": inject_inst_cfg,
                                "global_minors_honors_scope": global_minors_honors_scope,
                                "num_search_workers": per_branch_workers,
                            }
                        )
                        res_fb = solver_cls(fb_cfg).solve(
                            sections=stage_secs,
                            section_subjects=stage_subjs,
                            rooms=rooms,
                            time_slots=time_slots,
                            faculty_subject_map=faculty_subject_map or {},
                            combined_groups=stage_combined_groups,
                            blocked_room_slots=beam.occupied_room_slots,
                            blocked_faculty_slots=beam.occupied_faculty_slots,
                            locked_slot_assignments=stage_locks or None,
                            allow_soft_quota_slack=True,
                            **extra_kw,
                        )
                        if res_fb.get("entries"):
                            cache.set_stage_result(fb_key, res_fb)
                    if res_fb.get("entries"):
                        res = res_fb
                        st = res.get("status", "PARTIAL")
                        new_entries = res.get("entries", []) or []

                # A successful CP termination may still have zero-domain
                # components or unpaid quota. Prefer complete siblings.
                if st in ("OPTIMAL", "FEASIBLE") and len(new_entries) < sum(
                    int(row.get("total_slots_needed") or 0) for row in stage_subjs
                ) and all(int(e.get("span_periods") or 1) == 1 for e in new_entries):
                    st = "PARTIAL"
                penalty = float(res.get("soft_violations", 0) or 0.0)
                child = BeamState(
                    entries=[dict(e) for e in beam.entries] + [dict(e) for e in new_entries],
                    occupied_room_slots=set(beam.occupied_room_slots),
                    occupied_faculty_slots=set(beam.occupied_faculty_slots),
                    occupied_section_slots=set(beam.occupied_section_slots),
                    locked_slot_assignments=list(beam.locked_slot_assignments),
                    failed_stages=beam.failed_stages + (0 if st in ("OPTIMAL", "FEASIBLE") else 1),
                    total_penalty=beam.total_penalty + penalty,
                    stage_statuses=list(beam.stage_statuses) + [st],
                )
                if new_entries:
                    _reserve_entries_into_state(child, new_entries, overlaps)
                    child.locked_slot_assignments.extend(
                        _collect_combined_locks(new_entries, stage_sec_names_u, stage_sec_names_u)
                    )
                return child

            tasks = [
                (b_idx, beam, s_idx)
                for b_idx, beam in enumerate(active_beams)
                for s_idx in range(effective_seeds)
            ]
            if len(tasks) <= 1:
                next_beams = [_expand_branch(b_idx, beam, s_idx) for b_idx, beam, s_idx in tasks]
            else:
                with ThreadPoolExecutor(max_workers=min(len(tasks), 4)) as pool:
                    # ThreadPoolExecutor does not propagate tenant policy ContextVars.
                    futures = [_submit_branch(pool, _expand_branch, *task) for task in tasks]
                    next_beams = [f.result() for f in futures]

            if next_beams:
                next_beams.sort(key=lambda b: b.score_key(), reverse=True)
                beams = next_beams[: self.beam_width]
                for rank, b in enumerate(beams):
                    cache.record_frontier_score(run_id, stage_idx, f"b{rank}", float(len(b.entries) - b.failed_stages * 1000))

        best = max(beams, key=lambda b: b.score_key())
        # Local retries cannot undo a room/faculty reservation made by a
        # previous stage. Rebuild once from the original locks and deadline.
        remaining = deadline - time.monotonic()
        if (_allow_frontier_restart and best.failed_stages and not cancelled()
                and getattr(base_config, "solver_mode", None) == "two_stage"
                and remaining > 0.5):
            retry_seed = (base_seed + 1) % (2**31)
            retry = self.solve(
                solver_cls, base_config.model_copy(update={"random_seed": retry_seed}),
                stages, section_subjects, rooms, time_slots, faculty_subject_map,
                combined_groups, initial_blocked_rooms, initial_blocked_faculty,
                remaining, global_minors_honors_scope, extra_kw, warm_start_hints,
                _allow_frontier_restart=False,
            )
            if cancelled() or retry["status"] == "CANCELLED":
                return interrupted()
            if retry.get("is_complete"):
                retry["fallback_reason"] = "STAGED_FRONTIER_RESTART"
                retry["runtime_seconds"] = round(time.monotonic() - start_t, 3)
                retry["solver_diagnostics"]["restart"] = {
                    "initial_seed": base_seed, "retry_seed": retry_seed,
                    "failed_stages": best.failed_stages,
                }
                return retry

        # Mandatory Pre-Confirm Clash Gate & Repair before returning final output
        pre_confirm_clashes = None
        if best.entries:
            try:
                try:
                    from backend.solver.conflict_checker import ConflictChecker
                except ImportError:
                    from solver.conflict_checker import ConflictChecker
                eff_dyn_chk = bool(getattr(base_config, "allow_dynamic_calendar", False))
                checker = ConflictChecker(
                    time_slots=time_slots if eff_dyn_chk else None,
                    allow_dynamic_calendar=eff_dyn_chk,
                )
                clash_ctx = {
                    "verified_solver_combined_groups": combined_groups or [],
                    "sections": [s for grp in stages for s in grp],
                    "section_subjects": section_subjects,
                    "rooms": rooms,
                    "time_slots": time_slots,
                }
                if combined_groups and any(isinstance(g, dict) and g.get("policy_exact_binding") is not True for g in combined_groups):
                    clash_ctx["historical_cohort_inference"] = True
                clash_rep = checker.detect(best.entries, check_extended_rules=eff_dyn_chk, context=clash_ctx)
                if clash_rep.faculty_clashes > 0 or clash_rep.physical_room_clashes > 0:
                    repair_fn = getattr(solver_cls, "_repair_hierarchical_clashes", None)
                    if callable(repair_fn):
                        best.entries = repair_fn(
                            entries=best.entries,
                            rooms=rooms,
                            time_slots=time_slots,
                            clash_report=clash_rep,
                            context=clash_ctx,
                        )
                        clash_rep = checker.detect(best.entries, context=clash_ctx)
                pre_confirm_clashes = int(getattr(clash_rep, "total_hard_violations", 0) or 0)
            except Exception as exc:
                logger.warning("[BeamSearch] Pre-confirm clash gate warning: %s", exc)

        unattempted = len(stages) - len(best.stage_statuses)
        # An empty frontier or failed subproblem cannot prove global infeasibility.
        if cancelled():
            return interrupted()
        overall_status = (
            "FEASIBLE" if not unattempted and best.failed_stages == 0 and best.entries and pre_confirm_clashes == 0
            else "PARTIAL" if best.entries
            else "UNKNOWN"
        )
        # Stage success alone cannot establish exact coverage of the original demand.
        from backend.solver.demand_ledger import CurriculumDemandLedger
        scope = {int(row["institution_id"]) for group in stages for row in group
                 if row.get("institution_id") is not None}
        scope.update(int(row["institution_id"]) for row in section_subjects
                     if row.get("institution_id") is not None)
        if len(scope) > 1:
            raise ValueError("Mixed institution scopes in beam demand")
        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=[s for group in stages for s in group],
            section_subjects=section_subjects,
            **({"institution_id": next(iter(scope))} if scope else {}),
            inject_institutional_slots=bool(getattr(base_config, "inject_institutional_slots", False)),
            apply_academic_normalizations=not getattr(base_config, "provisional_class_coverage", False),
        )
        coverage = ledger.reconcile_solution(best.entries)
        if overall_status == "FEASIBLE" and not coverage.is_complete:
            overall_status = "PARTIAL"
        beam_res = {
            "soft_penalty": None,
            "soft_penalty_metric": "NOT_EVALUATED",
            "soft_penalty_status": "NOT_EVALUATED",
            "actual_executed_solver": "BEAM",
            "fallback_reason": None,
            "solver_diagnostics": {"dispatch": {"actual_executed_solver": "BEAM",
                "fallback_reason": None, "stage_solver": "TWO_STAGE" if getattr(base_config, "solver_mode", None) == "two_stage" else "FLAT"},
                "optimality_scope": "STAGE_WISE_FEASIBLE" if overall_status == "FEASIBLE" else "NONE"},
            "is_complete": overall_status == "FEASIBLE" and coverage.is_complete,
            "completion_rate": coverage.overall_completion_rate,
            "unscheduled_demand": coverage.total_unscheduled_periods,
            "demand_report": coverage.to_dict(),
            "status": overall_status,
            "optimality_scope": "STAGE_WISE_FEASIBLE" if overall_status == "FEASIBLE" else "NONE",
            "all_stages_optimal": False,
            "entries": best.entries,
            "failed_stages": best.failed_stages,
            "stage_statuses": best.stage_statuses,
            "unattempted_stages": unattempted,
            "beam_width": self.beam_width,
            "hard_violations": pre_confirm_clashes,
            "runtime_seconds": round(time.monotonic() - start_t, 3),
        }
        try:
            from app.observability.solver_trace_hooks import record_beam_search_outcome

            record_beam_search_outcome(beam_width=self.beam_width, result=beam_res)
        except Exception:
            pass
        return beam_res


def _submit_branch(pool, expand, *args):
    from contextvars import copy_context
    return pool.submit(copy_context().run, expand, *args)
