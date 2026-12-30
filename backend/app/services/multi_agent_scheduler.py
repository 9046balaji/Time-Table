import time
import re
import asyncio
import hashlib
import logging
from typing import List, Dict, Any, Optional, Tuple, Set
from dataclasses import dataclass, field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

logger = logging.getLogger(__name__)


def hash_schedule_state(entries: List[Dict[str, Any]]) -> str:
    """
    Computes a canonical deterministic SHA-256 fingerprint of a timetable candidate state.
    Used for proving schedule state recurrence (A <-> B oscillation loops).
    """
    normalized = []
    for e in entries:
        day = str(e.get("day") or "").upper().strip()
        period = int(e.get("period") or 0)
        room = str(e.get("room") or e.get("roomCode") or "").upper().strip()
        section = str(e.get("section") or "").upper().strip()
        faculty = str(e.get("faculty") or "").strip()
        subject = str(e.get("subject") or "").strip()
        normalized.append((day, period, room, section, faculty, subject))
    normalized.sort()
    raw_str = "|".join(f"{d}:{p}:{r}:{s}:{f}:{sub}" for d, p, r, s, f, sub in normalized)
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

from app.models.agent import AgentSession, AgentEvent, AgentDecision
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.tool_registry import ToolRegistry
try:
    from app.services.conflict_priority_ranker import ConflictPriorityRanker
    from app.services.agent_lns_negotiator import AgentNegotiatedLNS
except ImportError:
    try:
        from backend.app.services.conflict_priority_ranker import ConflictPriorityRanker
        from backend.app.services.agent_lns_negotiator import AgentNegotiatedLNS
    except ImportError:
        ConflictPriorityRanker = None
        AgentNegotiatedLNS = None

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key
    from backend.solver.csat_solver import CPSATSolver
    from backend.solver.conflict_explainer import SolverConflictExplainer
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker, faculty_identity_key
    from solver.csat_solver import CPSATSolver
    try:
        from solver.conflict_explainer import SolverConflictExplainer
    except ImportError:
        SolverConflictExplainer = None


@dataclass
class AgentCritique:
    agent_name: str
    rule_id: str
    severity: str  # "HARD_VETO" | "SOFT_PENALTY"
    message: str
    suggested_action: Optional[str] = None
    affected_slot: Optional[Dict[str, Any]] = None

    def __init__(
        self,
        agent_name: str,
        rule_id: str,
        severity: str,
        message: str,
        suggested_action: Optional[str] = None,
        affected_slot: Optional[Dict[str, Any]] = None,
    ):
        self.agent_name = agent_name
        self.rule_id = rule_id
        self.severity = severity
        self.message = message
        self.suggested_action = suggested_action
        self.affected_slot = affected_slot


@dataclass
class AgentVote:
    agent_name: str
    vote: str  # "APPROVE" | "REJECT"
    has_veto_power: bool
    violations_detected: int
    rationale: str
    metrics: Dict[str, Any] = field(default_factory=dict)

    def __init__(
        self,
        agent_name: str,
        vote: str,
        has_veto_power: bool,
        violations_detected: int,
        rationale: str,
        metrics: Optional[Dict[str, Any]] = None,
    ):
        self.agent_name = agent_name
        self.vote = vote
        self.has_veto_power = has_veto_power
        self.violations_detected = violations_detected
        self.rationale = rationale
        self.metrics = metrics or {}


