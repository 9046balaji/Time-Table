import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

from app.models.section_subject import SectionSubject


def test_section_subject_demand_bounds_are_database_constraints():
    table = SectionSubject.__table__
    checks = {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if getattr(constraint, "sqltext", None) is not None
    }

    expected = {
        "ck_section_subject_lecture_slots_bounds": "lecture_slots_needed BETWEEN 0 AND 168 AND lecture_slots_needed = CAST(lecture_slots_needed AS INTEGER)",
        "ck_section_subject_tutorial_slots_bounds": "tutorial_slots_needed BETWEEN 0 AND 168 AND tutorial_slots_needed = CAST(tutorial_slots_needed AS INTEGER)",
        "ck_section_subject_lab_slots_bounds": "lab_slots_needed BETWEEN 0 AND 168 AND lab_slots_needed = CAST(lab_slots_needed AS INTEGER)",
    }
    for name, expression in expected.items():
        assert checks[name] == expression

    for dialect in (postgresql.dialect(), sqlite.dialect()):
        ddl = str(CreateTable(table).compile(dialect=dialect))
        for name, expression in expected.items():
            assert name in ddl
            assert expression in ddl


@pytest.mark.parametrize("field", [
    "lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed",
])
def test_sqlite_constraints_reject_fractional_persisted_demand(field):
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(CreateTable(SectionSubject.__table__))
            values: dict[str, object] = {
                "id": 1,
                "created_at": "2026-12-02 00:00:00",
                "updated_at": "2026-12-02 00:00:00",
                "institution_id": 1,
                "section_id": 1,
                "subject_id": 1,
                "lecture_slots_needed": 1,
                "tutorial_slots_needed": 0,
                "lab_slots_needed": 0,
            }
            values[field] = 1.5
            columns = ", ".join(values)
            parameters = ", ".join(f":{key}" for key in values)
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    f"INSERT INTO section_subjects ({columns}) VALUES ({parameters})",
                    values,
                )
    finally:
        engine.dispose()
