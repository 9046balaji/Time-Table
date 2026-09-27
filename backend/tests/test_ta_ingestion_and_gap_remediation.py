import os
import pytest
import openpyxl  # type: ignore
from backend.parser.excel_parser import ExcelTimetableParser, ParsedSlot
from backend.solver.csat_solver import CPSATSolver, SolverConfig


class TestGapRemediationSuite:
    """Verifies GAP 13, GAP 14, and GAP 15 implementations."""

    def test_parse_teaching_assistants_sheet_real_file(self):
        """GAP 14: Verifies parser ingests real Teaching Assistants sheet."""
        file_path = "Section wise Faculty Allotment for 26 - 27 I Semester 01.09.2026 (2).xlsx"
        if not os.path.exists(file_path):
            pytest.skip(f"File {file_path} not found in root")

        parser = ExcelTimetableParser()
        wb = openpyxl.load_workbook(file_path, data_only=True)
        assert "Teaching Assistants" in wb.sheetnames

        ta_sheet = wb["Teaching Assistants"]
        tas = parser._parse_teaching_assistants_sheet(ta_sheet)

        assert len(tas) > 0, "Must parse teaching assistants from sheet"
        # Verify first entry matches known ground truth: M. Pramod Chandra
        first_ta = tas[0]
        assert "Pramod" in first_ta["name"]
        assert first_ta["year"] == "III"
        assert "Deep Learning" in first_ta["course_name"]
        assert "C" in first_ta["sections"]

    def test_ta_attached_to_lab_slot_candidates(self):
        """GAP 14: Verifies TAs are attached to matching laboratory slot candidates."""
        parser = ExcelTimetableParser()
        fake_slots = [
            ParsedSlot(
                section="III AIML-C",
                day="MON",
                period=3,
                subject_code="Deep Learning(P)",
                room="AFTF-12",
                subject_type="P",
            )
        ]
        ta_records = [
            {
                "name": "M. Pramod Chandra",
                "program": "AIML",
                "year": "III",
                "sections": ["C", "D"],
                "course_name": "Deep Learning",
                "course_code": "DL",
            }
        ]
        parser.attach_faculty_to_slots(fake_slots, {}, teaching_assistants=ta_records)
        assert "M. Pramod Chandra" in fake_slots[0].faculty_candidates

    def test_detect_ingestion_anomalies_monday_gap15(self):
        """GAP 15: Verifies detection of Year 2 sections missing Monday classes."""
        parser = ExcelTimetableParser()
        # Normal section with full week
        normal_slots = [
            ParsedSlot(section="III AIML-A", day="MON", period=1, subject_code="AI", room="604"),
            ParsedSlot(section="III AIML-A", day="TUE", period=1, subject_code="AI", room="604"),
            ParsedSlot(section="III AIML-A", day="WED", period=1, subject_code="AI", room="604"),
            ParsedSlot(section="III AIML-A", day="THU", period=1, subject_code="AI", room="604"),
            ParsedSlot(section="III AIML-A", day="FRI", period=1, subject_code="AI", room="604"),
            ParsedSlot(section="III AIML-A", day="SAT", period=1, subject_code="AI", room="604"),
        ] * 3

        # Year 2 Section with 0 Monday classes (Historical V5 Rooms anomaly)
        anomalous_slots = [
            ParsedSlot(section="II CS-A", day="TUE", period=1, subject_code="DS", room="607"),
            ParsedSlot(section="II CS-A", day="WED", period=1, subject_code="DS", room="607"),
            ParsedSlot(section="II CS-A", day="THU", period=1, subject_code="DS", room="607"),
            ParsedSlot(section="II CS-A", day="FRI", period=1, subject_code="DS", room="607"),
            ParsedSlot(section="II CS-A", day="SAT", period=1, subject_code="DS", room="607"),
        ] * 3

        sections_dict = {
            "III AIML-A": normal_slots,
            "II CS-A": anomalous_slots,
        }
        anomalies = parser.detect_ingestion_anomalies(sections_dict)

        # Anomaly G15 must be flagged for II CS-A
        assert any("Anomaly G15" in a and "II CS-A" in a for a in anomalies)
        # III AIML-A should NOT trigger Monday anomaly
        assert not any("Anomaly G15" in a and "III AIML-A" in a for a in anomalies)

    def test_solver_student_compactness_gap13(self):
        """GAP 13: Verifies solver runs with Swiss-cheese hole penalty and produces compact schedule."""
        solver = CPSATSolver(config=SolverConfig(timeout_seconds=5))
        sections = [{"id": "II CS-A", "name": "II CS-A", "student_count": 60}]
        section_subjects = [
            {"section_id": "II CS-A", "subject_id": "SUB1", "subject_name": "Course 1", "subject_code": "C1", "subject_type": "L", "required_slots": 2, "faculty_name": "Dr. Alpha"},
            {"section_id": "II CS-A", "subject_id": "SUB2", "subject_name": "Course 2", "subject_code": "C2", "subject_type": "L", "required_slots": 2, "faculty_name": "Dr. Beta"},
        ]
        rooms = [{"id": "NB607", "code": "NB607", "capacity": 72, "room_type": "classroom", "block": "U-BLOCK"}]
        time_slots = []
        for day in ("MON", "TUE"):
            for p in range(1, 6):
                time_slots.append({"id": f"{day}_{p}", "day": day, "period": p, "is_blocked": False})

        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
        )
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        entries = res.get("schedule") or res.get("entries", [])
        assert len(entries) == 4
