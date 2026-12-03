"""Faculty availability persistence-to-solver regressions."""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.base import BaseModel
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.schemas.faculty import FacultyUpdate
from app.services.configure_service import ConfigureService
from app.services.faculty_availability import faculty_slot_state, faculty_slots_available
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
def test_wizard_availability_alias_rejects_conflicting_solver_equivalent_names():
    from app.api.v1.wizard_solve import _compile_faculty_availability

    equivalent = _compile_faculty_availability([
        (1, "Dr. Same Name", {"MON": [1, 2]}),
        (2, "Dr Same-Name", {"MON": [2, 1]}),
    ])
    assert set(equivalent) == {"Dr. Same Name", "Dr Same-Name"}

    # The schema canonicalizes period ordering and scoped shift casing.
    scoped_a = {
        "schema_version": 2,
        "global": {"MON": [1, 2, 3]},
        "scoped": {"101:MORNING": {"MON": [1, 2, 3]}},
    }
    scoped_b = {
        "schema_version": 2,
        "global": {"MON": [3, 2, 1]},
        "scoped": {"101:morning": {"MON": [3, 2, 1]}},
    }
    assert set(_compile_faculty_availability([
        (1, "Dr. Scoped", scoped_a),
        (2, "Dr Scoped", scoped_b),
    ])) == {"Dr. Scoped", "Dr Scoped"}

    # The solver strips punctuation before looking up faculty by name, so
    # these distinct labels still collide at the solver boundary.
    with pytest.raises(ValueError, match="availability is ambiguous"):
        _compile_faculty_availability([
            (1, "Dr. Same Name", {"MON": {"1": "UNAVAILABLE"}}),
            (2, "Dr Same-Name", {"MON": {"1": "DISCOURAGED"}}),
        ])


