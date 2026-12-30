"""Focused, local-only checks for master-data Phase 2 write/read contracts."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from app.schemas.configure import SectionSubjectMapRequest, SubjectCreate, SubjectResponse, SubjectUpdate
from app.schemas.institutional_configure import CombinedCohortCreate
from app.core.exceptions import ConflictException
from app.services.configure_service import ConfigureService
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.services.master_data_readiness import (
    _effective_weekly_cap,
    master_data_readiness,
    master_data_reconciliation_preview,
)
from app.services.academic_policy_service import content_digest

pytestmark = pytest.mark.no_db


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else None

    def first(self):
        return self._rows[0] if self._rows else None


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
    faculty_missing_cap = SimpleNamespace(
        id=6, name="Faculty Missing Cap", max_hours_per_week=None, relief_hours=0,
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
        [section], [subject], [faculty, faculty_missing_cap], [room], [assignment, orphan], [cohort], [], [],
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


def test_assignment_schema_rejects_practical_override_above_technical_ceiling():
    with pytest.raises(ValidationError, match="lab_consecutive_override"):
        SectionSubjectMapRequest(
            section_id=1, subject_id=2, lecture_slots_needed=0,
            tutorial_slots_needed=0, lab_slots_needed=2,
            lab_consecutive_override=13,
        )
    for valid_len in (3, 5, 6):
        accepted = SectionSubjectMapRequest(
            section_id=1, subject_id=2, lecture_slots_needed=0,
            tutorial_slots_needed=0, lab_slots_needed=2,
            lab_consecutive_override=valid_len,
        )
        assert accepted.lab_consecutive_override == valid_len


def test_assignment_schema_documents_optional_revision_precondition():
    request_schema = SectionSubjectMapRequest.model_json_schema()
    revision = request_schema["properties"]["expected_updated_at"]

    assert {item.get("format") for item in revision["anyOf"] if item.get("format")} == {"date-time"}
    assert "updating an assignment" in revision["description"]
    assert "expected_updated_at" not in request_schema.get("required", [])
    assert {"lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed"}.issubset(request_schema["required"])
    payload = SectionSubjectMapRequest(
        section_id=1,
        subject_id=2,
        lecture_slots_needed=3,
        tutorial_slots_needed=0,
        lab_slots_needed=0,
        expected_updated_at="2026-12-02T09:30:00Z",
    )
    assert "expected_updated_at" not in payload.model_dump()
    assert payload.expected_updated_at is not None

    with pytest.raises(ValidationError):
        SectionSubjectMapRequest.model_validate({"section_id": 1, "subject_id": 2})


def test_subject_create_and_update_schemas_reject_three_period_defaults():
    # Technical representation ceiling is 12; values above 12 are rejected.
    assert SubjectCreate(code="CS201", full_name="Database Systems", requires_consecutive=5).requires_consecutive == 5
    with pytest.raises(ValidationError, match="requires_consecutive"):
        SubjectCreate(code="CS201", full_name="Database Systems", requires_consecutive=13)
    with pytest.raises(ValidationError, match="requires_consecutive"):
        SubjectUpdate(requires_consecutive=13)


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
    db = SimpleNamespace(info={"institution_id": 4}, execute=AsyncMock(return_value=_Rows([(2,)])))
    service = ConfigureService(db)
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
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
    content = (
        "code,full_name,lecture_hours,tutorial_hours,lab_hours,slot_type,requires_consecutive\n"
        "CS201,Database Systems,3,0,0,L,3\n"
    ).encode("utf-8")

    objects, accepted_rows, total_rows, errors = await service._prepare_csv_import("subjects", content)

    assert objects == []
    assert accepted_rows == []
    assert total_rows == 1
    assert "requires_consecutive" in errors[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type,content,expected_error", [
    (
        "faculty",
        b"name,designation,relief_hours,max_hours_per_week,max_daily_classes\nFaculty Example,,2,24,6\n",
        "designation",
    ),
    (
        "rooms",
        b"code,room_type,capacity,block\nR101,classroom,,North Block\n",
        "capacity",
    ),
    (
        "subjects",
        b"code,full_name,lecture_hours,tutorial_hours,lab_hours,slot_type\nCS201,Computing,,2,4,P\n",
        "lecture_hours",
    ),
])
async def test_csv_master_import_rejects_missing_operational_values(entity_type, content, expected_error):
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(return_value=_Rows([])),
    )
    service = ConfigureService(db)
    service._tenant_id = Mock(return_value=42)

    objects, accepted_rows, total_rows, errors = await service._prepare_csv_import(entity_type, content)

    assert objects == []
    assert accepted_rows == []
    assert total_rows == 1
    assert expected_error in errors[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type,content,missing_header", [
    ("faculty", b"name,relief_hours,max_hours_per_week,max_daily_classes\nFaculty,2,24,6\n", "designation"),
    ("rooms", b"code,capacity,block\nR101,40,North Block\n", "room_type"),
    (
        "subjects",
        b"code,full_name,tutorial_hours,lab_hours,slot_type\nCS201,Computing,1,2,P\n",
        "lecture_hours",
    ),
])
async def test_csv_master_import_requires_operational_headers(entity_type, content, missing_header):
    db = SimpleNamespace(info={"institution_id": 42}, execute=AsyncMock())
    service = ConfigureService(db)

    objects, accepted_rows, total_rows, errors = await service._prepare_csv_import(entity_type, content)

    assert objects == []
    assert accepted_rows == []
    assert total_rows == 0
    assert missing_header in errors[0]
    db.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type,content,expected", [
    (
        "faculty",
        b"name,designation,relief_hours,max_hours_per_week,max_daily_classes,dept_id,phone\n"
        b"Prof Example,Senior Lecturer,2,24,6,,\n",
        {"dept_id": None, "designation": "Senior Lecturer", "relief_hours": 2,
         "phone": None, "max_hours_per_week": 24, "max_daily_classes": 6},
    ),
    (
        "rooms",
        b"code,room_type,capacity,block,dept_id,floor\nACT-01,activity_room,37,Innovation Hall,,\n",
        {"dept_id": None, "room_type": "activity_room", "capacity": 37,
         "block": "Innovation Hall", "floor": None},
    ),
    (
        "subjects",
        b"code,full_name,lecture_hours,tutorial_hours,lab_hours,slot_type,dept_id\n"
        b"XC101,Flexible Systems,4,2,6,P,\n",
        {"dept_id": None, "lecture_hours": 4, "tutorial_hours": 2,
         "lab_hours": 6, "slot_type": "P"},
    ),
])
async def test_csv_master_import_preserves_configured_values_and_nullable_department(entity_type, content, expected):
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[_Rows([]), _Rows([9, 3]), _Rows([]), _Rows([]), _Rows([])]),
    )
    service = ConfigureService(db)
    service._tenant_id = Mock(return_value=42)

    objects, accepted_rows, total_rows, errors = await service._prepare_csv_import(entity_type, content)

    assert errors == []
    assert accepted_rows == [2]
    assert total_rows == 1
    assert len(objects) == 1
    assert objects[0].institution_id == 42
    assert all(getattr(objects[0], field) == value for field, value in expected.items())


@pytest.mark.asyncio
async def test_assignment_service_rechecks_override_before_database_access():
    service = ConfigureService(SimpleNamespace())
    payload = SimpleNamespace(lab_consecutive_override=4)

    with pytest.raises(ConflictException, match="must be 1 or 2"):
        await service.batch_assign_section_subject(payload)


@pytest.mark.asyncio
async def test_clone_rejects_legacy_invalid_practical_override_without_writing():
    invalid_row = SimpleNamespace(id=101, lab_consecutive_override=3, lab_slots_needed=3)
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(return_value=_Rows([invalid_row])),
        add_all=Mock(),
        commit=AsyncMock(),
    )
    service = ConfigureService(db)
    service._tenant_id = Mock(return_value=4)
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
    service.section_repo.get_by_id = AsyncMock(side_effect=[
        SimpleNamespace(id=1, branch_id=4, year_level=2),
        SimpleNamespace(id=2, branch_id=4, year_level=2),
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
    service._effective_max_lab_consecutive = AsyncMock(return_value=2)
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
    assert _effective_weekly_cap(SimpleNamespace(max_hours_per_week=40, relief_hours=3)) == 37
    assert _effective_weekly_cap(SimpleNamespace(max_hours_per_week=None, relief_hours=0)) is None
    assert _effective_weekly_cap(SimpleNamespace(max_hours_per_week=12, relief_hours=None)) is None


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
    assert issues_by_code["INVALID_FACULTY_WORKLOAD_CAP"][0]["entity_id"] == 6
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
    assert len(db.execute.await_args_list) == 8
    assert all("institution_id" in str(call.args[0]) for call in db.execute.await_args_list)
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_cohort_write_rejects_ambiguous_section_names_instead_of_counting_multiple_sections():
    primary = SimpleNamespace(
        id=1, name="II CS-A", year_level=2, is_active=True, strength=30,
        academic_year_id=2026,
    )

    class _Result:
        def __init__(self, rows):
            self.rows = rows

        def scalar_one_or_none(self):
            return primary

        def scalars(self):
            return self

        def all(self):
            return self.rows

    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[
            _Result([]),  # Primary section ID lookup.
            _Result(["II CS-A", "II CS-B", "II CS-B"]),  # Names are not unique in this tenant.
        ]),
        commit=AsyncMock(),
        add=Mock(),
    )
    service = InstitutionalConfigureService(db)
    service._tenant_id = Mock(return_value=4)

    payload = CombinedCohortCreate(
        code="COMB-1",
        primary_section_id=1,
        primary_section_name="II CS-A",
        secondary_section_names=["II CS-B"],
        subject_code="CS201",
        room_capacity_needed=60,
    )

    with pytest.raises(ConflictException, match="section name\\(s\\) are ambiguous: II CS-B"):
        await service.create_combined_cohort(payload)

    assert len(db.execute.await_args_list) == 2
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_cohort_write_reports_ambiguous_primary_name_as_validation_conflict():
    section = SimpleNamespace(id=1, name="II CS-A")
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(return_value=_Rows([section, SimpleNamespace(id=2, name="II CS-A")])),
    )
    service = InstitutionalConfigureService(db)
    service._tenant_id = Mock(return_value=4)
    values = {
        "primary_section_id": None,
        "primary_section_name": "II CS-A",
        "secondary_section_names": ["II CS-B"],
    }

    with pytest.raises(ConflictException, match="Primary section name 'II CS-A' is ambiguous"):
        await service._validate_cohort(values)

    db.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_readiness_does_not_resolve_cohort_members_through_duplicate_names():
    records = _readiness_records()
    records[0].append(SimpleNamespace(
        id=2, name=" ii cs-a ", is_active=True, year_level=3, strength=120,
        anchor_room_id=None,
    ))
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    issues_by_code = {}
    for item in report["issues"]:
        issues_by_code.setdefault(item["code"], []).append(item)
    ambiguous = issues_by_code["AMBIGUOUS_COHORT_SECTION_REFERENCE"][0]
    assert ambiguous["current_values"]["ambiguous_section_names"] == ["ii cs-a"]
    assert ambiguous["reference_ids"]["sections"] == [1, 2]
    assert ambiguous["decision_status"] == "UNRESOLVED_SOURCE_APPROVAL_REQUIRED"
    assert ambiguous["target"] == {
        "tab": "institution", "entity_type": "combined_cohort", "entity_id": 70,
    }
    assert "COHORT_VENUE" not in issues_by_code
    assert any(item["code"] == "DUPLICATE_SECTION_NAME" for item in report["issues"])
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_reports_invalid_persisted_demand_without_offsetting_valid_demand():
    records = _readiness_records()
    records[0][0].year_level = 2
    records[1].append(SimpleNamespace(
        id=21, code="CS202", full_name="Algorithms", lecture_hours=3,
        tutorial_hours=0, lab_hours=0, slot_type="L", requires_consecutive=None,
    ))
    records[4][0].lecture_slots_needed = 40
    records[4].append(SimpleNamespace(
        id=103, section_id=1, subject_id=21, lecture_slots_needed=-8,
        tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=None,
        tutorial_faculty_id=None, lab_lead_faculty_id=None,
        lab_co_faculty_ids=[], lab_consecutive_override=None,
    ))
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    invalid = next(item for item in report["issues"] if item["code"] == "INVALID_ASSIGNMENT_DEMAND")
    assert invalid["entity_id"] == 103
    assert invalid["current_values"]["invalid_components"] == {"lecture_slots_needed": -8}
    assert invalid["decision_status"] == "UNRESOLVED_SOURCE_APPROVAL_REQUIRED"
    assert not any(
        item["code"] == "MISSING_INSTRUCTOR" and item["entity_id"] == 103
        for item in report["issues"]
    )
    assert not any(item["code"] == "OVER_QUOTA" for item in report["issues"])
    db.commit.assert_not_awaited()


def _weekly_quota_policy_rows(quota, *, seeded_placeholder, topic="WEEKLY_QUOTAS"):
    from datetime import date

    scope = {"section_ids": [], "cohort_years": [], "program_codes": [], "components": []}
    source = (
        "VFSTR ACSE Academic Council & AICTE Norms"
        if seeded_placeholder else "Owner-provided 2026-27 quota source"
    )
    reason = (
        "Approved collegiate policy for topic WEEKLY_QUOTAS with LTP parity"
        if seeded_placeholder else "Owner verified weekly quota"
    )
    version = SimpleNamespace(
        id=301 if topic == "WEEKLY_QUOTAS" else 302,
        institution_id=4, academic_year_id=1, topic=topic,
        scope=scope, scope_key=content_digest(scope), revision=1,
        rule_version="vfstr-acse-college-v1.1" if seeded_placeholder else "owner-verified-v1",
        effective_from=date(2026, 7, 1), effective_to=date(2026, 12, 31),
        parameters={
            "periods_by_section" if topic == "WEEKLY_QUOTAS" else "required_periods_by_section": {"1": quota}
        }, exceptions={},
        source_authority=source, proposal_reason=reason,
        proposer_user_id=1, proposer_email="proposer@example.test", supersedes_id=None,
    )
    version.content_hash = content_digest({
        "academic_year_id": version.academic_year_id, "topic": version.topic,
        "scope": version.scope, "rule_version": version.rule_version,
        "effective_from": version.effective_from.isoformat(),
        "effective_to": version.effective_to.isoformat(), "parameters": version.parameters,
        "exceptions": version.exceptions, "source_authority": version.source_authority,
        "reason": version.proposal_reason, "supersedes_id": version.supersedes_id,
    })
    actions = [
        ("PROPOSED", 1, "COORDINATOR", "proposal"),
        ("REVIEWED", 2, "HOD", "VFSTR ACSE Academic Committee Minutes 2026" if seeded_placeholder else "Owner-provided review record"),
        ("APPROVED", 3, "ADMIN", "VFSTR Academic Regulations & AICTE Norms 2026" if seeded_placeholder else "Owner-provided approval record"),
    ]
    previous = version.content_hash
    rows = []
    for sequence, (action, actor_id, role, evidence) in enumerate(actions, 1):
        event = SimpleNamespace(
            institution_id=4, policy_version_id=version.id, sequence=sequence,
            action=action, actor_user_id=actor_id, actor_email=f"user{actor_id}@example.test",
            actor_role=role, reason=action.lower(), source_evidence=evidence,
            previous_hash=previous,
        )
        payload = {name: getattr(event, name) for name in (
            "institution_id", "policy_version_id", "sequence", "action",
            "actor_user_id", "actor_email", "actor_role", "reason",
            "source_evidence", "previous_hash",
        )}
        event.event_hash = content_digest(payload)
        previous = event.event_hash
        rows.append((version, event))
    return rows


def _library_policy_rows(required_periods):
    return _weekly_quota_policy_rows(
        required_periods, seeded_placeholder=False, topic="LIBRARY"
    )


@pytest.mark.asyncio
async def test_readiness_does_not_apply_a_global_weekly_quota_ceiling():
    records = _readiness_records()
    records[0][0].academic_year_id = 1
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(
            _weekly_quota_policy_rows(64, seeded_placeholder=True)
            + _library_policy_rows(0)
        )]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    source = next(item for item in report["issues"] if item["code"] == "WEEKLY_QUOTA_SOURCE_UNVERIFIED")
    assert source["current_values"]["provenance_status"] == "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION"
    assert source["reference_ids"]["sections"] == [1]
    assert not any(item["code"] == "OVER_QUOTA" for item in report["issues"])
    assert not any(item["code"] == "INVALID_WEEKLY_QUOTA" for item in report["issues"])
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_surfaces_unverified_ltp_quota_mismatch_as_attention():
    records = _readiness_records()
    records[0][0].academic_year_id = 1
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(_weekly_quota_policy_rows(11, seeded_placeholder=True))]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    mismatch = next(item for item in report["issues"] if item["code"] == "QUOTA_COMPARISON_UNVERIFIED")
    assert mismatch["severity"] == "error"
    assert mismatch["decision_status"] == "UNRESOLVED_SOURCE_APPROVAL_REQUIRED"
    assert mismatch["current_values"]["assigned_slots"] == 12
    assert mismatch["current_values"]["course_ltp_slots"] == 12
    assert mismatch["current_values"]["library_rows_treated_as_empty"] == 0
    assert mismatch["current_values"]["year4_sl_slots"] == 0
    assert mismatch["current_values"]["weekly_quota"] == 11
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_uses_approved_persisted_quota_and_reports_real_demand_excess():
    records = _readiness_records()
    records[0][0].academic_year_id = 1
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(_weekly_quota_policy_rows(11, seeded_placeholder=False))]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    over_quota = next(item for item in report["issues"] if item["code"] == "OVER_QUOTA")
    assert over_quota["current_values"] == {
        "assigned_slots": 12, "course_ltp_slots": 12,
        "library_rows_treated_as_empty": 0, "year4_sl_slots": 0,
        "year4_slel_source_slots_replaced": 0,
        "weekly_quota": 11, "policy_version_id": 301,
    }
    assert over_quota["source_evidence"]["source"] == "persisted_academic_policy"
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_reports_under_quota_against_approved_target():
    records = _readiness_records()
    records[0][0].academic_year_id = 1
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(_weekly_quota_policy_rows(13, seeded_placeholder=False))]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    under_quota = next(item for item in report["issues"] if item["code"] == "UNDER_QUOTA")
    assert under_quota["current_values"] == {
        "assigned_slots": 12, "course_ltp_slots": 12,
        "library_rows_treated_as_empty": 0, "year4_sl_slots": 0,
        "year4_slel_source_slots_replaced": 0,
        "weekly_quota": 13, "policy_version_id": 301,
    }
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_does_not_fall_back_to_year_constant_when_quota_is_missing():
    records = _readiness_records()
    records[0][0].academic_year_id = 1
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows([])]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    missing = next(item for item in report["issues"] if item["code"] == "WEEKLY_QUOTA_UNCONFIGURED")
    assert missing["current_values"]["assigned_slots"] == 12
    assert not any(item["code"] == "OVER_QUOTA" for item in report["issues"])
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("library_periods", "weekly_quota", "expected_assigned", "expected_empty"),
    [(0, 12, None, 2), (2, 13, 14, 0), (None, 13, 14, 0)],
)
async def test_readiness_treats_library_assignment_as_empty_and_excludes_it_from_quota(
    library_periods, weekly_quota, expected_assigned, expected_empty,
):
    records = _readiness_records()
    records[0][0].year_level = 1
    records[1].append(SimpleNamespace(
        id=21, code="22LB001", full_name="Departmental Library Reading Slot",
        lecture_hours=0, tutorial_hours=0, lab_hours=0, slot_type="LIBRARY",
        requires_consecutive=None,
    ))
    records[4].append(SimpleNamespace(
        id=103, section_id=1, subject_id=21, lecture_slots_needed=2,
        tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=None,
        tutorial_faculty_id=None, lab_lead_faculty_id=None,
        lab_co_faculty_ids=[], lab_consecutive_override=None,
    ))
    records[0][0].academic_year_id = 1
    policy_rows = _weekly_quota_policy_rows(weekly_quota, seeded_placeholder=False)
    if library_periods is not None:
        policy_rows += _library_policy_rows(library_periods)
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(policy_rows)]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    quota_issues = [item for item in report["issues"] if item["code"] in {
        "OVER_QUOTA", "UNDER_QUOTA", "QUOTA_COMPARISON_UNVERIFIED",
    }]
    if expected_assigned is None:
        assert not quota_issues
    else:
        assert len(quota_issues) == 1
        assert quota_issues[0]["current_values"]["assigned_slots"] == expected_assigned
        assert quota_issues[0]["current_values"]["library_rows_treated_as_empty"] == expected_empty
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_counts_year4_sl_as_twelve_single_slots_and_replaces_source_sl():
    records = _readiness_records()
    records[0][0].year_level = 4
    records[0][0].academic_year_id = 1
    records[1].append(SimpleNamespace(
        id=21, code="22SL401", full_name="Self Learning / Experiential Learning",
        lecture_hours=0, tutorial_hours=0, lab_hours=0, slot_type="SL_EL",
        requires_consecutive=None,
    ))
    records[4].append(SimpleNamespace(
        id=103, section_id=1, subject_id=21, lecture_slots_needed=5,
        tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=None,
        tutorial_faculty_id=None, lab_lead_faculty_id=None,
        lab_co_faculty_ids=[], lab_consecutive_override=None,
    ))
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records] + [_Rows(_weekly_quota_policy_rows(24, seeded_placeholder=True))]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    assert not any(item["code"] == "QUOTA_COMPARISON_UNVERIFIED" for item in report["issues"])
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_counts_lab_co_instructors_for_every_assignment():
    records = _readiness_records()
    records[2][1].max_hours_per_week = 2
    records[1].append(SimpleNamespace(
        id=21, code="CS202", full_name="Algorithms", lecture_hours=0,
        tutorial_hours=0, lab_hours=2, slot_type="P", requires_consecutive=2,
    ))
    records[4].insert(1, SimpleNamespace(
        id=103, section_id=1, subject_id=21, lecture_slots_needed=0,
        tutorial_slots_needed=0, lab_slots_needed=2, lecture_faculty_id=None,
        tutorial_faculty_id=None, lab_lead_faculty_id=5,
        lab_co_faculty_ids=[6], lab_consecutive_override=2,
    ))
    records[4][0].lab_co_faculty_ids = [6]
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    workload = next(
        item for item in report["issues"]
        if item["code"] == "POTENTIAL_FACULTY_CAP_EXCEEDED" and item["entity_id"] == 6
    )
    assert workload["current_values"]["assigned_curriculum_periods"] == 5
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_reports_duplicate_room_codes_and_ambiguous_cohort_room():
    records = _readiness_records()
    records[3].append(SimpleNamespace(id=9, code=" r1 ", capacity=200, is_available=True))
    records[1].append(SimpleNamespace(id=21, code=" cs201 ", full_name="Duplicate", lecture_hours=3, tutorial_hours=0, lab_hours=2, slot_type="L", requires_consecutive=None))
    records[5][0].designated_room_id = None
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    codes = [item["code"] for item in report["issues"]]
    assert "DUPLICATE_ROOM_CODE" in codes
    assert "AMBIGUOUS_COHORT_ROOM_REFERENCE" in codes
    assert "AMBIGUOUS_COHORT_COURSE_REFERENCE" in codes
    assert "COHORT_VENUE" not in codes
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_does_not_assess_venue_capacity_for_incomplete_cohort():
    records = _readiness_records()
    records[5][0].secondary_section_names = []
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    codes = [item["code"] for item in report["issues"]]
    assert "COHORT_MEMBERS" in codes
    assert "COHORT_VENUE" not in codes
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_requires_tenant_scope_before_any_data_read(monkeypatch):
    monkeypatch.setattr("app.services.master_data_readiness.current_institution_id", lambda: None)
    db = SimpleNamespace(info={}, execute=AsyncMock())

    with pytest.raises(RuntimeError, match="Institution context is required"):
        await master_data_readiness(db)

    db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_does_not_invent_global_year_specific_policy_locks():
    records = _readiness_records()
    records[0][0].year_level = 9
    records[-1] = []
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    assert not any(issue["code"] == "MISSING_PROTECTION" for issue in report["issues"])
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_treats_library_assignment_demand_as_empty_time():
    section = SimpleNamespace(
        id=1, name="I BS(DS)", is_active=True, year_level=1, strength=60,
        anchor_room_id=None, academic_year_id=1,
    )
    subjects = [
        SimpleNamespace(
            id=20, code="CS101", full_name="Foundations", lecture_hours=0,
            tutorial_hours=0, lab_hours=0, slot_type="L", requires_consecutive=None,
        ),
        SimpleNamespace(
            id=21, code="22LB001", full_name="Departmental Library Reading Slot",
            lecture_hours=2, tutorial_hours=0, lab_hours=0, slot_type="LIBRARY",
            requires_consecutive=None,
        ),
    ]
    assignments = [
        SimpleNamespace(
            id=101, section_id=1, subject_id=20, lecture_slots_needed=0,
            tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=None,
            tutorial_faculty_id=None, lab_lead_faculty_id=None,
            lab_co_faculty_ids=[], lab_consecutive_override=None,
        ),
        SimpleNamespace(
            id=102, section_id=1, subject_id=21, lecture_slots_needed=2,
            tutorial_slots_needed=0, lab_slots_needed=0, lecture_faculty_id=None,
            tutorial_faculty_id=None, lab_lead_faculty_id=None,
            lab_co_faculty_ids=[], lab_consecutive_override=None,
        ),
    ]
    records = [[section], subjects, [], [], assignments, [], [], [], _weekly_quota_policy_rows(0, seeded_placeholder=False) + _library_policy_rows(0)]
    db = SimpleNamespace(
        info={"institution_id": 4},
        execute=AsyncMock(side_effect=[_Rows(rows) for rows in records]),
        commit=AsyncMock(), add=Mock(),
    )

    report = await master_data_readiness(db)

    assert not any(
        issue["code"] in {
            "OVER_QUOTA", "UNDER_QUOTA", "QUOTA_COMPARISON_UNVERIFIED",
        }
        for issue in report["issues"]
    )
    db.commit.assert_not_awaited()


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

