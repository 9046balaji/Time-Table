from copy import deepcopy
from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.exceptions import CapacityExceededException, ConflictException
from app.models.section import Section
from app.schemas.configure import FacultyUpdate, RoomUpdate, SectionCreate, SectionSubjectCloneRequest, SectionSubjectMapRequest
from app.services.configure_service import ConfigureService
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.api.v1.configure import get_configure_service, router as configure_router
from main import app
from app.services.seed_service import SeedService
from app.schemas.institutional_configure import (
    DepartmentUpdate, BranchUpdate, AcademicYearUpdate, CombinedCohortUpdate, InstitutionalSlotLockUpdate,
    CombinedCohortCreate,
    CombinedCohortResponse,
    TimeSlotCreate,
    TimeSlotResponse,
    TimeSlotUpdate,
)

pytestmark = pytest.mark.no_db


def test_incomplete_legacy_cohort_is_readable_but_not_creatable():
    from pydantic import ValidationError
    record = {"id": 1, "code": "LEGACY", "primary_section_name": "II AI-A",
              "secondary_section_names": [], "subject_code": "AI101"}
    assert CombinedCohortResponse.model_validate(record).secondary_section_names == []
    with pytest.raises(ValidationError):
        CombinedCohortCreate.model_validate(record)


@pytest.mark.parametrize("schema,field", [
    (DepartmentUpdate, "name"), (BranchUpdate, "code"),
    (AcademicYearUpdate, "year"), (CombinedCohortUpdate, "secondary_section_names"),
    (InstitutionalSlotLockUpdate, "period"), (TimeSlotUpdate, "start_time"),
    (FacultyUpdate, "name"), (RoomUpdate, "capacity"),
])
def test_institutional_updates_reject_explicit_null_required_values(schema, field):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        schema.model_validate({field: None})


class _QueryResult:
    def __init__(self, scalar_value=0, scalar_one_or_none_value=None, rows=None):
        self._scalar_value = scalar_value
        self._scalar_one_or_none_value = scalar_one_or_none_value
        self._rows = rows or []

    def scalar(self):
        return self._scalar_value

    def scalar_one_or_none(self):
        return self._scalar_one_or_none_value

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


def _service_with_db():
    db = SimpleNamespace(
        execute=AsyncMock(),
        get=AsyncMock(),
        commit=AsyncMock(),
        rollback=AsyncMock(),
        refresh=AsyncMock(),
        add=Mock(),
        add_all=Mock(),
    )
    return ConfigureService(db), db


@pytest.mark.asyncio
async def test_startup_seeding_preserves_partial_user_master_data_and_history():
    db = SimpleNamespace(execute=AsyncMock(return_value=_QueryResult(scalar_value=1)), commit=AsyncMock())
    assert await SeedService.auto_seed_if_empty(db) is False
    db.commit.assert_not_awaited()
    assert all("DELETE" not in str(call.args[0]).upper() for call in db.execute.await_args_list)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_delete_subject_blocks_referenced_curriculum_course():
    service, db = _service_with_db()
    service.subject_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=41))
    db.execute.side_effect = [
        _QueryResult(scalar_value=2),
        _QueryResult(scalar_value=3),
    ]
    service.subject_repo.delete = AsyncMock()

    with pytest.raises(ConflictException, match="2 section curriculum assignment"):
        await service.delete_subject(41)

    service.subject_repo.delete.assert_not_awaited()
    assert db.execute.await_count == 2


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_delete_section_blocks_timetable_and_curriculum_cascades():
    service, db = _service_with_db()
    service.section_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(name="II AIML-A")
    )
    db.execute.side_effect = [
        _QueryResult(scalar_value=8),
        _QueryResult(scalar_value=40),
        _QueryResult(scalar_value=0),
        _QueryResult(rows=[]),
        _QueryResult(scalar_value=0),
        _QueryResult(rows=[]),
    ]
    service.section_repo.delete = AsyncMock()

    with pytest.raises(ConflictException, match="8 curriculum assignment"):
        await service.delete_section(7)

    service.section_repo.delete.assert_not_awaited()
    assert db.execute.await_count == 6


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_create_section_respects_explicit_branch_and_year():
    service, db = _service_with_db()
    db.get.return_value = SimpleNamespace(id=1)
    db.execute.return_value = _QueryResult(scalar_one_or_none_value=None)
    service.section_repo.get_by_name = AsyncMock(return_value=None)
    created = Section(
        id=9,
        name="III DS-B",
        label="B",
        branch_id=2,
        year_level=4,
        academic_year_id=1,
        strength=60,
        is_active=True,
    )
    service.section_repo.create = AsyncMock(return_value=created)
    service._invalidate_entity_caches = AsyncMock()

    payload = SectionCreate(
        name="III DS-B",
        label="B",
        branch_id=2,
        year_level=4,
        academic_year_id=1,
        strength=60,
    )
    await service.create_section(payload)

    assert service.section_repo.create.await_args is not None
    submitted = service.section_repo.create.await_args.args[0]
    assert submitted["branch_id"] == 2
    assert submitted["year_level"] == 4