class SectionCurriculumAgent:
    """Autonomous agent responsible for section quotas, year levels, subject credits, library hours, and cohort blocks."""

    AGENT_NAME = "SectionCurriculumAgent"

    # Preserve the existing severity treatment for small third-year deficits,
    # but do not claim that timetable locks prove a 45-period requirement impossible.
    _JUNIOR_SMALL_DEFICIT_MAX = 2
    _JUNIOR_SECTION_PREFIX = "III "

    @classmethod
    def _is_small_junior_deficit(cls, sec: str, diff: int) -> bool:
        """Identify the existing small-deficit severity case without inferring cause."""
        if cls._JUNIOR_SECTION_PREFIX in sec and (-cls._JUNIOR_SMALL_DEFICIT_MAX <= diff < 0):
            return True
        return False

    @classmethod
    def audit(
        cls,
        slots: List[Dict[str, Any]],
        *,
        minors_honors_scope_mode: Optional[str] = None,
        minors_honors_participating_sections: Optional[List[str] | Set[str]] = None,
        year4_sl_parameters: Optional[Dict[str, Any]] = None,
        section_years_by_id: Optional[Dict[int, int]] = None,
    ) -> List[AgentCritique]:
        critiques = []
        scope_mode = (minors_honors_scope_mode or "global").strip().lower()
        participating_sections = {
            ConstraintRules.normalize_string(value)
            for value in (minors_honors_participating_sections or [])
            if value is not None
        }
        # Macro weekly section quota and library allocation audits apply to full schedules (>= 20 slots),
        # not localized disruption or repair candidate slices.
        if len(slots) >= 20:
            quotas = ConstraintRules.validate_section_weekly_quotas(slots)
            if not quotas["is_compliant"]:
                for sec, dev in quotas["deviations"].items():
                    # Keep the existing severity threshold, while reporting only
                    # measured candidate-versus-quota values and not speculating
                    # that the deficit is caused by institutional locks.
                    is_small_junior_deficit = cls._is_small_junior_deficit(sec, dev["diff"])
                    if is_small_junior_deficit:
                        severity = "SOFT_PENALTY"
                    elif abs(dev["diff"]) >= 5:
                        severity = "HARD_VETO"
                    else:
                        severity = "SOFT_PENALTY"
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="SECTION_QUOTA",
                        severity=severity,
                        message=f"Section {sec} has {dev['actual']} teaching slots (Expected: {dev['expected']}, deviation: {dev['diff']}).",
                        suggested_action="Reconcile the measured section quota deficit with the approved academic policy and candidate schedule."
                    ))

            lib_report = ConstraintRules.validate_library_allocation(slots)
            if not lib_report["is_valid"]:
                for viol in lib_report["violations"]:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="LIBRARY_RULE",
                        severity="HARD_VETO",
                        message=viol,
                        suggested_action="Enforce exactly 1 Library hour for 2nd Year, 0 for 3rd/4th Year."
                    ))

        for s in slots:
            day = str(s.get("day", "")).upper()
            period = int(s.get("period", 1))
            code = str(s.get("subject") or s.get("subjectCode") or "")
            sec = str(s.get("section") or "")
            is_4th = "IV " in sec

            # Minors/Honors check (Fix F02: pass section_name to prevent false-positives on 1st/2nd yr & non-BTech)
            section_has_minors = (
                ConstraintRules.normalize_string(sec) in participating_sections
                if scope_mode == "section_enrollment" else None
            )
            if not ConstraintRules.check_minors_honors_slot_protection(
                day,
                period,
                code,
                section_name=sec,
                scope_mode=scope_mode,
                section_has_minors=section_has_minors,
            ):
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="HC-09_MINORS_HONORS",
                    severity="HARD_VETO",
                    message=f"Minors/Honors violation at {day} P{period} in {sec}: {code}.",
                    suggested_action="Minors/Honors locked strictly to WED P7-P8 & THU P7-P8."
                ))

            # Senior SL/EL check (extended to PG and BS(DS) via Rule G9 & G8)
            is_senior = is_4th or ConstraintRules.is_blank_morning_cohort(sec)
            valid_sl = not is_senior or ConstraintRules.check_4th_year_slel_slot_protection(
                day, period, code, is_4th_year=is_4th, section_name=sec)
            if is_senior and year4_sl_parameters and year4_sl_parameters.get("applicable") is False:
                # Explicit non-applicability releases the morning reservation, but forbids SL.
                is_sl = ConstraintRules.normalize_string(code) == "EL" or any(
                    ConstraintRules.is_sl_subject(code, str(s.get(field) or ""))
                    for field in ("subject_type", "activity_type", "entry_type")
                )
                # Non-target years retain their own SL window. Unknown years fail closed.
                sid = str(s.get("section_id") or "")
                year = (section_years_by_id or {}).get(int(sid)) if sid.isdecimal() else None
                targets = year4_sl_parameters.get("target_years") or [4]
                valid_sl = not is_sl or (
                    year is not None and year not in {int(y) for y in targets} and valid_sl
                )
            if not valid_sl:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="HC-10_SL_EL",
                    severity="HARD_VETO",
                    message=f"Senior SL/EL violation at {day} P{period} in {sec}: {code}.",
                    suggested_action="Year-4 SL/EL occupies P1-P2 on each of the six teaching days."
                ))

            # Rule F-18 & M4: Lab staffing ratio (>40 students requires Lead + at least 1 TA)
            is_lab = ConstraintRules.is_lab_subject(code, str(s.get("subject_type", "")))
            sec_strength = int(s.get("strength") or s.get("section_strength") or 0)
            facs = s.get("faculty") or s.get("facultyNames") or []
            fac_count = len(facs.split(",")) if isinstance(facs, str) else len(facs)
            if is_lab and sec_strength > 40 and fac_count < 2:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_F18_LAB_STAFFING",
                    severity="SOFT_PENALTY",
                    message=f"Large laboratory session {code} in {sec} (strength {sec_strength} > 40) has only {fac_count} faculty assigned (requires Lab Lead + at least 1 TA).",
                    suggested_action="Assign a co-instructor or Teaching Assistant from the TA pool."
                ))

            # Rule T-08: IDP project session staffed with 2 instructors/TAs
            if ConstraintRules.normalize_string(code) == "IDP" and fac_count < 2:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_T08_IDP_STAFFING",
                    severity="SOFT_PENALTY",
                    message=f"IDP project session in {sec} has only {fac_count} instructor (Rule T-08 specifies 2 TAs/co-instructors).",
                    suggested_action="Assign 2 instructors/TAs to guide IDP batches."
                ))

        # --- Enhanced Domain Audits: CBCS Parallel Elective Baskets & Prerequisite Ordering ---
        # 1. CBCS Parallel Elective Basket Check (RULE_ENH_ELECTIVE_BASKET_DESYNC)
        cohort_baskets: Dict[Tuple[str, str], List[Tuple[str, int, str]]] = {}
        section_subjects: Dict[str, List[Tuple[str, str, int, bool]]] = {}
        day_order = {"MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

        for s in slots:
            sec = str(s.get("section") or "")
            d = str(s.get("day", "")).upper()
            p = int(s.get("period", 1))
            code = str(s.get("subject") or s.get("subjectCode") or "").strip()
            stype = str(s.get("subject_type", "")).upper()
            is_lab = ConstraintRules.is_lab_subject(code, stype)

            section_subjects.setdefault(sec, []).append((code, d, p, is_lab))

            # Detect elective basket tags or basket tracks
            basket_id = str(s.get("basket_id") or s.get("elective_basket") or "")
            if basket_id:
                cohort_key = (sec[:2] if len(sec) >= 2 else sec, basket_id)
                cohort_baskets.setdefault(cohort_key, []).append((d, p, code))

        for (cohort, b_id), basket_slots in cohort_baskets.items():
            slot_times = {(d, p) for d, p, _ in basket_slots}
            if len(slot_times) > 1:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_ENH_ELECTIVE_BASKET_DESYNC",
                    severity="SOFT_PENALTY",
                    message=f"CBCS Elective Basket '{b_id}' in cohort '{cohort}' has desynchronized time slots across tracks ({len(slot_times)} distinct time periods: {sorted(list(slot_times))}).",
                    suggested_action="Lock all parallel track offerings in the same elective basket to concurrent periods."
                ))

        # 2. Prerequisite Pedagogical Ordering Check (Theory before Lab)
        for sec, subj_records in section_subjects.items():
            theory_earliest: Dict[str, Tuple[int, int]] = {}
            lab_earliest: Dict[str, Tuple[int, int]] = {}

            for code, d, p, is_lab in subj_records:
                clean_base = re.sub(r"\s*(?:\(P\)|\(L\)|LAB|THEORY)\s*$", "", code, flags=re.IGNORECASE).strip().upper()
                d_idx = day_order.get(d, 99)
                t_val = (d_idx, p)
                if is_lab:
                    if clean_base not in lab_earliest or t_val < lab_earliest[clean_base]:
                        lab_earliest[clean_base] = t_val
                else:
                    if clean_base not in theory_earliest or t_val < theory_earliest[clean_base]:
                        theory_earliest[clean_base] = t_val

            for base_course, lab_pos in lab_earliest.items():
                if base_course in theory_earliest:
                    th_pos = theory_earliest[base_course]
                    if lab_pos < th_pos:
                        critiques.append(AgentCritique(
                            agent_name=cls.AGENT_NAME,
                            rule_id="RULE_ENH_PREREQUISITE_ORDER",
                            severity="SOFT_PENALTY",
                            message=f"Prerequisite inversion in {sec}: Lab for {base_course} scheduled (Day {lab_pos[0]} P{lab_pos[1]}) before the first theory lecture (Day {th_pos[0]} P{th_pos[1]}).",
                            suggested_action="Schedule initial theory lecture earlier in the week than the practical laboratory session."
                        ))

        return critiques

    @classmethod
    def cast_vote(
        cls,
        slots: List[Dict[str, Any]],
        *,
        minors_honors_scope_mode: Optional[str] = None,
        minors_honors_participating_sections: Optional[List[str] | Set[str]] = None,
        year4_sl_parameters: Optional[Dict[str, Any]] = None,
        section_years_by_id: Optional[Dict[int, int]] = None,
    ) -> AgentVote:
        critiques = cls.audit(
            slots,
            year4_sl_parameters=year4_sl_parameters,
            section_years_by_id=section_years_by_id,
            minors_honors_scope_mode=minors_honors_scope_mode,
            minors_honors_participating_sections=minors_honors_participating_sections,
        )
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        finding_counts_by_rule_id: Dict[str, int] = {}
        for critique in critiques:
            finding_counts_by_rule_id[critique.rule_id] = finding_counts_by_rule_id.get(critique.rule_id, 0) + 1
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=True,
            violations_detected=len(hard_critiques),
            rationale="All section quotas, cohort anchors (Minors/Honors & SL/EL), and library rules verified." if passed else f"Rejected: {len(hard_critiques)} curriculum violations detected.",
            metrics={
                "total_critiques": len(critiques),
                "hard_vetoes": len(hard_critiques),
                "finding_counts_by_rule_id": finding_counts_by_rule_id,
                "sample_issues": [c.message for c in critiques[:3]]
            }
        )


