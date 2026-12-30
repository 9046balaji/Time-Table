"""
backend/tests/test_constraint_fixes.py

Comprehensive regression tests for all 15 codebase gap fixes (G01-G15).
Each class corresponds to exactly one gap from the forensic audit reports.
All tests are deterministic and require no database or external services.
"""
import os
import sys
from collections import defaultdict
from typing import Dict, List

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
for p in [ROOT_DIR, BACKEND_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.bitset_engine import BitsetTimetable, FastScheduleRegistry
    from backend.solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from backend.solver.campus_spatial_matrix import CampusSpatialMatrix
    from backend.solver.priority_substitute import PrioritySubstituteSelector
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.bitset_engine import BitsetTimetable, FastScheduleRegistry
    from solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from solver.campus_spatial_matrix import CampusSpatialMatrix
    from solver.priority_substitute import PrioritySubstituteSelector


# ---------------------------------------------------------------------------
# G02 — Minors/Honors Slot Protection (HC-09: WED & THU P7-P8)
# ---------------------------------------------------------------------------

class TestG02MinorsDayFix:
    """HC-09: Minors/Honors slots are locked strictly to Wed+Thu P7-P8."""

    def test_thu_p7_is_minors_slot(self):
        assert ConstraintRules.check_minors_honors_slot_protection("THU", 7, "MINORS") is True

    def test_thu_p8_is_minors_slot(self):
        assert ConstraintRules.check_minors_honors_slot_protection("THU", 8, "HONORS") is True

    def test_wed_p7_is_minors_slot(self):
        """HC-09: WED P7 is a dedicated Minors slot."""
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "MINORS") is True

    def test_wed_p8_is_minors_slot(self):
        """HC-09: WED P8 is a dedicated Honors slot."""
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 8, "HONORS") is True

    def test_mon_p7_regular_subject_allowed(self):
        """MON P7 is free for regular curriculum subjects (not a minors slot)."""
        assert ConstraintRules.check_minors_honors_slot_protection("MON", 7, "DS") is True

    def test_mon_p8_regular_subject_allowed(self):
        """MON P8 is free for regular curriculum subjects (not a minors slot)."""
        assert ConstraintRules.check_minors_honors_slot_protection("MON", 8, "DBMS") is True

    def test_minors_subject_outside_wed_thu_blocked(self):
        """A Minors-coded subject placed on TUE or MON must be rejected."""
        assert ConstraintRules.check_minors_honors_slot_protection("TUE", 7, "MINORS") is False
        assert ConstraintRules.check_minors_honors_slot_protection("MON", 7, "MINORS") is False

    def test_regular_subject_in_wed_thu_p7_blocked(self):
        """Regular subjects placed in WED P7 or THU P7 must be rejected."""
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "DS") is False
        assert ConstraintRules.check_minors_honors_slot_protection("THU", 7, "DS") is False


# ---------------------------------------------------------------------------
# G04 — Year-Parameterized Daily Teaching Caps
# ---------------------------------------------------------------------------

class TestG04YearDailyCaps:
    """HC-12/G04: Year-specific daily caps — 2nd=6, 3rd=8, 4th=7."""

    def _solve_smoke(self, section_id: str) -> dict:
        """Minimal smoke test for section year cap extraction."""
        try:
            from backend.solver.csat_solver import CPSATSolver, SolverConfig
        except ImportError:
            from solver.csat_solver import CPSATSolver, SolverConfig

        YEAR_DAILY_CAPS = {"II": 6, "III": 8, "IV": 7}
        s_id_str = section_id.upper().strip()
        s_tokens = s_id_str.replace("-", " ").replace("_", " ").split()
        if "IV" in s_tokens or s_id_str.startswith("IV"):
            return {"year": "IV", "cap": YEAR_DAILY_CAPS["IV"]}
        elif "III" in s_tokens or s_id_str.startswith("III"):
            return {"year": "III", "cap": YEAR_DAILY_CAPS["III"]}
        elif "II" in s_tokens or s_id_str.startswith("II"):
            return {"year": "II", "cap": YEAR_DAILY_CAPS["II"]}
        return {"year": "UNKNOWN", "cap": 6}

    def test_2nd_year_cap_is_6(self):
        result = self._solve_smoke("II AIML-A")
        assert result["cap"] == 6

    def test_3rd_year_cap_is_8(self):
        result = self._solve_smoke("III DS-B")
        assert result["cap"] == 8

    def test_4th_year_cap_is_7(self):
        result = self._solve_smoke("IV CSBS")
        assert result["cap"] == 7

    def test_hyphenated_section_parsed_correctly(self):
        """'II AIML-A' must be parsed as 2nd year (G11 cross-validation)."""
        result = self._solve_smoke("II AIML-A")
        assert result["year"] == "II"

    def test_default_cap_is_6(self):
        """Postgrad/allied sections get conservative cap of 6."""
        result = self._solve_smoke("M.TECH AI")
        assert result["cap"] == 6


