import io
import os
import re
import openpyxl  # type: ignore
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
from typing import List, Dict, Any, Optional

from .excel_parser import ExcelTimetableParser, resolve_v5_path


COHORT_GROUPS = {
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


class ExcelTimetableExporter:
    # MEDIUM-05 FIX: BREAK/LUNCH labels in Period row are short labels only;
    # the full time range ("09:55 - 10:10") appears only in the Time Subheader row below.
    PERIOD_HEADERS        = ["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"]
    TIME_SLOT_SUBHEADERS  = ["Day/Hour", "8:15-9:05", "9:05-9:55", "09:55-10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40-13:40", "13:40-14:30", "14:30-15:20", "15:20-16:05"]
    DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

    def _write_section_block(self, ws: Any, start_row: int, sec_name: str, slots: List[Dict[str, Any]]) -> int:
        """Render complete weekly section timetable block at start_row and return next start row after 3 blank spacers."""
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

        # Row start_row: Academic year
        ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=11)
        ws.cell(row=start_row, column=1, value="Academic year 2026- 27 (I Semester)").font = Font(name="Calibri", size=11, bold=True)
        ws.cell(row=start_row, column=1).alignment = center_align

        # Row start_row+2: Purple Section Name Banner
        banner_row = start_row + 2
        ws.merge_cells(start_row=banner_row, start_column=1, end_row=banner_row, end_column=11)
        b_cell = ws.cell(row=banner_row, column=1, value=sec_name)
        b_cell.font = banner_font
        b_cell.fill = banner_fill
        b_cell.alignment = center_align

        # Row start_row+3: Period Headers
        p_header_row = start_row + 3
        for col_idx, text in enumerate(self.PERIOD_HEADERS, start=1):
            cell = ws.cell(row=p_header_row, column=col_idx, value=text)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align
            cell.border = thin_border

        # Row start_row+4: Time Subheaders
        t_header_row = start_row + 4
        for col_idx, text in enumerate(self.TIME_SLOT_SUBHEADERS, start=1):
            cell = ws.cell(row=t_header_row, column=col_idx, value=text)
            cell.font = header_font
            cell.border = thin_border
            cell.alignment = center_align

        grid_start_row = start_row + 5
        grid_end_row = start_row + 10

        # Merged BREAK Column (Col D / Col 4)
        ws.merge_cells(start_row=grid_start_row, start_column=4, end_row=grid_end_row, end_column=4)
        break_cell = ws.cell(row=grid_start_row, column=4, value="B\nR\nE\nA\nK")
        break_cell.font = Font(name="Calibri", size=10, bold=True)
        break_cell.alignment = center_align
        for r in range(grid_start_row, grid_end_row + 1):
            ws.cell(row=r, column=4).border = thin_border

        # Merged LUNCH Column (Col H / Col 8)
        ws.merge_cells(start_row=grid_start_row, start_column=8, end_row=grid_end_row, end_column=8)
        lunch_cell = ws.cell(row=grid_start_row, column=8, value="L\nU\nN\nC\nH")
        lunch_cell.font = Font(name="Calibri", size=10, bold=True)
        lunch_cell.alignment = center_align
        for r in range(grid_start_row, grid_end_row + 1):
            ws.cell(row=r, column=8).border = thin_border

        # Full Subject Names Mapping
        SUBJECT_FULL_NAMES = {
            "DS": "Data Structures",
            "DBMS": "Data Base Management Systems",
            "AI": "Artificial Intelligence Search Methods for Problem Solving",
            "OOPS": "Object Oriented Programming",
            "SFCDS": "Statistical Foundation for Computing and Data Science",
            "DMS": "Discrete Mathematical Structures",
            "DEF": "Data Engineering Foundations",
            "DL": "Deep Learning & Neural Networks",
            "WT": "Web Technologies",
            "CV": "Computer Vision & Image Processing",
            "ADS": "Advanced Data Structures & Algorithms",
            "MLOP": "MLOps & AI Model Deployment",
            "IDP": "Interdisciplinary Project",
            "CNS": "Cryptography & Network Security",
            "TM": "Technical Modules",
            "GENAI": "Generative AI & LLMs",
            "IOT": "Internet of Things & Sensor Networks",
            "QALR": "Quantitative Aptitude & Logical Reasoning",
            "KRR": "Knowledge Representation & Reasoning",
            "Ethics-AI": "Ethics in Artificial Intelligence",
            "OE": "Open Elective Course",
            "CRT": "Campus Recruitment Training",
        }

        faculty_lecture_map: Dict[str, str] = {}
        faculty_lab_map: Dict[str, str] = {}

        # Build set of continuation periods (period 2 of 2-period lab block) to leave blank (B-01)
        span_continuations = set()
        for s in slots:
            if (s.get("section") == sec_name or s.get("section_id") == sec_name):
                span = s.get("spanPeriods", 1) or s.get("continuous_slots", 1) or 1
                if span > 1:
                    p = s.get("period", 0)
                    day_s = s.get("day", "")
                    for offset in range(1, span):
                        span_continuations.add((day_s, p + offset))

        period_col_map = {1: 2, 2: 3, 3: 5, 4: 6, 5: 7, 6: 9, 7: 10, 8: 11}

        # Track merged cells to avoid overwriting continuation cells
        merged_cell_coords = set()

        # Rows grid_start_row..grid_end_row: Days MON..SAT
        for d_off, day in enumerate(self.DAYS):
            r_num = grid_start_row + d_off
            ws.cell(row=r_num, column=1, value=day).font = bold_font
            ws.cell(row=r_num, column=1).alignment = center_align
            ws.cell(row=r_num, column=1).border = thin_border

            # First pass: set borders and alignments for all period columns
            for col_i in range(1, 12):
                ws.cell(row=r_num, column=col_i).border = thin_border
                ws.cell(row=r_num, column=col_i).alignment = center_align


            period_mapping = [(1, 2), (2, 3), (3, 5), (4, 6), (5, 7), (6, 9), (7, 10), (8, 11)]

            p_idx = 0
            while p_idx < len(period_mapping):
                p_num, col_idx = period_mapping[p_idx]

                if (r_num, col_idx) in merged_cell_coords:
                    p_idx += 1
                    continue

                cell = ws.cell(row=r_num, column=col_idx)

                matching = [s for s in slots if (s.get("section") == sec_name or s.get("section_id") == sec_name) and s.get("day") == day and s.get("period") == p_num]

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
                    span = 1
                    if is_lab_session and p_num not in (2, 5, 8) and p_idx + 1 < len(period_mapping):
                        next_p_num, _ = period_mapping[p_idx + 1]
                        next_matching = [s for s in slots if (s.get("section") == sec_name or s.get("section_id") == sec_name) and s.get("day") == day and s.get("period") == next_p_num]
                        if next_matching:
                            next_m = next_matching[0]
                            next_subj = next_m.get("subject") or next_m.get("subjectCode") or next_m.get("subject_code") or ""
                            next_room = next_m.get("room") or next_m.get("roomCode") or next_m.get("room_id") or ""
                            if subj and next_subj == subj and room and next_room == room:
                                span = 2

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

                    if subj:
                        clean_code = subj.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").strip()
                        SKIP = {"BREAK", "LUNCH", "LIBRARY", "SL/EL", "IDP", "MINORS_HONORS", "CRT"}
                        if clean_code and clean_code not in SKIP:
                            full_subj_name = SUBJECT_FULL_NAMES.get(clean_code, clean_code)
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


        # 2-Column Faculty Allocation Legend Table (Matching Baseline Excel Format)
        start_leg_row = grid_end_row + 2
        lec_items = list(faculty_lecture_map.items())
        lab_items = list(faculty_lab_map.items())
        max_leg_rows = max(len(lec_items), len(lab_items))
        last_leg_row = start_leg_row

        if max_leg_rows > 0:
            for offset in range(max_leg_rows):
                s_idx = start_leg_row + offset
                last_leg_row = s_idx

                # Left Column (A..E): Lecture Faculty
                ws.merge_cells(start_row=s_idx, start_column=1, end_row=s_idx, end_column=5)
                if offset < len(lec_items):
                    subj_title, fac_name = lec_items[offset]
                    fac_display = fac_name if fac_name else "Department Instructor"
                    lec_text = f"{subj_title}: {fac_display}"
                else:
                    lec_text = ""
                ws.cell(row=s_idx, column=1, value=lec_text).font = cell_font
                for c in range(1, 6):
                    ws.cell(row=s_idx, column=c).border = thin_border

                # Right Column (F..K): Practical/Tutorial Instructors
                ws.merge_cells(start_row=s_idx, start_column=6, end_row=s_idx, end_column=11)
                if offset < len(lab_items):
                    subj_title, fac_name = lab_items[offset]
                    fac_display = fac_name if fac_name else "Lab Instructor Team"
                    lab_text = f"{subj_title}: {fac_display}"
                else:
                    lab_text = ""
                ws.cell(row=s_idx, column=6, value=lab_text).font = cell_font
                for c in range(6, 12):
                    ws.cell(row=s_idx, column=c).border = thin_border
        else:
            last_leg_row = start_leg_row
            ws.cell(row=last_leg_row, column=1, value="All section slots assigned to department instructors.").font = cell_font


        ws.column_dimensions['A'].width = 12
        for c in ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
            ws.column_dimensions[c].width = 15

        # Return next start row after 3 blank spacer rows (Matching Screenshot 2026-07-23 213129.png)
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

    def export_timetable(self, timetable_data: Optional[Dict[str, Any]] = None) -> bytes:
        timetable_data = timetable_data or {}
        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)  # Remove default sheet

        sections = timetable_data.get("sections") or []
        slots = timetable_data.get("slots") or []

        # If sections empty, default to section names from slots
        if not sections and slots:
            unique_sec_names = list(dict.fromkeys([s.get("section") for s in slots if s.get("section")]))
            sections = [{"name": sname} for sname in unique_sec_names]


        # 1. Master Department Sheet (All 44 Sections Stacked Vertically with Spacers)
        ws_master = wb.create_sheet(title="Master Department View")
        curr_row = 2
        for sec in sections:
            sec_name = sec.get("name") or sec.get("id") or "Section"
            curr_row = self._write_section_block(ws_master, curr_row, sec_name, slots)

        # 2. Year & Branch Cohort Master Sheets (Stacked per Cohort / Year)
        cohort_master_tabs = [
            ("2nd Year AIML Master", ["II AIML-A", "II AIML-B", "II AIML-C", "II AIML-D", "II AIML-E", "II AIML-F", "II AIML-G", "II AIML-H", "II AIML-I", "II AIML-J", "II AIML-K", "II AIML-L"]),
            ("3rd Year AIML Master", ["III AIML-A", "III AIML-B", "III AIML-C", "III AIML-D", "III AIML-E", "III AIML-F", "III AIML-G"]),
            ("4th Year AIML Master", ["IV AIML-A", "IV AIML-B", "IV AIML-C", "IV AIML-D", "IV AIML-E"]),
            ("CS & DS Master", ["II CS-A", "II CS-B", "III CS", "IV CS", "II DS-A", "II DS-B", "III DS-A", "III DS-B", "IV DS"]),
            ("CSBS & IOT Master", ["II CSBS", "III CSBS", "IV - CSBS", "II IOT", "III IOT"]),
        ]

        for tab_title, cohort_sec_list in cohort_master_tabs:
            ws_c = wb.create_sheet(title=self._sanitize_sheet_title(tab_title, wb.sheetnames))
            c_row = 2
            for sec_name in cohort_sec_list:
                c_row = self._write_section_block(ws_c, c_row, sec_name, slots)

        # 3. Individual Section Worksheets (44 Tabs)
        for sec in sections:
            sec_name = sec.get("name") or sec.get("id") or "Section"
            sheet_title = self._sanitize_sheet_title(sec_name, wb.sheetnames)
            ws = wb.create_sheet(title=sheet_title)
            self._write_section_block(ws, 2, sec_name, slots)

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()


    def export_cohort_excel(self, cohort_key: str, timetable_data: Optional[Dict[str, Any]] = None) -> bytes:
        """Export cohort-specific Excel workbook with Sections Vertical Stacked on Sheet 1 + individual section tabs."""
        timetable_data = timetable_data or {}
        cohort_info = COHORT_GROUPS.get(cohort_key, COHORT_GROUPS["II_AIML"])
        target_sections = cohort_info["sections"]
        cohort_label = cohort_info["label"]

        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)  # Remove default sheet

        slots = timetable_data.get("slots") or []

        if not slots:
            parser = ExcelTimetableParser()
            try:
                v5_path = resolve_v5_path()
                parsed_res = parser.parse_file(v5_path)
                slots = [
                    {
                        "section": s.section,
                        "day": s.day,
                        "period": s.period,
                        "subject": s.subject_code,
                        "room": s.room or "",
                        "faculty": ", ".join(s.faculty_list) if s.faculty_list else ""
                    }
                    for s in parsed_res.raw_entries
                ]
            except Exception as e:
                print(f"[ExcelExporter Cohort Warning] {e}")

        # TAB 1: COHORT STACKED MASTER VIEW (Sections Stacked Vertically with 3 Spacers)
        ws_cohort = wb.create_sheet(title="Cohort Stacked Master View")
        curr_row = 2
        for sec_name in target_sections:
            curr_row = self._write_section_block(ws_cohort, curr_row, sec_name, slots)

        # TABS 2+: Individual Section Worksheets
        for sec_name in target_sections:
            ws = wb.create_sheet(title=self._sanitize_sheet_title(sec_name, wb.sheetnames))
            self._write_section_block(ws, 2, sec_name, slots)

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    def export_minors_honors_excel(self, timetable_data: Optional[Dict[str, Any]] = None) -> bytes:
        """Generate Minors/Honors Department Master Allocation Sheet matching Screenshot 2026-07-23 214040.png."""
        wb = openpyxl.Workbook()
        ws = wb.active
        if ws is None:
            ws = wb.create_sheet("MINORS_HONORS")
        else:
            ws.title = "MINORS_HONORS"

        yellow_banner_fill = PatternFill(start_color="FACC15", end_color="FACC15", fill_type="solid") # Bright Yellow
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

        branches_data = [
            ("AIML", [
                ("III", "I", "Minor", "22CS301", "Digital Image Processing", "A", "NB518", "", "***", "", "3-0-2-4"),
                ("III", "I", "Honors", "22CS302", "Web and Sequence Data Mining", "A", "NB-218", "", "***", "", "3-0-2-4"),
                ("III", "I", "Honors", "22CS302", "Web and Sequence Data Mining", "B", "NB-614", "", "***", "", "3-0-2-4"),
                ("IV", "I", "Minor", "22CS401", "Deep Learning", "A", "NB418", "", "***", "", "3-0-2-4"),
                ("IV", "I", "Honors", "22CS402", "Cloud Computing for Machine Learning", "A", "NB-501", "***", "", "", "0-4-4-4")
            ]),
            ("CS", [
                ("III", "I", "Honors", "22CS305", "Penetration Testing and Vulnerability Assesment", "A", "514-B", "A. Hruday Raj / Ms. Attuluri Ramya", "***", "A. Hruday Raj / Ms. Attuluri Ramya", "3-0-2-4"),
                ("IV", "I", "Honors", "22CS405", "Cyber Forensics & Incident Response", "A", "514-B", "Ms. Attuluri Ramya", "***", "Ms. Attuluri Ramya", "3-0-2-4")
            ]),
            ("CSBS", [
                ("III", "I", "Honors", "22CB301", "Image Processing and Pattren Recognition", "A", "402", "***", "", "", "3-0-2-3"),
                ("IV", "I", "Honors", "22CB401", "Business Analytics & Decisicon Systems", "A", "502", "***", "", "", "0-4-4-4")
            ]),
            ("DS", [
                ("III", "I", "Honors", "22DS301", "Web and Sequence Data Mining", "A", "514-A", "", "***", "", "3-0-2-4"),
                ("IV", "I", "Honors", "22DS401", "Business Analytics & Decisicon Systems", "A", "501", "", "***", "", "0-4-4-4")
            ]),
            ("IoT", [
                ("III", "I", "Honors", "22IT301", "Machine Learning for IoT Systems", "A", "NB-514", "", "", "", "3-0-2-4")
            ])
        ]

        curr_row = 1
        headers = ["Year", "Semester", "Department Elective/Minor/Honor", "Course Code", "Course Name", "Section", "Room No", "Lecture", "Tutorial", "Practical", "L-T-P-C"]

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
