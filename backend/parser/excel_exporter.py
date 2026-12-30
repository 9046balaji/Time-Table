import io
import os
import re
import openpyxl  # type: ignore
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
from typing import List, Dict, Any, Optional, Tuple

from .excel_parser import (
    ROUNDTRIP_METADATA_HEADERS,
    ROUNDTRIP_METADATA_MARKER,
    ROUNDTRIP_METADATA_SHEET,
    ROUNDTRIP_METADATA_VERSION,
    ExcelTimetableParser,
    resolve_version_path,
)
from .normalizer import get_subject_full_name


# Legacy VFSTR cohort presets are strictly opt-in (ENABLE_LEGACY_VFSTR_COHORT_PRESETS=true
# or include_legacy_vfstr_presets=True) so unrelated institutions never inherit VFSTR sections.
LEGACY_VFSTR_COHORT_GROUPS = {
    "II_AIML": {
        "label": "B.Tech II Year AIML (Sections A-L)",
        "sections": ["II AIML-A", "II AIML-B", "II AIML-C", "II AIML-D", "II AIML-E", "II AIML-F", "II AIML-G", "II AIML-H", "II AIML-I", "II AIML-J", "II AIML-K", "II AIML-L"]
    },
    "III_AIML": {
        "label": "B.Tech III Year AIML (Sections A-G)",
        "sections": ["III AIML-A", "III AIML-B", "III AIML-C", "III AIML-D", "III AIML-E", "III AIML-F", "III AIML-G"]
    },
    "IV_AIML": {
        "label": "B.Tech IV Year AIML (Sections A-E)",
        "sections": ["IV AIML-A", "IV AIML-B", "IV AIML-C", "IV AIML-D", "IV AIML-E"]
    },
    "CS_DS": {
        "label": "B.Tech CS & DS (All Years)",
        "sections": ["II CS-A", "II CS-B", "III CS", "IV CS", "II DS-A", "II DS-B", "III DS-A", "III DS-B", "IV DS"]
    },
    "CSBS_IOT": {
        "label": "B.Tech CSBS & IOT (All Years)",
        "sections": ["II CSBS", "III CSBS", "IV - CSBS", "II IOT", "III IOT"]
    },
    "SPECIAL_PG": {
        "label": "Special Programs & Minor/Honors",
        "sections": ["II BS(DS)", "III BS(DS)", "II MSC (DS)", "MINORS/HONORS"]
    }
}
COHORT_GROUPS: Dict[str, Dict[str, Any]] = {}


