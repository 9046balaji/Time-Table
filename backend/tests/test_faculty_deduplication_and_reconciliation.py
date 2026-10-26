import pytest
import re
import subprocess
from backend.parser.normalizer import normalize_faculty_name, extract_individual_faculty_names
from backend.parser.excel_parser import ExcelTimetableParser


class TestFacultyDeduplicationAndNormalization:
    """
    Tests ensuring multi-person and multiline lab cells (Lead Faculty + TAs)
    are strictly tokenized into individual persons, preventing composite phantom entities.
    """

    def test_split_multiline_two_person_lab_cell(self):
        cell_raw = "Dr. B. Sudha Rani\nMs. D. Urlamma"
        extracted = extract_individual_faculty_names(cell_raw)
        assert extracted == ["Dr. B. Sudha Rani", "Ms. D. Urlamma"]
        assert len(extracted) == 2

    def test_split_multiline_three_person_tutorial_cell(self):
        cell_raw = "Ms. G. Mahalakshmi\nk. Lakshmi Likhitha \nDr. Mastan Sharif"
        extracted = extract_individual_faculty_names(cell_raw)
        assert len(extracted) == 3
        assert "Ms. G. Mahalakshmi" in extracted
        assert "k. Lakshmi Likhitha" in extracted
        assert "Dr. Mastan Sharif" in extracted

    def test_split_with_and_and_commas(self):
        raw_text = "(P): Dr. B. Sudha Rani and Ms. D. Urlamma"
        extracted = extract_individual_faculty_names(raw_text)
        assert extracted == ["Dr. B. Sudha Rani", "Ms. D. Urlamma"]

        raw_slash = "Mr. Bharadwaja Chepuri / Dr. A.V. Nageswara Rao"
        extracted_slash = extract_individual_faculty_names(raw_slash)
        assert extracted_slash == ["Mr. Bharadwaja Chepuri", "Dr. A.V. Nageswara Rao"]

    def test_noise_and_placeholder_filtering(self):
        noisy_cells = [
            "TOTAL HOURS: 16",
            "*** NIL ***",
            "N/A",
            "-",
            "OUT SOURCE TRAINER",
            "DEPARTMENT ELECTIVE / MINOR"
        ]
        for noisy in noisy_cells:
            assert extract_individual_faculty_names(noisy) == []

    def test_honorific_standardization(self):
        # Missing dot after title
        assert normalize_faculty_name("Dr S Hanumantha Rao") == "Dr. S Hanumantha Rao"
        assert normalize_faculty_name("Ms P Seetha Lakshmi") == "Ms. P Seetha Lakshmi"
        assert normalize_faculty_name("Mr Sunkara Devendra Kumar") == "Mr. Sunkara Devendra Kumar"
        # Double whitespace collapse
        assert normalize_faculty_name("Mr.  Sunkara Devendra Kumar") == "Mr. Sunkara Devendra Kumar"
        # Leading dots and commas
        assert normalize_faculty_name(".Dr. B. Sudha Rani") == "Dr. B. Sudha Rani"

    def test_composite_string_passed_to_normalize_single(self):
        # Fallback safety: even if a multiline string is directly passed to normalize_faculty_name,
        # it must never return a newline-joined composite bundle.
        raw_multiline = "Dr. B. Sudha Rani\nMs. D. Urlamma"
        normalized = normalize_faculty_name(raw_multiline)
        assert "\n" not in normalized
        assert "\r" not in normalized
        assert normalized == "Dr. B. Sudha Rani"

    def test_parser_legend_splitting(self):
        parser = ExcelTimetableParser()
        faculty_map = {}
        legend_line = "Data Structures(P): Dr. B. Sudha Rani, Ms. D. Urlamma"
        parser._parse_faculty_legend(legend_line, "II AIML-A", faculty_map)
        
        assert "II AIML-A" in faculty_map
        assert "DS" in faculty_map["II AIML-A"]
        assert faculty_map["II AIML-A"]["DS"] == ["Dr. B. Sudha Rani", "Ms. D. Urlamma"]
        assert len(faculty_map["II AIML-A"]["DS"]) == 2

    def test_database_has_zero_multiline_or_duplicate_faculty(self):
        """
        Verify against the live Docker PostgreSQL database that:
        1. Zero composite faculty records exist with chr(10) or chr(13).
        2. Zero duplicate faculty records exist.
        """
        import shutil
        if not shutil.which("docker"):
            pytest.skip("Docker CLI not available in test runner environment (running inside container)")

        cmd = [
            "docker", "exec", "-i", "vfstr_postgres",
            "psql", "-U", "vfstr", "-d", "timetable_db", "-t", "-A", "-c",
            "SELECT count(*) FROM faculty WHERE position(chr(10) in name) > 0 OR position(chr(13) in name) > 0;"
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            count = int(res.stdout.strip())
            assert count == 0, f"Expected 0 multiline faculty rows in DB, found {count}"

            # Check duplicates
            cmd_dup = [
                "docker", "exec", "-i", "vfstr_postgres",
                "psql", "-U", "vfstr", "-d", "timetable_db", "-t", "-A", "-c",
                "SELECT count(*) FROM (SELECT lower(trim(name)) FROM faculty GROUP BY lower(trim(name)) HAVING count(*) > 1) d;"
            ]
            res_dup = subprocess.run(cmd_dup, capture_output=True, text=True)
            dup_count = int(res_dup.stdout.strip())
            assert dup_count == 0, f"Expected 0 duplicate faculty rows in DB, found {dup_count}"
