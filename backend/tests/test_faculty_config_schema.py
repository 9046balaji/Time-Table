import pytest
from pydantic import ValidationError

from app.schemas.configure import FacultyCreate, FacultyUpdate
from app.schemas.faculty import FacultyCreate as ApiFacultyCreate, FacultyUpdate as ApiFacultyUpdate

pytestmark = pytest.mark.no_db


def _faculty_payload(schema, **overrides):
    values = {
        "name": "Schema boundary test",
        "designation": "Institution-defined rank",
        "relief_hours": 0,
        "max_hours_per_week": 16,
        "max_daily_classes": 5,
    }
    values.update(overrides)
    return schema(**values)


@pytest.mark.parametrize("schema", [FacultyCreate, ApiFacultyCreate])
@pytest.mark.parametrize("field", ["designation", "relief_hours", "max_hours_per_week", "max_daily_classes"])
def test_faculty_create_requires_institution_policy_fields(schema, field):
    values = {
        "name": "Configured Faculty",
        "designation": "Institution-defined rank",
        "relief_hours": 0,
        "max_hours_per_week": 23,
        "max_daily_classes": 6,
    }
    values.pop(field)

    with pytest.raises(ValidationError):
        schema(**values)


def test_faculty_availability_is_sorted_and_validated():
    faculty = FacultyCreate(
        name="Dr. Test Faculty",
        designation="Institution-defined rank",
        relief_hours=0,
        max_hours_per_week=23,
        max_daily_classes=6,
        availability={"MON": [16, 1, 4], "SUN": [16, 1], "SAT": []},
    )

    assert faculty.availability == {"MON": [1, 4, 16], "SUN": [1, 16], "SAT": []}


@pytest.mark.parametrize("schema", [FacultyCreate, ApiFacultyCreate])
def test_faculty_create_does_not_assume_fixed_period_availability(schema):
    assert _faculty_payload(schema).availability is None


@pytest.mark.parametrize(
    "availability",
    [
        {"MON": [0, 1]},
        {"MON": [1, 1]},
        {"TUE": [17]},
    ],
)
def test_faculty_availability_rejects_invalid_days_periods_and_duplicates(availability):
    with pytest.raises(ValidationError):
        FacultyCreate(
            name="Dr. Invalid Availability",
            designation="Institution-defined rank",
            relief_hours=0,
            max_hours_per_week=23,
            max_daily_classes=6,
            availability=availability,
        )


@pytest.mark.parametrize("schema", [FacultyCreate, FacultyUpdate, ApiFacultyCreate, ApiFacultyUpdate])
def test_all_faculty_write_schemas_round_trip_sunday_p9_to_p16_and_omitted_weekdays(schema):
    availability = {"SUN": list(range(9, 17))}
    result = _faculty_payload(schema, name="Faculty availability range", availability=availability)
    assert result.availability == availability
    assert "MON" not in result.availability


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("relief_hours", 21),
        ("max_hours_per_week", 61),
        ("max_daily_classes", 9),
    ],
)
def test_faculty_update_enforces_workload_bounds(field, value):
    with pytest.raises(ValidationError):
        FacultyUpdate(**{field: value})


@pytest.mark.parametrize("schema", [FacultyCreate, FacultyUpdate, ApiFacultyCreate, ApiFacultyUpdate])
@pytest.mark.parametrize("hours", [0, 61, 100])
def test_all_faculty_write_schemas_reject_out_of_range_weekly_hours(schema, hours):
    with pytest.raises(ValidationError):
        _faculty_payload(schema, max_hours_per_week=hours)


@pytest.mark.parametrize("schema", [FacultyCreate, FacultyUpdate, ApiFacultyCreate, ApiFacultyUpdate])
@pytest.mark.parametrize("hours", [1, 31, 60])
def test_all_faculty_write_schemas_accept_weekly_hour_boundaries(schema, hours):
    assert _faculty_payload(schema, max_hours_per_week=hours).max_hours_per_week == hours


@pytest.mark.parametrize("schema", [FacultyCreate, FacultyUpdate, ApiFacultyCreate, ApiFacultyUpdate])
@pytest.mark.parametrize("classes", [0, 9, 20])
def test_all_faculty_write_schemas_reject_out_of_range_daily_class_limits(schema, classes):
    with pytest.raises(ValidationError):
        _faculty_payload(schema, max_daily_classes=classes)