class ExcelTimetableExporter:
    # MEDIUM-05 FIX: BREAK/LUNCH labels in Period row are short labels only;
    # the full time range ("09:55 - 10:10") appears only in the Time Subheader row below.
    PERIOD_HEADERS        = ["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"]
    TIME_SLOT_SUBHEADERS  = ["Day/Hour", "8:15-9:05", "9:05-9:55", "09:55-10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40-13:40", "13:40-14:30", "14:30-15:20", "15:20-16:05"]
    DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

    def __init__(
        self,
        operating_days: Optional[List[str]] = None,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        title_banner: Optional[str] = None,
    ) -> None:
        self.custom_operating_days = (
            [str(d).strip().upper()[:3] for d in operating_days if str(d).strip()]
            if operating_days
            else None
        )
        self.custom_time_slots = list(time_slots) if time_slots else None
        self.title_banner = title_banner

    @staticmethod
    def _time_str(val: Any) -> str:
        if val is None:
            return ""
        if hasattr(val, "strftime"):
            return val.strftime("%H:%M")
        txt = str(val).strip()
        if len(txt) >= 5 and ":" in txt:
            return txt[:5]
        return txt

    @staticmethod
    def _time_minutes(val: Any) -> Optional[int]:
        txt = ExcelTimetableExporter._time_str(val)
        if ":" not in txt:
            return None
        try:
            hh, mm = txt.split(":", 1)
            return int(hh) * 60 + int(mm)
        except Exception:
            return None

    def _resolve_grid_layout(
        self,
        timetable_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        tt = timetable_data or {}
        days = (
            [str(d).strip().upper()[:3] for d in tt["operating_days"] if str(d).strip()]
            if tt.get("operating_days")
            else list(self.custom_operating_days or self.DAYS)
        )
        ts_rows = tt.get("time_slots") or self.custom_time_slots

        if not ts_rows:
            # Exact VFSTR legacy 6x8 layout
            return {
                "days": days,
                "period_headers": list(self.PERIOD_HEADERS),
                "time_subheaders": list(self.TIME_SLOT_SUBHEADERS),
                "period_mapping": [(1, 2), (2, 3), (3, 5), (4, 6), (5, 7), (6, 9), (7, 10), (8, 11)],
                "break_cols": [(4, "BREAK"), (8, "LUNCH")],
                "guard_after_periods": {2, 5, 8},
                "total_cols": 11,
                "is_custom": False,
            }

        # Derive dynamic teaching columns and break dividers from tenant time_slots
        teaching_by_p: Dict[int, Dict[str, Any]] = {}
        blocked_windows: List[Tuple[int, int, str, str]] = []
        for row in ts_rows:
            raw_p = row.get("period")
            is_blk = bool(row.get("is_blocked", False))
            label = str(row.get("slot_label") or row.get("slot_name") or "").strip()
            s_min = self._time_minutes(row.get("start_time"))
            e_min = self._time_minutes(row.get("end_time"))
            time_rng = (
                f"{self._time_str(row.get('start_time'))}-{self._time_str(row.get('end_time'))}"
                if row.get("start_time") and row.get("end_time")
                else ""
            )
            p_int = int(raw_p) if isinstance(raw_p, (int, float)) and not isinstance(raw_p, bool) else None
            if is_blk or p_int is None or p_int <= 0 or any(k in label.upper() for k in ("BREAK", "LUNCH", "PRAYER", "MEAL")):
                if s_min is not None and e_min is not None and e_min > s_min:
                    short_lbl = label.upper()[:10] if label else "BREAK"
                    blocked_windows.append((s_min, e_min, short_lbl, time_rng))
            else:
                if p_int not in teaching_by_p:
                    teaching_by_p[p_int] = {
                        "period": p_int,
                        "s_min": s_min,
                        "e_min": e_min,
                        "time_rng": time_rng,
                        "label": str(p_int),
                    }

        sorted_periods = sorted(teaching_by_p.keys())
        if not sorted_periods:
            return {
                "days": days,
                "period_headers": list(self.PERIOD_HEADERS),
                "time_subheaders": list(self.TIME_SLOT_SUBHEADERS),
                "period_mapping": [(1, 2), (2, 3), (3, 5), (4, 6), (5, 7), (6, 9), (7, 10), (8, 11)],
                "break_cols": [(4, "BREAK"), (8, "LUNCH")],
                "guard_after_periods": {2, 5, 8},
                "total_cols": 11,
                "is_custom": False,
            }

        period_headers = ["Period"]
        time_subheaders = ["Day/Hour"]
        period_mapping: List[Tuple[int, int]] = []
        break_cols: List[Tuple[int, str]] = []
        guard_after_periods: set[int] = {sorted_periods[-1]}

        seen_breaks: set[Tuple[int, int]] = set()
        col_cursor = 2
        for idx_p, p_num in enumerate(sorted_periods):
            info = teaching_by_p[p_num]
            period_headers.append(info["label"])
            time_subheaders.append(info["time_rng"] or f"P{p_num}")
            period_mapping.append((p_num, col_cursor))
            col_cursor += 1

            if idx_p + 1 < len(sorted_periods):
                nxt_p = sorted_periods[idx_p + 1]
                nxt_info = teaching_by_p[nxt_p]
                cur_e = info["e_min"]
                nxt_s = nxt_info["s_min"]
                matched_blk = None
                if cur_e is not None and nxt_s is not None and nxt_s - cur_e >= 10:
                    for b_s, b_e, b_lbl, b_rng in blocked_windows:
                        if b_s >= cur_e - 1 and b_e <= nxt_s + 1:
                            matched_blk = (b_s, b_e, b_lbl, b_rng)
                            break
                    if matched_blk is None and nxt_s - cur_e >= 25:
                        matched_blk = (cur_e, nxt_s, "LUNCH", f"{cur_e // 60:02d}:{cur_e % 60:02d}-{nxt_s // 60:02d}:{nxt_s % 60:02d}")
                    elif matched_blk is None and nxt_s - cur_e >= 12:
                        matched_blk = (cur_e, nxt_s, "BREAK", f"{cur_e // 60:02d}:{cur_e % 60:02d}-{nxt_s // 60:02d}:{nxt_s % 60:02d}")
                if matched_blk is not None:
                    b_key = (matched_blk[0], matched_blk[1])
                    if b_key not in seen_breaks:
                        seen_breaks.add(b_key)
                        period_headers.append(matched_blk[2])
                        time_subheaders.append(matched_blk[3])
                        break_cols.append((col_cursor, matched_blk[2]))
                        guard_after_periods.add(p_num)
                        col_cursor += 1

        return {
            "days": days,
            "period_headers": period_headers,
            "time_subheaders": time_subheaders,
            "period_mapping": period_mapping,
            "break_cols": break_cols,
            "guard_after_periods": guard_after_periods,
            "total_cols": len(period_headers),
            "is_custom": True,
        }

    def _resolve_shift_grid_layouts(self, timetable_data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Resolve one independent display grid for every version-bound shift."""
        raw_calendars = timetable_data.get("shift_calendars")
        if not isinstance(raw_calendars, dict) or not raw_calendars:
            return {}
        layouts: Dict[str, Dict[str, Any]] = {}
        for raw_shift, calendar in raw_calendars.items():
            shift = str(raw_shift or "").strip().upper()
            if not shift or len(shift) > 20 or shift in layouts:
                raise ValueError(f"Invalid or duplicate export shift {raw_shift!r}")
            if not isinstance(calendar, dict):
                raise ValueError(f"Export calendar for shift {shift} must be a mapping")
            time_slots = calendar.get("time_slots")
            operating_days = calendar.get("operating_days")
            if not isinstance(time_slots, list) or not time_slots:
                raise ValueError(f"Export calendar for shift {shift} has no time slots")
            if not isinstance(operating_days, list) or not operating_days:
                raise ValueError(f"Export calendar for shift {shift} has no operating days")
            layouts[shift] = self._resolve_grid_layout({
                **timetable_data,
                "operating_days": operating_days,
                "time_slots": time_slots,
            })
        return layouts

    @staticmethod
    def _section_shift_code(section: Any, timetable_data: Dict[str, Any]) -> str:
        name = str(section.get("name") or section.get("id") or "").strip()
        direct = section.get("shift_code")
        if direct:
            return str(direct).strip().upper()
        section_shifts = timetable_data.get("section_shifts")
        if isinstance(section_shifts, dict):
            return str(section_shifts.get(name) or "").strip().upper()
        return ""

    def _layout_for_section(
        self,
        section: Any,
        timetable_data: Dict[str, Any],
        fallback: Dict[str, Any],
        shift_layouts: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not shift_layouts:
            return fallback
        shift = self._section_shift_code(section, timetable_data)
        if not shift and len(shift_layouts) == 1:
            return next(iter(shift_layouts.values()))
        if not shift or shift not in shift_layouts:
            raise ValueError(f"Export section {section!r} has no matching shift calendar")
        return shift_layouts[shift]

    def _write_section_block(
        self,
        ws: Any,
        start_row: int,
        sec_name: str,
        slots: List[Dict[str, Any]],
        layout: Optional[Dict[str, Any]] = None,
        slots_pre_filtered: bool = False,
    ) -> int:
        """Render complete weekly section timetable block at start_row and return next start row after 3 blank spacers."""
        from openpyxl.utils import get_column_letter

        lay = layout or self._resolve_grid_layout()
        days = lay["days"]
        period_headers = lay["period_headers"]
        time_subheaders = lay["time_subheaders"]
        period_mapping = lay["period_mapping"]
        break_cols = lay["break_cols"]
        guard_after_periods = lay["guard_after_periods"]
        total_cols = int(lay["total_cols"])

        header_font = Font(name="Calibri", size=10, bold=True, color="000000")
        header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        banner_font = Font(name="Calibri", size=11, bold=True, color="000000")
        banner_fill = PatternFill(start_color="C084FC", end_color="C084FC", fill_type="solid") # Soft Purple Banner

        subj_font = Font(name="Calibri", size=9, bold=True, color="000000")
        bold_font = Font(name="Calibri", size=10, bold=True)
        cell_font = Font(name="Calibri", size=9, bold=False)

        thin_border = Border(
            left=Side(style='thin', color='000000'),
            right=Side(style='thin', color='000000'),
            top=Side(style='thin', color='000000'),
            bottom=Side(style='thin', color='000000')
        )
        center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

        # Row start_row: Academic year / Institution title
        ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=total_cols)
        ws.cell(
            row=start_row,
            column=1,
            value=self.title_banner or "Academic year 2026- 27 (I Semester)",
        ).font = Font(name="Calibri", size=11, bold=True)
        ws.cell(row=start_row, column=1).alignment = center_align

        # Row start_row+2: Purple Section Name Banner
        banner_row = start_row + 2
        ws.merge_cells(start_row=banner_row, start_column=1, end_row=banner_row, end_column=total_cols)
        b_cell = ws.cell(row=banner_row, column=1, value=sec_name)
        b_cell.font = banner_font
        b_cell.fill = banner_fill
        b_cell.alignment = center_align

        # Row start_row+3: Period Headers
        p_header_row = start_row + 3
        for col_idx, text in enumerate(period_headers, start=1):
            cell = ws.cell(row=p_header_row, column=col_idx, value=text)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align
            cell.border = thin_border

        # Row start_row+4: Time Subheaders
        t_header_row = start_row + 4
        for col_idx, text in enumerate(time_subheaders, start=1):
            cell = ws.cell(row=t_header_row, column=col_idx, value=text)
            cell.font = header_font
            cell.border = thin_border
            cell.alignment = center_align

        grid_start_row = start_row + 5
        grid_end_row = grid_start_row + max(1, len(days)) - 1

        # Merged Break / Lunch / Prayer Columns
        for blk_col_idx, blk_label in break_cols:
            vertical_lbl = "\n".join(list(blk_label.strip() or "BREAK"))
            if grid_end_row >= grid_start_row:
                ws.merge_cells(start_row=grid_start_row, start_column=blk_col_idx, end_row=grid_end_row, end_column=blk_col_idx)
            blk_cell = ws.cell(row=grid_start_row, column=blk_col_idx, value=vertical_lbl)
            blk_cell.font = Font(name="Calibri", size=10, bold=True)
            blk_cell.alignment = center_align
            for r in range(grid_start_row, grid_end_row + 1):
                ws.cell(row=r, column=blk_col_idx).border = thin_border

        faculty_lecture_map: Dict[str, str] = {}
        faculty_lab_map: Dict[str, str] = {}

        # Build set of continuation periods (period 2 of 2-period lab block) to leave blank (B-01).
        # Sort by (day, period) and skip rows already marked as continuations so per-period rows
        # carrying spanPeriods=2 do not chain-expand into subsequent periods.
        span_continuations = set()
        sec_slots_sorted = sorted(
            slots if slots_pre_filtered else [s for s in slots if (s.get("section") == sec_name or s.get("section_id") == sec_name)],
            key=lambda s: (str(s.get("day", "")), int(s.get("period", 0) or 0)),
        )
        for s in sec_slots_sorted:
            p = int(s.get("period", 0) or 0)
            day_s = s.get("day", "")
            if (day_s, p) in span_continuations:
                continue
            span = int(s.get("spanPeriods") or s.get("span_periods") or s.get("continuous_slots") or 1)
            if span > 1 and p not in guard_after_periods:
                for offset in range(1, min(span, 2)):
                    span_continuations.add((day_s, p + offset))

        # Track merged cells to avoid overwriting continuation cells
        merged_cell_coords = set()

        # Rows grid_start_row..grid_end_row: Dynamic working days
        for d_off, day in enumerate(days):
            r_num = grid_start_row + d_off
            ws.cell(row=r_num, column=1, value=day).font = bold_font
            ws.cell(row=r_num, column=1).alignment = center_align
            ws.cell(row=r_num, column=1).border = thin_border

            # First pass: set borders and alignments for all columns
            for col_i in range(1, total_cols + 1):
                ws.cell(row=r_num, column=col_i).border = thin_border
                ws.cell(row=r_num, column=col_i).alignment = center_align

            p_idx = 0
            while p_idx < len(period_mapping):
                p_num, col_idx = period_mapping[p_idx]

                if (r_num, col_idx) in merged_cell_coords:
                    p_idx += 1
                    continue

                cell = ws.cell(row=r_num, column=col_idx)

                matching = [
                    s for s in slots
                    if (slots_pre_filtered or s.get("section") == sec_name or s.get("section_id") == sec_name)
                    and s.get("day") == day and s.get("period") == p_num
                ]

                if matching:
                    m = matching[0]
                    subj = m.get("subject") or m.get("subjectCode") or m.get("subject_code") or ""
                    room = m.get("room") or m.get("roomCode") or m.get("room_id") or ""
                    fac_names_arr = m.get("facultyNames") or []
                    fac = m.get("faculty") or m.get("facultyName") or m.get("faculty_name") or (fac_names_arr[0] if fac_names_arr else "")
                    co_facs = m.get("co_faculty") or m.get("coFaculty") or (fac_names_arr[1:] if len(fac_names_arr) > 1 else [])
                    if isinstance(co_facs, list) and co_facs:
                        co_str = ", ".join([c for c in co_facs if c])
                        fac = f"{fac}, {co_str}" if fac else co_str

                    # Check for lab span or adjacent matching slot (never cross Morning Break after P2 or Lunch after P5)
                    is_lab_session = (
                        "(P)" in subj
                        or "(T&P)" in subj
                        or "LAB" in subj.upper()
                        or m.get("entry_type") == "P"
                        or m.get("subject_type") == "P"
                        or m.get("entry_type") == "IDP"
                        or m.get("subject_type") == "IDP"
                    )
                    explicit_span = int(m.get("span_periods") or m.get("spanPeriods") or 1)
                    span = 1
                    if explicit_span > 1 and p_num not in guard_after_periods:
                        # A per-period row can carry the size of its parent
                        # session. Never merge over a different occupied cell.
                        following = [s for s in slots if
                            (slots_pre_filtered or s.get("section") == sec_name or s.get("section_id") == sec_name)
                            and s.get("day") == day and s.get("period") == p_num + 1]
                        def same_assignment(other):
                            other_subject = other.get("subject") or other.get("subjectCode") or other.get("subject_code") or ""
                            other_room = other.get("room") or other.get("roomCode") or other.get("room_id") or ""
                            other_span = int(other.get("span_periods") or other.get("spanPeriods") or 1)
                            source_id = m.get("section_subject_id")
                            other_source_id = other.get("section_subject_id")
                            if source_id is not None and other_source_id != source_id:
                                return False
                            return (other_span > 1 and str(other_subject).strip() == str(subj).strip()
                                    and str(other_room).strip() == str(room or "").strip())
                        if (following and len(following) == 1 and same_assignment(following[0])) or (
                            not following and m.get("representation") == "CANONICAL_SESSION"
                        ):
                            span = min(explicit_span, 2)
                    elif is_lab_session and p_num not in guard_after_periods:
                        for test_offset in (1, 2):
                            if p_idx + test_offset < len(period_mapping):
                                chk_p, _ = period_mapping[p_idx + test_offset]
                                prev_p, _ = period_mapping[p_idx + test_offset - 1]
                                if prev_p in guard_after_periods:
                                    break
                                chk_matching = [s for s in slots if (slots_pre_filtered or s.get("section") == sec_name or s.get("section_id") == sec_name) and s.get("day") == day and s.get("period") == chk_p]
                                if chk_matching:
                                    chk_m = chk_matching[0]
                                    chk_subj = chk_m.get("subject") or chk_m.get("subjectCode") or chk_m.get("subject_code") or ""
                                    chk_room = chk_m.get("room") or chk_m.get("roomCode") or chk_m.get("room_id") or ""
                                    room_match = (str(room or "").strip() == str(chk_room or "").strip())
                                    if subj and chk_subj == subj and room_match:
                                        span = test_offset + 1
                                    else:
                                        break
                                else:
                                    break

                    if span > 1 and (p_idx + span - 1) < len(period_mapping):
                        _, end_col_idx = period_mapping[p_idx + span - 1]
                        # Merge cells across lab span
                        try:
                            ws.merge_cells(start_row=r_num, start_column=col_idx, end_row=r_num, end_column=end_col_idx)
                        except Exception:
                            pass

                        for step in range(span):
                            merged_cell_coords.add((r_num, period_mapping[p_idx + step][1]))

                    subj_upper = subj.upper().strip()
                    is_virtual_room = str(room).strip().upper() in ("VIRTUAL_LIBRARY", "VIRTUAL_ROOM", "VIRTUAL", "NONE", "--", "")
                    
                    if "LIBRARY" in subj_upper or subj_upper == "LIB":
                        cell.value = "LIBRARY"
                    elif subj_upper in ("SL", "SL/EL", "SL_EL", "SELF LEARNING", "LEARNING"):
                        cell.value = "SL(SELF LEARNING)"
                    elif "MINORS" in subj_upper or "HONORS" in subj_upper:
                        cell.value = "MINORS/HONORS"
                    elif subj_upper == "OE" or "OPEN ELECTIVE" in subj_upper:
                        cell.value = "OE"
                    elif is_virtual_room:
                        cell.value = subj
                    else:
                        cell.value = f"{subj}\n{room}" if room else subj
                    cell.font = subj_font

                    # Explicitly format Tutorial classes with (T) suffix
                    if (
                        m.get("entry_type") == "T"
                        and "(T)" not in subj
                        and "(P)" not in subj
                        and "(T&P)" not in subj
                        and not any(k in subj_upper for k in ["LIBRARY", "SL", "MINORS", "HONORS", "COUNSELL", "MENTOR"])
                    ):
                        subj = f"{subj}(T)"
                        if is_virtual_room:
                            cell.value = subj
                        else:
                            cell.value = f"{subj}\n{room}" if room else subj

                    if subj:
                        clean_code = subj.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").strip()
                        SKIP = {"BREAK", "LUNCH", "LIBRARY", "SL/EL", "IDP", "MINORS_HONORS", "CRT"}
                        if clean_code and clean_code not in SKIP:
                            full_subj_name = get_subject_full_name(clean_code)
                            if "(P)" in subj or "(T&P)" in subj or "Lab" in subj or "(T)" in subj or m.get("entry_type") == "P" or m.get("subject_type") == "P":
                                type_suffix = "(T&P)" if "(T&P)" in subj else ("(T)" if "(T)" in subj else "(P)")
                                key = f"{full_subj_name}{type_suffix}"
                                if key not in faculty_lab_map or (not faculty_lab_map[key] and fac):
                                    faculty_lab_map[key] = fac
                            else:
                                key = f"{full_subj_name}(L)"
                                if key not in faculty_lecture_map or (not faculty_lecture_map[key] and fac):
                                    faculty_lecture_map[key] = fac

                    if span > 1:
                        p_idx += span
                        continue
                else:
                    cell.value = ""

                p_idx += 1


        # 2-Column Faculty Allocation Legend Table
        start_leg_row = grid_end_row + 2
        lec_items = list(faculty_lecture_map.items())
        lab_items = list(faculty_lab_map.items())
        max_leg_rows = max(len(lec_items), len(lab_items))
        last_leg_row = start_leg_row
        mid_col = max(2, total_cols // 2)

        if max_leg_rows > 0:
            for offset in range(max_leg_rows):
                s_idx = start_leg_row + offset
                last_leg_row = s_idx

                # Left Column: Lecture Faculty
                ws.merge_cells(start_row=s_idx, start_column=1, end_row=s_idx, end_column=mid_col)
                if offset < len(lec_items):
                    subj_title, fac_name = lec_items[offset]
                    fac_display = fac_name if fac_name else "Department Instructor"
                    lec_text = f"{subj_title}: {fac_display}"
                else:
                    lec_text = ""
                ws.cell(row=s_idx, column=1, value=lec_text).font = cell_font
                for c in range(1, mid_col + 1):
                    ws.cell(row=s_idx, column=c).border = thin_border

                # Right Column: Practical/Tutorial Instructors
                if mid_col + 1 <= total_cols:
                    if total_cols > mid_col + 1:
                        ws.merge_cells(start_row=s_idx, start_column=mid_col + 1, end_row=s_idx, end_column=total_cols)
                    if offset < len(lab_items):
                        subj_title, fac_name = lab_items[offset]
                        fac_display = fac_name if fac_name else "Lab Instructor Team"
                        lab_text = f"{subj_title}: {fac_display}"
                    else:
                        lab_text = ""
                    ws.cell(row=s_idx, column=mid_col + 1, value=lab_text).font = cell_font
                    for c in range(mid_col + 1, total_cols + 1):
                        ws.cell(row=s_idx, column=c).border = thin_border
        else:
            last_leg_row = start_leg_row
            ws.cell(row=last_leg_row, column=1, value="All section slots assigned to department instructors.").font = cell_font

        ws.column_dimensions['A'].width = 12
        for c_idx in range(2, total_cols + 1):
            ws.column_dimensions[get_column_letter(c_idx)].width = 15

        return last_leg_row + 4

    @staticmethod
    def _sanitize_sheet_title(title: str, existing_names: Optional[List[str]] = None) -> str:
        """Sanitize sheet title by removing illegal Excel characters and enforcing length/uniqueness."""
        clean = re.sub(r'[:\\/?*\[\]]', '-', title or "Sheet").strip()
        clean = clean[:31] if clean else "Sheet"
        if existing_names is not None:
            base = clean[:28]
            cand = clean
            cnt = 1
            while cand in existing_names:
                cand = f"{base}_{cnt}"
                cnt += 1
            return cand
        return clean

    @staticmethod
    def _names_as_strings(value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if item is not None and str(item).strip()]
        text = str(value).strip()
        if not text:
            return []
        return [item.strip() for item in text.split(",") if item.strip()]

    @classmethod
    def _write_roundtrip_metadata(cls, wb: Any, slots: List[Dict[str, Any]]) -> None:
        """Add canonical slot/session rows so import ignores duplicated display views."""
        import json

        ws = wb.create_sheet(title=ROUNDTRIP_METADATA_SHEET)
        ws.sheet_state = "veryHidden"
        ws.cell(1, 1, ROUNDTRIP_METADATA_MARKER)
        ws.cell(1, 2, ROUNDTRIP_METADATA_VERSION)
        for col, header in enumerate(ROUNDTRIP_METADATA_HEADERS, start=1):
            ws.cell(3, col, header)

        # Track explicit occupied coordinates so per-period rows exported from
        # the DB (each carrying the parent session's span_periods) never emit
        # overlapping spans that re-expand into span^2 phantom rows on import.
        occupied_coords = {
            (
                str(s.get("shift_code") or s.get("shift_id") or "").strip().upper(),
                str(s.get("section") or s.get("section_id") or "").strip(),
                str(s.get("day") or "").strip().upper()[:3],
                int(s.get("period") or 0),
                str(s.get("canonical_subject_code") or s.get("subject_code") or s.get("subjectCode") or s.get("subject") or "").strip(),
                str(s.get("room") or s.get("roomCode") or s.get("room_id") or "").strip(),
            )
            for s in slots
            if s.get("period") is not None
        }

        for row_idx, source in enumerate(slots, start=4):
            section = source.get("section") or source.get("section_id") or ""
            subject = source.get("subject") or source.get("subjectCode") or source.get("subject_code") or ""
            subject_code = source.get("subject_code") or source.get("subjectCode") or subject
            room = source.get("room") or source.get("roomCode") or source.get("room_id") or ""
            faculty = source.get("facultyNames") or source.get("faculty_names")
            if not faculty:
                faculty = cls._names_as_strings(source.get("faculty") or source.get("facultyName") or source.get("faculty_name"))
            else:
                faculty = cls._names_as_strings(faculty)
            co_faculty = source.get("co_faculty") or source.get("coFaculty") or source.get("co_faculty_names")
            faculty.extend(name for name in cls._names_as_strings(co_faculty) if name not in faculty)
            span_value = source.get("spanPeriods") or source.get("continuous_slots") or 1
            try:
                span = int(span_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid session span for export row {row_idx - 3}") from exc
            if span < 1 or span > 12:
                raise ValueError(f"Session span must be between 1 and 12 for export row {row_idx - 3}")
            shift_norm = str(source.get("shift_code") or source.get("shift_id") or "").strip().upper()
            day_norm = str(source.get("day") or "").strip().upper()[:3]
            period_int = int(source.get("period") or 0)
            canonical_subject_code = str(
                source.get("canonical_subject_code")
                or source.get("subject_code")
                or source.get("subjectCode")
                or subject_code
            ).strip()
            # If the caller supplied explicit per-period rows for the same session,
            # persist span=1 per row so roundtrip import reconstructs exact 1:1 entries.
            if span > 1 and period_int > 0:
                has_explicit_sibling = any(
                    (
                        shift_norm,
                        str(section).strip(),
                        day_norm,
                        period_int + off,
                        canonical_subject_code,
                        str(room).strip(),
                    )
                    in occupied_coords
                    for off in (-1, 1)
                )
                if has_explicit_sibling:
                    span = 1
            raw_fids = source.get("faculty_ids") or []
            faculty_ids = [int(fid) for fid in raw_fids if fid is not None] if isinstance(raw_fids, (list, tuple)) else []
            start_time = str(source.get("start_time") or "").strip()
            end_time = str(source.get("end_time") or "").strip()
            values = (
                str(section).strip(), str(subject_code).strip(), str(subject).strip(),
                str(source.get("subject_type") or source.get("entry_type") or "L").strip(),
                str(room).strip(), json.dumps(faculty, ensure_ascii=False),
                str(source.get("day") or "").strip().upper()[:3],
                source.get("period"), span,
                str(source.get("entry_type") or "").strip(),
                str(source.get("teaching_session_id") or source.get("session_id") or "").strip(),
                str(source.get("shift_code") or source.get("shift_id") or "").strip().upper(),
                canonical_subject_code,
                json.dumps(faculty_ids),
                start_time,
                end_time,
            )
            for col, value in enumerate(values, start=1):
                ws.cell(row_idx, col, value)

    def export_timetable(
        self,
        timetable_data: Optional[Dict[str, Any]] = None,
        *,
        include_legacy_vfstr_cohort_master_tabs: bool = False,
    ) -> bytes:
        timetable_data = timetable_data or {}
        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)  # Remove default sheet

        sections = timetable_data.get("sections") or []
        slots = timetable_data.get("slots") or []

        # If sections empty, default to section names from slots
        if not sections and slots:
            unique_sections: Dict[str, Dict[str, Any]] = {}
            for slot in slots:
                section_name = str(slot.get("section") or "").strip()
                if not section_name:
                    continue
                section_id = slot.get("section_id")
                key = f"id:{section_id}" if section_id is not None else f"name:{section_name}"
                section_record = unique_sections.setdefault(key, {"name": section_name})
                if section_id is not None:
                    section_record["id"] = section_id
                if slot.get("shift_code"):
                    section_record["shift_code"] = slot["shift_code"]
            sections = list(unique_sections.values())

        def slots_for_section(section: Dict[str, Any]) -> List[Dict[str, Any]]:
            section_id = section.get("id")
            if section_id is not None:
                return [slot for slot in slots if str(slot.get("section_id")) == str(section_id)]
            section_name = str(section.get("name") or "")
            return [slot for slot in slots if str(slot.get("section") or "") == section_name]

        section_name_counts: Dict[str, int] = {}
        for section in sections:
            section_name = str(section.get("name") or section.get("id") or "Section")
            section_name_counts[section_name] = section_name_counts.get(section_name, 0) + 1

        def display_section_name(section: Dict[str, Any]) -> str:
            section_name = str(section.get("name") or section.get("id") or "Section")
            if section_name_counts[section_name] > 1 and section.get("id") is not None:
                return f"{section_name} (ID {section['id']})"
            return section_name

        lay = self._resolve_grid_layout(timetable_data)
        shift_layouts = self._resolve_shift_grid_layouts(timetable_data)

        # 1. Master Department Sheet (All Sections Stacked Vertically with Spacers)
        ws_master = wb.create_sheet(title="Master Department View")
        curr_row = 2
        for sec in sections:
            sec_name = display_section_name(sec)
            sec_layout = self._layout_for_section(sec, timetable_data, lay, shift_layouts)
            curr_row = self._write_section_block(ws_master, curr_row, sec_name, slots_for_section(sec), layout=sec_layout, slots_pre_filtered=True)

        # Optional legacy output adapter. Generic tenant exports omit these
        # institution-specific sheets unless an explicit caller opts in.
        cohort_master_tabs = [
            ("2nd Year AIML Master", ["II AIML-A", "II AIML-B", "II AIML-C", "II AIML-D", "II AIML-E", "II AIML-F", "II AIML-G", "II AIML-H", "II AIML-I", "II AIML-J", "II AIML-K", "II AIML-L"]),
            ("3rd Year AIML Master", ["III AIML-A", "III AIML-B", "III AIML-C", "III AIML-D", "III AIML-E", "III AIML-F", "III AIML-G"]),
            ("4th Year AIML Master", ["IV AIML-A", "IV AIML-B", "IV AIML-C", "IV AIML-D", "IV AIML-E"]),
            ("CS & DS Master", ["II CS-A", "II CS-B", "III CS", "IV CS", "II DS-A", "II DS-B", "III DS-A", "III DS-B", "IV DS"]),
            ("CSBS & IOT Master", ["II CSBS", "III CSBS", "IV - CSBS", "II IOT", "III IOT"]),
        ]
        if include_legacy_vfstr_cohort_master_tabs:
            for tab_title, cohort_sec_list in cohort_master_tabs:
                ws_c = wb.create_sheet(title=self._sanitize_sheet_title(tab_title, wb.sheetnames))
                c_row = 2
                for sec_name in cohort_sec_list:
                    c_row = self._write_section_block(ws_c, c_row, sec_name, slots, layout=lay)

        # 3. Individual Section Worksheets
        for sec in sections:
            sec_name = display_section_name(sec)
            sheet_title = self._sanitize_sheet_title(sec_name, wb.sheetnames)
            ws = wb.create_sheet(title=sheet_title)
            sec_layout = self._layout_for_section(sec, timetable_data, lay, shift_layouts)
            self._write_section_block(ws, 2, sec_name, slots_for_section(sec), layout=sec_layout, slots_pre_filtered=True)

        self._write_roundtrip_metadata(wb, slots)

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()


    def export_cohort_excel(
        self,
        cohort_key: str,
        timetable_data: Optional[Dict[str, Any]] = None,
        *,
        target_sections: Optional[List[Any]] = None,
        cohort_label: Optional[str] = None,
        include_legacy_vfstr_presets: Optional[bool] = None,
    ) -> bytes:
        """Export explicit section identities; legacy VFSTR presets require explicit opt-in."""
        timetable_data = timetable_data or {}
        section_records: List[Dict[str, Any]]
        if target_sections is None:
            allow_legacy = (
                bool(include_legacy_vfstr_presets)
                if include_legacy_vfstr_presets is not None
                else (os.getenv("ENABLE_LEGACY_VFSTR_COHORT_PRESETS", "false").strip().lower() == "true")
            )
            cohort_info = (LEGACY_VFSTR_COHORT_GROUPS if allow_legacy else COHORT_GROUPS).get(cohort_key)
            if cohort_info is None:
                raise ValueError(f"Unknown cohort export key: {cohort_key}")
            section_records = [{"id": None, "name": name} for name in cohort_info["sections"]]
            cohort_label = cohort_label or cohort_info["label"]
        else:
            section_records = []
            for section in target_sections:
                if isinstance(section, dict):
                    section_id = section.get("id")
                    name = str(section.get("name") or "").strip()
                    if not name:
                        raise ValueError("Cohort export section names must not be empty")
                    section_records.append({"id": int(section_id) if section_id is not None else None, "name": name})
                else:
                    name = str(section or "").strip()
                    if name:
                        section_records.append({"id": None, "name": name})
        if not section_records:
            raise ValueError("Cohort export requires at least one configured section")
        cohort_label = cohort_label or cohort_key

        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)  # Remove default sheet

        slots = timetable_data.get("slots") or []
        layout = self._resolve_grid_layout(timetable_data)

        def section_slots(section: Dict[str, Any]) -> List[Dict[str, Any]]:
            section_id = section.get("id")
            if section_id is not None:
                return [slot for slot in slots if str(slot.get("section_id")) == str(section_id)]
            return [slot for slot in slots if str(slot.get("section") or "") == section["name"]]

        name_counts: Dict[str, int] = {}
        for section in section_records:
            name_counts[section["name"]] = name_counts.get(section["name"], 0) + 1

        def display_name(section: Dict[str, Any]) -> str:
            if name_counts[section["name"]] > 1 and section.get("id") is not None:
                return f"{section['name']} (ID {section['id']})"
            return section["name"]

        # TAB 1: COHORT STACKED MASTER VIEW (Sections Stacked Vertically with 3 Spacers)
        ws_cohort = wb.create_sheet(title="Cohort Stacked Master View")
        ws_cohort.merge_cells(start_row=1, start_column=1, end_row=1, end_column=int(layout["total_cols"]))
        ws_cohort.cell(row=1, column=1, value=cohort_label).font = Font(name="Calibri", size=11, bold=True)
        curr_row = 3
        for section in section_records:
            curr_row = self._write_section_block(ws_cohort, curr_row, display_name(section), section_slots(section), layout=layout, slots_pre_filtered=True)

        # TABS 2+: Individual Section Worksheets
        exported_slots: List[Dict[str, Any]] = []
        for section in section_records:
            sec_name = display_name(section)
            ws = wb.create_sheet(title=self._sanitize_sheet_title(sec_name, wb.sheetnames))
            sec_slots = section_slots(section)
            exported_slots.extend(sec_slots)
            self._write_section_block(ws, 2, sec_name, sec_slots, layout=layout, slots_pre_filtered=True)

        self._write_roundtrip_metadata(wb, exported_slots)

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    def export_minors_honors_excel(self, timetable_data: Optional[Dict[str, Any]] = None) -> bytes:
        """Generate Minors/Honors Master Allocation Sheet from provided version data."""
        wb = openpyxl.Workbook()
        ws = wb.active
        if ws is None:
            ws = wb.create_sheet("MINORS_HONORS")
        else:
            ws.title = "MINORS_HONORS"

        yellow_banner_fill = PatternFill(start_color="FACC15", end_color="FACC15", fill_type="solid")
        header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        title_font = Font(name="Calibri", size=11, bold=True, color="000000")
        red_header_font = Font(name="Calibri", size=10, bold=True, color="DC2626")
        cell_font = Font(name="Calibri", size=9, bold=False)
        thin_border = Border(
            left=Side(style='thin', color='CBD5E1'),
            right=Side(style='thin', color='CBD5E1'),
            top=Side(style='thin', color='CBD5E1'),
            bottom=Side(style='thin', color='CBD5E1')
        )
        center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

        branches_data = list((timetable_data or {}).get("minors_honors_rows") or [])
        curr_row = 1
        headers = ["Year", "Semester", "Department Elective/Minor/Honor", "Course Code", "Course Name", "Section", "Room No", "Lecture", "Tutorial", "Practical", "L-T-P-C"]

        if not branches_data:
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=11)
            empty_cell = ws.cell(row=1, column=1, value="No Minors/Honors allocations recorded for this timetable version.")
            empty_cell.font = title_font
            empty_cell.alignment = center_align
            for col_idx, text in enumerate(headers, start=1):
                c = ws.cell(row=2, column=col_idx, value=text)
                c.font = red_header_font
                c.fill = header_fill
                c.alignment = center_align
                c.border = thin_border

        for b_name, rows_list in branches_data:
            # Yellow Branch Header
            ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=11)
            b_cell = ws.cell(row=curr_row, column=1, value=b_name)
            b_cell.font = title_font
            b_cell.fill = yellow_banner_fill
            b_cell.alignment = center_align
            curr_row += 1

            # Subheaders
            for col_idx, text in enumerate(headers, start=1):
                c = ws.cell(row=curr_row, column=col_idx, value=text)
                c.font = red_header_font
                c.fill = header_fill
                c.alignment = center_align
                c.border = thin_border
            curr_row += 1

            # Rows
            for r_tuple in rows_list:
                for col_idx, val in enumerate(r_tuple, start=1):
                    c = ws.cell(row=curr_row, column=col_idx, value=val)
                    c.font = cell_font
                    c.alignment = center_align
                    c.border = thin_border
                curr_row += 1
            curr_row += 1  # Spacer row

        ws.column_dimensions['A'].width = 8
        ws.column_dimensions['B'].width = 10
        ws.column_dimensions['C'].width = 22
        ws.column_dimensions['D'].width = 14
        ws.column_dimensions['E'].width = 35
        ws.column_dimensions['F'].width = 10
        ws.column_dimensions['G'].width = 12
        ws.column_dimensions['H'].width = 18
        ws.column_dimensions['I'].width = 12
        ws.column_dimensions['J'].width = 18
        ws.column_dimensions['K'].width = 12

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()