@pytest.mark.parametrize(
    "missing_field",
    ["branch_id", "year_level", "label", "name", "strength", "academic_year_id"],
)
def test_section_create_requires_institution_owned_identity_and_strength(missing_field):
    from pydantic import ValidationError

    payload = {
        "branch_id": 1,
        "year_level": 2,
        "label": "A",
        "name": "Year 2 Computing-A",
        "strength": 42,
        "academic_year_id": 3,
    }
    del payload[missing_field]

    with pytest.raises(ValidationError):
        SectionCreate.model_validate(payload)


def test_section_configure_accepts_positive_institution_year_levels():
    from app.schemas.configure import SectionResponse, SectionUpdate

    payload = {
        "branch_id": 1,
        "year_level": 5,
        "label": "A",
        "name": "Year V Computing-A",
        "strength": 42,
        "academic_year_id": 3,
    }
    assert SectionCreate.model_validate(payload).year_level == 5
    assert SectionUpdate.model_validate({"year_level": 5}).year_level == 5
    assert SectionCreate.model_validate({**payload, "year_level": 9}).year_level == 9
    assert SectionUpdate.model_validate({"year_level": 9}).year_level == 9
    assert SectionCreate.model_validate({**payload, "year_level": 12, "strength": 250}).strength == 250
    assert SectionUpdate.model_validate({"year_level": 12, "strength": 250}).strength == 250
    assert SectionResponse.model_validate({"id": 17, **{**payload, "year_level": 12, "strength": 250}}).year_level == 12


@pytest.mark.parametrize("field", ["name", "label"])
def test_section_create_rejects_blank_name_and_label(field):
    from pydantic import ValidationError

    payload = {
        "branch_id": 1,
        "year_level": 2,
        "label": "A",
        "name": "Year 2 Computing-A",
        "strength": 42,
        "academic_year_id": 3,
    }
    payload[field] = "   "
    with pytest.raises(ValidationError):
        SectionCreate.model_validate(payload)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_unsupported_settings_write_does_not_update_process_cache(monkeypatch):
    initial_cache = deepcopy(ConfigureService._SETTINGS_CACHE_BY_TENANT)
    monkeypatch.setattr(ConfigureService, "_SETTINGS_CACHE_BY_TENANT", deepcopy(initial_cache))
    service, db = _service_with_db()

    with pytest.raises(ValueError, match="Unsupported system settings categories: academic_policies"):
        await service.save_system_settings({"academic_policies": {"max_asst_prof_hours": 19}})

    assert ConfigureService._SETTINGS_CACHE_BY_TENANT == initial_cache
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_system_settings_fail_closed_without_authenticated_tenant(monkeypatch):
    service, db = _service_with_db()
    monkeypatch.setattr("app.services.configure_service.current_institution_id", lambda: None)

    with pytest.raises(ValueError, match="authenticated institution context"):
        await service.get_system_settings()
    with pytest.raises(ValueError, match="authenticated institution context"):
        await service.save_system_settings({"profile": {"name": "Coordinator"}})
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_settings_read_errors_are_not_returned_as_successful_defaults():
    service, db = _service_with_db()
    db.execute.side_effect = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError, match="database unavailable"):
        await service.get_system_settings()

    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_assignment_demand_above_unapproved_section_quota_can_be_saved():
    service, db = _service_with_db()
    service.section_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=7, year_level=2, institution_id=1))
    db.get.return_value = SimpleNamespace(id=21, institution_id=1)
    db.execute.side_effect = [
        _QueryResult(rows=[SimpleNamespace(
        lecture_slots_needed=30,
        tutorial_slots_needed=3,
        lab_slots_needed=2,
        )]),
        _QueryResult(scalar_one_or_none_value=None),
    ]
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
    db.refresh = AsyncMock(side_effect=lambda assignment: setattr(assignment, "id", 90))
    service._invalidate_entity_caches = AsyncMock()
    payload = SectionSubjectMapRequest(
        section_id=7,
        subject_id=21,
        lecture_slots_needed=4,
        tutorial_slots_needed=0,
        lab_slots_needed=0,
    )

    result = await service.batch_assign_section_subject(payload)

    assert result.id == 90
    assert result.total_slots == 4
    db.commit.assert_awaited_once()


