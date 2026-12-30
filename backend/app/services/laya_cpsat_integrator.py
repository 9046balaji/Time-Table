"""
Laya-CP-SAT Integrator Bridge Service.

Connects Laya System 1 Decision Model with Google OR-Tools CP-SAT
and the 7-Agent Multi-Agent Society.

Three integration mechanisms (Neuro_Symbolic §6.1):
  1. generate_warm_start_hints()       — CP-SAT model.AddHint() pre-population
  2. select_root_bottleneck_conflict() — Priority-weighted root-cause veto triage
  3. select_lns_neighborhood()         — Minimal slot unfreezing for LNS repairs
  4. compute_objective_weights()       — Directive-to-soft-constraint weight mapping

Head Token Budget Rule (rl_agent_config.json):
  head_max_len = 256 tokens, shared across ALL choice options.
  Keep choice candidates <= 16, descriptions <= 60 chars.
"""

import logging
import os
import re
import time
from contextvars import ContextVar
from typing import Any, Dict, List, Optional

try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.constraints import ConstraintRules

logger = logging.getLogger(__name__)


class _HintSource:
    """Preserve class-level reads while isolating concurrent solve diagnostics."""

    def __init__(self) -> None:
        self.value = ContextVar("warm_start_source", default="none")

    def __get__(self, instance, owner) -> str:
        return self.value.get()


_hint_source = _HintSource()


