"""
backend/solver/demand_ledger.py
Canonical Curriculum-Demand Ledger and Solution Reconciler for Timetable Generation.

Tracks:
1. Raw curriculum demand (L+T+P from section_subjects / academic requirements).
2. Institutional normalization (HC-10 SL/EL, HC-14 Library, HC-09 Minors/Honors, HC-15 Counselling).
3. Legitimate combined cohort deduplication and multi-period lab span multipliers.
4. Mathematical solution reconciliation: assigned periods, unscheduled periods, completeness gate.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Set, Tuple

logger = logging.getLogger(__name__)


@dataclass
class DemandItem:
    institution_id: int
    section_id: Any
    section_name: str
    year_level: int
    subject_id: Any
    subject_code: str
    subject_name: str
    activity_type: str  # "L" | "T" | "P" | "SL_EL" | "LIB" | "IDP"
    raw_required_periods: int
    normalized_solver_demand: int
    normalization_reason: str
    assigned_periods: int = 0
    unscheduled_periods: int = 0
    source_db_slots: int = 0
    existing_special_slots: int = 0
    new_override_slots: int = 0
    deduplicated_override_slots: int = 0
    assigned_slots: List[Dict[str, Any]] = field(default_factory=list)
    is_mandatory: bool = True
    is_joint_cohort: bool = False
    joint_cohort_partner: Optional[str] = None
    span_periods: int = 1

    @property
    def is_fully_scheduled(self) -> bool:
        return self.assigned_periods >= self.normalized_solver_demand

    @property
    def completion_rate(self) -> float:
        if self.normalized_solver_demand <= 0:
            return 100.0
        return round((self.assigned_periods / self.normalized_solver_demand) * 100.0, 1)


@dataclass
class SectionDemandSummary:
    section_name: str
    year_level: int
    raw_periods_needed: int
    normalized_solver_demand: int
    assigned_periods: int
    unscheduled_periods: int
    expected_weekly_quota: int
    is_quota_compliant: bool
    is_complete: bool
    new_override_slots: int = 0
    deduplicated_override_slots: int = 0
    items: List[DemandItem] = field(default_factory=list)

    @property
    def completion_rate(self) -> float:
        if self.normalized_solver_demand <= 0:
            return 100.0
        return round((self.assigned_periods / self.normalized_solver_demand) * 100.0, 1)


@dataclass
class YearGroupDemandSummary:
    year_level: int
    group_name: str
    sections_count: int
    raw_periods_needed: int
    new_override_slots: int
    normalized_solver_demand: int
    assigned_periods: int
    unscheduled_periods: int
    completion_rate: float


@dataclass
class CurriculumDemandReport:
    total_raw_periods: int
    total_normalized_demand: int
    total_assigned_periods: int
    total_unscheduled_periods: int
    overall_completion_rate: float
    is_complete: bool
    sections_count: int
    complete_sections_count: int
    incomplete_sections_count: int
    unexplained_demand_reductions: int
    section_summaries: Dict[str, SectionDemandSummary] = field(default_factory=dict)
    year_summaries: Dict[int, YearGroupDemandSummary] = field(default_factory=dict)
    discrepancies: List[Dict[str, Any]] = field(default_factory=list)
    normalization_log: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def total_required_periods(self) -> int:
        return self.total_normalized_demand

    @property
    def total_scheduled_periods(self) -> int:
        return self.total_assigned_periods

    @property
    def unscheduled_periods(self) -> int:
        return self.total_unscheduled_periods

    @property
    def completion_rate(self) -> float:
        return self.overall_completion_rate

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_raw_periods": self.total_raw_periods,
            "total_normalized_demand": self.total_normalized_demand,
            "total_assigned_periods": self.total_assigned_periods,
            "total_unscheduled_periods": self.total_unscheduled_periods,
            "overall_completion_rate": self.overall_completion_rate,
            "is_complete": self.is_complete,
            "sections_count": self.sections_count,
            "complete_sections_count": self.complete_sections_count,
            "incomplete_sections_count": self.incomplete_sections_count,
            "unexplained_demand_reductions": self.unexplained_demand_reductions,
            "discrepancies_count": len(self.discrepancies),
            "discrepancies": self.discrepancies[:50],
        }


class CurriculumDemandLedger:
    """
    Authoritative Curriculum-Demand Ledger and Solution Reconciler.
    Enforces that zero unexplained demand reductions occur and computes exact
    assigned vs unscheduled periods for every course cell in the timetable.
    """

    def __init__(self, institution_id: int = 1):
        self.institution_id = institution_id
        self.items: List[DemandItem] = []
        self._item_by_key: Dict[Tuple[str, str, str], DemandItem] = {}

    def add_demand_item(self, item: DemandItem) -> None:
        subject_key = self._clean(item.subject_code)
        activity_key = self._clean(item.activity_type)
        key = (self._clean(item.section_name), subject_key, activity_key)
        self.items.append(item)
        self._item_by_key[key] = item
        section_id_key = self._clean(item.section_id)
        if section_id_key:
            self._item_by_key[(section_id_key, subject_key, activity_key)] = item

    @staticmethod
    def _clean(val: Any) -> str:
        if not val:
            return ""
        return re.sub(r"[^A-Z0-9]", "", str(val).upper())

    @staticmethod
    def _infer_year_level(section_name: Any) -> Optional[int]:
        """Infer the academic year from conventional Roman-numeral section labels."""
        normalized = re.sub(r"[\-_]+", " ", str(section_name or "").upper().strip())
        first_token = normalized.split(maxsplit=1)[0] if normalized else ""
        return {"I": 1, "II": 2, "III": 3, "IV": 4}.get(first_token)

    @classmethod
    def build_from_section_subjects(
        cls,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        institution_id: int = 1,
        inject_institutional_slots: bool = False,
    ) -> "CurriculumDemandLedger":
        """
        Constructs the canonical demand ledger from input section metadata and course requirements.
        Applies authoritative institutional normalization rules:
        - HC-10: 4th year sections require 12 morning slots for SL_EL (P1-P2 MON-SAT).
        - HC-14: 2nd year sections require 1 Library slot/wk placed mid-week.
        - HC-09: Minors/Honors locks 4h for eligible sections.
        """
        from solver.constraints import ConstraintRules

        ledger = cls(institution_id=institution_id)
        # Accept either stable database IDs or display names in assignment rows.
        # Solver output is normalized to the display name, so resolving an
        # ID-only section_subjects record here is required for reconciliation.
        sec_meta_map: Dict[str, Dict[str, Any]] = {}
        for section_meta in sections:
            for alias in (section_meta.get("id"), section_meta.get("name")):
                clean_alias = cls._clean(alias)
                if clean_alias:
                    sec_meta_map[clean_alias] = section_meta

        # Track existing items per section to detect if institutional slots need injecting
        sec_has_slel: Set[str] = set()
        sec_has_lib: Set[str] = set()

        for ss in section_subjects:
            section_refs = (
                ss.get("section_id"),
                ss.get("sectionId"),
                ss.get("section_name"),
                ss.get("section"),
            )
            s_name = next((str(ref) for ref in section_refs if ref), "")
            s_meta = next(
                (sec_meta_map[cls._clean(ref)] for ref in section_refs
                 if ref and cls._clean(ref) in sec_meta_map),
                {},
            )
            resolved_sec_name = str(s_meta.get("name") or s_name)
            clean_s = cls._clean(resolved_sec_name)
            explicit_year_level = s_meta.get("year_level") or ss.get("year_level")
            inferred_year_level = cls._infer_year_level(resolved_sec_name or s_name)
            y_lvl = int(explicit_year_level or inferred_year_level or 2)
            s_id = s_meta.get("id") or ss.get("section_id") or ss.get("sectionId")

            sub_code = str(ss.get("subject_code") or ss.get("subjectCode") or "")
            sub_name = str(ss.get("subject_name") or ss.get("subjectName") or sub_code)
            sub_id = ss.get("subject_id") or sub_code
            sub_type = str(ss.get("subject_type") or ss.get("type") or "L").upper()

            raw_needed = int(ss.get("slots_needed") or ss.get("total_slots_needed") or ss.get("weekly_hours") or 0)
            norm_needed = raw_needed
            reason = "Direct curriculum assignment"

            is_slel = (
                sub_type == "SL_EL"
                or "SL_EL" in sub_code
                or (sub_type == "SL" and y_lvl == 4)
            )
            is_lib = sub_type in ("LIB", "LIBRARY") or "LIBRARY" in sub_code.upper()
            is_idp = (
                sub_type == "IDP"
                or "IDP" in sub_code.upper()
                or "INTERDISCIPLINARY" in sub_name.upper()
            )
            is_lab = sub_type in ("P", "LAB") or ConstraintRules.is_lab_subject(sub_code, sub_type)

            span = 1
            if is_lab:
                span = int(ss.get("continuous_slots") or 2)
                reason = f"Laboratory practical ({span}h block)"
            elif is_idp:
                span = 2
                reason = "Inter-Departmental Project (2h block)"
            elif is_slel:
                sec_has_slel.add(clean_s)
                norm_needed = 12  # HC-10: 12 morning slots MON-SAT P1-P2
                span = 2
                reason = "HC-10: 4th-Year Self-Learning / Experiential Learning (P1-P2 MON-SAT)"
            elif is_lib:
                sec_has_lib.add(clean_s)
                if y_lvl == 2:
                    norm_needed = 1
                    reason = "HC-14: 2nd-Year Mid-Week Library Hour"
                else:
                    norm_needed = 0
                    reason = "HC-14: 3rd/4th Year 0 Library Hour Policy"

            item = DemandItem(
                institution_id=institution_id,
                section_id=s_id,
                section_name=resolved_sec_name,
                year_level=y_lvl,
                subject_id=sub_id,
                subject_code=sub_code,
                subject_name=sub_name,
                activity_type=sub_type,
                raw_required_periods=raw_needed,
                normalized_solver_demand=norm_needed,
                normalization_reason=reason,
                span_periods=span,
                is_mandatory=True,
            )
            ledger.add_demand_item(item)

        # Inject institutional slots only if explicitly requested (e.g. for full department runs)
        if inject_institutional_slots:
            for s in sections:
                s_name = str(s.get("name") or s.get("id"))
                clean_s = cls._clean(s_name)
                y_lvl = int(s.get("year_level") or cls._infer_year_level(s_name) or 2)
                s_id = s.get("id")

                # 4th Year SL_EL injection
                if y_lvl == 4 and clean_s not in sec_has_slel:
                    ledger.add_demand_item(
                        DemandItem(
                            institution_id=institution_id,
                            section_id=s_id,
                            section_name=s_name,
                            year_level=4,
                            subject_id="SL_EL",
                            subject_code="SL_EL",
                            subject_name="Senior Self-Learning / Experiential Learning",
                            activity_type="SL_EL",
                            raw_required_periods=0,
                            new_override_slots=12,
                            normalized_solver_demand=12,
                            normalization_reason="HC-10: Mandatory Senior SL/EL Invariant (12 slots, P1-P2 MON-SAT)",
                            span_periods=2,
                            is_mandatory=True,
                        )
                    )

                # 2nd Year Library injection
                if y_lvl == 2 and clean_s not in sec_has_lib:
                    ledger.add_demand_item(
                        DemandItem(
                            institution_id=institution_id,
                            section_id=s_id,
                            section_name=s_name,
                            year_level=2,
                            subject_id="LIBRARY",
                            subject_code="LIB",
                            subject_name="Library",
                            activity_type="LIB",
                            raw_required_periods=0,
                            new_override_slots=1,
                            normalized_solver_demand=1,
                            normalization_reason="HC-14: Mandatory 2nd-Year Library Hour",
                            span_periods=1,
                            is_mandatory=True,
                        )
                    )

        return ledger

    def reconcile_solution(
        self, solution_entries: List[Dict[str, Any]]
    ) -> CurriculumDemandReport:
        """
        Reconciles candidate timetable entries against the canonical demand ledger.
        Maps each scheduled cell to its demand item and computes exact unscheduled periods.
        """
        from solver.constraints import ConstraintRules

        # Reset counters
        for item in self.items:
            item.assigned_periods = 0
            item.unscheduled_periods = 0
            item.assigned_slots = []

        # Map entries to items
        for e in solution_entries:
            sec_raw = str(e.get("section") or e.get("section_id") or e.get("sectionName") or "")
            sub_raw = str(e.get("subject_code") or e.get("subjectCode") or e.get("subject") or "")
            type_raw = str(e.get("entry_type") or e.get("type") or e.get("subject_type") or "L").upper()

            clean_sec = self._clean(sec_raw)
            clean_sub = self._clean(sub_raw)
            clean_type = self._clean(type_raw)

            # 1. Exact match
            section_keys = [clean_sec]
            for section_alias in (e.get("section_id"), e.get("sectionId"), e.get("sectionName")):
                clean_alias = self._clean(section_alias)
                if clean_alias and clean_alias not in section_keys:
                    section_keys.append(clean_alias)

            matched_item = next(
                (self._item_by_key.get((section_key, clean_sub, clean_type))
                 for section_key in section_keys
                 if self._item_by_key.get((section_key, clean_sub, clean_type)) is not None),
                None,
            )

            # 2. Match by section and subject
            if not matched_item:
                for item in self.items:
                    if clean_sec in (self._clean(item.section_name), self._clean(item.section_id)) or any(
                        key in (self._clean(item.section_name), self._clean(item.section_id))
                        for key in section_keys
                    ):
                        item_sub = self._clean(item.subject_code)
                        item_name = self._clean(item.subject_name)
                        if clean_sub in (item_sub, item_name) or (item_sub and item_sub in clean_sub):
                            matched_item = item
                            break

            # 3. Match special items (SL_EL, LIB)
            if not matched_item:
                if "SL" in clean_sub or "EL" in clean_sub:
                    for item in self.items:
                        if any(key in (self._clean(item.section_name), self._clean(item.section_id)) for key in section_keys) and item.activity_type == "SL_EL":
                            matched_item = item
                            break
                elif "LIB" in clean_sub:
                    for item in self.items:
                        if any(key in (self._clean(item.section_name), self._clean(item.section_id)) for key in section_keys) and item.activity_type == "LIB":
                            matched_item = item
                            break

            if matched_item:
                matched_item.assigned_periods += 1
                matched_item.assigned_slots.append(e)

        # Compute unscheduled periods and discrepancies
        total_raw = sum(it.raw_required_periods for it in self.items)
        total_norm = sum(it.normalized_solver_demand for it in self.items)
        total_assigned = sum(it.assigned_periods for it in self.items)
        total_unscheduled = 0
        unexplained_reductions = 0
        discrepancies: List[Dict[str, Any]] = []

        sec_summaries: Dict[str, SectionDemandSummary] = {}

        for it in self.items:
            it.unscheduled_periods = max(0, it.normalized_solver_demand - it.assigned_periods)
            total_unscheduled += it.unscheduled_periods

            if it.normalized_solver_demand < it.raw_required_periods:
                # Legitimate reductions: HC-14 3rd/4th yr library (0), joint class deduplication
                if not (it.activity_type == "LIB" and it.year_level in (3, 4)):
                    unexplained_reductions += (it.raw_required_periods - it.normalized_solver_demand)

            if it.unscheduled_periods > 0:
                discrepancies.append({
                    "section": it.section_name,
                    "year_level": it.year_level,
                    "subject_code": it.subject_code,
                    "subject_name": it.subject_name,
                    "activity_type": it.activity_type,
                    "demanded": it.normalized_solver_demand,
                    "assigned": it.assigned_periods,
                    "unscheduled": it.unscheduled_periods,
                    "completion_rate": it.completion_rate,
                    "reason": it.normalization_reason,
                })

            # Aggregate per section
            s_name = it.section_name
            if s_name not in sec_summaries:
                expected_quota = 36 if it.year_level == 2 else (45 if it.year_level == 3 else 39)
                sec_summaries[s_name] = SectionDemandSummary(
                    section_name=s_name,
                    year_level=it.year_level,
                    raw_periods_needed=0,
                    normalized_solver_demand=0,
                    assigned_periods=0,
                    unscheduled_periods=0,
                    expected_weekly_quota=expected_quota,
                    is_quota_compliant=False,
                    is_complete=False,
                    items=[],
                )
            summ = sec_summaries[s_name]
            summ.raw_periods_needed += it.raw_required_periods
            summ.normalized_solver_demand += it.normalized_solver_demand
            summ.assigned_periods += it.assigned_periods
            summ.unscheduled_periods += it.unscheduled_periods
            summ.items.append(it)

        # Check section quota compliance
        complete_secs = 0
        incomplete_secs = 0
        for s_name, summ in sec_summaries.items():
            summ.is_complete = (summ.unscheduled_periods == 0)
            if summ.is_complete:
                complete_secs += 1
            else:
                incomplete_secs += 1
            summ.is_quota_compliant = (summ.assigned_periods >= summ.expected_weekly_quota)

        # Dynamic Year Group Summaries (P0-02)
        year_groups: Dict[int, YearGroupDemandSummary] = {}
        for summ in sec_summaries.values():
            y = summ.year_level
            if y not in year_groups:
                g_name = "Year 1 / PG" if y == 1 else f"Year {y}"
                year_groups[y] = YearGroupDemandSummary(
                    year_level=y,
                    group_name=g_name,
                    sections_count=0,
                    raw_periods_needed=0,
                    new_override_slots=0,
                    normalized_solver_demand=0,
                    assigned_periods=0,
                    unscheduled_periods=0,
                    completion_rate=100.0,
                )
            yg = year_groups[y]
            yg.sections_count += 1
            yg.raw_periods_needed += summ.raw_periods_needed
            yg.normalized_solver_demand += summ.normalized_solver_demand
            yg.assigned_periods += summ.assigned_periods
            yg.unscheduled_periods += summ.unscheduled_periods
            yg.new_override_slots += (summ.normalized_solver_demand - summ.raw_periods_needed)

        for yg in year_groups.values():
            yg.completion_rate = (
                round((yg.assigned_periods / max(1, yg.normalized_solver_demand)) * 100.0, 1)
                if yg.normalized_solver_demand > 0
                else 100.0
            )

        overall_comp = (
            round((total_assigned / max(1, total_norm)) * 100.0, 1)
            if total_norm > 0
            else 100.0
        )
        is_complete = (total_unscheduled == 0)

        return CurriculumDemandReport(
            total_raw_periods=total_raw,
            total_normalized_demand=total_norm,
            total_assigned_periods=total_assigned,
            total_unscheduled_periods=total_unscheduled,
            overall_completion_rate=overall_comp,
            is_complete=is_complete,
            sections_count=len(sec_summaries),
            complete_sections_count=complete_secs,
            incomplete_sections_count=incomplete_secs,
            unexplained_demand_reductions=unexplained_reductions,
            section_summaries=sec_summaries,
            year_summaries=year_groups,
            discrepancies=discrepancies,
        )
