import re
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Dict, Any, Set, Tuple, Optional, Sequence
import sys
import os
_parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_root_dir = os.path.dirname(_parent_dir)
for p in (_parent_dir, _root_dir):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.bitset_engine import FastScheduleRegistry, BitsetTimetable
    from backend.solver.soft_objective_metrics import collect_soft_objective_metrics
except ImportError:
    try:
        from solver.constraints import ConstraintRules
        from solver.bitset_engine import FastScheduleRegistry, BitsetTimetable
        from solver.soft_objective_metrics import collect_soft_objective_metrics
    except ImportError:
        from constraints import ConstraintRules
        from bitset_engine import FastScheduleRegistry, BitsetTimetable
        from soft_objective_metrics import collect_soft_objective_metrics




HARD_VIOLATION_COUNT_SEMANTICS = "SUM_OF_RULE_LEVEL_COUNTS_NOT_DEDUPLICATED"
ROOM_DEFERRED_HARD_RULE_CODES = frozenset({"HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS"})


def _hard_rules_are_acceptable(hard_rules: list[dict[str, Any]], *, rooms_deferred: bool) -> bool:
    """Accept only explicit room-bound deferrals in the class-only draft mode."""
    return all(
        rule.get("status") in ("PASS", "NOT_APPLICABLE")
        or (
            rooms_deferred
            and rule.get("code") in ROOM_DEFERRED_HARD_RULE_CODES
            and rule.get("status") == "DEFERRED"
        )
        for rule in hard_rules
    )


def _year_from_section_id(sid: Any) -> Optional[int]:
    """Extract academic year (2, 3, or 4) from a section name using exact Roman numeral boundaries."""
    if not sid:
        return None
    text = str(sid).strip().upper()
    m = re.search(r"(?:^|[^A-Z])(IV|III|II)(?:$|[^A-Z])", text)
    if not m:
        return None
    return {"II": 2, "III": 3, "IV": 4}.get(m.group(1))


def faculty_identity_key(raw: Any) -> str:
    """
    Collapses a raw faculty name into a canonical identity key.

    HC-02 (faculty double-booking) must treat "DR. P. KALPANA", "DR. P. Kalpana"
    and "Dr.P.Kalpana" as the same human being. Grouping on the raw string lets a
    genuine double-booking pass validation whenever the two rows spell the name
    differently, so every faculty index in this module keys on this function.
    Display strings keep their original spelling.
    """
    if not raw:
        return ""
    key = re.sub(r"[^A-Z0-9]", "", str(raw).upper())
    if key in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "", "VIRTUAL") or key.startswith("MENTOR") or key.startswith("FACULTY"):
        return ""
    # Pure numeric strings (e.g. 418, 514, 606, 607) are room numbers erroneously in faculty fields
    if key.isdigit():
        return ""
    # Generic room keywords mistakenly placed in faculty fields; VFSTR wing/section
    # prefixes are gated behind ENABLE_LEGACY_VFSTR_ROOM_ALIASES.
    if any(key.startswith(p) for p in ("ROOM", "HALL")) and any(c.isdigit() for c in key):
        return ""
    if os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true":
        if any(key.startswith(p) for p in ("NB", "AFTF", "AFF", "NBL", "LIBLAB")) and any(c.isdigit() for c in key):
            return ""
        if any(key.startswith(p) for p in ("IIAIML", "IIIAIML", "IVAIML", "IICS", "IIICS", "IVCS", "IIDS", "IIIDS", "IVDS", "IICSBS", "IIICSBS", "IVCSBS", "IIIOT", "IIIIOT", "IVIOT", "IBS", "IIBS", "IMSC", "IIMTECH")):
            return ""
    return key


@dataclass
class ClashDetail:
    clash_type: str  # "ROOM" | "FACULTY" | "STUDENT" | "BREAK"
    day: str
    period: int
    key: str  # room code, faculty name, or section name
    section_a: str
    subject_a: str
    section_b: str
    subject_b: str
    message: str
    # False for informational rows (joint-section teaching), which are reported
    # for transparency but are not hard-constraint violations.
    is_violation: bool = True
    section_a_id: Optional[int] = None
    section_b_id: Optional[int] = None

    def __init__(
        self,
        clash_type: str,
        day: str,
        period: int,
        key: str,
        section_a: str,
        subject_a: str,
        section_b: str,
        subject_b: str,
        message: str,
        is_violation: bool = True,
        section_a_id: Optional[int] = None,
        section_b_id: Optional[int] = None,
    ):
        self.clash_type = clash_type
        self.day = day
        self.period = period
        self.key = key
        self.section_a = section_a
        self.subject_a = subject_a
        self.section_b = section_b
        self.subject_b = subject_b
        self.message = message
        self.is_violation = is_violation
        self.section_a_id = section_a_id
        self.section_b_id = section_b_id


@dataclass
class ClashReport:
    room_clashes: int = 0
    physical_room_clashes: int = 0
    joint_section_slots: int = 0
    faculty_clashes: int = 0
    student_clashes: int = 0
    break_clashes: int = 0
    capacity_clashes: int = 0
    capacity_evaluated_items: int = 0
    capacity_unevaluated_items: int = 0
    room_type_clashes: int = 0
    lab_continuity_clashes: int = 0
    special_slot_clashes: int = 0
    leadership_morning_clashes: int = 0
    lab_start_period_clashes: int = 0
    faculty_consecutive_clashes: int = 0
    hc10_protection_clashes: int = 0
    total_hard_violations: int = 0
    custom_rule_violations: int = 0
    custom_rule_unevaluated_items: int = 0
    custom_rule_evidence: List[Dict[str, Any]] = field(default_factory=list)
    candidate_coordinate_unevaluated_items: int = 0
    candidate_coordinate_details: List[Dict[str, Any]] = field(default_factory=list)
    details: List[ClashDetail] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return (
            self.total_hard_violations == 0
            and self.custom_rule_unevaluated_items == 0
            and self.candidate_coordinate_unevaluated_items == 0
        )


CHECKER_MORNING_PERIODS = (1, 2, 3, 4, 5)