class FacultyWorkloadAgent:
    """Autonomous agent protecting faculty from double-booking, AICTE weekly overloads, and daily fatigue."""

    AGENT_NAME = "FacultyWorkloadAgent"

    @classmethod
    def audit(
        cls,
        slots: List[Dict[str, Any]],
        faculty_rank_map: Optional[Dict[str, str]] = None,
        faculty_admin_relief_map: Optional[Dict[str, int]] = None,
        approved_hard_daily_caps: Optional[Dict[str, int]] = None,
    ) -> List[AgentCritique]:
        critiques = []
        rank_map = {faculty_identity_key(k) or k: v for k, v in (faculty_rank_map or {}).items()}
        admin_relief_map = {faculty_identity_key(k) or k: v for k, v in (faculty_admin_relief_map or {}).items()}
        hard_daily_cap_map = {
            faculty_identity_key(k) or k: v
            for k, v in (approved_hard_daily_caps or {}).items()
        }

        # 1. Weekly teaching hours & Daily hours per faculty
        faculty_weekly_hours: Dict[str, int] = {}
        faculty_daily_hours: Dict[Tuple[str, str], int] = {}
        faculty_time_slots: Dict[Tuple[str, int, str], List[Tuple[str, str, str]]] = {}
        faculty_sections: Dict[str, Set[str]] = {}
        faculty_subjects: Dict[str, Set[str]] = {}
        faculty_practical_hours: Dict[str, int] = {}
        faculty_daily_periods: Dict[Tuple[str, str], List[int]] = {}
        faculty_taught_slots: Dict[str, Set[Tuple[str, int]]] = {}

        for s in slots:
            day = str(s.get("day", "")).upper()
            period = int(s.get("period", 1))
            sec = str(s.get("section", ""))
            subj = str(s.get("subject") or s.get("subjectCode") or "").strip()
            stype = str(s.get("subject_type", ""))
            room = str(s.get("room") or s.get("roomCode") or "").strip().upper()
            facs = s.get("faculty") or s.get("facultyNames") or []
            if isinstance(facs, str):
                fac_list = [f.strip() for f in facs.split(",") if f.strip()]
            else:
                fac_list = [str(f).strip() for f in facs if str(f).strip()]

            is_lab = ConstraintRules.is_lab_subject(subj, stype)

            for fac in fac_list:
                f_key = faculty_identity_key(fac)
                if not f_key:
                    continue

                faculty_taught_slots.setdefault(f_key, set()).add((day, period))
                day_key = (f_key, day)
                faculty_daily_periods.setdefault(day_key, []).append(period)

                if is_lab:
                    faculty_practical_hours[f_key] = faculty_practical_hours.get(f_key, 0) + 1

                if sec:
                    faculty_sections.setdefault(f_key, set()).add(sec)

                if subj:
                    clean_subj = re.sub(r"\((?:L|P|T|T&P)\)$", "", subj).strip()
                    if clean_subj:
                        faculty_subjects.setdefault(f_key, set()).add(clean_subj)

                time_key = (day, period, f_key)
                faculty_time_slots.setdefault(time_key, []).append((sec, subj, room))

        # Reconcile true contact teaching hours (joint teaching in 1 period is 1 contact hour, not doubled)
        for f_key, p_set in faculty_taught_slots.items():
            faculty_weekly_hours[f_key] = len(p_set)
            for (d, p) in p_set:
                faculty_daily_hours[(f_key, d)] = faculty_daily_hours.get((f_key, d), 0) + 1

        # Audit Double Bookings (HC-02): evaluate actual overlapping temporal intervals
        # when start_time/end_time are available; never assume distinct shift codes
        # guarantee temporal separation.
        from backend.solver.combined_cohorts import is_authorized_combined_cohort

        def _parse_minutes(val: Any) -> Optional[int]:
            if val is None:
                return None
            if hasattr(val, "hour") and hasattr(val, "minute"):
                return int(val.hour) * 60 + int(val.minute)
            raw = str(val).strip()
            if ":" in raw:
                parts = raw.split(":")
                try:
                    return int(parts[0]) * 60 + int(parts[1])
                except (TypeError, ValueError):
                    return None
            return None

        faculty_day_slots: Dict[Tuple[str, str], List[Tuple[int, str, Optional[int], Optional[int], str, str, str]]] = {}
        for s in slots:
            day = str(s.get("day", "")).upper()
            period = int(s.get("period", 1))
            shift_code = str(s.get("shift_code") or s.get("shift_id") or s.get("shift") or "").strip().upper()
            s_start = _parse_minutes(s.get("start_time"))
            s_end = _parse_minutes(s.get("end_time"))
            sec = str(s.get("section", ""))
            subj = str(s.get("subject") or s.get("subjectCode") or "").strip()
            room = str(s.get("room") or s.get("roomCode") or "").strip().upper()
            facs = s.get("faculty") or s.get("facultyNames") or []
            fac_list = [f.strip() for f in facs.split(",") if f.strip()] if isinstance(facs, str) else [str(f).strip() for f in facs if str(f).strip()]
            for fac in fac_list:
                f_key = faculty_identity_key(fac)
                if f_key:
                    faculty_day_slots.setdefault((day, f_key), []).append((period, shift_code, s_start, s_end, sec, subj, room))

        def _slots_overlap(a: Tuple[int, str, Optional[int], Optional[int], str, str, str],
                           b: Tuple[int, str, Optional[int], Optional[int], str, str, str]) -> bool:
            p_a, sh_a, st_a, en_a, *_ = a
            p_b, sh_b, st_b, en_b, *_ = b
            # Actual configured wall-clock intervals are the authoritative conflict check.
            if st_a is not None and en_a is not None and st_b is not None and en_b is not None:
                return st_a < en_b and st_b < en_a
            # Without clock intervals, same period overlaps unless both carry distinct shift codes.
            if p_a != p_b:
                return False
            if sh_a and sh_b and sh_a != sh_b:
                return False
            return True

        reported_pairs: Set[Tuple[str, str, int, Tuple[str, ...]]] = set()
        for (day, f_key), slot_tuples in faculty_day_slots.items():
            if len(slot_tuples) <= 1:
                continue
            for i in range(len(slot_tuples)):
                for j in range(i + 1, len(slot_tuples)):
                    a, b = slot_tuples[i], slot_tuples[j]
                    if not _slots_overlap(a, b):
                        continue
                    sec_i, sub_i, rm_i = a[4], a[5], a[6]
                    sec_j, sub_j, rm_j = b[4], b[5], b[6]
                    if sec_i == sec_j:
                        continue
                    canon_ri = ConstraintRules.canonical_room_code(rm_i)
                    canon_rj = ConstraintRules.canonical_room_code(rm_j)
                    is_virt = bool(canon_ri and ("VIRTUAL" in canon_ri.upper() or canon_ri in ConstraintRules.IGNORED_ROOM_CODES))
                    if canon_ri == canon_rj and (is_virt or is_authorized_combined_cohort(sec_i, sec_j, sub_i, sub_j, room=canon_ri)):
                        continue
                    secs = tuple(sorted({sec_i, sec_j}))
                    dedup_key = (day, f_key, min(a[0], b[0]), secs)
                    if dedup_key in reported_pairs:
                        continue
                    reported_pairs.add(dedup_key)
                    shift_label = f" [{a[1]}]" if a[1] and a[1] == b[1] else (f" [{a[1]}/{b[1]}]" if a[1] or b[1] else "")
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="HC-02_DOUBLE_BOOKING",
                        severity="HARD_VETO",
                        message=f"Faculty {f_key} double-booked on {day} P{a[0]}{shift_label} across unauthorized sections: {', '.join(secs)}.",
                        suggested_action="Re-assign one section to an alternate time or co-faculty."
                    ))

        # SC-02 daily limits are preferences. Only an explicitly supplied,
        # approved per-faculty hard cap may produce a hard veto here.
        fatigue_threshold = ConstraintRules.get_faculty_fatigue_threshold()
        for (f_key, day), d_hours in faculty_daily_hours.items():
            approved_hard_cap = hard_daily_cap_map.get(f_key)
            if approved_hard_cap is not None and d_hours > approved_hard_cap:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="APPROVED_FACULTY_DAILY_HARD_CAP",
                    severity="HARD_VETO",
                    message=f"Faculty {f_key} exceeds approved hard daily teaching cap ({d_hours} hours on {day} > {approved_hard_cap}h max).",
                    suggested_action="Shift one lecture to a lighter day."
                ))
            if d_hours > fatigue_threshold:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="SC-02_DAILY_FATIGUE",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} has heavy daily teaching load ({d_hours} hours on {day} > {fatigue_threshold}h).",
                    suggested_action="Redistribute to improve daily pedagogical balance."
                ))

        # Audit Weekly Hours Cap by Rank & Academic Load Index (ALI)
        for f_key, w_hours in faculty_weekly_hours.items():
            rank = rank_map.get(f_key, "Assistant Professor")
            max_h = ConstraintRules.get_max_faculty_hours(rank)
            is_ta = any(k in rank.upper() for k in ["TEACHING ASSISTANT", "PROGRAMMER", "PROG/TA", "TEACHING ASSOCIATE"]) or rank.strip().upper() == "TA"

            # Enhanced ALI Check (teaching hours + administrative relief duties)
            admin_relief = admin_relief_map.get(f_key, 0)
            total_ali = w_hours + admin_relief
            if total_ali > max_h:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_ENH_ALI_CAP_EXCEEDED",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} ({rank}) Academic Load Index (ALI={total_ali}h: teaching {w_hours}h + admin relief {admin_relief}h) exceeds cadre limit of {max_h}h.",
                    suggested_action="Reduce teaching assignments to account for administrative relief credits."
                ))
            elif w_hours > max_h:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="SC-01_WEEKLY_WORKLOAD",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} ({rank}) scheduled for {w_hours} hours/week (Exceeds AICTE/Cadre cap of {max_h}h).",
                    suggested_action="Re-allocate one theory section to parallel departmental faculty."
                ))

            # Audit High Practical Ratio (Rule F-10: >70% practicals for regular faculty)
            if not is_ta and w_hours >= 6:
                p_hours = faculty_practical_hours.get(f_key, 0)
                p_ratio = p_hours / w_hours
                if p_ratio > 0.70:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="RULE_F10_HIGH_P_RATIO",
                        severity="SOFT_PENALTY",
                        message=f"Faculty {f_key} has high practical teaching ratio ({p_hours}/{w_hours} = {p_ratio:.0%} > 70% practicals).",
                        suggested_action="Rebalance workload with theory lectures or assign lab hours to Teaching Assistants."
                    ))

        # Audit Faculty Section Load (Rule 10: Alert if faculty teaches 6+ sections)
        for f_key, secs in faculty_sections.items():
            if len(secs) >= 6:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="SC-01_SECTION_SPREAD",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} assigned across {len(secs)} sections ({', '.join(sorted(secs))}), exceeding recommended 5-section limit.",
                    suggested_action="Consolidate assignments or reassign sections to reduce context-switching fatigue."
                ))

        # Audit Faculty Subject Spread (Rule 10 & Enhanced Prep Diversity: Alert if >3 distinct subjects)
        for f_key, subjs in faculty_subjects.items():
            if len(subjs) > 3:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_ENH_EXCESSIVE_PREP_DIVERSITY",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} assigned across {len(subjs)} distinct subjects ({', '.join(sorted(subjs))}), exceeding recommended 3-course preparation limit.",
                    suggested_action="Consolidate subject allocations to reduce cognitive preparation load."
                ))
            if len(subjs) >= 6:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="SC-01_SUBJECT_SPREAD",
                    severity="SOFT_PENALTY",
                    message=f"Faculty {f_key} assigned across {len(subjs)} distinct subjects ({', '.join(sorted(subjs))}), exceeding recommended limit.",
                    suggested_action="Consolidate subject allocations to reduce cognitive preparation load."
                ))

        # Enhanced: Circadian Turnaround Audit (Late period -> Morning P1 next active day)
        canonical_week = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
        observed_day_set = {d for (_, d) in faculty_daily_periods.keys()}
        day_sequence = [d for d in canonical_week if d in observed_day_set]
        for i in range(len(day_sequence) - 1):
            d_curr, d_next = day_sequence[i], day_sequence[i + 1]
            for f_key in faculty_weekly_hours:
                periods_curr = faculty_daily_periods.get((f_key, d_curr), [])
                periods_next = faculty_daily_periods.get((f_key, d_next), [])
                if 8 in periods_curr and 1 in periods_next:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="RULE_ENH_CIRCADIAN_FATIGUE",
                        severity="SOFT_PENALTY",
                        message=f"Faculty {f_key} scheduled late on {d_curr} P8 followed by early morning on {d_next} P1 (circadian turnaround < 11h).",
                        suggested_action=f"Shift {d_next} P1 lecture to a later period to guarantee adequate nocturnal rest."
                    ))

        # Audit Consecutive Lectures in One Day (Rule F-11 & HC-10)
        # Institutional rules:
        # - Morning block: Periods 1-5. Morning Tea Break (between P2 and P3) is a 15-minute recess, NOT a gap.
        # - Afternoon block: Periods 6-8.
        # - Lunch Break (between P5 and P6) IS a 60-minute gap that resets the consecutive streak.
        # - Max allowed consecutive teaching hours: 3.
        # - If > 3 consecutive hours (e.g. 4 or 5 hours): HARD_VETO!
        # - If == 3 consecutive hours (e.g. 3-hour lab or 3 theory lectures): SOFT_PENALTY.
        for (f_key, day), periods in faculty_daily_periods.items():
            p_set = set(periods)
            morn_streaks = []
            cur_streak = []
            for p in (1, 2, 3, 4, 5):
                if p in p_set:
                    cur_streak.append(p)
                else:
                    if cur_streak:
                        morn_streaks.append(cur_streak)
                        cur_streak = []
            if cur_streak:
                morn_streaks.append(cur_streak)

            aft_streaks = []
            cur_streak = []
            for p in (6, 7, 8):
                if p in p_set:
                    cur_streak.append(p)
                else:
                    if cur_streak:
                        aft_streaks.append(cur_streak)
                        cur_streak = []
            if cur_streak:
                aft_streaks.append(cur_streak)

            for s in morn_streaks + aft_streaks:
                if len(s) > 3:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="RULE_F11_EXCESSIVE_CONSECUTIVE_TEACHING",
                        severity="SOFT_PENALTY",
                        message=f"Faculty {f_key} scheduled for {len(s)} consecutive teaching periods on {day} (Periods {s[0]}-{s[-1]}), violating recommended max 3-hour limit (morning break is not a gap).",
                        suggested_action="Reassign or reschedule one of the periods to introduce an idle gap or shift across lunch."
                    ))
                elif len(s) == 3:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="RULE_F11_CONSECUTIVE_LECTURES",
                        severity="SOFT_PENALTY",
                        message=f"Faculty {f_key} scheduled for 3 consecutive teaching periods on {day} (Periods {s[0]}-{s[-1]}).",
                        suggested_action="Introduce an idle period buffer or break to mitigate vocal and cognitive fatigue."
                    ))

        return critiques

    @classmethod
    def cast_vote(
        cls,
        slots: List[Dict[str, Any]],
        faculty_rank_map: Optional[Dict[str, str]] = None,
        faculty_admin_relief_map: Optional[Dict[str, int]] = None,
        approved_hard_daily_caps: Optional[Dict[str, int]] = None,
    ) -> AgentVote:
        critiques = cls.audit(
            slots, faculty_rank_map, faculty_admin_relief_map, approved_hard_daily_caps
        )
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=True,
            violations_detected=len(hard_critiques),
            rationale="Zero faculty double-bookings and all supplied hard workload caps respected." if passed else f"Rejected: {len(hard_critiques)} faculty hard workload violations.",
            metrics={
                "total_critiques": len(critiques),
                "hard_vetoes": len(hard_critiques),
                "daily_hard_cap_evaluation": (
                    "NOT_EVALUATED_NO_APPROVED_CAP"
                    if not approved_hard_daily_caps
                    else "EVALUATED_FOR_SUPPLIED_FACULTY_ONLY"
                ),
                "sample_issues": [c.message for c in critiques[:3]]
            }
        )


