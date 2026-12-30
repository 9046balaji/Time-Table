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
_NON_ALPHANUMERIC_ASCII_RE = re.compile(r"[^A-Z0-9]")


# Explicit, opt-in legacy component alias map (NEVER applied automatically to generic institutions).
VFSTR_LEGACY_COMPONENT_ALIASES: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("22AM302", "IDP"): ("L", "22AM302:IDP->L"),
}


def canonical_component_identity(
    section_id: Any,
    subject_code: Any,
    component_type: Any,
    *,
    legacy_aliases: Optional[Dict[Tuple[str, str], Tuple[str, str]]] = None,
) -> Tuple[int, str, str, Optional[str]]:
    """Normalize one candidate identity using only explicitly provided scoped aliases.

    Returns (section_id, subject_code, component_type, alias_used). When
    ``legacy_aliases`` is omitted/None, no institution-specific alias is applied.
    """
    sid = int(section_id)
    code = str(subject_code or "").strip().upper()
    kind = str(component_type or "").strip().upper()
    if legacy_aliases:
        hit = legacy_aliases.get((code, kind))
        if hit is not None:
            mapped_kind, alias_label = hit
            return sid, code, mapped_kind, alias_label
    return sid, code, kind, None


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
    section_record_id: Any = None
    is_joint_cohort: bool = False
    joint_cohort_partner: Optional[str] = None
    span_periods: int = 1
    academic_year: Optional[str] = None
    session_id: Optional[str] = None
    section_subject_record_id: Optional[Any] = None
    valid_covered_periods: int = 0
    excess_periods: int = 0
    duplicate_periods: int = 0

    @property
    def is_fully_scheduled(self) -> bool:
        return self.assigned_periods == self.normalized_solver_demand

    @property
    def completion_rate(self) -> float:
        if self.normalized_solver_demand <= 0:
            return 100.0
        return round((self.assigned_periods / self.normalized_solver_demand) * 100.0, 1)


