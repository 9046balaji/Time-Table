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
