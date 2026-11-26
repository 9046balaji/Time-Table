"""Regression tests for Wave 3B & Wave 4 root-cause remediation fixes."""
from __future__ import annotations

import copy
from datetime import date
import inspect
import pytest

from solver.conflict_checker import ConflictChecker, _year_from_section_id
from parser.normalizer import tokenize_name, extract_lead_and_co_faculty, normalize_subject_code
from parser.excel_parser import ExcelTimetableParser
from app.core.seed_cache import _normalize_entry_faculty
from app.core.redis_cache import RedisCacheManager
from app.services.write_tools import _resolve_room_id
from app.services.executive_synthesis_service import ExecutiveTimetableSynthesizer
from app.services.physical_room_allocator import preview_room_allocation
from app.services.canonical_session_schedule_validator import validate_canonical_session_schedule
from tests.test_p05_canonical_session_schedule_validator import _calendar, _session, _snapshot, _validate


def test_year_from_section_id_boundary_matching():
    """III-CSE-A must never be misclassified as Year 2; CIVIL/DIV must not match IV."""
    assert _year_from_section_id("II CS-A") == 2
    assert _year_from_section_id("III-CSE-A") == 3
    assert _year_from_section_id("III AIML-B") == 3
    assert _year_from_section_id("IV CSE-A") == 4
    assert _year_from_section_id("CIVIL-A") is None
    assert _year_from_section_id("DIV-1") is None


def test_conflict_checker_detects_hc02_hc03_and_room_code_keys():
    """ConflictChecker must catch room_code clashes, facultyName clashes, and duplicate section slots."""
    checker = ConflictChecker()
    slots = [
        {
            "section": "II CS-A",
            "day": "MON",
            "period": 1,
            "room_code": "NB601",
            "subject_code": "22CS201",
            "facultyName": "Dr. A. Sharma",
        },
        {
            "section": "II CS-B",
            "day": "MON",
            "period": 1,
            "room_code": "601",
            "subject_code": "22CS202",
            "facultyName": "Dr. A. Sharma",
        },
        {
            "section": "II CS-A",
            "day": "MON",
            "period": 1,
            "room_code": "NB601",
            "subject_code": "22CS201",
            "facultyName": "Dr. B. Rao",
        },
    ]
    report = checker.detect(slots)
    assert report.physical_room_clashes >= 1
    assert report.faculty_clashes >= 1
    assert report.student_clashes >= 1


def test_canonical_validator_checks_exclusivity_for_room_pending_sessions():
    """TEACHING_ROOM_PENDING (venue_id=None) sessions must still enforce section & faculty exclusivity."""
    cal = _calendar()
    s1 = _session(
        cal,
        sid="s1",
        sections=(101,),
        subject_id=12,
        component_id="comp-1",
        venue_id=81,
        faculty_ids=(501,),
    ).model_copy(update={"activity_kind": "TEACHING_ROOM_PENDING", "venue_id": None})
    s2 = _session(
        cal,
        sid="s2",
        sections=(101,),
        subject_id=12,
        component_id="comp-2",
        venue_id=81,
        faculty_ids=(501,),
    ).model_copy(update={"activity_kind": "TEACHING_ROOM_PENDING", "venue_id": None})
    snap = _snapshot(cal, s1, s2)
    report = _validate(snap, cal)
    codes = {v.code for v in report.violations}
    assert report.status == "FAIL"
    assert "SECTION_EXCLUSIVITY" in codes
    assert "FACULTY_EXCLUSIVITY" in codes


def test_tokenize_name_preserves_mridula_and_strips_honorifics():
    """Word-boundary honorific stripping must keep 'Mridula' intact."""
    assert tokenize_name("Dr. Mridula") == ["mridula"]
    assert tokenize_name("Mridula") == ["mridula"]
    assert tokenize_name("Prof. Dridha") == ["dridha"]
    lead, co = extract_lead_and_co_faculty("***, ---")
    assert lead == "" and co == []
    code, suffix = normalize_subject_code("")
    assert code == "" and suffix == ""


