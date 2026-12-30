import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.exceptions import ConflictException
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.schemas.configure import FacultyCreate, FacultyUpdate
from app.services.configure_service import ConfigureService


@pytest.mark.no_db
def test_faculty_subject_preference_schema_preserves_rank_and_rejects_invalid_lists():
    created = FacultyCreate.model_validate({
        "name": "Dr. Preference Test",
        "dept_id": None,
        "designation": "Assistant Professor",
        "relief_hours": 0,
        "max_hours_per_week": 16,
        "max_daily_classes": 5,
        "subject_preferences": [" cs301 ", "ma201"],
    })
    assert created.subject_preferences == ["CS301", "MA201"]
    assert FacultyUpdate.model_validate({"subject_preferences": []}).subject_preferences == []

    with pytest.raises(ValidationError, match="At most five"):
        FacultyUpdate.model_validate({"subject_preferences": [f"CS{i}" for i in range(6)]})
    with pytest.raises(ValidationError, match="unique"):
        FacultyUpdate.model_validate({"subject_preferences": ["CS301", "cs301"]})
    with pytest.raises(ValidationError, match="blank"):
        FacultyUpdate.model_validate({"subject_preferences": ["CS301", " "]})


@pytest.mark.asyncio
async def test_faculty_subject_preferences_persist_ranked_codes_and_reject_unknown_codes(async_db_session):
    db = async_db_session
    db.add(Subject(
        institution_id=1,
        code="CS301",
        full_name="Algorithms",
        lecture_hours=3,
    ))
    db.add(Subject(
        institution_id=1,
        code="MA201",
        full_name="Discrete Mathematics",
        lecture_hours=3,
    ))
    await db.flush()

    service = ConfigureService(db)
    faculty = await service.create_faculty(FacultyCreate(
        name="Dr. Preference Test",
        dept_id=None,
        designation="Lecturer",
        relief_hours=0,
        max_hours_per_week=20,
        max_daily_classes=6,
        subject_preferences=["ma201", "cs301"],
    ))
    assert faculty.subject_preferences == ["MA201", "CS301"]

    faculty = await service.update_faculty(
        faculty.id,
        FacultyUpdate(subject_preferences=["CS301", "MA201"]),
    )
    assert faculty.subject_preferences == ["CS301", "MA201"]

    saved = await db.scalar(select(Faculty).where(
        Faculty.institution_id == 1,
        Faculty.id == faculty.id,
    ))
    assert saved is not None
    assert saved.subject_preferences == ["CS301", "MA201"]

    with pytest.raises(ConflictException, match="current institution"):
        await service.update_faculty(
            faculty.id,
            FacultyUpdate(subject_preferences=["NOT-IN-CATALOG"]),
        )


@pytest.mark.no_db
def test_wizard_indexes_preference_ranks_by_id_and_unambiguous_name():
    from backend.app.api.v1.wizard_solve import _compile_faculty_subject_preferences

    preferences = _compile_faculty_subject_preferences([
        (1, "Dr. Unique", ["CS301", "MA201"]),
        (2, "Dr. Duplicate", ["EE202"]),
        (3, "Dr. Duplicate", ["CS105"]),
        (4, "Dr. Bad", ["CS101", "CS101"]),
    ])

    assert preferences["1"] == ["CS301", "MA201"]
    assert preferences["Dr. Unique"] == ["CS301", "MA201"]
    assert preferences["2"] == ["EE202"]
    assert preferences["3"] == ["CS105"]
    assert "Dr. Duplicate" not in preferences
    assert "4" not in preferences


@pytest.mark.no_db
def test_saved_subject_preferences_are_advisory_for_fixed_faculty_assignments(monkeypatch):
    from backend.solver.constraints import ConstraintRules
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    def unexpected_preference_scoring(*_args, **_kwargs):
        raise AssertionError("Fixed faculty preferences must not add a solver objective term")

    monkeypatch.setattr(
        ConstraintRules,
        "calculate_faculty_preference_score",
        unexpected_preference_scoring,
    )
    result = CPSATSolver(SolverConfig(timeout_seconds=3, use_hierarchical=False)).solve(
        sections=[{"id": "SYNTH-A", "name": "SYNTH-A", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": "SYNTH-A",
            "subject_id": "SYNTH101-L",
            "subject_code": "SYNTH101",
            "subject_type": "L",
            "faculty_name": "Dr Synthetic Instructor",
            "total_slots_needed": 1,
        }],
        rooms=[{"id": 1, "code": "SYNTH-R", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": 1, "day": "MON", "period": 3, "is_blocked": False}],
        faculty_subject_preferences={"Dr Synthetic Instructor": ["SYNTH101"]},
        warm_start_hints=[],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert result["entries"][0]["faculty"] == "Dr Synthetic Instructor"
