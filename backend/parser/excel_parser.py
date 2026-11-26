import openpyxl  # type: ignore
import re
import os
import hashlib
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional, Any, Set

from backend.parser.normalizer import (
    normalize_faculty_name,
    extract_individual_faculty_names,
    normalize_room_code,
    normalize_subject_code,
    normalize_section_name,
    SUBJECT_TITLE_TO_CODE,
)

V7_FILE_PATH = "data/ACSE_TIMETABLE_V7.xlsx"
CANONICAL_V7_PRIMARY_PATH = "data/ACSE_TIMETABLE_V7.xlsx"
ROUNDTRIP_METADATA_SHEET = "_TT_ROUNDTRIP"
ROUNDTRIP_METADATA_MARKER = "VFSTR_TIMETABLE_EXPORT"
ROUNDTRIP_METADATA_VERSION = 1
ROUNDTRIP_METADATA_HEADERS = (
    "section", "subject_code", "subject", "subject_type", "room",
    "faculty_names_json", "day", "period", "span_periods", "entry_type",
    "session_id",
)


def _supported_v7_candidates() -> Tuple[str, ...]:
    """Return only explicitly supported locations for the V7 source workbook."""
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    relative_paths = (
        os.path.join("data", "ACSE_TIMETABLE_V7.xlsx"),
        "ACSE_TIMETABLE_V7.xlsx",
        os.path.join("data", "findings", "ACSE_TIMETABLE_V7.xlsx"),
        os.path.join("time_table", "ACSE_TIMETABLE_V7.xlsx"),
    )
    candidates = [os.path.join(repo_root, path) for path in relative_paths]
    candidates.extend(
        os.path.join("/app", path.replace(os.sep, "/")) for path in relative_paths
    )
    return tuple(candidates)


def _canonical_v7_primary_path() -> str:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.realpath(os.path.join(repo_root, CANONICAL_V7_PRIMARY_PATH))


def resolve_version_path(v_name: str = "V7") -> str:
    requested = (v_name or "").strip().upper()
    if requested != "V7":
        raise ValueError(
            f"Unsupported workbook source {v_name!r}; only the explicit V7 source is supported"
        )

    existing_by_realpath: Dict[str, str] = {}
    checked = _supported_v7_candidates()
    for candidate in checked:
        if os.path.isfile(candidate):
            real_path = os.path.realpath(candidate)
            existing_by_realpath.setdefault(real_path, candidate)

    if not existing_by_realpath:
        raise FileNotFoundError(
            "Supported V7 workbook ACSE_TIMETABLE_V7.xlsx was not found. Checked only: "
            + ", ".join(checked)
        )
    if len(existing_by_realpath) == 1:
        return next(iter(existing_by_realpath.values()))

    # Multiple repository locations may be mounted copies of the same approved
    # workbook. Hash them to collapse exact duplicates while retaining a hard
    # ambiguity failure if their actual contents differ.
    paths_by_digest: Dict[str, List[str]] = {}
    for path in existing_by_realpath.values():
        digest = hashlib.sha256()
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        paths_by_digest.setdefault(digest.hexdigest(), []).append(path)

    if len(paths_by_digest) > 1:
        raise ValueError(
            "Ambiguous V7 workbook source; multiple supported files exist: "
            + ", ".join(path for paths in paths_by_digest.values() for path in paths)
        )

    identical_paths = next(iter(paths_by_digest.values()))
    canonical = _canonical_v7_primary_path()
    return next(
        (path for path in identical_paths if os.path.realpath(path) == canonical),
        identical_paths[0],
    )



@dataclass
class ParsedSlot:
    section: str
    day: str
    period: int
    subject_code: str
    room: str
    subject_type: str = "L"  # L, T, P, LIBRARY, BREAK, LUNCH, MINORHONOR, PROJECT
    # Instructors actually asserted for this slot. Only ever populated when the
    # legend is unambiguous, because HC-02 treats these as simultaneous.
    faculty_list: List[str] = field(default_factory=list)
    # Every instructor the legend associates with this section+subject. This is a
    # candidate pool for planning, NOT a set of concurrent assignments.
    faculty_candidates: List[str] = field(default_factory=list)
    raw_cell: str = ""
    sheet_name: str = ""
    time_window: str = ""
    class_teacher: str = ""
    session_start_period: int = 0
    session_span_periods: int = 1
    teaching_session_id: str = ""

    def __init__(
        self,
        section: str,
        day: str,
        period: int,
        subject_code: str,
        room: str,
        subject_type: str = "L",
        faculty_list: Optional[List[str]] = None,
        faculty_candidates: Optional[List[str]] = None,
        raw_cell: str = "",
        sheet_name: str = "",
        time_window: str = "",
        class_teacher: str = "",
        session_start_period: Optional[int] = None,
        session_span_periods: int = 1,
        teaching_session_id: str = "",
    ):
        self.section = section
        self.day = day
        self.period = period
        self.subject_code = subject_code
        self.room = room
        self.subject_type = subject_type
        self.faculty_list = faculty_list if faculty_list is not None else []
        self.faculty_candidates = faculty_candidates if faculty_candidates is not None else []
        self.raw_cell = raw_cell
        self.sheet_name = sheet_name
        self.time_window = time_window
        self.class_teacher = class_teacher
        self.session_start_period = period if session_start_period is None else session_start_period
        self.session_span_periods = session_span_periods
        self.teaching_session_id = teaching_session_id