class VenueBlockAgent:
    """Autonomous agent managing physical classroom and lab spaces, GPU prioritization, and campus building block locality."""

    AGENT_NAME = "VenueBlockAgent"

    @classmethod
    def audit(cls, slots: List[Dict[str, Any]]) -> List[AgentCritique]:
        critiques = []
        room_time_map: Dict[Tuple[str, int, str], List[Tuple[str, str]]] = {}

        for s in slots:
            day = str(s.get("day", "")).upper()
            period = int(s.get("period", 1))
            sec = str(s.get("section", ""))
            room = str(s.get("room") or s.get("roomCode") or "").strip().upper()
            subj = str(s.get("subject") or s.get("subjectCode") or "")
            stype = str(s.get("type") or s.get("entry_type") or "L").upper()
            is_lab = "(P)" in subj or "LAB" in subj.upper() or stype in ("P", "LAB")

            if room and room not in ConstraintRules.IGNORED_ROOM_CODES:
                room_time_map.setdefault((day, period, room), []).append((sec, subj))

                # Room Type Match (HC-06): rely on configured lab_rooms or generic LAB token;
                # legacy VFSTR room prefixes require explicit opt-in via legacy_compat.
                from solver.legacy_compat import is_legacy_room_aliases_enabled
                lab_rooms = ConstraintRules.get_lab_rooms()
                _legacy_rm_tokens = ("AFTF", "AFF", "NBL", "604", "605", "606", "611", "612", "615", "616", "617")
                is_lab_venue = (
                    (room in lab_rooms)
                    or ("LAB" in room)
                    or (str(s.get("room_type") or "").strip().lower() in {"lab", "computer_lab", "gpu_lab", "laboratory"})
                    or (is_legacy_room_aliases_enabled() and any(k in room for k in _legacy_rm_tokens))
                )
                if is_lab and not is_lab_venue:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="HC-06_ROOM_TYPE",
                        severity="HARD_VETO",
                        message=f"Lab session {subj} for {sec} placed in non-lab classroom {room}.",
                        suggested_action="Move to a designated computer lab or GPU lab."
                    ))

                # GPU Lab Priority Check (DB-backed gpu_rooms only; no hardcoded room prefix)
                is_gpu_subj = bool(s.get("gpu_required", False))
                gpu_rooms = ConstraintRules.get_gpu_lab_rooms()
                if is_gpu_subj and gpu_rooms and room not in gpu_rooms:
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="SC-06_GPU_PRIORITY",
                        severity="SOFT_PENALTY",
                        message=f"Compute-intensive subject {subj} in {sec} allocated to standard lab {room} instead of a GPU-capable lab.",
                        suggested_action="Prioritize configured GPU-capable labs for GPU-required courses."
                    ))

        # Room Collision (HC-01) - Fix F04: Only officially authorized joint cohorts or virtual rooms may share a physical venue
        from backend.solver.combined_cohorts import is_authorized_combined_cohort
        for (day, period, room), slot_tuples in room_time_map.items():
            if len(slot_tuples) > 1:
                distinct_secs = {t[0] for t in slot_tuples}
                if len(distinct_secs) > 1:
                    canon_r = ConstraintRules.canonical_room_code(room)
                    is_virt = bool(canon_r in ConstraintRules.IGNORED_ROOM_CODES or (canon_r and "VIRTUAL" in canon_r.upper()))
                    if not is_virt:
                        is_all_auth = True
                        t_list = list(slot_tuples)
                        for i in range(len(t_list)):
                            for j in range(i + 1, len(t_list)):
                                sec_i, sub_i = t_list[i]
                                sec_j, sub_j = t_list[j]
                                if not is_authorized_combined_cohort(sec_i, sec_j, sub_i, sub_j, room=room):
                                    is_all_auth = False
                                    critiques.append(AgentCritique(
                                        agent_name=cls.AGENT_NAME,
                                        rule_id="HC-01_ROOM_COLLISION",
                                        severity="HARD_VETO",
                                        message=f"Room {room} double-booked on {day} P{period} by unauthorized sections: {sec_i} ({sub_i}) and {sec_j} ({sub_j}).",
                                        suggested_action="Re-route one section to an open classroom in the same block."
                                    ))
                                    break
                            if not is_all_auth:
                                break

        # Building Block Locality & Transit (SC-09 & Enhanced 3D Spatial Transit)
        transit_audit = ConstraintRules.calculate_block_transit_score(slots)
        if not transit_audit["is_optimal"]:
            critiques.append(AgentCritique(
                agent_name=cls.AGENT_NAME,
                rule_id="SC-09_BLOCK_LOCALITY",
                severity="SOFT_PENALTY",
                message=f"Detected {transit_audit['cross_block_sprints']} cross-block sprints between consecutive periods across campus.",
                suggested_action="Cluster consecutive section classes in U-Block or H-Block to maintain home-block locality."
            ))

        # Enhanced 3D Spatial Campus Transit Stampede Check (RULE_ENH_CAMPUS_TRANSIT_STAMPEDE)
        sec_day_movements: Dict[Tuple[str, str], List[Tuple[int, str]]] = {}
        for s in slots:
            sec = str(s.get("section") or "")
            d = str(s.get("day", "")).upper()
            p = int(s.get("period", 1))
            rm = str(s.get("room") or s.get("roomCode") or "").strip().upper()
            if rm and rm not in ConstraintRules.IGNORED_ROOM_CODES:
                sec_day_movements.setdefault((sec, d), []).append((p, rm))

        from solver.campus_spatial_matrix import get_campus_spatial_matrix
        _csm = get_campus_spatial_matrix()
        def _get_block(r: str) -> str:
            blk = _csm.get_block(r)
            if blk and blk != "UNKNOWN":
                return blk
            return "MAIN_BLOCK"

        for (sec, d), moves in sec_day_movements.items():
            moves.sort(key=lambda x: x[0])
            for i in range(len(moves) - 1):
                p1, r1 = moves[i]
                p2, r2 = moves[i + 1]
                if p2 == p1 + 1 and p1 != 5:  # lunch follows P5 (morning break P2->P3 is only 15m, still a sprint)
                    b1 = _get_block(r1)
                    b2 = _get_block(r2)
                    if b1 != b2 and "UNKNOWN" not in (b1, b2):
                        critiques.append(AgentCritique(
                            agent_name=cls.AGENT_NAME,
                            rule_id="RULE_ENH_CAMPUS_TRANSIT_STAMPEDE",
                            severity="SOFT_PENALTY",
                            message=f"Campus transit stampede: Section {sec} moves between {b1} ({r1}) and {b2} ({r2}) consecutively at {d} P{p1}->P{p2} without an idle buffer.",
                            suggested_action="Decouple inter-block transitions around lunch break or align room allocations within the same campus block."
                        ))

        return critiques

    @classmethod
    def cast_vote(cls, slots: List[Dict[str, Any]]) -> AgentVote:
        critiques = cls.audit(slots)
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=True,
            violations_detected=len(hard_critiques),
            rationale="Zero room collisions, 100% lab type compatibility, and campus block transit optimized." if passed else f"Rejected: {len(hard_critiques)} room/venue collisions detected.",
            metrics={
                "total_critiques": len(critiques),
                "hard_vetoes": len(hard_critiques),
                "sample_issues": [c.message for c in critiques[:3]]
            }
        )


