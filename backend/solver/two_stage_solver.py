"""Two-Stage Decomposed Global CP-SAT Timetable Solver.

Decomposes large multi-section scheduling into two tractable exact CP-SAT stages:
  1. Stage 1 (Global Time + Faculty): Assigns every curriculum component across all
     sections to legal temporal coordinates without multiplying variables by room count.
     Enforces section exclusivity (HC-03), lead + co-faculty exclusivity (HC-02) across
     overlapping clock intervals/shifts, exact demand (HC-04), break-free multi-period
     continuity (HC-08), configured activity windows, combined cohorts, day spreading,
     major-break fatigue windows, lead-only weekly workload caps (SC-01), daily caps,
     and exact per-modality physical room capacity counts (lab rooms, classrooms, GPU rooms).
  2. Stage 2 (Exact Room-Type Coloring): Assigns every non-virtual session to a single
     compatible physical room across all of its occupied periods (preserving capacity,
     shift restrictions, equipment tags, GPU eligibility, and shared combined-cohort rooms).
     Solves practical labs and theory/tutorial rooms independently first, falling back to
     the dual-use physical pool only if separated pools cannot satisfy a slot.

Design guarantees:
  - Zero hardcoded institution, section, subject, or room identifiers.
  - Lead faculty hours count toward ``max_hours_per_week`` (SC-01); supporting
    ``co_faculty`` members are enforced for physical time exclusivity (HC-02) without
    inflating primary weekly caps.
  - Decomposition never claims mathematical global ``OPTIMAL``; complete clash-free
    schedules are truthfully reported as ``FEASIBLE``.
"""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ortools.sat.python import cp_model

try:
    from backend.solver.activity_classification import (
        is_library_activity,
        is_self_directed_activity,
        is_self_learning_activity,
    )
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.constraints import ConstraintRules
    from backend.solver.demand_ledger import CurriculumDemandLedger
    from backend.solver.dynamic_constraint_compiler import (
        TimeGridTopology,
        is_room_eligible_for_profile,
    )
except ImportError:
    from solver.activity_classification import (
        is_library_activity,
        is_self_directed_activity,
        is_self_learning_activity,
    )
    from solver.conflict_checker import ConflictChecker
    from solver.constraints import ConstraintRules
    from solver.demand_ledger import CurriculumDemandLedger
    from solver.dynamic_constraint_compiler import (
        TimeGridTopology,
        is_room_eligible_for_profile,
    )

logger = logging.getLogger(__name__)

_DAY_ALIASES = {
    "MONDAY": "MON",
    "TUESDAY": "TUE",
    "WEDNESDAY": "WED",
    "THURSDAY": "THU",
    "FRIDAY": "FRI",
    "SATURDAY": "SAT",
    "SUNDAY": "SUN",
}


def _canon_day(raw: Any) -> str:
    tok = str(raw or "").strip().upper()
    return _DAY_ALIASES.get(tok, tok[:3])


def _canon_faculty_key(raw: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(raw or "").strip().upper())


def _is_real_faculty_name(raw: Any) -> bool:
    name = str(raw or "").strip()
    if not name:
        return False
    upper = name.upper()
    if upper in ConstraintRules.IGNORED_FACULTY_NAMES:
        return False
    if upper.startswith("FACULTY (") or upper.startswith("MENTOR (") or upper == "VIRTUAL":
        return False
    return True


def _parse_minutes(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    if hasattr(raw, "hour") and hasattr(raw, "minute"):
        return int(raw.hour) * 60 + int(raw.minute)
    s = str(raw).strip()
    parts = s.split(":")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]) * 60 + int(parts[1])
    return None


def _compute_cross_shift_overlaps(slots: List[Dict[str, Any]]) -> List[Tuple[Any, Any]]:
    """Return pairs of teaching slot IDs from distinct shifts with overlapping clock intervals."""
    parsed: List[Tuple[Any, str, str, int, int]] = []
    for s in slots:
        shift = str(s.get("shift_id") or s.get("shift_code") or "REGULAR").strip().upper()
        day = _canon_day(s.get("day"))
        st = _parse_minutes(s.get("start_time"))
        en = _parse_minutes(s.get("end_time"))
        if st is not None and en is not None and en > st and s.get("id") is not None:
            parsed.append((s["id"], shift, day, st, en))

    by_day: Dict[str, List[Tuple[Any, str, int, int]]] = defaultdict(list)
    for sid, shift, day, st, en in parsed:
        by_day[day].append((sid, shift, st, en))

    pairs: Set[Tuple[Any, Any]] = set()
    for day_slots in by_day.values():
        day_slots.sort(key=lambda item: (item[2], item[3], item[1]))
        for i in range(len(day_slots)):
            id_a, sh_a, st_a, en_a = day_slots[i]
            for j in range(i + 1, len(day_slots)):
                id_b, sh_b, st_b, en_b = day_slots[j]
                if st_b >= en_a:
                    break
                if sh_a != sh_b:
                    pairs.add((id_a, id_b))
    return sorted(pairs, key=lambda p: (str(p[0]), str(p[1])))


def _is_minors_component(sub_code: Any, sub_type: Any, name: Any = "") -> bool:
    st = str(sub_type or "").strip().upper()
    sc = str(sub_code or "").strip().upper()
    nm = str(name or "").strip().upper()
    return (
        st in {"MINORS", "HONORS", "M_H", "MINORS/HONORS", "MINOR", "HONOR"}
        or "MINOR" in st
        or "HONOR" in st
        or "MINOR" in nm
        or "HONOR" in nm
        or sc.startswith("22MH")
    )


def _is_oe_component(sub_code: Any, sub_type: Any, name: Any = "") -> bool:
    return ConstraintRules.is_oe_subject(sub_code, sub_type, name)


def _is_counselling_component(sub_code: Any, sub_type: Any, name: Any = "") -> bool:
    st = str(sub_type or "").strip().upper()
    sc = str(sub_code or "").strip().upper()
    nm = str(name or "").strip().upper()
    return (
        st in {"COUNSELLING", "COUNSELING", "MENTORING"}
        or "COUNSELL" in st
        or "MENTOR" in st
        or "COUNSELL" in nm
        or "MENTORING" in nm
        or "COUNSELL" in sc
    )


def _base_subject_code(sub_code: Any) -> str:
    sc = str(sub_code or "").strip().upper()
    for sfx in ("(P)", "(T)", "(L)", "(LAB)", "(TUT)"):
        if sc.endswith(sfx):
            sc = sc[: -len(sfx)].strip()
    return sc


def _positive_int(val: Any) -> Optional[int]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    if isinstance(val, str) and val.strip().isdecimal():
        parsed = int(val.strip())
        return parsed if parsed > 0 else None
    return None