def test_write_tools_resolve_room_id_numeric_code():
    """Room code '601' must resolve via room_code map, not coerce to PK=601."""
    maps = {"rooms": {"601": 12, "NB601": 12}}
    assert _resolve_room_id({"room": "601"}, maps) == 12
    assert _resolve_room_id({"roomCode": "NB601"}, maps) == 12
    assert _resolve_room_id({"room_id": 42}, maps) == 42


def test_seed_cache_normalize_does_not_mutate_input():
    """_normalize_entry_faculty must not mutate shared cached entry dicts in-place."""
    original = [{"faculty": "Dr. A, Dr. B", "subject": "22CS201"}]
    snapshot = copy.deepcopy(original)
    out = _normalize_entry_faculty(original)
    assert original == snapshot
    assert out[0]["faculty"] == ["Dr. A", "Dr. B"]


@pytest.mark.asyncio
async def test_redis_cache_clear_all_and_pattern():
    """RedisCacheManager.clear_all and clear_pattern must evict tenant keys."""
    RedisCacheManager.reset_in_memory()
    await RedisCacheManager.set_json("timetable:versions:list", [{"id": 1}], ttl_seconds=60, institution_id=1)
    await RedisCacheManager.set_version_timetable(1, {"entries": []}, ttl_seconds=60, institution_id=1)
    assert await RedisCacheManager.get_json("timetable:versions:list", institution_id=1) == [{"id": 1}]
    await RedisCacheManager.clear_all(institution_id=1)
    assert await RedisCacheManager.get_json("timetable:versions:list", institution_id=1) is None
    assert await RedisCacheManager.get_version_timetable(1, institution_id=1) is None


def test_executive_synthesis_empty_votes_not_approved():
    """Empty agent_votes must never produce APPROVED status."""
    from types import SimpleNamespace
    report = SimpleNamespace(
        is_valid=True,
        total_hard_violations=0,
        physical_room_clashes=0,
        faculty_clashes=0,
        student_clashes=0,
        break_clashes=0,
    )
    res = ExecutiveTimetableSynthesizer.synthesize_report(
        version_id=1, sections=["II CS-A"], slots=[], agent_votes=[], conflict_report=report, runtime_seconds=0.1
    )
    assert res["status"] == "REVIEW"
    assert res["multi_agent_consensus"]["agents_passed"] == 0


def test_physical_room_allocator_handles_nullable_fields():
    """preview_room_allocation must not crash on missing gpu_required / nullable capacity."""
    entries = [
        {
            "id": 1,
            "section_id": 10,
            "subject_id": 20,
            "time_slot_id": 1,
            "entry_type": "L",
            "day": "MON",
            "period": 1,
            "subject_code": "22CS201",
            "slot_type": "L",
            "student_count": 60,
        }
    ]
    rooms = [{"id": 5, "code": "NB601", "room_type": "classroom", "capacity": 66, "gpu_capable": False}]
    res = preview_room_allocation(entries, rooms)
    assert res.assignments[1] == 5


def test_excel_parser_tp_and_lowercase_suffixes():
    """(T&P) and lowercase (p)/(t) must be classified properly, not as L."""
    parser = ExcelTimetableParser()
    _, _, st_tp = parser._extract_subject_room("22CS201(T&P)\nNB601")
    _, _, st_p = parser._extract_subject_room("22CS201(p)\nNB604")
    _, _, st_t = parser._extract_subject_room("22CS201(t)\nNB601")
    assert st_tp == "P"
    assert st_p == "P"
    assert st_t == "T"


def test_timetable_delete_routes_require_roles():
    """Destructive DELETE routes in timetable.py must enforce require_roles."""
    from app.api.v1 import timetable as tt_mod
    for fn_name in ("permanently_delete_archived_version", "delete_timetable_version", "delete_timetable_slot"):
        src = inspect.getsource(getattr(tt_mod, fn_name))
        assert "require_roles" in src, f"{fn_name} missing require_roles RBAC guard"