def test_assignment_request_can_round_trip_legacy_practical_override():
    payload = SectionSubjectMapRequest(
        section_id=7,
        subject_id=21,
        lecture_slots_needed=0,
        tutorial_slots_needed=0,
        lab_slots_needed=4,
        lab_consecutive_override=3,
    )
    assert payload.lab_consecutive_override == 3


@pytest.mark.asyncio
async def test_assignment_update_preserves_unchanged_legacy_practical_override():
    service, db = _service_with_db()
    section = SimpleNamespace(id=7, year_level=2, institution_id=1)
    assignment = SimpleNamespace(
        id=55,
        section_id=7,
        subject_id=21,
        lecture_faculty_id=None,
        tutorial_faculty_id=None,
        lab_lead_faculty_id=None,
        lab_co_faculty_ids=[],
        lecture_slots_needed=0,
        tutorial_slots_needed=0,
        lab_slots_needed=4,
        lab_consecutive_override=3,
        updated_at=None,
    )
    service.section_repo.get_by_id = AsyncMock(return_value=section)
    db.get.return_value = SimpleNamespace(id=21, institution_id=1)
    db.execute.side_effect = [
        _QueryResult(scalar_one_or_none_value=assignment),
    ]
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
    service._validate_continuous_calendar_capacity = AsyncMock()
    service._invalidate_entity_caches = AsyncMock()
    payload = SectionSubjectMapRequest(
        section_id=7,
        subject_id=21,
        lecture_slots_needed=0,
        tutorial_slots_needed=0,
        lab_slots_needed=4,
        lab_consecutive_override=3,
    )

    result = await service.batch_assign_section_subject(payload)

    assert assignment.lab_consecutive_override == 3
    assert result.lab_consecutive_override == 3
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_assignment_update_cannot_change_override_to_legacy_value():
    service, db = _service_with_db()
    service.section_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(year_level=2, institution_id=1))
    db.get.return_value = SimpleNamespace(id=21, institution_id=1)
    assignment = SimpleNamespace(lab_consecutive_override=2)
    db.execute.side_effect = [
        _QueryResult(scalar_value=None),
        _QueryResult(scalar_one_or_none_value=assignment),
    ]
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
    service._validate_continuous_calendar_capacity = AsyncMock()
    payload = SectionSubjectMapRequest(
        section_id=7,
        subject_id=21,
        lecture_slots_needed=0,
        tutorial_slots_needed=0,
        lab_slots_needed=4,
        lab_consecutive_override=3,
    )

    with pytest.raises(ConflictException, match="legacy values"):
        await service.batch_assign_section_subject(payload)

    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_assignment_listing_returns_database_empty_state_without_seed_rows():
    service, db = _service_with_db()
    db.execute.side_effect = [_QueryResult(scalar_value=0)]

    assignments = await service.list_assignments()

    assert assignments == []
    assert db.execute.await_count == 1


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_master_entity_lists_return_database_empty_state_without_seed_rows():
    service, _ = _service_with_db()
    service.faculty_repo.count = AsyncMock(return_value=0)
    service.room_repo.count = AsyncMock(return_value=0)
    service.subject_repo.count = AsyncMock(return_value=0)
    service.section_repo.count = AsyncMock(return_value=0)

    assert await service.list_faculty() == []
    assert await service.list_rooms() == []
    assert await service.list_subjects() == []
    assert await service.list_sections() == []


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_room_utilization_counts_unique_occupied_period_rows_not_session_spans():
    service, db = _service_with_db()
    room = SimpleNamespace(
        id=1, code="NB-617", dept_id=1, room_type="classroom", capacity=60,
        floor="6", block="U-Block", gpu_capable=False, is_available=True,
        aliases=[], occupied_slots=0, session_count=0, utilization_pct=0,
    )
    service.room_repo.count = AsyncMock(return_value=1)
    service.room_repo.find_by_filters = AsyncMock(return_value=[room])
    service._resolve_version_id = AsyncMock(return_value=46)
    db.execute.side_effect = [
        _QueryResult(rows=[SimpleNamespace(room_id=1, session_count=49, occupied_periods=46)]),
        _QueryResult(scalar_one_or_none_value=None),
        _QueryResult(scalar_value=48),
    ]

    result = await service.list_rooms(version_id=46)

    query = str(db.execute.await_args_list[0].args[0])
    assert "COUNT(DISTINCT time_slot_id)" in query
    assert "SUM(COALESCE(span_periods" not in query
    assert result[0].session_count == 49
    assert result[0].occupied_slots == 46
    assert result[0].utilization_pct == 95.8


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_clone_section_curriculum_copies_all_rows_without_year_based_weekly_cap():
    service, db = _service_with_db()
    db.info = {"institution_id": 7}
    service.section_repo.get_by_id = AsyncMock(side_effect=[
        SimpleNamespace(id=1, branch_id=3, year_level=2),
        SimpleNamespace(id=2, branch_id=3, year_level=2),
    ])
    source_row = SimpleNamespace(
        subject_id=9,
        lecture_slots_needed=40,
        tutorial_slots_needed=10,
        lab_slots_needed=0,
        lecture_faculty_id=11,
        tutorial_faculty_id=None,
        lab_lead_faculty_id=None,
        lab_co_faculty_ids=[],
        lab_consecutive_override=None,
    )
    db.execute.side_effect = [_QueryResult(rows=[source_row]), _QueryResult(scalar_value=0)]
    service._invalidate_entity_caches = AsyncMock()

    result = await service.clone_section_subject_assignments(SectionSubjectCloneRequest(
        source_section_id=1,
        target_section_id=2,
    ))

    assert result.copied_assignments == 1
    assert result.total_slots == 50
    db.add_all.assert_called_once()
    assert db.add_all.call_args.args[0][0].institution_id == 7
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.no_db
@pytest.mark.parametrize("source,target", [
    (SimpleNamespace(id=1, branch_id=3, year_level=2), SimpleNamespace(id=2, branch_id=4, year_level=2)),
    (SimpleNamespace(id=1, branch_id=3, year_level=2), SimpleNamespace(id=2, branch_id=3, year_level=3)),
])
async def test_clone_section_curriculum_rejects_different_branch_or_year(source, target):
    service, db = _service_with_db()
    service.section_repo.get_by_id = AsyncMock(side_effect=[source, target])

    with pytest.raises(ConflictException, match="same branch and year level"):
        await service.clone_section_subject_assignments(SectionSubjectCloneRequest(
            source_section_id=source.id,
            target_section_id=target.id,
        ))

    db.execute.assert_not_awaited()
    db.add_all.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_delete_section_curriculum_mapping_blocks_historical_timetable_references():
    assignment = SimpleNamespace(id=12, section_id=7, subject_id=21)
    db = SimpleNamespace(
        get=AsyncMock(return_value=assignment),
        execute=AsyncMock(return_value=_QueryResult(scalar_value=3)),
        delete=AsyncMock(),
        commit=AsyncMock(),
    )
    service = ConfigureService(db)

    with pytest.raises(ConflictException, match="3 timetable entries"):
        await service.delete_section_subject_assignment(12)

    db.delete.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_delete_unreferenced_section_curriculum_mapping_commits_and_invalidates(monkeypatch):
    assignment = SimpleNamespace(id=12, section_id=7, subject_id=21)
    db = SimpleNamespace(
        get=AsyncMock(return_value=assignment),
        execute=AsyncMock(return_value=_QueryResult(scalar_value=0)),
        delete=AsyncMock(),
        commit=AsyncMock(),
    )
    service = ConfigureService(db)
    invalidate = AsyncMock()
    monkeypatch.setattr(ConfigureService, "_invalidate_entity_caches", invalidate)

    await service.delete_section_subject_assignment(12)

    db.delete.assert_awaited_once_with(assignment)
    db.commit.assert_awaited_once()
    assert [call.args[0] for call in invalidate.await_args_list] == ["sections", "subjects"]


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_assignment_delete_api_uses_the_registered_configuration_route(async_db_session, monkeypatch):
    service = SimpleNamespace(delete_section_subject_assignment=AsyncMock())
    app.dependency_overrides[get_configure_service] = lambda: service
    from app.core.database import get_auth_db
    from app.core.redis_cache import RedisCacheManager
    from app.core.security import hash_password
    from app.models.user import User

    async_db_session.add(User(
        institution_id=1,
        email="phase12-test-admin@vfstr.test",
        password_hash=hash_password("RouteFixtureOnly-NotUsedForLogin-2026!"),
        role="INSTITUTION_ADMIN",
        is_active=True,
    ))
    await async_db_session.flush()

    async def fixture_auth_db():
        yield async_db_session

    class SharedTestRedis:
        values = {}

        async def get(self, key):
            return self.values.get(key)

        async def set(self, key, value, ex=None):
            self.values[key] = value
            return True

    monkeypatch.setattr(
        RedisCacheManager, "get_client", staticmethod(lambda: SharedTestRedis())
    )
    app.dependency_overrides[get_auth_db] = fixture_auth_db
    try:
        from app.api.v1.auth import _verify_and_issue_token
        token = _verify_and_issue_token("phase12-test-admin@vfstr.test", 1, "INSTITUTION_ADMIN").access_token
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            response = await client.delete("/api/v1/configure/assignments/12")

        assert response.status_code == 204
        service.delete_section_subject_assignment.assert_awaited_once_with(12)
    finally:
        app.dependency_overrides.pop(get_configure_service, None)
        app.dependency_overrides.pop(get_auth_db, None)