class TwoStageCPSATSolver:
    """Global Time+Faculty CP-SAT followed by Exact Room-Type Coloring CP-SAT."""

    VIRTUAL_ROOM_ID = "VIRTUAL_LIBRARY"

    def __init__(self, config: Any) -> None:
        self.config = config

    from backend.solver.dispatch_outcome import measured

    @measured("TWO_STAGE")
    def solve(
        self,
        *,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_subject_map: Optional[Dict[str, List[str]]] = None,
        combined_groups: Optional[List[Dict[str, Any]]] = None,
        leadership_faculty_names: Optional[Set[str]] = None,
        faculty_weekly_caps: Optional[Dict[str, int]] = None,
        faculty_daily_caps: Optional[Dict[str, int]] = None,
        faculty_availability: Optional[Dict[str, Any]] = None,
        blocked_room_slots: Optional[Set[Tuple[Any, Any]]] = None,
        blocked_faculty_slots: Optional[Set[Tuple[Any, Any]]] = None,
        blocked_calendar_intervals: Optional[List[Dict[str, Any]]] = None,
        faculty_cadres: Optional[Dict[str, str]] = None,
        room_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        section_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        subject_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        section_batches: Optional[Dict[Any, List[Dict[str, Any]]]] = None,
        minors_honors_policy: Optional[Dict[str, Any]] = None,
        max_classes_per_teacher_per_day: Optional[int] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        allow_dynamic_calendar: Optional[bool] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        t_start = time.perf_counter()
        # A persisted lab has one row per period, not one start per row.
        # Keep time construction deterministic and bind only complete room
        # assignments after topology, combined groups and spans are known.
        hinted = defaultdict(set)
        hint_rows = []
        bad_hints = 0
        applied_keys = set()
        scoped_ids = {str(s.get("id")) for s in sections}
        for h in kwargs.get("warm_start_hints") or ():
            if not isinstance(h, dict) or any(h.get(k) is None for k in
                    ("section_id", "subject_id", "time_slot_id", "room_id")):
                bad_hints += 1
                continue
            if str(h["section_id"]) not in scoped_ids:
                continue
            key = (str(h["section_id"]), str(h["subject_id"]), str(h["time_slot_id"]),
                   str(h.get("source_component_type") or h.get("activity_type") or ""))
            hinted[key].add(str(h["room_id"]))
            hint_rows.append(key)
        is_dynamic = bool(
            allow_dynamic_calendar
            if allow_dynamic_calendar is not None
            else getattr(self.config, "allow_dynamic_calendar", False)
        )
        is_provisional = bool(getattr(self.config, "provisional_class_coverage", False))
        from backend.solver.time_budget import MonotonicDeadline
        deadline = MonotonicDeadline.from_optional(
            float(self.config.timeout_seconds), deadline_monotonic=kwargs.get("deadline_monotonic")
        )

        def stop_status():
            if callable(cancel_check) and cancel_check():
                return "CANCELLED"
            return "TIMEOUT" if deadline.remaining() <= 0 else None
        # Parallel portfolio search can choose different equally priced placements
        # that become irrevocable blocks for the next provisional section.
        seed = getattr(self.config, "random_seed", None)
        num_workers = 1 if seed is not None else int(getattr(self.config, "num_search_workers", None) or 1)
        daily_cap_default = int(
            max_classes_per_teacher_per_day or ConstraintRules.get_faculty_daily_cap() or 5
        )
        inst_id = int(getattr(self.config, "institution_id", 1) or 1)

        if stopped := stop_status():
            return self._empty_result(stopped, t_start, sections, section_subjects, is_provisional, is_dynamic)

        # Normalize teaching slots & per-shift topologies
        usable_slots: List[Dict[str, Any]] = []
        slots_by_shift: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        slot_by_id: Dict[Any, Dict[str, Any]] = {}
        slot_by_shift_dp: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
        for s in time_slots or []:
            if s.get("is_blocked") or s.get("period") is None:
                continue
            shift = str(s.get("shift_id") or s.get("shift_code") or "REGULAR").strip().upper()
            day = _canon_day(s.get("day"))
            period = int(s["period"])
            norm_slot = dict(s)
            norm_slot["shift_id"] = shift
            norm_slot["day"] = day
            norm_slot["period"] = period
            usable_slots.append(norm_slot)
            slots_by_shift[shift].append(norm_slot)
            slot_by_id[norm_slot["id"]] = norm_slot
            slot_by_shift_dp[(shift, day, period)] = norm_slot

        if not usable_slots or not sections or not section_subjects:
            return self._empty_result(
                "INFEASIBLE" if sections and section_subjects else "OPTIMAL",
                t_start, sections, section_subjects, is_provisional, is_dynamic,
            )

        topology_by_shift = {
            sh: TimeGridTopology.from_time_slots(sh_slots)
            for sh, sh_slots in slots_by_shift.items()
        }
        cross_shift_overlaps = _compute_cross_shift_overlaps(usable_slots)
        overlap_neighbors: Dict[Any, Set[Any]] = defaultdict(set)
        for left_id, right_id in cross_shift_overlaps:
            overlap_neighbors[left_id].add(right_id)
            overlap_neighbors[right_id].add(left_id)

        # Normalize physical rooms (excluding virtual placeholders)
        phys_rooms: List[Dict[str, Any]] = []
        seen_room_canons: Set[str] = set()
        for r in rooms or []:
            if r.get("is_available") is False:
                continue
            if str(r.get("id") or "") == self.VIRTUAL_ROOM_ID:
                continue
            rtype = str(r.get("room_type") or "classroom").strip().lower()
            if rtype in {"virtual", "virtual_room", "online", "external", "library"}:
                continue
            code_raw = str(r.get("code") or r.get("id") or "").strip()
            canon = ConstraintRules.canonical_room_code(code_raw)
            if not canon or canon in seen_room_canons:
                continue
            if not ConstraintRules.is_room_available(code_raw):
                continue
            seen_room_canons.add(canon)
            rc = dict(r)
            rc["code"] = canon
            rc["room_type"] = rtype
            phys_rooms.append(rc)

        # Section metadata & shifts
        sec_by_id: Dict[Any, Dict[str, Any]] = {}
        sec_shift_by_id: Dict[Any, str] = {}
        sec_record_to_solver_id: Dict[str, Any] = {}
        sec_name_to_id: Dict[str, Any] = {}
        for sec in sections:
            sid = sec["id"]
            sec_by_id[sid] = sec
            prof = (section_profiles or {}).get(sid) or (section_profiles or {}).get(sec.get("section_record_id")) or {}
            sh = str(prof.get("shift_code") or sec.get("shift_code") or next(iter(slots_by_shift))).strip().upper()
            if sh not in topology_by_shift and len(topology_by_shift) == 1:
                sh = next(iter(topology_by_shift))
            sec_shift_by_id[sid] = sh
            if sec.get("section_record_id") is not None:
                sec_record_to_solver_id[str(sec["section_record_id"])] = sid
            if sec.get("name"):
                sec_name_to_id[str(sec["name"]).strip().upper()] = sid
            if isinstance(sid, int):
                sec_record_to_solver_id[str(sid)] = sid

        approved_policy_snapshot = kwargs.get("approved_policy_snapshot")
        lab_rule = (approved_policy_snapshot.get("LAB_SPAN") or {}) if approved_policy_snapshot else {}
        lab_params = lab_rule.get("parameters", {})
        lab_limit = (lab_params.get("max_continuous_periods")
                     if lab_params.get("applicable") is not False else None)
        # Derive MINORS policy from compiled snapshot when caller did not pass it explicitly.
        if minors_honors_policy is None and approved_policy_snapshot is not None:
            minors_rec = approved_policy_snapshot.get("MINORS")
            if minors_rec and isinstance(minors_rec.get("parameters"), dict):
                mp = minors_rec["parameters"]
                if mp.get("applicable") is False:
                    minors_honors_policy = {"applicable": False}
                else:
                    minors_honors_policy = {
                        "applicable": True,
                        "days": list(mp.get("weekdays") or []),
                        "periods": list(mp.get("periods") or []),
                        "scope_mode": str(mp.get("scope_mode") or "global"),
                    }

        # Validate dynamic-calendar MINORS policy gate identically to CPSATSolver
        has_minors_demand = bool(getattr(self.config, "global_minors_honors_scope", False)) or any(
            _is_minors_component(
                ss.get("subject_code"), ss.get("subject_type"), ss.get("name") or ss.get("subject_name")
            )
            for ss in section_subjects
        )
        if is_dynamic and has_minors_demand:
            if minors_honors_policy is None:
                if not is_provisional:
                    raise ValueError("Dynamic-calendar Minors/Honors demand requires an approved MINORS policy.")
            elif minors_honors_policy.get("applicable") is False:
                raise ValueError("Selected Minors/Honors demand conflicts with the approved non-applicable MINORS policy.")

        eff_mh_policy = minors_honors_policy or ({"applicable": True, "days": ["WED", "THU"], "periods": [7, 8]} if (not is_dynamic or is_provisional) else {"applicable": False})
        mh_applicable = bool(eff_mh_policy.get("applicable", True))
        mh_days = {_canon_day(d) for d in (eff_mh_policy.get("days") or [])}
        mh_periods = {int(p) for p in (eff_mh_policy.get("periods") or []) if not isinstance(p, bool)}

        # Normalize blocked resources
        norm_blocked_facs: Set[Tuple[str, str]] = set()
        for f_k, t_k in blocked_faculty_slots or ():
            fc = _canon_faculty_key(f_k)
            tk = str(t_k).strip().upper()
            if fc and tk:
                norm_blocked_facs.add((fc, tk))
        norm_blocked_rooms: Set[Tuple[str, str]] = set()
        for r_k, t_k in blocked_room_slots or ():
            rc = ConstraintRules.canonical_room_code(str(r_k))
            tk = str(t_k).strip().upper()
            if rc and tk:
                norm_blocked_rooms.add((rc, tk))
                norm_blocked_rooms.add((str(r_k).strip().upper(), tk))

        # Leadership canonical keys
        norm_leaders: Set[str] = {_canon_faculty_key(n) for n in (leadership_faculty_names or set()) if n}

        # Normalize faculty weekly/daily caps (lead hours only!)
        norm_weekly_caps: Dict[str, int] = {}
        for fn, cap in (faculty_weekly_caps or {}).items():
            if cap is not None:
                norm_weekly_caps[_canon_faculty_key(fn)] = int(cap)
        norm_daily_caps: Dict[str, int] = {}
        for fn, cap in (faculty_daily_caps or {}).items():
            if cap is not None:
                norm_daily_caps[_canon_faculty_key(fn)] = int(cap)

        # Normalize components into atomic scheduling specs (handling odd lab remainder cleanly!)
        minors_secs: Set[Any] = set()
        comps: List[Dict[str, Any]] = []
        raw_ss_by_idx: List[Dict[str, Any]] = []
        comp_idx_by_sec_sub: Dict[Tuple[Any, str], List[int]] = defaultdict(list)

        for ss in section_subjects:
            sid = ss.get("section_id") if ss.get("section_id") is not None else ss.get("sectionId")
            if sid not in sec_by_id:
                continue
            needed = int(
                ss.get("total_slots_needed")
                if ss.get("total_slots_needed") is not None
                else ss.get("required_slots")
                if ss.get("required_slots") is not None
                else ss.get("slots_needed")
                or 0
            )
            if needed <= 0:
                continue
            sub_code = str(ss.get("subject_code") or "").strip().upper()
            sub_type = str(ss.get("subject_type") or "L").strip().upper()
            sub_name = str(ss.get("subject_name") or ss.get("name") or sub_code)
            act_type = str(ss.get("activity_type") or ("P" if ConstraintRules.is_lab_subject(sub_code, sub_type) else "L")).strip().upper()

            is_self_d = is_self_directed_activity(sub_type, sub_code, sub_name)
            is_lib = is_library_activity(sub_type, sub_code, sub_name)
            is_sl = is_self_learning_activity(sub_type, sub_code, sub_name)
            is_minors = _is_minors_component(sub_code, sub_type, sub_name)
            is_oe = _is_oe_component(sub_code, sub_type, sub_name)
            is_couns = _is_counselling_component(sub_code, sub_type, sub_name)
            is_idp = ConstraintRules.is_idp_subject(sub_code, sub_type, sub_name) if hasattr(ConstraintRules, "is_idp_subject") else (sub_type == "IDP")
            is_lab = (ConstraintRules.is_lab_subject(sub_code, sub_type) or act_type == "P" or is_idp) and not is_self_d

            if is_dynamic and is_lib and not is_provisional:
                if not (isinstance(ss.get("policy_library_allowed_days"), list) and isinstance(ss.get("policy_library_allowed_periods"), list)):
                    raise ValueError(f"Dynamic-calendar Library demand for {ss.get('subject_id')} lacks approved allowed-day/period annotations.")
            if is_dynamic and is_sl and int(sec_by_id[sid].get("year_level") or 0) in (3, 4) and not is_provisional:
                if not isinstance(ss.get("policy_sl_allowed_slots"), list):
                    raise ValueError(f"Dynamic-calendar Year-{sec_by_id[sid].get('year_level')} SL/EL demand for {ss.get('subject_id')} lacks approved allowed-slot annotations.")
            pol_credit = ss.get("policy_credit_weekly_periods")
            if pol_credit is not None and (type(pol_credit) is not int or pol_credit != needed):
                raise ValueError(
                    f"Approved CREDITS weekly-period reconciliation disagrees with solver demand for {ss.get('subject_id')}"
                )

            if is_minors:
                minors_secs.add(sid)

            lead_fac = str(ss.get("faculty_name") or ss.get("faculty") or "").strip()
            if not _is_real_faculty_name(lead_fac):
                lead_fac = ""
            co_facs: List[str] = []
            seen_co: Set[str] = {_canon_faculty_key(lead_fac)} if lead_fac else set()
            for raw_co in ss.get("co_faculty") or []:
                co_str = str(raw_co or "").strip()
                ck = _canon_faculty_key(co_str)
                if _is_real_faculty_name(co_str) and ck and ck not in seen_co:
                    co_facs.append(co_str)
                    seen_co.add(ck)

            raw_span = max(1, min(12, int(ss.get("continuous_slots") or (2 if is_lab else 1))))
            pol_cap = ss.get("policy_max_continuous_periods")
            if is_lab and lab_limit is not None:
                pol_cap = min(int(pol_cap), int(lab_limit)) if pol_cap is not None else int(lab_limit)
            if pol_cap is not None:
                raw_span = min(raw_span, max(1, min(12, int(pol_cap))))

            def _add_comp(comp_needed: int, comp_span: int, comp_suffix: str = "") -> None:
                idx = len(comps)
                comps.append({
                    "idx": idx,
                    "section_id": sid,
                    "section_record_id": sec_by_id[sid].get("section_record_id"),
                    "section_name": str(sec_by_id[sid].get("name") or sid),
                    "shift": sec_shift_by_id[sid],
                    "subject_id": ss.get("subject_id"),
                    "raw_subject_id": ss.get("_raw_subject_id") or ss.get("subject_record_id") or ss.get("subject_id"),
                    "section_subject_record_id": ss.get("section_subject_record_id"),
                    "subject_code": sub_code,
                    "base_code": _base_subject_code(sub_code),
                    "subject_name": sub_name,
                    "subject_type": sub_type,
                    "activity_type": act_type,
                    "needed": comp_needed,
                    "span": comp_span,
                    "is_lab": is_lab,
                    "is_idp": is_idp,
                    "is_self_d": is_self_d,
                    "is_lib": is_lib,
                    "is_sl": is_sl,
                    "is_minors": is_minors,
                    "is_oe": is_oe,
                    "is_couns": is_couns,
                    "gpu_required": bool(ss.get("gpu_required", False)),
                    "policy_allowed_room_codes": ss.get("policy_allowed_room_codes"),
                    "lab_limit": int(pol_cap) if is_lab and pol_cap is not None else None,
                    "policy_library_allowed_days": ss.get("policy_library_allowed_days"),
                    "policy_library_allowed_periods": ss.get("policy_library_allowed_periods"),
                    "policy_sl_allowed_slots": ss.get("policy_sl_allowed_slots"),
                    "policy_counselling_day": ss.get("policy_counselling_day"),
                    "policy_counselling_period": ss.get("policy_counselling_period"),
                    "lead_faculty": lead_fac,
                    "lead_faculty_id": ss.get("faculty_id"),
                    "co_faculty": co_facs,
                    "student_count": _positive_int(sec_by_id[sid].get("student_count") or sec_by_id[sid].get("strength")) or 1,
                    "suffix": comp_suffix,
                    "institution_id": ss.get("institution_id") or inst_id,
                    "academic_year": ss.get("academic_year") or sec_by_id[sid].get("academic_year"),
                    "academic_year_id": (
                        ss.get("academic_year_id")
                        or sec_by_id[sid].get("academic_year_id")
                        or (getattr(approved_policy_snapshot, "academic_year_id", None) if approved_policy_snapshot is not None else None)
                    ),
                    "session_id": ss.get("session_id") or sec_by_id[sid].get("session_id"),
                })
                raw_ss_by_idx.append(ss)
                comp_idx_by_sec_sub[(sid, sub_code)].append(idx)
                base_c = _base_subject_code(sub_code)
                if base_c != sub_code:
                    comp_idx_by_sec_sub[(sid, base_c)].append(idx)

            if is_lab and raw_span >= 2 and needed >= raw_span:
                full_blocks = needed // raw_span
                remainder = needed % raw_span
                _add_comp(full_blocks * raw_span, raw_span)
                if remainder > 0:
                    _add_comp(remainder, 1, "_rem")
            else:
                _add_comp(needed, 1)

        # Build combined-cohort sync pairs (only equal-demand, same-span, same-shift pairs!)
        from .dsu_cohorts import cohort_root, link_to_primary

        sync_parent: Dict[int, int] = {c["idx"]: c["idx"] for c in comps}
        designated_room_by_root: Dict[int, str] = {}

        def _find(x: int) -> int:
            return cohort_root(sync_parent, x)

        def _resolve_sec_id(raw_ref: Any) -> Any:
            if raw_ref in sec_by_id:
                return raw_ref
            s_norm = str(raw_ref or "").strip().upper()
            if s_norm in sec_record_to_solver_id:
                return sec_record_to_solver_id[s_norm]
            if s_norm in sec_name_to_id:
                return sec_name_to_id[s_norm]
            return None

        for grp in combined_groups or []:
            if not isinstance(grp, dict):
                continue
            refs = grp.get("section_ids") or []
            resolved_sids = [r for r in (_resolve_sec_id(x) for x in refs) if r is not None]
            if len(resolved_sids) < 2:
                continue
            sub_tokens = {str(x).strip().upper() for x in (grp.get("subject_ids") or []) if x is not None}
            if grp.get("subject_code"):
                bc = _base_subject_code(grp["subject_code"])
                sub_tokens.update({bc, str(grp["subject_code"]).strip().upper()})
            g_room = grp.get("room_id") or grp.get("designated_room_code")
            exact_binding = grp.get("policy_exact_binding") is True
            if not exact_binding:
                # Only hard-merge exact policy bindings so unverified legacy directives
                # never silently reduce faculty/room capacity or cause artificial conflicts.
                continue
            for token in sorted(sub_tokens):
                pri_list = comp_idx_by_sec_sub.get((resolved_sids[0], token), [])
                if not pri_list:
                    continue
                for pri_idx in pri_list:
                    pc = comps[pri_idx]
                    for sec_sid in resolved_sids[1:]:
                        for sec_idx in comp_idx_by_sec_sub.get((sec_sid, token), []):
                            sc_obj = comps[sec_idx]
                            if (
                                sc_obj["activity_type"] == pc["activity_type"]
                                and sc_obj["needed"] == pc["needed"]
                                and sc_obj["span"] == pc["span"]
                                and sc_obj["shift"] == pc["shift"]
                            ):
                                link_to_primary(sync_parent, pri_idx, sec_idx)
                                if g_room:
                                    designated_room_by_root[_find(pri_idx)] = str(g_room)

        # Determine eligible rooms per component group (for capacity counts & Stage 2)
        members_by_root: Dict[int, List[int]] = defaultdict(list)
        for c in comps:
            members_by_root[_find(c["idx"])].append(c["idx"])

        def _eligible_rooms_for_comp(c: Dict[str, Any], *, prefer_modality: bool = True) -> List[Dict[str, Any]]:
            if c["is_self_d"]:
                return []
            root = _find(c["idx"])
            members = [comps[i] for i in members_by_root[root]]
            eff_strength = max(m["student_count"] for m in members)
            if len(members) > 1:
                eff_strength = sum(m["student_count"] for m in members)
            desig = designated_room_by_root.get(root)
            desig_canon = ConstraintRules.canonical_room_code(desig) if desig else ""
            out: List[Dict[str, Any]] = []
            for r in phys_rooms:
                if desig_canon and ConstraintRules.canonical_room_code(r["code"]) != desig_canon:
                    continue
                if c["is_lab"] and c["gpu_required"] and not bool(r.get("gpu_capable", False)):
                    continue
                if c["policy_allowed_room_codes"] is not None:
                    allowed = {ConstraintRules.canonical_room_code(str(x)) for x in c["policy_allowed_room_codes"]}
                    if ConstraintRules.canonical_room_code(r["code"]) not in allowed:
                        continue
                if not is_room_eligible_for_profile(
                    section_id=c["section_id"],
                    section_record_id=c["section_record_id"],
                    subject_id=c["subject_id"],
                    room=r,
                    section_strength=eff_strength,
                    room_profiles=room_profiles,
                    section_profiles=section_profiles,
                    subject_profiles=subject_profiles,
                    section_batches=section_batches,
                    raw_subject_id=c["raw_subject_id"],
                ):
                    continue
                # Joint coloring may combine room pools, but a physical room
                # must still support the component's teaching modality.
                if prefer_modality or not getattr(self.config, "class_coverage_only", False):
                    is_lab_rm = r["room_type"] in ConstraintRules.LAB_ROOM_TYPES
                    is_cls_rm = r["room_type"] in ConstraintRules.CLASSROOM_TYPES
                    if c["is_idp"] and not prefer_modality:
                        pass
                    elif c["is_lab"] and not is_lab_rm:
                        continue
                    elif not c["is_lab"] and not is_cls_rm and not (
                        not prefer_modality and is_lab_rm and (
                            c["subject_type"] == "CRT" or (
                                c["subject_type"] == "T" and ConstraintRules.is_programming_tutorial(c["subject_code"])
                            )
                        )
                    ):
                        continue
                out.append(r)
            return out

        def _count_eligible_modality(is_lab_flag: bool, shift: str) -> int:
            pool_ids = set()
            for r in phys_rooms:
                r_prof = (room_profiles or {}).get(r.get("id")) or {}
                allowed_shifts = r_prof.get("allowed_shift_codes")
                if isinstance(allowed_shifts, list) and allowed_shifts:
                    norm_sh = {str(x).strip().upper() for x in allowed_shifts if str(x).strip()}
                    if norm_sh and shift not in norm_sh:
                        continue
                if is_lab_flag and r["room_type"] in ConstraintRules.LAB_ROOM_TYPES:
                    pool_ids.add(r["id"])
                elif not is_lab_flag and r["room_type"] in ConstraintRules.CLASSROOM_TYPES:
                    pool_ids.add(r["id"])
            return len(pool_ids)

        def _room_pool_cap_ok(pool_list: List[Dict[str, Any]], min_strength: int) -> int:
            return sum(1 for r in pool_list if int(r.get("capacity") or 0) >= min_strength)

        # Modality room pool counts per shift (using max common student strength or min >= 1)
        min_active_strength = min((c["student_count"] for c in comps if not c["is_self_d"]), default=1)
        max_active_strength = max((c["student_count"] for c in comps if not c["is_self_d"]), default=1)
        lab_pool_all = [r for r in phys_rooms if r["room_type"] in ConstraintRules.LAB_ROOM_TYPES and int(r.get("capacity") or 0) >= min_active_strength]
        cls_pool_all = [r for r in phys_rooms if r["room_type"] in ConstraintRules.CLASSROOM_TYPES and int(r.get("capacity") or 0) >= min_active_strength]
        gpu_pool_all = [r for r in phys_rooms if bool(r.get("gpu_capable", False)) and int(r.get("capacity") or 0) >= min_active_strength]

        # ------------------------------------------------------------------
        # STAGE 1: GLOBAL TIME + FACULTY CP-SAT (NO ROOM-ID MULTIPLICATION!)
        # ------------------------------------------------------------------
        s1_t0 = time.perf_counter()
        model = cp_model.CpModel()
        y: Dict[Tuple[int, Any], cp_model.IntVar] = {}  # (root_idx, slot_id) -> bool
        occ_sec_slot: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = defaultdict(list)
        occ_fac_slot: Dict[Tuple[str, Any], List[cp_model.IntVar]] = defaultdict(list)
        occ_lab_slot: Dict[Any, List[cp_model.IntVar]] = defaultdict(list)
        occ_cls_slot: Dict[Any, List[cp_model.IntVar]] = defaultdict(list)
        occ_gpu_slot: Dict[Any, List[cp_model.IntVar]] = defaultdict(list)
        occ_phys_slot: Dict[Any, List[cp_model.IntVar]] = defaultdict(list)
        sec_day_labs: Dict[Tuple[Any, str], List[cp_model.IntVar]] = defaultdict(list)
        root_day_vars: Dict[Tuple[int, str], List[cp_model.IntVar]] = defaultdict(list)
        fac_shift_day_p: Dict[Tuple[str, str, str, int], List[cp_model.IntVar]] = defaultdict(list)
        lab_periods = defaultdict(lambda: defaultdict(list))
        lab_caps = {}
        fac_week_lead_vars: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
        fac_day_lead_vars: Dict[Tuple[str, str], List[cp_model.IntVar]] = defaultdict(list)
        capped_contacts = defaultdict(list)
        obj_terms: List[Any] = []

        # Helper to check if a faculty member is unavailable at a slot
        def _fac_blocked_at(fac_key: str, slot_obj: Dict[str, Any]) -> bool:
            if not fac_key:
                return False
            tid = str(slot_obj["id"]).strip().upper()
            dp = f"{slot_obj['day']}_{slot_obj['period']}".upper()
            if (fac_key, tid) in norm_blocked_facs or (fac_key, dp) in norm_blocked_facs:
                return True
            if faculty_availability:
                for fn_raw, avail in faculty_availability.items():
                    if _canon_faculty_key(fn_raw) != fac_key or not isinstance(avail, dict):
                        continue
                    day_avail = avail.get(slot_obj["day"])
                    if isinstance(day_avail, dict) and day_avail.get(str(slot_obj["period"])) is False:
                        return True
                    if isinstance(day_avail, (list, set)) and slot_obj["period"] in day_avail:
                        return True
            return False

        def available_rooms(pool, occupied):
            return [room for room in pool if all(
                (room["code"], str(slot["id"]).upper()) not in norm_blocked_rooms
                and (room["code"], f"{slot['day']}_{slot['period']}".upper()) not in norm_blocked_rooms
                for slot in occupied
            )]

        room_domains = defaultdict(lambda: defaultdict(list))
        # Track whether strict separated modality pools are actually viable for every non-virtual comp
        use_strict_modality_cap = True
        for c in comps:
            if not c["is_self_d"] and c["is_lab"] and len(_eligible_rooms_for_comp(c, prefer_modality=True)) == 0:
                use_strict_modality_cap = False
                break
            if not c["is_self_d"] and not c["is_lab"] and len(_eligible_rooms_for_comp(c, prefer_modality=True)) == 0:
                use_strict_modality_cap = False
                break

        for root, member_idxs in members_by_root.items():
            if stopped := stop_status():
                return self._empty_result(stopped, t_start, sections, section_subjects, is_provisional, is_dynamic)
            c = comps[root]
            sh = c["shift"]
            topo = topology_by_shift.get(sh)
            if topo is None:
                continue
            members = [comps[i] for i in member_idxs]
            is_lab = c["is_lab"]
            span = c["span"] if is_lab else 1
            needed = c["needed"]
            sessions_needed = needed // span if (is_lab and span >= 2) else needed

            all_fac_keys: List[str] = []
            seen_fk: Set[str] = set()
            lead_fk = _canon_faculty_key(c["lead_faculty"]) if c["lead_faculty"] else ""
            for m in members:
                if m["lead_faculty"]:
                    fk = _canon_faculty_key(m["lead_faculty"])
                    if fk and fk not in seen_fk:
                        all_fac_keys.append(fk)
                        seen_fk.add(fk)
                for co in m["co_faculty"]:
                    fk = _canon_faculty_key(co)
                    if fk and fk not in seen_fk:
                        all_fac_keys.append(fk)
                        seen_fk.add(fk)

            has_leader = any(
                ConstraintRules.is_leadership_faculty(m["lead_faculty"]) or (_canon_faculty_key(m["lead_faculty"]) in norm_leaders)
                for m in members if m["lead_faculty"]
            )
            in_minors_sec = (
                any(m["section_id"] in minors_secs for m in members)
                if eff_mh_policy.get("scope_mode") == "section_enrollment"
                # Global policy applies across decomposition boundaries.
                # A child can contain no minors while another child does.
                else has_minors_demand or (mh_applicable and is_dynamic and not is_provisional)
            )

            # Policy windows
            lib_days = {_canon_day(d) for d in c["policy_library_allowed_days"]} if isinstance(c["policy_library_allowed_days"], list) else None
            lib_periods = {int(p) for p in c["policy_library_allowed_periods"]} if isinstance(c["policy_library_allowed_periods"], list) else None
            sl_coords = (
                {(_canon_day(it.get("day")), int(it["period"])) for it in c["policy_sl_allowed_slots"] if isinstance(it, dict) and it.get("period") is not None}
                if isinstance(c["policy_sl_allowed_slots"], list) else None
            )
            c_day = _canon_day(c["policy_counselling_day"]) if c["policy_counselling_day"] else None
            c_per = int(c["policy_counselling_period"]) if isinstance(c["policy_counselling_period"], int) and not isinstance(c["policy_counselling_period"], bool) else None

            cand_vars: List[cp_model.IntVar] = []
            eligible_pool = _eligible_rooms_for_comp(c, prefer_modality=False)
            valid_starts_by_day = topo.valid_lab_starts_by_day(span=span) if (is_lab and span >= 2) else None

            for slot_obj in slots_by_shift[sh]:
                d, p, tid = slot_obj["day"], slot_obj["period"], slot_obj["id"]
                if valid_starts_by_day is not None and p not in valid_starts_by_day.get(d, []):
                    continue

                occupied_slot_objs: List[Dict[str, Any]] = []
                if is_lab and span >= 2:
                    ok_span = True
                    for off in range(span):
                        so = slot_by_shift_dp.get((sh, d, p + off))
                        if so is None:
                            ok_span = False
                            break
                        occupied_slot_objs.append(so)
                    if not ok_span:
                        continue
                else:
                    occupied_slot_objs = [slot_obj]

                # Hard policy/window filters
                skip = False
                for so in occupied_slot_objs:
                    od, op = so["day"], so["period"]
                    # With no policy override, use the same default protection
                    # as extended validation, including every practical period.
                    if (is_dynamic and not is_provisional and minors_honors_policy is None
                            and not ConstraintRules.check_minors_honors_slot_protection(
                                od, op, c["subject_code"], section_name=c["section_name"])):
                        skip = True
                        break
                    if mh_applicable:
                        if c["is_minors"] and not (od in mh_days and op in mh_periods):
                            skip = True
                            break
                        if not c["is_minors"] and in_minors_sec and od in mh_days and op in mh_periods:
                            skip = True
                            break
                    # A released senior reservation still constrains actual
                    # SL activities in non-target blank-morning cohorts.
                    invalid_senior_sl = (
                        c["is_sl"] and ConstraintRules.is_blank_morning_cohort(c["section_name"])
                        and not ConstraintRules.check_4th_year_slel_slot_protection(
                            od, op, c["subject_code"], section_name=c["section_name"])
                    )
                    if invalid_senior_sl or ((c["is_oe"] or c["is_lib"] or (c["is_sl"] and not sl_coords)) and op == 1):
                        skip = True
                        break
                    if has_leader and op in (1, 2):
                        skip = True
                        break
                    if c["is_lib"] and lib_days is not None and lib_periods is not None:
                        if od not in lib_days or op not in lib_periods:
                            skip = True
                            break
                    if c["is_sl"] and sl_coords is not None and (od, op) not in sl_coords:
                        skip = True
                        break
                    if c["is_couns"] and c_day is not None and c_per is not None and (od != c_day or op != c_per):
                        skip = True
                        break
                    if not c["is_self_d"] and any(_fac_blocked_at(fk, so) for fk in all_fac_keys):
                        skip = True
                        break
                if skip:
                    continue

                if not c["is_self_d"]:
                    free = available_rooms(eligible_pool, occupied_slot_objs)
                    if not free:
                        continue
                v = model.new_bool_var(f"ts_{root}_{tid}")
                if not c["is_self_d"]:
                    domain = frozenset(r["id"] for r in free)
                    for occupied in occupied_slot_objs:
                        room_domains[occupied["id"]][domain].append(v)
                    # Prefer starts with spare eligible venues for later cohorts.
                    if len(free) < len(eligible_pool):
                        obj_terms.append(v * (len(eligible_pool) - len(free)))
                y[(root, tid)] = v
                cand_vars.append(v)

                if is_lab:
                    for m in members:
                        sec_day_labs[(m["section_id"], d)].append(v)
                    # Mild packing preference to avoid straddling two canonical lab blocks (e.g. P4-P5 / P7-P8)
                    if p not in (1, 3, 6):
                        obj_terms.append(v * 5)

                if not c["is_minors"] and not c["is_self_d"] and c["activity_type"] in ("L", "T"):
                    root_day_vars[(root, d)].append(v)

                for so in occupied_slot_objs:
                    so_id, so_d, so_p = so["id"], so["day"], so["period"]
                    for m in members:
                        occ_sec_slot[(m["section_id"], so_id)].append(v)
                        if m["is_lab"]:
                            key = (m["section_id"], ConstraintRules.normalize_string(m["subject_code"]), so_d)
                            lab_periods[key][so_p].append(v)
                            if m["lab_limit"] is not None:
                                lab_caps[key] = min(lab_caps.get(key, 12), m["lab_limit"])
                    if not c["is_self_d"]:
                        occ_phys_slot[so_id].append(v)
                        if c["is_lab"]:
                            occ_lab_slot[so_id].append(v)
                        else:
                            occ_cls_slot[so_id].append(v)
                        if c["is_lab"] and c["gpu_required"]:
                            occ_gpu_slot[so_id].append(v)
                        for fk in all_fac_keys:
                            if fk in norm_daily_caps:
                                capped_contacts[(fk, so_d)].append(v)
                            occ_fac_slot[(fk, so_id)].append(v)
                            fac_shift_day_p[(fk, sh, so_d, so_p)].append(v)
                        if lead_fk:
                            fac_week_lead_vars[lead_fk].append(v)
                            fac_day_lead_vars[(lead_fk, so_d)].append(v)

            if not cand_vars:
                logger.warning("[TwoStage] Zero legal time slots for %s %s (%s)", c["section_name"], c["subject_code"], c["activity_type"])
                return self._empty_result("INFEASIBLE", t_start, sections, section_subjects, is_provisional, is_dynamic, reason=f"No legal slots for {c['section_name']} {c['subject_code']}")
            model.add(sum(cand_vars) == sessions_needed)

        # HC-03: Section no-overlap (including cross-shift overlaps!)
        for vs in occ_sec_slot.values():
            if len(vs) > 1:
                model.add_at_most_one(vs)
        for sid in sec_by_id:
            for left_id, right_id in cross_shift_overlaps:
                vs = occ_sec_slot.get((sid, left_id), []) + occ_sec_slot.get((sid, right_id), [])
                if len(vs) > 1:
                    model.add_at_most_one(vs)

        # HC-02: Faculty no-overlap (lead + ALL co-faculty, including cross-shift overlaps!)
        all_fac_keys_used = {fk for fk, _ in occ_fac_slot}
        for vs in occ_fac_slot.values():
            if len(vs) > 1:
                model.add_at_most_one(vs)
        for fk in sorted(all_fac_keys_used):
            for left_id, right_id in cross_shift_overlaps:
                vs = occ_fac_slot.get((fk, left_id), []) + occ_fac_slot.get((fk, right_id), [])
                if len(vs) > 1:
                    model.add_at_most_one(vs)

        # Every candidate restricted to a subset of a pool consumes one of
        # its remaining rooms. Stage 2 still proves a consistent assignment.
        for domains in room_domains.values():
            for pool in domains:
                restricted = [v for subset, choices in domains.items() if subset <= pool for v in choices]
                if len(restricted) > len(pool):
                    model.add(sum(restricted) <= len(pool))

        # Global physical room-type capacity counts per slot (and overlapping cross-shift pairs)
        n_lab = len(lab_pool_all)
        n_cls = len(cls_pool_all)
        n_gpu = len(gpu_pool_all)
        n_phys = len(lab_pool_all) + len(cls_pool_all)
        if use_strict_modality_cap and n_lab > 0 and n_cls > 0:
            for slot_obj in usable_slots:
                tid = slot_obj["id"]
                lvs = occ_lab_slot.get(tid, [])
                if len(lvs) > n_lab:
                    model.add(sum(lvs) <= n_lab)
                cvs = occ_cls_slot.get(tid, [])
                if len(cvs) > n_cls:
                    model.add(sum(cvs) <= n_cls)
                gvs = occ_gpu_slot.get(tid, [])
                if n_gpu > 0 and len(gvs) > n_gpu:
                    model.add(sum(gvs) <= n_gpu)
        elif n_phys > 0:
            for slot_obj in usable_slots:
                tid = slot_obj["id"]
                pvs = occ_phys_slot.get(tid, [])
                if len(pvs) > n_phys:
                    model.add(sum(pvs) <= n_phys)

        # Soft <= 1 lab/day per section (steep penalty so 2 labs/day only happens when mathematically required)
        for (sid, d), vs in sec_day_labs.items():
            if len(vs) > 1:
                sl = model.new_int_var(0, len(vs), f"ts_ld_{sid}_{d}")
                model.add(sum(vs) <= 1 + sl)
                obj_terms.append(sl * 5000)

        # SC-04: Spread lectures/tutorials across days (<=1/day when needed <= days, <=2 otherwise)
        for (root, d), vs in root_day_vars.items():
            if len(vs) > 1:
                sh = comps[root]["shift"]
                num_days = max(1, len(topology_by_shift[sh].operating_days))
                cap_d = 2 if comps[root]["needed"] > num_days else 1
                model.add(sum(vs) <= cap_d)

        # The lab audit merges adjacent periods, even across separate starts
        # and the single-period remainder of a longer component.
        for key, cap in lab_caps.items():
            periods = lab_periods[key]
            for start in periods:
                window = range(start, start + cap + 1)
                if all(p in periods for p in window):
                    model.add(sum(v for p in window for v in periods[p]) <= cap)

        # Compute per-faculty configured continuous practical span (>3) before
        # adding morning windows so dynamic-calendar institutions honor approved
        # spans while legacy/unconfigured faculty strictly keep the <=3 cap.
        fac_max_lab: Dict[str, int] = defaultdict(lambda: 3)
        for c in comps:
            if c["is_lab"] and c["span"] > 3:
                for fn in ([c["lead_faculty"]] if c["lead_faculty"] else []) + list(c["co_faculty"]):
                    fk = _canon_faculty_key(fn)
                    if fk:
                        fac_max_lab[fk] = max(fac_max_lab[fk], c["span"])

        _dyn_morn = bool(allow_dynamic_calendar or getattr(self.config, "allow_dynamic_calendar", False))

        # Apply the shared checker morning windows across shifts and stages.
        # Count a period once, even for simultaneous combined-cohort rows.
        from .csat_solver import _add_hierarchical_faculty_morning_windows
        faculty_periods = defaultdict(list)
        for (fk, _, day, period), variables in fac_shift_day_p.items():
            faculty_periods[fk, day, period].extend(variables)
        faculty_days = {(fk, day) for fk, day, _ in faculty_periods}
        for key, variables in faculty_periods.items():
            if len(variables) > 1:
                occupied = model.new_bool_var(f"ts_teaching_{len(variables)}_{key[1]}_{key[2]}")
                model.add_max_equality(occupied, variables)
                faculty_periods[key] = [occupied]
        _add_hierarchical_faculty_morning_windows(
            model,
            faculty_periods,
            norm_blocked_facs,
            faculty_days,
            max_consecutive_by_faculty=dict(fac_max_lab) if _dyn_morn else None,
        )
        # In a decomposed solve, avoid consuming the last flexible period in
        # a teaching window when a less crowded day is still available.
        if is_provisional:
            for fk, day in sorted(faculty_days):
                if _dyn_morn and fac_max_lab.get(fk, 3) > 3:
                    continue
                for start in (1, 2):
                    window = range(start, start + 4)
                    prior = sum((fk, f"{day}_{p}") in norm_blocked_facs for p in window)
                    choices = [v for p in window for v in faculty_periods.get((fk, day, p), ())]
                    if choices and prior < 3 and len(choices) + prior >= 3:
                        saturated = model.new_bool_var("ts_saturated_window")
                        model.add(sum(choices) + prior <= 2 + saturated)
                        obj_terms.append(25 * saturated)

        # Also retain configured calendar fatigue windows outside the morning.
        for fk, sh, d in sorted({(fk, sh, d) for fk, sh, d, _ in fac_shift_day_p}):
            topo = topology_by_shift.get(sh)
            if topo is None:
                continue
            max_c = fac_max_lab[fk]
            for window in topo.fatigue_windows_by_day(span=max_c + 1, major_break_minutes=30).get(d, []):
                wvars = [v for p in window for v in fac_shift_day_p.get((fk, sh, d, p), [])]
                if len(wvars) > max_c:
                    model.add(sum(wvars) <= max_c)

        # Explicit daily limits count every teaching contact, including co-teaching.
        for (fk, day), contacts in capped_contacts.items():
            prior = sum(key == fk and tid.startswith(f"{day}_") and tid.rsplit("_", 1)[-1].isdigit()
                        for key, tid in norm_blocked_facs)
            model.add(sum(contacts) <= norm_daily_caps[fk] - prior)
            # Prefer balanced days to preserve capacity for later batches.
            for threshold in range(max(1, prior), norm_daily_caps[fk]):
                excess = model.new_int_var(0, norm_daily_caps[fk], f"contact_load_{fk}_{day}_{threshold}")
                model.add(excess >= sum(contacts) + prior - threshold)
                obj_terms.append(excess * 10)
        # Default lead workloads remain preferences.
        for (fk, d), dvars in fac_day_lead_vars.items():
            if fk in norm_daily_caps:
                continue
            dcap = norm_daily_caps.get(fk, daily_cap_default)
            if len(dvars) > dcap:
                sl = model.new_int_var(0, len(dvars), f"ts_fd_{fk}_{d}")
                model.add(sum(dvars) <= dcap + sl)
                obj_terms.append(sl * 60)
        for fk, wvars in fac_week_lead_vars.items():
            wcap = norm_weekly_caps.get(fk)
            if wcap is not None and len(wvars) > wcap:
                sl = model.new_int_var(0, len(wvars), f"ts_fwk_{fk}")
                model.add(sum(wvars) <= wcap + sl)
                obj_terms.append(sl * 1000)

        if obj_terms:
            model.minimize(sum(obj_terms))

        if stopped := stop_status():
            return self._empty_result(stopped, t_start, sections, section_subjects, is_provisional, is_dynamic)
        remaining = deadline.remaining()
        # Seeded search also stops at the deterministic cap. Keep coloring
        # time proportional for short stages without losing 30% of long ones.
        reserve = min(remaining * 0.30, 1.0) if seed is not None else remaining * 0.30
        s1_budget = min(remaining - reserve, 90.0)
        s1_solver = cp_model.CpSolver()
        s1_solver.parameters.max_time_in_seconds = s1_budget
        s1_solver.parameters.num_search_workers = num_workers
        if seed is not None:
            s1_solver.parameters.random_seed = int(seed)
            # A wall-clock stop during objective search selects different
            # incumbents even with one worker and an identical model.
            s1_solver.parameters.max_deterministic_time = 1.0
        from backend.solver.cooperative_stop import solve_interruptibly
        s1_status = solve_interruptibly(s1_solver, model, cancel_check)
        if callable(cancel_check) and cancel_check():
            return self._empty_result("CANCELLED", t_start, sections, section_subjects, is_provisional, is_dynamic, reason="Cancelled during time assignment")
        s1_time = round(time.perf_counter() - s1_t0, 2)
        s1_status_name = s1_solver.status_name(s1_status)
        logger.info(
            "[TwoStage] Stage 1 (Time+Faculty): status=%s, vars=%d, constr=%d, time=%.2fs",
            s1_status_name, len(model.proto.variables), len(model.proto.constraints), s1_time,
        )
        if s1_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return self._empty_result(
                s1_status_name, t_start, sections, section_subjects, is_provisional, is_dynamic,
                diagnostics={"solver_strategy": "TWO_STAGE", "stage_1_status": s1_status_name, "stage_1_runtime_s": s1_time},
            )

        # Extract scheduled sessions per root
        scheduled_sessions: List[Tuple[int, Dict[str, Any]]] = []
        for (root, tid), var in y.items():
            if s1_solver.value(var) == 1:
                scheduled_sessions.append((root, slot_by_id[tid]))

        # ------------------------------------------------------------------
        # STAGE 2: EXACT ROOM-TYPE COLORING CP-SAT
        # ------------------------------------------------------------------
        s2_t0 = time.perf_counter()

        def _color_sessions(
            subset: List[Tuple[int, Dict[str, Any]]],
            *,
            prefer_modality: bool,
            timeout_s: float,
        ) -> Tuple[Optional[Dict[int, Dict[str, Any]]], str]:
            if not subset:
                return {}, "OPTIMAL"
            rm = cp_model.CpModel()
            rx: Dict[Tuple[int, int], cp_model.IntVar] = {}
            r_occ: Dict[Tuple[Any, Any], List[cp_model.IntVar]] = defaultdict(list)
            r_obj: List[Any] = []
            room_idx_map = {r["id"]: ri for ri, r in enumerate(phys_rooms)}
            preferred = {}
            preferred_keys = []

            for si, (root, start_slot) in enumerate(subset):
                if stopped := stop_status():
                    return None, stopped
                c = comps[root]
                sh, d, p = c["shift"], start_slot["day"], start_slot["period"]
                span = c["span"] if c["is_lab"] else 1
                occ_slots = [slot_by_shift_dp[(sh, d, p + off)] for off in range(span)]
                elig = _eligible_rooms_for_comp(c, prefer_modality=prefer_modality)
                if not elig:
                    return None, "INFEASIBLE"
                sv: List[cp_model.IntVar] = []
                prior = [hinted.get((str(comps[i]["section_id"]), str(comps[i]["subject_id"]),
                                     str(so["id"]), str(comps[i]["activity_type"])))
                         for i in members_by_root[root] for so in occ_slots] if hinted else []
                for r in available_rooms(elig, occ_slots):
                    ri = room_idx_map[r["id"]]
                    rv = rm.new_bool_var(f"rm_{si}_{ri}")
                    rx[(si, ri)] = rv
                    if prior and all(ids == {str(r["id"])} for ids in prior):
                        preferred[si] = rv
                        preferred_keys.extend((str(comps[i]["section_id"]), str(comps[i]["subject_id"]),
                                               str(so["id"]), str(comps[i]["activity_type"]))
                                              for i in members_by_root[root] for so in occ_slots)
                    sv.append(rv)
                    for so in occ_slots:
                        r_occ[(ri, so["id"])].append(rv)
                    if not prefer_modality:
                        is_lab_rm = r["room_type"] in ConstraintRules.LAB_ROOM_TYPES
                        if c["is_lab"] and not is_lab_rm:
                            r_obj.append(rv * 100)
                        elif not c["is_lab"] and is_lab_rm:
                            r_obj.append(rv * 50)
                if not sv:
                    return None, "INFEASIBLE"
                rm.add_exactly_one(sv)

            for vs in r_occ.values():
                if len(vs) > 1:
                    rm.add_at_most_one(vs)
            for ri in range(len(phys_rooms)):
                for left_id, right_id in cross_shift_overlaps:
                    vs = r_occ.get((ri, left_id), []) + r_occ.get((ri, right_id), [])
                    if len(vs) > 1:
                        rm.add_at_most_one(vs)
            if r_obj:
                rm.minimize(sum(r_obj))
            if len(preferred) == len(subset):
                chosen = {v.index for v in preferred.values()}
                busy = {(ri, tid) for (ri, tid), vs in r_occ.items()
                        if any(v.index in chosen for v in vs)}
                if (len(busy) == sum(v.index in chosen for vs in r_occ.values() for v in vs)
                        and not any((ri, a) in busy and (ri, b) in busy
                                    for ri in range(len(phys_rooms)) for a, b in cross_shift_overlaps)):
                    for (si, _), var in rx.items():
                        rm.add_hint(var, int(var.index in chosen))
                    applied_keys.update(preferred_keys)

            rs = cp_model.CpSolver()
            if stopped := stop_status():
                return None, stopped
            rs.parameters.max_time_in_seconds = min(deadline.remaining(), timeout_s)
            rs.parameters.num_search_workers = num_workers
            if seed is not None:
                rs.parameters.random_seed = int(seed)
            rst = solve_interruptibly(rs, rm, cancel_check)
            if callable(cancel_check) and cancel_check():
                return None, "CANCELLED"
            rst_name = rs.status_name(rst)
            if rst not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                return None, rst_name
            mapping: Dict[int, Dict[str, Any]] = {}
            for si in range(len(subset)):
                for ri in range(len(phys_rooms)):
                    rv = rx.get((si, ri))
                    if rv is not None and rs.value(rv) == 1:
                        mapping[si] = phys_rooms[ri]
                        break
            return mapping, rst_name

        rem_budget = deadline.remaining()
        non_virtual = [(root, so) for root, so in scheduled_sessions if not comps[root]["is_self_d"]]
        lab_subset = [(root, so) for root, so in non_virtual if comps[root]["is_lab"]]
        cls_subset = [(root, so) for root, so in non_virtual if not comps[root]["is_lab"]]

        lab_map, s2_lab_status = _color_sessions(lab_subset, prefer_modality=use_strict_modality_cap, timeout_s=rem_budget * 0.5)
        cls_map, s2_cls_status = _color_sessions(cls_subset, prefer_modality=use_strict_modality_cap, timeout_s=rem_budget * 0.5)
        used_fallback_pool = False

        for phase_status in (s2_lab_status, s2_cls_status):
            if phase_status in ("TIMEOUT", "CANCELLED"):
                return self._empty_result(phase_status, t_start, sections, section_subjects, is_provisional, is_dynamic)
        if lab_map is None or cls_map is None:
            used_fallback_pool = True
            logger.info("[TwoStage] Separated room pools (%s/%s) fell back to combined dual-use pool.", s2_lab_status, s2_cls_status)
            comb_map, comb_status = _color_sessions(non_virtual, prefer_modality=False, timeout_s=deadline.remaining())
            s2_lab_status = comb_status
            s2_cls_status = comb_status
            if comb_map is None:
                unavailable = defaultdict(int)
                for root, start in non_virtual:
                    comp = comps[root]
                    pool = _eligible_rooms_for_comp(comp, prefer_modality=False)
                    occupied = [slot_by_shift_dp[(comp["shift"], start["day"], start["period"] + i)]
                                for i in range(comp["span"] if comp["is_lab"] else 1)]
                    if not pool:
                        unavailable["no_eligible_room"] += 1
                    elif all(any((r["code"], str(s["id"]).upper()) in norm_blocked_rooms
                                 or (r["code"], f"{s['day']}_{s['period']}".upper()) in norm_blocked_rooms
                                 for s in occupied) for r in pool):
                        unavailable["prior_occupancy_lab" if comp["is_lab"] else "prior_occupancy_class"] += 1
                return self._empty_result(
                    # Exhausting one fixed time assignment is not global infeasibility.
                    "PARTIAL" if comb_status == "INFEASIBLE" else comb_status,
                    t_start, sections, section_subjects, is_provisional, is_dynamic,
                    diagnostics={
                        "solver_strategy": "TWO_STAGE",
                        "stage_1_status": s1_status_name,
                        "stage_2_status": comb_status,
                        "room_failures": dict(unavailable),
                        "stage_1_runtime_s": s1_time,
                    },
                )
            room_assignment_by_pair: Dict[Tuple[int, Any], Dict[str, Any]] = {
                (non_virtual[si][0], non_virtual[si][1]["id"]): comb_map[si] for si in range(len(non_virtual))
            }
        else:
            room_assignment_by_pair = {}
            for si, (root_i, slot_i) in enumerate(lab_subset):
                room_assignment_by_pair[(root_i, slot_i["id"])] = lab_map[si]
            for si, (root_i, slot_i) in enumerate(cls_subset):
                room_assignment_by_pair[(root_i, slot_i["id"])] = cls_map[si]

        s2_time = round(time.perf_counter() - s2_t0, 2)
        stale = applied = 0
        if hint_rows:
            identities = {(str(c["section_id"]), str(c["subject_id"]), str(c["activity_type"])) for c in comps}
            valid_slots = {str(t) for t in slot_by_id}
            valid_rooms = {str(r["id"]) for r in phys_rooms} | {str(self.VIRTUAL_ROOM_ID)}
            for key in hint_rows:
                if key in applied_keys:
                    applied += 1
                elif ((key[0],key[1],key[3]) not in identities or key[2] not in valid_slots
                      or not hinted[key] & valid_rooms):
                    stale += 1
        hint_stats = dict(received=len(hint_rows)+bad_hints, applied=applied, stale=stale,
                          rejected=len(hint_rows)+bad_hints-applied-stale)

        # Emit entries for all members (expanding multi-period labs into 1 row/period)
        entries: List[Dict[str, Any]] = []
        for root, start_slot in scheduled_sessions:
            base_c = comps[root]
            sh, d, p = base_c["shift"], start_slot["day"], start_slot["period"]
            span = base_c["span"] if base_c["is_lab"] else 1
            rm_obj = None if base_c["is_self_d"] else room_assignment_by_pair.get((root, start_slot["id"]))
            occ_slots = [slot_by_shift_dp[(sh, d, p + off)] for off in range(span)]
            for member_idx in members_by_root[root]:
                c = comps[member_idx]
                facs_all = ([c["lead_faculty"]] if c["lead_faculty"] else []) + list(c["co_faculty"])
                for so in occ_slots:
                    emitted: Dict[str, Any] = {
                        "id": f"{c['section_id']}_{c['subject_id']}_{so['id']}",
                        "section_id": c["section_id"],
                        "section_record_id": c["section_record_id"],
                        "section": c["section_name"],
                        "section_name": c["section_name"],
                        "sectionName": c["section_name"],
                        "shift_code": sh,
                        "subject_id": c["subject_id"],
                        "section_subject_record_id": c["section_subject_record_id"],
                        "source_component_type": c["activity_type"],
                        "subject_record_id": c["raw_subject_id"],
                        "activity_type": (
                            "LIB"
                            if c["is_lib"]
                            else (
                                c["subject_type"]
                                if c["subject_type"] in {
                                    "LIBRARY", "LIB", "SL_EL", "SL", "MINORS", "HONORS", "M_H",
                                    "COUNSELLING", "MENTORING", "CRT", "OE", "OPEN_ELECTIVE",
                                    "IKS", "NPTEL", "MOOC", "IIC", "IDP",
                                }
                                else c["activity_type"]
                            )
                        ),
                        "subject": c["subject_name"],
                        "subject_code": c["subject_code"],
                        "subjectCode": c["subject_code"],
                        "subject_name": c["subject_name"],
                        "subjectName": c["subject_name"],
                        "room_id": self.VIRTUAL_ROOM_ID if rm_obj is None else rm_obj["id"],
                        "room": "VIRTUAL" if rm_obj is None else rm_obj["code"],
                        "room_code": "VIRTUAL" if rm_obj is None else rm_obj["code"],
                        "roomCode": "VIRTUAL" if rm_obj is None else rm_obj["code"],
                        "room_type": "library" if rm_obj is None else rm_obj["room_type"],
                        "room_capacity": 9999 if rm_obj is None else int(rm_obj.get("capacity") or 0),
                        "time_slot_id": so["id"],
                        "day": so["day"],
                        "period": so["period"],
                        "faculty": c["lead_faculty"],
                        "facultyName": c["lead_faculty"],
                        "facultyNames": facs_all,
                        "faculty_id": c["lead_faculty_id"],
                        "student_count": c["student_count"],
                        "effective_strength": c["student_count"],
                        "type": c["subject_type"],
                        "entry_type": c["subject_type"],
                        "subject_type": c["subject_type"],
                        "subjectType": c["subject_type"],
                        "total_slots_needed": c["needed"],
                        "gpu_required": c["gpu_required"],
                        "span_periods": span,
                        "spanPeriods": span,
                        "institution_id": c["institution_id"],
                    }
                    if c["academic_year"]:
                        emitted["academic_year"] = c["academic_year"]
                    if c["academic_year_id"] is not None:
                        emitted["academic_year_id"] = int(c["academic_year_id"])
                    if c["session_id"] is not None:
                        emitted["session_id"] = c["session_id"]
                    entries.append(emitted)

        # Independent demand reconciliation & conflict check
        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections,
            section_subjects=section_subjects,
            institution_id=inst_id,
            inject_institutional_slots=False,
            apply_academic_normalizations=not is_provisional,
        )
        demand_report = ledger.reconcile_solution(entries)
        checker = ConflictChecker(
            operating_days=sorted({s["day"] for s in usable_slots}),
            max_period=max(s["period"] for s in usable_slots),
            time_slots=usable_slots,
            allow_dynamic_calendar=is_dynamic,
        )
        section_years_by_id = {
            int(s["id"]): int(s["year_level"])
            for s in sections
            if s.get("id") is not None and s.get("year_level") is not None
        }
        minors_participating = sorted(
            {
                c["section_record_id"] if c.get("section_record_id") is not None else c["section_id"]
                for c in comps
                if c["is_minors"]
            },
            key=str,
        )
        checker_ctx: Dict[str, Any] = {
            "time_slots": usable_slots,
            "rooms": phys_rooms,
            "sections": sections,
            "section_subjects": section_subjects,
            "section_years_by_id": section_years_by_id,
            "minors_honors_participating_sections": minors_participating,
            "minors_honors_scope_mode": str(eff_mh_policy.get("scope_mode") or "global"),
            "allow_dynamic_calendar": is_dynamic,
            "verified_solver_combined_groups": [
                g for g in (combined_groups or [])
                if isinstance(g, dict) and g.get("policy_exact_binding") is True
            ],
        }
        if approved_policy_snapshot is not None:
            checker_ctx["approved_policy_snapshot"] = approved_policy_snapshot
        clash_report = checker.detect(
            entries,
            context=checker_ctx,
            check_extended_rules=True,
        )
        hard_violations = int(clash_report.total_hard_violations)
        total_runtime = round(time.perf_counter() - t_start, 2)
        is_complete = bool(demand_report.is_complete and clash_report.is_valid)
        # Decomposition never proves global optimality across coupled stages -> report FEASIBLE!
        final_status = "FEASIBLE" if is_complete else "PARTIAL"
        logger.info(
            "[TwoStage] Finished in %.2fs (s1=%.2fs/%s, s2=%.2fs/%s+%s): status=%s, entries=%d, hard_violations=%d, unscheduled=%d",
            total_runtime, s1_time, s1_status_name, s2_time, s2_lab_status, s2_cls_status,
            final_status, len(entries), hard_violations, demand_report.total_unscheduled_periods,
        )
        return {
            "status": final_status,
            "optimality_scope": "NONE",
            "objective_contract_honored": False,
            "runtime_seconds": total_runtime,
            "hard_violations": hard_violations,
            "soft_violations": int(len(clash_report.details or []) - hard_violations) if len(clash_report.details or []) > hard_violations else 0,
            "entries_count": len(entries),
            "entries": entries,
            "schedule": entries,
            "unscheduled_demand": demand_report.total_unscheduled_periods,
            "completion_rate": demand_report.overall_completion_rate,
            "is_complete": is_complete,
            "demand_report": demand_report.to_dict(),
            "candidate_assignment_periods": demand_report.total_candidate_assignment_periods,
            "valid_demand_covered_periods": demand_report.total_valid_covered_periods,
            "excess_assignment_periods": demand_report.total_excess_periods,
            "unmapped_assignment_periods": demand_report.total_unmapped_periods,
            "duplicate_assignment_periods": demand_report.total_duplicate_periods,
            "solver_diagnostics": {
                "solver_strategy": "TWO_STAGE",
                "stage_1_status": s1_status_name,
                "stage_1_runtime_s": s1_time,
                "stage_2_lab_status": s2_lab_status,
                "stage_2_cls_status": s2_cls_status,
                "stage_2_runtime_s": s2_time,
                "warm_hint_rows": hint_stats,
                "used_fallback_dual_use_pool": used_fallback_pool,
                "faculty_clashes": clash_report.faculty_clashes,
                "room_clashes": clash_report.physical_room_clashes,
                "student_clashes": clash_report.student_clashes,
                "room_type_clashes": getattr(clash_report, "room_type_clashes", 0),
                "conflict_details_count": len(clash_report.details or []),
            },
        }

    def _empty_result(
        self,
        status: str,
        t_start: float,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        is_provisional: bool,
        is_dynamic: bool,
        *,
        reason: Optional[str] = None,
        diagnostics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        unscheduled = sum(
            int(ss.get("total_slots_needed") or ss.get("required_slots") or ss.get("slots_needed") or 0)
            for ss in (section_subjects or [])
        )
        diag = dict(diagnostics or {"solver_strategy": "TWO_STAGE"})
        if reason:
            diag["reason"] = reason
        return {
            "status": status,
            "optimality_scope": "NONE",
            "objective_contract_honored": False,
            "runtime_seconds": round(time.perf_counter() - t_start, 2),
            "hard_violations": 0,
            "soft_violations": 0,
            "entries_count": 0,
            "entries": [],
            "schedule": [],
            "unscheduled_demand": unscheduled,
            "completion_rate": 0.0,
            "is_complete": False,
            "demand_report": None,
            "solver_diagnostics": diag,
        }
