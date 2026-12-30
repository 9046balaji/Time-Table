import pytest
import os
import sys
from httpx import AsyncClient, ASGITransport

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import get_db
from main import app


@pytest.mark.asyncio
async def test_version_batch_delete_and_restore_lifecycle(async_db_session):
    async def _override_get_db():
        yield async_db_session

    app.dependency_overrides[get_db] = _override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Create 3 Dummy Versions
            create_res = await client.post(
                "/api/v1/timetable/versions/create-dummy",
                json={"names": ["TEST-DUMMY-V1", "TEST-DUMMY-V2", "TEST-DUMMY-V3"]}
            )
            assert create_res.status_code == 200
            created_dummies = create_res.json()
            assert len(created_dummies) == 3
            v1_id = created_dummies[0]["id"]
            v2_id = created_dummies[1]["id"]
            v3_id = created_dummies[2]["id"]

            # 2. Verify they show up in active versions list
            list_res = await client.get("/api/v1/timetable/versions?nocache=1")
            assert list_res.status_code == 200
            active_ids = [v["id"] for v in list_res.json()]
            assert v1_id in active_ids
            assert v2_id in active_ids
            assert v3_id in active_ids

            # 3. Batch Archive/Delete V1 and V2
            delete_res = await client.post(
                "/api/v1/timetable/versions/batch-delete",
                json={"version_ids": [v1_id, v2_id], "deleted_by": "TestCoordinator"}
            )
            assert delete_res.status_code == 200
            del_data = delete_res.json()
            assert del_data["success"] is True
            assert del_data["archived_count"] == 2

            # 4. Verify V1 and V2 are gone from active versions list, but V3 remains
            list_after_del = await client.get("/api/v1/timetable/versions?nocache=1")
            active_ids_after = [v["id"] for v in list_after_del.json()]
            assert v1_id not in active_ids_after
            assert v2_id not in active_ids_after
            assert v3_id in active_ids_after

            # 5. Check Archived Versions in Backup Storage
            archived_res = await client.get("/api/v1/timetable/versions/archived")
            assert archived_res.status_code == 200
            archived_list = archived_res.json()
            archived_orig_ids = [b["original_version_id"] for b in archived_list]
            assert v1_id in archived_orig_ids
            assert v2_id in archived_orig_ids

            # Find backup_id for V1
            v1_backup = next(b for b in archived_list if b["original_version_id"] == v1_id)
            v1_backup_id = v1_backup["backup_id"]

            # 6. Restore V1 from Backup
            restore_res = await client.post(f"/api/v1/timetable/versions/{v1_backup_id}/restore")
            assert restore_res.status_code == 200
            restore_data = restore_res.json()
            assert restore_data["success"] is True
            restored_id = restore_data["restored_version_id"]

            # 7. Verify restored version is back in active list
            list_after_restore = await client.get("/api/v1/timetable/versions?nocache=1")
            active_ids_restored = [v["id"] for v in list_after_restore.json()]
            assert restored_id in active_ids_restored

            # 8. Verify V1 is no longer in archived list
            archived_res2 = await client.get("/api/v1/timetable/versions/archived")
            archived_orig_ids2 = [b["backup_id"] for b in archived_res2.json()]
            assert v1_backup_id not in archived_orig_ids2

            # 9. Clean up V3 and V2 backup
            await client.delete(f"/api/v1/timetable/versions/{v3_id}")
            v2_backup = next(b for b in archived_res2.json() if b["original_version_id"] == v2_id)
            await client.delete(f"/api/v1/timetable/versions/archived/{v2_backup['backup_id']}/permanent")

    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_version_delete_with_faculty_mappings(async_db_session):
    """
    Regression test: ensures archiving and restoring a timetable version with
    TimetableEntryFaculty records succeeds and does not raise
    AttributeError: 'TimetableEntryFaculty' object has no attribute 'role'.
    """
    from datetime import time as dt_time
    from app.models.academic_year import AcademicYear
    from app.models.department import Department
    from app.models.branch import Branch
    from app.models.section import Section
    from app.models.faculty import Faculty
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.models.clash_report import ClashReport
    from app.services.version_lifecycle_service import VersionLifecycleService

    ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
    dept = Department(name="ACSE", code="ACSE")
    async_db_session.add_all([ay, dept])
    await async_db_session.flush()

    branch = Branch(dept_id=dept.id, code="CSE", name="CSE")
    async_db_session.add(branch)
    await async_db_session.flush()

    sec = Section(
        name="IV-AIML-A",
        label="A",
        year_level=4,
        branch_id=branch.id,
        academic_year_id=ay.id
    )
    fac = Faculty(dept_id=dept.id, name="Dr. Rao", email="rao@vfstr.ac.in")
    slot = TimeSlot(
        day="MON",
        period=1,
        start_time=dt_time(8, 15),
        end_time=dt_time(9, 5)
    )
    async_db_session.add_all([sec, fac, slot])
    await async_db_session.flush()

    ver = TimetableVersion(
        academic_year_id=ay.id,
        version_label="TEST-FAC-V1",
        is_current=False,
        source="TEST"
    )
    async_db_session.add(ver)
    await async_db_session.flush()

    entry = TimetableEntry(
        timetable_version_id=ver.id,
        section_id=sec.id,
        time_slot_id=slot.id,
        entry_type="L",
        faculty_ids=[fac.id]
    )
    async_db_session.add(entry)
    await async_db_session.flush()

    tef = TimetableEntryFaculty(
        timetable_entry_id=entry.id,
        faculty_id=fac.id,
        role_type="LEAD"
    )
    async_db_session.add(tef)

    clash = ClashReport(
        timetable_version_id=ver.id,
        clash_type="ROOM",
        day="MON",
        period_id=1,
        message="Test clash"
    )
    async_db_session.add(clash)
    await async_db_session.commit()

    # Test archiving/deleting version (batch delete invokes archive_version)
    del_res = await VersionLifecycleService.batch_archive_versions(
        async_db_session, [ver.id], deleted_by="Tester"
    )
    assert del_res["success"] is True
    assert del_res["archived_count"] == 1
    backup_id = del_res["results"][0]["backup_id"]

    # Test restoring version
    restore_res = await VersionLifecycleService.restore_version(async_db_session, backup_id)
    assert restore_res["success"] is True
    assert restore_res["slots_restored"] == 1


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_batch_restore_rolls_back_when_later_backup_fails(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from app.services.version_lifecycle_service import VersionLifecycleService

    db = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    restore_one = AsyncMock(side_effect=[
        ({"success": True, "restored_version_id": 101}, 4),
        HTTPException(status_code=404, detail="missing backup"),
    ])
    monkeypatch.setattr(VersionLifecycleService, "_restore_version_in_transaction", restore_one)

    with pytest.raises(HTTPException) as error:
        await VersionLifecycleService.batch_restore_versions(db, [10, 11])

    assert error.value.status_code == 404
    assert restore_one.await_count == 2
    db.commit.assert_not_awaited()
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_batch_restore_commits_once_after_all_versions_are_staged(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.version_lifecycle_service import VersionLifecycleService

    db = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    monkeypatch.setattr(
        VersionLifecycleService,
        "_restore_version_in_transaction",
        AsyncMock(side_effect=[
            ({"success": True, "restored_version_id": 101}, 4),
            ({"success": True, "restored_version_id": 102}, 4),
        ]),
    )
    invalidate_cache = AsyncMock()
    monkeypatch.setattr(VersionLifecycleService, "_invalidate_restored_version_cache", invalidate_cache)

    result = await VersionLifecycleService.batch_restore_versions(db, [10, 11])

    assert result["restored_count"] == 2
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()
    invalidate_cache.assert_awaited_once_with(4)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_batch_restore_rejects_duplicate_backup_ids_before_staging(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from app.services.version_lifecycle_service import VersionLifecycleService

    db = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    restore_one = AsyncMock()
    monkeypatch.setattr(VersionLifecycleService, "_restore_version_in_transaction", restore_one)

    with pytest.raises(HTTPException) as error:
        await VersionLifecycleService.batch_restore_versions(db, [10, 10])

    assert error.value.status_code == 400
    restore_one.assert_not_awaited()
    db.commit.assert_not_awaited()
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_archive_and_restore_preserve_version_snapshots_and_solver_lineage(async_db_session):
    from datetime import time as dt_time
    from app.models.academic_year import AcademicYear
    from app.models.solver_run import SolverRun
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.models.timetable_backup import TimetableVersionBackup
    from app.services.version_lifecycle_service import VersionLifecycleService
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    academic_year = AcademicYear(
        institution_id=1,
        year=2098,
        semester=1,
        label="ArchiveSnapshot2098",
        is_current=False,
    )
    solver_run = SolverRun(institution_id=1, algorithm="CP-SAT", status="completed")
    async_db_session.add_all([academic_year, solver_run])
    await async_db_session.flush()
    persisted_slot = TimeSlot(
        institution_id=1,
        academic_year_id=academic_year.id,
        shift_code="REGULAR",
        day="MON",
        period=1,
        slot_label="P1",
        start_time=dt_time(8, 0),
        end_time=dt_time(8, 50),
    )
    async_db_session.add(persisted_slot)
    await async_db_session.flush()
    period_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=academic_year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": 1, "shift_id": "REGULAR",
            "start_time": "08:00", "end_time": "08:50",
            "start_minutes": 480, "end_minutes": 530,
        }],
        blocked_intervals=[],
    )
    constraint_snapshot = {"source": "focused-archive-snapshot-test", "revision": 4}
    session_snapshot = {"fixture": "preserve-opaque-session-snapshot", "content_sha256": "fixture"}
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=academic_year.id,
        version_label="ARCHIVE-SNAPSHOT-ROUNDTRIP",
        source="SOLVER",
        is_current=False,
        solver_run_id=solver_run.id,
        period_config_snapshot=period_snapshot,
        constraint_config_snapshot=constraint_snapshot,
        session_contract_snapshot=session_snapshot,
    )
    async_db_session.add(version)
    await async_db_session.commit()
    version_id = version.id

    archived = await VersionLifecycleService.archive_version(
        async_db_session, version_id, deleted_by="FocusedRegression",
    )
    backup_id = archived["backup_id"]
    backup = await async_db_session.get(TimetableVersionBackup, backup_id)
    assert backup is not None
    assert backup.solver_run_id == solver_run.id
    assert backup.period_config_snapshot == period_snapshot
    assert backup.constraint_config_snapshot == constraint_snapshot
    assert backup.session_contract_snapshot == session_snapshot

    restored, _tenant_id = await VersionLifecycleService._restore_version_in_transaction(
        async_db_session, backup_id,
    )
    restored_version = await async_db_session.get(TimetableVersion, restored["restored_version_id"])
    assert restored_version is not None
    assert restored_version.solver_run_id == solver_run.id
    assert restored_version.period_config_snapshot == period_snapshot
    assert restored_version.constraint_config_snapshot == constraint_snapshot
    assert restored_version.session_contract_snapshot == session_snapshot
    assert restored["calendar_snapshot_status"] == "PRESERVED_UNVERIFIED"
    assert restored["session_contract_status"] == "PRESERVED_UNVERIFIED"

    # Verify the archive/restore copy is usable by both historical consumers:
    # exact TimeSlot resolution and the authenticated version-calendar API.
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    resolved_slots = await resolve_version_calendar_time_slots(
        async_db_session,
        institution_id=1,
        version_id=restored_version.id,
        shift_code="REGULAR",
    )
    assert [(slot.id, slot.day, slot.period, slot.start_time, slot.end_time) for slot in resolved_slots] == [
        (persisted_slot.id, "MON", 1, dt_time(8, 0), dt_time(8, 50)),
    ]

    from app.api.v1.timetable import get_timetable_version_calendar
    async_db_session.info["institution_id"] = 1
    api_calendar = await get_timetable_version_calendar(restored_version.id, async_db_session)
    assert api_calendar["status"] == "VERIFIED"
    assert api_calendar["snapshot"] == period_snapshot
    await async_db_session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate_day,candidate_period", [("SUN", 1), ("MON", 9)])