class LayaCPSATIntegrator:
    """
    Orchestrates Laya-guided warm starting, bottleneck arbitration,
    and neighborhood search for the VFSTR CP-SAT solver.
    """

    last_hint_source = _hint_source

    # -----------------------------------------------------------------
    # Structural priority weights for root-cause bottleneck triage
    # (Neuro_Symbolic §3.2 — Laya Priority Map)
    # -----------------------------------------------------------------
    CONFLICT_PRIORITY_MAP: Dict[str, int] = {
        "HC-01_ROOM_CLASH": 100,
        "HC-02_FACULTY_DOUBLE_BOOK": 90,
        "HC-08_LAB_CONSECUTIVE": 80,
        "HC-03_SECTION_CLASH": 75,
        "HC-07_BREAK_BLOCK": 70,
        "HC-09_MINOR_LOCK": 65,
        "HC-10_SREXIT_LOCK": 60,
        "HC-11_LEADERSHIP_MORNING": 55,
        "HC-12_QUOTA": 50,
        "HC-13_COMBINED_COHORT": 45,
        "HC-04_SUBJECT_FREQUENCY": 40,
        "SECTION_QUOTA": 40,
        "HC-14_LIBRARY": 35,
        "HC-15_COUNSELLING": 30,
        "LIBRARY_RULE": 30,
    }

    # Lab rooms are classified exclusively from persisted room_type/gpu_capable metadata
    GPU_ROOM_PREFIXES: tuple[str, ...] = ()
    KNOWN_COMP_LAB_CODES: set[str] = set()

    # -----------------------------------------------------------------
    # 1. Warm-Start Hint Generator (Neuro_Symbolic §2)
    # -----------------------------------------------------------------

    @classmethod
    def generate_warm_start_hints(
        cls,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        laya_router: Any = None,
        run_id: Optional[str] = None,
        caller: str = "unknown",
    ) -> List[Dict[str, Any]]:
        """
        Generate optional model hints and record their source for this solve.

        Anchors:
          - Lab/Practical subjects → GPU room (AFTF-12..14) or comp lab (604-617)
            at anti-congestion rotation periods [MON/TUE/WED/THU/FRI P3 or P6].
          - Minor/Honors subjects → WED/THU P7-P8 (HC-09 hard constraint).
          - Theory subjects → mid-morning P3-P5 (SC-09 diurnal alignment).

        Returns:
          List of {section_id, subject_id, room_id, time_slot_id} dicts.
        """
        start_t = time.perf_counter()
        hints: List[Dict[str, Any]] = []
        _hint_source.value.set("none")

        def finish(result: List[Dict[str, Any]], source: str) -> List[Dict[str, Any]]:
            elapsed_ms = round((time.perf_counter() - start_t) * 1000, 1)
            _hint_source.value.set(source)
            safe_run_id = re.sub(r"[^A-Za-z0-9_.:-]", "_", str(run_id or ""))[:80] or "untracked"
            safe_caller = re.sub(r"[^A-Za-z0-9_.:-]", "_", str(caller or "unknown"))[:40] or "unknown"
            logger.info(
                "solver_warm_start run_id=%s caller=%s source=%s hint_count=%d duration_ms=%.1f",
                safe_run_id,
                safe_caller,
                source,
                len(result),
                elapsed_ms,
            )
            return result

        if not sections or not rooms or not time_slots:
            return finish(hints, "none")

        # --- ML4CO §3.1: Heterogeneous Graph Neural Network Warm-Start (lazy opt-in only) ---
        # Avoid instantiating disabled GNN warm-starter on every generation call (UE-14).
        _gnn_enabled = os.getenv("GNN_REMOTE_WARM_START_ENABLED", "false").strip().lower() == "true"
        _gnn_ckpt = os.getenv("GNN_REMOTE_CHECKPOINT_PATH", "").strip()
        if _gnn_enabled or _gnn_ckpt:
            try:
                try:
                    from backend.solver.neural_warm_start import HeterogeneousGNNWarmStarter
                except ImportError:
                    from solver.neural_warm_start import HeterogeneousGNNWarmStarter
                gnn = HeterogeneousGNNWarmStarter()
                gnn_hints = gnn.generate_warm_start_hints(sections, section_subjects, rooms, time_slots)
                if gnn_hints:
                    source = (
                        "gnn_verified_checkpoint"
                        if getattr(gnn, "_inference_enabled", False)
                        else "remote_deterministic_rule_based"
                        if getattr(gnn, "_remote_hints_used", False)
                        else "deterministic_rule_based"
                    )
                    return finish(gnn_hints, source)
            except Exception as exc:
                logger.debug("LayaCPSATIntegrator: GNN hints fallback to heuristic rotation (%s)", exc)

        # --- Build index maps ---
        rooms_by_code: Dict[str, Any] = {}
        for r in rooms:
            code = ConstraintRules.canonical_room_code(str(r.get("code") or r.get("id") or ""))
            if code:
                rooms_by_code[code] = r.get("id") if r.get("id") is not None else code

        slots_by_day_period: Dict[tuple, Any] = {}
        for s in time_slots:
            if s.get("is_blocked"):
                continue
            d = str(s.get("day", "")).strip().upper()[:3]
            p = s.get("period")
            if d and p is not None:
                try:
                    p_int = int(p)
                    if not ConstraintRules.is_break_slot(p_int, str(s.get("slot_name") or "")):
                        slots_by_day_period[(d, p_int)] = s.get("id") if s.get("id") is not None else f"{d}_{p_int}"
                except (TypeError, ValueError):
                    pass

        # Partition rooms by type (never classify all 60x/61x classrooms as labs)
        gpu_room_ids: List[Any] = []
        comp_lab_room_ids: List[Any] = []
        classroom_room_ids: List[Any] = []

        for r in rooms:
            raw_code = str(r.get("code") or r.get("id") or "").upper()
            canon_code = ConstraintRules.canonical_room_code(raw_code) or raw_code
            rtype = str(r.get("room_type") or "").upper()
            if rtype in ("VIRTUAL", "VIRTUAL_ROOM", "ONLINE", "EXTERNAL") or "VIRTUAL" in raw_code:
                continue
            is_gpu = bool(r.get("gpu_capable")) or rtype == "GPU_LAB" or any(canon_code.startswith(p) for p in cls.GPU_ROOM_PREFIXES)
            is_lab = ("LAB" in rtype or rtype == "PROJECT_LAB" or canon_code in cls.KNOWN_COMP_LAB_CODES)
            rid = r.get("id") if r.get("id") is not None else raw_code
            if is_gpu:
                gpu_room_ids.append(rid)
            elif is_lab:
                comp_lab_room_ids.append(rid)
            else:
                classroom_room_ids.append(rid)

        default_lab_id = gpu_room_ids[0] if gpu_room_ids else (
            comp_lab_room_ids[0] if comp_lab_room_ids else (rooms[0].get("id") if rooms else None)
        )
        default_classroom_id = classroom_room_ids[0] if classroom_room_ids else default_lab_id

        # SC-08 Anti-Congestion Lab Rotation (Neuro_Symbolic §SC-08)
        # Rotate lab start periods across sections to prevent venue congestion (P1, P3, P6)
        lab_rotation: List[tuple] = [
            ("MON", 1), ("MON", 3), ("MON", 6),
            ("TUE", 1), ("TUE", 3), ("TUE", 6),
            ("WED", 1), ("WED", 3), ("WED", 6),
            ("THU", 1), ("THU", 3), ("THU", 6),
            ("FRI", 1), ("FRI", 3), ("FRI", 6),
        ]

        # Theory diurnal anchors (SC-09 & First-Period protection: P1-P5 morning core theory peak)
        theory_rotation: List[tuple] = [
            ("MON", 1), ("MON", 2), ("MON", 3), ("MON", 4), ("MON", 5),
            ("TUE", 1), ("TUE", 2), ("TUE", 3), ("TUE", 4), ("TUE", 5),
            ("WED", 1), ("WED", 2), ("WED", 3), ("WED", 4),
            ("THU", 1), ("THU", 2), ("THU", 3), ("THU", 4),
            ("FRI", 1), ("FRI", 2), ("FRI", 3), ("FRI", 4),
            ("SAT", 1), ("SAT", 2), ("SAT", 3), ("SAT", 4),
        ]

        # Minors/Honors slots (HC-09 hard constraint)
        minors_slots: List[tuple] = [
            ("WED", 7), ("WED", 8), ("THU", 7), ("THU", 8)
        ]

        # Build section_subjects index keyed by section_id (preserving original key types)
        ss_by_section: Dict[str, List[Dict[str, Any]]] = {}
        for ss in section_subjects:
            sid = str(ss.get("section_id") if ss.get("section_id") is not None else (ss.get("sectionId") or ""))
            ss_by_section.setdefault(sid, []).append(ss)

        lab_idx = 0
        theory_idx = 0

        for sec_i, sec in enumerate(sections):
            sec_id = sec.get("id") if sec.get("id") is not None else sec.get("name")
            if sec_id is None or str(sec_id) == "":
                continue

            sec_ss = ss_by_section.get(str(sec_id), [])
            sec_classroom = classroom_room_ids[sec_i % len(classroom_room_ids)] if classroom_room_ids else default_classroom_id

            for ss in sec_ss:
                sub_id = ss.get("subject_id") if ss.get("subject_id") is not None else ss.get("subject_code")
                if sub_id is None:
                    continue
                sub_code = str(ss.get("subject_code") or "").upper()
                sub_type = str(ss.get("subject_type") or "L").upper()

                # --- Lab/Practical Subjects ---
                if sub_type in ("P", "LAB", "PRACTICAL") or "(P)" in sub_code:
                    d, p = lab_rotation[(lab_idx + sec_i * 2) % len(lab_rotation)]
                    lab_idx += 1
                    is_dl = bool(ss.get("requires_gpu") or ss.get("gpu_required"))
                    target_rm = gpu_room_ids[(sec_i + lab_idx) % len(gpu_room_ids)] if is_dl and gpu_room_ids else (
                        comp_lab_room_ids[(sec_i + lab_idx) % len(comp_lab_room_ids)] if comp_lab_room_ids else default_lab_id
                    )
                    if not target_rm:
                        continue
                    # Hint both consecutive slots for 2-hour lab (HC-08)
                    for period_offset in (0, 1):
                        slot_key = (d, p + period_offset)
                        slot_id = slots_by_day_period.get(slot_key)
                        if slot_id is not None:
                            hints.append({
                                "section_id": sec_id,
                                "subject_id": sub_id,
                                "room_id": target_rm,
                                "time_slot_id": slot_id,
                                "day": d,
                                "period": p + period_offset,
                            })

                # --- Minors / Honors Subjects (HC-09) ---
                elif "MINOR" in sub_code or "HONOR" in sub_code:
                    for d, p in minors_slots:
                        slot_id = slots_by_day_period.get((d, p))
                        rm = sec_classroom
                        if slot_id is not None and rm is not None:
                            hints.append({
                                "section_id": sec_id,
                                "subject_id": sub_id,
                                "room_id": rm,
                                "time_slot_id": slot_id,
                                "day": d,
                                "period": p,
                            })

                # --- Theory Subjects (SC-09 Diurnal Alignment) ---
                else:
                    t_slot_key = theory_rotation[(theory_idx + sec_i * 3) % len(theory_rotation)]
                    theory_idx += 1
                    slot_id = slots_by_day_period.get(t_slot_key)
                    rm = sec_classroom
                    if slot_id is not None and rm is not None:
                        hints.append({
                            "section_id": sec_id,
                            "subject_id": sub_id,
                            "room_id": rm,
                            "time_slot_id": slot_id,
                            "day": t_slot_key[0],
                            "period": t_slot_key[1],
                        })

        return finish(hints, "heuristic_rotation" if hints else "none")

    # -----------------------------------------------------------------
    # 2. Root-Cause Bottleneck Conflict Selector (Neuro_Symbolic §3)
    # Replaces arbitrary hard_vetoes[0] with priority-weighted triage
    # -----------------------------------------------------------------

    @classmethod
    def select_root_bottleneck_conflict(
        cls,
        hard_vetoes: List[Any],
        laya_router: Any = None,
    ) -> Optional[Any]:
        """
        Identifies the single root-cause bottleneck from the pool of hard vetoes
        using the Laya priority weight map.

        Prioritizes structural physical room clashes (HC-01: 100) over faculty
        booking clashes (HC-02: 90) over lab continuity (HC-08: 80), etc.
        Reduces multi-agent negotiation rounds from 4–5 to 1–2.

        If laya_router is available, a batched 7ms Laya forward pass is used.
        Otherwise, the deterministic priority-weight map is applied directly.

        Returns the single highest-priority AgentCritique object, or None.
        """
        if not hard_vetoes:
            return None
        if len(hard_vetoes) == 1:
            return hard_vetoes[0]

        # Try Laya System 1 batched evaluation first
        if not laya_router:
            try:
                from app.services.laya_service import laya_engine
                if laya_engine.is_available:
                    laya_router = laya_engine
            except Exception:
                pass

        if laya_router:
            try:
                # Dynamic candidate capacity: 64 for extended-context routers (>1024 tokens), 16 for standard Laya
                is_extended = getattr(laya_router, "context_window", 1024) > 1024
                inner = getattr(laya_router, "_router", None)
                if inner and getattr(inner, "context_window", 1024) > 1024:
                    is_extended = True

                max_vetoes = 64 if is_extended else 16
                max_desc_len = 120 if is_extended else 60

                candidates = hard_vetoes[:max_vetoes]
                criteria: Dict[str, str] = {}
                for i, veto in enumerate(candidates):
                    rule_id = getattr(veto, "rule_id", "") or str(i)
                    msg = getattr(veto, "message", "") or str(veto)
                    desc = f"{rule_id}: {msg}"[:max_desc_len]
                    criteria[f"VETO_{i}"] = desc

                questions: Dict[str, Any] = {
                    "root_cause_conflict": {
                        "type": "choice",
                        "instructions": (
                            "From the detected timetable violations, identify the single root-cause "
                            "bottleneck that must be repaired first to unlock other constraints."
                        ),
                        "criteria": criteria,
                    }
                }
                res = laya_router.predict("Multi-agent veto pool evaluation.", questions)
                chosen_key: str = res["answers"]["root_cause_conflict"]["choice"]
                veto_idx = int(chosen_key.replace("VETO_", ""))
                logger.info(
                    "Laya root-cause triage selected VETO_%d of %d total vetoes.",
                    veto_idx, len(hard_vetoes),
                )
                return candidates[veto_idx]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Laya root-cause triage failed (%s), using priority map.", exc)

        # Deterministic priority-weighted fallback
        def _veto_score(v: Any) -> int:
            rule_id = str(getattr(v, "rule_id", "") or "")
            prefix = rule_id.split("_")[0]
            priority_bonus = 0
            if rule_id in cls.CONFLICT_PRIORITY_MAP:
                priority_bonus = cls.CONFLICT_PRIORITY_MAP[rule_id]
            else:
                for key, score in cls.CONFLICT_PRIORITY_MAP.items():
                    if rule_id.startswith(key.split("_")[0]):
                        priority_bonus = score
                        break
            custom_weight = ConstraintRules.get_constraint_weight(prefix, default=-1)
            if custom_weight is not None and custom_weight >= 0:
                return custom_weight * 1000 + priority_bonus
            return priority_bonus if priority_bonus > 0 else 50

        scored = sorted(hard_vetoes, key=_veto_score, reverse=True)
        logger.info(
            "LayaCPSATIntegrator: Priority-ranked root bottleneck: rule_id=%s (score=%d).",
            getattr(scored[0], "rule_id", "?"), _veto_score(scored[0]),
        )
        return scored[0]

    # -----------------------------------------------------------------
    # 3. LNS Neighborhood Selector (Neuro_Symbolic §4)
    # Minimal slot unfreezing boundary for CP-SAT local repair
    # -----------------------------------------------------------------

    @classmethod
    def select_lns_neighborhood(
        cls,
        disrupted_slot: Dict[str, Any],
        all_entries: List[Dict[str, Any]],
        laya_router: Any = None,
    ) -> List[Dict[str, Any]]:
        """
        Selects the minimal set of timetable entries to unfreeze for LNS repair.

        Strategy chosen by Laya 'choice' primitive:
          STRICT_SAME_SLOT    — Only alternative rooms at this exact period.
          EXPAND_ADJACENT     — Include period -1 and period +1.
          EXPAND_COHORT_DAY   — All slots for this section across the entire day.

        Bounds repair cascade radius to <= 3 slots (Neuro_Symbolic §4).
        """
        raw_disrupted_room = str(
            disrupted_slot.get("room") or disrupted_slot.get("roomCode") or disrupted_slot.get("room_code") or ""
        ).upper()
        disrupted_room = ConstraintRules.canonical_room_code(raw_disrupted_room) or raw_disrupted_room
        disrupted_day = str(disrupted_slot.get("day") or "").strip().upper()[:3]
        raw_p = disrupted_slot.get("period")
        try:
            disrupted_period = int(raw_p) if raw_p is not None else 1
        except (TypeError, ValueError):
            disrupted_period = 1
        disrupted_section = str(disrupted_slot.get("section") or disrupted_slot.get("sectionName") or "").strip().upper()

        strategy = "EXPAND_ADJACENT"  # Default safe strategy

        if laya_router:
            try:
                state = (
                    f"Room {disrupted_room} is unavailable on {disrupted_day} P{disrupted_period}. "
                    f"Section: {disrupted_section}. Determine the minimal repair neighborhood."
                )
                questions: Dict[str, Any] = {
                    "unfreeze_strategy": {
                        "type": "choice",
                        "instructions": (
                            "Determine the minimal neighborhood radius to safely relocate "
                            "this disrupted class without creating ripple cascades."
                        ),
                        "criteria": {
                            "STRICT_SAME_SLOT": "Unfreeze alternative rooms of same type at this exact period only.",
                            "EXPAND_ADJACENT": "Unfreeze alternative rooms across period -1, period 0, and period +1.",
                            "EXPAND_COHORT_DAY": "Unfreeze all rooms and slots for this section across the entire day.",
                        },
                    }
                }
                res = laya_router.predict(state, questions)
                strategy = res["answers"]["unfreeze_strategy"]["choice"]
                logger.info(
                    "Laya LNS neighborhood: %s for Room %s %s P%d.",
                    strategy, disrupted_room, disrupted_day, disrupted_period,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Laya LNS strategy selection failed (%s), defaulting to EXPAND_ADJACENT.", exc)

        unfrozen: List[Dict[str, Any]] = []

        for e in all_entries:
            e_day = str(e.get("day") or "").strip().upper()[:3]
            raw_ep = e.get("period")
            try:
                e_period = int(raw_ep) if raw_ep is not None else 1
            except (TypeError, ValueError):
                e_period = 1
            e_room_raw = str(e.get("room") or e.get("roomCode") or e.get("room_code") or "").upper()
            e_room = ConstraintRules.canonical_room_code(e_room_raw) or e_room_raw
            e_section = str(e.get("section") or e.get("sectionName") or "").strip().upper()

            if strategy == "STRICT_SAME_SLOT":
                if e_day == disrupted_day and e_period == disrupted_period:
                    unfrozen.append(e)

            elif strategy == "EXPAND_ADJACENT":
                if e_day == disrupted_day and abs(e_period - disrupted_period) <= 1:
                    unfrozen.append(e)
                elif disrupted_room and e_room == disrupted_room:
                    unfrozen.append(e)

            elif strategy == "EXPAND_COHORT_DAY":
                if e_day == disrupted_day and disrupted_section and e_section == disrupted_section:
                    unfrozen.append(e)
                elif disrupted_room and e_room == disrupted_room:
                    unfrozen.append(e)

        logger.info(
            "LayaCPSATIntegrator: LNS neighborhood: %d entries unfrozen (strategy=%s).",
            len(unfrozen), strategy,
        )
        return unfrozen

    # -----------------------------------------------------------------
    # 4. Dynamic Soft-Constraint Objective Weight Tuner (Neuro_Symbolic §5)
    # Translates dean directives into exact CP-SAT objective penalty scalars
    # -----------------------------------------------------------------

    @classmethod
    def compute_objective_weights(
        cls,
        user_directive: str,
        laya_router: Any = None,
    ) -> Dict[str, int]:
        """
        Translates a natural-language institutional directive into CP-SAT
        soft-constraint objective weight scalars.

        Default weights when Laya is unavailable match the AGENTS.md SC-01..SC-12 defaults.
        """
        defaults: Dict[str, int] = {
            "weight_faculty_workload_equity": ConstraintRules.get_constraint_weight("SC-01", 50),
            "weight_daily_faculty_fatigue": ConstraintRules.get_constraint_weight("SC-02", 30),
            "weight_faculty_subject_preference": ConstraintRules.get_constraint_weight("SC-03", 25),
            "weight_theory_day_spreading": ConstraintRules.get_constraint_weight("SC-04", 20),
            "weight_room_capacity_match": ConstraintRules.get_constraint_weight("SC-05", 15),
            "weight_gpu_lab_suitability": ConstraintRules.get_constraint_weight("SC-06", 35),
            "weight_campus_block_locality": ConstraintRules.get_constraint_weight("SC-07", 40),
            "weight_anti_homogenization": ConstraintRules.get_constraint_weight("SC-08", 30),
            "weight_diurnal_shift_alignment": ConstraintRules.get_constraint_weight("SC-09", 25),
            "weight_tutorial_bookend": ConstraintRules.get_constraint_weight("SC-10", 15),
            "weight_student_compactness": ConstraintRules.get_constraint_weight("SC-11", 20),
            "weight_endofday_quiet_hour": ConstraintRules.get_constraint_weight("SC-12", 10),
        }

        if not laya_router or not user_directive.strip():
            return defaults

        try:
            questions: Dict[str, Any] = {
                "scheduling_priority": {
                    "type": "choice",
                    "instructions": (
                        "Based on the administrator's directive, identify the primary scheduling optimization priority."
                    ),
                    "criteria": {
                        "FACULTY_WELLBEING": "Reduce faculty fatigue, honor research days, protect senior professors",
                        "STUDENT_COMPACTNESS": "Pack student hours into contiguous morning blocks, minimize gaps",
                        "VENUE_OPTIMIZATION": "Maximize GPU lab utilization, minimize inter-block transitions",
                        "BALANCED_STANDARD": "Use default balanced soft-constraint weighting",
                    },
                }
            }
            res = laya_router.predict(user_directive, questions)
            priority = res["answers"]["scheduling_priority"]["choice"]

            weights = defaults.copy()
            if priority == "FACULTY_WELLBEING":
                weights["weight_daily_faculty_fatigue"] = 350
                weights["weight_faculty_workload_equity"] = 200
            elif priority == "STUDENT_COMPACTNESS":
                weights["weight_student_compactness"] = 150
                weights["weight_endofday_quiet_hour"] = 80
            elif priority == "VENUE_OPTIMIZATION":
                weights["weight_gpu_lab_suitability"] = 150
                weights["weight_campus_block_locality"] = 120

            logger.info(
                "LayaCPSATIntegrator: Directive '%s…' → priority=%s, weights adjusted.",
                user_directive[:40], priority,
            )
            return weights

        except Exception as exc:  # noqa: BLE001
            logger.warning("Laya objective weight tuning failed (%s). Using defaults.", exc)
            return defaults