@pytest.mark.asyncio
async def test_saved_faculty_availability_is_reloaded_and_prunes_solver_slots():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            db.info["institution_id"] = 1
            institution = Institution(
                id=1,
                name="Availability Test College",
                short_name="AVAIL-TEST",
                working_days=["MON"],
                daily_periods=2,
                is_active=True,
            )
            department = Department(institution_id=1, code="TEST", name="Test Department")
            db.add_all([institution, department])
            await db.flush()
            faculty = Faculty(
                institution_id=1,
                dept_id=department.id,
                employee_id="AV-001",
                name="Synthetic Availability Faculty",
                availability=None,
            )
            db.add(faculty)
            await db.commit()

            service = ConfigureService(db)
            await service.update_faculty(
                faculty.id,
                FacultyUpdate(availability={"MON": [2]}),
            )
            reloaded = await service.list_faculty()
            persisted_availability = next(row for row in reloaded if row.id == faculty.id).availability

            result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
                sections=[{"id": "II AVAIL-A", "name": "II AVAIL-A", "year_level": 2, "student_count": 20}],
                section_subjects=[{
                    "section_id": "II AVAIL-A",
                    "subject_id": "availability-course",
                    "subject_code": "AVAIL101",
                    "subject_type": "L",
                    "total_slots_needed": 1,
                    "faculty_name": faculty.name,
                }],
                rooms=[{"id": 1, "code": "ROOM-01", "room_type": "classroom", "capacity": 30}],
                time_slots=[
                    {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
                    {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
                ],
                faculty_availability={faculty.name: persisted_availability},
            )

            assert persisted_availability == {"MON": [2]}
            assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
            assert len(result["entries"]) == 1
            assert result["entries"][0]["day"] == "MON"
            assert result["entries"][0]["period"] == 2
            component = result["solver_diagnostics"]["domain"]["components"][
                "II AVAIL-A|availability-course|L"
            ]
            assert component["slot_exclusions"]["faculty_availability"] > 0
    finally:
        await engine.dispose()


@pytest.mark.no_db
@pytest.mark.parametrize("availability", [None, {}])
def test_null_or_empty_faculty_availability_preserves_unrestricted_legacy_behavior(availability):
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": "II LEGACY-A", "name": "II LEGACY-A", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": "II LEGACY-A",
            "subject_id": "legacy-course",
            "subject_code": "LEGACY101",
            "subject_type": "L",
            "total_slots_needed": 1,
            "faculty_name": "Legacy Availability Faculty",
        }],
        rooms=[{"id": 1, "code": "ROOM-01", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
        faculty_availability={"Legacy Availability Faculty": availability},
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 1
    assert result["entries"][0]["period"] == 1


@pytest.mark.no_db
def test_period_state_policy_hard_blocks_unavailable_and_scores_preferred_slots():
    faculty = "Stateful Availability Faculty"
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5, use_hierarchical=False,
        objective_weights={"weight_faculty_availability_preference": 100},
    )).solve(
        sections=[{"id": "II STATE-A", "name": "II STATE-A", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": "II STATE-A", "subject_id": "state-course", "subject_code": "STATE101",
            "subject_type": "L", "total_slots_needed": 1, "faculty_name": faculty,
        }],
        rooms=[{"id": 1, "code": "ROOM-01", "room_type": "classroom", "capacity": 30}],
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
            {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        ],
        faculty_availability={faculty: {"MON": {"1": "UNAVAILABLE", "2": "PREFERRED", "3": "DISCOURAGED"}}},
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 1
    assert result["entries"][0]["period"] == 2


def test_faculty_availability_schema_keeps_legacy_lists_and_validates_state_maps():
    assert FacultyUpdate(availability={"MON": [1, 2]}).availability == {"MON": [1, 2]}
    assert FacultyUpdate(availability={"MON": {"2": "preferred", "3": "AVAILABLE"}}).availability == {
        "MON": {"2": "PREFERRED"}
    }
    with pytest.raises(ValueError, match="Availability state"):
        FacultyUpdate(availability={"MON": {"2": "MAYBE"}})


def test_scoped_faculty_availability_schema_and_calendar_selection():
    policy = FacultyUpdate(availability={
        "schema_version": 2,
        "global": {"MON": {"1": "DISCOURAGED"}},
        "scoped": {
            "101:MORNING": {"MON": {"1": "UNAVAILABLE", "2": "PREFERRED"}},
            "202:EVENING": {"MON": {"1": "PREFERRED", "3": "UNAVAILABLE"}},
        },
    }).availability

    assert faculty_slot_state(policy, "MON", 1, 101, "MORNING") == "UNAVAILABLE"
    assert faculty_slot_state(policy, "MON", 2, 101, "MORNING") == "PREFERRED"
    assert faculty_slot_state(policy, "MON", 1, 202, "EVENING") == "PREFERRED"
    assert faculty_slot_state(policy, "MON", 1, 303, "NIGHT") == "DISCOURAGED"
    assert not faculty_slots_available(policy, "MON", [1], 101, "MORNING")
    with pytest.raises(ValueError, match="scope key"):
        FacultyUpdate(availability={
            "schema_version": 2,
            "global": {},
            "scoped": {"101": {"MON": [1]}},
        })


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("academic_year_id", "shift_code", "expected_period"),
    [(101, "MORNING", 2), (202, "EVENING", 1)],
)
def test_solver_applies_matching_year_shift_availability_scope(
    academic_year_id, shift_code, expected_period
):
    faculty = "Scoped Availability Faculty"
    result = CPSATSolver(SolverConfig(
        timeout_seconds=5,
        use_hierarchical=False,
        objective_weights={"weight_faculty_availability_preference": 100},
    )).solve(
        sections=[{
            "id": f"SECTION-{academic_year_id}",
            "name": f"II SCOPE-{academic_year_id}-A",
            "year_level": 2,
            "academic_year_id": academic_year_id,
            "shift_code": shift_code,
            "student_count": 20,
        }],
        section_subjects=[{
            "section_id": f"SECTION-{academic_year_id}",
            "subject_id": f"course-{academic_year_id}",
            "subject_code": "SCOPE101",
            "subject_type": "L",
            "total_slots_needed": 1,
            "faculty_name": faculty,
        }],
        rooms=[{"id": 1, "code": "ROOM-01", "room_type": "classroom", "capacity": 30}],
        time_slots=[
            {"id": f"{shift_code}_MON_1", "day": "MON", "period": 1,
             "shift_id": shift_code, "is_blocked": False},
            {"id": f"{shift_code}_MON_2", "day": "MON", "period": 2,
             "shift_id": shift_code, "is_blocked": False},
            {"id": f"{shift_code}_MON_3", "day": "MON", "period": 3,
             "shift_id": shift_code, "is_blocked": False},
        ],
        faculty_availability={faculty: {
            "schema_version": 2,
            "global": {"MON": {"1": "DISCOURAGED", "2": "DISCOURAGED"}},
            "scoped": {
                "101:MORNING": {"MON": {"1": "UNAVAILABLE", "2": "PREFERRED"}},
                "202:EVENING": {"MON": {"1": "PREFERRED", "2": "UNAVAILABLE"}},
            },
        }},
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 1
    assert result["entries"][0]["period"] == expected_period


@pytest.mark.no_db
def test_substitute_ranking_uses_version_year_and_shift_availability(monkeypatch):
    from app.services import substitute_dispatcher
    from app.services.substitute_dispatcher import SubstituteDispatcher

    monkeypatch.setattr(substitute_dispatcher, "match_subject", lambda _requested, _taught: ("EXACT", ["CS101"]))
    faculty = [{
        "id": 91,
        "name": "Candidate",
        "designation": "Assistant Professor",
        "max_hours_per_week": 16,
        "max_daily_classes": 5,
        "relief_hours": 0,
        "availability": {
            "schema_version": 2,
            "global": {},
            "scoped": {"101:MORNING": {"MON": {"1": "UNAVAILABLE"}}},
        },
    }]

    def rank(year_id, shift_code):
        return SubstituteDispatcher.rank_substitute_candidates(
            all_faculty=faculty,
            impacted_faculty_name="Absent",
            subject_name_or_code="CS101",
            day="MON",
            target_period=1,
            faculty_weekly_hours={},
            faculty_daily_hours={},
            faculty_taught_subjects={"candidate": {"CS101"}},
            academic_year_id=year_id,
            shift_code=shift_code,
        )[0]

    assert rank(101, "MORNING")["is_eligible"] is False
    assert rank(202, "EVENING")["is_eligible"] is True
