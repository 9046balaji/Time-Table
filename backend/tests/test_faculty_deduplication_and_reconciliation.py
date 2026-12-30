import pytest
import re
import os
import asyncpg
from audit_test_support import faculty_clone_url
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

    @pytest.mark.no_db
    @pytest.mark.asyncio
    async def test_database_has_zero_multiline_or_duplicate_faculty(self):
        """Audit each tenant in an explicitly selected restricted PostgreSQL clone."""
        raw = os.getenv("FACULTY_AUDIT_DATABASE_URL") or os.getenv("PHASE1A_CLONE_DATABASE_URL")
        if not raw:
            pytest.skip("Set FACULTY_AUDIT_DATABASE_URL to a restricted disposable clone")
        connection = await asyncpg.connect(faculty_clone_url(raw))
        try:
            identity = await connection.fetchrow("SELECT current_database(), current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
            assert tuple(identity) == ("phase1_staging_clone", "timetable_app", False, False)
            tenants = await connection.fetch("SELECT id FROM institutions ORDER BY id")
            assert tenants, "Faculty audit needs at least one institution"
            for tenant in tenants:
                async with connection.transaction():
                    await connection.fetchval("SELECT set_config('app.current_institution_id', $1, true)", str(tenant["id"]))
                    multiline = await connection.fetchval("SELECT count(*) FROM faculty WHERE position(chr(10) in name)>0 OR position(chr(13) in name)>0")
                    duplicates = await connection.fetchval("SELECT count(*) FROM (SELECT lower(trim(name)) FROM faculty GROUP BY institution_id, lower(trim(name)) HAVING count(*)>1) d")
                    assert multiline == 0, f"Tenant {tenant['id']} has {multiline} multiline faculty rows"
                    assert duplicates == 0, f"Tenant {tenant['id']} has {duplicates} duplicate faculty names"
        finally:
            await connection.close()

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