@pytest.mark.no_db
def test_configuration_routes_cover_institutional_crud_and_bulk_preview():
    route_methods = {
        (getattr(route, "path", ""), method)
        for route in configure_router.routes
        for method in getattr(route, "methods", set())
    }
    expected = {
        ("/departments", "GET"),
        ("/departments", "POST"),
        ("/branches", "GET"),
        ("/branches/{branch_id}", "PUT"),
        ("/academic-years", "POST"),
        ("/combined-cohorts/{cohort_id}", "PUT"),
        ("/slot-locks/{lock_id}", "DELETE"),
        ("/time-slots", "GET"),
        ("/assignments", "GET"),
        ("/assignments", "POST"),
        ("/assignments/clone", "POST"),
        ("/assignments/{assignment_id}", "DELETE"),
        ("/import-csv/preview", "POST"),
        ("/export-data", "GET"),
    }

    assert expected.issubset(route_methods)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_timetable_referenced_slot_cannot_be_moved_to_break_period():
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    existing_slot = SimpleNamespace(
        id=17,
        academic_year_id=None,
        shift_code="REGULAR",
        day="MON",
        period=1,
        slot_label="P1",
        start_time="08:15",
        end_time="09:05",
        is_blocked=False,
    )
    service = InstitutionalConfigureService(SimpleNamespace(
        info={"institution_id": 17},
        get_bind=Mock(return_value=SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))),
        execute=AsyncMock(side_effect=[
            _QueryResult(scalar_one_or_none_value=existing_slot),
            _QueryResult(scalar_value=2),
        ]),
    ))

    tenant_token = set_current_institution_id(17)
    try:
        with pytest.raises(ConflictException, match="used by 2 timetable entries"):
            await service.update_time_slot(17, TimeSlotUpdate(period=None))
    finally:
        reset_current_institution_id(tenant_token)