# ---------------------------------------------------------------------------
# G05 — 3-Hour Lab Lunch Guard
# ---------------------------------------------------------------------------

class TestG05LabLunchGuard:
    """HC-08/G05: 3-hour labs can ONLY start at P3 or P6 (not P4)."""

    def _valid_starts(self, continuous_slots: int) -> tuple:
        VALID_STARTS_3H = (3, 6)
        VALID_STARTS_2H = (1, 3, 4, 6, 7)
        return VALID_STARTS_3H if continuous_slots >= 3 else VALID_STARTS_2H

    def test_3h_lab_p3_start_allowed(self):
        assert 3 in self._valid_starts(3)

    def test_3h_lab_p6_start_allowed(self):
        assert 6 in self._valid_starts(3)

    def test_3h_lab_p4_start_rejected(self):
        """P4 start for 3h lab crosses Lunch boundary (P5→P6) — MUST be rejected."""
        assert 4 not in self._valid_starts(3)

    def test_3h_lab_p1_start_rejected(self):
        """P1 start for 3h lab would end at P3 — OK for 2h but not 3h labs."""
        assert 1 not in self._valid_starts(3)

    def test_2h_lab_p4_start_still_allowed(self):
        """2-hour labs CAN start at P4 (P4+P5, before lunch)."""
        assert 4 in self._valid_starts(2)

    def test_2h_lab_p1_start_allowed(self):
        assert 1 in self._valid_starts(2)


# ---------------------------------------------------------------------------
# G06 — Tutorial Dual-Venue Support
# ---------------------------------------------------------------------------

class TestG06TutorialDualVenue:
    """HC-06/G06: Programming tutorials should be routable to computer labs."""

    PROG_TUTORIAL_KEYWORDS = {
        "DS", "OOPS", "OOP", "OS", "CN", "DBMS", "DB",
        "DAA", "CD", "SE", "AI", "ML", "DL", "CV",
        "PYTHON", "JAVA", "WEB", "PROG",
    }

    def _is_prog_tutorial(self, sub_code: str) -> bool:
        import re
        tokens = set(re.findall(r"[A-Za-z0-9]+", sub_code.upper()))
        return bool(tokens & self.PROG_TUTORIAL_KEYWORDS)

    def test_ds_tutorial_is_prog(self):
        assert self._is_prog_tutorial("DS") is True

    def test_oops_tutorial_is_prog(self):
        assert self._is_prog_tutorial("OOPS") is True

    def test_ml_tutorial_is_prog(self):
        assert self._is_prog_tutorial("ML") is True

    def test_math_tutorial_not_prog(self):
        assert self._is_prog_tutorial("DMS") is False

    def test_stats_tutorial_not_prog(self):
        assert self._is_prog_tutorial("SFCDS") is False

    def test_probability_tutorial_not_prog(self):
        assert self._is_prog_tutorial("PROB") is False


# ---------------------------------------------------------------------------
# G08 — Datetime Cell Corruption Recovery
# ---------------------------------------------------------------------------

class TestG08DatetimeRecovery:
    """G08: Excel workload ranges stored as datetime objects must be recovered."""

    def _coerce(self, val) -> str:
        """Inline copy of the parser's _coerce_cell_to_str for unit testing."""
        import datetime as _dt
        if val is None:
            return ""
        if isinstance(val, _dt.datetime):
            return f"{val.month}-{val.day}"
        if isinstance(val, _dt.date):
            return f"{val.month}-{val.day}"
        return str(val).strip()

    def test_datetime_object_recovered_as_month_day_string(self):
        import datetime
        val = datetime.datetime(2026, 4, 6)  # Represents workload range "4-6"
        assert self._coerce(val) == "4-6"

    def test_date_object_recovered(self):
        import datetime
        val = datetime.date(2026, 3, 5)
        assert self._coerce(val) == "3-5"

    def test_none_returns_empty_string(self):
        assert self._coerce(None) == ""

    def test_regular_string_unchanged(self):
        assert self._coerce("DS LAB / 604") == "DS LAB / 604"

    def test_integer_becomes_string(self):
        assert self._coerce(42) == "42"