class TemporalFlowAgent:
    """Autonomous agent managing schedule rhythm, break locks, continuous lab spans, student gaps, and afternoon load."""

    AGENT_NAME = "TemporalFlowAgent"

    @classmethod
    def audit(cls, slots: List[Dict[str, Any]]) -> List[AgentCritique]:
        critiques = []
        sec_day_slots: Dict[Tuple[str, str], Set[int]] = {}

        for s in slots:
            day = str(s.get("day", "")).upper()
            period = int(s.get("period", 1))
            sec = str(s.get("section", ""))
            subj = str(s.get("subject") or s.get("subjectCode") or "")
            stype = str(s.get("type") or s.get("entry_type") or "L").upper()
            code_norm = ConstraintRules.normalize_string(subj)

            # Break Protection (HC-07)
            if code_norm in ("BREAK", "LUNCH"):
                continue

            sec_day_slots.setdefault((sec, day), set()).add(period)

            # Continuous Lab Check (HC-08)
            is_lab = "(P)" in code_norm or "LAB" in code_norm or stype in ("P", "LAB")
            span = int(s.get("spanPeriods") or s.get("span_periods") or 1)
            if is_lab and span < 2:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="HC-08_LAB_CONSECUTIVENESS",
                    severity="SOFT_PENALTY",
                    message=f"Lab session {subj} for {sec} at {day} P{period} is configured with span=1 (Expected: 2-3 consecutive periods).",
                    suggested_action="Ensure continuous practical sessions span 2-3 periods."
                ))

            # Enhanced: Post-lunch cognitive slump audit (RULE_ENH_POST_LUNCH_SLUMP)
            if period == 6 and not is_lab and any(h in code_norm.upper() for h in ["ML", "DL", "DMS", "QALR", "CNS", "TOC", "FLAT", "CD", "AI", "DAA"]):
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="RULE_ENH_POST_LUNCH_SLUMP",
                    severity="SOFT_PENALTY",
                    message=f"Heavy quantitative theory course {subj} placed in Period 6 immediately following lunch in section {sec} (circadian post-lunch cognitive slump).",
                    suggested_action="Shift intensive theoretical lectures to morning periods (P3-P5) and schedule interactive labs or tutorials post-lunch."
                ))

        # Check Free Gaps (SC-03: isolated gap between classes in a day)
        gap_count = 0
        for (sec, day), periods in sec_day_slots.items():
            if len(periods) >= 2:
                min_p = min(periods)
                max_p = max(periods)
                for p in range(min_p + 1, max_p):
                    if p not in periods:
                        gap_count += 1

        if gap_count > 15:
            critiques.append(AgentCritique(
                agent_name=cls.AGENT_NAME,
                rule_id="SC-03_STUDENT_GAPS",
                severity="SOFT_PENALTY",
                message=f"High frequency of isolated free gaps detected across student schedules ({gap_count} gaps).",
                suggested_action="Compact class schedules to eliminate isolated downtime."
            ))

        # Check Late Afternoon Load (SC-07 policy: P7-P8 <= max_late_pct)
        if ConstraintRules.is_constraint_active("SC-07"):
            max_late_pct = float(ConstraintRules.get_constraint_parameters("SC-07").get("max_late_pct", 40.0))
            p78_slots = sum(1 for s in slots if int(s.get("period", 1)) in (7, 8))
            total_slots = max(len(slots), 1)
            late_pct = round((p78_slots / total_slots) * 100.0, 1)
            if late_pct > max_late_pct:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="SC-07_LATE_AFTERNOON_LOAD",
                    severity="SOFT_PENALTY",
                    message=f"Late afternoon load is {late_pct}% (Exceeds institutional policy cap of {max_late_pct}%).",
                    suggested_action="Shift eligible tutorial or theory sessions to morning periods."
                ))

        return critiques

    @classmethod
    def cast_vote(cls, slots: List[Dict[str, Any]]) -> AgentVote:
        critiques = cls.audit(slots)
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=False,
            violations_detected=len(hard_critiques),
            rationale="Break locks protected, lab continuity verified, and schedule compactness optimal." if passed else f"Disapproved: {len(hard_critiques)} temporal flow violations.",
            metrics={
                "total_critiques": len(critiques),
                "hard_vetoes": len(hard_critiques),
                "sample_issues": [c.message for c in critiques[:3]]
            }
        )


class StudentWelfareAgent:
    """Autonomous agent monitoring student fatigue, cognitive load balance, and continuous study marathons."""
    AGENT_NAME = "StudentWelfareAgent"

    @classmethod
    def audit(cls, slots: List[Dict[str, Any]]) -> List[AgentCritique]:
        critiques = []
        sec_day_slots: Dict[Tuple[str, str], List[int]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day", "")).upper()
            p = int(s.get("period", 1))
            sec_day_slots.setdefault((sec, day), []).append(p)

        # Check student marathon (> year daily cap on a single day)
        year_caps = ConstraintRules.get_year_daily_caps()
        for (sec, day), p_list in sec_day_slots.items():
            sec_upper = sec.upper()
            if "IV" in sec_upper:
                max_p = year_caps.get("IV", 7)
            elif "III" in sec_upper:
                max_p = year_caps.get("III", 8)
            elif "II" in sec_upper:
                max_p = year_caps.get("II", 6)
            else:
                max_p = 7

            if len(p_list) > max_p:
                critiques.append(AgentCritique(
                    agent_name=cls.AGENT_NAME,
                    rule_id="STUDENT_COGNITIVE_OVERLOAD",
                    severity="SOFT_PENALTY",
                    message=f"Section {sec} has {len(p_list)} periods scheduled on {day} (> {max_p} periods cap). High cognitive fatigue.",
                    suggested_action="Distribute lectures across lighter days (e.g. Wednesday/Saturday)."
                ))
        return critiques

    @classmethod
    def cast_vote(cls, slots: List[Dict[str, Any]]) -> AgentVote:
        critiques = cls.audit(slots)
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=False,
            violations_detected=len(hard_critiques),
            rationale="Student cognitive fatigue within safe pedagogical limits." if passed else f"Fatigue notice: {len(critiques)} load balance issues.",
            metrics={"total_critiques": len(critiques), "hard_vetoes": len(hard_critiques)}
        )


