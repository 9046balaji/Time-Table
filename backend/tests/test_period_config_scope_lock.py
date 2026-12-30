from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.services.period_config_scope_lock import lock_period_config_scope
from app.schemas.multi_campus import CalendarShiftCreate, CalendarShiftUpdate
from app.schemas.institutional_configure import TimeSlotCreate, TimeSlotUpdate
from app.services import institutional_configure_service as institutional_service_module
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.services import seed_service as seed_service_module
from app.services.seed_service import SeedService
from app.services import multi_campus_timegrid_service as timegrid_service_module
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_period_config_scope_lock_uses_tenant_year_shift_key_on_postgres():
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=AsyncMock(),
    )

    await lock_period_config_scope(db, 7, 23, " regular ")

    db.execute.assert_awaited_once()
    statement, params = db.execute.await_args.args
    assert "pg_advisory_xact_lock(hashtextextended(:resource_key, 0))" in str(statement)
    assert params == {"resource_key": "period-config-scope:7:23:REGULAR"}


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_period_config_scope_lock_namespaces_global_calendar():
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=AsyncMock(),
    )

    await lock_period_config_scope(db, 7, None, "evening")

    statement, params = db.execute.await_args.args
    assert "pg_advisory_xact_lock(hashtextextended(:resource_key, 0))" in str(statement)
    assert params == {"resource_key": "period-config-scope:7:global:EVENING"}


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_period_config_scope_lock_is_noop_on_sqlite():
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(),
    )

    await lock_period_config_scope(db, 7, 23, "REGULAR")

    db.execute.assert_not_awaited()


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_create_shift_takes_scope_lock_before_duplicate_lookup(monkeypatch):
    order = []

    async def acquire_lock(_db, institution_id, academic_year_id, shift_id):
        order.append(("lock", institution_id, academic_year_id, shift_id))

    monkeypatch.setattr(timegrid_service_module, "lock_period_config_scope", acquire_lock)
    duplicate_result = SimpleNamespace(scalar_one_or_none=lambda: None)

    async def execute(_statement):
        order.append(("duplicate_lookup",))
        return duplicate_result

    async def validate_year(year_id):
        order.append(("validate_year", year_id))

    db = SimpleNamespace(
        execute=AsyncMock(side_effect=execute),
        add=Mock(side_effect=lambda _row: order.append(("add",))),
        commit=AsyncMock(side_effect=lambda: order.append(("commit",))),
        refresh=AsyncMock(side_effect=lambda _row: order.append(("refresh",))),
    )
    service = MultiCampusTimeGridService(db, institution_id=7)
    service._validate_academic_year = AsyncMock(side_effect=validate_year)

    await service.create_shift(CalendarShiftCreate(
        academic_year_id=23, code=" morning ", name="Morning",
    ))

    assert order[:3] == [
        ("validate_year", 23),
        ("lock", 7, 23, "MORNING"),
        ("duplicate_lookup",),
    ]
    assert order[-2:] == [("commit",), ("refresh",)]


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_update_shift_reloads_under_scope_lock_before_mutation(monkeypatch):
    order = []
    row = SimpleNamespace(
        id=41,
        academic_year_id=23,
        code="REGULAR",
        is_default=False,
        is_active=True,
        name="Regular",
    )

    async def acquire_lock(_db, institution_id, academic_year_id, shift_id):
        order.append(("lock", institution_id, academic_year_id, shift_id))

    monkeypatch.setattr(timegrid_service_module, "lock_period_config_scope", acquire_lock)

    class Result:
        def __init__(self, value, label):
            self.value = value
            self.label = label

        def scalar_one_or_none(self):
            order.append((self.label,))
            return self.value

    results = [Result(row, "initial_lookup"), Result(row, "locked_reload")]

    async def execute(_statement):
        return results.pop(0)

    db = SimpleNamespace(
        execute=AsyncMock(side_effect=execute),
        commit=AsyncMock(side_effect=lambda: order.append(("commit",))),
        refresh=AsyncMock(side_effect=lambda _row: order.append(("refresh",))),
    )
    service = MultiCampusTimeGridService(db, institution_id=7)

    updated = await service.update_shift(41, CalendarShiftUpdate(name="Regular Day"))

    assert updated is row
    assert row.name == "Regular Day"
    assert order[:3] == [
        ("initial_lookup",),
        ("lock", 7, 23, "REGULAR"),
        ("locked_reload",),
    ]
    assert order[-2:] == [("commit",), ("refresh",)]


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_time_slot_create_takes_scope_lock_before_validation(monkeypatch):
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    order = []

    async def acquire_lock(_db, institution_id, academic_year_id, shift_id):
        order.append(("lock", institution_id, academic_year_id, shift_id))

    monkeypatch.setattr(institutional_service_module, "lock_period_config_scope", acquire_lock)
    db = SimpleNamespace(
        info={"institution_id": 17},
        add=lambda row: order.append(("add", row)),
        refresh=AsyncMock(side_effect=lambda row: setattr(row, "id", 31)),
    )
    service = InstitutionalConfigureService(db)

    async def validate(values):
        order.append(("validate",))
        return values

    service._validate_time_slot = validate
    service._commit = AsyncMock(side_effect=lambda *_args: order.append(("commit",)))

    tenant_token = set_current_institution_id(17)
    try:
        await service.create_time_slot(TimeSlotCreate(
            academic_year_id=None,
            shift_code="morning",
            day="MON",
            period=None,
            slot_label="TEA BREAK",
            start_time="09:55",
            end_time="10:10",
            is_blocked=True,
        ))
    finally:
        reset_current_institution_id(tenant_token)

    assert order[0] == ("lock", 17, None, "MORNING")
    assert order[1] == ("validate",)
    assert order[-1] == ("commit",)


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_time_slot_update_locks_old_and_target_scopes_in_stable_order(monkeypatch):
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    order = []

    async def acquire_lock(_db, institution_id, academic_year_id, shift_id):
        order.append(("lock", institution_id, academic_year_id, shift_id))

    monkeypatch.setattr(institutional_service_module, "lock_period_config_scope", acquire_lock)
    row = SimpleNamespace(
        id=41,
        institution_id=17,
        academic_year_id=None,
        shift_code="REGULAR",
        day="MON",
        period=None,
        slot_label="TEA BREAK",
        start_time=time(9, 55),
        end_time=time(10, 10),
        coordinate_span=1,
        is_blocked=True,
    )

    class Result:
        def __init__(self, row=None, count=None):
            self.row = row
            self.count = count

        def scalar_one_or_none(self):
            return self.row

        def scalar(self):
            return self.count

    db = SimpleNamespace(
        info={"institution_id": 17},
        execute=AsyncMock(side_effect=[Result(row=row), Result(count=0)]),
        refresh=AsyncMock(),
    )
    service = InstitutionalConfigureService(db)

    async def validate(values, row_id=None):
        order.append(("validate", row_id))
        return values

    service._validate_time_slot = validate
    service._commit = AsyncMock(side_effect=lambda *_args: order.append(("commit",)))

    tenant_token = set_current_institution_id(17)
    try:
        await service.update_time_slot(41, TimeSlotUpdate(
            academic_year_id=23,
            shift_code="morning",
        ))
    finally:
        reset_current_institution_id(tenant_token)

    assert order[:3] == [
        ("lock", 17, None, "REGULAR"),
        ("lock", 17, 23, "MORNING"),
        ("validate", 41),
    ]
    assert order[-1] == ("commit",)


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_seed_default_time_slots_locks_before_existing_scope_read(monkeypatch):
    order = []

    async def acquire_lock(_db, institution_id, academic_year_id, shift_id):
        order.append(("lock", institution_id, academic_year_id, shift_id))

    class Result:
        def scalars(self):
            return self

        def all(self):
            return [SimpleNamespace(day="MON", period=1, id=25)]

    async def execute(_statement):
        order.append(("read",))
        return Result()

    monkeypatch.setattr(seed_service_module, "lock_period_config_scope", acquire_lock)
    db = SimpleNamespace(execute=AsyncMock(side_effect=execute))

    slot_map = await SeedService._ensure_default_time_slots(db, 17)

    assert order == [
        ("lock", 17, None, "REGULAR"),
        ("read",),
    ]
    assert slot_map == {("MON", 1): 25}