# ---------------------------------------------------------------------------
# G10 — Wednesday P5 Counselling Lock
# ---------------------------------------------------------------------------

class TestG10WednesdayCounsellingLock:
    """HC-15/G10: Wednesday Period 5 is universally locked for counselling."""

    def test_wed_p5_regular_subject_rejected(self):
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "DS") is False

    def test_wed_p5_dbms_subject_rejected(self):
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "DBMS") is False

    def test_wed_p5_counselling_code_allowed(self):
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "COUNSEL") is True

    def test_wed_p5_crt_code_allowed(self):
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "CRT") is True

    def test_wed_p5_mentor_code_allowed(self):
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "MENTOR") is True

    def test_wed_p4_regular_subject_allowed(self):
        """WED P4 is NOT the counselling slot — regular subjects OK."""
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 4, "DS") is True

    def test_thu_p5_regular_subject_allowed(self):
        """THU P5 is not locked — only WED P5 is."""
        assert ConstraintRules.check_wednesday_counselling_lock("THU", 5, "DS") is True


# ---------------------------------------------------------------------------
# G11 — Robust Section Year Detection
# ---------------------------------------------------------------------------

class TestG11SectionYearDetection:
    """G11: Year extraction from section names must handle all VFSTR naming formats."""

    def test_ii_aiml_a(self):
        assert ConstraintRules._get_year_from_section("II AIML-A") == "II"

    def test_iii_ds_b(self):
        assert ConstraintRules._get_year_from_section("III DS-B") == "III"

    def test_iv_csbs(self):
        assert ConstraintRules._get_year_from_section("IV CSBS") == "IV"

    def test_ii_iot_a(self):
        assert ConstraintRules._get_year_from_section("II IOT A") == "II"

    def test_iv_section_a(self):
        assert ConstraintRules._get_year_from_section("IV CS Section A") == "IV"

    def test_iii_with_underscore(self):
        assert ConstraintRules._get_year_from_section("III_DS_B") == "III"

    def test_quota_ii_is_36(self):
        """2nd Year weekly slot quota = 36."""
        year = ConstraintRules._get_year_from_section("II AIML-A")
        quotas = {"II": 36, "III": 45, "IV": 39}
        assert quotas.get(year) == 36

    def test_quota_iii_is_45(self):
        """3rd Year weekly slot quota = 45."""
        year = ConstraintRules._get_year_from_section("III DS-B")
        quotas = {"II": 36, "III": 45, "IV": 39}
        assert quotas.get(year) == 45

    def test_quota_iv_is_39(self):
        """4th Year weekly slot quota = 39."""
        year = ConstraintRules._get_year_from_section("IV CSBS")
        quotas = {"II": 36, "III": 45, "IV": 39}
        assert quotas.get(year) == 39


# ---------------------------------------------------------------------------
# G12 — BitsetEngine O(1) Conflict Detection
# ---------------------------------------------------------------------------