@pytest.mark.no_db
def test_snapshot_period_zero_tea_break_is_a_valid_time_slot_response():
    slot = TimeSlotResponse.model_validate({
        "id": 1,
        "day": "MON",
        "period": 0,
        "slot_label": "TEA BREAK",
        "start_time": time(9, 55),
        "end_time": time(10, 10),
        "is_blocked": True,
    })

    assert slot.period == 0
    assert slot.is_blocked is True


@pytest.mark.no_db
def test_period_zero_time_slot_must_be_a_labeled_blocked_interval():
    slot = TimeSlotCreate(
        day="MON",
        period=0,
        slot_label="TEA BREAK",
        start_time=time(9, 55),
        end_time=time(10, 10),
        is_blocked=True,
    )
    assert slot.period == 0

    with pytest.raises(ValueError, match="period 0"):
        TimeSlotCreate(
            day="MON",
            period=0,
            slot_label="TEA BREAK",
            start_time=time(9, 55),
            end_time=time(10, 10),
            is_blocked=False,
        )


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_period_zero_break_rows_are_unique_per_day():
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    service = InstitutionalConfigureService(SimpleNamespace(
        info={"institution_id": 17},
        execute=AsyncMock(return_value=_QueryResult(scalar_one_or_none_value=4)),
    ))

    tenant_token = set_current_institution_id(17)
    try:
        with pytest.raises(ConflictException, match="blocked interval row already exists"):
            await service._validate_time_slot({
                "day": "MON",
                "period": 0,
                "slot_label": "TEA BREAK",
                "start_time": time(9, 55),
                "end_time": time(10, 10),
                "is_blocked": True,
            })
    finally:
        reset_current_institution_id(tenant_token)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_global_time_slot_duplicate_and_overlap_checks_are_shift_scoped():
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    db = SimpleNamespace(execute=AsyncMock(side_effect=[
        _QueryResult(),
        _QueryResult(rows=[]),
    ]))
    service = InstitutionalConfigureService(db)
    tenant_token = set_current_institution_id(17)
    try:
        result = await service._validate_time_slot({
            "academic_year_id": None,
            "shift_code": "morning",
            "day": "MON",
            "period": 1,
            "slot_label": "P1",
            "start_time": time(8, 0),
            "end_time": time(8, 50),
            "is_blocked": False,
        })
    finally:
        reset_current_institution_id(tenant_token)

    assert result["shift_code"] == "MORNING"
    queries = [
        str(call.args[0].compile(compile_kwargs={"literal_binds": True}))
        for call in db.execute.await_args_list
    ]
    assert len(queries) == 2
    assert all("time_slots.shift_code = 'MORNING'" in query for query in queries)
    assert all("time_slots.academic_year_id IS NULL" in query for query in queries)


