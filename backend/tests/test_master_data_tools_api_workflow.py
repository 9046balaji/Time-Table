"""Isolated API acceptance for CSV import, snapshot export and reversible bulk state."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import get_db
from app.models.room import Room
from main import app


@pytest.mark.asyncio
async def test_csv_import_export_and_bulk_undo_round_trip_on_isolated_database(async_db_session):
    """Exercise the API contract using the in-memory SQLite fixture, never live rows."""

    async def override_get_db():
        yield async_db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            csv_bytes = b"code,room_type,capacity,block,is_available\nTEST-WORKFLOW-01,classroom,42,Test Wing,true\n"

            preview = await client.post(
                "/api/v1/configure/import-csv/preview?entity_type=rooms",
                files={"file": ("rooms.csv", csv_bytes, "text/csv")},
            )
            assert preview.status_code == 200, preview.text
            assert preview.json() == {
                "entity_type": "rooms",
                "valid_count": 1,
                "total_rows": 1,
                "accepted_rows": [2],
                "errors": [],
                "can_commit": True,
            }
            assert (await async_db_session.execute(
                select(Room).where(Room.code == "TEST-WORKFLOW-01")
            )).scalar_one_or_none() is None

            imported = await client.post(
                "/api/v1/configure/import-csv?entity_type=rooms",
                files={"file": ("rooms.csv", csv_bytes, "text/csv")},
            )
            assert imported.status_code == 200, imported.text
            assert imported.json()["success"] is True
            assert imported.json()["imported_count"] == 1
            room = (await async_db_session.execute(
                select(Room).where(Room.code == "TEST-WORKFLOW-01")
            )).scalar_one()
            room_id = room.id
            assert room.capacity == 42
            assert room.is_available is True

            invalid_csv = (
                b"code,room_type,capacity,block,is_available\n"
                b"TEST-WORKFLOW-02,classroom,24,Test Wing,true\n"
                b"TEST-WORKFLOW-03,classroom,5001,Test Wing,true\n"
            )
            invalid_preview = await client.post(
                "/api/v1/configure/import-csv/preview?entity_type=rooms",
                files={"file": ("rooms.csv", invalid_csv, "text/csv")},
            )
            assert invalid_preview.status_code == 200, invalid_preview.text
            assert invalid_preview.json()["can_commit"] is False
            rejected = await client.post(
                "/api/v1/configure/import-csv?entity_type=rooms",
                files={"file": ("rooms.csv", invalid_csv, "text/csv")},
            )
            assert rejected.status_code == 200, rejected.text
            assert rejected.json()["success"] is False
            assert rejected.json()["imported_count"] == 0
            assert (await async_db_session.execute(
                select(Room).where(Room.code == "TEST-WORKFLOW-02")
            )).scalar_one_or_none() is None

            snapshot_response = await client.get("/api/v1/configure/export-data")
            assert snapshot_response.status_code == 200, snapshot_response.text
            snapshot = snapshot_response.json()
            assert any(record.get("id") == room_id for record in snapshot.get("rooms", []))

            room = (await async_db_session.execute(
                select(Room).where(Room.id == room_id)
            )).scalar_one()
            previous_revision = room.updated_at.isoformat()
            impact = await client.get(
                f"/api/v1/configure/impact?entity_type=rooms&entity_id={room_id}"
            )
            assert impact.status_code == 200, impact.text
            assert impact.json()["affected_versions"] == []

            applied = await client.post(
                "/api/v1/configure/bulk-state",
                json={
                    "entity_type": "rooms",
                    "changes": [{"id": room_id, "value": False, "expected_updated_at": previous_revision}],
                    "reason": "isolated API workflow acceptance",
                },
            )
            assert applied.status_code == 200, applied.text
            applied_result = applied.json()
            assert applied_result["changed_count"] == 1
            assert applied_result["undo_changes"][0]["value"] is True
            assert (await async_db_session.execute(
                select(Room).where(Room.id == room_id)
            )).scalar_one().is_available is False

            undone = await client.post(
                "/api/v1/configure/bulk-state",
                json={
                    "entity_type": applied_result["entity_type"],
                    "changes": applied_result["undo_changes"],
                    "reason": "undo isolated API workflow acceptance",
                },
            )
            assert undone.status_code == 200, undone.text
            assert (await async_db_session.execute(
                select(Room).where(Room.id == room_id)
            )).scalar_one().is_available is True

            stale_apply = await client.post(
                "/api/v1/configure/bulk-state",
                json={
                    "entity_type": "rooms",
                    "changes": [{"id": room_id, "value": False, "expected_updated_at": previous_revision}],
                    "reason": "stale batch must not overwrite the restored record",
                },
            )
            assert stale_apply.status_code == 409, stale_apply.text
            still_available = (await async_db_session.execute(
                select(Room).where(Room.id == room_id)
            )).scalar_one()
            assert still_available.is_available is True
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_unclosed_csv_quote_is_rejected_without_importing_partial_room(async_db_session):
    async def override_get_db():
        yield async_db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            malformed_csv = b'code\n"X\n'
            preview = await client.post(
                "/api/v1/configure/import-csv/preview?entity_type=rooms",
                files={"file": ("rooms.csv", malformed_csv, "text/csv")},
            )
            assert preview.status_code == 200, preview.text
            assert preview.json()["can_commit"] is False
            assert preview.json()["accepted_rows"] == []

            imported = await client.post(
                "/api/v1/configure/import-csv?entity_type=rooms",
                files={"file": ("rooms.csv", malformed_csv, "text/csv")},
            )
            assert imported.status_code == 200, imported.text
            assert imported.json()["success"] is False
            assert imported.json()["imported_count"] == 0
            assert (await async_db_session.execute(
                select(Room).where(Room.code == '"X')
            )).scalar_one_or_none() is None

            malformed_assignment_csv = (
                b"section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed\n"
                b'"1,2,1,0,0\n'
            )
            assignment_preview = await client.post(
                "/api/v1/configure/import-csv/preview?entity_type=assignments",
                files={"file": ("assignments.csv", malformed_assignment_csv, "text/csv")},
            )
            assert assignment_preview.status_code == 200, assignment_preview.text
            assert assignment_preview.json()["can_commit"] is False
            assignment_import = await client.post(
                "/api/v1/configure/import-csv?entity_type=assignments",
                files={"file": ("assignments.csv", malformed_assignment_csv, "text/csv")},
            )
            assert assignment_import.status_code == 200, assignment_import.text
            assert assignment_import.json()["success"] is False
            assert assignment_import.json()["imported_count"] == 0
    finally:
        app.dependency_overrides.pop(get_db, None)