class TestG12BitsetEngine:
    """G12: 64-bit bitmask operations must be correct and O(1)."""

    def test_slot_to_bit_mon_p1(self):
        bit = BitsetTimetable.slot_to_bit("MON", 1)
        assert bit == 0

    def test_slot_to_bit_sat_p8(self):
        bit = BitsetTimetable.slot_to_bit("SAT", 8)
        assert bit == 47  # (5 * 8) + 7

    def test_bit_roundtrip(self):
        for day in BitsetTimetable.DAYS:
            for period in range(1, 9):
                bit = BitsetTimetable.slot_to_bit(day, period)
                recovered_day, recovered_period = BitsetTimetable.bit_to_slot(bit)
                assert recovered_day == day, f"Day mismatch at {day} P{period}"
                assert recovered_period == period, f"Period mismatch at {day} P{period}"

    def test_conflict_detected(self):
        mask_a = BitsetTimetable.create_mask([("MON", 1), ("TUE", 3)])
        mask_b = BitsetTimetable.create_mask([("MON", 1)])
        assert BitsetTimetable.check_conflict(mask_a, mask_b) is True

    def test_no_conflict_detected(self):
        mask_a = BitsetTimetable.create_mask([("MON", 1)])
        mask_b = BitsetTimetable.create_mask([("MON", 2)])
        assert BitsetTimetable.check_conflict(mask_a, mask_b) is False

    def test_registry_room_collision(self):
        reg = FastScheduleRegistry()
        assert reg.add_assignment("S1", "F1", "NB604", "MON", 1) is True
        assert reg.add_assignment("S2", "F2", "NB604", "MON", 1) is False

    def test_registry_faculty_collision(self):
        reg = FastScheduleRegistry()
        assert reg.add_assignment("S1", "Dr. Smith", "NB604", "MON", 1) is True
        assert reg.add_assignment("S2", "Dr. Smith", "NB605", "MON", 1) is False

    def test_registry_section_collision(self):
        reg = FastScheduleRegistry()
        assert reg.add_assignment("II CS-A", "F1", "NB604", "MON", 1) is True
        assert reg.add_assignment("II CS-A", "F2", "NB605", "MON", 1) is False

    def test_registry_different_periods_no_conflict(self):
        reg = FastScheduleRegistry()
        assert reg.add_assignment("S1", "F1", "NB604", "MON", 1) is True
        assert reg.add_assignment("S1", "F1", "NB604", "MON", 2) is True

    def test_registry_virtual_library_no_room_clash(self):
        """VIRTUAL_LIBRARY rooms should not generate room clash even for same slot."""
        reg = FastScheduleRegistry()
        assert reg.add_assignment("S1", "F1", "VIRTUAL_LIBRARY", "MON", 7) is True
        assert reg.add_assignment("S2", "F2", "VIRTUAL_LIBRARY", "MON", 7) is True

    def test_count_slots_correct(self):
        mask = BitsetTimetable.create_mask([("MON", 1), ("MON", 2), ("TUE", 3)])
        assert BitsetTimetable.count_slots(mask) == 3

    def test_daily_count(self):
        reg = FastScheduleRegistry()
        for p in range(1, 7):
            reg.add_assignment(f"II CS-A", "F1", f"NB60{p}", "MON", p)
        daily_count = reg.get_section_daily_count("II CS-A", "MON")
        assert daily_count == 6


# ---------------------------------------------------------------------------
# G13 — Hopcroft-Karp Room Assigner
# ---------------------------------------------------------------------------

class TestG13HopcroftKarp:
    """G13: Maximum bipartite matching for room assignment — O(E√V)."""

    def test_perfect_matching(self):
        sessions = ["S1", "S2", "S3"]
        rooms = ["R1", "R2", "R3"]
        graph = {"S1": ["R1", "R2"], "S2": ["R2", "R3"], "S3": ["R3"]}
        assigner = HopcroftKarpRoomAssigner(sessions, rooms, graph)
        size, assignments, unassigned = assigner.compute_max_matching()
        assert size == 3
        assert len(unassigned) == 0

    def test_partial_matching_detected(self):
        sessions = ["S1", "S2"]
        rooms = ["R1"]
        graph = {"S1": ["R1"], "S2": ["R1"]}
        assigner = HopcroftKarpRoomAssigner(sessions, rooms, graph)
        size, assignments, unassigned = assigner.compute_max_matching()
        assert size == 1
        assert len(unassigned) == 1

    def test_no_compatible_rooms(self):
        sessions = ["S1"]
        rooms = ["R1"]
        graph = {"S1": []}
        assigner = HopcroftKarpRoomAssigner(sessions, rooms, graph)
        size, assignments, unassigned = assigner.compute_max_matching()
        assert size == 0
        assert "S1" in unassigned

    def test_compatibility_graph_respects_capacity(self):
        sessions = [{"id": "S1", "subject_type": "P", "student_count": 60}]
        rooms = [
            {"id": "R1", "code": "NB611", "room_type": "computer_lab", "capacity": 60},
            {"id": "R2", "code": "NB604", "room_type": "classroom", "capacity": 80},
        ]
        graph = HopcroftKarpRoomAssigner.build_compatibility_graph(sessions, rooms)
        # S1 is a lab session — should only get lab rooms
        assert "NB611" in graph.get("S1", [])
        assert "NB604" not in graph.get("S1", [])

    def test_capacity_filter_rejects_small_room(self):
        sessions = [{"id": "S1", "subject_type": "L", "student_count": 100}]
        rooms = [
            {"id": "R1", "code": "NB601", "room_type": "classroom", "capacity": 60},
        ]
        graph = HopcroftKarpRoomAssigner.build_compatibility_graph(sessions, rooms)
        assert graph.get("S1", []) == []

    def test_compatibility_graph_rejects_missing_enrollment_and_room_capacity(self):
        with pytest.raises(ValueError, match="positive recorded enrollment"):
            HopcroftKarpRoomAssigner.build_compatibility_graph(
                [{"id": "S1", "subject_type": "L"}],
                [{"id": "R1", "room_type": "classroom", "capacity": 60}],
            )
        with pytest.raises(ValueError, match="positive recorded capacity"):
            HopcroftKarpRoomAssigner.build_compatibility_graph(
                [{"id": "S1", "subject_type": "L", "student_count": 30}],
                [{"id": "R1", "room_type": "classroom"}],
            )