async def test_publish_rejects_coordinates_missing_from_version_calendar(
    async_db_session, candidate_day, candidate_period
):
    """A dynamic-looking coordinate outside the immutable version calendar cannot publish."""
    from datetime import time as dt_time
    from fastapi import HTTPException
    from app.models.academic_year import AcademicYear
    from app.models.department import Department
    from app.models.branch import Branch
    from app.models.section import Section
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.services.version_lifecycle_service import VersionLifecycleService
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    ay = AcademicYear(year=2026, semester=1, label="Publish Calendar Regression")
    dept = Department(name="Publish Calendar Dept", code="PCD")
    async_db_session.add_all([ay, dept])
    await async_db_session.flush()
    branch = Branch(dept_id=dept.id, code="PC", name="Publish Calendar Branch")
    async_db_session.add(branch)
    await async_db_session.flush()
    section = Section(
        institution_id=1,
        name="II-PC-A",
        label="A",
        year_level=2,
        branch_id=branch.id,
        academic_year_id=ay.id,
    )
    async_db_session.add(section)
    await async_db_session.flush()

    # The version calendar allows only MON/P1. The candidate uses SUN or P9.
    candidate_slot = TimeSlot(
        institution_id=1,
        day=candidate_day,
        period=candidate_period,
        start_time=dt_time(8, 0),
        end_time=dt_time(8, 50),
    )
    async_db_session.add(candidate_slot)
    await async_db_session.flush()
    calendar_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=ay.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": 1, "shift_id": "REGULAR",
            "start_time": "08:00", "end_time": "08:50",
            "start_minutes": 480, "end_minutes": 530,
        }],
        blocked_intervals=[],
    )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=ay.id,
        version_label=f"PUBLISH-CALENDAR-{candidate_day}-{candidate_period}",
        is_current=False,
        source="TEST",
        period_config_snapshot=calendar_snapshot,
        constraint_config_snapshot={"source": "focused-regression"},
    )
    async_db_session.add(version)
    await async_db_session.flush()
    async_db_session.add(TimetableEntry(
        institution_id=1,
        timetable_version_id=version.id,
        section_id=section.id,
        time_slot_id=candidate_slot.id,
        raw_subject_text="CALTEST101",
        entry_type="L",
    ))
    await async_db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        await VersionLifecycleService.publish_version(
            async_db_session,
            version.id,
            enforce_section_coverage=False,
            enforce_snapshots=True,
            enforce_room_completeness=False,
        )
    assert exc_info.value.status_code == 400
    assert "calendar-coordinate unevaluated row(s)" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_version_calendar_slots_are_scoped_by_year_shift_and_clock_interval(async_db_session):
    from datetime import time as dt_time
    from sqlalchemy import select
    from app.models.academic_year import AcademicYear
    from app.models.campus import CalendarShift
    from app.models.time_slot import TimeSlot
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots

    ay1 = AcademicYear(year=2026, semester=1, label="Calendar Slot Scope 1")
    ay2 = AcademicYear(year=2027, semester=1, label="Calendar Slot Scope 2")
    async_db_session.add_all([ay1, ay2])
    await async_db_session.flush()
    async_db_session.add_all([
        CalendarShift(institution_id=1, academic_year_id=ay1.id, code="MORNING", name="Morning"),
        CalendarShift(institution_id=1, academic_year_id=ay1.id, code="EVENING", name="Evening"),
        CalendarShift(institution_id=1, academic_year_id=ay2.id, code="MORNING", name="Morning"),
    ])
    await async_db_session.flush()

    morning = await ensure_version_calendar_time_slots(
        async_db_session,
        institution_id=1,
        academic_year_id=ay1.id,
        shift_code="MORNING",
        teaching_slots=[{
            "day": "SUN", "period": 9, "shift_id": "MORNING",
            "start_time": "08:00", "end_time": "08:50",
        }],
    )
    evening = await ensure_version_calendar_time_slots(
        async_db_session,
        institution_id=1,
        academic_year_id=ay1.id,
        shift_code="EVENING",
        teaching_slots=[{
            "day": "SUN", "period": 9, "shift_id": "EVENING",
            "start_time": "18:00", "end_time": "18:50",
        }],
    )
    next_year = await ensure_version_calendar_time_slots(
        async_db_session,
        institution_id=1,
        academic_year_id=ay2.id,
        shift_code="MORNING",
        teaching_slots=[{
            "day": "SUN", "period": 9, "shift_id": "MORNING",
            "start_time": "08:00", "end_time": "08:50",
        }],
    )
    repeated = await ensure_version_calendar_time_slots(
        async_db_session,
        institution_id=1,
        academic_year_id=ay1.id,
        shift_code="MORNING",
        teaching_slots=[{
            "day": "SUN", "period": 9, "shift_id": "MORNING",
            "start_time": "08:00", "end_time": "08:50",
        }],
    )
    assert len({morning[("SUN", 9)], evening[("SUN", 9)], next_year[("SUN", 9)]}) == 3
    assert repeated[("SUN", 9)] == morning[("SUN", 9)]
    rows = (await async_db_session.execute(
        select(TimeSlot).where(TimeSlot.id.in_([
            morning[("SUN", 9)], evening[("SUN", 9)], next_year[("SUN", 9)]
        ]))
    )).scalars().all()
    assert {(row.academic_year_id, row.shift_code, row.day, row.period, row.start_time, row.end_time) for row in rows} == {
        (ay1.id, "MORNING", "SUN", 9, dt_time(8, 0), dt_time(8, 50)),
        (ay1.id, "EVENING", "SUN", 9, dt_time(18, 0), dt_time(18, 50)),
        (ay2.id, "MORNING", "SUN", 9, dt_time(8, 0), dt_time(8, 50)),
    }
    with pytest.raises(ValueError, match="not configured for institution"):
        await ensure_version_calendar_time_slots(
            async_db_session,
            institution_id=1,
            academic_year_id=ay1.id,
            shift_code="UNOWNED",
            teaching_slots=[{
                "day": "SUN", "period": 9, "shift_id": "UNOWNED",
                "start_time": "08:00", "end_time": "08:50",
            }],
        )

