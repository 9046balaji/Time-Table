import pytest
import re
from parser.normalizer import (
    canonical_faculty_key,
    normalize_faculty_name,
    extract_lead_and_co_faculty,
    extract_individual_faculty_names,
    tokenize_name,
    match_faculty_algorithmically,
    normalize_subject_code,
    normalize_room_code,
    normalize_section_name,
)

class TestNormalizerComprehensive:
    """
    Comprehensive test suite ensuring normalizer.py operates 100% algorithmically
    with zero hardcoding, resolving true duplicates while strictly keeping distinct
    faculty members separate.
    """

    def test_zero_hardcoding_in_normalizer_source(self):
        """Verify that normalizer.py contains no hardcoded faculty alias dictionaries."""
        import os
        target_path = os.path.join(os.path.dirname(__file__), "..", "parser", "normalizer.py")
        if not os.path.exists(target_path):
            target_path = "parser/normalizer.py"
        with open(target_path, "r", encoding="utf-8") as f:
            code = f.read()
        assert "FACULTY_CANONICAL_ALIASES" not in code
        assert "Attuluri Ramya" not in code
        assert "Chennapradaga" not in code
        assert "P Seetha Lakshmi" not in code

    def test_user_cluster_true_duplicates(self):
        """Verify true duplicates resolve to identical canonical identity."""
        true_dups = [
            ("K.JAHNAVI", "K.Jahnavi"),
            ("SK SUMAYA AFFRIN", "Sk.Sumaya Affrin"),
            ("B. VENKAT", "B.Venkat"),
            ("B.HIMAJA", "B.Himaja."),
            ("Dr. B. Sudha Rani", "Dr. B.Sudha Rani"),
            ("Mr. P Srinivasa Rao", "Mr. P. Srinivasa Rao"),
        ]
        for n1, n2 in true_dups:
            k1 = canonical_faculty_key(n1)
            k2 = canonical_faculty_key(n2)
            assert k1 == k2, f"Expected '{n1}' and '{n2}' to produce identical key, got '{k1}' vs '{k2}'"

    def test_user_cluster_distinct_faculty_separation(self):
        """Verify distinct faculty members with shared names/surnames remain strictly separate."""
        distinct_pairs = [
            # Cluster LAKSHMI
            ("Ch.Omkara Lakshmi", "P Seetha Lakshmi"),
            ("Ch.Omkara Lakshmi", "Vemuri Lakshmi Ravali"),
            ("P Seetha Lakshmi", "Vemuri Lakshmi Ravali"),
            # Cluster PRAKASH
            ("Mr Bhanu Prakash", "Mr Satyajeet Prakash"),
            ("Mr Bhanu Prakash", "G.KRISHNA PRAKASH"),
            ("Mr Satyajeet Prakash", "G.KRISHNA PRAKASH"),
            # Cluster KARTHIK
            ("D. Karthik", "Mr K Karthik"),
            ("Mr. D. Karthik", "Mr K Karthik"),
        ]
        for n1, n2 in distinct_pairs:
            k1 = canonical_faculty_key(n1)
            k2 = canonical_faculty_key(n2)
            assert k1 != k2, f"CRITICAL FAULT: Distinct persons '{n1}' and '{n2}' produced identical key '{k1}'!"

    def test_algorithmic_matcher_resolution(self):
        """Verify match_faculty_algorithmically resolves variations and rejects collisions."""
        db_faculty = [
            {"name": "Ms. P Seetha Lakshmi", "id": 101},
            {"name": "Ch.Omkara Lakshmi", "id": 102},
            {"name": "Mr Bhanu Prakash", "id": 103},
            {"name": "Mr Satyajeet Prakash", "id": 104},
            {"name": "G.KRISHNA PRAKASH", "id": 105},
            {"name": "Mr. D. Karthik", "id": 106},
            {"name": "Mr K Karthik", "id": 107},
            {"name": "K.Jahnavi", "id": 108},
            {"name": "Sk.Sumaya Affrin", "id": 109},
            {"name": "B.Venkat", "id": 110},
            {"name": "B.Himaja.", "id": 111},
            {"name": "V. Priya Sahithi", "id": 112},
            {"name": "Attuluri Ramya", "id": 113},
            {"name": "Dr. Chennapradaga Amarendra", "id": 114},
            {"name": "Challa Sai Mohitha", "id": 115},
        ]

        # 1. Exact & Casing variations
        f, score, _ = match_faculty_algorithmically("K.JAHNAVI", db_faculty)
        assert f is not None and f["id"] == 108

        f, score, _ = match_faculty_algorithmically("SK SUMAYA AFFRIN", db_faculty)
        assert f is not None and f["id"] == 109

        f, score, _ = match_faculty_algorithmically("B. VENKAT", db_faculty)
        assert f is not None and f["id"] == 110

        f, score, _ = match_faculty_algorithmically("B.HIMAJA", db_faculty)
        assert f is not None and f["id"] == 111

        # 2. Multi-token subset (Priya Sahithi -> V. Priya Sahithi)
        f, score, _ = match_faculty_algorithmically("Priya Sahithi", db_faculty)
        assert f is not None and f["id"] == 112

        f, score, _ = match_faculty_algorithmically("V PRIYA SAHITHI", db_faculty)
        assert f is not None and f["id"] == 112

        # 3. Initial expansion (A. Ramya -> Attuluri Ramya)
        f, score, _ = match_faculty_algorithmically("A. Ramya", db_faculty)
        assert f is not None and f["id"] == 113

        f, score, _ = match_faculty_algorithmically("Ch. Amarendra", db_faculty)
        assert f is not None and f["id"] == 114

        # 4. Distinct members must map strictly to themselves
        f, _, _ = match_faculty_algorithmically("Ch.Omkara Lakshmi", db_faculty)
        assert f is not None and f["id"] == 102

        f, _, _ = match_faculty_algorithmically("P. Seetha Lakshmi", db_faculty)
        assert f is not None and f["id"] == 101

        f, _, _ = match_faculty_algorithmically("Mr Bhanu Prakash", db_faculty)
        assert f is not None and f["id"] == 103

        f, _, _ = match_faculty_algorithmically("Mr Satyajeet Prakash", db_faculty)
        assert f is not None and f["id"] == 104

        f, _, _ = match_faculty_algorithmically("G.KRISHNA PRAKASH", db_faculty)
        assert f is not None and f["id"] == 105

        f, _, _ = match_faculty_algorithmically("D. Karthik", db_faculty)
        assert f is not None and f["id"] == 106

        f, _, _ = match_faculty_algorithmically("Mr K Karthik", db_faculty)
        assert f is not None and f["id"] == 107

        # 5. Ambiguous names MUST be rejected
        f, _, reason = match_faculty_algorithmically("Lakshmi", db_faculty)
        assert f is None and "ambiguous" in reason

        f, _, reason = match_faculty_algorithmically("Prakash", db_faculty)
        assert f is None and "ambiguous" in reason

        f, _, reason = match_faculty_algorithmically("Karthik", db_faculty)
        assert f is None and "ambiguous" in reason

    def test_extract_lead_and_co_faculty(self):
        """Test splitting lab/tutorial cells into lead instructor and assistants."""
        raw = "Dr. B. Sudha Rani\nMs. D. Urlamma\nMs. D. Begum Tamgellabi"
        lead, co = extract_lead_and_co_faculty(raw)
        assert lead == "Dr. B. Sudha Rani"
        assert len(co) == 2
        assert "Ms. D. Urlamma" in co
        assert "Ms. D. Begum Tamgellabi" in co

    def test_subject_normalization(self):
        """Test subject code and type suffix extraction."""
        code, suffix = normalize_subject_code("Data Structures(L)")
        assert code in ("DS", "22TP202") and suffix == "(L)"

        code, suffix = normalize_subject_code("Database Management Systems(T&P)")
        assert code in ("DBMS", "22CS201", "22CS202") and suffix == "(T&P)"

        code, suffix = normalize_subject_code("Artificial Intelligence Search Methods for Problem Solving (L)")
        assert code in ("AI", "22AM201", "22CS201") and suffix == "(L)"

    def test_room_normalization(self):
        """Test room code typo correction and annotation removal."""
        assert normalize_room_code("UFTF-13") == "AFTF-13"
        assert normalize_room_code("AFTF-12(LOCK)") == "AFTF-12"
        assert normalize_room_code("SEMINAR HALL") == "EXTERNAL"

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