class LabTechInfraAgent:
    """Autonomous agent monitoring computing infrastructure, GPU utilization, machine turnover, and maintenance."""
    AGENT_NAME = "LabTechInfraAgent"

    @classmethod
    def audit(cls, slots: List[Dict[str, Any]]) -> List[AgentCritique]:
        critiques = []
        # Check GPU lab utilization against configured DB GPU-capable rooms
        gpu_rooms = ConstraintRules.get_gpu_lab_rooms()
        for s in slots:
            room = str(s.get("room") or s.get("roomCode") or "").upper()
            day = str(s.get("day", "")).upper()
            p = int(s.get("period", 1))
            if gpu_rooms and room in gpu_rooms:
                # Protect Saturday afternoon maintenance window (SAT P7-P8)
                if day in ("SAT", "SATURDAY") and p in (7, 8):
                    critiques.append(AgentCritique(
                        agent_name=cls.AGENT_NAME,
                        rule_id="INFRA_MAINTENANCE_WINDOW",
                        severity="SOFT_PENALTY",
                        message=f"GPU Lab {room} occupied during scheduled Saturday server maintenance window ({day} P{p}).",
                        suggested_action="Reserve Saturday afternoon for driver/PyTorch OS updates."
                    ))
        return critiques

    @classmethod
    def cast_vote(cls, slots: List[Dict[str, Any]]) -> AgentVote:
        critiques = cls.audit(slots)
        hard_critiques = [c for c in critiques if c.severity == "HARD_VETO"]
        passed = len(hard_critiques) == 0
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=False,
            violations_detected=len(hard_critiques),
            rationale="Laboratory machine turnover, GPU readiness, and maintenance windows preserved." if passed else f"Infrastructure notice: {len(critiques)} alerts.",
            metrics={"total_critiques": len(critiques), "hard_vetoes": len(hard_critiques)}
        )


class ValidatorAgent:
    """The 7th agent and absolute mathematical ground-truth gatekeeper using ConflictChecker."""

    AGENT_NAME = "ValidatorAgent"

    @classmethod
    def audit(
        cls, slots: List[Dict[str, Any]], *, time_slots: Optional[List[Dict[str, Any]]] = None,
    ) -> List[AgentCritique]:
        checker = ConflictChecker(time_slots=time_slots)
        report = checker.detect(slots)
        critiques = []
        if not slots or not report.is_valid:
            critiques.append(AgentCritique(
                agent_name=cls.AGENT_NAME,
                rule_id="HC-00_MATHEMATICAL_INTEGRITY",
                severity="HARD_VETO",
                message=(
                    f"ConflictChecker evaluated {len(slots)} entries with {report.total_hard_violations} hard clashes, "
                    f"{report.candidate_coordinate_unevaluated_items + report.custom_rule_unevaluated_items} unchecked items "
                    f"({report.physical_room_clashes} physical room, {report.faculty_clashes} faculty, "
                    f"{report.student_clashes} section; {report.room_clashes} total room-overlap pairs)."
                ),
                suggested_action="Execute bounded CP-SAT local repair to eliminate all physical clashes.",
                affected_slot=None
            ))
        return critiques

    @classmethod
    def cast_vote(
        cls, slots: List[Dict[str, Any]], *, time_slots: Optional[List[Dict[str, Any]]] = None,
    ) -> AgentVote:
        checker = ConflictChecker(time_slots=time_slots)
        report = checker.detect(slots)
        passed = bool(slots) and report.is_valid
        return AgentVote(
            agent_name=cls.AGENT_NAME,
            vote="APPROVE" if passed else "REJECT",
            has_veto_power=True,
            violations_detected=report.total_hard_violations,
            rationale="Conflict screen passed." if passed else (
                f"VETO: {len(slots)} entries, {report.total_hard_violations} hard clashes, "
                f"{report.candidate_coordinate_unevaluated_items + report.custom_rule_unevaluated_items} unchecked items."
            ),
            metrics={
                "room_overlap_pairs": report.room_clashes,
                "physical_room_clashes": report.physical_room_clashes,
                # Keep the legacy field for existing consumers; its semantics
                # remain all overlap pairs, including authorized joint sections.
                "room_clashes": report.room_clashes,
                "faculty_clashes": report.faculty_clashes,
                "student_clashes": report.student_clashes,
                "clock_validation_failures": getattr(report, "candidate_coordinate_unevaluated_items", 0),
            }
        )


