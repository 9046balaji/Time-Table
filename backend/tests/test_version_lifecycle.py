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