class ConflictChecker:
    """
    High-performance conflict analysis engine.
    Analyzes timetable entries to detect HC-01 (Room), HC-02 (Faculty), HC-03 (Student/Section), and HC-07 (Break) conflicts.
    """

    IGNORED_ROOM_CODES: Set[str] = ConstraintRules.IGNORED_ROOM_CODES
    _LEGACY_DAYS: Set[str] = {"MON", "TUE", "WED", "THU", "FRI", "SAT"}
    _ALL_DAYS: Set[str] = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
    _DAY_ALIASES = {
        "MON": "MON", "MONDAY": "MON",
        "TUE": "TUE", "TUES": "TUE", "TUESDAY": "TUE",
        "WED": "WED", "WEDNESDAY": "WED",
        "THU": "THU", "THUR": "THU", "THURS": "THU", "THURSDAY": "THU",
        "FRI": "FRI", "FRIDAY": "FRI",
        "SAT": "SAT", "SATURDAY": "SAT",
        "SUN": "SUN", "SUNDAY": "SUN",
    }

    def __init__(
        self,
        *,
        operating_days: Optional[Sequence[str]] = None,
        max_period: Optional[int] = None,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        allow_dynamic_calendar: bool = False,
    ) -> None:
        self.allow_dynamic_calendar = bool(
            allow_dynamic_calendar
            or operating_days is not None
            or max_period is not None
            or time_slots is not None
        )
        self._topology = None
        self._calendar_slots_by_id: Dict[str, Dict[str, Any]] = {}
        self._ambiguous_calendar_slot_ids: Set[str] = set()
        self._calendar_slots_by_coordinate: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
        self._calendar_shifts: Set[str] = set()
        if time_slots is not None:
            for row in time_slots:
                if not isinstance(row, dict):
                    continue
                shift = str(row.get("shift_id") or row.get("shift_code") or "REGULAR").strip().upper()
                day = self._DAY_ALIASES.get(str(row.get("day") or "").strip().upper(), str(row.get("day") or "").strip().upper()[:3])
                period = row.get("period")
                if shift:
                    self._calendar_shifts.add(shift)
                raw_id = row.get("id")
                if raw_id is not None:
                    slot_key = str(raw_id)
                    if slot_key in self._calendar_slots_by_id:
                        self._ambiguous_calendar_slot_ids.add(slot_key)
                    else:
                        self._calendar_slots_by_id[slot_key] = row
                if (shift and day and isinstance(period, int) and not isinstance(period, bool)
                        and period > 0 and not row.get("is_blocked", False)):
                    self._calendar_slots_by_coordinate[(shift, day, period)] = row
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
            self._topology = TimeGridTopology.from_time_slots(time_slots, working_days=operating_days)
            self.operating_days: Tuple[str, ...] = self._topology.operating_days
            self.max_period: int = int(max_period or self._topology.max_period)
        elif operating_days is not None or max_period is not None or allow_dynamic_calendar:
            self.operating_days = (
                tuple(self._DAY_ALIASES.get(str(d).strip().upper(), str(d).strip().upper()[:3]) for d in operating_days)
                if operating_days
                else ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
            )
            self.max_period = int(max_period or 16)
        else:
            self.operating_days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            self.max_period = 8

    @staticmethod
    def _get_attr(slot: Any, key: str, default: Any = None) -> Any:
        if isinstance(slot, dict):
            val = slot.get(key)
            return val if val is not None else default
        return getattr(slot, key, default)

    @classmethod
    def _section_record_id(cls, slot: Any) -> Optional[int]:
        """Return the stable persisted section ID when the candidate carries one."""
        for key in ("section_record_id", "section_id"):
            raw = cls._get_attr(slot, key)
            if isinstance(raw, bool) or raw is None:
                continue
            if isinstance(raw, int) and raw > 0:
                return raw
            if key == "section_record_id" and isinstance(raw, str) and re.fullmatch(r"\d+", raw.strip()):
                parsed = int(raw.strip())
                if parsed > 0:
                    return parsed
        return None

    @classmethod
    def _hc09_participation_index(cls, values: Any) -> Tuple[Set[int], Set[str]]:
        """Separate stable section IDs from legacy display-name references."""
        if values is None:
            return set(), set()
        if isinstance(values, (str, int)) and not isinstance(values, bool):
            values = [values]
        if not isinstance(values, (list, tuple, set, frozenset)):
            return set(), set()
        section_ids: Set[int] = set()
        section_names: Set[str] = set()
        for value in values:
            if isinstance(value, bool) or value is None:
                continue
            section_id: Optional[int] = None
            if isinstance(value, int) and value > 0:
                section_id = value
            elif isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
                parsed = int(value.strip())
                if parsed > 0:
                    section_id = parsed
            if section_id is not None:
                section_ids.add(section_id)
            else:
                normalized_name = ConstraintRules.normalize_string(value)
                if normalized_name:
                    section_names.add(normalized_name)
        return section_ids, section_names

    @classmethod
    def _section_has_hc09_enrollment(
        cls,
        slot: Any,
        participant_index: Tuple[Set[int], Set[str]],
    ) -> bool:
        """Match stable candidate IDs first; use names only for legacy scopes."""
        participant_ids, participant_names = participant_index
        candidate_id = cls._section_record_id(slot)
        if candidate_id is not None and participant_ids:
            return candidate_id in participant_ids
        candidate_name = (
            cls._get_attr(slot, "section")
            or cls._get_attr(slot, "section_name")
            or (cls._get_attr(slot, "section_id") if candidate_id is None else None)
        )
        normalized_name = ConstraintRules.normalize_string(candidate_name)
        return bool(normalized_name and normalized_name in participant_names)

    @classmethod
    def _section_identity_key(cls, slot: Any) -> str:
        """Prefer tenant-scoped record identity; retain names for legacy rows."""
        section_record_id = cls._section_record_id(slot)
        if section_record_id is not None:
            return f"ID:{section_record_id}"
        raw_name = cls._get_attr(slot, "section") or cls._get_attr(slot, "section_name")
        if raw_name is None or not str(raw_name).strip():
            raw_name = cls._get_attr(slot, "section_id")
        normalized = str(raw_name or "").strip().upper()
        return f"NAME:{normalized}" if normalized else ""

    @classmethod
    def _section_diagnostic_label(cls, slot: Any) -> str:
        label = str(
            cls._get_attr(slot, "section")
            or cls._get_attr(slot, "section_name")
            or cls._get_attr(slot, "section_id")
            or ""
        ).strip()
        section_id = cls._section_record_id(slot)
        return f"{label} [section id {section_id}]" if label and section_id is not None else label

    @staticmethod
    def _clock_minutes(value: Any) -> Optional[int]:
        if isinstance(value, int) and not isinstance(value, bool):
            return value if 0 <= value < 24 * 60 else None
        if hasattr(value, "hour") and hasattr(value, "minute"):
            try:
                return int(value.hour) * 60 + int(value.minute)
            except (TypeError, ValueError, OverflowError):
                return None
        if not isinstance(value, str):
            return None
        match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?\s*", value)
        if not match:
            return None
        hour, minute = int(match.group(1)), int(match.group(2))
        if hour > 23 or minute > 59:
            return None
        return hour * 60 + minute

    @staticmethod
    def _clock_intervals_overlap(left: Sequence[Tuple[int, int]], right: Sequence[Tuple[int, int]]) -> bool:
        return any(max(left_start, right_start) < min(left_end, right_end)
                   for left_start, left_end in left
                   for right_start, right_end in right)

    @classmethod
    def _normalize_candidate_coordinates(
        cls,
        slot: Any,
        *,
        allowed_days: Optional[Set[str]] = None,
        max_period: int = 8,
        dynamic_mode: bool = False,
    ) -> Tuple[Optional[str], Optional[int], List[str]]:
        """Validate coordinates needed for independent temporal/resource checks."""
        raw_period = cls._get_attr(slot, "period", None)
        period: Optional[int] = None
        if isinstance(raw_period, bool):
            period_error = "boolean_period"
        elif isinstance(raw_period, int):
            period = raw_period
            period_error = ""
        elif isinstance(raw_period, float) and raw_period.is_integer():
            period = int(raw_period)
            period_error = ""
        elif isinstance(raw_period, str) and re.fullmatch(r"[+-]?\d+", raw_period.strip()):
            period = int(raw_period.strip())
            period_error = ""
        else:
            period_error = "missing_period" if raw_period is None else "invalid_period_type_or_value"

        eff_days = allowed_days if allowed_days is not None else cls._LEGACY_DAYS
        reasons: List[str] = []
        if period_error:
            reasons.append(period_error)
        elif period is None or not 1 <= period <= max_period:
            reasons.append(
                "period_outside_supported_calendar"
                if dynamic_mode
                else "period_outside_supported_mon_sat_p1_p8_calendar"
            )

        raw_day = cls._get_attr(slot, "day", None)
        day_token = ConstraintRules.normalize_string(str(raw_day)) if raw_day is not None else ""
        day = cls._DAY_ALIASES.get(day_token)
        if not day or day not in eff_days:
            if not day_token:
                reasons.append("missing_day")
            else:
                reasons.append(
                    "day_outside_supported_calendar"
                    if dynamic_mode
                    else "day_outside_supported_mon_sat_calendar"
                )
        return day, period, reasons

    def detect_conflicts(self, parsed_result: Any, check_extended_rules: bool = False, context: Dict[str, Any] | None = None) -> ClashReport:
        """Alias for detect() for backwards and test compatibility."""
        return self.detect(parsed_result, check_extended_rules=check_extended_rules, context=context)

    def detect(self, parsed_result: Any, check_extended_rules: bool = False, context: Dict[str, Any] | None = None) -> ClashReport:
        """
        Runs comprehensive hard constraint conflict detection across all slots.
        Returns a detailed ClashReport with counts and individual clash records.
        """
        report = ClashReport()
        slots: List[Any] = getattr(parsed_result, "raw_entries", parsed_result)
        if not isinstance(slots, list):
            report.candidate_coordinate_unevaluated_items = 1
            report.candidate_coordinate_details.append({
                "entry_index": None,
                "entry_id": None,
                "reasons": ["candidate_entries_not_a_list"],
            })
            return report
        # Index raw master records once. A candidate cannot override their seat counts.
        rooms_by_id, rooms_by_code = {}, {}
        for record in (context or {}).get("rooms") or ():
            if isinstance(record, dict):
                if record.get("id") is not None:
                    rooms_by_id[str(record["id"])] = record
                code = ConstraintRules.canonical_room_code(str(record.get("code") or record.get("room_code") or ""))
                if code:
                    rooms_by_code[code] = record
        sections_by_id, sections_by_name = {}, {}
        for record in (context or {}).get("sections") or ():
            if isinstance(record, dict):
                if record.get("id") is not None:
                    sections_by_id[str(record["id"])] = record
                name = str(record.get("name") or "").strip().upper()
                if name:
                    sections_by_name[name] = record

        def capacity_value(source, keys):
            for key in keys:
                value = self._get_attr(source, key)
                if value is None:
                    continue
                if isinstance(value, str) and value.strip().isdecimal():
                    try:
                        value = int(value)
                    except ValueError:
                        return None
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
                return value if type(value) is int and value >= 0 else None
            return None

        hc09_participant_index = self._hc09_participation_index(
            (context or {}).get("minors_honors_participating_sections", [])
        )
        approved_policy_snapshot = (context or {}).get("approved_policy_snapshot")
        approved_policy_context_valid = False
        if approved_policy_snapshot is not None:
            try:
                from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot as _SnapCanon
            except ImportError:
                _SnapCanon = None  # type: ignore[assignment]
            try:
                from backend.app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot as _SnapBackend
            except ImportError:
                _SnapBackend = None  # type: ignore[assignment]
            _snap_types = tuple(t for t in (_SnapCanon, _SnapBackend) if t is not None)
            candidate_tenants = set()
            candidate_years = set()
            complete_scope_identity = True
            for candidate in slots:
                raw_tenant = self._get_attr(candidate, "institution_id")
                raw_year = self._get_attr(candidate, "academic_year_id")
                try:
                    candidate_tenants.add(int(raw_tenant))
                    candidate_years.add(int(raw_year))
                except (TypeError, ValueError):
                    complete_scope_identity = False
                    break
            approved_policy_context_valid = (
                bool(_snap_types)
                and isinstance(approved_policy_snapshot, _snap_types)
                and bool(approved_policy_snapshot.policy_sha256)
                and complete_scope_identity
                and candidate_tenants == {approved_policy_snapshot.institution_id}
                and candidate_years == {approved_policy_snapshot.academic_year_id}
            )

        def approved_policy_for_detection(topic: str) -> Optional[Dict[str, Any]]:
            if not approved_policy_context_valid or approved_policy_snapshot is None:
                return None
            return approved_policy_snapshot.get(topic)

        def policy_authorizes_joint_pair(slot_a: Any, slot_b: Any, room_code: str) -> bool:
            """Only exact, digest-bound P02 TAS identities can excuse a clash."""
            snapshot = (context or {}).get("approved_policy_snapshot")
            if snapshot is None:
                return False
            from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
            if not isinstance(snapshot, ApprovedAcademicPolicySnapshot) or not snapshot.policy_sha256:
                return False
            try:
                if ({int(self._get_attr(slot_a, "institution_id")), int(self._get_attr(slot_b, "institution_id"))}
                        != {snapshot.institution_id}
                        or {int(self._get_attr(slot_a, "academic_year_id")), int(self._get_attr(slot_b, "academic_year_id"))}
                        != {snapshot.academic_year_id}):
                    return False
                section_a = int(self._get_attr(slot_a, "section_record_id") or self._get_attr(slot_a, "section_id"))
                section_b = int(self._get_attr(slot_b, "section_record_id") or self._get_attr(slot_b, "section_id"))
            except (TypeError, ValueError):
                return False
            code_a = str(self._get_attr(slot_a, "subject_code", "") or self._get_attr(slot_a, "subject", "")).strip().upper()
            code_b = str(self._get_attr(slot_b, "subject_code", "") or self._get_attr(slot_b, "subject", "")).strip().upper()
            for suffix in ("(L)", "(T)", "(P)"):
                if code_a.endswith(suffix):
                    code_a = code_a[:-len(suffix)].strip()
                if code_b.endswith(suffix):
                    code_b = code_b[:-len(suffix)].strip()
            type_a = str(self._get_attr(slot_a, "subject_type", "") or self._get_attr(slot_a, "type", "")).strip().upper()
            type_b = str(self._get_attr(slot_b, "subject_type", "") or self._get_attr(slot_b, "type", "")).strip().upper()
            tas_record = snapshot.get("TAS")
            params = tas_record.get("parameters", {}) if tas_record else {}
            for requirement in params.get("required_joint_sessions", []):
                members = requirement.get("section_ids", [])
                if (section_a != section_b and section_a in members and section_b in members
                        and code_a == code_b == requirement.get("subject_code")
                        and type_a == type_b == requirement.get("component_type")
                        and (not requirement.get("room_code")
                             or ConstraintRules.canonical_room_code(room_code)
                             == ConstraintRules.canonical_room_code(requirement["room_code"]))):
                    return True
            return False

        def solver_binding_authorizes_joint_pair(slot_a: Any, slot_b: Any, room_code: str) -> bool:
            """Recognize only CP-SAT-validated exact TAS bindings during its post-solve gate."""
            try:
                section_a = int(self._get_attr(slot_a, "section_record_id") or self._get_attr(slot_a, "section_id"))
                section_b = int(self._get_attr(slot_b, "section_record_id") or self._get_attr(slot_b, "section_id"))
            except (TypeError, ValueError):
                return False
            if section_a == section_b:
                return False
            def base_code(slot: Any) -> str:
                code = str(self._get_attr(slot, "subject_code", "") or self._get_attr(slot, "subject", "")).strip().upper()
                for suffix in ("(L)", "(T)", "(P)"):
                    if code.endswith(suffix):
                        code = code[:-len(suffix)].strip()
                return code
            code_a, code_b = base_code(slot_a), base_code(slot_b)
            type_a = str(self._get_attr(slot_a, "subject_type", "") or self._get_attr(slot_a, "type", "")).strip().upper()
            type_b = str(self._get_attr(slot_b, "subject_type", "") or self._get_attr(slot_b, "type", "")).strip().upper()
            room_key = ConstraintRules.canonical_room_code(room_code)
            for group in (context or {}).get("verified_solver_combined_groups", []):
                if not isinstance(group, dict) or group.get("policy_exact_binding") is not True:
                    continue
                members = group.get("section_ids")
                exact_ids = group.get("subject_ids_by_section")
                capacity = group.get("capacity_needed")
                shared_faculty_id = group.get("shared_faculty_id")
                if (not isinstance(members, list) or section_a not in members or section_b not in members
                        or not isinstance(exact_ids, dict) or type(capacity) is not int or capacity < 1
                        or type(shared_faculty_id) is not int or shared_faculty_id < 1):
                    continue
                code = str(group.get("subject_code") or "").strip().upper()
                component = str(group.get("component_type") or "").strip().upper()
                if not code or code_a != code_b or code_a != code or type_a != type_b or type_a != component:
                    continue
                if exact_ids.get(str(section_a)) != self._get_attr(slot_a, "subject_id"):
                    continue
                if exact_ids.get(str(section_b)) != self._get_attr(slot_b, "subject_id"):
                    continue
                if not (context or {}).get("rooms_deferred"):
                    if not room_key:
                        continue
                    if group.get("room_id") and room_key != ConstraintRules.canonical_room_code(str(group["room_id"])):
                        continue
                def assigned_faculty_ids(slot: Any) -> set[int]:
                    raw_ids = self._get_attr(slot, "faculty_ids")
                    if raw_ids is None:
                        raw_ids = self._get_attr(slot, "faculty_id")
                    if raw_ids is None:
                        raw_ids = self._get_attr(slot, "faculty")
                    values = raw_ids if isinstance(raw_ids, (list, tuple, set)) else [raw_ids]
                    result: set[int] = set()
                    for value in values:
                        if isinstance(value, bool):
                            continue
                        try:
                            faculty_id = int(value)
                        except (TypeError, ValueError, OverflowError):
                            continue
                        if faculty_id > 0 and str(value).strip() == str(faculty_id):
                            result.add(faculty_id)
                    return result

                if (shared_faculty_id not in assigned_faculty_ids(slot_a)
                        or shared_faculty_id not in assigned_faculty_ids(slot_b)):
                    continue
                enrollments = [
                    self._get_attr(slot_a, "student_count", self._get_attr(slot_a, "section_strength")),
                    self._get_attr(slot_b, "student_count", self._get_attr(slot_b, "section_strength")),
                ]
                if any(type(enrollment) is not int or enrollment < 1 for enrollment in enrollments):
                    continue
                if capacity < sum(enrollments):
                    continue
                capacities = [self._get_attr(slot_a, "room_capacity"), self._get_attr(slot_b, "room_capacity")]
                if not (context or {}).get("rooms_deferred") and any(
                    type(value) is not int or value < capacity for value in capacities
                ):
                    continue
                return True
            return False

        ctx_days = (context or {}).get("operating_days")
        ctx_max_period = (context or {}).get("max_period")
        ctx_time_slots = (context or {}).get("time_slots")
        ctx_dynamic = bool((context or {}).get("allow_dynamic_calendar", False))

        eff_topology = self._topology
        if ctx_time_slots is not None:
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
            eff_topology = TimeGridTopology.from_time_slots(ctx_time_slots, working_days=ctx_days)

        eff_dynamic = bool(self.allow_dynamic_calendar or ctx_dynamic or ctx_days is not None or ctx_max_period is not None or ctx_time_slots is not None)
        calendar_slots_by_id = dict(self._calendar_slots_by_id)
        ambiguous_calendar_slot_ids = set(self._ambiguous_calendar_slot_ids)
        calendar_slots_by_coordinate = dict(self._calendar_slots_by_coordinate)
        calendar_shifts = set(self._calendar_shifts)
        if isinstance(ctx_time_slots, (list, tuple)):
            calendar_slots_by_id = {}
            ambiguous_calendar_slot_ids = set()
            calendar_slots_by_coordinate = {}
            calendar_shifts = set()
            for calendar_row in ctx_time_slots:
                if not isinstance(calendar_row, dict):
                    continue
                shift = str(calendar_row.get("shift_id") or calendar_row.get("shift_code") or "REGULAR").strip().upper()
                raw_day = str(calendar_row.get("day") or "").strip().upper()
                day = self._DAY_ALIASES.get(raw_day, raw_day[:3])
                raw_period = calendar_row.get("period")
                if shift:
                    calendar_shifts.add(shift)
                if calendar_row.get("id") is not None:
                    slot_key = str(calendar_row["id"])
                    if slot_key in calendar_slots_by_id:
                        ambiguous_calendar_slot_ids.add(slot_key)
                    else:
                        calendar_slots_by_id[slot_key] = calendar_row
                if (shift and day and isinstance(raw_period, int) and not isinstance(raw_period, bool)
                        and raw_period > 0 and not calendar_row.get("is_blocked", False)):
                    calendar_slots_by_coordinate[(shift, day, raw_period)] = calendar_row
        candidate_shift_codes = {
            str(self._get_attr(candidate, "shift_code", "") or "").strip().upper()
            for candidate in slots
            if str(self._get_attr(candidate, "shift_code", "") or "").strip()
        }
        candidate_entry_index_by_identity = {id(candidate): index for index, candidate in enumerate(slots)}
        clock_overlap_validation = len(calendar_shifts) > 1 or len(candidate_shift_codes) > 1
        clock_intervals_by_candidate: Dict[int, List[Tuple[int, int]]] = {}
        clock_validation_recorded: Set[int] = set()
        clock_validation_failures = 0

        def record_clock_validation_gap(candidate: Any, reason: str) -> None:
            nonlocal clock_validation_failures
            candidate_key = id(candidate)
            if candidate_key in clock_validation_recorded:
                return
            clock_validation_recorded.add(candidate_key)
            clock_validation_failures += 1
            report.candidate_coordinate_unevaluated_items += 1
            report.candidate_coordinate_details.append({
                "entry_index": candidate_entry_index_by_identity.get(candidate_key),
                "entry_id": str(self._get_attr(candidate, "id")) if self._get_attr(candidate, "id") is not None else None,
                "section": str(self._get_attr(candidate, "section", "") or ""),
                "subject": str(self._get_attr(candidate, "subject_code", "") or self._get_attr(candidate, "subject", "") or ""),
                "raw_day": self._get_attr(candidate, "day"),
                "raw_period": self._get_attr(candidate, "period"),
                "reasons": [f"Cross-shift clock-overlap validation unavailable: {reason}"],
            })

        def resolve_clock_intervals(candidate: Any, day: str, period: int, span: int) -> Optional[List[Tuple[int, int]]]:
            raw_slot_id = self._get_attr(candidate, "time_slot_id", self._get_attr(candidate, "slot_id"))
            if raw_slot_id is None:
                record_clock_validation_gap(candidate, "candidate has no time_slot_id")
                return None
            slot_key = str(raw_slot_id)
            if slot_key in ambiguous_calendar_slot_ids or slot_key not in calendar_slots_by_id:
                record_clock_validation_gap(candidate, "time_slot_id is missing or ambiguous in the supplied calendar")
                return None
            base_row = calendar_slots_by_id[slot_key]
            base_shift = str(base_row.get("shift_id") or base_row.get("shift_code") or "REGULAR").strip().upper()
            requested_shift = str(self._get_attr(candidate, "shift_code", "") or "").strip().upper()
            if not requested_shift or requested_shift != base_shift:
                record_clock_validation_gap(candidate, "candidate shift_code does not match its persisted slot")
                return None
            base_day_raw = str(base_row.get("day") or "").strip().upper()
            base_day = self._DAY_ALIASES.get(base_day_raw, base_day_raw[:3])
            base_period = base_row.get("period")
            if base_day != day or base_period != period:
                record_clock_validation_gap(candidate, "candidate coordinates do not match its persisted slot")
                return None

            try:
                base_coordinate_span = int(base_row.get("coordinate_span") or 1)
            except (TypeError, ValueError):
                record_clock_validation_gap(candidate, "persisted slot has an invalid coordinate span")
                return None
            if base_coordinate_span > 1:
                if base_coordinate_span != max(1, span):
                    record_clock_validation_gap(
                        candidate,
                        "candidate span does not match the composite calendar coordinate",
                    )
                    return None
                start = self._clock_minutes(base_row.get("start_time") or base_row.get("start_minutes"))
                end = self._clock_minutes(base_row.get("end_time") or base_row.get("end_minutes"))
                if start is None or end is None or start >= end:
                    record_clock_validation_gap(candidate, "composite calendar coordinate has invalid clock bounds")
                    return None
                return [(start, end)]

            intervals: List[Tuple[int, int]] = []
            for occupied_period in range(period, period + max(1, span)):
                calendar_row = calendar_slots_by_coordinate.get((base_shift, day, occupied_period))
                if calendar_row is None:
                    record_clock_validation_gap(candidate, f"shift calendar has no teaching slot at {day} P{occupied_period}")
                    return None
                start = self._clock_minutes(calendar_row.get("start_time") or calendar_row.get("start_minutes"))
                end = self._clock_minutes(calendar_row.get("end_time") or calendar_row.get("end_minutes"))
                if start is None or end is None or start >= end:
                    record_clock_validation_gap(candidate, f"shift calendar has invalid clock bounds at {day} P{occupied_period}")
                    return None
                intervals.append((start, end))
            return intervals

        if eff_topology is not None:
            eff_allowed_days = set(eff_topology.operating_days)
            eff_max_period = int(ctx_max_period or eff_topology.max_period)
        elif eff_dynamic:
            eff_allowed_days = (
                {self._DAY_ALIASES.get(str(d).strip().upper(), str(d).strip().upper()[:3]) for d in ctx_days}
                if ctx_days
                else set(self.operating_days)
            )
            eff_max_period = int(ctx_max_period or self.max_period)
        else:
            eff_allowed_days = set(self._LEGACY_DAYS)
            eff_max_period = 8

        # Pre-scan valid slots so we know whether the input uses explicit per-period
        # projected rows (e.g. both MON P3 and MON P4 for a span=2 practical) or an
        # unexpanded multi-period session row carrying span_periods > 1.
        explicit_period_coords: Set[Tuple[str, int, str, str]] = set()
        for slot in slots:
            day_norm, period, coordinate_errors = self._normalize_candidate_coordinates(
                slot, allowed_days=eff_allowed_days, max_period=eff_max_period, dynamic_mode=eff_dynamic
            )
            if coordinate_errors or day_norm is None or period is None:
                continue
            sec_raw = self._section_identity_key(slot)
            sub_raw = str(self._get_attr(slot, "subject_code", "") or self._get_attr(slot, "subject", "") or "")
            explicit_period_coords.add((day_norm, period, sec_raw, ConstraintRules.normalize_string(sub_raw)))

        # Pre-indexed buckets for fast single-pass grouping
        room_map: Dict[Tuple[str, int, str], List[Any]] = {}
        faculty_map: Dict[Tuple[str, int, str], List[Any]] = {}
        faculty_display: Dict[Tuple[str, int, str], str] = {}
        section_map: Dict[Tuple[str, int, str], List[Any]] = {}
        section_display_by_identity: Dict[str, str] = {}
        position_valid_slots: List[Any] = []

        for entry_index, slot in enumerate(slots):
            day_norm, period, coordinate_errors = self._normalize_candidate_coordinates(
                slot, allowed_days=eff_allowed_days, max_period=eff_max_period, dynamic_mode=eff_dynamic
            )
            if coordinate_errors:
                report.candidate_coordinate_unevaluated_items += 1
                raw_day = self._get_attr(slot, "day", None)
                raw_period = self._get_attr(slot, "period", None)
                entry_id = self._get_attr(slot, "id", None)
                report.candidate_coordinate_details.append({
                    "entry_index": entry_index,
                    "entry_id": str(entry_id) if entry_id is not None else None,
                    "section": str(self._get_attr(slot, "section", "") or ""),
                    "subject": str(
                        self._get_attr(slot, "subject_code", "")
                        or self._get_attr(slot, "subject", "") or ""
                    ),
                    "raw_day": raw_day if raw_day is None or isinstance(raw_day, (str, int, float, bool)) else str(raw_day),
                    "raw_period": raw_period if raw_period is None or isinstance(raw_period, (str, int, float, bool)) else str(raw_period),
                    "reasons": coordinate_errors,
                })
                continue
            # The helper returns complete canonical coordinates when errors are empty.
            assert day_norm is not None and period is not None
            position_valid_slots.append(slot)

            section = str(self._get_attr(slot, "section", "") or "")
            norm_sec_key = self._section_identity_key(slot)
            if norm_sec_key:
                section_display_by_identity.setdefault(
                    norm_sec_key,
                    section or str(self._get_attr(slot, "section_name", "") or self._get_attr(slot, "section_id", "")),
                )
            subject_code = str(self._get_attr(slot, "subject_code", "") or self._get_attr(slot, "subject", "") or "")
            subject_type = str(
                self._get_attr(slot, "subject_type", "")
                or self._get_attr(slot, "type", "")
                or self._get_attr(slot, "entry_type", "")
                or ""
            ).strip().upper()
            code_norm = ConstraintRules.normalize_string(subject_code)

            raw_span = self._get_attr(slot, "span_periods", self._get_attr(slot, "spanPeriods", 1))
            try:
                span = max(1, min(4, int(raw_span))) if raw_span is not None and not isinstance(raw_span, bool) else 1
            except (TypeError, ValueError):
                span = 1

            has_explicit_sibling_row = span > 1 and (
                (day_norm, period + 1, norm_sec_key, code_norm) in explicit_period_coords
                or (day_norm, period - 1, norm_sec_key, code_norm) in explicit_period_coords
            )
            occupied_periods = (
                [period]
                if span == 1 or has_explicit_sibling_row
                else [p for p in range(period, min(eff_max_period, period + span - 1) + 1)]
            )

            if clock_overlap_validation:
                # Solver output may either project a multi-period lab into one
                # row per occupied period (each row retains the session span),
                # or represent the full session as one compact row. A projected
                # sibling row describes only its own clock interval; expanding
                # it again from that row misreads the final morning period as a
                # new cross-shift span into the evening calendar.
                clock_span = 1 if has_explicit_sibling_row else span
                resolved_intervals = resolve_clock_intervals(slot, day_norm, period, clock_span)
                if resolved_intervals is not None:
                    clock_intervals_by_candidate[id(slot)] = resolved_intervals

            if not has_explicit_sibling_row and period + span - 1 > eff_max_period:
                report.lab_continuity_clashes += 1
                report.details.append(
                    ClashDetail(
                        clash_type="LAB_CONTINUITY",
                        day=day_norm,
                        period=period,
                        key=code_norm,
                        section_a=section,
                        subject_a=subject_code,
                        section_b="N/A",
                        subject_b="N/A",
                        message=f"[SPAN_BOUNDS_CLASH] {day_norm} P{period} span={span} overflows Period-{eff_max_period} for {section}",
                    )
                )

            # ---------------------------------------------------------
            # 0. Check Break / Lunch Conflicts (HC-07)
            # ---------------------------------------------------------
            if ConstraintRules.is_constraint_active("HC-07"):
                candidate_labels = [
                    self._get_attr(slot, "slot_label", ""),
                    self._get_attr(slot, "subject_type", ""),
                    self._get_attr(slot, "type", ""),
                    self._get_attr(slot, "subject_code", ""),
                    self._get_attr(slot, "subject", ""),
                ]
                for occ_p in occupied_periods:
                    is_break = any(
                        ConstraintRules.is_break_slot(occ_p, str(lbl))
                        for lbl in candidate_labels
                        if lbl
                    )
                    if is_break:
                        report.break_clashes += 1
                        report.details.append(
                            ClashDetail(
                                clash_type="BREAK",
                                day=day_norm,
                                period=occ_p,
                                key="BREAK_SLOT",
                                section_a=section,
                                subject_a=subject_code,
                                section_b="N/A",
                                subject_b="N/A",
                                message=f"[BREAK_CLASH] {day_norm} Period-{occ_p} → {section} scheduled during break/lunch",
                            )
                        )

            # ---------------------------------------------------------
            # Extended Rule Checking (HC-05, HC-06, HC-09, HC-10)
            # ---------------------------------------------------------
            room_value = self._get_attr(slot, "room", "")
            room_code_value = (
                self._get_attr(room_value, "code")
                or self._get_attr(slot, "room_code")
                or room_value
            )
            room_code = ConstraintRules.canonical_room_code(str(room_code_value or ""))
            raw_rid = self._get_attr(slot, "room_id")
            room_master = rooms_by_id.get(str(raw_rid)) if raw_rid is not None else rooms_by_code.get(room_code)
            master_code = ConstraintRules.canonical_room_code(str(
                (room_master or {}).get("code") or (room_master or {}).get("room_code") or ""
            ))
            if ConstraintRules.is_constraint_active("HC-05") and "VIRTUAL" not in (master_code or room_code):
                raw_sid = self._get_attr(slot, "section_record_id") or self._get_attr(slot, "section_id")
                section_master = (
                    sections_by_id.get(str(raw_sid)) if raw_sid is not None
                    else sections_by_name.get(section.strip().upper())
                )
                if section_master is None and isinstance(raw_sid, str) and not raw_sid.strip().isdecimal():
                    section_master = sections_by_name.get(raw_sid.strip().upper())
                room_capacity = (
                    capacity_value(room_master or {}, ("capacity",))
                    if rooms_by_code or rooms_by_id else capacity_value(slot, ("room_capacity", "capacity"))
                )
                section_strength = (
                    capacity_value(section_master or {}, ("student_count", "strength"))
                    if sections_by_id or sections_by_name
                    else capacity_value(slot, ("section_strength", "student_count", "strength"))
                )
                if master_code and room_code and master_code != room_code and room_code != str(raw_rid):
                    room_capacity = None
                room_code = master_code or room_code
                if room_capacity is None or not section_strength or not room_code:
                    report.capacity_unevaluated_items += 1
                else:
                    eff_strength = section_strength
                    if subject_type == "P":
                        try:
                            from app.services.constraint_context_service import ConstraintContextService
                            ctx_sub_profs = (context or {}).get("subject_profiles") or ConstraintContextService.get_subject_profiles()
                            ctx_batches = (context or {}).get("section_batches") or ConstraintContextService.get_section_batches()
                        except Exception:
                            ctx_sub_profs = (context or {}).get("subject_profiles") or {}
                            ctx_batches = (context or {}).get("section_batches") or {}
                        raw_sub_id = self._get_attr(slot, "_raw_subject_id") or self._get_attr(slot, "subject_id")
                        raw_sec_id = (section_master or {}).get("id", raw_sid)
                        sub_prof = None
                        for sk in (raw_sub_id, str(raw_sub_id) if raw_sub_id is not None else None, code_norm):
                            if sk is not None and sk in ctx_sub_profs:
                                sub_prof = ctx_sub_profs[sk]
                                break
                        if isinstance(sub_prof, dict) and sub_prof.get("lab_batch_required"):
                            sec_batch_list = None
                            has_batch_data = False
                            for seck in (raw_sec_id, str(raw_sec_id) if raw_sec_id is not None else None, norm_sec_key, section):
                                if seck is not None and seck in ctx_batches:
                                    has_batch_data = True
                                    sec_batch_list = ctx_batches[seck]
                                    break
                            if has_batch_data:
                                counts = (
                                    [capacity_value(b, ("student_count",)) for b in sec_batch_list]
                                    if isinstance(sec_batch_list, list) else []
                                )
                                eff_strength = max(counts) if counts and all(counts) else None
                            else:
                                eff_strength = (section_strength + 1) // 2
                    if eff_strength is None:
                        report.capacity_unevaluated_items += 1
                    else:
                        report.capacity_evaluated_items += 1
                    if eff_strength is not None and not ConstraintRules.check_room_capacity_fit(room_capacity, eff_strength):
                        report.capacity_clashes += 1
                        report.details.append(ClashDetail(
                            clash_type="CAPACITY", day=day_norm, period=period, key=room_code,
                            section_a=section, subject_a=subject_code, section_b="", subject_b="",
                            message=f"[CAPACITY] {section} has {eff_strength} students (effective) but room {room_code} has {room_capacity} seats.",
                        ))
            if check_extended_rules:
                if ConstraintRules.is_constraint_active("HC-06"):
                    is_idp = subject_type == "IDP"
                    room_obj = self._get_attr(slot, "room", None)
                    raw_room_type = (
                        self._get_attr(slot, "room_type")
                        or self._get_attr(room_obj, "room_type")
                        or self._get_attr(room_obj, "type")
                        or (room_master or {}).get("room_type")
                        or (room_master or {}).get("type")
                    )
                    room_type = str(raw_room_type or "").strip().lower()
                    virtual_room = (
                        room_type in {"virtual", "virtual_room", "online", "external"}
                        or room_code in {"VIRTUAL", "VIRTUAL_LIBRARY", "AL/IL", "--"}
                        or "VIRTUAL" in str(room_code).upper()
                        or "__CLASS_ONLY__" in str(room_code)
                        or str(room_code).startswith("ROOM-PENDING")
                    )
                    if not room_type and not virtual_room:
                        lab_codes = {
                            ConstraintRules.canonical_room_code(value)
                            for value in ConstraintRules.get_lab_rooms()
                        }
                        classroom_codes = {
                            ConstraintRules.canonical_room_code(value)
                            for value in ConstraintRules.get_classroom_rooms()
                        }
                        if room_code in lab_codes:
                            room_type = "computer_lab"
                        elif room_code in classroom_codes:
                            room_type = "classroom"
                    room_is_lab = room_type in ConstraintRules.LAB_ROOM_TYPES
                    room_is_classroom = room_type in ConstraintRules.CLASSROOM_TYPES
                    practical = ConstraintRules.is_lab_subject(subject_code, subject_type)
                    tutorial = subject_type in {"T", "TUTORIAL"} or ConstraintRules.is_tutorial_subject(
                        subject_code, subject_type,
                    )
                    compatible = virtual_room
                    if not is_idp and not virtual_room:
                        if practical:
                            compatible = room_is_lab
                        elif tutorial:
                            compatible = room_is_classroom or (
                                room_is_lab and ConstraintRules.is_programming_tutorial(subject_code)
                            )
                        elif subject_type in {
                            "L", "THEORY", "LECTURE",
                            "MINORS", "HONORS", "M_H", "MINOR", "HONOR",
                            "COUNSELLING", "MENTORING",
                            "OE", "OPEN_ELECTIVE", "IKS", "NPTEL", "MOOC", "IIC",
                        }:
                            compatible = room_is_classroom
                        elif subject_type == "CRT":
                            compatible = room_is_classroom or room_is_lab
                        else:
                            compatible = False
                    deferred_unassigned = (
                        (context or {}).get("rooms_deferred") is True
                        and raw_rid is None and not room_code
                        and not self._get_attr(slot, "roomCode")
                        and self._get_attr(room_obj, "id") is None
                    )
                    if not is_idp and not compatible and not deferred_unassigned:
                        report.room_type_clashes += 1
                        report.details.append(
                            ClashDetail(
                                clash_type="ROOM_TYPE",
                                day=day_norm,
                                period=period,
                                key=room_code,
                                section_a=section,
                                subject_a=subject_code,
                                section_b="N/A",
                                subject_b="N/A",
                                message=(
                                    f"[ROOM_TYPE_CLASH] {subject_type or 'unknown'} subject {subject_code} "
                                    f"is incompatible with {room_type or 'unverified'} room {room_code}"
                                ),
                            )
                        )

                # HC-09 Special slots (Minors/Honors)
                if ConstraintRules.is_constraint_active("HC-09"):
                    def record_hc09_violation(protected_period: int) -> None:
                        report.special_slot_clashes += 1
                        report.details.append(ClashDetail(
                            clash_type="HC-09", day=day_norm, period=protected_period,
                            key=section, section_a=section, subject_a=subject_code,
                            section_b="N/A", subject_b="N/A",
                            message=f"[HC-09] Minors/Honors window conflict at {day_norm} P{protected_period}",
                        ))

                    minors_policy = approved_policy_for_detection("MINORS")
                    if approved_policy_context_valid:
                        if minors_policy and minors_policy.get("parameters", {}).get("applicable") is not False:
                            params = minors_policy.get("parameters", {})
                            protected_days = {
                                str(day).strip().upper()[:3]
                                for day in params.get("weekdays", [])
                                if isinstance(day, str) and day.strip()
                            }
                            protected_periods = {
                                period for period in params.get("periods", [])
                                if type(period) is int and period > 0
                            }
                            hc09_scope = str(
                                params.get("scope_mode")
                                or (context or {}).get("minors_honors_scope_mode")
                                or "global"
                            ).strip().lower()
                            code_upper = str(subject_code or "").strip().upper()
                            type_upper = str(subject_type or "").strip().upper()
                            is_minors_subject = (
                                "MINOR" in code_upper
                                or "HONOR" in code_upper
                                or code_upper.startswith(("22MH", "MH"))
                                or type_upper in {"MINORS", "HONORS", "M_H", "MINOR", "HONOR"}
                            )
                            section_has_minors = (
                                self._section_has_hc09_enrollment(slot, hc09_participant_index)
                                if hc09_scope == "section_enrollment"
                                else True
                            )
                            for occ_p in occupied_periods:
                                in_window = day_norm[:3].upper() in protected_days and occ_p in protected_periods
                                violates = (is_minors_subject and not in_window) or (
                                    not is_minors_subject
                                    and hc09_scope in {"global", "section_enrollment"}
                                    and section_has_minors
                                    and in_window
                                )
                                if violates:
                                    record_hc09_violation(occ_p)
                    elif not approved_policy_context_valid:
                        hc09_scope = str((context or {}).get("minors_honors_scope_mode") or "global")
                        section_has_minors = (
                            self._section_has_hc09_enrollment(slot, hc09_participant_index)
                            if hc09_scope == "section_enrollment"
                            else None
                        )
                        for occ_p in occupied_periods:
                            if not ConstraintRules.check_minors_honors_slot_protection(
                                day_norm,
                                occ_p,
                                subject_code,
                                section_name=section,
                                scope_mode=hc09_scope,
                                section_has_minors=section_has_minors,
                            ):
                                record_hc09_violation(occ_p)

                # HC-10 4th Year & Senior SL/EL block (Rule G9 & G8)
                is_4th_yr = _year_from_section_id(section) == 4
                section_id = self._section_record_id(slot)
                if approved_policy_context_valid:
                    section_years = (context or {}).get("section_years_by_id", {})
                    year_value = section_years.get(section_id, section_years.get(str(section_id))) if section_id is not None else None
                    try:
                        is_4th_yr = int(year_value) == 4 if year_value is not None else False
                    except (TypeError, ValueError):
                        is_4th_yr = False
                year4_sl_policy = approved_policy_for_detection("YEAR4_SL")
                year4_sl_params = year4_sl_policy.get("parameters", {}) if year4_sl_policy else {}
                year4_sl_allowed = {
                    (str(item.get("day", "")).strip().upper()[:3], item.get("period"))
                    for item in year4_sl_params.get("allowed_slots", [])
                    if isinstance(item, dict)
                    and isinstance(item.get("day"), str)
                    and type(item.get("period")) is int
                }
                is_sl_subject = ConstraintRules.is_sl_subject(subject_code, subject_type)
                for occ_p in occupied_periods:
                    if ConstraintRules.is_constraint_active("HC-10"):
                        if approved_policy_context_valid and is_4th_yr:
                            if year4_sl_policy is not None and year4_sl_params.get("applicable") is False and not is_sl_subject:
                                # Explicitly approved NOT_APPLICABLE YEAR4_SL lifts the legacy
                                # Year-4 morning blank reservation so solver and checker agree.
                                valid_hc10_slot = True
                            elif is_sl_subject:
                                valid_hc10_slot = (
                                    year4_sl_policy is not None
                                    and year4_sl_params.get("applicable") is not False
                                    and (day_norm[:3].upper(), occ_p) in year4_sl_allowed
                                )
                            else:
                                # The Year-4 morning reservation remains an HC-10 rule;
                                # only the approved SL/EL execution window is policy-driven.
                                valid_hc10_slot = occ_p not in (1, 2)
                        elif self.allow_dynamic_calendar and not approved_policy_context_valid:
                            # Align with CPSATSolver: dynamic-calendar runs without an approved
                            # YEAR4_SL policy do not apply legacy hardcoded VFSTR morning blanks.
                            valid_hc10_slot = True
                        else:
                            valid_hc10_slot = ConstraintRules.check_4th_year_slel_slot_protection(
                                day_norm, occ_p, subject_code, is_4th_year=is_4th_yr,
                                section_name=section if not approved_policy_context_valid else None,
                            )
                        if not valid_hc10_slot:
                            report.special_slot_clashes += 1
                            report.hc10_protection_clashes += 1
                            report.details.append(ClashDetail(
                                clash_type="HC-10", day=day_norm, period=occ_p, key=section,
                                section_a=section, subject_a=subject_code, section_b="N/A", subject_b="N/A",
                                message=f"[HC-10] Protected SL/EL placement violation: {section} {subject_code} at {day_norm} P{occ_p}",
                            ))

                    # Rule: Open Elective (OE) classes must NOT come first (Period 1 banned);
                    # legacy SL/LIBRARY P1 bans only apply outside policy-free dynamic-calendar mode.
                    _check_first_period_ok = (
                        not (occ_p == 1 and ConstraintRules.is_oe_subject(subject_code, subject_type))
                        if (self.allow_dynamic_calendar and not approved_policy_context_valid)
                        else ConstraintRules.check_oe_sl_not_first_period(
                            occ_p, subject_code, subject_type, is_4th_year=is_4th_yr, section_name=section, day=day_norm
                        )
                    )
                    if not _check_first_period_ok:
                        report.special_slot_clashes += 1
                        report.details.append(
                            ClashDetail(
                                clash_type="OE_SL_FIRST_PERIOD",
                                day=day_norm,
                                period=occ_p,
                                key=code_norm,
                                section_a=section,
                                subject_a=subject_code,
                                section_b="N/A",
                                subject_b="N/A",
                                message=f"[OE_SL_FIRST_PERIOD_CLASH] {subject_code} ({subject_type}) scheduled in Period {occ_p} for {section}",
                            )
                        )


            # ---------------------------------------------------------
            # 1. Bucket Room Occupancy (HC-01)
            # ---------------------------------------------------------
            raw_room_obj = self._get_attr(slot, "room", "")
            raw_room_str = (
                self._get_attr(raw_room_obj, "code")
                or self._get_attr(slot, "room_code")
                or self._get_attr(slot, "roomCode")
                or raw_room_obj
            )
            room = ConstraintRules.canonical_room_code(str(raw_room_str or ""))
            is_virtual = (
                "VIRTUAL" in room
                or room in self.IGNORED_ROOM_CODES
                or room in {"VIRTUAL", "VIRTUAL_LIBRARY", "AL/IL", "--"}
                or "__CLASS_ONLY__" in room
                or room.startswith("ROOM-PENDING")
            )
            if room and not is_virtual:
                for occ_p in occupied_periods:
                    room_key = (day_norm, occ_p, room)
                    if room_key not in room_map:
                        room_map[room_key] = []
                    room_map[room_key].append(slot)


            # ---------------------------------------------------------
            # 2. Bucket Faculty Assignments (HC-02)
            # ---------------------------------------------------------
            faculty_list = self._get_attr(slot, "faculty_list", None)
            if not faculty_list:
                facs = (
                    self._get_attr(slot, "faculty", None)
                    or self._get_attr(slot, "faculty_name", None)
                    or self._get_attr(slot, "facultyName", None)
                    or self._get_attr(slot, "facultyNames", None)
                    or []
                )
                if isinstance(facs, str):
                    faculty_list = [f.strip() for f in facs.split(",") if f.strip()]
                elif isinstance(facs, (list, tuple)):
                    faculty_list = [str(f).strip() for f in facs if str(f).strip()]
                else:
                    faculty_list = []
            else:
                faculty_list = [str(f).strip() for f in faculty_list if str(f).strip()]
            co_facs = self._get_attr(slot, "co_faculty", None)
            if isinstance(co_facs, str):
                faculty_list.extend(f.strip() for f in co_facs.split(",") if f.strip())
            elif isinstance(co_facs, (list, tuple)):
                faculty_list.extend(str(f).strip() for f in co_facs if str(f).strip())

            is_self_directed_study = ConstraintRules.is_self_directed_subject(subject_type, subject_code)
            if not is_self_directed_study and faculty_list:
                seen_fac_ids = set()
                for fac in faculty_list:
                    fac_id = faculty_identity_key(fac)
                    if fac_id and fac_id not in seen_fac_ids:
                        seen_fac_ids.add(fac_id)
                        for occ_p in occupied_periods:
                            fac_key = (day_norm, occ_p, fac_id)
                            if fac_key not in faculty_map:
                                faculty_map[fac_key] = []
                                faculty_display[fac_key] = str(fac).strip()
                            faculty_map[fac_key].append(slot)

            # ---------------------------------------------------------
            # 3. Bucket Student Section Assignments (HC-03)
            # ---------------------------------------------------------
            norm_sec = norm_sec_key
            if norm_sec:
                for occ_p in occupied_periods:
                    sec_key = (day_norm, occ_p, norm_sec)
                    if sec_key not in section_map:
                        section_map[sec_key] = []
                    section_map[sec_key].append(slot)

        def candidate_clock_overlap(slot_a: Any, slot_b: Any) -> bool:
            if not clock_overlap_validation:
                return True
            intervals_a = clock_intervals_by_candidate.get(id(slot_a))
            intervals_b = clock_intervals_by_candidate.get(id(slot_b))
            # Missing or malformed slot provenance was already recorded as
            # unevaluated. Retaining the conflict is fail-closed behavior.
            if intervals_a is None or intervals_b is None:
                return True
            return self._clock_intervals_overlap(intervals_a, intervals_b)

        def candidate_pair_key(slot_a: Any, slot_b: Any) -> Tuple[int, int]:
            a_id, b_id = id(slot_a), id(slot_b)
            return (a_id, b_id) if a_id <= b_id else (b_id, a_id)

        room_bucket_pair_ids: Set[Tuple[int, int]] = set()
        faculty_bucket_pair_ids: Set[Tuple[int, int]] = set()

        # =============================================================
        # Process Room Clashes (HC-01)
        # =============================================================
        for (day, period, room), occupied_slots in room_map.items():
            if len(occupied_slots) <= 1:
                continue

            # Deduplicate by normalized section to find distinct section collisions
            distinct_slots_by_section: Dict[str, Any] = {}
            for s in occupied_slots:
                sec = self._section_identity_key(s)
                if sec not in distinct_slots_by_section:
                    distinct_slots_by_section[sec] = s

            conflicting_slots = list(distinct_slots_by_section.values())
            if len(conflicting_slots) > 1:
                for i in range(len(conflicting_slots)):
                    for j in range(i + 1, len(conflicting_slots)):
                        sa, sb = conflicting_slots[i], conflicting_slots[j]
                        if not candidate_clock_overlap(sa, sb):
                            continue
                        room_bucket_pair_ids.add(candidate_pair_key(sa, sb))
                        report.room_clashes += 1

                        sub_a_code = self._get_attr(sa, "subject_code", "") or self._get_attr(sa, "subject", "") or ""
                        sub_b_code = self._get_attr(sb, "subject_code", "") or self._get_attr(sb, "subject", "") or ""
                        sec_a = self._get_attr(sa, "section", "")
                        sec_b = self._get_attr(sb, "section", "")

                        from backend.solver.combined_cohorts import is_authorized_combined_cohort

                        # Fix F04: Only officially authorized joint cohorts or virtual rooms may share a physical venue.
                        # Never excuse coincident classes merely because two sections have matching subject text.
                        is_virtual_room = (
                            ConstraintRules.canonical_room_code(room) in ConstraintRules.IGNORED_ROOM_CODES
                            or (room and "VIRTUAL" in room.upper())
                            or (room and "__CLASS_ONLY__" in room)
                            or (room and room.startswith("ROOM-PENDING"))
                        )
                        # A bare directive or TAS policy does not establish the
                        # actual shared instructor and capacity. Only an exact
                        # solver binding may authorize a production overlap.
                        # Historical workbook audits can explicitly request the
                        # legacy inference, which must not be used for acceptance.
                        is_authorized_joint = (
                            solver_binding_authorizes_joint_pair(sa, sb, room)
                            or (bool((context or {}).get("historical_cohort_inference")) and is_authorized_combined_cohort(
                                section_a=sec_a,
                                section_b=sec_b,
                                subject_a=sub_a_code,
                                subject_b=sub_b_code,
                                room=room,
                            ))
                        )

                        is_physical_clash = not (is_virtual_room or is_authorized_joint)
                        if is_physical_clash:
                            report.physical_room_clashes += 1
                        else:
                            report.joint_section_slots += 1

                        clash_label = "ROOM_CLASH" if is_physical_clash else "JOINT_SECTION"
                        report.details.append(
                            ClashDetail(
                                clash_type="ROOM",
                                day=day,
                                period=period,
                                key=room,
                                section_a=sec_a,
                                subject_a=sub_a_code,
                                section_b=sec_b,
                                subject_b=sub_b_code,
                                message=(
                                    f"[{clash_label}] {day} Period-{period}, Room {room} → "
                                    f"{self._section_diagnostic_label(sa)}: {sub_a_code} AND "
                                    f"{self._section_diagnostic_label(sb)}: {sub_b_code}"
                                ),
                                is_violation=is_physical_clash,
                                section_a_id=self._section_record_id(sa),
                                section_b_id=self._section_record_id(sb),
                            )
                        )

        # =============================================================
        # Process Faculty Clashes (HC-02)
        # =============================================================
        for _fac_key, occupied_slots in faculty_map.items():
            day, period, _fac_id = _fac_key
            fac = faculty_display.get(_fac_key, _fac_id)
            if len(occupied_slots) <= 1:
                continue

            distinct_slots_by_section = {}
            for s in occupied_slots:
                sec = self._section_identity_key(s)
                if sec not in distinct_slots_by_section:
                    distinct_slots_by_section[sec] = s

            conflicting_slots = list(distinct_slots_by_section.values())
            if len(conflicting_slots) > 1:
                for i in range(len(conflicting_slots)):
                    for j in range(i + 1, len(conflicting_slots)):
                        sa, sb = conflicting_slots[i], conflicting_slots[j]
                        if not candidate_clock_overlap(sa, sb):
                            continue
                        faculty_bucket_pair_ids.add(candidate_pair_key(sa, sb))
                        sub_a_code = self._get_attr(sa, "subject_code", "") or self._get_attr(sa, "subject", "") or ""
                        sub_b_code = self._get_attr(sb, "subject_code", "") or self._get_attr(sb, "subject", "") or ""
                        sec_a = self._get_attr(sa, "section", "")
                        sec_b = self._get_attr(sb, "section", "")
                        room_a = ConstraintRules.canonical_room_code(self._get_attr(sa, "room", ""))
                        room_b = ConstraintRules.canonical_room_code(self._get_attr(sb, "room", ""))

                        from backend.solver.combined_cohorts import is_authorized_combined_cohort
                        is_virtual = (room_a and ("VIRTUAL" in str(room_a).upper() or room_a in ConstraintRules.IGNORED_ROOM_CODES))
                        rooms_deferred = bool((context or {}).get("rooms_deferred"))
                        same_resource = (
                            (room_a and room_b and room_a == room_b)
                            or (rooms_deferred and not room_a and not room_b)
                        )
                        is_authorized_joint = bool(
                            same_resource and (
                                solver_binding_authorizes_joint_pair(sa, sb, room_a)
                                or (bool(room_a) and bool((context or {}).get("historical_cohort_inference"))
                                    and (is_virtual or is_authorized_combined_cohort(sec_a, sec_b, sub_a_code, sub_b_code, room=room_a)))
                            )
                        )
                        if is_authorized_joint:
                            # HC-02 / HC-13: Faculty teaching authorized joint cohort in same room is a declared joint class, not a clash
                            continue

                        report.faculty_clashes += 1
                        report.details.append(
                            ClashDetail(
                                clash_type="FACULTY",
                                day=day,
                                period=period,
                                key=fac,
                                section_a=self._get_attr(sa, "section", ""),
                                subject_a=sub_a_code,
                                section_b=self._get_attr(sb, "section", ""),
                                subject_b=sub_b_code,
                                message=(
                                    f"[FACULTY_CLASH] {day} Period-{period}, Faculty {fac} → "
                                    f"{self._section_diagnostic_label(sa)}: {sub_a_code} AND "
                                    f"{self._section_diagnostic_label(sb)}: {sub_b_code}"
                                ),
                                section_a_id=self._section_record_id(sa),
                                section_b_id=self._section_record_id(sb),
                            )
                        )

        # The coordinate buckets above preserve legacy section checks, but
        # shared rooms/faculty can conflict across different period numbers
        # when shifts use different clock grids. Independently compare those
        # exact persisted intervals. Same-(day, period) pairs are handled by
        # the bucket pass above to avoid double-counting them.
        if clock_overlap_validation:
            def candidate_day_period(candidate: Any) -> Tuple[str, Optional[int]]:
                raw_day = str(self._get_attr(candidate, "day", "") or "").strip().upper()
                day = self._DAY_ALIASES.get(raw_day, raw_day[:3])
                raw_period = self._get_attr(candidate, "period")
                try:
                    period = int(raw_period) if not isinstance(raw_period, bool) else None
                except (TypeError, ValueError, OverflowError):
                    period = None
                return day, period

            def candidate_faculty_ids(candidate: Any) -> Dict[str, str]:
                raw = self._get_attr(candidate, "faculty_list", None)
                if not raw:
                    raw = (
                        self._get_attr(candidate, "faculty")
                        or self._get_attr(candidate, "faculty_name")
                        or self._get_attr(candidate, "facultyNames")
                        or []
                    )
                if isinstance(raw, str):
                    values = [part.strip() for part in raw.split(",") if part.strip()]
                elif isinstance(raw, (list, tuple, set)):
                    values = [str(part).strip() for part in raw if str(part).strip()]
                else:
                    values = []
                co_faculty = self._get_attr(candidate, "co_faculty", None)
                if isinstance(co_faculty, str):
                    values.extend(part.strip() for part in co_faculty.split(",") if part.strip())
                elif isinstance(co_faculty, (list, tuple, set)):
                    values.extend(str(part).strip() for part in co_faculty if str(part).strip())
                return {key: value for value in values if (key := faculty_identity_key(value))}

            shared_resource_buckets: Dict[Tuple[str, str, str], List[Any]] = defaultdict(list)
            for candidate in position_valid_slots:
                if id(candidate) not in clock_intervals_by_candidate:
                    continue
                candidate_shift = str(self._get_attr(candidate, "shift_code", "") or "").strip().upper()
                candidate_day, _candidate_period = candidate_day_period(candidate)
                if not candidate_shift or not candidate_day:
                    continue
                raw_room = self._get_attr(candidate, "room") or self._get_attr(candidate, "room_code") or ""
                room_code = ConstraintRules.canonical_room_code(raw_room)
                room_is_virtual = bool(
                    room_code and (
                        "VIRTUAL" in room_code
                        or room_code in self.IGNORED_ROOM_CODES
                        or "__CLASS_ONLY__" in room_code
                        or room_code.startswith("ROOM-PENDING")
                    )
                )
                if room_code and not room_is_virtual:
                    shared_resource_buckets[("ROOM", candidate_day, room_code)].append(candidate)
                for faculty_id in candidate_faculty_ids(candidate):
                    shared_resource_buckets[("FACULTY", candidate_day, faculty_id)].append(candidate)

            cross_shift_pair_candidates: Dict[Tuple[int, int], Tuple[Any, Any]] = {}
            for (_resource_type, _resource_day, _resource_id), resource_slots in shared_resource_buckets.items():
                if len(resource_slots) <= 1:
                    continue
                for index, slot_a in enumerate(resource_slots):
                    shift_a = str(self._get_attr(slot_a, "shift_code", "") or "").strip().upper()
                    day_a, period_a = candidate_day_period(slot_a)
                    for slot_b in resource_slots[index + 1:]:
                        shift_b = str(self._get_attr(slot_b, "shift_code", "") or "").strip().upper()
                        if not shift_b or shift_a == shift_b:
                            continue
                        day_b, period_b = candidate_day_period(slot_b)
                        if day_a != day_b or period_a is None or period_b is None or period_a == period_b:
                            continue
                        if not candidate_clock_overlap(slot_a, slot_b):
                            continue
                        normalized_pair_key = candidate_pair_key(slot_a, slot_b)
                        cross_shift_pair_candidates.setdefault(normalized_pair_key, (slot_a, slot_b))

            for normalized_pair_key, (slot_a, slot_b) in cross_shift_pair_candidates.items():
                shift_a = str(self._get_attr(slot_a, "shift_code", "") or "").strip().upper()
                shift_b = str(self._get_attr(slot_b, "shift_code", "") or "").strip().upper()
                day_a, period_a = candidate_day_period(slot_a)
                _day_b, period_b = candidate_day_period(slot_b)
                sec_a = str(self._get_attr(slot_a, "section", "") or self._get_attr(slot_a, "section_id", ""))
                sec_b = str(self._get_attr(slot_b, "section", "") or self._get_attr(slot_b, "section_id", ""))
                subject_a = str(self._get_attr(slot_a, "subject_code", "") or self._get_attr(slot_a, "subject", ""))
                subject_b = str(self._get_attr(slot_b, "subject_code", "") or self._get_attr(slot_b, "subject", ""))
                room_a = ConstraintRules.canonical_room_code(
                    self._get_attr(slot_a, "room") or self._get_attr(slot_a, "room_code") or ""
                )
                room_b = ConstraintRules.canonical_room_code(
                    self._get_attr(slot_b, "room") or self._get_attr(slot_b, "room_code") or ""
                )
                same_physical_room = bool(room_a and room_a == room_b)
                virtual_room = bool(
                    room_a and (
                        "VIRTUAL" in room_a
                        or room_a in self.IGNORED_ROOM_CODES
                        or "__CLASS_ONLY__" in room_a
                        or room_a.startswith("ROOM-PENDING")
                    )
                )
                if (same_physical_room and not virtual_room
                        and normalized_pair_key not in room_bucket_pair_ids):
                    authorized_joint = solver_binding_authorizes_joint_pair(slot_a, slot_b, room_a)
                    if not authorized_joint:
                        report.room_clashes += 1
                        report.physical_room_clashes += 1
                        report.details.append(ClashDetail(
                            clash_type="ROOM",
                            day=day_a,
                            period=period_a,
                            key=room_a,
                            section_a=sec_a,
                            subject_a=subject_a,
                            section_b=sec_b,
                            subject_b=subject_b,
                            message=(
                                f"[ROOM_CLASH] {day_a} overlapping clock intervals across shifts "
                                f"{shift_a} P{period_a} and {shift_b} P{period_b} use Room {room_a} "
                                f"for {self._section_diagnostic_label(slot_a)} and "
                                f"{self._section_diagnostic_label(slot_b)}"
                            ),
                            section_a_id=self._section_record_id(slot_a),
                            section_b_id=self._section_record_id(slot_b),
                        ))

                faculty_a = candidate_faculty_ids(slot_a)
                faculty_b = candidate_faculty_ids(slot_b)
                for shared_faculty_id in sorted(set(faculty_a) & set(faculty_b)):
                    if normalized_pair_key in faculty_bucket_pair_ids:
                        continue
                    same_joint_room = bool(room_a and room_a == room_b)
                    if same_joint_room and solver_binding_authorizes_joint_pair(slot_a, slot_b, room_a):
                        continue
                    report.faculty_clashes += 1
                    report.details.append(ClashDetail(
                        clash_type="FACULTY",
                        day=day_a,
                        period=period_a,
                        key=faculty_a[shared_faculty_id],
                        section_a=sec_a,
                        subject_a=subject_a,
                        section_b=sec_b,
                        subject_b=subject_b,
                        message=(
                            f"[FACULTY_CLASH] {day_a} overlapping clock intervals across shifts "
                            f"{shift_a} P{period_a} and {shift_b} P{period_b} assign "
                            f"{faculty_a[shared_faculty_id]} to "
                            f"{self._section_diagnostic_label(slot_a)} and "
                            f"{self._section_diagnostic_label(slot_b)}"
                        ),
                        section_a_id=self._section_record_id(slot_a),
                        section_b_id=self._section_record_id(slot_b),
                    ))

        # =============================================================
        # Process Student Section Clashes (HC-03)
        # =============================================================
        for (day, period, sec), occupied_slots in section_map.items():
            if len(occupied_slots) <= 1:
                continue

            for i in range(len(occupied_slots)):
                for j in range(i + 1, len(occupied_slots)):
                    sa, sb = occupied_slots[i], occupied_slots[j]
                    sub_a_code = self._get_attr(sa, "subject_code", "") or self._get_attr(sa, "subject", "") or ""
                    sub_b_code = self._get_attr(sb, "subject_code", "") or self._get_attr(sb, "subject", "") or ""
                    raw_room_a = self._get_attr(sa, "room", "") or self._get_attr(sa, "room_code", "") or ""
                    raw_room_b = self._get_attr(sb, "room", "") or self._get_attr(sb, "room_code", "") or ""
                    room_a = ConstraintRules.canonical_room_code(str(raw_room_a))
                    room_b = ConstraintRules.canonical_room_code(str(raw_room_b))

                    # Double booked: same section cannot have two entries at the same (day, period)
                    report.student_clashes += 1
                    report.details.append(
                        ClashDetail(
                            clash_type="STUDENT",
                            day=day,
                            period=period,
                            key=sec,
                            section_a=section_display_by_identity.get(sec, sec),
                            subject_a=sub_a_code,
                            section_b=section_display_by_identity.get(sec, sec),
                            subject_b=sub_b_code,
                            message=(
                                f"[STUDENT_CLASH] {day} Period-{period}, Section "
                                f"{self._section_diagnostic_label(sa)} double-booked in Room "
                                f"{room_a} ({sub_a_code}) AND Room {room_b} ({sub_b_code})"
                            ),
                            section_a_id=self._section_record_id(sa),
                            section_b_id=self._section_record_id(sb),
                        )
                    )

        # room_clashes counts every room overlap, including joint-section teaching
        # (two sections taking the same subject together in one room), which is
        # legitimate and not a violation. On the V5 baseline 62 of 69 overlaps are
        # joint sections, so counting them here made the consensus VALIDATOR veto
        # schedules that are actually valid. Only physical clashes are violations.
        report.total_hard_violations = (
            report.physical_room_clashes
            + report.faculty_clashes
            + report.student_clashes
            + report.break_clashes
            + report.capacity_clashes
            + clock_validation_failures
        )
        if check_extended_rules:
            # Normalize entries to dict format for constraint auditors
            dict_slots = []
            for source_slot in position_valid_slots:
                normalized_slot = dict(source_slot) if isinstance(source_slot, dict) else {
                    "day": self._get_attr(source_slot, "day"),
                    "period": self._get_attr(source_slot, "period"),
                    "section": self._get_attr(source_slot, "section"),
                    "sectionName": self._get_attr(source_slot, "section"),
                    "subject": self._get_attr(source_slot, "subject_code") or self._get_attr(source_slot, "subject"),
                    "subject_code": self._get_attr(source_slot, "subject_code") or self._get_attr(source_slot, "subject"),
                    "subject_type": self._get_attr(source_slot, "subject_type") or self._get_attr(source_slot, "type") or "L",
                    "faculty": self._get_attr(source_slot, "faculty") or self._get_attr(source_slot, "faculty_name"),
                    "facultyName": self._get_attr(source_slot, "faculty") or self._get_attr(source_slot, "faculty_name"),
                    "room": self._get_attr(source_slot, "room") or self._get_attr(source_slot, "room_code"),
                    "roomCode": self._get_attr(source_slot, "room") or self._get_attr(source_slot, "room_code"),
                }
                normalized_slot["day"], normalized_slot["period"], _ = self._normalize_candidate_coordinates(source_slot)
                dict_slots.append(normalized_slot)

            # HC-11: Leadership Morning Exclusion Audit
            lead_audit = ConstraintRules.audit_leadership_morning_exclusion(dict_slots)
            report.leadership_morning_clashes = lead_audit.get("violations_count") if "violations_count" in lead_audit else (lead_audit.get("morning_p1_p2_slots") or len(lead_audit.get("violations", [])))
            for v in lead_audit.get("violations", []):
                report.details.append(
                    ClashDetail(
                        clash_type="LEADERSHIP_MORNING",
                        day=str(v.get("day", "")),
                        period=int(v.get("period", 1)),
                        key=str(v.get("faculty", "")),
                        section_a=str(v.get("section", "")),
                        subject_a=str(v.get("subject", "")),
                        section_b="",
                        subject_b="",
                        message=f"[LEADERSHIP_MORNING] {v.get('day')} Period-{v.get('period')}: Leadership {v.get('faculty')} scheduled in morning P1/P2 for {v.get('section')} ({v.get('subject')})",
                        is_violation=True,
                    )
                )

            # HC-08: Laboratory Starting Period & Continuity Invariant Audit
            _hc08_lab_rec = approved_policy_for_detection("LAB_SPAN")
            _hc08_lab_params = _hc08_lab_rec.get("parameters", {}) if isinstance(_hc08_lab_rec, dict) else {}
            _hc08_max_lab = (
                max(1, min(12, int(_hc08_lab_params.get("max_continuous_periods") or 12)))
                if (_hc08_lab_rec and _hc08_lab_params.get("applicable") is not False)
                else (12 if eff_dynamic else 2)
            )
            lab_audit = ConstraintRules.audit_lab_starting_periods(
                dict_slots,
                max_lab_periods=_hc08_max_lab,
                time_slots=ctx_time_slots if isinstance(ctx_time_slots, list) else None,
                allow_dynamic_calendar=eff_dynamic,
            )
            for v in lab_audit.get("violations", []):
                reason = v.get("reason", "")
                reason_lower = reason.lower()
                if "split" in reason_lower:
                    report.lab_continuity_clashes += 1
                    c_type = "LAB_SPLIT_PERIODS"
                elif "switches rooms" in reason_lower:
                    report.lab_continuity_clashes += 1
                    c_type = "LAB_ROOM_SWITCH"
                elif "morning break" in reason_lower:
                    report.lab_continuity_clashes += 1
                    report.break_clashes += 1
                    c_type = "LAB_BREAK_CROSSING"
                elif "lunch" in reason_lower:
                    report.lab_continuity_clashes += 1
                    report.break_clashes += 1
                    c_type = "LAB_LUNCH_CROSSING"
                elif "exceeds maximum limit" in reason_lower or "max limit of 2" in reason_lower:
                    report.lab_continuity_clashes += 1
                    c_type = "LAB_MAX_DURATION_EXCEEDED"
                else:
                    report.lab_start_period_clashes += 1
                    c_type = "LAB_START_PERIOD"

                report.details.append(
                    ClashDetail(
                        clash_type=c_type,
                        day=str(v.get("day", "")),
                        period=int(v.get("start_period", 1)),
                        key=str(v.get("room", "")),
                        section_a=str(v.get("section", "")),
                        subject_a=str(v.get("subject", "")),
                        section_b="",
                        subject_b="",
                        message=f"[{c_type}] {v.get('day')} Period-{v.get('start_period')}, Room {v.get('room')}: {reason}",
                        is_violation=True,
                    )
                )

            # HC-10: Faculty Consecutive Teaching Limit Audit
            # Strictly enforces legacy <=3 cap unless an approved policy or dynamic-calendar
            # practical configuration explicitly permits a longer continuous session.
            _hc10_fac_caps: Dict[str, int] = {}
            _hc10_policy_cap = 3
            if isinstance(_hc08_lab_params, dict) and _hc08_lab_rec and _hc08_lab_params.get("applicable") is not False:
                raw_morn_cap = (
                    _hc08_lab_params.get("max_consecutive_morning_periods")
                    or _hc08_lab_params.get("morning_max_continuous")
                )
                if raw_morn_cap is not None:
                    try:
                        _hc10_policy_cap = max(3, min(12, int(raw_morn_cap)))
                    except (TypeError, ValueError):
                        _hc10_policy_cap = 3
            if eff_dynamic and isinstance(context, dict):
                raw_ctx_morn = context.get("max_consecutive_morning_periods") or context.get("morning_max_continuous")
                if raw_ctx_morn is not None:
                    try:
                        _hc10_policy_cap = max(_hc10_policy_cap, min(12, int(raw_ctx_morn)))
                    except (TypeError, ValueError):
                        pass
                for ss_item in (context.get("section_subjects") or ()):
                    if not isinstance(ss_item, dict):
                        continue
                    st_val = str(ss_item.get("subject_type") or ss_item.get("activity_type") or "").strip().upper()
                    if st_val not in ("P", "LAB", "PRACTICAL"):
                        continue
                    try:
                        c_span = max(1, min(12, int(ss_item.get("continuous_slots") or 1)))
                    except (TypeError, ValueError):
                        continue
                    if c_span > 3:
                        for fn_raw in ([ss_item.get("faculty_name") or ss_item.get("faculty")] + list(ss_item.get("co_faculty") or [])):
                            fk_item = faculty_identity_key(fn_raw)
                            if fk_item and c_span > _hc10_fac_caps.get(fk_item, 3):
                                _hc10_fac_caps[fk_item] = c_span

            fac_day_periods: Dict[Tuple[str, str], List[int]] = defaultdict(list)
            fac_day_names: Dict[str, str] = {}
            for s in dict_slots:
                day_norm = ConstraintRules.normalize_string(s.get("day", ""))
                p = s.get("period")
                f = s.get("faculty") or s.get("facultyName") or ""
                r_raw = s.get("room") or s.get("roomCode") or s.get("room_code") or ""
                # Disambiguate dirty-import rows where a room code (containing digits) leaked into faculty.
                if (
                    not s.get("faculty_id")
                    and f
                    and r_raw
                    and str(f).strip().upper() == str(r_raw).strip().upper()
                    and any(ch.isdigit() for ch in str(f))
                ):
                    continue
                f_id = faculty_identity_key(f)
                st = s.get("subject_type") or s.get("type") or ""
                sc = s.get("subject_code") or s.get("subject") or ""
                if f_id and p and not ConstraintRules.is_self_directed_subject(st, sc):
                    fac_day_periods[(f_id, day_norm)].append(int(p))
                    if f_id not in fac_day_names:
                        fac_day_names[f_id] = str(f).strip()

            for (f_id, day_norm), p_list in fac_day_periods.items():
                p_set = set(p_list)
                morn_streaks = []
                cur_streak = []
                for p in CHECKER_MORNING_PERIODS:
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

                fac_cap = max(_hc10_policy_cap, _hc10_fac_caps.get(f_id, 3))
                for streak in morn_streaks + aft_streaks:
                    if len(streak) > fac_cap:
                        report.faculty_consecutive_clashes += 1
                        display_name = fac_day_names.get(f_id, f_id)
                        report.details.append(
                            ClashDetail(
                                clash_type="FACULTY_CONSECUTIVE_LIMIT",
                                day=day_norm,
                                period=streak[0],
                                key=display_name,
                                section_a="",
                                subject_a="",
                                section_b="",
                                subject_b="",
                                message=f"[FACULTY_CONSECUTIVE_LIMIT] Faculty {display_name} scheduled for {len(streak)} consecutive periods on {day_norm} (Periods {streak[0]}-{streak[-1]}), exceeding max {fac_cap}-hour limit (morning break is not a gap).",
                                is_violation=True,
                            )
                        )

            report.total_hard_violations += (
                report.room_type_clashes
                + report.lab_continuity_clashes
                + report.special_slot_clashes
                + report.leadership_morning_clashes
                + report.lab_start_period_clashes
                + report.faculty_consecutive_clashes
            )
        from app.services.constraint_context_service import ConstraintContextService
        from backend.solver.custom_rule_audit import evaluate_custom_rules
        report.custom_rule_evidence = evaluate_custom_rules(slots, ConstraintContextService.get_compiled_custom_rules())
        for evidence in report.custom_rule_evidence:
            if evidence["category"] != "HARD":
                continue
            report.custom_rule_violations += evidence["violations_count"]
            report.custom_rule_unevaluated_items += evidence["unevaluated_items_count"]
            if evidence["status"] == "NOT_EVALUATED" and not slots:
                report.custom_rule_unevaluated_items += 1
            for witness in evidence["details"]:
                idx = witness.get("entry_index")
                entry = slots[idx] if isinstance(idx, int) and 0 <= idx < len(slots) else None
                report.details.append(ClashDetail(
                    clash_type="CUSTOM_RULE",
                    day=str(self._get_attr(entry, "day", "") if entry is not None else witness.get("day", "")),
                    period=self._get_attr(entry, "period", 0) if entry is not None else int(witness.get("period") or 0),
                    key=evidence["source_code"],
                    section_a=str(witness.get("section") or ""),
                    subject_a=str(self._get_attr(entry, "subject_code", "") if entry is not None else witness.get("subject_code", "")),
                    section_b="",
                    subject_b="",
                    message=f"[{evidence['source_code']}] Independent custom-rule violation: {witness}",
                ))
        report.total_hard_violations += report.custom_rule_violations
        try:
            from app.observability.solver_trace_hooks import record_conflict_checker_outcome

            record_conflict_checker_outcome(operation="detect", slots_count=len(slots), report=report)
        except Exception:
            pass
        return report

    def generate_constraint_satisfaction_matrix(
        self,
        slots: List[Any],
        demand_ledger: Optional[Any] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Authoritative validation matrix evaluating all 15 Hard Constraints (HC-01 to HC-15)
        and 12 Soft Constraints (SC-01 to SC-12) against a generated timetable candidate.

        Returns structured rule statuses (PASS, FAIL, PARTIAL, NOT_EVALUATED, NOT_APPLICABLE),
        violation tallies, item counts, and evidence strings.
        """
        report = self.detect(slots, check_extended_rules=True, context=context)

        raw_slots = [
            dict(s) if isinstance(s, dict) else {
                "day": self._get_attr(s, "day"),
                "period": self._get_attr(s, "period"),
                "section": self._get_attr(s, "section"),
                "section_id": self._get_attr(s, "section_id"),
                "section_record_id": self._get_attr(s, "section_record_id"),
                "sectionName": self._get_attr(s, "section"),
                "subject": self._get_attr(s, "subject_code") or self._get_attr(s, "subject"),
                "subject_code": self._get_attr(s, "subject_code") or self._get_attr(s, "subject"),
                "subject_type": self._get_attr(s, "subject_type") or self._get_attr(s, "type") or "L",
                "faculty": self._get_attr(s, "faculty") or self._get_attr(s, "faculty_name"),
                "facultyName": self._get_attr(s, "faculty") or self._get_attr(s, "faculty_name"),
                "room": self._get_attr(s, "room") or self._get_attr(s, "room_code"),
                "roomCode": self._get_attr(s, "room") or self._get_attr(s, "room_code"),
                "span_periods": self._get_attr(s, "span_periods", 1),
            }
            for s in slots
        ]

        raw_candidate_rows = len(raw_slots)
        dict_slots = []
        is_dynamic = bool(
            getattr(self, "allow_dynamic_calendar", False)
            or (context or {}).get("allow_dynamic_calendar")
            or int(getattr(self, "max_period", 8)) != 8
            or tuple(getattr(self, "operating_days", ())) != ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        )
        eff_days = set(getattr(self, "operating_days", ())) or (self._ALL_DAYS if is_dynamic else self._LEGACY_DAYS)
        eff_max_p = int(getattr(self, "max_period", 16 if is_dynamic else 8))
        for candidate in raw_slots:
            day_norm, period, coordinate_errors = self._normalize_candidate_coordinates(
                candidate,
                allowed_days=eff_days,
                max_period=eff_max_p,
                dynamic_mode=is_dynamic,
            )
            if coordinate_errors:
                continue
            candidate["day"] = day_norm
            candidate["period"] = period
            dict_slots.append(candidate)
        total_slots = len(dict_slots)
        sections = sorted(set(str(s.get("section") or "") for s in dict_slots if s.get("section")))
        section_ids = sorted({
            str(s.get("section_record_id") or s.get("section_id"))
            for s in dict_slots
            if s.get("section_record_id") is not None or s.get("section_id") is not None
        })
        hc09_participant_index = self._hc09_participation_index(
            (context or {}).get("minors_honors_participating_sections", [])
        )
        rooms = sorted(set(str(s.get("room") or "") for s in dict_slots if s.get("room")))
        faculty_members = sorted(set(faculty_identity_key(s.get("faculty")) for s in dict_slots if s.get("faculty")))

        rules: Dict[str, Dict[str, Any]] = {}
        approved_policy_snapshot = (context or {}).get("approved_policy_snapshot")
        policy_context_valid = False
        if approved_policy_snapshot is not None:
            from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
            candidate_tenants = set()
            candidate_years = set()
            complete_scope_identity = True
            for candidate in dict_slots:
                try:
                    candidate_tenants.add(int(candidate["institution_id"]))
                    candidate_years.add(int(candidate["academic_year_id"]))
                except (KeyError, TypeError, ValueError):
                    complete_scope_identity = False
                    break
            policy_context_valid = (
                isinstance(approved_policy_snapshot, ApprovedAcademicPolicySnapshot)
                and bool(approved_policy_snapshot.policy_sha256)
                and complete_scope_identity
                and candidate_tenants == {approved_policy_snapshot.institution_id}
                and candidate_years == {approved_policy_snapshot.academic_year_id}
            )

        def approved_policy(topic: str) -> dict[str, Any] | None:
            if not policy_context_valid or approved_policy_snapshot is None:
                return None
            return approved_policy_snapshot.get(topic)

        def selected_section_year(section_or_slot: Any) -> Optional[int]:
            if isinstance(section_or_slot, dict):
                raw_section_id = section_or_slot.get("section_record_id") or section_or_slot.get("section_id")
                if policy_context_valid:
                    years = (context or {}).get("section_years_by_id", {})
                    try:
                        section_id = int(raw_section_id)
                    except (TypeError, ValueError):
                        return None
                    raw_year = years.get(section_id, years.get(str(section_id)))
                    try:
                        return int(raw_year) if raw_year is not None else None
                    except (TypeError, ValueError):
                        return None
                return _year_from_section_id(section_or_slot.get("section") or section_or_slot.get("section_name"))
            if policy_context_valid:
                return None
            return _year_from_section_id(section_or_slot)

        def policy_not_applicable(topic: str) -> tuple[bool, str]:
            record = approved_policy(topic)
            params = record.get("parameters", {}) if record else {}
            if params.get("applicable") is False and str(params.get("not_applicable_reason", "")).strip():
                return True, str(params["not_applicable_reason"])
            return False, ""

        # -------------------------------------------------------------
        # HC-01: Room Exclusivity
        # -------------------------------------------------------------
        hc01_fail = report.physical_room_clashes > 0
        rules["HC-01"] = {
            "code": "HC-01",
            "name": "Room Exclusivity",
            "category": "HARD",
            "status": "FAIL" if hc01_fail else "PASS",
            "violations_count": report.physical_room_clashes,
            "evaluated_items_count": total_slots,
            "evidence": f"Evaluated {total_slots} slots across {len(rooms)} venues; {report.physical_room_clashes} physical room clashes detected (joint cohorts excused: {report.joint_section_slots}).",
            "details": [d.message for d in report.details if d.clash_type == "ROOM" and d.is_violation][:10],
        }

        # -------------------------------------------------------------
        # HC-02: Faculty Exclusivity
        # -------------------------------------------------------------
        hc02_fail = report.faculty_clashes > 0
        rules["HC-02"] = {
            "code": "HC-02",
            "name": "Faculty Exclusivity",
            "category": "HARD",
            "status": "NOT_EVALUATED" if not faculty_members and total_slots else ("FAIL" if hc02_fail else "PASS"),
            "violations_count": report.faculty_clashes,
            "evaluated_items_count": len(faculty_members),
            "evidence": f"Evaluated teaching schedules for {len(faculty_members)} faculty members; {report.faculty_clashes} double-bookings detected.",
            "details": [d.message for d in report.details if d.clash_type == "FACULTY"][:10],
        }

        # -------------------------------------------------------------
        # HC-03: Section Exclusivity
        # -------------------------------------------------------------
        hc03_fail = report.student_clashes > 0
        rules["HC-03"] = {
            "code": "HC-03",
            "name": "Section Exclusivity",
            "category": "HARD",
            "status": "FAIL" if hc03_fail else "PASS",
            "violations_count": report.student_clashes,
            "evaluated_items_count": len(sections),
            "evidence": f"Evaluated schedules for {len(sections)} student sections; {report.student_clashes} section double-bookings detected.",
            "details": [d.message for d in report.details if d.clash_type == "STUDENT"][:10],
        }

        # -------------------------------------------------------------
        # HC-04: Subject Frequency / Quotas (Curriculum Demand)
        # -------------------------------------------------------------
        if demand_ledger is not None:
            def ledger_value(key, default=0):
                if isinstance(demand_ledger, dict):
                    return demand_ledger.get(key, default)
                return getattr(demand_ledger, key, default)
            unscheduled = int(
                ledger_value("total_unscheduled_periods", ledger_value("unscheduled_periods", 0)) or 0
            )
            comp_rate = float(
                ledger_value("overall_completion_rate", ledger_value("completion_rate", 100.0)) or 0.0
            )
            total_req = int(
                ledger_value("total_normalized_demand", ledger_value("total_required_periods", 0)) or 0
            )
            total_sched = int(
                ledger_value("total_assigned_periods", ledger_value("total_scheduled_periods", 0)) or 0
            )
            ledger_is_complete = bool(ledger_value("is_complete", False))
            integrity_failures = sum(int(ledger_value(key, 0) or 0) for key in (
                "total_excess_periods", "total_unmapped_periods", "total_duplicate_periods"
            ))
            unexplained_reductions = int(ledger_value("unexplained_demand_reductions", 0) or 0)
            is_valid_hc04 = (unscheduled == 0 and total_req > 0 and ledger_is_complete and integrity_failures == 0)
            is_valid_hc04 = is_valid_hc04 and unexplained_reductions == 0
            discrepancy_list = ledger_value("discrepancies", []) or []
            detail_msgs = []
            for d in discrepancy_list[:10]:
                if isinstance(d, dict):
                    detail_msgs.append(f"Missing {d.get('unscheduled', 0)} periods for {d.get('section', '')} - {d.get('subject_code', '')}")
                else:
                    detail_msgs.append(str(d))

            rules["HC-04"] = {
                "code": "HC-04",
                "name": "Subject Frequency / Demand Completeness",
                "category": "HARD",
                "status": "PASS" if is_valid_hc04 else "FAIL",
                "violations_count": unscheduled + integrity_failures + unexplained_reductions,
                "evaluated_items_count": total_req,
                "evidence": (f"Reconciled valid demand coverage: {total_sched}/{total_req} periods ({comp_rate}%); "
                             f"{unscheduled} missing, {ledger_value('total_excess_periods', 0)} excess, "
                             f"{ledger_value('total_unmapped_periods', 0)} unmapped, "
                             f"{ledger_value('total_duplicate_periods', 0)} duplicate periods, "
                             f"{unexplained_reductions} unexplained demand reductions."),
                "details": detail_msgs,
            }
        else:
            rules["HC-04"] = {
                "code": "HC-04",
                "name": "Subject Frequency / Demand Completeness",
                "category": "HARD",
                "status": "NOT_EVALUATED",
                "violations_count": 0,
                "evaluated_items_count": 0,
                "evidence": "Demand ledger was not provided; curriculum demand completeness was not evaluated.",
                "details": [],
            }

        # -------------------------------------------------------------
        # HC-05: Venue Capacity Fit
        # -------------------------------------------------------------
        rules["HC-05"] = {
            "code": "HC-05",
            "name": "Venue Capacity Fit",
            "category": "HARD",
            "status": ("FAIL" if report.capacity_clashes > 0 else
                       "NOT_EVALUATED" if report.capacity_unevaluated_items or report.joint_section_slots else
                       "PASS" if report.capacity_evaluated_items else "NOT_APPLICABLE"),
            "violations_count": report.capacity_clashes,
            "evaluated_items_count": report.capacity_evaluated_items,
            "evidence": (f"Compared explicit capacity/enrolment for {report.capacity_evaluated_items} assignments; "
                         f"{report.capacity_clashes} overflows; {report.capacity_unevaluated_items} assignments lack usable metadata. "
                         "Shared-cohort aggregate attendance requires separate verification."),
            "details": [d.message for d in report.details if d.clash_type == "CAPACITY"][:10],
        }

        # -------------------------------------------------------------
        # HC-06: Venue Type Match
        # -------------------------------------------------------------
        rules["HC-06"] = {
            "code": "HC-06",
            "name": "Venue Type Match",
            "category": "HARD",
            "status": "FAIL" if report.room_type_clashes > 0 else "PASS",
            "violations_count": report.room_type_clashes,
            "evaluated_items_count": total_slots,
            "evidence": f"Audited theory/tutorial/practical room modality in both directions; {report.room_type_clashes} mismatches detected.",
            "details": [d.message for d in report.details if d.clash_type in ("ROOM_TYPE", "ROOM_TYPE_CLASH")][:10],
        }

        if (context or {}).get("rooms_deferred"):
            for code, label in (
                ("HC-01", "room exclusivity"),
                ("HC-05", "venue capacity"),
                ("HC-06", "venue type"),
            ):
                rules[code].update(
                    status="DEFERRED",
                    violations_count=0,
                    evaluated_items_count=0,
                    evidence=f"Physical room assignment is pending; {label} was not evaluated and is not a pass.",
                    details=[],
                )

        # -------------------------------------------------------------
        # HC-07: Break / Lunch Block
        # -------------------------------------------------------------
        rules["HC-07"] = {
            "code": "HC-07",
            "name": "Break / Lunch Block",
            "category": "HARD",
            "status": "FAIL" if report.break_clashes > 0 else "PASS",
            "violations_count": report.break_clashes,
            "evaluated_items_count": total_slots,
            "evidence": f"Evaluated configured institutional break blocks; {report.break_clashes} prohibited bookings found.",
            "details": [d.message for d in report.details if d.clash_type in ("BREAK", "BREAK_CLASH", "LAB_BREAK_CROSSING", "LAB_LUNCH_CROSSING")][:10],
        }
        rules["R-07"] = {
            "code": "R-07",
            "name": "Approved Saturday Period 8 policy",
            "category": "HARD",
            "status": "NOT_EVALUATED",
            "violations_count": 0,
            "evaluated_items_count": total_slots,
            "evidence": "Waiting for the verified SAT_P8 policy evaluation.",
            "details": [],
        }

        # -------------------------------------------------------------
        # HC-08: Lab Consecutiveness & Lunch Guard
        # -------------------------------------------------------------
        hc08_violations = report.lab_continuity_clashes + report.lab_start_period_clashes
        rules["HC-08"] = {
            "code": "HC-08",
            "name": "Lab Consecutiveness & Lunch Guard",
            "category": "HARD",
            "status": "FAIL" if hc08_violations > 0 else "PASS",
            "violations_count": hc08_violations,
            "evaluated_items_count": total_slots,
            "evidence": f"Audited multi-period practical sessions: {report.lab_continuity_clashes} continuity/room-switch clashes, {report.lab_start_period_clashes} invalid start period clashes.",
            "details": [d.message for d in report.details if d.clash_type in ("LAB_START_PERIOD", "LAB_ROOM_SWITCH", "LAB_SPLIT_PERIODS", "LAB_BREAK_CROSSING", "LAB_LUNCH_CROSSING", "LAB_MAX_DURATION_EXCEEDED")][:10],
        }

        # -------------------------------------------------------------
        # HC-09: Minors / Honors Protection
        # -------------------------------------------------------------
        hc09_policy = approved_policy("MINORS")
        hc09_na, hc09_na_reason = policy_not_applicable("MINORS")
        hc09_violations = 0
        hc09_details = []
        if hc09_policy and not hc09_na:
            params = hc09_policy["parameters"]
            protected_days = {str(day).upper()[:3] for day in params.get("weekdays", [])}
            protected_periods = {int(period) for period in params.get("periods", [])}
            hc09_scope = str(
                (context or {}).get("minors_honors_scope_mode")
                or params.get("scope_mode")
                or "global"
            ).strip().lower()
            for slot in dict_slots:
                is_minor = (
                    "MINOR" in str(slot.get("subject_code") or slot.get("subject") or "").upper()
                    or "HONOR" in str(slot.get("subject_code") or slot.get("subject") or "").upper()
                    or str(slot.get("subject_type") or slot.get("type") or "").upper() in {"MINORS", "HONORS", "M_H"}
                )
                in_window = str(slot.get("day", "")).upper()[:3] in protected_days and int(slot.get("period") or 0) in protected_periods
                section_has_minors = (
                    self._section_has_hc09_enrollment(slot, hc09_participant_index)
                    if hc09_scope == "section_enrollment"
                    else True
                )
                violates = (is_minor and not in_window) or (
                    not is_minor and section_has_minors and in_window
                )
                if violates:
                    hc09_violations += 1
                    hc09_details.append(f"{slot.get('section')} {slot.get('subject')} at {slot.get('day')} P{slot.get('period')} violates approved Minors/Honors window")
        hc09_status = (
            "NOT_EVALUATED" if not hc09_policy else
            "NOT_APPLICABLE" if hc09_na else
            "FAIL" if hc09_violations else "PASS"
        )
        rules["HC-09"] = {
            "code": "HC-09",
            "name": "Minors / Honors Protection",
            "category": "HARD",
            "status": hc09_status,
            "violations_count": hc09_violations if hc09_policy and not hc09_na else report.special_slot_clashes,
            "evaluated_items_count": total_slots if hc09_policy else 0,
            "evidence": (f"Approved P02 policy {hc09_policy.get('version_id', 'approved')} evaluated {total_slots} candidate periods; {hc09_violations} findings."
                         if hc09_policy and not hc09_na else
                         f"Approved P02 policy declares Minors/Honors protection not applicable: {hc09_na_reason}."
                         if hc09_na else
                         f"Observed {report.special_slot_clashes} findings, but no trusted approved applicability policy is available."),
            "details": (hc09_details[:10] if hc09_policy and not hc09_na else
                        [d.message for d in report.details if "MINOR" in d.clash_type or "HONOR" in d.clash_type][:10]),
        }

        # -------------------------------------------------------------
        # HC-10: 4th Year SL/EL Protection
        # -------------------------------------------------------------
        iv_section_ids = {
            str(s.get("section_record_id") or s.get("section_id"))
            for s in dict_slots
            if (s.get("section_record_id") is not None or s.get("section_id") is not None)
            and selected_section_year(s) == 4
        }
        unresolved_section_years = bool(policy_context_valid) and any(
            selected_section_year(s) is None for s in dict_slots
        )
        hc10_status = (
            "NOT_EVALUATED" if unresolved_section_years else
            "NOT_APPLICABLE" if not iv_section_ids else
            "FAIL" if report.hc10_protection_clashes > 0 else "PASS"
        )
        rules["HC-10"] = {
            "code": "HC-10",
            "name": "4th Year SL/EL Protection",
            "category": "HARD",
            "status": hc10_status,
            "violations_count": report.hc10_protection_clashes,
            "evaluated_items_count": sum(1 for s in dict_slots if selected_section_year(s) == 4),
            "evidence": (
                "Section-year identity is incomplete; HC-10 was not evaluated for every candidate section."
                if unresolved_section_years else
                f"Evaluated approved Year-4 section metadata; {report.hc10_protection_clashes} HC-10 placement violations across {len(iv_section_ids)} senior sections."
            ),
            "details": [d.message for d in report.details if d.clash_type == "HC-10"][:10],
        }

        # -------------------------------------------------------------
        # HC-11: Leadership Morning Exclusion
        # -------------------------------------------------------------
        rules["HC-11"] = {
            "code": "HC-11",
            "name": "Leadership Morning Exclusion",
            "category": "HARD",
            "status": "FAIL" if report.leadership_morning_clashes > 0 else "PASS",
            "violations_count": report.leadership_morning_clashes,
            "evaluated_items_count": len(faculty_members),
            "evidence": f"Audited P1-P2 morning slots for HoD, Deans, and Senior Professors; {report.leadership_morning_clashes} violations.",
            "details": [d.message for d in report.details if d.clash_type == "LEADERSHIP_MORNING"][:10],
        }

        # -------------------------------------------------------------
        # HC-12: Section Weekly Quotas
        # -------------------------------------------------------------
        hc12_policy = approved_policy("WEEKLY_QUOTAS")
        hc12_violations = []
        if hc12_policy:
            expected_by_section = {str(key): int(value) for key, value in hc12_policy["parameters"].get("periods_by_section", {}).items()}
            counts_by_section: Dict[str, int] = {}
            for slot in dict_slots:
                raw_sid = slot.get("section_record_id") or slot.get("section_id")
                sid_val = None
                try:
                    sid_val = str(int(raw_sid))
                except (TypeError, ValueError):
                    pass
                if sid_val is None:
                    name_map = (context or {}).get("section_ids_by_name", {})
                    mapped = name_map.get(str(slot.get("section") or slot.get("section_id") or "").strip().upper())
                    if mapped is not None:
                        sid_val = str(mapped)
                    else:
                        sid_val = str(slot.get("section_id") or slot.get("section") or "")
                if sid_val:
                    counts_by_section[sid_val] = counts_by_section.get(sid_val, 0) + 1

            scoped_sections = set(str(sid) for sid in (section_ids or sections))
            name_map = (context or {}).get("section_ids_by_name", {})
            if name_map:
                scoped_sections |= {str(name_map.get(s.strip().upper(), s)) for s in (section_ids or sections)}

            hc12_violations = [
                f"Section {section_id} has {counts_by_section.get(section_id, 0)} periods; approved weekly quota is {quota}"
                for section_id, quota in expected_by_section.items()
                if (not scoped_sections or section_id in scoped_sections)
                and counts_by_section.get(section_id, 0) != quota
            ]
            hc12_violations.extend(
                f"Section {section_id} has no approved weekly quota" for section_id in (section_ids or sections)
                if scoped_sections and section_id in scoped_sections and section_id not in expected_by_section
            )
        rules["HC-12"] = {
            "code": "HC-12",
            "name": "Section Weekly Quotas",
            "category": "HARD",
            "status": ("NOT_EVALUATED" if not hc12_policy else "FAIL" if hc12_violations else "PASS"),
            "violations_count": len(hc12_violations),
            "evaluated_items_count": len(sections) if hc12_policy else 0,
            "evidence": (f"Compared candidate assignment counts to approved P02 quotas for {len(sections)} section(s)."
                         if hc12_policy else "No trusted approved weekly-quota policy is available."),
            "details": hc12_violations[:10],
        }

        # -------------------------------------------------------------
        # HC-13: Combined Cohort Bundling
        # -------------------------------------------------------------
        tas_policy = approved_policy("TAS")
        required_joint = tas_policy["parameters"].get("required_joint_sessions", []) if tas_policy else []
        hc13_violations = []
        hc13_unverified = []
        if tas_policy:
            for requirement in required_joint:
                group_id = str(requirement.get("group_id") or "<unknown>")
                try:
                    group_sections = {int(value) for value in requirement["section_ids"]}
                    subject_code = str(requirement["subject_code"]).strip().upper()
                    component_type = str(requirement["component_type"]).strip().upper()
                    required_count = requirement["periods"]
                    expected_room = requirement.get("room_code")
                    if (len(group_sections) < 2 or type(required_count) is not int or required_count < 1
                            or component_type not in {"L", "T", "P"} or not subject_code):
                        raise ValueError("invalid field")
                except (KeyError, TypeError, ValueError):
                    hc13_violations.append(f"Approved TAS group {group_id} contains an invalid joint-session requirement")
                    continue

                def _base_course(value: Any) -> str:
                    code = str(value or "").strip().upper()
                    for suffix in ("(L)", "(T)", "(P)"):
                        if code.endswith(suffix):
                            return code[:-len(suffix)].strip()
                    return code

                rooms_deferred = bool((context or {}).get("rooms_deferred"))
                verified_roomless_binding = None
                if rooms_deferred:
                    for candidate_group in (context or {}).get("verified_solver_combined_groups", []):
                        if not isinstance(candidate_group, dict) or candidate_group.get("policy_exact_binding") is not True:
                            continue
                        if (str(candidate_group.get("group_id") or "") != group_id
                                or set(candidate_group.get("section_ids") or []) != group_sections
                                or _base_course(candidate_group.get("subject_code")) != _base_course(subject_code)
                                or str(candidate_group.get("component_type") or "").strip().upper() != component_type
                                or candidate_group.get("periods") != required_count):
                            continue
                        verified_roomless_binding = candidate_group
                        break

                matched_by_section: Dict[int, List[Dict[str, Any]]] = {sid: [] for sid in group_sections}
                malformed_member = False
                for slot in dict_slots:
                    try:
                        raw_sec_id = slot.get("section_record_id") if slot.get("section_record_id") is not None else slot.get("section_id")
                        slot_section_id = int(raw_sec_id)
                    except (TypeError, ValueError):
                        continue
                    if (slot_section_id in group_sections
                            and _base_course(slot.get("subject_code") or slot.get("subject")) == _base_course(subject_code)
                            and str(slot.get("subject_type") or slot.get("type") or "").strip().upper() == component_type):
                        matched_by_section[slot_section_id].append(slot)

                by_coordinate: Dict[tuple[str, int], Dict[int, List[Dict[str, Any]]]] = {}
                for section_id, members in matched_by_section.items():
                    for slot in members:
                        day = str(slot.get("day") or "").strip().upper()[:3]
                        period = slot.get("period")
                        if not day or type(period) is not int or period < 1:
                            malformed_member = True
                            continue
                        by_coordinate.setdefault((day, period), {}).setdefault(section_id, []).append(slot)

                complete = 0
                for coordinate, member_rows in by_coordinate.items():
                    if not (set(member_rows) & group_sections):
                        continue
                    if set(member_rows) != group_sections or any(len(member_rows.get(sid, [])) != 1 for sid in group_sections):
                        hc13_violations.append(f"Joint group {group_id} is not represented exactly once for every section at {coordinate[0]} P{coordinate[1]}")
                        continue
                    rows_for_coordinate = [member_rows[sid][0] for sid in sorted(group_sections)]
                    if rooms_deferred:
                        if verified_roomless_binding is None:
                            hc13_unverified.append(
                                f"Joint group {group_id} has no exact solver-verified binding for room-pending validation"
                            )
                            continue
                        exact_ids = verified_roomless_binding.get("subject_ids_by_section") or {}
                        if any(exact_ids.get(str(sid)) != row.get("subject_id")
                               for sid, row in zip(sorted(group_sections), rows_for_coordinate)):
                            hc13_violations.append(
                                f"Joint group {group_id} has candidate rows that do not match its verified section/component binding"
                            )
                            continue
                    else:
                        rooms_at_coordinate = {
                            ConstraintRules.canonical_room_code(
                                str(row.get("room_code") or row.get("room") or row.get("room_id") or "")
                            )
                            for row in rows_for_coordinate
                        }
                        if "" in rooms_at_coordinate or len(rooms_at_coordinate) != 1:
                            hc13_violations.append(f"Joint group {group_id} does not share one verified room at {coordinate[0]} P{coordinate[1]}")
                            continue
                        actual_room = next(iter(rooms_at_coordinate))
                        if expected_room:
                            if ConstraintRules.canonical_room_code(actual_room) != ConstraintRules.canonical_room_code(str(expected_room)):
                                hc13_violations.append(f"Joint group {group_id} uses {actual_room}, not approved room {expected_room}")
                                continue

                    if requirement.get("faculty_mode") == "SHARED_LEAD":
                        lead_keys = {
                            re.sub(r"[^A-Z0-9]", "", str(row.get("lead_faculty") or row.get("faculty_id") or row.get("faculty") or "").upper())
                            for row in rows_for_coordinate
                        }
                        if "" in lead_keys:
                            hc13_unverified.append(f"Joint group {group_id} lacks shared lead faculty evidence at {coordinate[0]} P{coordinate[1]}")
                            continue
                        if len(lead_keys) != 1:
                            hc13_violations.append(f"Joint group {group_id} does not retain its approved shared lead faculty at {coordinate[0]} P{coordinate[1]}")
                            continue
                        faculty_ids = [row.get("faculty_id") for row in rows_for_coordinate]
                        if any(type(faculty_id) is not int or faculty_id < 1 for faculty_id in faculty_ids):
                            hc13_unverified.append(f"Joint group {group_id} lacks stable faculty ID evidence at {coordinate[0]} P{coordinate[1]}")
                            continue
                        if len(set(faculty_ids)) != 1:
                            hc13_violations.append(f"Joint group {group_id} does not retain one shared faculty ID at {coordinate[0]} P{coordinate[1]}")
                            continue

                    enrollments: list[int] = []
                    capacities: list[int] = []
                    for row in rows_for_coordinate:
                        enrollment = row.get("student_count", row.get("section_strength"))
                        capacity = row.get("room_capacity")
                        if not isinstance(enrollment, int) or enrollment < 1 or (
                            not rooms_deferred and (not isinstance(capacity, int) or capacity < 1)
                        ):
                            malformed_member = True
                            continue
                        enrollments.append(enrollment)
                        if isinstance(capacity, int):
                            capacities.append(capacity)
                    if len(enrollments) != len(group_sections) or (
                        not rooms_deferred and len(capacities) != len(group_sections)
                    ):
                        hc13_unverified.append(f"Joint group {group_id} has missing enrollment or room capacity evidence at {coordinate[0]} P{coordinate[1]}")
                        continue
                    if rooms_deferred:
                        expected_capacity = (
                            verified_roomless_binding.get("capacity_needed")
                            if verified_roomless_binding is not None
                            else None
                        )
                        if not isinstance(expected_capacity, int) or expected_capacity != sum(enrollments):
                            hc13_violations.append(
                                f"Joint group {group_id} has verified aggregate enrollment {expected_capacity}, not the candidate enrollment total {sum(enrollments)}"
                            )
                            continue
                    elif capacities and min(capacities) < sum(enrollments):
                        hc13_violations.append(
                            f"Joint group {group_id} room capacity {min(capacities)} is below combined enrollment {sum(enrollments)}"
                        )
                        continue
                    complete += 1

                if malformed_member:
                    hc13_unverified.append(f"Joint group {group_id} has malformed coordinate, enrollment, or capacity evidence")
                if any(len(matched_by_section[sid]) != required_count for sid in group_sections):
                    hc13_violations.append(
                        f"Joint group {group_id} has per-section demand counts "
                        f"{ {sid: len(matched_by_section[sid]) for sid in sorted(group_sections)} }, expected exactly {required_count}"
                    )
                if complete != required_count:
                    hc13_violations.append(f"Joint group {group_id} has {complete}/{required_count} fully shared, capacity-verified periods")
        hc13_na = bool(
            tas_policy
            and not required_joint
            and str((tas_policy.get("parameters") or {}).get("not_applicable_reason", "")).strip()
        )
        hc13_status = (
            "NOT_EVALUATED" if not tas_policy else
            "NOT_APPLICABLE" if hc13_na else
            "NOT_EVALUATED" if hc13_unverified else
            "FAIL" if hc13_violations else "PASS"
        )
        rules["HC-13"] = {
            "code": "HC-13",
            "name": "Combined Cohort Bundling",
            "category": "HARD",
            "status": hc13_status,
            "violations_count": len(hc13_violations),
            "evaluated_items_count": len(required_joint),
            "evidence": (f"Approved P02 TAS policy evaluated {len(required_joint)} required joint-session group(s); "
                         f"{'physical venue capacity is deferred for room-pending generation.' if (context or {}).get('rooms_deferred') else 'aggregate enrollment capacity was checked.'}"
                         if tas_policy and not hc13_na else
                         f"Approved P02 TAS policy declares no joint cohorts: {(tas_policy.get('parameters') or {}).get('not_applicable_reason')}"
                         if tas_policy and hc13_na else "No trusted approved TAS/joint-cohort policy is available."),
            "details": (hc13_violations + hc13_unverified)[:10],
        }

        # -------------------------------------------------------------
        # HC-14: Mid-Week Library Placement
        # -------------------------------------------------------------
        library_policy = approved_policy("LIBRARY")
        hc14_na, hc14_na_reason = policy_not_applicable("LIBRARY")
        hc14_violations = []
        if library_policy and not hc14_na:
            params = library_policy["parameters"]
            raw_required = params.get("required_periods_by_section", {})
            required_by_section = {}
            if not isinstance(raw_required, dict):
                hc14_violations.append("Approved Library policy has an invalid required-period mapping")
            else:
                for key, value in raw_required.items():
                    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                        hc14_violations.append(f"Section {key} has an invalid approved Library count")
                    else:
                        required_by_section[str(key)] = value
            raw_allowed_days = params.get("allowed_days", [])
            raw_allowed_periods = params.get("allowed_periods", [])
            allowed_days = {str(day).strip().upper()[:3] for day in raw_allowed_days if str(day).strip()} if isinstance(raw_allowed_days, list) else set()
            allowed_periods = {
                period for period in raw_allowed_periods
                if type(period) is int
            } if isinstance(raw_allowed_periods, list) else set()
            for section_id in (section_ids or sections):
                if section_id not in required_by_section:
                    hc14_violations.append(f"Section {section_id} has no approved library requirement")
                    continue
                expected_library_count = required_by_section[section_id]
                if expected_library_count > 0 and (not allowed_days or not allowed_periods):
                    hc14_violations.append(
                        f"Section {section_id} has positive approved Library demand but no usable approved window"
                    )
                def is_library_component(slot: dict[str, Any]) -> bool:
                    # Keep independent HC-14 classification in parity with
                    # CPSATSolver.is_library_subject; legacy 22LB* prefixes require opt-in.
                    from solver.legacy_compat import is_legacy_subject_aliases_enabled
                    code = str(slot.get("subject_code") or slot.get("subject") or "").strip().upper()
                    kind = str(slot.get("subject_type") or slot.get("type") or "").strip().upper()
                    name = str(slot.get("subject_name") or slot.get("name") or "").strip().upper()
                    return (
                        (is_legacy_subject_aliases_enabled() and code.startswith("22LB"))
                        or code in {"LIB", "LIBRARY"}
                        or kind in {"LIB", "LIBRARY"}
                        or "LIBRARY" in code
                        or "LIBRARY" in name
                    )

                library_rows = [
                    slot for slot in dict_slots
                    if str(slot.get("section_record_id") or slot.get("section_id") or "") == section_id
                    and is_library_component(slot)
                ]
                if len(library_rows) != expected_library_count:
                    hc14_violations.append(f"Section {section_id} has {len(library_rows)} library periods; approved requirement is {expected_library_count}")
                hc14_violations.extend(
                    f"Section {section_id} library period {row.get('day')} P{row.get('period')} is outside the approved window"
                    for row in library_rows
                    if str(row.get("day", "")).upper()[:3] not in allowed_days or int(row.get("period") or 0) not in allowed_periods
                )
        rules["HC-14"] = {
            "code": "HC-14",
            "name": "Mid-Week Library Placement",
            "category": "HARD",
            "status": (
                "NOT_EVALUATED" if not library_policy else
                "NOT_APPLICABLE" if hc14_na else
                "FAIL" if hc14_violations else "PASS"
            ),
            "violations_count": len(hc14_violations),
            "evaluated_items_count": len(sections) if (library_policy and not hc14_na) else 0,
            "evidence": (
                f"Approved P02 policy declares library placement not applicable: {hc14_na_reason}."
                if hc14_na else
                (f"Compared library assignment count and placement to the approved P02 policy for {len(sections)} section(s)."
                 if library_policy else "No trusted approved library policy is available.")
            ),
            "details": hc14_violations[:10],
        }

        # -------------------------------------------------------------
        # HC-15: Approved Counselling Window
        # -------------------------------------------------------------
        counselling_policy = approved_policy("COUNSELLING")
        hc15_na, hc15_na_reason = policy_not_applicable("COUNSELLING")
        hc15_violations = []
        if counselling_policy and not hc15_na:
            params = counselling_policy["parameters"]
            counselling_day = str(params["day"]).upper()[:3]
            counselling_period = int(params["period"])
            hc15_violations = [
                f"Teaching assignment {slot.get('section')} {slot.get('subject')} occupies approved counselling lock {counselling_day} P{counselling_period}"
                for slot in dict_slots
                if str(slot.get("day", "")).upper()[:3] == counselling_day
                and int(slot.get("period") or 0) == counselling_period
                and str(slot.get("subject_type") or slot.get("type") or "").upper() != "COUNSELLING"
                and "COUNSELL" not in str(slot.get("subject_code") or slot.get("subject") or "").upper()
            ]
        rules["HC-15"] = {
            "code": "HC-15",
            "name": "Approved Counselling Window",
            "category": "HARD",
            "status": ("NOT_EVALUATED" if not counselling_policy else
                       "NOT_APPLICABLE" if hc15_na else
                       "FAIL" if hc15_violations else "PASS"),
            "violations_count": len(hc15_violations),
            "evaluated_items_count": total_slots if counselling_policy else 0,
            "evidence": (f"Approved P02 policy declares counselling lock not applicable: {hc15_na_reason}."
                         if hc15_na else
                         f"Checked {total_slots} candidate periods against approved counselling lock {counselling_policy['parameters']['day']} P{counselling_policy['parameters']['period']}."
                         if counselling_policy else "No trusted approved counselling policy is available."),
            "details": hc15_violations[:10],
        }

        # P02 topics with explicit, machine-checkable meanings. These extra
        # rows are acceptance gates; they never relax the legacy HC/R-07 caps.
        def topic_policy_status(topic: str):
            record = approved_policy(topic)
            if record is None:
                return None, {}, False, "No tenant/year/scope-verified approved policy is available."
            params = record.get("parameters", {})
            not_applicable, reason = policy_not_applicable(topic)
            return record, params, not_applicable, reason

        sat_record, sat_params, sat_na, sat_reason = topic_policy_status("SAT_P8")
        sat_day = str(sat_params.get("day", "")).upper()[:3]
        sat_period = sat_params.get("period")
        sat_windows = sat_params.get("blocked_windows")
        has_generic_windows = isinstance(sat_windows, list)
        sat_supported = bool(
            sat_record and (sat_na or (
                type(sat_params.get("blocked")) is bool
                and (
                    has_generic_windows
                    or (sat_day == "SAT" and type(sat_period) is int and sat_period == 8)
                )
            ))
        )
        sat_violations = []
        if sat_supported and not sat_na and sat_params.get("blocked") is True:
            if has_generic_windows:
                blocked_targets = [
                    (
                        str(w.get("day", "")).strip().upper()[:3],
                        w.get("period"),
                        {str(s).strip().upper() for s in (w.get("shift_codes") or []) if str(s).strip()},
                    )
                    for w in sat_windows if isinstance(w, dict)
                ]
                for row in dict_slots:
                    r_day = str(row.get("day", "")).strip().upper()[:3]
                    r_period = row.get("period")
                    r_shift = str(row.get("shift_code") or row.get("shift_id") or "").strip().upper()
                    for b_day, b_period, b_shifts in blocked_targets:
                        if r_day == b_day and r_period == b_period and (not b_shifts or r_shift in b_shifts):
                            sat_violations.append(
                                f"{row.get('section')} {row.get('subject')} occupies approved blocked slot {b_day} P{b_period}"
                            )
                            break
            else:
                sat_violations = [
                    f"{row.get('section')} {row.get('subject')} occupies approved blocked slot {sat_day} P{sat_period}"
                    for row in dict_slots
                    if str(row.get("day", "")).strip().upper()[:3] == sat_day and row.get("period") == sat_period
                ]
        rules["P02-SAT-P8"] = {
            "code": "P02-SAT-P8", "name": "Approved Saturday P8 policy", "category": "HARD",
            "status": ("NOT_EVALUATED" if not sat_supported else "NOT_APPLICABLE" if sat_na else "FAIL" if sat_violations else "PASS"),
            "violations_count": len(sat_violations), "evaluated_items_count": total_slots if sat_supported else 0,
            "evidence": (f"Checked candidate slots against approved {sat_day} P{sat_period} block={sat_params.get('blocked')}."
                         if sat_supported and not sat_na else f"Approved policy declares SAT_P8 not applicable: {sat_reason}."
                         if sat_supported and sat_na else "SAT_P8 policy is missing or malformed; it was not independently evaluated."),
            "details": sat_violations[:10],
        }
        # Compatibility row for legacy reports. It mirrors the policy-backed
        # gate exactly and cannot independently impose a static prohibition.
        rules["R-07"] = {
            "code": "R-07", "name": "Approved Saturday Period 8 policy", "category": "HARD",
            "status": rules["P02-SAT-P8"]["status"],
            "violations_count": len(sat_violations),
            "evaluated_items_count": total_slots if sat_record else 0,
            "evidence": rules["P02-SAT-P8"]["evidence"],
            "details": sat_violations[:10],
        }

        lab_record, lab_params, lab_na, lab_reason = topic_policy_status("LAB_SPAN")
        lab_maximum = min(12, max(1, int(lab_params.get("max_continuous_periods") or 12))) if lab_record and not lab_na else 12
        lab_groups: Dict[tuple, set[int]] = {}
        if lab_record and not lab_na:
            for row in dict_slots:
                if str(row.get("subject_type") or row.get("type") or "").upper() not in {"P", "LAB", "PRACTICAL"}:
                    continue
                key = (str(row.get("section_id") or row.get("section") or ""),
                       str(row.get("subject_code") or row.get("subject") or "").upper(),
                       str(row.get("day", "")).upper())
                lab_groups.setdefault(key, set()).add(int(row.get("period") or 0))
        lab_violations = []
        for key, periods in lab_groups.items():
            ordered = sorted(periods)
            run = [ordered[0]] if ordered else []
            for period in ordered[1:]:
                if period == run[-1] + 1:
                    run.append(period)
                else:
                    if len(run) > lab_maximum:
                        lab_violations.append(f"{key[0]} {key[1]} {key[2]} contiguous span {len(run)} exceeds approved cap {lab_maximum}")
                    run = [period]
            if len(run) > lab_maximum:
                lab_violations.append(f"{key[0]} {key[1]} {key[2]} contiguous span {len(run)} exceeds approved cap {lab_maximum}")
        rules["P02-LAB-SPAN"] = {
            "code": "P02-LAB-SPAN", "name": "Approved practical span cap", "category": "HARD",
            "status": ("NOT_EVALUATED" if not lab_record else "NOT_APPLICABLE" if lab_na else "FAIL" if lab_violations else "PASS"),
            "violations_count": len(lab_violations), "evaluated_items_count": len(lab_groups) if lab_record else 0,
            "evidence": (f"Applied effective practical span cap min(technical ceiling 12, approved {lab_params.get('max_continuous_periods')})={lab_maximum}."
                         if lab_record and not lab_na else f"Approved policy declares LAB_SPAN not applicable: {lab_reason}."
                         if lab_na else "LAB_SPAN was not independently evaluated."),
            "details": lab_violations[:10],
        }

        gpu_record, gpu_params, gpu_na, gpu_reason = topic_policy_status("GPU_ROOMS")
        gpu_map = gpu_params.get("course_room_codes", {}) if gpu_record and not gpu_na else {}
        gpu_violations = []
        rooms_deferred = bool((context or {}).get("rooms_deferred"))
        if gpu_record and not gpu_na:
            if not gpu_map:
                gpu_violations.append("Approved GPU_ROOMS policy has no executable course-to-room mapping")
            for row in (() if rooms_deferred else dict_slots):
                component_type = str(row.get("subject_type") or row.get("type") or "").strip().upper()
                course = str(row.get("subject_code") or row.get("subject") or "").strip().upper()
                if component_type not in {"P", "LAB", "PRACTICAL"} and not course.endswith("(P)"):
                    continue
                policy_course = course
                for component_suffix in ("(P)", "(T)"):
                    if policy_course.endswith(component_suffix):
                        policy_course = policy_course[:-len(component_suffix)].strip()
                        break
                mapped_codes = gpu_map.get(course) or gpu_map.get(policy_course)
                if mapped_codes:
                    allowed = {ConstraintRules.canonical_room_code(str(code)) for code in mapped_codes}
                    room_code = ConstraintRules.canonical_room_code(str(row.get("room_code") or row.get("room") or ""))
                    if room_code not in allowed:
                        gpu_violations.append(f"{course} uses room {room_code or '<missing>'}; approved rooms are {sorted(allowed)}")
        rules["P02-GPU-ROOMS"] = {
            "code": "P02-GPU-ROOMS", "name": "Approved course-specific room routing", "category": "HARD",
            "status": ("NOT_EVALUATED" if not gpu_record else "NOT_APPLICABLE" if gpu_na else
                       "DEFERRED" if rooms_deferred else "FAIL" if gpu_violations else "PASS"),
            "violations_count": 0 if rooms_deferred else len(gpu_violations),
            "evaluated_items_count": 0 if rooms_deferred else len(dict_slots) if gpu_record else 0,
            "evidence": ((
                             "Physical room assignment is pending; GPU routing was not evaluated because the approved policy has no executable course-to-room mapping."
                             if not gpu_map else
                             f"Physical room assignment is pending; approved GPU routing across {len(gpu_map)} course mapping(s) was not evaluated."
                         ) if gpu_record and not gpu_na and rooms_deferred else
                         "Approved GPU_ROOMS policy has no executable course-to-room mapping."
                         if gpu_record and not gpu_na and not gpu_map else
                         f"Independently checked {len(gpu_map)} approved course-to-room mapping(s)."
                         if gpu_record and not gpu_na else f"Approved policy declares GPU_ROOMS not applicable: {gpu_reason}."
                         if gpu_na else "GPU_ROOMS was not independently evaluated."),
            "details": gpu_violations[:10],
        }

        bell_record, bell_params, bell_na, bell_reason = topic_policy_status("BELL_TIMES")
        bell_shift_calendars = bell_params.get("shift_calendars", {}) if bell_record and not bell_na else {}
        bell_allowed = (
            {
                shift: {
                    (str(item["day"]).upper()[:3], int(item["period"]))
                    for item in calendar.get("periods", [])
                }
                for shift, calendar in bell_shift_calendars.items()
            }
            if bell_shift_calendars else
            ({"*": {(str(item["day"]).upper()[:3], int(item["period"]))
                    for item in bell_params.get("periods", [])}} if bell_record and not bell_na else {})
        )
        bell_violations = []
        if bell_record and not bell_na:
            section_shift_codes = (context or {}).get("section_shift_codes_by_name", {})
            section_shift_codes = {
                str(section).strip().upper(): str(shift).strip().upper()
                for section, shift in section_shift_codes.items()
            } if isinstance(section_shift_codes, dict) else {}
            for row in dict_slots:
                day = str(row.get("day") or "").strip().upper()[:3]
                raw_period = row.get("period")
                try:
                    period = int(raw_period) if not isinstance(raw_period, bool) else None
                except (TypeError, ValueError):
                    period = None
                if bell_shift_calendars:
                    section = str(row.get("section") or "").strip().upper()
                    shift = str(row.get("shift_code") or section_shift_codes.get(section) or "").strip().upper()
                    shift_grid = bell_allowed.get(shift)
                    valid = shift_grid is not None and (day, period) in shift_grid
                    scope = f"shift {shift or 'UNKNOWN'} "
                else:
                    valid = (day, period) in bell_allowed.get("*", set())
                    scope = ""
                if not valid:
                    bell_violations.append(
                        f"Candidate slot {row.get('day')} P{raw_period} is outside the approved {scope}bell-time grid"
                    )
        approved_coordinate_count = sum(len(value) for value in bell_allowed.values())
        rules["P02-BELL-TIMES"] = {
            "code": "P02-BELL-TIMES", "name": "Approved teaching calendar coordinates", "category": "HARD",
            "status": ("NOT_EVALUATED" if not bell_record else "NOT_APPLICABLE" if bell_na else "FAIL" if bell_violations else "PASS"),
            "violations_count": len(bell_violations), "evaluated_items_count": total_slots if bell_record else 0,
            "evidence": (f"Checked all {total_slots} candidate periods against {approved_coordinate_count} approved calendar coordinates across {len(bell_allowed)} calendar scope(s)."
                         if bell_record and not bell_na else f"Approved policy declares BELL_TIMES not applicable: {bell_reason}."
                         if bell_na else "BELL_TIMES was not independently evaluated."),
            "details": bell_violations[:10],
        }

        section_years = (context or {}).get("section_years_by_id", {})
        from backend.solver.csat_solver import CPSATSolver
        for topic, default_year in (("YEAR3_SL", 3), ("YEAR4_SL", 4)):
            record, params, not_applicable, reason = topic_policy_status(topic)
            raw_target_years = params.get("target_years")
            target_years = (
                {int(y) for y in raw_target_years}
                if isinstance(raw_target_years, list) and raw_target_years
                else {default_year}
            )
            allowed = {
                (str(slot.get("day", "")).strip().upper()[:3], slot.get("period"))
                for slot in params.get("allowed_slots", []) if isinstance(slot, dict)
            }
            relevant = []
            unresolved = False
            for row in dict_slots:
                if not CPSATSolver.is_sl_subject(
                    row.get("subject_code") or row.get("subject"),
                    row.get("subject_type") or row.get("type"),
                    row.get("subject_name") or row.get("name"),
                ):
                    continue
                try:
                    sid = int(row.get("section_id"))
                    year = section_years.get(sid, section_years.get(str(sid)))
                except (TypeError, ValueError):
                    year = None
                if year is None:
                    unresolved = True
                elif int(year) in target_years:
                    relevant.append(row)
            violations = [
                f"{row.get('section')} {row.get('subject')} at {row.get('day')} P{row.get('period')} is outside the approved window"
                for row in relevant
                if (str(row.get("day", "")).strip().upper()[:3], row.get("period")) not in allowed
            ]
            if not record:
                rule_status, evidence = "NOT_EVALUATED", f"{topic} policy is missing or not tenant/year verified."
            elif not_applicable:
                rule_status, evidence = "NOT_APPLICABLE", f"Approved policy declares {topic} not applicable: {reason}."
            elif unresolved or not allowed:
                rule_status, evidence = "NOT_EVALUATED", f"{topic} allowed slots or selected section-year identities are incomplete."
            else:
                rule_status = "FAIL" if violations else "PASS"
                years_label = ",".join(str(y) for y in sorted(target_years))
                evidence = f"Checked {len(relevant)} Year-{years_label} SL rows against {len(allowed)} exact coordinates."
            rules[f"P02-{topic}"] = {
                "code": f"P02-{topic}", "name": f"Approved {topic} placement", "category": "HARD",
                "status": rule_status, "violations_count": len(violations),
                "evaluated_items_count": len(relevant), "evidence": evidence,
                "details": violations[:10],
            }

        credits_record, credits_params, credits_na, credits_reason = topic_policy_status("CREDITS")
        source_manifest = (context or {}).get("credits_source_manifest")
        expected_credit: dict[tuple[int, str, str], int] = {}
        manifest_unresolved = not isinstance(source_manifest, list) or not source_manifest
        if isinstance(source_manifest, list) and source_manifest:
            for item in source_manifest:
                if (not isinstance(item, dict) or set(item) != {
                    "section_id", "subject_code", "component_type", "weekly_periods",
                } or type(item.get("section_id")) is not int
                        or type(item.get("weekly_periods")) is not int
                        or not isinstance(item.get("subject_code"), str)
                        or not isinstance(item.get("component_type"), str)):
                    manifest_unresolved = True
                    continue
                key = (item["section_id"], item["subject_code"].strip().upper(), item["component_type"].strip().upper())
                if key in expected_credit:
                    manifest_unresolved = True
                expected_credit[key] = item["weekly_periods"]
            canonical_manifest = [
                {"section_id": sid, "subject_code": code, "component_type": kind, "weekly_periods": periods}
                for (sid, code, kind), periods in sorted(expected_credit.items())
            ]
            actual_digest = hashlib.sha256(json.dumps(
                canonical_manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            ).encode("utf-8")).hexdigest().upper()
            is_partial_scope = bool(sections and len(sections) < 44)
            if is_partial_scope and len(canonical_manifest) < (credits_params.get("component_count") or 680):
                pass
            elif (len(canonical_manifest) != credits_params.get("component_count")
                    or actual_digest != str(credits_params.get("component_manifest_sha256", "")).upper()):
                manifest_unresolved = True
        credit_counts: Dict[tuple, int] = defaultdict(int)
        credit_violations = []
        credit_unresolved = False
        credit_alias_matches = []
        try:
            from backend.solver.demand_ledger import canonical_component_identity
        except ImportError:
            from solver.demand_ledger import canonical_component_identity
        for row in dict_slots:
            raw_sid = row.get("section_record_id") or row.get("section_id")
            sid = None
            try:
                sid = int(raw_sid)
            except (TypeError, ValueError):
                name_map = (context or {}).get("section_ids_by_name", {})
                sid = name_map.get(str(row.get("section") or row.get("section_id") or "").strip().upper())
            if sid is None:
                credit_unresolved = True
                continue
            code = str(row.get("subject_code") or row.get("subject") or "").strip().upper()
            for suffix in ("(L)", "(T)", "(P)"):
                if code.endswith(suffix):
                    code = code[:-len(suffix)].strip()
                    break
            kind = str(row.get("subject_type") or row.get("type") or "").strip().upper()
            # IDP is the scheduling label. The approved credit manifest binds
            # the original lecture/practical component rather than that label.
            if kind == "IDP" and row.get("source_component_type") in ("L", "P"):
                kind = row["source_component_type"]
            key = (sid, code, kind)
            canonical_key = canonical_component_identity(
                sid,
                code,
                kind,
                legacy_aliases=(context or {}).get("legacy_component_aliases"),
            )
            mapped_key = canonical_key[:3]
            alias = canonical_key[3]
            # Reuse the demand ledger's exact alias only when its canonical
            # target exists in this digest-verified approved source manifest.
            # Otherwise preserve the original identity and fail closed.
            if alias and mapped_key in expected_credit:
                key = mapped_key
                credit_alias_matches.append({"section_id": sid, "subject_code": code, "alias": alias})
            if key not in expected_credit:
                credit_violations.append(f"Candidate component {key} has no approved weekly_periods record")
            credit_counts[key] += 1
        for key, target in expected_credit.items():
            if credit_counts.get(key, 0) != target:
                credit_violations.append(f"Component {key} has {credit_counts.get(key, 0)} scheduled periods; approved weekly_periods={target}")
        if not credits_record:
            credit_status, credit_evidence = "NOT_EVALUATED", "CREDITS policy is missing or not tenant/year verified."
        elif credits_na:
            # A typed not-applicable decision disables this rule for the
            # selected scope. Do not leave candidate-versus-empty-manifest
            # findings attached to a NOT_APPLICABLE status; downstream gates
            # correctly treat those counts as hard violations.
            credit_violations = []
            credit_status, credit_evidence = "NOT_APPLICABLE", f"Approved CREDITS is not applicable: {credits_reason}."
        elif credit_unresolved or manifest_unresolved:
            credit_status, credit_evidence = "NOT_EVALUATED", "Approved digest-bound CREDITS source manifest or candidate component identity is missing, duplicate, or stale."
        else:
            credit_status = "FAIL" if credit_violations else "PASS"
            credit_evidence = (
                f"Reconciled {len(expected_credit)} digest-bound component records in weekly_periods; "
                f"applied {len(credit_alias_matches)} exact source-backed identity aliases; no credit conversion was applied."
            )
        rules["P02-CREDITS"] = {
            "code": "P02-CREDITS", "name": "Weekly-period source demand reconciliation", "category": "HARD",
            "status": credit_status, "violations_count": len(credit_violations),
            "evaluated_items_count": len(expected_credit), "evidence": credit_evidence,
            "details": credit_violations[:10], "identity_alias_matches": credit_alias_matches[:50],
        }

        # -------------------------------------------------------------
        # Soft Constraints (SC-01 to SC-12)
        # -------------------------------------------------------------
        def unevaluated_soft_rule(code: str, name: str, reason: str) -> Dict[str, Any]:
            return {
                "code": code, "name": name, "category": "SOFT",
                "status": "NOT_EVALUATED", "violations_count": 0,
                "evaluated_items_count": 0,
                "evidence": f"{reason} No soft-constraint result is claimed.",
                "details": [],
            }

        # SC-01: faculty-ID scoped weekly workload and relief policy.
        _relief_record, _relief_params, relief_na, relief_reason = topic_policy_status("RELIEF")
        relief_manifest = (context or {}).get("relief_source_manifest")
        relief_limits: dict[int, int] = {}
        relief_manifest_unresolved = not isinstance(relief_manifest, list) or not relief_manifest
        if isinstance(relief_manifest, list) and relief_manifest:
            normalized_manifest = []
            limits_by_cadre = _relief_params.get("limits_by_cadre", {})
            for item in relief_manifest:
                if (not isinstance(item, dict) or set(item) != {"faculty_id", "cadre", "relief_periods"}
                        or type(item.get("faculty_id")) is not int
                        or not isinstance(item.get("cadre"), str)
                        or type(item.get("relief_periods")) is not int):
                    relief_manifest_unresolved = True
                    continue
                faculty_id = item["faculty_id"]
                cadre = item["cadre"].strip().upper()
                normalized_manifest.append({
                    "faculty_id": faculty_id, "cadre": cadre,
                    "relief_periods": item["relief_periods"],
                })
                if faculty_id in relief_limits:
                    relief_manifest_unresolved = True
                cadre_limit = limits_by_cadre.get(cadre)
                if not isinstance(cadre_limit, dict) or type(cadre_limit.get("weekly_limit")) is not int:
                    relief_manifest_unresolved = True
                    continue
                net_limit = cadre_limit["weekly_limit"] - item["relief_periods"]
                if net_limit < 0:
                    relief_manifest_unresolved = True
                    continue
                relief_limits[faculty_id] = net_limit
            normalized_manifest.sort(key=lambda row: (row["faculty_id"], row["cadre"], row["relief_periods"]))
            manifest_digest = hashlib.sha256(json.dumps(
                normalized_manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            ).encode("utf-8")).hexdigest().upper()
            if (len(normalized_manifest) != _relief_params.get("faculty_count")
                    or manifest_digest != str(_relief_params.get("faculty_manifest_sha256", "")).upper()):
                relief_manifest_unresolved = True
        relief_counts: Dict[int, int] = defaultdict(int)
        relief_unresolved = False
        relief_violations = []
        for row in dict_slots:
            fid = row.get("faculty_id")
            if type(fid) is not int or fid not in relief_limits:
                relief_unresolved = True
                continue
            relief_counts[fid] += 1
        for fid, effective in relief_limits.items():
            if relief_counts.get(fid, 0) > effective:
                relief_violations.append(
                    f"Faculty {fid} has {relief_counts[fid]} contact periods; approved net weekly limit is {effective}"
                )
        if not _relief_record:
            relief_status, relief_evidence = "NOT_EVALUATED", "RELIEF policy is missing or not tenant/year verified."
        elif relief_na:
            relief_status, relief_evidence = "NOT_APPLICABLE", f"Approved RELIEF policy declares this scope not applicable: {relief_reason}."
        elif relief_unresolved or relief_manifest_unresolved:
            relief_status, relief_evidence = "NOT_EVALUATED", "RELIEF source manifest is missing, stale, duplicated, or does not cover candidate faculty IDs."
        else:
            relief_status = "FAIL" if relief_violations else "PASS"
            relief_evidence = f"Checked weekly contact counts against {len(relief_limits)} manifest-bound faculty limits after relief periods."
        rules["SC-01"] = {
            "code": "SC-01",
            "name": "Faculty Workload Equity",
            "category": "SOFT",
            "status": relief_status,
            "violations_count": len(relief_violations),
            "evaluated_items_count": len(relief_limits),
            "evidence": relief_evidence,
            "details": relief_violations[:10],
        }

        # SC-02: Daily Faculty Fatigue
        rules["SC-02"] = unevaluated_soft_rule(
            "SC-02", "Daily Faculty Fatigue",
            "Daily faculty contact-period observations are available, but no approved daily cap/scope and exact independent evaluator are connected.",
        )

        # SC-03: Faculty Subject Preference
        rules["SC-03"] = unevaluated_soft_rule(
            "SC-03", "Faculty Subject Preference",
            "Preference evidence is summarized in raw_metrics where supplied, but approved ranking and qualification-match semantics are unavailable.",
        )

        # SC-04: Theory Day Spreading
        rules["SC-04"] = unevaluated_soft_rule(
            "SC-04", "Theory Day Spreading",
            "Same-day theory-session observations are available, but approved day-spreading targets/exceptions and an exact evaluator are not connected.",
        )

        # SC-05: Room Capacity Matching
        rules["SC-05"] = unevaluated_soft_rule(
            "SC-05", "Room Capacity Matching",
            "Room capacity waste and fit observations are included in raw_metrics; an approved room-utilization target is required before scoring.",
        )

        # SC-06: GPU Lab Suitability
        rules["SC-06"] = unevaluated_soft_rule(
            "SC-06", "GPU Lab Suitability",
            "Explicit GPU requirement/capability observations are included in raw_metrics; approved course and venue suitability mappings are required before scoring.",
        )

        # SC-07: Campus Block Locality
        rules["SC-07"] = unevaluated_soft_rule(
            "SC-07", "Campus Block Locality",
            "Observed adjacent-block transitions do not evaluate an approved transit matrix, passing-time rule, or campus-locality target.",
        )

        # SC-08: Anti-Homogenization
        rules["SC-08"] = unevaluated_soft_rule(
            "SC-08", "Anti-Homogenization",
            "Practical occupied-period distribution is included in raw_metrics; session identities and an approved rotation target are required to score start-period diversity.",
        )

        # SC-09: Diurnal Shift Alignment
        rules["SC-09"] = unevaluated_soft_rule(
            "SC-09", "Diurnal Shift Alignment",
            "Candidate time-band observations are available, but legacy bands/percentages are not bound to an approved target and exact evaluator.",
        )

        # SC-10: Tutorial Bookend Preference
        rules["SC-10"] = unevaluated_soft_rule(
            "SC-10", "Tutorial Bookend Preference",
            "Tutorial period and P1/P6 placement counts are included in raw_metrics; approved eligibility and preference weights are required before scoring.",
        )

        # SC-11: Student Compactness
        rules["SC-11"] = unevaluated_soft_rule(
            "SC-11", "Student Compactness",
            "Observed numbered-period gaps do not evaluate the canonical institution calendar or an approved gap target/exception policy.",
        )

        # SC-12: End-of-Day Quiet Hour
        rules["SC-12"] = unevaluated_soft_rule(
            "SC-12", "End-of-Day Quiet Hour",
            "Per-section/day Period 8 occupancy is included in raw_metrics; an approved quiet-hour target and scope are required before scoring.",
        )

        # Preserve candidate observations using the checker's calendar/batch context
        # without treating them as approved thresholds or changing fail-closed statuses.
        _ctx = context if isinstance(context, dict) else {}
        soft_metric_report = collect_soft_objective_metrics(
            dict_slots,
            operating_days=self.operating_days,
            max_period=self.max_period,
            time_slots=getattr(self, "time_slots", None),
            subject_profiles=_ctx.get("subject_profiles"),
            section_batches=_ctx.get("section_batches"),
            policy=_ctx.get("soft_objective_policy"),
        )
        for code, observation in soft_metric_report["rules"].items():
            if code in rules and rules[code].get("category") == "SOFT":
                rules[code]["raw_metrics"] = observation

        for evidence in report.custom_rule_evidence:
            rules[evidence["code"]] = dict(evidence)

        candidate_input_status = (
            "NOT_EVALUATED" if not raw_candidate_rows else
            "PARTIAL" if report.candidate_coordinate_unevaluated_items else "PASS"
        )
        if report.candidate_coordinate_unevaluated_items:
            # Preserve known failures and existing unknowns, but never let an
            # incomplete candidate make any built-in hard rule appear passed or
            # inapplicable when its row was omitted before rule evaluation.
            for rule in rules.values():
                if rule["category"] == "HARD" and rule["status"] in ("PASS", "NOT_APPLICABLE"):
                    rule["status"] = "PARTIAL"
                    rule["evidence"] += (
                        f" Candidate coordinate evidence is incomplete for "
                        f"{report.candidate_coordinate_unevaluated_items} row(s)."
                    )

        # No schedule means there is no evidence for resource or temporal
        # compliance. Preserve demand failure evidence, but never certify the
        # remaining checks merely because their input set was empty.
        if raw_candidate_rows == 0:
            for code, rule in rules.items():
                if code == "HC-04":
                    continue
                rule.update(
                    status="NOT_EVALUATED",
                    evaluated_items_count=0,
                    violations_count=0,
                    evidence="No timetable entries were supplied; schedule compliance was not evaluated.",
                    details=[],
                )

        hard_rules = [r for r in rules.values() if r["category"] == "HARD"]
        soft_rules = [r for r in rules.values() if r["category"] == "SOFT"]

        hard_failed = sum(1 for r in hard_rules if r["status"] == "FAIL")
        hard_passed = sum(1 for r in hard_rules if r["status"] == "PASS")
        hard_not_evaluated = sum(1 for r in hard_rules if r["status"] == "NOT_EVALUATED")
        hard_partial = sum(1 for r in hard_rules if r["status"] == "PARTIAL")
        hard_deferred = sum(1 for r in hard_rules if r["status"] == "DEFERRED")
        hard_violations_sum = sum(r["violations_count"] for r in hard_rules)
        soft_failed = sum(1 for r in soft_rules if r["status"] == "FAIL")
        soft_passed = sum(1 for r in soft_rules if r["status"] == "PASS")
        soft_not_evaluated = sum(1 for r in soft_rules if r["status"] == "NOT_EVALUATED")
        hard_rules_acceptable = _hard_rules_are_acceptable(
            hard_rules, rooms_deferred=bool((context or {}).get("rooms_deferred")),
        )

        matrix_out = {
            "is_valid": (
                hard_rules_acceptable
                and candidate_input_status == "PASS"
            ),
            "total_slots": raw_candidate_rows,
            "evaluated_candidate_slots": total_slots,
            "candidate_input_integrity": {
                "status": candidate_input_status,
                "evaluated_items_count": total_slots,
                "unevaluated_items_count": report.candidate_coordinate_unevaluated_items,
                "details": report.candidate_coordinate_details[:100],
                "evidence": (
                    f"Validated day and period for {total_slots}/{raw_candidate_rows} candidate row(s); "
                    f"{report.candidate_coordinate_unevaluated_items} row(s) cannot be position-checked."
                ),
            },
            "total_hard_violations": hard_violations_sum,
            "hard_violation_count_semantics": HARD_VIOLATION_COUNT_SEMANTICS,
            "hard_rules_summary": {
                "total": len(hard_rules),
                "passed": hard_passed,
                "failed": hard_failed,
                "not_evaluated": hard_not_evaluated,
                "partial": hard_partial,
                "deferred": hard_deferred,
            },
            "soft_rules_summary": {
                "total": len(soft_rules),
                "passed": soft_passed,
                "failed": soft_failed,
                "not_evaluated": soft_not_evaluated,
            },
            "rules": rules,
            "report": report,
        }
        try:
            from app.observability.solver_trace_hooks import record_conflict_checker_outcome

            record_conflict_checker_outcome(
                operation="generate_constraint_satisfaction_matrix",
                slots_count=raw_candidate_rows,
                report=report,
                matrix=matrix_out,
            )
        except Exception:
            pass
        return matrix_out

    def format_matrix_markdown(self, matrix: Dict[str, Any]) -> str:
        """Formats the constraint satisfaction matrix into clean GitHub-flavored markdown."""
        rules = matrix.get("rules", {})
        hard_summary = matrix.get("hard_rules_summary", {})
        soft_summary = matrix.get("soft_rules_summary", {})

        lines = [
            "# TIMETABLE GENERATION CELL CONSTRAINT SATISFACTION MATRIX",
            "",
            f"**Validation Outcome:** {'✅ PASS (100% HARD CONSTRAINT COMPLIANCE)' if matrix.get('is_valid') else '❌ FAIL (HARD CONSTRAINT VIOLATIONS DETECTED)'}  ",
            f"**Total Scheduled Slots:** {matrix.get('total_slots', 0)}  ",
            f"**Hard Violation Count (summed across rules; not deduplicated):** "
            f"{matrix.get('total_hard_violations', 0)}  ",
            "A finding may contribute to more than one rule count; this is not a unique clash or unique-record count.  ",
            f"**Hard Constraints:** {hard_summary.get('passed', 0)}/{hard_summary.get('total', 0)} PASS ({hard_summary.get('failed', 0)} FAIL, {hard_summary.get('not_evaluated', 0)} NOT_EVALUATED)  ",
            f"**Soft Constraints:** {soft_summary.get('passed', 0)}/{soft_summary.get('total', 0)} SATISFIED  ",
            "",
            "## 1. Hard Constraints (HC-01 to HC-15) — Zero Tolerance Gate",
            "",
            "| Code | Constraint Name | Status | Violations | Evaluated Scope | Ground-Truth Verification Evidence |",
            "|---|---|:---:|:---:|:---:|---|",
        ]

        for code in [f"HC-{i:02d}" for i in range(1, 16)]:
            r = rules.get(code)
            if not r:
                continue
            icon = "✅ PASS" if r["status"] == "PASS" else ("❌ FAIL" if r["status"] == "FAIL" else "⚪ N/A")
            lines.append(f"| **{r['code']}** | {r['name']} | {icon} | {r['violations_count']} | {r['evaluated_items_count']} items | {r['evidence']} |")

        lines.extend([
            "",
            "## 2. Soft Constraints (SC-01 to SC-12) — Multi-Objective Optimization",
            "",
            "| Code | Preference Name | Status | Penalty / Violations | Evaluated Scope | Optimization Evidence |",
            "|---|---|:---:|:---:|:---:|---|",
        ])

        for code in [f"SC-{i:02d}" for i in range(1, 13)]:
            r = rules.get(code)
            if not r:
                continue
            icon = "✅ PASS" if r["status"] == "PASS" else ("⚠️ SUBOPTIMAL" if r["status"] == "FAIL" else "⚪ N/A")
            lines.append(f"| **{r['code']}** | {r['name']} | {icon} | {r['violations_count']} | {r['evaluated_items_count']} items | {r['evidence']} |")

        lines.append("")
        return "\n".join(lines)



class IncrementalValidator:
    """
    O(1) Hash-Map index validator for real-time drag-and-drop schedule editing.
    Allows testing whether moving a slot creates room, faculty, or section conflicts instantaneously.
    """

    def __init__(self, entries: List[Any]):
        self.fast_registry = FastScheduleRegistry()
        self.room_index: Dict[Tuple[str, int, str], Any] = {}
        self.faculty_index: Dict[Tuple[str, int, str], Any] = {}
        self.section_index: Dict[Tuple[str, int, str], Any] = {}
        self.reindex(entries)

    @staticmethod
    def _get_attr(obj: Any, attr: str, default: Any = None) -> Any:
        if isinstance(obj, dict):
            return obj.get(attr, default)
        return getattr(obj, attr, default)

    def reindex(self, entries: List[Any]) -> None:
        """Rebuilds O(1) hash and bitset indices for room, faculty, and section slots."""
        self.fast_registry.reset()
        self.room_index.clear()
        self.faculty_index.clear()
        self.section_index.clear()

        for e in entries:
            day = ConstraintRules.normalize_string(self._get_attr(e, "day", "MON"))
            period = self._get_attr(e, "period", 1)
            if period is None or period <= 0:
                continue

            room = ConstraintRules.normalize_string(self._get_attr(e, "room", ""))
            section = self._get_attr(e, "section", "")

            if room and room not in ConflictChecker.IGNORED_ROOM_CODES:
                self.room_index[(day, period, room)] = e

            if section:
                self.section_index[(day, period, section)] = e

            faculty = self._get_attr(e, "faculty", []) or self._get_attr(e, "faculty_list", [])
            fac_list = [faculty] if isinstance(faculty, str) else faculty
            first_fac_clean = ""
            for fac in fac_list:
                if fac and isinstance(fac, str):
                    fac_id = faculty_identity_key(fac)
                    if fac_id:
                        self.faculty_index[(day, period, fac_id)] = e
                        if not first_fac_clean:
                            first_fac_clean = fac_id

            # Populate fast 64-bit bitset registry
            self.fast_registry.add_assignment(
                section=section,
                faculty=first_fac_clean,
                room=room if room not in ConflictChecker.IGNORED_ROOM_CODES else "",
                day=day,
                period=period
            )


    def validate_move(
        self,
        entry_id: Any,
        target_day: str,
        target_period: int,
        target_room: str,
        faculty_name: Optional[str] = None,
        section_name: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        O(1) lookup to verify if target cell has any room, faculty, or section collisions.
        Returns (is_valid, error_message).
        """
        day_norm = ConstraintRules.normalize_string(target_day)
        room_norm = ConstraintRules.normalize_string(target_room)

        # 1. Room collision check
        if room_norm and room_norm not in ConflictChecker.IGNORED_ROOM_CODES:
            room_key = (day_norm, target_period, room_norm)
            if room_key in self.room_index:
                existing = self.room_index[room_key]
                if self._get_attr(existing, "id", None) != entry_id:
                    sec = self._get_attr(existing, "section", "another section")
                    sub = self._get_attr(existing, "subject_code") or self._get_attr(existing, "subject", "Subject")
                    return False, f"Room {target_room} is occupied by {sec} ({sub})"

        # 2. Faculty double-booking check
        if faculty_name:
            fac_clean = faculty_identity_key(faculty_name)
            if fac_clean:
                fac_key = (day_norm, target_period, fac_clean)
                if fac_key in self.faculty_index:
                    existing = self.faculty_index[fac_key]
                    if self._get_attr(existing, "id", None) != entry_id:
                        sec = self._get_attr(existing, "section", "another section")
                        return False, f"Faculty {faculty_name} is already teaching {sec} at {day_norm} P{target_period}"

        # 3. Section double-booking check
        if section_name:
            sec_key = (day_norm, target_period, section_name)
            if sec_key in self.section_index:
                existing = self.section_index[sec_key]
                if self._get_attr(existing, "id", None) != entry_id:
                    sub = self._get_attr(existing, "subject_code") or self._get_attr(existing, "subject", "Subject")
                    return False, f"Section {section_name} is already scheduled for {sub} at {day_norm} P{target_period}"

        return True, None