@pytest.mark.no_db
def test_hard_slot_locks_reject_mutations_outside_institutional_windows():
    with pytest.raises(ConflictException, match="Wednesday and Thursday periods 7-8"):
        InstitutionalConfigureService._validate_slot_lock_policy({
            "lock_type": "MINORS_HONORS",
            "day": "WED",
            "period": 6,
            "target_year_level": 3,
            "is_active": True,
        })

    with pytest.raises(ConflictException, match="cannot be deactivated"):
        InstitutionalConfigureService._validate_slot_lock_policy({
            "lock_type": "COUNSELLING",
            "day": "WED",
            "period": 5,
            "target_year_level": None,
            "is_active": False,
        })

    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        for period in (1, 2):
            InstitutionalConfigureService._validate_slot_lock_policy({
                "lock_type": "SELF_LEARNING",
                "day": day,
                "period": period,
                "target_year_level": 4,
                "is_active": True,
            })

    for day, period in (("SAT", 6), ("SAT", 7), ("SAT", 8), ("SUN", 1)):
        with pytest.raises(ConflictException, match="periods 1-2 Monday-Saturday"):
            InstitutionalConfigureService._validate_slot_lock_policy({
                "lock_type": "SELF_LEARNING",
                "day": day,
                "period": period,
                "target_year_level": 4,
                "is_active": True,
            })


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_hard_slot_lock_cannot_be_deleted():
    db = SimpleNamespace(
        get=AsyncMock(return_value=SimpleNamespace(lock_type="COUNSELLING")),
        delete=AsyncMock(),
    )
    service = InstitutionalConfigureService(db)

    with pytest.raises(ConflictException, match="cannot be deleted"):
        await service.delete_slot_lock(5)

    db.delete.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_csv_import_commits_valid_file_as_one_batch():
    service, db = _service_with_db()
    db.execute.side_effect = [
        _QueryResult(rows=[]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
    ]
    service._invalidate_entity_caches = AsyncMock()

    result = await service.import_csv_data(
        "rooms",
        b"code,room_type,capacity,block,dept_id\nR101,classroom,60,North Block,1\nR102,computer_lab,40,North Block,1\n",
    )

    assert result.success is True
    assert result.imported_count == 2
    assert result.total_rows == 2
    db.add_all.assert_called_once()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_csv_import_reports_success_when_post_commit_cache_invalidation_fails(monkeypatch):
    service, db = _service_with_db()
    monkeypatch.setattr(service, "_prepare_csv_import", AsyncMock(return_value=(
        [object()], [2], 1, [],
    )))
    monkeypatch.setattr(service, "_tenant_id", lambda: 42)
    service._invalidate_entity_caches = AsyncMock(side_effect=RuntimeError("cache unavailable"))

    result = await service.import_csv_data("rooms", b"validated")

    assert result.success is True
    assert result.imported_count == 1
    assert result.errors == []
    assert result.warnings and "cached views may be stale" in result.warnings[0]
    db.add_all.assert_called_once()
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
@pytest.mark.parametrize("entity_type,content", [
    ("rooms", b"code,room_type,capacity,block,dept_id\nR101,classroom,60,North Block,1,UNDECLARED\n"),
    ("assignments", b"section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed\n1,2,1,0,0,UNDECLARED\n"),
])
async def test_csv_import_rejects_extra_values_in_all_or_nothing_rows(entity_type, content):
    service, db = _service_with_db()
    if entity_type == "rooms":
        db.execute.side_effect = [
            _QueryResult(rows=[]), _QueryResult(rows=[1]),
            _QueryResult(rows=[1]), _QueryResult(rows=[1]),
        ]
    else:
        db.execute.side_effect = [
            _QueryResult(rows=[(1, 2)]), _QueryResult(rows=[2]),
            _QueryResult(rows=[]), _QueryResult(rows=[]),
        ]

    result = await service.import_csv_data(entity_type, content)

    assert result.success is False
    assert result.imported_count == 0
    assert result.total_rows == 1
    assert any("more values than the CSV header" in error for error in result.errors)
    db.add_all.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_csv_preview_rejects_extra_values_without_accepting_the_row():
    service, db = _service_with_db()
    db.execute.side_effect = [
        _QueryResult(rows=[]), _QueryResult(rows=[1]),
        _QueryResult(rows=[1]), _QueryResult(rows=[1]),
    ]

    preview = await service.preview_csv_data(
        "rooms", b"code,room_type,capacity,block,dept_id\nR101,classroom,60,North Block,1,UNDECLARED\n",
    )

    assert preview.can_commit is False
    assert preview.valid_count == 0
    assert preview.accepted_rows == []
    assert any("more values than the CSV header" in error for error in preview.errors)
    db.add_all.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_csv_import_preview_reports_duplicates_and_does_not_partially_commit():
    service, db = _service_with_db()
    db.execute.side_effect = [
        _QueryResult(rows=[]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
    ]

    preview = await service.preview_csv_data(
        "rooms",
        b"code,room_type,capacity,block,dept_id\nR101,classroom,60,North Block,1\nR101,classroom,60,North Block,1\n",
    )
    db.execute.side_effect = [
        _QueryResult(rows=[]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
        _QueryResult(rows=[1]),
    ]
    result = await service.import_csv_data(
        "rooms",
        b"code,room_type,capacity,block,dept_id\nR101,classroom,60,North Block,1\nR101,classroom,60,North Block,1\n",
    )

    assert preview.can_commit is False
    assert preview.valid_count == 1
    assert preview.total_rows == 2
    assert any("already exists" in error for error in preview.errors)
    assert result.success is False
    assert result.imported_count == 0
    db.add_all.assert_not_called()
    db.commit.assert_not_awaited()
