"""Focused, local-only checks for master-data Phase 2 write/read contracts."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from app.schemas.configure import SectionSubjectMapRequest, SubjectCreate, SubjectResponse, SubjectUpdate
from app.core.exceptions import ConflictException
from app.services.configure_service import ConfigureService
from app.services.master_data_readiness import (
    _effective_weekly_cap,
    master_data_readiness,
    master_data_reconciliation_preview,
)

pytestmark = pytest.mark.no_db


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


def _readiness_records():
    section = SimpleNamespace(
        id=1, name="II CS-A", is_active=True, year_level=2, strength=60,
        anchor_room_id=None,
    )
    subject = SimpleNamespace(
        id=20, code="CS201", full_name="Database Systems", lecture_hours=3,
        tutorial_hours=0, lab_hours=2, slot_type="L", requires_consecutive=3,
    )
    faculty = SimpleNamespace(
        id=5, name="Faculty Five", max_hours_per_week=12, relief_hours=2,
    )
    room = SimpleNamespace(id=8, code="R1", capacity=100, is_available=True)
    assignment = SimpleNamespace(
        id=101, section_id=1, subject_id=20, lecture_slots_needed=8,
        tutorial_slots_needed=1, lab_slots_needed=3, lecture_faculty_id=5,
        tutorial_faculty_id=None, lab_lead_faculty_id=5,
        lab_co_faculty_ids=[], lab_consecutive_override=3,
    )
    orphan = SimpleNamespace(
        id=102, section_id=999, subject_id=404, lecture_slots_needed=1,
        tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=777,
        tutorial_faculty_id=None, lab_lead_faculty_id=None,
        lab_co_faculty_ids=[], lab_consecutive_override=None,
    )
    cohort = SimpleNamespace(
        id=70, code="COMB_70", is_active=True, primary_section_name="II CS-A",
        secondary_section_names=["II CS-A"], subject_code="CS201",
        room_capacity_needed=150, designated_room_id=8, designated_room_code="R1",
    )
    return [
        [section], [subject], [faculty], [room], [assignment, orphan], [cohort], [],
    ]


def _read_db(repetitions=1):
    records = _readiness_records()
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for _ in range(repetitions) for rows in records]),
        commit=AsyncMock(),
        add=Mock(),
    )
    return db


def test_assignment_schema_rejects_practical_override_above_two_periods():
    with pytest.raises(ValidationError, match="lab_consecutive_override"):
        SectionSubjectMapRequest(
            section_id=1, subject_id=2, lecture_slots_needed=0,
            tutorial_slots_needed=0, lab_slots_needed=2,
            lab_consecutive_override=4,
        )
    accepted = SectionSubjectMapRequest(
        section_id=1, subject_id=2, lecture_slots_needed=0,
        tutorial_slots_needed=0, lab_slots_needed=2,
        lab_consecutive_override=2,
    )
    assert accepted.lab_consecutive_override == 2


def test_subject_create_and_update_schemas_reject_three_period_defaults():
    with pytest.raises(ValidationError, match="requires_consecutive"):
        SubjectCreate(code="CS201", full_name="Database Systems", requires_consecutive=3)
    with pytest.raises(ValidationError, match="requires_consecutive"):
        SubjectUpdate(requires_consecutive=3)


def test_subject_response_preserves_legacy_three_period_default():
    legacy = SimpleNamespace(
        id=101, code="CS201", full_name="Database Systems", dept_id=1,
        lecture_hours=3, tutorial_hours=0, lab_hours=2, is_lab=True,
        gpu_required=False, slot_type="P", requires_consecutive=3,
        updated_at=None,
    )

    response = SubjectResponse.model_validate(legacy)

    assert response.requires_consecutive == 3


@pytest.mark.asyncio
async def test_subject_service_guards_direct_create_and_update_payloads():
    service = ConfigureService(SimpleNamespace())
    invalid = SimpleNamespace(requires_consecutive=3)

    with pytest.raises(ConflictException, match="must be 1 or 2"):
        await service.create_subject(invalid)
    with pytest.raises(ConflictException, match="must be 1 or 2"):
        await service.update_subject(10, invalid)


@pytest.mark.asyncio
async def test_subject_list_serializes_legacy_three_period_default():
    service = ConfigureService(SimpleNamespace())
    legacy = SimpleNamespace(
        id=101, code="CS201", full_name="Database Systems", dept_id=1,
        lecture_hours=3, tutorial_hours=0, lab_hours=2, is_lab=True,
        gpu_required=False, slot_type="P", requires_consecutive=3,
        updated_at=None,
    )
    service.subject_repo.count = AsyncMock(return_value=1)
    service.subject_repo.find_by_filters = AsyncMock(return_value=[legacy])

    rows = await service.list_subjects()

    assert len(rows) == 1
    assert rows[0].requires_consecutive == 3


@pytest.mark.asyncio
async def test_subject_csv_import_rejects_three_period_default():
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows([]), _Rows([]), _Rows([]), _Rows([])]),
    )
    service = ConfigureService(db)
    service._tenant_id = Mock(return_value=4)
    content = "code,full_name,requires_consecutive\nCS201,Database Systems,3\n".encode("utf-8")

    objects, accepted_rows, total_rows, errors = await service._prepare_csv_import("subjects", content)

    assert objects == []
    assert accepted_rows == []
    assert total_rows == 1
    assert "requires_consecutive" in errors[0]


@pytest.mark.asyncio
async def test_assignment_service_rechecks_override_before_database_access():
    service = ConfigureService(SimpleNamespace())
    payload = SimpleNamespace(lab_consecutive_override=4)

    with pytest.raises(ConflictException, match="must be 1 or 2"):
        await service.batch_assign_section_subject(payload)


@pytest.mark.asyncio
async def test_clone_rejects_legacy_invalid_practical_override_without_writing():
    invalid_row = SimpleNamespace(id=101, lab_consecutive_override=3)
    db = SimpleNamespace(
        execute=AsyncMock(return_value=_Rows([invalid_row])),
        add_all=Mock(),
        commit=AsyncMock(),
    )
    service = ConfigureService(db)
    service.section_repo.get_by_id = AsyncMock(side_effect=[
        SimpleNamespace(id=1),
        SimpleNamespace(id=2, year_level=2),
    ])

    from app.schemas.configure import SectionSubjectCloneRequest

    with pytest.raises(ConflictException, match="assignment IDs: 101"):
        await service.clone_section_subject_assignments(
            SectionSubjectCloneRequest(source_section_id=1, target_section_id=2)
        )

    db.add_all.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_assignment_csv_import_rejects_three_period_override():
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[
            _Rows([(1, 2)]), _Rows([20]), _Rows([]), _Rows([]),
        ]),
    )
    service = ConfigureService(db)
    service._tenant_id = Mock(return_value=4)
    content = (
        "section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,lab_consecutive_override\n"
        "1,20,0,0,3,3\n"
    ).encode("utf-8")

    objects, accepted_rows, total_rows, errors = await service._prepare_assignment_csv_import(content)

    assert objects == []
    assert accepted_rows == []
    assert total_rows == 1
    assert "lab_consecutive_override" in errors[0]


def test_effective_faculty_cap_uses_configured_cap_less_relief():
    assert _effective_weekly_cap(SimpleNamespace(max_hours_per_week=12, relief_hours=2)) == 10
    assert _effective_weekly_cap(SimpleNamespace(max_hours_per_week=40, relief_hours=3)) == 12


@pytest.mark.asyncio
async def test_readiness_reports_invalid_override_cap_catalog_and_orphan_findings():
    db = _read_db()

    report = await master_data_readiness(db)

    issues_by_code = {}
    for item in report["issues"]:
        issues_by_code.setdefault(item["code"], []).append(item)
    assert issues_by_code["INVALID_LAB_OVERRIDE"][0]["current_values"]["lab_consecutive_override"] == 3
    assert issues_by_code["INVALID_SUBJECT_CONSECUTIVE_DEFAULT"][0]["current_values"]["requires_consecutive"] == 3
    assert issues_by_code["POTENTIAL_FACULTY_CAP_EXCEEDED"][0]["current_values"] == {
        "assigned_curriculum_periods": 11,
        "effective_weekly_cap_hours": 10,
        "configured_weekly_cap_hours": 12,
        "relief_hours": 2,
        "workload_unit_status": "UNVERIFIED_PERIOD_TO_HOUR_CONVERSION",
        "comparison_status": "POTENTIAL_ONLY_UNVERIFIED_UNITS",
    }
    assert issues_by_code["CATALOG_ASSIGNMENT_DEMAND_MISMATCH"]
    assert issues_by_code["ORPHAN_SECTION_ASSIGNMENT"]
    assert issues_by_code["ORPHAN_COURSE_ASSIGNMENT"]
    assert issues_by_code["DUPLICATE_COHORT_MEMBER"]
    assert issues_by_code["COHORT_VENUE"][0]["current_values"]["room_capacity"] == 100
    invalid_override = issues_by_code["INVALID_LAB_OVERRIDE"][0]
    assert invalid_override["entity_type"] == "assignment"
    assert invalid_override["target"] == {
        "tab": "assignments", "entity_type": "assignment", "entity_id": 101,
        "section_id": 1, "course_id": 20, "field": "lab_consecutive_override",
    }
    assert invalid_override["expected_values"] == {"maximum_consecutive_periods": 2}
    assert invalid_override["source_evidence"]["source"] == "persisted_master_data"
    assert invalid_override["decision_status"] == "ACTION_REQUIRED"
    missing_instructor = issues_by_code["MISSING_INSTRUCTOR"][0]
    assert missing_instructor["entity_id"] == 101
    assert missing_instructor["target"]["section_id"] == 1
    assert missing_instructor["target"]["course_id"] == 20
    assert missing_instructor["decision_status"] == "UNRESOLVED_SOURCE_APPROVAL_REQUIRED"

    # Every data read is constrained to the authenticated institution.
    assert len(db.execute.await_args_list) == 7
    assert all("institution_id" in str(call.args[0]) for call in db.execute.await_args_list)
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_requires_tenant_scope_before_any_data_read(monkeypatch):
    monkeypatch.setattr("app.services.master_data_readiness.current_institution_id", lambda: None)
    db = SimpleNamespace(info={}, execute=AsyncMock())

    with pytest.raises(RuntimeError, match="Institution context is required"):
        await master_data_readiness(db)

    db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconciliation_preview_is_stable_and_marks_every_action_unresolved():
    db = _read_db(repetitions=2)

    first = await master_data_reconciliation_preview(db)
    second = await master_data_reconciliation_preview(db)

    assert first["preview_id"] == second["preview_id"]
    assert first["status"] == "READ_ONLY_REVIEW_REQUIRED"
    assert first["unresolved_count"] == len(first["proposals"])
    override = next(item for item in first["proposals"] if item["issue_code"] == "INVALID_LAB_OVERRIDE")
    assert override["current_values"]["lab_consecutive_override"] == 3
    assert override["reference_ids"]["section_subjects"] == [101]
    assert override["decision_status"] == "ACTION_REQUIRED"
    assert override["target"]["section_id"] == 1
    assert override["target"]["course_id"] == 20
    assert "expected_values" in override and "source_evidence" in override
    db.commit.assert_not_awaited()
    db.add.assert_not_called()


@pytest.mark.asyncio
async def test_unexpected_csv_commit_error_is_redacted_from_client(caplog):
    db = SimpleNamespace(
        add_all=Mock(),
        commit=AsyncMock(side_effect=RuntimeError("private-db-detail")),
        rollback=AsyncMock(),
    )
    service = ConfigureService(db)

    async def prepared_import(*_args, **_kwargs):
        return [object()], [2], 1, []

    service._prepare_csv_import = prepared_import
    result = await service.import_csv_data("subjects", b"unused")

    assert result.success is False
    assert result.errors == [
        "Import transaction failed. No records were imported; please retry or contact support."
    ]
    assert "private-db-detail" not in result.errors[0]
    assert "private-db-detail" in caplog.text
    db.rollback.assert_awaited_once()