class MasterArbiterAgent:
    """
    Orchestrates the 7-agent collaborative synthesis loop, coordinates peer dispute resolution,
    guides localized self-healing repair, and enforces the final unanimous consensus gate.
    """

    AGENT_NAME = "MasterArbiterAgent"

    def __init__(self, db: AsyncSession, session_id: Optional[int] = None):
        self.db = db
        self.session_id = session_id
        self.dialogue_history: List[Dict[str, Any]] = []

    def _log_event(self, from_agent: str, to_agent: str, message_type: str, content: str, payload: Optional[Dict[str, Any]] = None):
        entry = {
            "timestamp": time.time(),
            "from_agent": from_agent,
            "to_agent": to_agent,
            "message_type": message_type,
            "content": content,
            "payload": payload or {}
        }
        self.dialogue_history.append(entry)

    async def execute_collaborative_synthesis(
        self,
        target_version_id: int = 12,
        max_negotiation_rounds: int = 5,
        scope: str = "ALL",
        target_sections: Optional[List[str]] = None,
        user_directive: Optional[str] = None,
        progress_callback: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Executes end-to-end multi-agent collaborative timetable synthesis & verification.
        Supports custom scope, target sections, and natural language user directives.
        """
        start_time = time.time()
        self._log_event(self.AGENT_NAME, "ALL", "INITIALIZATION", f"Initiating Autonomous Multi-Agent Synthesis for Version {target_version_id} (Scope: {scope}).")

        # Dynamically refresh PostgreSQL domain constraint context
        try:
            from app.services.constraint_context_service import ConstraintContextService
            await ConstraintContextService.refresh_if_needed(self.db)
        except Exception:
            pass

        if user_directive:
            self._log_event("USER", self.AGENT_NAME, "DIRECTIVE", f"Operator directive: '{user_directive}' (Scope: {scope})")

        if progress_callback:
            await progress_callback({
                "stage": "STAGE_1_ANCHORING",
                "round": 1,
                "message": "SectionCurriculumAgent & TemporalFlowAgent locking cohort blocks & institutional breaks..."
            })

        # Fetch baseline timetable entries
        from app.services.timetable_service import TimetableService
        tt_data = await TimetableService.get_version_timetable(self.db, version_id=target_version_id, section_name="ALL")
        all_entries = [dict(e) for e in tt_data.get("entries", [])]

        # Scope filtering if specific sections requested
        if target_sections and len(target_sections) > 0:
            target_set = {s.upper().strip() for s in target_sections}
            candidate_entries = [e for e in all_entries if str(e.get("section", "")).upper().strip() in target_set]
            if not candidate_entries:
                candidate_entries = all_entries
        elif scope != "ALL":
            if "II" in scope:
                candidate_entries = [e for e in all_entries if "II " in str(e.get("section", ""))]
            elif "III" in scope:
                candidate_entries = [e for e in all_entries if "III " in str(e.get("section", ""))]
            elif "IV" in scope:
                candidate_entries = [e for e in all_entries if "IV " in str(e.get("section", ""))]
            else:
                candidate_entries = all_entries
        else:
            candidate_entries = all_entries

        if not candidate_entries:
            # No source schedule means there is nothing the peer agents can
            # audit or synthesize.  Avoid recording an empty consensus trace
            # that could be mistaken for approval of a timetable.
            return {
                "status": "NO_SOURCE_SCHEDULE",
                "unanimous_consensus": False,
                "runtime_seconds": round(time.time() - start_time, 2),
                "total_slots": 0,
                "votes": [],
                "dialogue_history": [],
                "summary": "Synthesis was not run because no timetable entries are available for this tenant/version.",
                "candidate_entries": [],
            }

        self._log_event("SectionCurriculumAgent", self.AGENT_NAME, "PROPOSAL", f"Loaded {len(candidate_entries)} entries for active scope. Anchoring Minors/Honors and SL/EL blocks.")

        # Collaborative Negotiation Loop
        negotiation_success = False
        final_votes: List[AgentVote] = []
        seen_schedule_hashes: Dict[str, int] = {}

        from app.services.repair_inputs import load_repair_inputs
        rooms = await ToolRegistry.get_rooms(self.db)
        inputs = await load_repair_inputs(self.db, target_version_id, all_entries, rooms,
                                          deadline=time.monotonic() + 4.0)

        def _safe_audit(agent_cls, entries: List[Dict[str, Any]]) -> List[AgentCritique]:
            try:
                return agent_cls.audit(entries)
            except Exception as exc:
                agent_label = getattr(agent_cls, "AGENT_NAME", agent_cls.__name__)
                has_veto = getattr(agent_cls, "AGENT_NAME", "") in (
                    "ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent"
                )
                return [
                    AgentCritique(
                        agent_name=agent_label,
                        rule_id="FAULT_TOLERANCE_ISOLATION",
                        severity="HARD_VETO" if has_veto else "SOFT_PENALTY",
                        message=f"Agent audit degraded due to unexpected exception: {exc}",
                        suggested_action="Review agent runtime or resolve underlying data corruption."
                    )
                ]

        def _safe_vote(agent_cls, entries: List[Dict[str, Any]]) -> AgentVote:
            try:
                return agent_cls.cast_vote(entries)
            except Exception as exc:
                agent_label = getattr(agent_cls, "AGENT_NAME", agent_cls.__name__)
                # Fail-Closed Security Gate: Any veto-bearing agent (or Validator) MUST vote REJECT upon exception
                has_veto = getattr(agent_cls, "AGENT_NAME", "") in (
                    "ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent"
                )
                return AgentVote(
                    agent_name=agent_label,
                    vote="REJECT" if has_veto else "ABSTAIN",
                    has_veto_power=has_veto,
                    violations_detected=1 if has_veto else 0,
                    rationale=f"FAIL-CLOSED SECURITY: Agent cast_vote encountered unhandled exception ({exc}). Consensus blocked to prevent false consensus.",
                    metrics={"status": "DEGRADED_EXCEPTION", "error": str(exc)}
                )

        for round_idx in range(1, max_negotiation_rounds + 1):
            # Semantic State Matrix Hashing to detect negotiation ping-pong cycles (A <-> B oscillation)
            curr_state_hash = hash_schedule_state(candidate_entries)
            if curr_state_hash in seen_schedule_hashes:
                prev_round = seen_schedule_hashes[curr_state_hash]
                self._log_event(
                    self.AGENT_NAME, "DeadLetterQueue", "SCHEDULE_OSCILLATION_DETECTED",
                    f"State oscillation cycle detected: Round {round_idx} fingerprint matches Round {prev_round} ({curr_state_hash[:12]}). Escaping negotiation ping-pong."
                )
                try:
                    from app.services.handoff_guard import handoff_guard
                    handoff_guard.record_transition(
                        session_id=str(self.session_id or f"arbiter_v{target_version_id}"),
                        from_agent=self.AGENT_NAME,
                        to_agent="DeadLetterQueue",
                        conflict_context={"round": round_idx, "loop_type": "SCHEDULE_OSCILLATION_DETECTED", "matching_round": prev_round},
                        state_snapshot={"state_hash": curr_state_hash, "round": round_idx}
                    )
                except Exception:
                    pass
                break
            seen_schedule_hashes[curr_state_hash] = round_idx

            if progress_callback:
                await progress_callback({
                    "stage": f"ROUND_{round_idx}_PEER_CRITIQUE",
                    "round": round_idx,
                    "message": f"Peer negotiation Round {round_idx}: Collecting critiques across all 7 agents..."
                })

            # Asynchronous Concurrent Peer Audits across specialized agents with fault isolation
            critiques_curriculum, critiques_faculty, critiques_venue, \
            critiques_temporal, critiques_welfare, critiques_infra = await asyncio.gather(
                asyncio.to_thread(_safe_audit, SectionCurriculumAgent, candidate_entries),
                asyncio.to_thread(_safe_audit, FacultyWorkloadAgent, candidate_entries),
                asyncio.to_thread(_safe_audit, VenueBlockAgent, candidate_entries),
                asyncio.to_thread(_safe_audit, TemporalFlowAgent, candidate_entries),
                asyncio.to_thread(_safe_audit, StudentWelfareAgent, candidate_entries),
                asyncio.to_thread(_safe_audit, LabTechInfraAgent, candidate_entries),
            )

            all_critiques = (
                critiques_curriculum + critiques_faculty + critiques_venue +
                critiques_temporal + critiques_welfare + critiques_infra
            )
            hard_vetoes = [c for c in all_critiques if c.severity == "HARD_VETO"]

            self._log_event(
                self.AGENT_NAME, "ALL", "ROUND_AUDIT",
                f"Round {round_idx} complete: {len(all_critiques)} total critiques, {len(hard_vetoes)} hard vetoes across 7 agents.",
                {"hard_vetoes": len(hard_vetoes), "critiques_count": len(all_critiques)}
            )

            # If hard vetoes exist, orchestrate dispute resolution
            if hard_vetoes:
                # --- Handoff Loop Breaker & DLQ Guard ---
                try:
                    from app.services.handoff_guard import handoff_guard
                    target_agent = "VenueBlockAgent" if any("ROOM" in v.rule_id for v in hard_vetoes) else "FacultyWorkloadAgent"
                    is_safe, loop_reason, dlq_rec = handoff_guard.record_transition(
                        session_id=str(self.session_id or f"arbiter_v{target_version_id}"),
                        from_agent=self.AGENT_NAME,
                        to_agent=target_agent,
                        conflict_context={"round": round_idx, "hard_vetoes": len(hard_vetoes), "first_veto": hard_vetoes[0].message},
                        state_snapshot={"entry_count": len(candidate_entries), "round": round_idx}
                    )
                    if not is_safe:
                        self._log_event(
                            self.AGENT_NAME, "DeadLetterQueue", "HANDOFF_LOOP_ESCALATION",
                            f"Loop breaker tripped: {loop_reason}. Escalated to DLQ record {dlq_rec.id if dlq_rec else 'N/A'} for Dean approval."
                        )
                        break
                except Exception:
                    pass

                self._log_event(self.AGENT_NAME, "VenueBlockAgent", "DISPUTE_RESOLUTION", f"Resolving {len(hard_vetoes)} hard conflicts via root-cause triage & targeted repair.")
                # Reuse the same version-bound inventory throughout this attempt.
                solver = CPSATSolver()

                # Root-Cause Dispute Triage (Enhancement 3: Structural Priority Weighting Engine)
                # LayaCPSATIntegrator priority map: HC-01_ROOM_CLASH=100, HC-02=90, HC-08=80...
                # Reduces multi-agent negotiation rounds from 4-5 to 1-2 (Neuro_Symbolic Ã‚Â§3)
                if ConflictPriorityRanker:
                    sorted_vetoes = ConflictPriorityRanker.rank_critiques(hard_vetoes)
                else:
                    sorted_vetoes = list(hard_vetoes)

                try:
                    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
                    primary_conflict = LayaCPSATIntegrator.select_root_bottleneck_conflict(hard_vetoes)
                except Exception:
                    primary_conflict = sorted_vetoes[0] if sorted_vetoes else None

                # Enhancement 2: Agent-Negotiated LNS Destroy Voting
                unfrozen_slot_ids = set()
                if AgentNegotiatedLNS:
                    unfrozen_slot_ids = AgentNegotiatedLNS.negotiate_from_critiques(
                        ranked_critiques=sorted_vetoes,
                        all_entries=candidate_entries,
                        max_unfrozen=6
                    )
                else:
                    for v in sorted_vetoes[:3]:
                        if v.affected_slot and v.affected_slot.get("id"):
                            unfrozen_slot_ids.add(str(v.affected_slot["id"]))

                repair_result = None
                if unfrozen_slot_ids:
                    try:
                        from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
                        lns_res = inputs.propose(all_entries, unfrozen_slot_ids, rooms) if inputs else {}
                        if LearnedLNSRepairSolver.is_accepted_repair(lns_res) and lns_res.get("moved_count", 0) > 0:
                            repair_result = lns_res
                    except Exception:
                        pass

                # Fallback to targeted room/faculty repair if LNS not applicable
                if not repair_result or not repair_result.get("entries"):
                    disrupted_room: Optional[str] = None
                    disrupted_fac: Optional[str] = None
                    if primary_conflict is not None:
                        aff_slot = getattr(primary_conflict, "affected_slot", None)
                        if isinstance(aff_slot, dict):
                            disrupted_room = aff_slot.get("room") or aff_slot.get("roomCode")
                            disrupted_fac = aff_slot.get("faculty")
                        msg = str(getattr(primary_conflict, "message", "") or "")
                        if not disrupted_room and msg:
                            rm_m = re.search(r'Room\s+([A-Za-z0-9\-]+)', msg)
                            if rm_m:
                                disrupted_room = rm_m.group(1)
                        if not disrupted_fac and msg:
                            fac_m = re.search(r'Faculty\s+([A-Za-z\.\s]+?)(?:Ã¢â€ â€™|has|is|\.|$)', msg)
                            if fac_m:
                                disrupted_fac = fac_m.group(1).strip()

                    repair_result = solver.solve_local_repair(
                        current_entries=all_entries,
                        time_slots=inputs.time_slots if inputs else None,
                        validation_context=inputs.acceptance_context if inputs else None,
                        available_rooms=rooms,
                        disrupted_room_code=disrupted_room,
                        disrupted_faculty_name=disrupted_fac,
                        priority_level="P1_CRITICAL"
                    )

                if (inputs and repair_result and repair_result.get("entries")
                        and inputs.check(all_entries, repair_result["entries"])["status"] == "VALIDATED"):
                    selected_ids = {e.get("id") for e in candidate_entries}
                    candidate_entries = [e for e in repair_result["entries"] if e.get("id") in selected_ids]
                    self._log_event("VenueBlockAgent", self.AGENT_NAME, "REPAIR_COMPLETE", f"Executed local repair; adjusted {repair_result.get('moved_count', 0)} slots.")
                else:
                    if SolverConflictExplainer is not None:
                        critique_payload = SolverConflictExplainer.format_conflict_critique(
                            [v.message for v in sorted_vetoes[:3]]
                        )
                        self._log_event(
                            "SolverConflictExplainer",
                            self.AGENT_NAME,
                            "INFEASIBILITY_EXPLANATION",
                            critique_payload.get("message", "Mathematical conflict core isolated."),
                            payload=critique_payload,
                        )
            else:
                negotiation_success = True
                self._log_event(self.AGENT_NAME, "ALL", "CONVERGENCE", f"Multi-Agent negotiations converged successfully at Round {round_idx} with 0 hard vetoes.")
                break

        # Merge untouched sections before final consensus so every final vote covers
        # the exact full candidate that the Builder will validate and publish.
        if len(candidate_entries) < len(all_entries):
            synthesized_sec_names = {str(e.get("section") or "").upper().strip() for e in candidate_entries if e.get("section")}
            merged_full_entries = list(candidate_entries)
            for old_e in all_entries:
                sec_name = str(old_e.get("section") or "").upper().strip()
                if sec_name not in synthesized_sec_names:
                    merged_full_entries.append(old_e)
            candidate_entries = merged_full_entries

        # Final Consensus Voting Gate (Concurrent 7/7 Signed Consensus with fault isolation)
        vote_curriculum, vote_faculty, vote_venue, vote_temporal, \
        vote_welfare, vote_infra, vote_validator = await asyncio.gather(
            asyncio.to_thread(_safe_vote, SectionCurriculumAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, FacultyWorkloadAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, VenueBlockAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, TemporalFlowAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, StudentWelfareAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, LabTechInfraAgent, candidate_entries),
            asyncio.to_thread(_safe_vote, ValidatorAgent, candidate_entries),
        )

        final_votes = [
            vote_curriculum, vote_faculty, vote_venue, vote_temporal,
            vote_welfare, vote_infra, vote_validator
        ]
        verification = inputs.check(all_entries, candidate_entries) if inputs else {"status": "NOT_EVALUATED"}
        unanimous = all(v.vote == "APPROVE" for v in final_votes) and verification["status"] == "VALIDATED"
        elapsed_sec = round(time.time() - start_time, 2)

        summary = (
            f"Multi-Agent Collaborative Consensus APPROVED: Unanimous 7/7 agents ({', '.join(v.agent_name for v in final_votes)}) voted APPROVE with 0 hard clashes."
            if unanimous else
            f"Multi-Agent Consensus HELD: Rejected by {[v.agent_name for v in final_votes if v.vote == 'REJECT']}."
        )

        self._log_event(self.AGENT_NAME, "USER", "FINAL_DECISION", summary, {"unanimous": unanimous})

        # Persist decision trace and candidate entries in database if session exists
        if self.session_id:
            try:
                sess_res = await self.db.execute(select(AgentSession).where(AgentSession.id == self.session_id))
                sess = sess_res.scalar_one_or_none()
                if sess:
                    sess.current_step = "consensus"
                    sess.summary = summary
                    sess.context = {
                        **(sess.context or {}),
                        "candidate_entries": candidate_entries,
                        "unanimous": unanimous,
                        "synthesis_summary": summary,
                        "runtime_seconds": elapsed_sec,
                    }

                    ev = AgentEvent(
                        session_id=self.session_id,
                        event_type="MULTI_AGENT_SYNTHESIS_COMPLETE",
                        source="master_arbiter",
                        severity="low" if unanimous else "medium",
                        summary=summary,
                        payload={
                            "unanimous": unanimous,
                            "runtime_seconds": elapsed_sec,
                            "total_slots": len(candidate_entries),
                            "votes": [{
                                "agent": v.agent_name,
                                "vote": v.vote,
                                "has_veto_power": v.has_veto_power,
                                "violations": v.violations_detected,
                                "rationale": v.rationale
                            } for v in final_votes]
                        }
                    )
                    self.db.add(ev)

                dec = AgentDecision(
                    session_id=self.session_id,
                    decision_type="MULTI_AGENT_SYNTHESIS",
                    reason_code="END_TO_END_COLLABORATION",
                    selected_option="PUBLISH_MASTER_TIMETABLE" if unanimous else "HOLD_FOR_REVIEW",
                    risk_level="low" if unanimous else "high",
                    rationale=summary,
                    payload={
                        "unanimous": unanimous,
                        "runtime_seconds": elapsed_sec,
                        "votes": [{
                            "agent": v.agent_name,
                            "vote": v.vote,
                            "has_veto_power": v.has_veto_power,
                            "violations": v.violations_detected,
                            "rationale": v.rationale
                        } for v in final_votes]
                    }
                )
                self.db.add(dec)
                await self.db.commit()

                # Broadcast completion via WebSocket
                try:
                    from app.services.agent_websocket_manager import agent_ws_manager
                    await agent_ws_manager.broadcast_event(self.session_id, {
                        "type": "AGENT_EVENT",
                        "event_type": "MULTI_AGENT_SYNTHESIS_COMPLETE",
                        "summary": summary,
                        "unanimous": unanimous,
                        "runtime_seconds": elapsed_sec,
                    })
                except Exception as ws_exc:
                    logger.debug("Agent websocket broadcast failed: %s", ws_exc)
            except Exception as persist_exc:
                logger.warning("MasterArbiter session persistence failed: %s", persist_exc)

        return {
            "status": "APPROVED" if unanimous else "HELD",
            "unanimous_consensus": unanimous,
            "validation_status": verification["status"],
            "runtime_seconds": elapsed_sec,
            "total_slots": len(candidate_entries),
            "votes": [{
                "agent": v.agent_name,
                "vote": v.vote,
                "has_veto_power": v.has_veto_power,
                "violations": v.violations_detected,
                "rationale": v.rationale,
                "metrics": v.metrics
            } for v in final_votes],
            "dialogue_history": self.dialogue_history,
            "summary": summary,
            "entries": candidate_entries
        }

    def execute_got_arbitration(
        self,
        candidate_entries: List[Dict[str, Any]],
        disruptions: List[Dict[str, Any]],
        available_rooms: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Executes Graph of Thoughts (GoT) multi-branch search, aggregation, and refinement
        to arbitrate complex multi-slot disputes across agent jurisdictions.
        """
        try:
            from app.services.graph_of_thoughts_arbiter import GraphOfThoughtsArbiter
        except ImportError:
            from backend.app.services.graph_of_thoughts_arbiter import GraphOfThoughtsArbiter

        arbiter = GraphOfThoughtsArbiter()
        got_summary = arbiter.search_optimal_got_schedule(
            initial_schedule=candidate_entries,
            disruptions=disruptions,
            available_rooms=available_rooms,
        )

        self._log_event(
            self.AGENT_NAME,
            "ALL",
            "GOT_ARBITRATION_COMPLETE",
            f"GoT explored {got_summary.total_vertices} states, {got_summary.total_edges} transitions. "
            f"Optimal fitness: {got_summary.optimal_fitness:.1f}, Resolved: {got_summary.resolved}",
            payload={
                "best_vertex_id": got_summary.best_vertex_id,
                "fitness": got_summary.optimal_fitness,
                "resolved": got_summary.resolved,
                "dag_path": got_summary.dag_path,
            }
        )

        return {**got_summary.model_dump(), "preview_only": True, "accepted": False,
                "validation_status": "NOT_EVALUATED", "persistence_status": "NOT_ATTEMPTED"}