@dataclass
class SectionDemandSummary:
    section_name: str
    section_id: Any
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
    total_candidate_assignment_periods: int = 0
    total_valid_covered_periods: int = 0
    total_excess_periods: int = 0
    total_unmapped_periods: int = 0
    total_duplicate_periods: int = 0
    total_exempt_periods: int = 0
    identity_alias_matches: List[Dict[str, Any]] = field(default_factory=list)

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
        component_totals: Dict[Tuple[int, str], Dict[str, int]] = {}
        for section in self.section_summaries.values():
            for item in section.items:
                key = (item.year_level, (item.activity_type or "UNKNOWN").strip().upper())
                totals = component_totals.setdefault(key, {
                    "demand_items": 0,
                    "normalized_demand_periods": 0,
                    "assigned_periods": 0,
                    "unscheduled_periods": 0,
                    "excess_periods": 0,
                })
                totals["demand_items"] += 1
                totals["normalized_demand_periods"] += item.normalized_solver_demand
                totals["assigned_periods"] += item.valid_covered_periods
                totals["unscheduled_periods"] += item.unscheduled_periods
                totals["excess_periods"] += item.excess_periods

        return {
            "total_raw_periods": self.total_raw_periods,
            "total_normalized_demand": self.total_normalized_demand,
            "total_assigned_periods": self.total_assigned_periods,
            "total_candidate_assignment_periods": self.total_candidate_assignment_periods,
            "total_valid_covered_periods": self.total_valid_covered_periods,
            "total_excess_periods": self.total_excess_periods,
            "total_unmapped_periods": self.total_unmapped_periods,
            "total_duplicate_periods": self.total_duplicate_periods,
            "total_exempt_periods": self.total_exempt_periods,
            "identity_alias_matches": self.identity_alias_matches,
            "total_unscheduled_periods": self.total_unscheduled_periods,
            "overall_completion_rate": self.overall_completion_rate,
            "is_complete": self.is_complete,
            "sections_count": self.sections_count,
            "complete_sections_count": self.complete_sections_count,
            "incomplete_sections_count": self.incomplete_sections_count,
            "unexplained_demand_reductions": self.unexplained_demand_reductions,
            "section_details": [
                {
                    "section_id": section.section_id,
                    "section_name": section.section_name,
                    "year_level": section.year_level,
                    "raw_required_periods": section.raw_periods_needed,
                    "normalized_required_periods": section.normalized_solver_demand,
                    "valid_covered_periods": sum(item.valid_covered_periods for item in section.items),
                    "missing_periods": section.unscheduled_periods,
                    "expected_weekly_quota": section.expected_weekly_quota,
                    "is_quota_compliant": section.is_quota_compliant,
                    "is_complete": section.is_complete,
                    "items": [
                        {
                            "subject_id": item.subject_id,
                            "section_subject_record_id": item.section_subject_record_id,
                            "subject_code": item.subject_code,
                            "subject_name": item.subject_name,
                            "activity_type": item.activity_type,
                            "raw_required_periods": item.raw_required_periods,
                            "normalized_required_periods": item.normalized_solver_demand,
                            "assigned_periods": item.assigned_periods,
                            "valid_covered_periods": item.valid_covered_periods,
                            "missing_periods": item.unscheduled_periods,
                            "excess_periods": item.excess_periods,
                            "duplicate_periods": item.duplicate_periods,
                            "is_joint_cohort": item.is_joint_cohort,
                            "joint_cohort_partner": item.joint_cohort_partner,
                            "span_periods": item.span_periods,
                            "normalization_reason": item.normalization_reason,
                            "adjustment_periods": item.normalized_solver_demand - item.raw_required_periods,
                            "adjustment_status": ("SOURCE_UNCHANGED" if item.normalized_solver_demand == item.raw_required_periods
                                                  else "POLICY_OR_INJECTION_REVIEW_REQUIRED"),
                        }
                        for item in section.items
                    ],
                }
                for section in sorted(
                    self.section_summaries.values(),
                    key=lambda value: (value.section_name, str(value.section_id or "")),
                )
            ],
            "unscheduled_by_year_component": [
                {"year_level": year, "component": component, **totals}
                for (year, component), totals in sorted(
                    component_totals.items(),
                    key=lambda kv: (kv[0][0] is None, kv[0][0] or 0, str(kv[0][1])),
                )
            ],
            "discrepancies_count": len(self.discrepancies),
            # Keep the complete component-level ledger in audit artifacts.
            # Callers may derive a bounded UI summary separately, but the
            # canonical report must not discard unresolved demand evidence.
            "discrepancies": self.discrepancies,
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
        self._item_by_key: Dict[Tuple[str, str, str, str], DemandItem] = {}

    def add_demand_item(self, item: DemandItem) -> None:
        subject_key = self._clean(item.subject_code)
        activity_key = self._clean(item.activity_type)
        institution_key = self._clean(item.institution_id)
        self.items.append(item)
        section_id_key = self._clean(item.section_id)
        if section_id_key:
            identity_key = f"ID:{section_id_key}"
        else:
            identity_key = f"NAME:{self._clean(item.section_name)}"
        self._item_by_key[(institution_key, identity_key, subject_key, activity_key)] = item

    @classmethod
    def _section_identity_key(cls, section_id: Any, section_name: Any) -> str:
        """Use the stable section record ID as identity, falling back to its label."""
        clean_id = cls._clean(section_id)
        return f"ID:{clean_id}" if clean_id else f"NAME:{cls._clean(section_name)}"

    @staticmethod
    def _clean(val: Any) -> str:
        if not val:
            return ""
        return _NON_ALPHANUMERIC_ASCII_RE.sub("", str(val).upper())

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
        apply_academic_normalizations: bool = True,
    ) -> "CurriculumDemandLedger":
        """
        Constructs the canonical demand ledger from input section metadata and course requirements.
        Applies legacy institutional normalization rules by default; enabling
        these transformations is not evidence that an academic owner approved them:
        - HC-10: 4th year sections require 12 individual SL_EL periods (P1 and P2 MON-SAT).
        - HC-14: 2nd year sections require 1 Library slot/wk placed mid-week.
        - HC-09: Minors/Honors locks 4h for eligible sections.

        Provisional class-coverage runs can disable those transformations to
        measure only the exact selected source rows. Synthetic/institutional
        demand injection is also disabled in that mode.
        """
        from solver.constraints import ConstraintRules

        ledger = cls(institution_id=institution_id)
        # Stable IDs are authoritative. Display labels are only a safe lookup
        # fallback when they identify exactly one section; duplicate labels
        # must never redirect a curriculum row to whichever section was loaded
        # last.
        sec_meta_by_id: Dict[str, Dict[str, Any]] = {}
        section_meta_by_name_candidates: Dict[str, List[Dict[str, Any]]] = {}
        for section_meta in sections:
            clean_id = cls._clean(section_meta.get("id"))
            if clean_id:
                sec_meta_by_id[clean_id] = section_meta
            clean_name = cls._clean(section_meta.get("name"))
            if clean_name:
                section_meta_by_name_candidates.setdefault(clean_name, []).append(section_meta)
        sec_meta_by_name = {
            name: candidates[0]
            for name, candidates in section_meta_by_name_candidates.items()
            if len(candidates) == 1
        }

        # Track existing items per section to detect if institutional slots need injecting
        sec_has_slel: Set[str] = set()
        sec_has_lib: Set[str] = set()

        for ss in section_subjects:
            explicit_section_id = ss.get("section_id") or ss.get("sectionId")
            s_meta = sec_meta_by_id.get(cls._clean(explicit_section_id), {}) if explicit_section_id else {}
            name_refs = []
            if not s_meta:
                # Never let a mismatched stable ID be redirected by a matching
                # display label. Name resolution is for rows without an ID, or
                # legacy rows that put the label in section_id itself.
                name_refs = [] if explicit_section_id else [ss.get("section_name"), ss.get("section")]
                if (not name_refs and explicit_section_id
                        and cls._clean(explicit_section_id) not in sec_meta_by_id
                        and not str(explicit_section_id).strip().isdigit()):
                    # Legacy snapshots sometimes put the display name in
                    # section_id. Resolve only if that label is unique.
                    clean_ref = cls._clean(explicit_section_id)
                    if clean_ref in section_meta_by_name_candidates:
                        name_refs.append(explicit_section_id)
                for name_ref in name_refs:
                    clean_name = cls._clean(name_ref)
                    if clean_name and clean_name in sec_meta_by_name:
                        s_meta = sec_meta_by_name[clean_name]
                        break
                    if (clean_name and clean_name in section_meta_by_name_candidates
                            and len(section_meta_by_name_candidates[clean_name]) > 1
                            and (not explicit_section_id or not str(explicit_section_id).strip().isdigit())):
                        raise ValueError(
                            f"Ambiguous section label {name_ref!r} requires a stable section ID"
                        )
            if not s_meta and explicit_section_id is not None and sections is not None:
                clean_explicit = cls._clean(explicit_section_id)
                if clean_explicit and clean_explicit not in sec_meta_by_id and not name_refs:
                    raise ValueError(
                        f"Unknown section_id {explicit_section_id!r} does not match any selected section"
                    )
            resolved_sec_name = str(
                s_meta.get("name") or ss.get("section_name") or ss.get("section")
                or explicit_section_id or ""
            )
            s_id = s_meta.get("id") or explicit_section_id
            if not s_id and not resolved_sec_name.strip():
                raise ValueError("Curriculum demand rows require a stable section ID or display name")
            section_identity = cls._section_identity_key(s_id, resolved_sec_name)
            explicit_year_level = s_meta.get("year_level") or ss.get("year_level")
            inferred_year_level = cls._infer_year_level(resolved_sec_name)
            raw_year_level = explicit_year_level or inferred_year_level
            y_lvl = int(raw_year_level) if raw_year_level is not None else None

            sub_code = str(ss.get("subject_code") or ss.get("subjectCode") or "")
            sub_name = str(ss.get("subject_name") or ss.get("subjectName") or sub_code)
            sub_id = ss.get("subject_id") or sub_code
            explicit_component = str(ss.get("component") or ss.get("activity_type") or "").strip().upper()
            raw_sub_type = str(ss.get("subject_type") or ss.get("type") or "L").strip().upper()
            _special_modalities = {
                "LIBRARY", "LIB", "SL_EL", "SL", "MINORS", "HONORS", "M_H",
                "COUNSELLING", "MENTORING", "CRT", "OE", "OPEN_ELECTIVE",
                "IKS", "NPTEL", "MOOC", "IIC", "IDP",
            }
            if raw_sub_type in _special_modalities:
                sub_type = raw_sub_type
            else:
                sub_type = explicit_component if explicit_component in ("L", "T", "P", "IDP", "LIB", "SL_EL") else raw_sub_type

            raw_needed = int(next(
                (ss[key] for key in ("slots_needed", "total_slots_needed", "required_slots", "weekly_hours")
                 if ss.get(key) is not None),
                0,
            ))
            norm_needed = raw_needed
            reason = "Direct curriculum assignment"

            is_slel = (
                sub_type == "SL_EL"
                or "SL_EL" in sub_code
                or (sub_type == "SL" and y_lvl == 4)
            )
            is_lib = ConstraintRules.is_library_subject(sub_code, sub_type, sub_name)
            is_idp = (
                sub_type == "IDP"
                or "IDP" in sub_code.upper()
                or "INTERDISCIPLINARY" in sub_name.upper()
            )
            # Only treat the item as a lab when component/type is P/LAB or when no
            # explicit L/T component overrides a subject whose DB catalog slot_type is P.
            is_lab = (
                sub_type in ("P", "LAB")
                or (explicit_component not in ("L", "T") and ConstraintRules.is_lab_subject(sub_code, sub_type))
            )

            # Persisted curriculum rows use both LIB and LIBRARY for the same
            # non-teaching modality. The solver's CourseModality uses LIB, so
            # retain that canonical identity in the demand ledger as well.
            # Reconciliation below accepts either spelling from legacy rows.
            activity_type = "LIB" if is_lib else sub_type

            has_approved_sl_window = (
                isinstance(ss.get("policy_sl_allowed_days"), list)
                and isinstance(ss.get("policy_sl_allowed_periods"), list)
            )
            has_approved_library_window = (
                isinstance(ss.get("policy_library_allowed_days"), list)
                and isinstance(ss.get("policy_library_allowed_periods"), list)
            )

            span = 1
            if is_lab:
                span = int(ss.get("continuous_slots") or 2)
                reason = f"Laboratory practical ({span}h block)"
            elif is_idp:
                span = 2
                reason = "Inter-Departmental Project (2h block)"
            elif is_slel and has_approved_sl_window:
                norm_needed = raw_needed
                reason = "Approved P02 self-learning window policy preserves source demand"
            elif is_slel and y_lvl == 4 and apply_academic_normalizations:
                sec_has_slel.add(section_identity)
                norm_needed = 12  # HC-10: one SL period in P1 and P2, Monday-Saturday
                span = 1
                reason = "HC-10: 12 individual 4th-Year SL/EL periods (P1 and P2 MON-SAT)"
            elif is_slel:
                # HC-10's 12-period invariant is specific to Year 4. Preserve
                # source demand for SL/EL-labelled rows in other years; applying
                # the senior override there invents demand that is not in the
                # selected curriculum snapshot.
                reason = "Source SL/EL demand outside Year 4 (HC-10 not applicable)"
            elif is_lib and has_approved_library_window:
                norm_needed = raw_needed
                reason = "Approved P02 library window policy preserves source demand"
            elif is_lib and apply_academic_normalizations:
                sec_has_lib.add(section_identity)
                if y_lvl == 1:
                    norm_needed = 0
                    reason = "Library is represented as empty timetable time; no scheduled Library activity"
                elif y_lvl == 2:
                    norm_needed = 1
                    reason = "HC-14: 2nd-Year Mid-Week Library Hour"
                elif y_lvl in (3, 4):
                    norm_needed = 0
                    reason = "HC-14: 3rd/4th Year 0 Library Hour Policy"
                else:
                    norm_needed = raw_needed
                    reason = "Explicit source library demand outside Years 2-4"

            item = DemandItem(
                institution_id=institution_id,
                section_id=s_id,
                section_name=resolved_sec_name,
                section_record_id=s_meta.get("section_record_id") or ss.get("section_record_id"),
                year_level=y_lvl,
                subject_id=sub_id,
                subject_code=sub_code,
                subject_name=sub_name,
                activity_type=activity_type,
                raw_required_periods=raw_needed,
                normalized_solver_demand=norm_needed,
                normalization_reason=reason,
                span_periods=span,
                is_mandatory=True,
                academic_year=str(ss.get("academic_year") or ss.get("academicYear") or s_meta.get("academic_year") or "") or None,
                session_id=str(ss.get("session_id") or ss.get("sessionId") or "") or None,
                section_subject_record_id=ss.get("section_subject_record_id") or ss.get("section_subject_id"),
            )
            ledger.add_demand_item(item)

        # Inject institutional slots only if explicitly requested (e.g. for full department runs)
        if inject_institutional_slots and apply_academic_normalizations:
            for s in sections:
                s_name = str(s.get("name") or s.get("id"))
                section_identity = cls._section_identity_key(s.get("id"), s_name)
                y_lvl = int(s.get("year_level") or cls._infer_year_level(s_name) or 2)
                s_id = s.get("id")

                # 4th Year SL_EL injection
                if y_lvl == 4 and section_identity not in sec_has_slel:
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
                            normalization_reason="HC-10: Mandatory 12 individual SL/EL periods (P1 and P2 MON-SAT)",
                            span_periods=1,
                            is_mandatory=True,
                        )
                    )

                # 2nd Year Library injection
                if y_lvl == 2 and section_identity not in sec_has_lib:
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
        self,
        solution_entries: List[Dict[str, Any]],
        *,
        approved_exemption_ids: Optional[Set[str]] = None,
        legacy_aliases: Optional[Dict[Tuple[str, str], Tuple[str, str]]] = None,
    ) -> CurriculumDemandReport:
        """
        Reconciles candidate timetable entries against the canonical demand ledger.
        Maps each scheduled cell to its demand item and computes exact unscheduled periods.
        """
        from solver.constraints import ConstraintRules

        # Candidate rows are untrusted input. An `approved: true` flag and a
        # caller-supplied reference are not proof of authorization; only IDs
        # supplied by a trusted policy/approval resolver may authorize an
        # unmapped exemption. No current solve/publish path supplies this set.
        trusted_exemption_ids = {value.strip() for value in (approved_exemption_ids or set()) if value.strip()}

        # Reset counters
        for item in self.items:
            item.assigned_periods = 0
            item.unscheduled_periods = 0
            item.assigned_slots = []
            item.valid_covered_periods = 0
            item.excess_periods = 0
            item.duplicate_periods = 0

        # Exact stable-identity matching. Fuzzy subject/name fallbacks allowed
        # oversupply in one subject to conceal a missing subject elsewhere.
        candidate_count = 0
        unmapped_count = 0
        duplicate_count = 0
        exempt_count = 0
        seen_ids: Set[str] = set()
        seen_slots: Set[Tuple[Any, ...]] = set()
        unmapped_findings: List[Dict[str, Any]] = []
        alias_counts: Dict[Tuple[str, str, str, str], int] = {}

        # Index canonical items by institution and section identity once.
        # The former nested scan recomputed normalized section/subject aliases
        # for every candidate × demand-item pair. Any valid match must contain
        # every candidate section reference, so using the smallest matching
        # section bucket preserves ambiguity detection while reducing work to
        # the relevant section's demand items.
        items_by_section_identity: Dict[
            Tuple[str, str],
            List[Tuple[DemandItem, Set[str], Set[str], str, str, str, bool]],
        ] = {}
        for item in self.items:
            institution_key = self._clean(item.institution_id)
            section_ids = {
                value for value in (
                    self._clean(item.section_name),
                    self._clean(item.section_id),
                    self._clean(item.section_record_id),
                ) if value
            }
            subject_ids = {
                self._clean(item.subject_code),
                self._clean(item.subject_id),
                self._clean(item.subject_name),
            }
            activity_type = self._clean(item.activity_type)
            subject_code = self._clean(item.subject_code)
            subject_name = self._clean(item.subject_name)
            is_idp_source = False
            if legacy_aliases:
                hit = legacy_aliases.get((subject_code, "IDP"))
                if hit is not None and hit[0] == activity_type:
                    is_idp_source = True
            indexed_item = (
                item, section_ids, subject_ids, activity_type,
                subject_code, subject_name, is_idp_source,
            )
            for section_identity in section_ids:
                items_by_section_identity.setdefault(
                    (institution_key, section_identity), []
                ).append(indexed_item)

        for e in solution_entries:
            candidate_count += 1
            sec_raw = str(
                e.get("section_name") or e.get("section") or e.get("sectionName")
                or e.get("section_record_id") or e.get("section_id") or ""
            )
            sub_raw = str(e.get("subject_code") or e.get("subjectCode") or e.get("subject") or "")
            # `activity_type` is the selected curriculum component (L/T/P),
            # while `entry_type` / `subject_type` may carry a solver category
            # such as MINORS, OE, COUNSELLING, or SL_EL. Solver output retains
            # both fields; use the component for demand identity and preserve
            # Library's explicit modality below.
            activity_raw = str(e.get("activity_type") or "").strip().upper()
            entry_type_raw = str(
                e.get("entry_type") or e.get("type") or e.get("subject_type") or "L"
            ).strip().upper()
            if activity_raw in {"L", "T", "P"} and entry_type_raw not in {"LIB", "LIBRARY"}:
                type_raw = activity_raw
            else:
                type_raw = entry_type_raw
            clean_sub = self._clean(sub_raw)
            clean_type = self._clean(type_raw)
            if clean_type in ("LIBRARY", "LIB") or clean_sub in ("LIBRARY", "LIB") or "LIBRARY" in clean_sub:
                clean_type = "LIB"
            inst_raw = e.get("institution_id")
            if inst_raw is None:
                inst_raw = e.get("institutionId")
            inst = inst_raw if inst_raw is not None else self.institution_id
            inst_key = self._clean(inst)
            section_refs = [
                e.get(k) for k in (
                    "section_record_id", "section_id", "sectionId", "section", "section_name", "sectionName",
                ) if e.get(k) is not None and str(e.get(k)).strip()
            ]
            section_ref_keys = [self._clean(ref) for ref in section_refs]
            subjects = {clean_sub} if clean_sub else set()
            for key in ("subject_id", "subjectId"):
                if e.get(key) is not None:
                    subjects.add(self._clean(e[key]))
            year = e.get("academic_year", e.get("academicYear"))
            session_id = e.get("session_id", e.get("sessionId"))
            matches: List[Tuple[DemandItem, Optional[str]]] = []
            candidate_items: List[
                Tuple[DemandItem, Set[str], Set[str], str, str, str, bool]
            ] = []
            if section_ref_keys:
                buckets = [
                    items_by_section_identity.get((inst_key, ref_key), [])
                    for ref_key in section_ref_keys
                ]
                candidate_items = min(buckets, key=len)
            for item, sec_ids, subj_ids, item_activity, item_subject_code, item_subject_name, is_idp_source in candidate_items:
                activity_alias = None
                # Historical source data stores the Inter-Disciplinary Project
                # 22AM302 in its lecture component, while wizard/solver output
                # labels the same two-period block as IDP. Keep the exact
                # section/course identity and allow only this explicit alias.
                if (
                    clean_type == "IDP"
                    and is_idp_source
                ):
                    activity_alias = f"{item_subject_code}:IDP->L"
                if (all(ref_key in sec_ids for ref_key in section_ref_keys)
                    and bool(subjects) and subjects.issubset(subj_ids)
                    and (item_activity == clean_type or activity_alias is not None)
                    and (not item.academic_year or str(year or "") == item.academic_year)
                    and (not item.session_id or str(session_id or "") == item.session_id)):
                    matches.append((item, activity_alias if item_activity != clean_type else None))
            matched_item, matched_alias = matches[0] if len(matches) == 1 else (None, None)

            candidate_id = e.get("id", e.get("assignment_id", e.get("assignmentId")))
            slot_key = (inst_key, tuple(sorted(self._clean(ref) for ref in section_refs)), clean_sub, clean_type,
                        self._clean(e.get("day")), self._clean(e.get("time_slot_id", e.get("time_slot"))),
                        str(e.get("period", "")))
            has_slot_identity = bool(e.get("day") or e.get("time_slot_id") or e.get("time_slot") or e.get("period"))
            duplicate = ((candidate_id is not None and str(candidate_id) in seen_ids)
                         or (has_slot_identity and slot_key in seen_slots))
            if candidate_id is not None:
                seen_ids.add(str(candidate_id))
            seen_slots.add(slot_key)

            if matched_item is None:
                exemption = e.get("approved_exemption")
                approval_id = str(exemption.get("approval_id", "")).strip() if isinstance(exemption, dict) else ""
                if (isinstance(exemption, dict) and exemption.get("approved") is True
                    and str(exemption.get("reason", "")).strip()
                    and approval_id and approval_id in trusted_exemption_ids):
                    exempt_count += 1
                else:
                    unmapped_count += 1
                    unmapped_findings.append({"entry_id": candidate_id, "section": sec_raw, "subject_code": sub_raw,
                                              "activity_type": type_raw, "institution_id": inst,
                                              "reason": "no unique exact demand identity match"})
                continue
            if duplicate:
                matched_item.duplicate_periods += 1
                duplicate_count += 1
            else:
                matched_item.assigned_periods += 1
                if matched_alias:
                    e = {**e, "demand_identity_alias": matched_alias}
                    alias_key = (
                        str(matched_item.section_id or ""), matched_item.section_name,
                        matched_item.subject_code, matched_alias,
                    )
                    alias_counts[alias_key] = alias_counts.get(alias_key, 0) + 1
                matched_item.assigned_slots.append(e)

        # Compute unscheduled periods and discrepancies
        total_raw = sum(it.raw_required_periods for it in self.items)
        total_norm = sum(it.normalized_solver_demand for it in self.items)
        total_assigned = 0
        total_excess = 0
        total_valid_covered = 0
        total_unscheduled = 0
        unexplained_reductions = 0
        discrepancies: List[Dict[str, Any]] = []

        sec_summaries: Dict[str, SectionDemandSummary] = {}

        for it in self.items:
            it.valid_covered_periods = min(it.assigned_periods, it.normalized_solver_demand)
            it.excess_periods = max(0, it.assigned_periods - it.normalized_solver_demand)
            it.unscheduled_periods = max(0, it.normalized_solver_demand - it.valid_covered_periods)
            total_valid_covered += it.valid_covered_periods
            total_assigned += it.valid_covered_periods
            total_excess += it.excess_periods
            total_unscheduled += it.unscheduled_periods

            if it.normalized_solver_demand < it.raw_required_periods:
                # Legitimate reductions: HC-14 3rd/4th yr library (0), joint class deduplication
                if not (it.activity_type == "LIB" and it.year_level in (3, 4)):
                    unexplained_reductions += (it.raw_required_periods - it.normalized_solver_demand)

            if it.unscheduled_periods > 0:
                discrepancies.append({
                    "section": it.section_name,
                    "section_id": it.section_id,
                    "year_level": it.year_level,
                    "subject_code": it.subject_code,
                    "subject_name": it.subject_name,
                    "activity_type": it.activity_type,
                    "demanded": it.normalized_solver_demand,
                    "assigned": it.assigned_periods,
                    "valid_covered": it.valid_covered_periods,
                    "unscheduled": it.unscheduled_periods,
                    "completion_rate": it.completion_rate,
                    "reason": it.normalization_reason,
                })
            if it.excess_periods > 0:
                discrepancies.append({
                    "section": it.section_name,
                    "section_id": it.section_id,
                    "subject_code": it.subject_code,
                    "activity_type": it.activity_type,
                    "excess": it.excess_periods,
                    "reason": "candidate exceeds exact mandatory demand",
                })

            # Aggregate by stable section identity. Labels remain descriptive
            # output and may legitimately repeat.
            section_key = self._section_identity_key(it.section_id, it.section_name)
            if section_key not in sec_summaries:
                expected_quota = int(getattr(it, "expected_weekly_quota", 0) or 0)
                sec_summaries[section_key] = SectionDemandSummary(
                    section_name=it.section_name,
                    section_id=it.section_id,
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
            summ = sec_summaries[section_key]
            summ.raw_periods_needed += it.raw_required_periods
            summ.normalized_solver_demand += it.normalized_solver_demand
            summ.assigned_periods += it.assigned_periods
            summ.unscheduled_periods += it.unscheduled_periods
            summ.items.append(it)

        # Check section quota compliance
        complete_secs = 0
        incomplete_secs = 0
        for summ in sec_summaries.values():
            summ.is_complete = (summ.unscheduled_periods == 0 and all(
                item.excess_periods == 0
                and item.duplicate_periods == 0
                and (
                    item.normalized_solver_demand >= item.raw_required_periods
                    or (item.activity_type == "LIB" and item.year_level in (3, 4))
                )
                for item in summ.items if item.is_mandatory
            ))
            if summ.is_complete:
                complete_secs += 1
            else:
                incomplete_secs += 1
            summ.is_quota_compliant = (summ.assigned_periods == summ.normalized_solver_demand)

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
        discrepancies.extend(unmapped_findings)
        is_complete = (total_norm > 0 and bool(sec_summaries) and total_unscheduled == 0
                       and total_excess == 0 and unmapped_count == 0 and duplicate_count == 0
                       and unexplained_reductions == 0)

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
            total_candidate_assignment_periods=candidate_count,
            total_valid_covered_periods=total_valid_covered,
            total_excess_periods=total_excess,
            total_unmapped_periods=unmapped_count,
            total_duplicate_periods=duplicate_count,
            total_exempt_periods=exempt_count,
            identity_alias_matches=[
                {"section_id": section_id or None, "section": section, "subject_code": code,
                 "alias": alias, "periods": periods}
                for (section_id, section, code, alias), periods in sorted(alias_counts.items())
            ],
        )