@dataclass
class ParsedResult:
    total_sections: int = 0
    total_slots: int = 0
    sections: Dict[str, List[ParsedSlot]] = field(default_factory=dict)
    faculty_mappings: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)
    raw_entries: List[ParsedSlot] = field(default_factory=list)
    teaching_assistants: List[Dict[str, Any]] = field(default_factory=list)
    anomalies: List[str] = field(default_factory=list)
    # A display-sheet workbook can be inspected for clashes, but it does not
    # carry the stable session identity/span/co-faculty contract emitted by our
    # exporter. Keep that distinction explicit for every parser consumer.
    import_fidelity_status: str = "LEGACY_DISPLAY_ONLY"
    roundtrip_metadata_present: bool = False
    import_fidelity_warnings: List[str] = field(default_factory=list)


class ExcelTimetableParser:
    KNOWN_SECTION_PREFIXES = (
        "II AIML", "III AIML", "IV AIML",
        "II CS", "III CS", "IV CS",
        "II DS", "III DS", "IV DS",
        "II CSBS", "III CSBS", "IV CSBS", "IV - CSBS",
        "II IOT", "III IOT", "IV IOT",
        "I BS(DS)", "II BS(DS)", "III BS(DS)",
        "I MSC", "II MSC", "I MTECH", "II MTECH",
        "MINOR", "HONOR", "MINORHONORS", "MINORS/HONORS"
    )

    DAY_NORM_MAP = {
        "MON": "MON", "MONDAY": "MON",
        "TUE": "TUE", "TUESDAY": "TUE",
        "WED": "WED", "WEDNESDAY": "WED",
        "THU": "THU", "THURSDAY": "THU",
        "FRI": "FRI", "FRIDAY": "FRI",
        "SAT": "SAT", "SATURDAY": "SAT",
    }

    # Standard sheets (TUE-SAT): col 3 = capacity, Period 1 starts at col 4
    COL_PERIOD_MAP = {
        2: 1, 3: 2,
        5: 3, 6: 4, 7: 5,
        9: 6, 10: 7, 11: 8
    }

    # G07 FIX: MONDAY sheet has an extra 'LAB/ROOM' column at position 3,
    # shifting capacity to col 4 and Period 1 to col 5.
    COL_PERIOD_MAP_MONDAY = {
        3: 1, 4: 2,
        6: 3, 7: 4, 8: 5,
        10: 6, 11: 7, 12: 8
    }

    def parse_file(self, file_path: str, max_sections: Optional[int] = None) -> ParsedResult:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        if ROUNDTRIP_METADATA_SHEET in wb.sheetnames:
            return self._parse_roundtrip_metadata(wb[ROUNDTRIP_METADATA_SHEET], max_sections=max_sections)
        result = ParsedResult(
            import_fidelity_status="LEGACY_DISPLAY_ONLY",
            roundtrip_metadata_present=False,
            import_fidelity_warnings=[
                f"Workbook has no {ROUNDTRIP_METADATA_SHEET} sheet. The display-sheet parser can inspect visible timetable content, but stable session IDs and declared multi-period spans cannot be recovered, and faculty/co-faculty detail may be incomplete. This import is not a lossless round-trip."
            ],
        )

        all_slots: List[ParsedSlot] = []
        sections_dict: Dict[str, List[ParsedSlot]] = {}
        faculty_map: Dict[str, Dict[str, List[str]]] = {}

        # Auto-detect 4th year per-section format (e.g., sheets named sec1..sec19 or SECTION- headers)
        is_per_section_format = any(
            name.lower().startswith("sec") and name[3:].isdigit() for name in wb.sheetnames
        )

        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            s_lower = sheet_name.lower().strip()
            # GAP 14: Parse dedicated Teaching Assistants allocation sheet
            if any(k in s_lower for k in ["teaching assistant", "ta workload", "ta allotment", "assistants"]):
                result.teaching_assistants = self._parse_teaching_assistants_sheet(sheet)
                continue

            if is_per_section_format:
                self._parse_fourth_year_sheet(sheet, sheet_name, all_slots, sections_dict, faculty_map)
            else:
                self._parse_sheet(sheet, sheet_name, all_slots, sections_dict, faculty_map)

        # Filter out empty dummy section keys if any
        sections_dict = {k: v for k, v in sections_dict.items() if len(v) > 0}

        # Focus on at most max_sections if specified
        if max_sections and max_sections > 0:
            target_keys = list(sections_dict.keys())[:max_sections]
            sections_dict = {k: sections_dict[k] for k in target_keys}
            all_slots = [s for s in all_slots if s.section in sections_dict]
            faculty_map = {k: faculty_map[k] for k in target_keys if k in faculty_map}

        # The faculty legend is parsed per (section, subject) but was never joined
        # onto the individual slots, leaving every ParsedSlot.faculty_list empty.
        # ConflictChecker keys HC-02 (faculty double-booking) off faculty_list, so
        # without this join the validator can never see a double-booked instructor.
        self.attach_faculty_to_slots(all_slots, faculty_map, result.teaching_assistants)

        result.raw_entries = all_slots
        result.sections = sections_dict
        result.total_sections = len(sections_dict)
        result.total_slots = len(all_slots)
        result.faculty_mappings = faculty_map
        # GAP 15: Heuristic preflight anomaly detection for ingested schedules
        result.anomalies = self.detect_ingestion_anomalies(sections_dict)

        return result

    def _parse_roundtrip_metadata(self, sheet: Any, max_sections: Optional[int] = None) -> ParsedResult:
        """Parse the canonical, hidden export contract instead of duplicate display views."""
        marker = sheet.cell(1, 1).value
        version = sheet.cell(1, 2).value
        if marker != ROUNDTRIP_METADATA_MARKER or version != ROUNDTRIP_METADATA_VERSION:
            raise ValueError("Unsupported or malformed timetable round-trip metadata contract")

        headers = tuple(sheet.cell(3, col).value for col in range(1, len(ROUNDTRIP_METADATA_HEADERS) + 1))
        if headers != ROUNDTRIP_METADATA_HEADERS:
            raise ValueError("Timetable round-trip metadata headers do not match schema version 1")

        result = ParsedResult(
            import_fidelity_status="CANONICAL_ROUNDTRIP",
            roundtrip_metadata_present=True,
        )
        all_slots: List[ParsedSlot] = []
        faculty_map: Dict[str, Dict[str, List[str]]] = {}
        for row_idx in range(4, sheet.max_row + 1):
            values = [sheet.cell(row_idx, col).value for col in range(1, len(ROUNDTRIP_METADATA_HEADERS) + 1)]
            if not any(value is not None for value in values):
                continue
            record = dict(zip(ROUNDTRIP_METADATA_HEADERS, values))
            section = str(record.get("section") or "").strip()
            subject_code = str(record.get("subject_code") or record.get("subject") or "").strip()
            subject = str(record.get("subject") or subject_code).strip()
            raw_day = str(record.get("day") or "").strip().upper()
            day = self.DAY_NORM_MAP.get(raw_day)
            try:
                period = int(record.get("period"))
                span = int(record.get("span_periods") or 1)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid period/span in timetable metadata row {row_idx}") from exc
            if not section or not subject_code or not day or not (1 <= period <= 8) or not (1 <= span <= 8) or period + span - 1 > 8:
                raise ValueError(f"Invalid section, subject, day, or period span in timetable metadata row {row_idx}")
            try:
                import json
                faculty_names = json.loads(str(record.get("faculty_names_json") or "[]"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid faculty list in timetable metadata row {row_idx}") from exc
            if not isinstance(faculty_names, list) or any(not isinstance(name, str) for name in faculty_names):
                raise ValueError(f"Invalid faculty list in timetable metadata row {row_idx}")

            room = str(record.get("room") or "").strip()
            subject_type = str(record.get("subject_type") or "L").strip().upper()
            teaching_session_id = str(record.get("session_id") or "").strip()
            faculty_map.setdefault(section, {})[subject_code] = list(faculty_names)
            for offset in range(span):
                occupied_period = period + offset
                all_slots.append(ParsedSlot(
                    section=section,
                    day=day,
                    period=occupied_period,
                    subject_code=subject_code,
                    room=room,
                    subject_type=subject_type,
                    faculty_list=list(faculty_names),
                    faculty_candidates=list(faculty_names),
                    raw_cell=subject,
                    sheet_name=ROUNDTRIP_METADATA_SHEET,
                    session_start_period=period,
                    session_span_periods=span,
                    teaching_session_id=teaching_session_id,
                ))

        sections_dict: Dict[str, List[ParsedSlot]] = {}
        for slot in all_slots:
            sections_dict.setdefault(slot.section, []).append(slot)
        for section_slots in sections_dict.values():
            section_slots.sort(key=lambda item: (item.day, item.period, item.subject_code, item.room))

        if max_sections and max_sections > 0:
            target_sections = list(sections_dict)[:max_sections]
            sections_dict = {name: sections_dict[name] for name in target_sections}
            all_slots = [slot for slot in all_slots if slot.section in sections_dict]
            faculty_map = {name: faculty_map[name] for name in target_sections if name in faculty_map}

        result.raw_entries = all_slots
        result.sections = sections_dict
        result.total_sections = len(sections_dict)
        result.total_slots = len(all_slots)
        result.faculty_mappings = faculty_map
        result.anomalies = self.detect_ingestion_anomalies(sections_dict)
        return result

    @classmethod
    def detect_ingestion_anomalies(cls, sections_dict: Dict[str, List[ParsedSlot]]) -> List[str]:
        """GAP 15: Heuristic preflight anomaly detection for ingested schedules.
        
        Identifies historical workbook errors like Year 2 sections having 0 classes on Monday
        (ROOMS TIME TABLE.xlsx drafting omission) or truncated section schedules.
        """
        anomalies: List[str] = []
        for sec_name, slots in sections_dict.items():
            if not slots:
                anomalies.append(f"Anomaly: Section '{sec_name}' has 0 scheduled classes.")
                continue

            days_present = {s.day for s in slots if s.day}
            sec_upper = sec_name.upper()

            # GAP 15: Check Monday zero-classes anomaly on Year 2
            is_year_2 = ("II " in sec_upper or "II_" in sec_upper or "II-" in sec_upper or sec_upper.startswith("II"))
            if is_year_2 and "MON" not in days_present:
                anomalies.append(
                    f"Anomaly G15: Year 2 Section '{sec_name}' has 0 classes scheduled on Monday "
                    "(Historical ROOMS TIME TABLE.xlsx drafting omission)."
                )

            # Check general weekday absence
            for d in ["MON", "TUE", "WED", "THU", "FRI"]:
                if d not in days_present:
                    anomalies.append(f"Warning: Section '{sec_name}' has 0 classes scheduled on {d}.")

            # Check weekly class count
            if len(slots) < 12:
                anomalies.append(f"Warning: Section '{sec_name}' has unusually low class count ({len(slots)} classes/week).")

        return anomalies

    def _parse_teaching_assistants_sheet(self, sheet: Any) -> List[Dict[str, Any]]:
        """GAP 14: Parse the 'Teaching Assistants' sheet from allotment workbooks.
        
        Extracts assigned TAs with their assigned courses, years, programs, and section batches.
        """
        ta_records: List[Dict[str, Any]] = []
        current_ta_name = ""
        current_ta_prescribed = ""

        max_r = sheet.max_row
        for r in range(5, max_r + 1):
            c1_val = sheet.cell(r, 1).value
            c2_val = sheet.cell(r, 2).value
            c3_val = sheet.cell(r, 3).value
            c4_val = sheet.cell(r, 4).value  # Program
            c5_val = sheet.cell(r, 5).value  # Year
            c6_val = sheet.cell(r, 6).value  # Section(s)
            c7_val = sheet.cell(r, 7).value  # Course name

            # Check if this row begins a new TA
            if c2_val is not None and str(c2_val).strip() and not any(k in str(c2_val).upper() for k in ["NAME", "FACULTY", "PRES"]):
                current_ta_name = normalize_faculty_name(str(c2_val).strip())
                current_ta_prescribed = str(c3_val or "").strip()

            if not current_ta_name:
                continue

            course_name = str(c7_val or "").strip()
            if not course_name or course_name.upper() in ["NONE", "-", "NAME OF THE COURSE", "TOTAL"]:
                continue

            prog = str(c4_val or "").strip()
            year = str(c5_val or "").strip()
            sec_raw = str(c6_val or "").strip()
            sec_list = [s.strip() for s in sec_raw.split(",") if s.strip()]

            clean_code, _ = normalize_subject_code(course_name)

            from backend.solver.constraints import ConstraintRules
            parsed_wl = ConstraintRules.parse_prescribed_workload(current_ta_prescribed)

            ta_records.append({
                "name": current_ta_name,
                "prescribed_workload": current_ta_prescribed,
                "workload_cap": parsed_wl["max_hours"],
                "workload_range": (parsed_wl["min_hours"], parsed_wl["max_hours"]),
                "is_numeric_workload": parsed_wl["is_numeric"],
                "program": prog,
                "year": year,
                "sections": sec_list,
                "course_name": course_name,
                "course_code": clean_code or course_name,
            })

        return ta_records

    @staticmethod
    def resolve_slot_faculty(section: str, subject_code: str,
                             faculty_map: Dict[str, Dict[str, List[str]]]) -> List[str]:
        """
        Resolve the instructors for one slot from the parsed faculty legend.

        The legend is keyed by section and subject, but a slot may spell the
        subject with or without its type suffix ("DS" vs "DS(P)"), so try the
        exact code first, then the bare code, then each type-suffixed variant.
        Returns [] for genuinely instructor-less slots (LIBRARY, CRT, OE,
        MINORS/HONORS, SL/EL and similar self-study or global blocks).
        """
        subject_map = faculty_map.get(section) or {}
        code = (subject_code or "").strip()
        if not code:
            return []
        bare = re.sub(r"\((?:L|P|T|T&P)\)$", "", code).strip()
        for candidate in (code, bare, f"{bare}(L)", f"{bare}(P)", f"{bare}(T)", f"{bare}(T&P)"):
            names = subject_map.get(candidate)
            if names:
                return list(names)
        return []

    @classmethod
    def attach_faculty_to_slots(cls, slots: List[ParsedSlot],
                                faculty_map: Dict[str, Dict[str, List[str]]],
                                teaching_assistants: Optional[List[Dict[str, Any]]] = None) -> int:
        """Attach legend faculty and teaching assistants to slots. Returns how many got a definite instructor."""
        resolved = 0
        ta_lookup: Dict[Tuple[str, str], List[str]] = {}
        if teaching_assistants:
            for ta in teaching_assistants:
                ta_name = str(ta.get("name") or "").strip()
                if not ta_name:
                    continue
                c_code = str(ta.get("course_code") or "").upper()
                c_name = str(ta.get("course_name") or "").upper()
                yr = str(ta.get("year") or "").upper()
                prog = str(ta.get("program") or "").upper()
                for s_batch in ta.get("sections", []):
                    ta_lookup.setdefault((f"{yr} {prog}-{s_batch}".upper(), c_code), []).append(ta_name)
                    ta_lookup.setdefault((f"{yr} {prog} {s_batch}".upper(), c_code), []).append(ta_name)
                    ta_lookup.setdefault((s_batch.upper(), c_code), []).append(ta_name)
                    ta_lookup.setdefault((s_batch.upper(), c_name), []).append(ta_name)

        for slot in slots:
            names = cls.resolve_slot_faculty(slot.section, slot.subject_code, faculty_map)
            # GAP 14: If lab slot, append assigned TA to candidates pool
            if (slot.subject_type == "P" or "(P)" in slot.subject_code) and ta_lookup:
                sec_upper = slot.section.upper()
                sub_bare = re.sub(r"\((?:L|P|T|T&P)\)$", "", slot.subject_code).strip().upper()
                for (s_key, c_key), ta_names in ta_lookup.items():
                    if (s_key in sec_upper) and (c_key in sub_bare or sub_bare in c_key):
                        for ta_n in ta_names:
                            if ta_n not in names:
                                names = list(names) + [ta_n]

            if not names:
                continue
            slot.faculty_candidates = names
            # Only assert an instructor when the legend names exactly one.
            if len(names) == 1 and not slot.faculty_list:
                slot.faculty_list = list(names)
            if slot.faculty_list:
                resolved += 1
        return resolved



    def _parse_fourth_year_sheet(self, sheet: Any, sheet_name: str, all_slots: List[ParsedSlot],
                                 sections_dict: Dict[str, List[ParsedSlot]],
                                 faculty_map: Dict[str, Dict[str, List[str]]]):
        sec_title = sheet_name.replace("sec", "SECTION-")
        headers: List[str] = []
        default_rooms: Dict[int, str] = {}
        class_teacher = ""

        # 1. Header & Default room scanning
        for r in range(1, sheet.max_row + 1):
            row_vals = [sheet.cell(r, c).value for c in range(1, sheet.max_column + 1)]
            non_empty = [str(v).strip() for v in row_vals if v is not None and str(v).strip() != ""]
            if not non_empty:
                continue
            if "SECTION" in non_empty[0].upper():
                sec_title = non_empty[0].strip()
                continue
            if non_empty[0].lower() in ["day", "days"]:
                headers = [str(v).strip() if v is not None else "" for v in row_vals]
                for c_idx, h in enumerate(row_vals):
                    if h and isinstance(h, str):
                        rm = re.search(r'\(?(N-[\w\-]+|AFTF-[\w\-]+|\d{3}\w?)\)?', h)
                        if rm and rm.group(1) not in ["8.30", "10.50", "11.40", "12.45", "1.30", "2.20", "3.10", "4.00"]:
                            default_rooms[c_idx] = rm.group(1)
                break

        if sec_title not in sections_dict:
            sections_dict[sec_title] = []
        if sec_title not in faculty_map:
            faculty_map[sec_title] = {}

        # 2. Legend & Class Teacher scanning
        for r in range(1, sheet.max_row + 1):
            row_vals = [sheet.cell(r, c).value for c in range(1, sheet.max_column + 1)]
            non_empty = [v for v in row_vals if v is not None and str(v).strip() != ""]
            if not non_empty:
                continue
            first_val = str(non_empty[0]).strip()
            if "CLASS TEACHER" in first_val.upper() and len(non_empty) > 1:
                class_teacher = str(non_empty[1]).strip()
            elif len(non_empty) >= 2 and ("22CS" in first_val or any(k in first_val for k in ["Privacy", "Big Data", "Cloud", "Machine", "Natural", "Agentic"])):
                f_list = extract_individual_faculty_names(str(non_empty[-1]))
                faculty_map[sec_title][first_val] = f_list

        # 3. Day row scanning
        for r in range(1, sheet.max_row + 1):
            row_vals = [sheet.cell(r, c).value for c in range(1, sheet.max_column + 1)]
            non_empty = [str(v).strip() for v in row_vals if v is not None and str(v).strip() != ""]
            if not non_empty:
                continue
            first_val = non_empty[0].capitalize()
            if first_val in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]:
                day_norm = self.DAY_NORM_MAP.get(first_val.upper(), first_val[:3].upper())
                # Map non-break/lunch header columns sequentially to periods 1..8
                period_num = 0
                for c_idx in range(1, min(len(headers), len(row_vals))):
                    h_time = headers[c_idx] if c_idx < len(headers) else ""
                    h_upper = h_time.upper()
                    if "BREAK" in h_upper or "LUNCH" in h_upper:
                        continue
                    period_num += 1
                    val = row_vals[c_idx]
                    if not val:
                        continue
                    val_str = self._coerce_cell_to_str(val)
                    if not val_str or val_str.upper() in ["BREAK", "LUNCH"]:
                        continue

                    period = period_num

                    rm_match = re.search(r'\[(N-[\w\-]+|AFTF-[\w\-]+|\d{3}\w?)\]|\((N-[\w\-]+|AFTF-[\w\-]+|\d{3}\w?)\)', val_str)
                    if rm_match:
                        room = rm_match.group(1) or rm_match.group(2)
                    else:
                        room = default_rooms.get(c_idx, "")

                    stype = "L"
                    if "[P]" in val_str or "(P)" in val_str or "LAB" in val_str.upper():
                        stype = "P"
                    elif "[T]" in val_str or "(T)" in val_str or "TUTORIAL" in val_str.upper():
                        stype = "T"
                    elif "PROJECT" in val_str.upper() or "SELF LEARNING" in val_str.upper():
                        stype = "SL_EL"
                    elif "MINOR" in val_str.upper():
                        stype = "MINORHONOR"
                    elif "LIB" in val_str.upper() or "LIBRARY" in val_str.upper():
                        stype = "LIB"
                    elif "COUNSEL" in val_str.upper() or "MENTOR" in val_str.upper():
                        stype = "COUNSEL"


                    slot = ParsedSlot(
                        section=sec_title,
                        day=day_norm,
                        period=period,
                        subject_code=val_str,
                        room=room,
                        subject_type=stype,
                        raw_cell=val_str,
                        sheet_name=sheet_name,
                        time_window=h_time,
                        class_teacher=class_teacher
                    )

                    all_slots.append(slot)
                    sections_dict[sec_title].append(slot)


    def _parse_sheet(self, sheet: Any, sheet_name: str, all_slots: List[ParsedSlot],
                     sections_dict: Dict[str, List[ParsedSlot]],
                     faculty_map: Dict[str, Dict[str, List[str]]]):
        merged_value_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
        for rng in sheet.merged_cells.ranges:
            top_left = (rng.min_row, rng.min_col)
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_value_map[(r, c)] = top_left

        max_r = sheet.max_row
        r = 1
        current_section: Optional[str] = None

        while r <= max_r:
            c1_val = str(sheet.cell(r, 1).value or "").strip()
            c2_val = str(sheet.cell(r, 2).value or "").strip()

            sec_header = self._match_section_header(c1_val) or self._match_section_header(c2_val)
            if sec_header:
                current_section = sec_header
                if current_section not in sections_dict:
                    sections_dict[current_section] = []
                if current_section not in faculty_map:
                    faculty_map[current_section] = {}

            c1_upper = c1_val.upper()
            if c1_upper in self.DAY_NORM_MAP and current_section:
                day = self.DAY_NORM_MAP[c1_upper]
                self._parse_day_row(sheet, r, current_section, day, sheet_name,
                                    merged_value_map, all_slots, sections_dict[current_section])

            if current_section:
                for col_idx in range(1, 12):
                    c_val = str(sheet.cell(r, col_idx).value or "").strip()
                    if ":" in c_val and not any(k in c_val.upper() for k in ["DEPARTMENT", "PERIOD", "DAY", "TIME"]):
                        self._parse_faculty_legend(c_val, current_section, faculty_map)

            r += 1

    def _match_section_header(self, text: str) -> Optional[str]:
        if not text:
            return None
        upper = text.replace("\n", " ").strip().upper()
        if "DEPARTMENT" in upper or "ACADEMIC" in upper or "PERIOD" in upper or "DAY" in upper:
            return None
        if "HONORS--" in upper or "PROBABILITY" in upper or "ELEMENTARY" in upper or "INTERNSHIP" in upper:
            return None
        for prefix in self.KNOWN_SECTION_PREFIXES:
            if upper.startswith(prefix) or upper == prefix:
                clean_name = text.replace("\n", " ").strip()
                clean_name = re.sub(r"\s+", " ", clean_name)
                return clean_name
        return None

    def _get_cell_value(self, sheet: Any, r: int, c: int, merged_map: Dict[Tuple[int, int], Tuple[int, int]]) -> Any:
        if (r, c) in merged_map:
            top_r, top_c = merged_map[(r, c)]
            return sheet.cell(top_r, top_c).value
        return sheet.cell(r, c).value

    @staticmethod
    def _coerce_cell_to_str(val: Any) -> str:
        """G08 FIX: Safely convert Excel cell values to string.
        
        openpyxl sometimes reads workload-hour ranges like '4-6' as datetime
        objects (e.g., datetime(2026, 4, 6)). Recover them as 'month-day' strings.
        """
        import datetime as _dt
        if val is None:
            return ""
        if isinstance(val, _dt.datetime):
            # Recover 'month-day' format: datetime(2026,4,6) → '4-6'
            return f"{val.month}-{val.day}"
        if isinstance(val, _dt.date):
            return f"{val.month}-{val.day}"
        return str(val).strip()

    @staticmethod
    def _detect_monday_extra_col(sheet: Any, header_row: int) -> bool:
        """G07 FIX: Detect if this sheet has the Monday extra 'LAB/ROOM' column at col 3.
        
        On the MONDAY sheet, column 3 contains 'LAB/ROOM' or similar text,
        pushing all period columns one position to the right.
        """
        # Check columns 3-5 in the header row for 'LAB' or 'ROOM' marker
        for c in range(3, 6):
            val = str(sheet.cell(header_row, c).value or "").strip().upper()
            if val in ("LAB/ROOM", "LAB", "ROOM", "SLOT", "LAB ROOM"):
                return True
        return False

    def _parse_day_row(self, sheet: Any, r: int, section: str, day: str, sheet_name: str,
                       merged_map: Dict[Tuple[int, int], Tuple[int, int]],
                       all_slots: List[ParsedSlot], section_slots: List[ParsedSlot]):
        # G07 FIX: Scan upward to locate the section's header row before checking for Monday's extra column
        is_mon_extra = False
        if day == "MON":
            for hdr_r in range(r - 1, max(0, r - 8), -1):
                if self._detect_monday_extra_col(sheet, hdr_r):
                    is_mon_extra = True
                    break
        col_map = self.COL_PERIOD_MAP_MONDAY if is_mon_extra else self.COL_PERIOD_MAP

        for col, period in col_map.items():
            cell_val = self._get_cell_value(sheet, r, col, merged_map)
            cell_str = self._coerce_cell_to_str(cell_val)  # G08 FIX: safe datetime recovery

            if not cell_str or cell_str.upper() in ["BREAK", "LUNCH"]:
                continue

            subj, room, stype = self._extract_subject_room(cell_str)

            slot = ParsedSlot(
                section=section,
                day=day,
                period=period,
                subject_code=subj,
                room=room,
                subject_type=stype,
                raw_cell=cell_str,
                sheet_name=sheet_name
            )

            all_slots.append(slot)
            section_slots.append(slot)

    def _extract_subject_room(self, cell_str: str) -> Tuple[str, str, str]:
        lines = [line.strip() for line in cell_str.split("\n") if line.strip()]
        if not lines:
            return "", "", "L"

        subj = lines[0]
        room = lines[1] if len(lines) > 1 else ""

        if not room:
            parts = subj.rsplit(" ", 1)
            if len(parts) == 2 and re.match(r"^(?:[A-Z]{1,4}-?\d+|\d{3,4}[A-B]?)$", parts[1], re.IGNORECASE):
                subj = parts[0].strip()
                room = parts[1].strip()

        # Appendix B Normalizations
        # 1. Typo UFTF-13 -> AFTF-13
        if "UFTF-13" in room.upper():
            room = room.upper().replace("UFTF-13", "AFTF-13")

        # 2. AFTF-12(U-BLOCK LOCK) -> AFTF-12
        if "LOCK" in room.upper():
            room = re.sub(r"\(.*LOCK.*\)", "", room, flags=re.IGNORECASE).strip()

        # 3. External venue strings
        if ":" in room or "SEMINAR" in room.upper() or "P-BLOCK" in room.upper():
            room = "EXTERNAL"
        elif room:
            from solver.constraints import ConstraintRules
            room = ConstraintRules.canonical_room_code(room)

        stype = "L"
        subj_upper = subj.upper()
        if "(P)" in subj_upper or "(T&P)" in subj_upper or "LAB" in subj_upper:
            stype = "P"
        elif "(T)" in subj_upper:
            stype = "T"
        elif "LIBRARY" in subj_upper or "LIB" == subj_upper:
            stype = "LIBRARY"
        elif "MINOR" in subj_upper or "HONOR" in subj_upper:
            stype = "MINORHONOR"
        elif any(k in subj_upper for k in ["SL/EL", "AL/IL", "SL/EL/IL", "SL_EL"]):
            stype = "SL_EL"
        elif "IDP" in subj_upper:
            stype = "IDP"
        elif "QALR" in subj_upper:
            stype = "QALR"
        elif "CRT" in subj_upper:
            stype = "CRT"

        return subj, room, stype

    def _parse_faculty_legend(self, line: str, section: str, faculty_map: Dict[str, Dict[str, List[str]]]):
        """Parse a legend line like 'Data Structures(L): Dr. Name, Dr. Name2'
        and populate faculty_map with ALL relevant normalised keys."""
        if ":" not in line:
            return
        # Skip time-range header strings like "8:15-9:05" or "12:40 - 1:30"
        if re.match(r"^\d{1,2}[:.]\d{2}\s*[-–]\s*\d{1,2}[:.]\d{2}", line.strip()):
            return
        parts = line.split(":", 1)
        subj_part = parts[0].strip()
        fac_part  = parts[1].strip()

        # CRITICAL-03 / HIGH-04: Normalise every faculty name — split multiline/multi-instructor cells and strip artefacts
        fac_names = extract_individual_faculty_names(fac_part)
        if not fac_names:
            return

        if section not in faculty_map:
            faculty_map[section] = {}

        # Write raw key for backward compat
        faculty_map[section][subj_part] = fac_names

        # Derive normalised short-code and type suffix
        clean_code, suffix = normalize_subject_code(subj_part)
        if not clean_code:
            return

        from backend.parser.normalizer import MASTER_ALIAS_TO_CODE
        matching_aliases = {
            re.sub(r'\(.*?\)', '', k).strip()
            for k, v in MASTER_ALIAS_TO_CODE.items()
            if v == clean_code and len(k) <= 8 and not re.search(r'\s', k)
        }
        all_target_codes = {clean_code} | matching_aliases

        for c_code in all_target_codes:
            if suffix:
                faculty_map[section][f"{c_code}{suffix}"] = fac_names
                # If suffix is (L), also set bare c_code if not already set or as default lecture
                if suffix == "(L)" or c_code not in faculty_map[section]:
                    faculty_map[section][c_code] = fac_names
            else:
                # No explicit suffix in legend: populate all suffixes that are not yet explicitly set
                if c_code not in faculty_map[section]:
                    faculty_map[section][c_code] = fac_names
                for sfx in ("(L)", "(P)", "(T)", "(T&P)"):
                    if f"{c_code}{sfx}" not in faculty_map[section]:
                        faculty_map[section][f"{c_code}{sfx}"] = fac_names

    @classmethod
    def parse_for_timetable_bundling(cls, filepath: str) -> List[Dict[str, Any]]:
        """
        Rule F1 / Gap Row 9 / Action List 14:
        Parses branch sheets in the Faculty Allotment workbook to extract explicit
        'For Time Table' directives (e.g. 'with DS - A', 'with II CSBS').
        Returns structured combined cohort links for solver and database ingestion.
        """
        import openpyxl  # type: ignore[import-untyped]
        wb = openpyxl.load_workbook(filepath, data_only=True)
        bundling_records: List[Dict[str, Any]] = []

        branch_sheets = [s for s in wb.sheetnames if s not in (
            "Faculty Options", "Faculty Allocation", "Teaching Assistants", "Sheet21", "1st Year"
        )]

        for sname in branch_sheets:
            ws = wb[sname]
            max_r = ws.max_row
            max_c = ws.max_column
            if max_r < 3:
                continue

            ftt_col = None
            course_col = None
            sec_header = str(ws.cell(1, 1).value or "").strip()

            for c in range(1, max_c + 1):
                val = str(ws.cell(2, c).value or "").strip().upper()
                if "FOR TIME TABLE" in val or "REMARKS" in val:
                    ftt_col = c
                elif "COURSE" in val:
                    course_col = c

            if not ftt_col:
                continue

            for r in range(3, max_r + 1):
                note = str(ws.cell(r, ftt_col).value or "").strip()
                if not note or note.lower() in ("-", "none", "nil"):
                    continue

                if "WITH " in note.upper():
                    partner_sec = re.sub(r"(?i)with\s*", "", note).strip()
                    c_name = str(ws.cell(r, course_col or 2).value or "").strip()
                    clean_c, _ = normalize_subject_code(c_name)
                    bundling_records.append({
                        "source_sheet": sname,
                        "section_header": sec_header,
                        "course_name": c_name,
                        "course_code": clean_c or c_name,
                        "bundling_note": note,
                        "partner_section": partner_sec,
                    })

        return bundling_records