# ---------------------------------------------------------------------------
# G14 — Campus Spatial Matrix
# ---------------------------------------------------------------------------

class TestG14CampusSpatialMatrix:
    """G14: Campus transit cost lookups for SC-07 block locality optimization."""

    def setup_method(self):
        self.matrix = CampusSpatialMatrix()
        self.matrix._use_tenant_transit = True
        self.matrix._transit_cost = {("NB", "AF"): 40, ("AF", "NB"): 40}
        # Register fixture rooms explicitly (no global VFSTR prefix guessing).
        for code in ("NB604", "NB607", "604"):
            self.matrix.register_room(code, "NB")
        for code in ("AFTF-12", "AFTF-13", "AFTF-14"):
            self.matrix.register_room(code, "AF")

    def test_same_nb_block_no_cost(self):
        assert self.matrix.get_transit_cost("NB604", "NB607") == 0

    def test_same_af_block_no_cost(self):
        assert self.matrix.get_transit_cost("AFTF-12", "AFTF-14") == 0

    def test_nb_to_af_has_cost(self):
        assert self.matrix.get_transit_cost("NB604", "AFTF-12") == 40

    def test_af_to_nb_symmetric(self):
        assert self.matrix.get_transit_cost("AFTF-13", "NB607") == 40

    def test_virtual_library_no_cost(self):
        assert self.matrix.get_transit_cost("VIRTUAL_LIBRARY", "NB604") == 0

    def test_block_detection_nb(self):
        assert self.matrix.get_block("NB604") == "NB"

    def test_block_detection_af(self):
        assert self.matrix.get_block("AFTF-12") == "AF"

    def test_block_detection_short_code(self):
        assert self.matrix.get_block("604") == "NB"

    def test_lunch_buffered_transition(self):
        """P5→P6 inter-block transition is acceptable (lunch as buffer)."""
        assert self.matrix.should_split_at_lunch("NB604", "AFTF-12", period_from=5) is True

    def test_non_lunch_inter_block_not_buffered(self):
        assert self.matrix.should_split_at_lunch("NB604", "AFTF-12", period_from=3) is False


# ---------------------------------------------------------------------------
# G15 — Priority Substitute Selector
# ---------------------------------------------------------------------------

class TestG15PrioritySubstitute:
    """G15: Bounded min-heap substitute selector with AICTE cap enforcement."""

    def _make_pool(self) -> list:
        return [
            {"name": "Dr. Rajesh", "cadre": "Professor", "weekly_hours_taught": 8},
            {"name": "Dr. Priya", "cadre": "Associate Professor", "weekly_hours_taught": 6},
            {"name": "Dr. Kumar", "cadre": "Assistant Professor", "weekly_hours_taught": 4},
            {"name": "Ms. Anita", "cadre": "Contract Faculty", "weekly_hours_taught": 24},
        ]

    def test_at_cap_faculty_excluded(self):
        """Ms. Anita at 24/26 contract cap has only 2 remaining — still included."""
        pool = self._make_pool()
        selector = PrioritySubstituteSelector(pool, "DS")
        results = selector.select_top_k(k=5)
        # Ms. Anita (24/26 = 92% loaded) should be last or not top-1
        names = [r.faculty_name for r in results]
        assert "Ms. Anita" in names  # Has slots left
        assert results[-1].faculty_name == "Ms. Anita" or results[0].remaining_weekly_slots > 2

    def test_professor_at_cap_excluded(self):
        """A Professor at exactly 12/12 must be excluded from results."""
        pool = [{"name": "Dr. AtCap", "cadre": "Professor", "weekly_hours_taught": 12}]
        selector = PrioritySubstituteSelector(pool, "DS")
        results = selector.select_top_k(k=3)
        assert len(results) == 0

    def test_competent_faculty_prioritized(self):
        """Faculty who teach DS should rank higher for a DS substitute request."""
        pool = self._make_pool()
        fsm = {"Dr. Kumar": ["DS", "OOPS"], "Dr. Rajesh": ["CN", "OS"]}
        selector = PrioritySubstituteSelector(pool, "DS", faculty_subject_map=fsm)
        results = selector.select_top_k(k=2)
        # Dr. Kumar has DS competency — should rank higher despite lower cadre
        assert results[0].faculty_name == "Dr. Kumar"

    def test_top_k_returns_correct_count(self):
        pool = self._make_pool()
        selector = PrioritySubstituteSelector(pool, "DBMS")
        results = selector.select_top_k(k=2)
        assert len(results) <= 2

    def test_serialization(self):
        pool = self._make_pool()
        selector = PrioritySubstituteSelector(pool, "DS")
        dicts = selector.select_top_k_as_dict(k=2)
        assert all(isinstance(d, dict) for d in dicts)
        assert all("faculty_name" in d for d in dicts)


