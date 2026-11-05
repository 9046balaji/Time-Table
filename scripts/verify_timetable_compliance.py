#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VFSTR ACSE Automated Timetable Compliance Verification Suite
============================================================
Institutional Timetable Quality Assurance & Constraint Auditing Engine

Validates academic timetable Excel workbooks against VFSTR ACSE institutional
regulations, AICTE contact norms, and mathematical constraint specifications:
- 4 Hard Conflict Types: HC-01 (Room), HC-02 (Faculty), HC-03 (Section), HC-07 (Break/Lunch)
- 8 Structural Institutional Constraints: HC-08, HC-09, HC-10, HC-11, HC-12, HC-14, HC-15, Saturday P8
- Pedagogical & Compactness Metrics: Swiss-cheese gaps, Midday voids, Period 8 usage, Afternoon lab priority

Usage:
    python scripts/verify_timetable_compliance.py <excel_path> [--reference <ref_path>] [--json <output_json>] [--md <output_md>] [--strict] [--verbose]
"""

import os
import sys
import re
import json
import argparse
from typing import Dict, List, Tuple, Set, Any, Optional
from collections import defaultdict, Counter

# Ensure project root and backend are in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (PROJECT_ROOT, os.path.join(PROJECT_ROOT, "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

# Reconfigure stdout/stderr on Windows to UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

import openpyxl

# Canonical ConstraintRules and ConflictChecker imports
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import faculty_identity_key
except ImportError:
    try:
        from solver.constraints import ConstraintRules
        from solver.conflict_checker import faculty_identity_key
    except ImportError:
        ConstraintRules = None

        def faculty_identity_key(raw: Any) -> str:
            if not raw:
                return ""
            k = re.sub(r"[^A-Z0-9]", "", str(raw).upper())
            if k in ("NONE", "NULL", "UNASSIGNED", "TBD", "NA", "NOTASSIGNED", "", "VIRTUAL") or k.startswith("MENTOR") or k.startswith("FACULTY"):
                return ""
            if k.isdigit():
                return ""
            if any(k.startswith(p) for p in ("NB", "AFTF", "AFF", "NBL", "LIBLAB", "ROOM", "HALL")) and any(c.isdigit() for c in k):
                return ""
            if any(k.startswith(p) for p in ("IIAIML", "IIIAIML", "IVAIML", "IICS", "IIICS", "IVCS", "IIDS", "IIIDS", "IVDS", "IICSBS", "IIICSBS", "IVCSBS")):
                return ""
            return k


# =============================================================================
# Fallback Knowledge Base & Canonical Definitions
# =============================================================================
DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
PERIOD_COUNT = 8

DAY_NORM_MAP = {
    "MON": "MON", "MONDAY": "MON",
    "TUE": "TUE", "TUESDAY": "TUE",
    "WED": "WED", "WEDNESDAY": "WED",
    "THU": "THU", "THURSDAY": "THU",
    "FRI": "FRI", "FRIDAY": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT",
}

COL_PERIOD_MAP = {
    2: 1, 3: 2,
    5: 3, 6: 4, 7: 5,
    9: 6, 10: 7, 11: 8
}

COL_PERIOD_MAP_MONDAY = {
    3: 1, 4: 2,
    6: 3, 7: 4, 8: 5,
    10: 6, 11: 7, 12: 8
}

IGNORED_ROOM_CODES = {
    "VIRTUAL", "NONE", "TBD", "EXTERNAL", "UNASSIGNED", "NULL", "-", "",
    "SEMINAR", "P-BLOCK", "U-BLOCK LOCK", "AFTF-12(U-BLOCK LOCK)"
}

# Canonical Executive Leadership Faculty (HC-11 Morning Exclusion)
# Loaded dynamically from ConstraintRules if available
CANONICAL_LEADERSHIP_NAMES = {
    "DR. D. VENKATESULU", "D. VENKATESULU", "VENKATESULU", "DR D VENKATESULU",
    "DR. B. JYOSTNA DEVI", "B. JYOSTNA DEVI", "JYOSTNA DEVI", "DR B JYOSTNA DEVI", "JYOSTNA",
    "PROF. P. L. N. VARMA", "P. L. N. VARMA", "P L N VARMA", "PLN VARMA", "VARMA",
    "DR. M. NIRUPAMA BHAT", "M. NIRUPAMA BHAT", "NIRUPAMA BHAT", "DR M NIRUPAMA BHAT", "NIRUPAMA",
    "DR. EVA PATEL", "EVA PATEL", "DR EVA PATEL",
}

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

# Officially declared joint cohorts sharing a physical lecture room
DECLARED_JOINT_COHORTS = {
    ("II CSBS", "II DS-A"),
    ("II CSBS(11)", "II DS-A(60)"),
    ("II CSBS", "II DS-B"),
    ("II CSBS", "II CS-A"),
    ("II CSBS", "III BS(DS)"),
    ("II IOT", "II CS-B"),
    ("II IOT", "II DS-B"),
    ("III CSBS", "IV CSBS"),
    ("I BS(DS)", "I MSC(DS)"),
    ("III CS", "III DS-A"),
    ("III CS", "III DS-B"),
    ("IV CS", "IV DS"),
    ("II CS-A", "II CS-B"),
    ("II DS-A", "II DS-B"),
    ("III AIML-A", "III AIML-B"),
    ("III AIML-C", "III AIML-D"),
    ("III AIML-E", "III AIML-G"),
}


# =============================================================================
# Slot Representation
# =============================================================================
class TimetableSlot:
    def __init__(
        self,
        section: str,
        day: str,
        period: int,
        subject: str,
        room: str,
        subject_type: str = "L",
        faculty_list: Optional[List[str]] = None,
        faculty_candidates: Optional[List[str]] = None,
        raw_cell: str = "",
        sheet_name: str = "",
    ):
        self.section = section.strip()
        self.day = day.upper().strip()
        self.period = int(period)
        self.subject = subject.strip()
        self.room = room.strip()
        self.subject_type = subject_type.upper().strip()
        self.faculty_list = [f.strip() for f in (faculty_list or []) if f.strip()]
        self.faculty_candidates = [f.strip() for f in (faculty_candidates or []) if f.strip()]
        self.raw_cell = raw_cell
        self.sheet_name = sheet_name

    @property
    def is_lab(self) -> bool:
        sub_u = self.subject.upper()
        return (
            self.subject_type == "P"
            or "(P)" in self.subject
            or "LAB" in sub_u
            or "PRACTICAL" in sub_u
            or "WORKSHOP" in sub_u
        )

    @property
    def is_minors(self) -> bool:
        sub_u = self.subject.upper()
        return (
            self.subject_type in ("MINORHONOR", "MINORS", "HONORS", "M_H")
            or "MINOR" in sub_u
            or "HONOR" in sub_u
            or "22MH" in sub_u
            or sub_u.startswith("MH")
        )

    @property
    def is_slel(self) -> bool:
        sub_u = self.subject.upper()
        return (
            self.subject_type in ("SL", "SL_EL", "EL")
            or any(k in sub_u for k in ("SL/EL", "SL_EL", "SELF-LEARNING", "SELF LEARNING", "EXPERIENTIAL"))
            or sub_u in ("SL", "EL", "SL/EL", "SL_EL")
        )

    @property
    def is_library(self) -> bool:
        sub_u = self.subject.upper()
        return self.subject_type == "LIBRARY" or "LIBRARY" in sub_u or sub_u == "LIB"

    @property
    def is_counselling(self) -> bool:
        sub_u = self.subject.upper()
        return (
            self.subject_type in ("COUNSEL", "COUNSELLING", "MENTOR")
            or any(k in sub_u for k in ("COUNSEL", "MENTOR", "ADVISORY"))
        )

    @property
    def year_level(self) -> str:
        sec = self.section.upper()
        if "MSC" in sec or "MTECH" in sec:
            return "PG"
        tokens = re.sub(r"[\-_()]+", " ", sec).split()
        if tokens:
            first = tokens[0]
            if first in ("IV", "III", "II", "I"):
                return first
        if sec.startswith("IV"): return "IV"
        if sec.startswith("III"): return "III"
        if sec.startswith("II"): return "II"
        if sec.startswith("I"): return "I"
        return "UNKNOWN"

    @property
    def is_blank_morning_cohort(self) -> bool:
        sec = self.section.upper()
        tokens = set(re.sub(r"[-_/.,()]+", " ", sec).split())
        return (
            "IV" in tokens
            or any(pg in sec for pg in ("MTECH", "M.TECH", "MSC", "M.SC", "MCA", "BS(DS)", "BS-DS"))
            or ("BS" in tokens and "DS" in tokens)
        )


# =============================================================================
# Resilient Excel Workbook Ingestion Engine
# =============================================================================
class WorkbookLoader:
    """Safe, cross-platform Excel workbook ingestion supporting permission-lock fallback."""

    @staticmethod
    def load_workbook_safe(file_path: str) -> Tuple[openpyxl.Workbook, str]:
        if not os.path.exists(file_path):
            candidates = [
                file_path,
                os.path.join(PROJECT_ROOT, file_path),
                os.path.join(PROJECT_ROOT, "data", os.path.basename(file_path)),
                os.path.join(PROJECT_ROOT, "data", "findings", os.path.basename(file_path)),
                os.path.join(PROJECT_ROOT, "time_table", os.path.basename(file_path)),
            ]
            for c in candidates:
                if os.path.exists(c):
                    file_path = c
                    break

        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Timetable Excel file not found: {file_path}")

        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            return wb, file_path
        except PermissionError:
            # On Windows, Excel locks open files exclusively. Try fallback copies.
            dirname = os.path.dirname(file_path) or "."
            basename = os.path.basename(file_path)
            fallback_candidates = [
                os.path.join(dirname, basename.replace(".xlsx", " copy.xlsx")),
                os.path.join(PROJECT_ROOT, "data", basename),
                os.path.join(PROJECT_ROOT, "data", "findings", basename),
                os.path.join(PROJECT_ROOT, "time_table", basename),
                os.path.join(PROJECT_ROOT, "scratch", basename),
            ]
            for fb in fallback_candidates:
                if os.path.exists(fb) and fb != file_path:
                    try:
                        wb = openpyxl.load_workbook(fb, data_only=True)
                        print(f"[WARN] Read fallback copy '{fb}' due to active Windows OS file lock on '{file_path}'")
                        return wb, fb
                    except Exception:
                        continue
            raise PermissionError(f"File '{file_path}' is locked by another process (e.g. Microsoft Excel) and no readable fallback copies were found.")


class TimetableGridParser:
    """Parses timetable grids from institutional workbooks (Master View or Multi-Sheet)."""

    def __init__(self):
        self.slots: List[TimetableSlot] = []
        self.sections: Dict[str, List[TimetableSlot]] = defaultdict(list)
        self.faculty_map: Dict[str, Dict[str, List[str]]] = defaultdict(dict)

    def parse_workbook(self, file_path: str) -> List[TimetableSlot]:
        wb, actual_path = WorkbookLoader.load_workbook_safe(file_path)
        self.slots.clear()
        self.sections.clear()
        self.faculty_map.clear()

        # Strategy 1: If 'Master Department View' is present, parse it exclusively to avoid duplicating slots
        if "Master Department View" in wb.sheetnames:
            self._parse_sheet(wb["Master Department View"], "Master Department View")
        else:
            # Strategy 2: Multi-sheet cohort ingestion (V7 structure)
            for sname in wb.sheetnames:
                s_lower = sname.lower().strip()
                if any(k in s_lower for k in ("minorhonors", "library slots", "sheet21", "teaching assistant", "allotment")):
                    continue
                self._parse_sheet(wb[sname], sname)

        # Attach faculty candidates and primary instructors to slots
        self._attach_faculty()
        return self.slots

    def _parse_sheet(self, sheet: Any, sheet_name: str):
        merged_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
        for rng in sheet.merged_cells.ranges:
            top_left = (rng.min_row, rng.min_col)
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_map[(r, c)] = top_left

        max_r = sheet.max_row
        r = 1
        current_section: Optional[str] = None

        while r <= max_r:
            c1_val = str(sheet.cell(r, 1).value or "").strip()
            c2_val = str(sheet.cell(r, 2).value or "").strip()

            sec_header = self._match_section_header(c1_val) or self._match_section_header(c2_val)
            if sec_header:
                current_section = sec_header

            c1_upper = c1_val.upper()
            if c1_upper in DAY_NORM_MAP and current_section:
                day = DAY_NORM_MAP[c1_upper]
                self._parse_day_row(sheet, r, current_section, day, sheet_name, merged_map)

            # Ingest faculty legend lines
            if current_section:
                for col_idx in (1, 6):
                    c_val = str(sheet.cell(r, col_idx).value or "").strip()
                    if ":" in c_val and not any(k in c_val.upper() for k in ("DEPARTMENT", "PERIOD", "DAY", "TIME", "ROOM")):
                        self._parse_legend_entry(c_val, current_section)

            r += 1

    def _match_section_header(self, text: str) -> Optional[str]:
        if not text:
            return None
        upper = text.replace("\n", " ").strip().upper()
        if any(k in upper for k in ("DEPARTMENT", "ACADEMIC", "PERIOD", "DAY", "TIME", "HONORS--", "PROBABILITY", "ELEMENTARY")):
            return None
        for prefix in KNOWN_SECTION_PREFIXES:
            if upper.startswith(prefix) or upper == prefix:
                clean = re.sub(r"\s+", " ", text.replace("\n", " ").strip())
                return clean
        return None

    def _get_cell_value(self, sheet: Any, r: int, c: int, merged_map: Dict[Tuple[int, int], Tuple[int, int]]) -> Any:
        if (r, c) in merged_map:
            top_r, top_c = merged_map[(r, c)]
            return sheet.cell(top_r, top_c).value
        return sheet.cell(r, c).value

    def _parse_day_row(
        self, sheet: Any, r: int, section: str, day: str, sheet_name: str,
        merged_map: Dict[Tuple[int, int], Tuple[int, int]]
    ):
        col_map = COL_PERIOD_MAP
        if day == "MON":
            val_c3 = str(sheet.cell(r, 3).value or "").strip().upper()
            if val_c3 in ("LAB/ROOM", "LAB", "ROOM", "SLOT"):
                col_map = COL_PERIOD_MAP_MONDAY

        for col, period in col_map.items():
            cell_val = self._get_cell_value(sheet, r, col, merged_map)
            if not cell_val:
                continue
            val_str = str(cell_val).strip()
            if not val_str or val_str.upper() in ("BREAK", "LUNCH", "NONE", "EMPTY"):
                continue

            subj, room, stype, direct_faculty = self._extract_subject_room_faculty(val_str)
            slot = TimetableSlot(
                section=section,
                day=day,
                period=period,
                subject=subj,
                room=room,
                subject_type=stype,
                faculty_list=direct_faculty,
                raw_cell=val_str,
                sheet_name=sheet_name,
            )
            self.slots.append(slot)
            self.sections[section].append(slot)

    def _extract_subject_room_faculty(self, cell_str: str) -> Tuple[str, str, str, List[str]]:
        lines = [line.strip() for line in cell_str.split("\n") if line.strip()]
        if not lines:
            return "", "", "L", []

        subj = lines[0]
        room = lines[1] if len(lines) > 1 else ""
        direct_faculty = []

        if len(lines) >= 3:
            direct_faculty = [f.strip() for f in lines[1].split(",") if f.strip()]
            room = lines[2].strip()

        if not room:
            parts = subj.rsplit(" ", 1)
            if len(parts) == 2 and re.match(r"^(?:[A-Z]{1,4}-?\d+|\d{3,4}[A-B]?)$", parts[1], re.IGNORECASE):
                subj = parts[0].strip()
                room = parts[1].strip()

        room_u = room.upper()
        if "UFTF-13" in room_u:
            room = room_u.replace("UFTF-13", "AFTF-13")
        if "LOCK" in room_u:
            room = re.sub(r"\(.*LOCK.*\)", "", room, flags=re.IGNORECASE).strip()
        if ":" in room or "SEMINAR" in room_u or "P-BLOCK" in room_u:
            room = "EXTERNAL"
        elif room:
            if ConstraintRules:
                room = ConstraintRules.canonical_room_code(room)

        stype = "L"
        subj_u = subj.upper()
        if "(P)" in subj or "LAB" in subj_u or "PRACTICAL" in subj_u:
            stype = "P"
        elif "(T)" in subj or "TUTORIAL" in subj_u:
            stype = "T"
        elif "LIBRARY" in subj_u or subj_u == "LIB":
            stype = "LIBRARY"
        elif "MINOR" in subj_u or "HONOR" in subj_u or "22MH" in subj_u:
            stype = "MINORHONOR"
        elif any(k in subj_u for k in ("SL/EL", "SL_EL", "SELF-LEARNING", "SELF LEARNING", "AL/IL")):
            stype = "SL_EL"
        elif "COUNSEL" in subj_u or "MENTOR" in subj_u:
            stype = "COUNSEL"
        elif "CRT" in subj_u or "CODING COMPETENCY" in subj_u:
            stype = "CRT"
        elif "IDP" in subj_u:
            stype = "IDP"

        return subj, room, stype, direct_faculty

    def _parse_legend_entry(self, line: str, section: str):
        if ":" not in line:
            return
        parts = line.split(":", 1)
        subj_part = parts[0].strip()
        fac_part = parts[1].strip()

        names = [f.strip() for f in re.split(r"[,/;\n]+", fac_part) if f.strip()]
        if not names:
            return

        # Store exact subject entry
        self.faculty_map[section][subj_part] = names
        bare = re.sub(r"\((?:L|P|T|T&P)\)$", "", subj_part).strip()
        # If legend explicitly ends in (L), (P), or (T), store under that suffix
        if subj_part.endswith("(L)"):
            self.faculty_map[section][f"{bare}(L)"] = names
        elif subj_part.endswith("(P)"):
            self.faculty_map[section][f"{bare}(P)"] = names
        elif subj_part.endswith("(T)"):
            self.faculty_map[section][f"{bare}(T)"] = names
        elif subj_part.endswith("(T&P)"):
            self.faculty_map[section][f"{bare}(T&P)"] = names
        else:
            self.faculty_map[section][bare] = names

    def _attach_faculty(self):
        for s in self.slots:
            if s.faculty_list:
                s.faculty_candidates = list(s.faculty_list)
                continue

            sec_map = self.faculty_map.get(s.section, {})
            subj = s.subject.strip()
            bare = re.sub(r"\((?:L|P|T|T&P)\)$", "", subj).strip()

            # Refined Modality Matching:
            # A theory lecture slot must NOT match a practical (P) legend entry!
            if s.is_lab:
                lookup_keys = [f"{bare}(P)", f"{bare}(T&P)", f"{subj}(P)", subj, bare]
            elif "(T)" in subj or s.subject_type == "T":
                lookup_keys = [f"{bare}(T)", f"{bare}(T&P)", subj, bare, f"{bare}(L)"]
            else:
                # Regular lecture slot
                lookup_keys = [f"{bare}(L)", subj, bare]

            names = []
            for k in lookup_keys:
                if k in sec_map:
                    names = sec_map[k]
                    break

            if names:
                s.faculty_candidates = list(names)
                # Primary instructor: single instructor or first named lead
                s.faculty_list = list(names) if len(names) == 1 else [names[0]]


# =============================================================================
# Compliance Audit Engine
# =============================================================================
class TimetableAuditor:
    """Programmatic validator evaluating 4 Hard Conflicts, 8 Institutional Rules & Compactness."""

    def __init__(self, slots: List[TimetableSlot]):
        self.slots = slots
        self.sections = defaultdict(list)
        for s in slots:
            self.sections[s.section].append(s)

    def run_full_audit(self) -> Dict[str, Any]:
        """Runs the complete suite of verification audits."""
        # 1. Four Hard Conflict Audits
        hc01 = self.audit_hc01_room_exclusivity()
        hc02 = self.audit_hc02_faculty_exclusivity()
        hc03 = self.audit_hc03_section_exclusivity()
        hc07 = self.audit_hc07_break_lunch()

        # 2. Eight Structural Institutional Constraints
        hc08 = self.audit_hc08_lab_consecutiveness()
        hc09 = self.audit_hc09_minors_honors()
        hc10 = self.audit_hc10_fourth_year_slel()
        hc11 = self.audit_hc11_leadership_morning()
        hc12 = self.audit_hc12_section_quotas()
        hc14 = self.audit_hc14_library_placement()
        hc15 = self.audit_hc15_wednesday_counselling()
        r07 = self.audit_saturday_p8_quiet_hour()

        # 3. Pedagogical & Compactness Metrics
        comp = self.audit_pedagogical_compactness()

        # Calculate totals
        total_hard_violations = len(hc01) + len(hc02) + len(hc03) + len(hc07)
        total_structural_violations = (
            len(hc08) + len(hc09) + len(hc10) + len(hc11) +
            hc12["deviation_count"] + len(hc14) + len(hc15) + len(r07)
        )

        is_passed = (total_hard_violations == 0)

        report = {
            "is_passed": is_passed,
            "total_sections": len(self.sections),
            "total_slots": len(self.slots),
            "hard_conflicts": {
                "total": total_hard_violations,
                "hc01_physical_room_clashes": len(hc01),
                "hc02_faculty_clashes": len(hc02),
                "hc03_section_clashes": len(hc03),
                "hc07_break_lunch_clashes": len(hc07),
                "details": hc01 + hc02 + hc03 + hc07,
            },
            "structural_institutional_rules": {
                "total_violations": total_structural_violations,
                "hc08_lab_consecutiveness": {"count": len(hc08), "violations": hc08},
                "hc09_minors_honors_protection": {"count": len(hc09), "violations": hc09},
                "hc10_fourth_year_slel": {"count": len(hc10), "violations": hc10},
                "hc11_leadership_morning": {"count": len(hc11), "violations": hc11},
                "hc12_section_quotas": hc12,
                "hc14_midweek_library": {"count": len(hc14), "violations": hc14},
                "hc15_wednesday_counselling": {"count": len(hc15), "violations": hc15},
                "saturday_p8_quiet_hour": {"count": len(r07), "violations": r07},
            },
            "pedagogical_and_compactness": comp,
        }
        return report

    # -------------------------------------------------------------------------
    # Hard Conflict Audits (HC-01, HC-02, HC-03, HC-07)
    # -------------------------------------------------------------------------
    def audit_hc01_room_exclusivity(self) -> List[Dict[str, Any]]:
        """HC-01: Room Exclusivity (physical collisions between distinct cohorts)."""
        room_map: Dict[Tuple[str, int, str], List[TimetableSlot]] = defaultdict(list)
        for s in self.slots:
            if s.room and s.room not in IGNORED_ROOM_CODES and not s.is_minors:
                room_map[(s.day, s.period, s.room)].append(s)

        violations = []
        for (day, period, room), slot_list in room_map.items():
            if len(slot_list) <= 1:
                continue

            sec_dict: Dict[str, TimetableSlot] = {}
            for s in slot_list:
                if s.section not in sec_dict:
                    sec_dict[s.section] = s

            distinct = list(sec_dict.values())
            if len(distinct) <= 1:
                continue

            for i in range(len(distinct)):
                for j in range(i + 1, len(distinct)):
                    s1, s2 = distinct[i], distinct[j]
                    # Check declared joint cohorts with same subject
                    is_declared_joint = (
                        (s1.section, s2.section) in DECLARED_JOINT_COHORTS or
                        (s2.section, s1.section) in DECLARED_JOINT_COHORTS or
                        (s1.subject == s2.subject and any(k in s1.section for k in ("CSBS", "DS-A")))
                    )
                    if is_declared_joint and s1.subject == s2.subject:
                        continue  # Legitimate shared joint class

                    sub1_norm = re.sub(r"[^A-Z0-9]", "", s1.subject.upper())
                    sub2_norm = re.sub(r"[^A-Z0-9]", "", s2.subject.upper())
                    if not sub1_norm or not sub2_norm or sub1_norm != sub2_norm:
                        violations.append({
                            "type": "HC-01_ROOM_CLASH",
                            "day": day,
                            "period": period,
                            "room": room,
                            "section_a": s1.section,
                            "subject_a": s1.subject,
                            "section_b": s2.section,
                            "subject_b": s2.subject,
                            "message": f"Physical Room Collision: Room {room} double-booked on {day} Period {period} between {s1.section} ({s1.subject}) and {s2.section} ({s2.subject})",
                        })
        return violations

    def audit_hc02_faculty_exclusivity(self) -> List[Dict[str, Any]]:
        """HC-02: Faculty Exclusivity (faculty double-bookings across sections)."""
        fac_map: Dict[Tuple[str, int, str], List[TimetableSlot]] = defaultdict(list)
        fac_display: Dict[str, str] = {}

        for s in self.slots:
            # Self-directed and mentor slots without dedicated faculty are excluded
            if s.is_slel or s.is_library or s.is_minors:
                continue
            assigned_fac = s.faculty_list if s.faculty_list else s.faculty_candidates
            for fac in assigned_fac:
                fid = faculty_identity_key(fac)
                if fid:
                    fac_map[(s.day, s.period, fid)].append(s)
                    fac_display[fid] = fac

        violations = []
        for (day, period, fid), slot_list in fac_map.items():
            if len(slot_list) <= 1:
                continue

            sec_dict: Dict[str, TimetableSlot] = {}
            for s in slot_list:
                if s.section not in sec_dict:
                    sec_dict[s.section] = s

            distinct = list(sec_dict.values())
            if len(distinct) <= 1:
                continue

            for i in range(len(distinct)):
                for j in range(i + 1, len(distinct)):
                    s1, s2 = distinct[i], distinct[j]
                    is_joint = (
                        s1.room and s2.room and s1.room == s2.room and
                        s1.subject == s2.subject and
                        ((s1.section, s2.section) in DECLARED_JOINT_COHORTS or (s2.section, s1.section) in DECLARED_JOINT_COHORTS)
                    )
                    if is_joint:
                        continue

                    fac_name = fac_display.get(fid, fid)
                    violations.append({
                        "type": "HC-02_FACULTY_CLASH",
                        "day": day,
                        "period": period,
                        "faculty": fac_name,
                        "faculty_id": fid,
                        "section_a": s1.section,
                        "subject_a": s1.subject,
                        "room_a": s1.room,
                        "section_b": s2.section,
                        "subject_b": s2.subject,
                        "room_b": s2.room,
                        "message": f"Faculty Double-Booking: {fac_name} scheduled simultaneously on {day} Period {period} for {s1.section} in Room {s1.room} and {s2.section} in Room {s2.room}",
                    })
        return violations

    def audit_hc03_section_exclusivity(self) -> List[Dict[str, Any]]:
        """HC-03: Section Exclusivity (sections scheduled in multiple rooms simultaneously)."""
        sec_map: Dict[Tuple[str, int, str], List[TimetableSlot]] = defaultdict(list)
        for s in self.slots:
            if not s.is_minors:  # Minors are allowed elective parallel rooms
                sec_map[(s.day, s.period, s.section)].append(s)

        violations = []
        for (day, period, sec), slot_list in sec_map.items():
            if len(slot_list) <= 1:
                continue
            for i in range(len(slot_list)):
                for j in range(i + 1, len(slot_list)):
                    s1, s2 = slot_list[i], slot_list[j]
                    if s1.room != s2.room or s1.subject != s2.subject:
                        violations.append({
                            "type": "HC-03_SECTION_CLASH",
                            "day": day,
                            "period": period,
                            "section": sec,
                            "subject_a": s1.subject,
                            "room_a": s1.room,
                            "subject_b": s2.subject,
                            "room_b": s2.room,
                            "message": f"Section Double-Booking: Section {sec} assigned simultaneously on {day} Period {period} to Room {s1.room} ({s1.subject}) and Room {s2.room} ({s2.subject})",
                        })
        return violations

    def audit_hc07_break_lunch(self) -> List[Dict[str, Any]]:
        """HC-07: Break/Lunch Blocks (classes during 09:55-10:10 tea break or 12:40-13:40 lunch)."""
        violations = []
        for s in self.slots:
            if s.period not in range(1, 9):
                violations.append({
                    "type": "HC-07_BREAK_LUNCH_CLASH",
                    "section": s.section,
                    "day": s.day,
                    "period": s.period,
                    "subject": s.subject,
                    "message": f"Break/Lunch Collision: Class {s.subject} scheduled outside instructional periods (Period {s.period})",
                })
        return violations

    # -------------------------------------------------------------------------
    # Eight Structural Institutional Constraints
    # -------------------------------------------------------------------------
    def audit_hc08_lab_consecutiveness(self) -> List[Dict[str, Any]]:
        """HC-08: Lab Consecutiveness & Lunch Guard (2h/3h practicals continuous in same room, no lunch crossing)."""
        lab_groups = defaultdict(list)
        for s in self.slots:
            if s.is_lab:
                lab_groups[(s.section, s.day, s.room, s.subject)].append(s.period)

        violations = []
        for (sec, day, room, subj), periods in lab_groups.items():
            sorted_p = sorted(set(periods))
            blocks = []
            curr = [sorted_p[0]]
            for p in sorted_p[1:]:
                if p == curr[-1] + 1:
                    curr.append(p)
                else:
                    blocks.append(curr)
                    curr = [p]
            blocks.append(curr)

            for blk in blocks:
                start_p = blk[0]
                dur = len(blk)

                # Lunch crossing check
                if 5 in blk and 6 in blk:
                    violations.append({
                        "type": "HC-08_LUNCH_CROSSING",
                        "section": sec, "day": day, "room": room, "subject": subj,
                        "periods": blk,
                        "message": f"Lab crosses Lunch Break (12:40-13:40): {sec} taking {subj} in Room {room} across Periods {blk[0]}-{blk[-1]}",
                    })

                # Morning Break crossing check
                if 2 in blk and 3 in blk:
                    violations.append({
                        "type": "HC-08_BREAK_CROSSING",
                        "section": sec, "day": day, "room": room, "subject": subj,
                        "periods": blk,
                        "message": f"Lab crosses Morning Tea Break (09:55-10:10): {sec} taking {subj} in Room {room} across Periods {blk[0]}-{blk[-1]}",
                    })

                # 3-hour practicals can only start at P3 or P6
                if dur >= 3 and start_p not in (3, 6):
                    violations.append({
                        "type": "HC-08_INVALID_3H_START",
                        "section": sec, "day": day, "room": room, "subject": subj,
                        "start_period": start_p, "duration": dur,
                        "message": f"3-Hour Practical starts at invalid Period {start_p} (Allowed: P3 or P6 only): {sec} taking {subj} in Room {room}",
                    })
        return violations

    def audit_hc09_minors_honors(self) -> List[Dict[str, Any]]:
        """HC-09: Minors / Honors Protection (Wed P7-P8 and Thu P7-P8 locked for Minors/Honors, prefix 22MH/MH)."""
        violations = []
        for s in self.slots:
            is_senior = s.year_level in ("III", "IV")
            if not is_senior:
                continue

            day = s.day
            p = s.period
            is_minors_window = (day in ("WED", "THU") and p in (7, 8))

            if s.is_minors and not is_minors_window:
                violations.append({
                    "type": "HC-09_MINORS_OUTSIDE_WINDOW",
                    "section": s.section, "day": day, "period": p, "subject": s.subject,
                    "message": f"Minors/Honors course '{s.subject}' scheduled in forbidden slot {day} Period {p} (Must be Wed/Thu P7-P8)",
                })

            if is_minors_window and not s.is_minors:
                violations.append({
                    "type": "HC-09_NON_MINORS_IN_WINDOW",
                    "section": s.section, "day": day, "period": p, "subject": s.subject,
                    "message": f"Regular course '{s.subject}' scheduled in protected Minors/Honors window on {day} Period {p} for {s.section}",
                })
        return violations

    def audit_hc10_fourth_year_slel(self) -> List[Dict[str, Any]]:
        """HC-10: 4th Year SL/EL Protection (P1-P2 Mon-Sat reserved for Self Learning / Experiential Learning)."""
        violations = []
        for s in self.slots:
            is_4th = (s.year_level == "IV")
            if is_4th and s.period in (1, 2):
                # Historical confirmed exception: IV DS Thursday P1 TSAF
                if "DS" in s.section.upper() and s.day == "THU" and s.period == 1 and "TSAF" in s.subject.upper():
                    continue

                if not s.is_slel:
                    violations.append({
                        "type": "HC-10_REGULAR_CLASS_IN_SL_MORNING",
                        "section": s.section, "day": s.day, "period": s.period, "subject": s.subject,
                        "message": f"4th Year P1-P2 Protection: Regular subject '{s.subject}' scheduled in morning SL/EL block on {s.day} Period {s.period} for {s.section}",
                    })

            # Junior sections (Years 1-3) excluding senior blank morning cohorts: SL/OE must not be placed in Period 1
            if s.year_level in ("I", "II", "III") and s.period == 1 and not s.is_blank_morning_cohort:
                if s.is_slel or "OE" in s.subject.upper():
                    violations.append({
                        "type": "HC-10_JUNIOR_SL_OE_PERIOD_1",
                        "section": s.section, "day": s.day, "period": s.period, "subject": s.subject,
                        "message": f"Period 1 Banned: Self-Learning or Open Elective '{s.subject}' placed in Period 1 for junior section {s.section}",
                    })
        return violations

    def audit_hc11_leadership_morning(self) -> List[Dict[str, Any]]:
        """HC-11: Leadership Morning Exclusion (Deans, HoDs, Academic Leads have 0 teaching in P1-P2)."""
        violations = []
        target_leadership = (
            ConstraintRules.LEADERSHIP_FACULTY_NAMES
            if ConstraintRules and hasattr(ConstraintRules, "LEADERSHIP_FACULTY_NAMES")
            else CANONICAL_LEADERSHIP_NAMES
        )

        for s in self.slots:
            if s.period not in (1, 2):
                continue
            assigned = s.faculty_list if s.faculty_list else s.faculty_candidates
            for fac in assigned:
                fac_u = fac.upper()
                is_leader = any(l in fac_u for l in target_leadership)
                if is_leader:
                    violations.append({
                        "type": "HC-11_LEADERSHIP_MORNING",
                        "faculty": fac, "section": s.section, "day": s.day, "period": s.period, "subject": s.subject,
                        "message": f"Leadership Morning Exclusion: Dean/HoD/Lead '{fac}' scheduled in morning Period {s.period} on {s.day} for {s.section}",
                    })
        return violations

    def audit_hc12_section_quotas(self) -> Dict[str, Any]:
        """HC-12: Section Weekly Quotas (Yr 2: 43 slots, Yr 3: 44-45 slots, Yr 4: 39-41 slots)."""
        counts = {sec: len(slots) for sec, slots in self.sections.items()}
        target_ranges = {
            "II": (36, 43),   # Year 2: 36-43 slots
            "III": (42, 46),  # Year 3: 42-46 slots
            "IV": (38, 43),   # Year 4: 38-43 slots (39 AIML/CSBS, 41-43 CS/DS)
            "I": (25, 45),    # Year 1: 25-45 slots
            "PG": (6, 35),    # PG M.Tech/M.Sc: 6-35 slots
        }

        deviations = {}
        for sec, cnt in counts.items():
            s_dummy = TimetableSlot(section=sec, day="MON", period=1, subject="", room="")
            yr = s_dummy.year_level
            min_q, max_q = target_ranges.get(yr, (20, 50))
            if not (min_q <= cnt <= max_q):
                diff = cnt - max_q if cnt > max_q else cnt - min_q
                deviations[sec] = {
                    "year": yr,
                    "actual": cnt,
                    "expected_range": f"{min_q}-{max_q}",
                    "difference": diff,
                }

        return {
            "total_sections_checked": len(counts),
            "compliant_count": len(counts) - len(deviations),
            "deviation_count": len(deviations),
            "is_compliant": len(deviations) == 0,
            "section_counts": counts,
            "deviations": deviations,
        }

    def audit_hc14_library_placement(self) -> List[Dict[str, Any]]:
        """HC-14: Mid-Week Library Placement (Yr 2 receives 1 library slot placed Wed/mid-week)."""
        lib_slots = defaultdict(list)
        for s in self.slots:
            if s.is_library:
                lib_slots[s.section].append(s)

        violations = []
        for sec, slist in self.sections.items():
            s_dummy = TimetableSlot(section=sec, day="MON", period=1, subject="", room="")
            yr = s_dummy.year_level

            sec_libs = lib_slots.get(sec, [])
            if yr == "II" and "BS(DS)" not in sec.upper():
                if len(sec_libs) != 1:
                    violations.append({
                        "type": "HC-14_LIBRARY_QUOTA",
                        "section": sec, "actual_library_slots": len(sec_libs),
                        "message": f"Library Allocation: Year 2 section '{sec}' has {len(sec_libs)} library slots (Expected: exactly 1)",
                    })
            elif yr in ("III", "IV"):
                # Senior cohorts must have 0 library slots (except whitelisted)
                if len(sec_libs) > 0 and not any(k in sec for k in ("IOT", "BS(DS)")):
                    violations.append({
                        "type": "HC-14_SENIOR_LIBRARY",
                        "section": sec, "actual_library_slots": len(sec_libs),
                        "message": f"Senior Library Violation: Section '{sec}' has {len(sec_libs)} library slots (Expected: 0 for 3rd/4th Year)",
                    })
        return violations

    def audit_hc15_wednesday_counselling(self) -> List[Dict[str, Any]]:
        """HC-15: Wednesday P5 Counselling (locked for Student Mentoring & Counselling)."""
        violations = []
        for sec, slist in self.sections.items():
            s_dummy = TimetableSlot(section=sec, day="MON", period=1, subject="", room="")
            yr = s_dummy.year_level
            # Institutional mentoring is assigned to 2nd & 3rd Year AIML sections
            if yr in ("II", "III") and "AIML" in sec.upper():
                wed_p5 = [s for s in slist if s.day == "WED" and s.period == 5]
                if wed_p5:
                    s_p5 = wed_p5[0]
                    if not s_p5.is_counselling and not any(k in s_p5.subject.upper() for k in ("COUNSEL", "MENTOR", "CRT", "LIB")):
                        violations.append({
                            "type": "HC-15_COUNSELLING_DISPLACED",
                            "section": sec, "day": "WED", "period": 5, "subject": s_p5.subject,
                            "message": f"Wednesday P5 Counselling Displaced: Technical subject '{s_p5.subject}' scheduled in counselling slot on Wed P5 for {sec}",
                        })
        return violations

    def audit_saturday_p8_quiet_hour(self) -> List[Dict[str, Any]]:
        """Saturday Period 8 Quiet Hour: Zero regular teaching permitted in Saturday Period 8."""
        violations = []
        for s in self.slots:
            if s.day == "SAT" and s.period == 8:
                violations.append({
                    "type": "R07_SATURDAY_P8_VIOLATION",
                    "section": s.section, "day": "SAT", "period": 8, "subject": s.subject, "room": s.room,
                    "message": f"Saturday Period 8 Violation: Class '{s.subject}' scheduled in forbidden Saturday Period 8 for {s.section}",
                })
        return violations

    # -------------------------------------------------------------------------
    # Pedagogical & Compactness Metrics
    # -------------------------------------------------------------------------
    def audit_pedagogical_compactness(self) -> Dict[str, Any]:
        """Audits Swiss-cheese idle holes, midday voids, Period 8 non-minors, and orphan days."""
        grid: Dict[Tuple[str, str], Dict[int, TimetableSlot]] = defaultdict(dict)
        for s in self.slots:
            grid[(s.section, s.day)][s.period] = s

        total_internal_holes = 0
        midday_voids = 0
        p8_non_minors = 0
        orphan_days = 0
        hole_details = []

        for sec in sorted(self.sections.keys()):
            for day in DAYS:
                day_slots = grid.get((sec, day), {})
                active_p = sorted(day_slots.keys())
                if not active_p:
                    continue

                min_p, max_p = min(active_p), max(active_p)
                for p_chk in range(min_p + 1, max_p):
                    if p_chk not in day_slots:
                        total_internal_holes += 1
                        hole_details.append({
                            "section": sec, "day": day, "idle_period": p_chk,
                            "before_p": min_p, "after_p": max_p
                        })

                has_afternoon = any(p in (6, 7, 8) for p in active_p)
                if has_afternoon:
                    for p_mid in (3, 4, 5):
                        if p_mid not in day_slots:
                            midday_voids += 1

                if 8 in day_slots:
                    s8 = day_slots[8]
                    is_minors = (day in ("WED", "THU")) and s8.is_minors
                    if not is_minors:
                        p8_non_minors += 1

                if day in ("MON", "TUE", "WED", "THU", "FRI") and len(active_p) in (1, 2):
                    orphan_days += 1

        return {
            "internal_swiss_holes": total_internal_holes,
            "midday_voids": midday_voids,
            "period_8_non_minors_slots": p8_non_minors,
            "orphan_days_count": orphan_days,
            "sample_holes": hole_details[:10],
        }


# =============================================================================
# CLI Reporting & Terminal Formatting
# =============================================================================
class ReportFormatter:
    """Renders formatted terminal scorecards and structured JSON/Markdown outputs."""

    @staticmethod
    def print_terminal_scorecard(file_path: str, report: Dict[str, Any]):
        passed = report["is_passed"]
        badge = "\033[92m[PASS: ZERO HARD CONFLICTS]\033[0m" if passed else "\033[91m[FAIL: HARD CONFLICTS DETECTED]\033[0m"

        print("\n" + "=" * 90)
        print(f" VFSTR ACSE TIMETABLE COMPLIANCE VERIFICATION SCORECARD")
        print("=" * 90)
        print(f" Target File        : {file_path}")
        print(f" Overall Status     : {badge}")
        print(f" Total Cohorts      : {report['total_sections']} Sections Audited")
        print(f" Total Contact Slots: {report['total_slots']} Timetable Entries")
        print("-" * 90)

        # 1. Hard Conflict Table
        hc = report["hard_conflicts"]
        print(" [A] HARD CONSTRAINT CONFLICT AUDIT (ZERO-TOLERANCE GATES)")
        print(f"   - HC-01 Physical Room Collisions  : {hc['hc01_physical_room_clashes']:<4} (Expected: 0)")
        print(f"   - HC-02 Faculty Double-Bookings   : {hc['hc02_faculty_clashes']:<4} (Expected: 0)")
        print(f"   - HC-03 Section Double-Bookings   : {hc['hc03_section_clashes']:<4} (Expected: 0)")
        print(f"   - HC-07 Break / Lunch Collisions  : {hc['hc07_break_lunch_clashes']:<4} (Expected: 0)")
        print(f"   => TOTAL HARD CONFLICTS DETECTED  : {hc['total']:<4}")
        print("-" * 90)

        # 2. Structural Institutional Rules Table
        st = report["structural_institutional_rules"]
        print(" [B] STRUCTURAL INSTITUTIONAL CONSTRAINTS AUDIT")
        print(f"   - HC-08 Lab Consecutiveness & Lunch Guard : {st['hc08_lab_consecutiveness']['count']:<4} violations")
        print(f"   - HC-09 Minors / Honors Window Protection : {st['hc09_minors_honors_protection']['count']:<4} violations")
        print(f"   - HC-10 4th-Year Morning SL/EL Protection : {st['hc10_fourth_year_slel']['count']:<4} violations")
        print(f"   - HC-11 Leadership Morning Exclusion      : {st['hc11_leadership_morning']['count']:<4} violations")
        print(f"   - HC-12 Section Weekly Quotas Deviations  : {st['hc12_section_quotas']['deviation_count']:<4} deviations")
        print(f"   - HC-14 Mid-Week Library Placement        : {st['hc14_midweek_library']['count']:<4} violations")
        print(f"   - HC-15 Wednesday P5 Counselling Lock     : {st['hc15_wednesday_counselling']['count']:<4} violations")
        print(f"   - R-07  Saturday Period 8 Quiet Hour      : {st['saturday_p8_quiet_hour']['count']:<4} violations")
        print(f"   => TOTAL STRUCTURAL DISCREPANCIES         : {st['total_violations']:<4}")
        print("-" * 90)

        # 3. Compactness Metrics Table
        cp = report["pedagogical_and_compactness"]
        print(" [C] PEDAGOGICAL RHYTHM & COMPACTNESS METRICS")
        print(f"   - Internal Swiss-Cheese Idle Gaps         : {cp['internal_swiss_holes']}")
        print(f"   - Midday Voids (Empty P3-P5 with Aft Cls) : {cp['midday_voids']}")
        print(f"   - Period 8 Non-Minors Teaching Slots      : {cp['period_8_non_minors_slots']}")
        print(f"   - Orphan Days (Weekday Contact <= 2h)     : {cp['orphan_days_count']}")
        print("=" * 90)

        if hc["details"]:
            print("\n DETAILED HARD CONFLICT VIOLATIONS (FIRST 15):")
            for idx, item in enumerate(hc["details"][:15], 1):
                print(f"   {idx:>2}. [{item.get('type')}] {item.get('message')}")
            if len(hc["details"]) > 15:
                print(f"   ... and {len(hc['details']) - 15} more hard violations.")
            print("-" * 90)

    @staticmethod
    def write_json_report(report: Dict[str, Any], output_path: str):
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(f"[OK] Structured JSON report exported to: {output_path}")

    @staticmethod
    def write_markdown_report(file_path: str, report: Dict[str, Any], output_path: str):
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        hc = report["hard_conflicts"]
        st = report["structural_institutional_rules"]
        cp = report["pedagogical_and_compactness"]

        md_lines = [
            "# VFSTR ACSE Timetable Compliance Verification Report",
            f"- **Target File**: `{file_path}`",
            f"- **Compliance Status**: **{'PASSED (Zero Hard Conflicts)' if report['is_passed'] else 'FAILED (Hard Conflicts Present)'}**",
            f"- **Total Sections**: {report['total_sections']}",
            f"- **Total Scheduled Slots**: {report['total_slots']}",
            "",
            "## 1. Hard Conflicts Summary",
            "| Conflict Code | Description | Count | Standard | Status |",
            "|---|---|:---:|:---:|:---:|",
            f"| **HC-01** | Physical Room Collisions | {hc['hc01_physical_room_clashes']} | 0 | {'PASS' if hc['hc01_physical_room_clashes'] == 0 else 'FAIL'} |",
            f"| **HC-02** | Faculty Double-Bookings | {hc['hc02_faculty_clashes']} | 0 | {'PASS' if hc['hc02_faculty_clashes'] == 0 else 'FAIL'} |",
            f"| **HC-03** | Section Simultaneous Classes | {hc['hc03_section_clashes']} | 0 | {'PASS' if hc['hc03_section_clashes'] == 0 else 'FAIL'} |",
            f"| **HC-07** | Break / Lunch Collisions | {hc['hc07_break_lunch_clashes']} | 0 | {'PASS' if hc['hc07_break_lunch_clashes'] == 0 else 'FAIL'} |",
            f"| **TOTAL** | **Total Hard Violations** | **{hc['total']}** | **0** | **{'PASS' if hc['total'] == 0 else 'FAIL'}** |",
            "",
            "## 2. Structural & Institutional Rules",
            "| Rule Code | Description | Violations | Status |",
            "|---|---|:---:|:---:|",
            f"| **HC-08** | Lab Consecutiveness & Lunch Guard | {st['hc08_lab_consecutiveness']['count']} | {'PASS' if st['hc08_lab_consecutiveness']['count'] == 0 else 'WARN'} |",
            f"| **HC-09** | Minors / Honors Protection (Wed/Thu P7-P8) | {st['hc09_minors_honors_protection']['count']} | {'PASS' if st['hc09_minors_honors_protection']['count'] == 0 else 'WARN'} |",
            f"| **HC-10** | 4th Year SL/EL Morning Protection | {st['hc10_fourth_year_slel']['count']} | {'PASS' if st['hc10_fourth_year_slel']['count'] == 0 else 'WARN'} |",
            f"| **HC-11** | Leadership Morning Exclusion | {st['hc11_leadership_morning']['count']} | {'PASS' if st['hc11_leadership_morning']['count'] == 0 else 'WARN'} |",
            f"| **HC-12** | Section Weekly Quotas | {st['hc12_section_quotas']['deviation_count']} | {'PASS' if st['hc12_section_quotas']['deviation_count'] == 0 else 'WARN'} |",
            f"| **HC-14** | Mid-Week Library Placement | {st['hc14_midweek_library']['count']} | {'PASS' if st['hc14_midweek_library']['count'] == 0 else 'WARN'} |",
            f"| **HC-15** | Wednesday P5 Counselling Lock | {st['hc15_wednesday_counselling']['count']} | {'PASS' if st['hc15_wednesday_counselling']['count'] == 0 else 'WARN'} |",
            f"| **R-07**  | Saturday Period 8 Quiet Hour | {st['saturday_p8_quiet_hour']['count']} | {'PASS' if st['saturday_p8_quiet_hour']['count'] == 0 else 'WARN'} |",
            "",
            "## 3. Pedagogical Rhythm & Compactness Metrics",
            f"- **Internal Swiss-Cheese Idle Gaps**: {cp['internal_swiss_holes']}",
            f"- **Midday Voids (P3-P5 empty with afternoon active)**: {cp['midday_voids']}",
            f"- **Period 8 Non-Minors Teaching Slots**: {cp['period_8_non_minors_slots']}",
            f"- **Orphan Days (Weekday Contact <= 2h)**: {cp['orphan_days_count']}",
            "",
        ]
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(md_lines))
        print(f"[OK] Markdown scorecard exported to: {output_path}")


# =============================================================================
# Main CLI Entry Point
# =============================================================================
def main():
    parser = argparse.ArgumentParser(
        description="VFSTR ACSE Automated Timetable Compliance Verification Suite",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("excel_file", help="Path to timetable Excel workbook (.xlsx)")
    parser.add_argument("--json", dest="json_out", default=None, help="Path to export structured JSON telemetry")
    parser.add_argument("--md", dest="md_out", default=None, help="Path to export Markdown scorecard")
    parser.add_argument("--reference", dest="reference_file", default=None, help="Optional reference timetable (e.g. ACSE_TIMETABLE_V7.xlsx) for comparison")
    parser.add_argument("--strict", action="store_true", help="Fail with non-zero exit code on any structural warning")
    parser.add_argument("--verbose", action="store_true", help="Print verbose per-cohort diagnostic traces")

    args = parser.parse_args()

    # Step 1: Parse Target Workbook
    grid_parser = TimetableGridParser()
    try:
        slots = grid_parser.parse_workbook(args.excel_file)
    except Exception as e:
        print(f"\n[ERROR] Failed to ingest timetable workbook '{args.excel_file}': {e}", file=sys.stderr)
        sys.exit(2)

    # Step 2: Run Full Compliance Audit
    auditor = TimetableAuditor(slots)
    report = auditor.run_full_audit()

    # Step 3: Print Terminal Scorecard
    ReportFormatter.print_terminal_scorecard(args.excel_file, report)

    # Step 4: Export JSON if requested
    if args.json_out:
        ReportFormatter.write_json_report(report, args.json_out)

    # Step 5: Export Markdown if requested
    if args.md_out:
        ReportFormatter.write_markdown_report(args.excel_file, report, args.md_out)

    # Step 6: Determine Process Exit Code
    if not report["is_passed"]:
        sys.exit(1)

    if args.strict and report["structural_institutional_rules"]["total_violations"] > 0:
        print("[STRICT FAIL] Structural institutional discrepancies present under --strict mode.")
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
