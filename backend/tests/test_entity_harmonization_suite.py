import pytest
from types import SimpleNamespace
from app.schemas.faculty import FacultyCreate, FacultyUpdate, FacultyResponse, FacultyBase
from app.schemas.room import RoomCreate, RoomUpdate, RoomResponse, RoomBase
from app.schemas.section import SectionCreate, SectionUpdate, SectionResponse, SectionBase
from app.schemas.subject import SubjectCreate, SubjectUpdate, SubjectResponse, SubjectBase
from app.schemas.timetable import TimetableEntryResponse, TimetableGridEntry
from app.schemas.wizard import TimetableGenerationRequest
from app.services.faculty_service import FacultyService
from app.services.room_service import RoomService
from app.services.section_service import SectionService


def test_faculty_schema_harmonization():
    fac_data = {
        "name": "Dr. S. Srikantha Reddy",
        "employee_id": "VFSTR-FAC-0101",
        "designation": "Professor",
        "cadre": "CADRE_PROF_DIRECTOR",
        "admin_role": "Dean / HoD",
        "relief_hours": 6,
        "max_hours_per_week": 12,
        "max_daily_classes": 5,
        "is_external": False
    }
    fac = FacultyCreate(**fac_data)
    assert fac.cadre == "CADRE_PROF_DIRECTOR"
    assert fac.relief_hours == 6
    assert fac.employee_id == "VFSTR-FAC-0101"

    update_payload = FacultyUpdate(relief_hours=8, cadre="CADRE_PROF_DIRECTOR")
    assert update_payload.relief_hours == 8

    resp = FacultyResponse(id=1, **fac.model_dump())
    assert resp.id == 1
    assert resp.cadre == "CADRE_PROF_DIRECTOR"


def test_room_schema_harmonization():
    # Test string floor (AFTF, AFF, 6)
    room_data = {
        "code": "AFTF-12",
        "type": "gpu_lab",
        "capacity": 70,
        "floor": "AFTF",
        "block": "Applied Facilities",
        "gpu_capable": True,
        "is_available": True
    }
    room = RoomCreate.model_validate(room_data)
    assert room.floor == "AFTF"
    assert room.room_type == "gpu_lab"
    assert room.type == "gpu_lab"
    assert room.gpu_capable is True

    # Test integer floor coerced to string
    room2 = RoomCreate(code="604", room_type="classroom", capacity=60, floor=6, block="U-Block")
    assert room2.floor == "6"
    assert room2.type == "classroom"

    update = RoomUpdate(gpu_capable=True, floor="AFF")
    assert update.floor == "AFF"

    resp = RoomResponse(id=10, **room.model_dump())
    assert resp.id == 10
    assert resp.room_type == "gpu_lab"
    assert resp.type == "gpu_lab"


def test_section_schema_harmonization():
    sec_data = {
        "name": "Year 12 Computing-A",
        "label": "A",
        "year_level": 12,
        "strength": 250,
        "is_active": True,
        "branch_id": 41,
        "academic_year_id": 211
    }
    sec = SectionCreate(**sec_data)
    assert sec.year_level == 12
    assert sec.is_active is True

    update = SectionUpdate(year_level=14, strength=280)
    assert update.year_level == 14
    assert update.strength == 280

    resp = SectionResponse(id=5, **sec.model_dump())
    assert resp.id == 5
    assert resp.year_level == 12


def test_subject_schema_harmonization():
    # Test name / full_name and type / slot_type synchronization
    sub_data = {
        "code": "DS(P)",
        "full_name": "Data Structures Laboratory",
        "slot_type": "P",
        "lecture_hours": 0,
        "tutorial_hours": 0,
        "lab_hours": 3,
        "is_lab": True,
        "gpu_required": False,
        "requires_consecutive": 3
    }
    sub = SubjectCreate(**sub_data)
    assert sub.name == "Data Structures Laboratory"
    assert sub.type == "P"
    assert sub.weekly_hours == 3
    assert sub.is_lab is True
    assert sub.requires_consecutive == 3

    # Test reverse: passing name and type
    sub2 = SubjectCreate(code="AI", name="Artificial Intelligence", type="L", weekly_hours=3)
    assert sub2.full_name == "Artificial Intelligence"
    assert sub2.slot_type == "L"

    update = SubjectUpdate(gpu_required=True)
    assert update.gpu_required is True

    resp = SubjectResponse(id=15, **sub.model_dump())
    assert resp.id == 15
    assert resp.full_name == "Data Structures Laboratory"
    assert resp.name == "Data Structures Laboratory"


def test_timetable_and_wizard_schema_harmonization():
    tt_resp = TimetableEntryResponse(
        id=101,
        section_id=1,
        subject_id=2,
        room_id=3,
        time_slot_id=4,
        faculty_ids=[12, 14],
        entry_type="P",
        timetable_version_id=5,
        version_token=2
    )
    assert tt_resp.id == 101
    assert tt_resp.version_token == 2
    assert tt_resp.faculty_ids == [12, 14]

    wiz_req = TimetableGenerationRequest(
        branch="AIML",
        year_level="II Year",
        sections=["II AIML-A"],
        use_hierarchical=True,
        linearization_level=2
    )
    assert wiz_req.use_hierarchical is True
    assert wiz_req.linearization_level == 2


@pytest.mark.asyncio
async def test_faculty_service_harmonization():
    res = await FacultyService.get_all_faculty(db=None)
    assert res["total"] > 0
    first = res["items"][0]
    assert "name" in first
    assert "designation" in first
    assert "cadre" in first
    assert "relief_hours" in first


@pytest.mark.asyncio
async def test_room_service_harmonization():
    res = await RoomService.list_rooms(db=None, type_filter="classroom")
    assert res["total"] > 0
    for r in res["items"]:
        assert r["type"] == "classroom" or r["room_type"] == "classroom"
        assert "gpu_capable" in r
        assert "is_available" in r


@pytest.mark.asyncio
async def test_section_service_harmonization():
    res = await SectionService.list_sections(db=None, year=2)
    assert res["total"] > 0
    for s in res["items"]:
        assert s["year"] == 2
        assert "label" in s
        assert "is_active" in s


def test_section_service_uses_explicit_generic_year_levels_without_name_inference():
    assert SectionService._resolve_year_number(5, "Year V Computing-A") == 5
    assert SectionService._resolve_year_number(6, "Year VI Computing-A") == 6
    assert SectionService._resolve_year_number(8, "Year II Misleading Name") == 8
    assert SectionService._resolve_year_number("5th Year", "IV Old Label") == 5
    assert SectionService._resolve_year_number("Year VI", "II Old Label") == 6
    assert SectionService._resolve_year_number("IX", "II Old Label") == 9
    assert SectionService._resolve_year_number(None, "V Computing-A") is None
    assert SectionService._resolve_year_number(None, "Unclassified Section") is None
    assert SectionService._resolve_year_number(7, "II Old Label") == 7
    assert SectionService._resolve_year_number("unknown", "II Old Label") is None
    assert SectionService._resolve_year_number("8st Year", "II Old Label") is None
    assert SectionService._year_label(5) == "5th Year"
    assert SectionService._year_label(None) == "Year not recorded"


def test_section_service_does_not_infer_branch_from_unrelated_section_name():
    section = SimpleNamespace(name="II AIML-X", branch_id=77, branch=None, academic_year_id=9)
    assert SectionService._section_context_fields(section) == {
        "branch_id": 77,
        "branch_code": None,
        "branch_name": None,
        "branch": None,
        "academic_year_id": 9,
    }
