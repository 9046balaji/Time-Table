from pathlib import Path
import importlib.util

import pytest
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex

from app.models.time_slot import TimeSlot


@pytest.mark.no_db
def test_global_time_slot_index_includes_shift_and_preserves_legacy_scope():
    index = next(
        index for index in TimeSlot.__table__.indexes
        if index.name == "uq_time_slots_tenant_scope"
    )

    assert [column.name for column in index.columns] == [
        "institution_id", "shift_code", "day", "period",
    ]
    predicate = str(index.dialect_options["sqlite"]["where"]).lower()
    assert "academic_year_id is null" in predicate
    assert "period is not null" in predicate


@pytest.mark.no_db
def test_year_shift_coordinate_index_rejects_duplicate_period_coordinates():
    index = next(
        index for index in TimeSlot.__table__.indexes
        if index.name == "uq_time_slots_year_shift_coordinate"
    )

    assert [column.name for column in index.columns] == [
        "institution_id", "academic_year_id", "shift_code", "day", "period",
    ]
    for dialect in (postgresql.dialect(), sqlite.dialect()):
        ddl = str(CreateIndex(index).compile(dialect=dialect))
        assert "UNIQUE INDEX" in ddl.upper()
        assert "start_time" not in ddl
        assert "end_time" not in ddl
        assert "academic_year_id IS NOT NULL" in ddl
        assert "period IS NOT NULL" in ddl


@pytest.mark.no_db
def test_year_shift_coordinate_migration_preflights_duplicates_before_ddl(monkeypatch):
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "20261202_timeslot_period_coordinate_uq.py"
    )
    spec = importlib.util.spec_from_file_location("timeslot_period_coordinate_uq", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "20261202_faculty_competencies"

    class EmptyRows:
        def mappings(self):
            return self

        def all(self):
            return []

    class Bind:
        def execute(self, statement):
            assert "GROUP BY institution_id, academic_year_id, shift_code, day, period" in str(statement)
            return EmptyRows()

    actions = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: Bind())
    monkeypatch.setattr(migration.op, "drop_index", lambda *args, **kwargs: actions.append(("drop", args, kwargs)))
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: actions.append(("create", args, kwargs)))

    migration.upgrade()

    assert [action[0] for action in actions] == ["drop", "create"]
    assert actions[1][1][2] == ["institution_id", "academic_year_id", "shift_code", "day", "period"]


@pytest.mark.no_db
def test_year_shift_coordinate_migration_stops_before_ddl_when_duplicates_exist(monkeypatch):
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "20261202_timeslot_period_coordinate_uq.py"
    )
    spec = importlib.util.spec_from_file_location("timeslot_period_coordinate_uq_duplicate", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    class DuplicateRows:
        def mappings(self):
            return self

        def all(self):
            return [{
                "institution_id": 4, "academic_year_id": 2027,
                "shift_code": "MORNING", "day": "MON", "period": 1,
                "row_ids": [11, 12],
            }]

    class Bind:
        def execute(self, _statement):
            return DuplicateRows()

    actions = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: Bind())
    monkeypatch.setattr(migration.op, "drop_index", lambda *args, **kwargs: actions.append("drop"))
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: actions.append("create"))

    with pytest.raises(RuntimeError, match="share institution/year/shift/day/period"):
        migration.upgrade()

    assert actions == []


@pytest.mark.no_db
def test_shift_index_migration_is_forward_only_from_current_calendar_head():
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "20261202_timeslot_shift_uq.py"
    )
    source = migration_path.read_text(encoding="utf-8")

    assert 'revision: str = "20261202_timeslot_shift_uq"' in source
    assert 'down_revision: Union[str, Sequence[str], None] = "20261201_cal_delete_guard"' in source
    assert "ON time_slots (institution_id, shift_code, day, period)" in source
    assert "GROUP BY institution_id, day, period" in source