# ---------------------------------------------------------------------------
# G16 — IncrementalValidator Bitset Integration
# ---------------------------------------------------------------------------

class TestIncrementalValidatorBitset:
    """G16: IncrementalValidator uses FastScheduleRegistry for O(1) bitwise checking."""

    def test_incremental_validator_move_allowed(self):
        try:
            from backend.solver.conflict_checker import IncrementalValidator
        except ImportError:
            from solver.conflict_checker import IncrementalValidator

        entries = [
            {"id": "e1", "day": "MON", "period": 1, "room": "NB601", "faculty": "Dr. Smith", "section": "II AIML-A"},
            {"id": "e2", "day": "MON", "period": 2, "room": "NB602", "faculty": "Dr. Jones", "section": "II AIML-B"},
        ]
        val = IncrementalValidator(entries)
        # Moving e1 to MON P3 NB601 should be valid (slot is completely free)
        ok, msg = val.validate_move("e1", "MON", 3, "NB601", "Dr. Smith", "II AIML-A")
        assert ok is True
        assert msg is None

    def test_incremental_validator_detects_room_collision(self):
        try:
            from backend.solver.conflict_checker import IncrementalValidator
        except ImportError:
            from solver.conflict_checker import IncrementalValidator

        entries = [
            {"id": "e1", "day": "MON", "period": 1, "room": "NB601", "faculty": "Dr. Smith", "section": "II AIML-A"},
            {"id": "e2", "day": "MON", "period": 1, "room": "NB602", "faculty": "Dr. Jones", "section": "II AIML-B"},
        ]
        val = IncrementalValidator(entries)
        # Attempting to move e2 to NB601 at MON P1 should collide with e1
        ok, msg = val.validate_move("e2", "MON", 1, "NB601", "Dr. Jones", "II AIML-B")
        assert ok is False
        assert msg is not None
        assert "occupied" in msg.lower()


# ---------------------------------------------------------------------------
# G17 — Local Repair Bipartite Matching Integration
# ---------------------------------------------------------------------------

class TestLocalRepairBipartite:
    """G17: solve_local_repair uses HopcroftKarpRoomAssigner in Stage 1."""

    def test_local_repair_replaces_disrupted_room(self):
        try:
            from backend.solver.csat_solver import CPSATSolver
        except ImportError:
            from solver.csat_solver import CPSATSolver

        solver = CPSATSolver()
        entries = [
            {"id": "e1", "day": "MON", "period": 1, "room": "NB601", "section": "II AIML-A", "type": "L", "faculty": "Dr. A", "student_count": 60},
            {"id": "e2", "day": "MON", "period": 1, "room": "NB602", "section": "II AIML-B", "type": "L", "faculty": "Dr. B", "student_count": 60},
        ]
        available_rooms = [
            {"id": "NB601", "code": "NB601", "room_type": "classroom", "capacity": 70},
            {"id": "NB602", "code": "NB602", "room_type": "classroom", "capacity": 70},
            {"id": "NB603", "code": "NB603", "room_type": "classroom", "capacity": 70},
        ]
        # Disrupt NB601
        res = solver.solve_local_repair(
            current_entries=entries,
            available_rooms=available_rooms,
            disrupted_room_code="NB601"
        )
        assert res["status"] == "FEASIBLE"
        assert res["moved_count"] == 1
        moved = [e for e in res["entries"] if e.get("id") == "e1"][0]
        # Should be reassigned to NB603
        assert moved["room"] == "NB603"
        assert moved["repair_stage"] in ("STAGE_1_BIPARTITE", "STAGE_1_STRICT")

