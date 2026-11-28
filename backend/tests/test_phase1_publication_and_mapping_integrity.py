"""Phase 1 regression & contract suite: version publication, demand ledger, mapping diagnostics, and span occupancy."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1.timetable import list_timetable_versions, publish_timetable_version
from app.api.v1.wizard_solve import _determine_version_publication_status
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.section import Section
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.constraint_context_service import ConstraintContextService
from app.services.p03_master_data_preflight import diagnose_missing_faculty_references
from app.services.version_lifecycle_service import VersionLifecycleService
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import CurriculumDemandLedger


@pytest.mark.no_db
def test_classify_version_state_covers_all_phase1_lifecycle_states():
    room_pending = VersionLifecycleService.classify_version_state(
        slots_count=1622,
        sections_covered=44,
        total_active_sections=44,
        hard_violations_count=0,
        is_current=False,
        source="CLASS_ONLY",
        notes="CLASS_COMPLETE_ROOM_PENDING (44 sections)",
        period_config_snapshot={"daily_periods": 8},
        constraint_config_snapshot={"provisional_class_coverage": True},
        blank_rooms_count=1500,
    )
    assert room_pending["publication_status"] == "CLASS_COMPLETE_ROOM_PENDING"
    assert room_pending["snapshot_provenance"] == "PROVISIONAL_ROOMLESS"
    assert room_pending["can_publish"] is False
    assert room_pending["is_room_pending"] is True

    partial = VersionLifecycleService.classify_version_state(
        slots_count=195,
        sections_covered=5,
        total_active_sections=44,
        hard_violations_count=0,
        is_current=False,
        period_config_snapshot={"daily_periods": 8},
        constraint_config_snapshot={"hard_constraints": 15},
    )
    assert partial["publication_status"] == "SCOPED_PARTIAL"
    assert partial["can_publish"] is False

    ready = VersionLifecycleService.classify_version_state(
        slots_count=1622,
        sections_covered=44,
        total_active_sections=44,
        hard_violations_count=0,
        is_current=False,
        period_config_snapshot={"daily_periods": 8},
        constraint_config_snapshot={"hard_constraints": 15},
        session_contract_snapshot={"schema_version": 1},
    )
    assert ready["publication_status"] == "COMPLETE_READY"
    assert ready["can_publish"] is True
    assert ready["snapshot_provenance"] == "SNAPSHOTTED"

    legacy = VersionLifecycleService.classify_version_state(
        slots_count=1000,
        sections_covered=44,
        total_active_sections=44,
        hard_violations_count=0,
        is_current=False,
    )
    assert legacy["publication_status"] == "LEGACY_UNSNAPSHOTTED"
    assert legacy["snapshot_provenance"] == "LEGACY_NO_SNAPSHOT"
    assert legacy["can_publish"] is False


@pytest.mark.asyncio
async def test_publish_version_blocks_room_pending_and_provisional_versions(async_db_session):
    session = async_db_session
    ay = (await session.execute(select(AcademicYear).limit(1))).scalar_one_or_none()
    if not ay:
        ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
        session.add(ay)
        await session.flush()

    dept = Department(institution_id=1, code="P1_ACSE", name="Phase1 ACSE")
    session.add(dept)
    await session.flush()
    branch = Branch(institution_id=1, code="P1_CSE", name="Phase1 CSE", dept_id=dept.id)
    session.add(branch)
    await session.flush()

    sec = Section(
        institution_id=1,
        academic_year_id=ay.id,
        branch_id=branch.id,
        name="II TEST-A",
        label="II_TEST_A",
        year_level=2,
        strength=60,
        is_active=True,
    )
    session.add(sec)
    await session.flush()

    v_pending = TimetableVersion(
        institution_id=1,
        academic_year_id=ay.id,
        version_label="V91_ROOM_PENDING",
        source="CLASS_ONLY",
        notes="CLASS_COMPLETE_ROOM_PENDING",
        is_current=False,
        period_config_snapshot={"daily_periods": 8},
        constraint_config_snapshot={"provisional_class_coverage": True},
    )
    session.add(v_pending)
    await session.flush()

    session.add(
        TimetableEntry(
            institution_id=1,
            timetable_version_id=v_pending.id,
            section_id=sec.id,
            time_slot_id=1,
            room_id=None,
            entry_type="L",
            span_periods=1,
        )
    )
    await session.commit()

    with pytest.raises(HTTPException) as exc_info:
        await publish_timetable_version(version_id=v_pending.id, db=session)
    assert exc_info.value.status_code == 422
    assert "ROOM_PENDING_VERSION_CANNOT_PUBLISH" in str(exc_info.value.detail)

    versions_payload = await list_timetable_versions(nocache=True, db=session)
    listed = next(row for row in versions_payload if row["id"] == v_pending.id)
    assert listed["publication_status"] == "CLASS_COMPLETE_ROOM_PENDING"
    assert listed["can_publish"] is False
    assert listed["blank_rooms_count"] == 1
    assert listed["blank_faculty_count"] == 1

    session.add(
        TimetableEntry(
            institution_id=1,
            timetable_version_id=v_pending.id,
            section_id=sec.id,
            time_slot_id=2,
            room_id=None,
            raw_room_text="ROOM-PENDING",
            faculty_ids=[],
            entry_type="P",
            span_periods=2,
        )
    )
    await session.commit()
    versions_payload_2 = await list_timetable_versions(nocache=True, db=session)
    listed_2 = next(row for row in versions_payload_2 if row["id"] == v_pending.id)
    assert listed_2["blank_rooms_count"] == 2
    assert listed_2["blank_faculty_count"] == 2

    is_cur, demote = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=99,
        publish_if_complete=True,
        is_validated=True,
        unscheduled_periods=0,
        institution_id=1,
        is_provisional=True,
    )
    assert (is_cur, demote) == (False, False)


@pytest.mark.no_db
def test_demand_ledger_recognizes_22lb001_without_duplicate_library_injection():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": 10, "name": "II CSE-A", "year_level": 2}],
        section_subjects=[
            {
                "section_id": 10,
                "section_name": "II CSE-A",
                "subject_id": 201,
                "subject_code": "22LB001",
                "subject_name": "Library",
                "subject_type": "L",
                "slots_needed": 1,
            },
            {
                "section_id": 10,
                "section_name": "II CSE-A",
                "subject_id": 202,
                "subject_code": "22CS103",
                "subject_name": "Problem Solving Concepts",
                "subject_type": "P",
                "component": "L",
                "slots_needed": 3,
            },
        ],
        institution_id=1,
        inject_institutional_slots=True,
        apply_academic_normalizations=True,
    )
    lib_items = [item for item in ledger.items if item.activity_type == "LIB"]
    assert len(lib_items) == 1
    assert lib_items[0].subject_code == "22LB001"
    assert lib_items[0].normalized_solver_demand == 1

    ps_items = [item for item in ledger.items if item.subject_code == "22CS103"]
    assert len(ps_items) == 1
    assert ps_items[0].activity_type == "L"
    assert ps_items[0].span_periods == 1


@pytest.mark.no_db
def test_preflight_excludes_zero_demand_stale_faculty_and_reads_multi_faculty():
    faculty_by_id = {
        1: SimpleNamespace(id=1, name="Active Lead", max_hours_per_week=16, availability={"MON": [1, 2]}),
        2: SimpleNamespace(id=2, name="Stale Zero Load", max_hours_per_week=16, availability=None),
        3: SimpleNamespace(id=3, name="Co Faculty", max_hours_per_week=16, availability=None),
    }
    subjects_by_id = {
        11: SimpleNamespace(id=11, code="22CS201", slot_type="L", full_name="Data Structures"),
    }
    assignments = [
        SimpleNamespace(
            section_id=10,
            subject_id=11,
            lecture_slots_needed=3,
            lecture_faculty_id=1,
            tutorial_slots_needed=0,
            tutorial_faculty_id=2,  # stale link on 0-demand component
            lab_slots_needed=0,
            lab_lead_faculty_id=None,
            lab_co_faculty_ids=[],
        )
    ]
    mfa = [
        SimpleNamespace(
            section_id=10,
            subject_id=11,
            component="L",
            primary_faculty_id=1,
            co_faculty_ids=[3],
        )
    ]
    curriculum_rows = [
        {
            "canonical_key": "1:1:10:11:L",
            "section_id": 10,
            "section_name": "II CSE-A",
            "subject_id": 11,
            "subject_code": "22CS201",
            "component": "L",
            "faculty_id": "",
            "faculty_state": "UNASSIGNED",
        }
    ]

    report = diagnose_missing_faculty_references(
        curriculum_rows,
        assignments,
        faculty_by_id=faculty_by_id,
        subjects_by_id=subjects_by_id,
        multi_faculty_assignments=mfa,
    )
    assert report["stale_zero_demand_links_count"] == 1
    assert report["stale_zero_demand_faculty_links"][0]["faculty_id"] == 2
    cand_ids = report["items"][0]["same_subject_component_reference_candidate_ids"]
    assert 2 not in cand_ids
    assert 1 in cand_ids
    assert 3 in cand_ids


@pytest.mark.no_db
def test_conflict_checker_span_occupancy_catches_unexpanded_overlap_without_false_p5(monkeypatch):
    monkeypatch.setattr(ConstraintContextService, "get_compiled_custom_rules", staticmethod(lambda: []))
    checker = ConflictChecker()

    # Case A: unexpanded P3 span=2 session collides at P4
    overlap_report = checker.detect([
        {
            "id": "lab-span2",
            "day": "MON",
            "period": 3,
            "span_periods": 2,
            "section": "II CSE-A",
            "subject_code": "22CS201(P)",
            "subject_type": "P",
            "faculty": "Dr. Alpha",
            "room": "CLAB-1",
        },
        {
            "id": "p4-clash",
            "day": "MON",
            "period": 4,
            "span_periods": 1,
            "section": "II CSE-B",
            "subject_code": "22CS202(P)",
            "subject_type": "P",
            "faculty": "Dr. Beta",
            "room": "CLAB-1",
        },
    ])
    assert overlap_report.physical_room_clashes == 1

    # Case B: explicit DB period rows (P3 + P4 both with span=2) must NOT self-clash at P4 or spill to P5
    explicit_rows_report = checker.detect([
        {
            "id": "row-p3",
            "day": "MON",
            "period": 3,
            "span_periods": 2,
            "section": "II CSE-A",
            "subject_code": "22CS201(P)",
            "subject_type": "P",
            "faculty": "Dr. Alpha",
            "room": "CLAB-1",
        },
        {
            "id": "row-p4",
            "day": "MON",
            "period": 4,
            "span_periods": 2,
            "section": "II CSE-A",
            "subject_code": "22CS201(P)",
            "subject_type": "P",
            "faculty": "Dr. Alpha",
            "room": "CLAB-1",
        },
        {
            "id": "row-p5-next",
            "day": "MON",
            "period": 5,
            "span_periods": 1,
            "section": "II CSE-B",
            "subject_code": "22CS203",
            "subject_type": "P",
            "faculty": "Dr. Gamma",
            "room": "CLAB-1",
        },
    ])
    assert explicit_rows_report.physical_room_clashes == 0
    assert explicit_rows_report.student_clashes == 0
    assert explicit_rows_report.faculty_clashes == 0

    # Case C: unexpanded span=2 at WED P6 covers P7 -> triggers HC-09 special slot check
    # and Period-8 span=2 overflows Period-8 bounds -> triggers LAB_CONTINUITY clash
    extended_span_report = checker.detect(
        [
            {
                "id": "wed-p6-span2",
                "day": "WED",
                "period": 6,
                "span_periods": 2,
                "section": "II CSE-A",
                "subject_code": "22CS201(P)",
                "subject_type": "P",
                "faculty": "Dr. Alpha",
                "room": "CLAB-1",
            },
            {
                "id": "mon-p8-overflow",
                "day": "MON",
                "period": 8,
                "span_periods": 2,
                "section": "II CSE-A",
                "subject_code": "22CS201(P)",
                "subject_type": "P",
                "faculty": "Dr. Alpha",
                "room": "CLAB-1",
            },
        ],
        check_extended_rules=True,
    )
    assert extended_span_report.special_slot_clashes >= 1
    assert extended_span_report.lab_continuity_clashes >= 1


@pytest.mark.asyncio
async def test_redis_cache_delete_json_evicts_in_memory_fallback(monkeypatch):
    from app.core.redis_cache import RedisCacheManager

    monkeypatch.setattr(RedisCacheManager, "get_client", classmethod(lambda cls: None))
    await RedisCacheManager.set_json("cache:timetable:versions:list:1", [{"id": 1}], institution_id=1)
    assert await RedisCacheManager.get_json("cache:timetable:versions:list:1", institution_id=1) == [{"id": 1}]
    await RedisCacheManager.delete_json("cache:timetable:versions:list:1", institution_id=1)
    assert await RedisCacheManager.get_json("cache:timetable:versions:list:1", institution_id=1) is None
