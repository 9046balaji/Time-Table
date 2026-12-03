"""Isolated API read-after-write contract for institution metadata."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.auth import get_current_user
from app.core.database import get_db
from main import app


@pytest.mark.asyncio
async def test_institution_metadata_update_is_visible_from_fresh_get(async_db_session):
    """A successful update must survive the write request and be visible on a separate read."""

    async def override_get_db():
        yield async_db_session

    async def override_user():
        return {
            "sub": "metadata-admin@example.test",
            "role": "SUPER_ADMIN",
            "institution_id": 1,
        }

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            update = await client.put(
                "/api/v1/institutions/1",
                json={
                    "domain": "metadata-roundtrip.example.test",
                    "country": "IN",
                    "timezone": "Asia/Kolkata",
                    "academic_year_start_month": 8,
                },
            )
            assert update.status_code == 200, update.text

            fresh_read = await client.get("/api/v1/institutions/1")

        assert fresh_read.status_code == 200, fresh_read.text
        body = fresh_read.json()
        assert body["domain"] == "metadata-roundtrip.example.test"
        assert body["country"] == "IN"
        assert body["timezone"] == "Asia/Kolkata"
        assert body["academic_year_start_month"] == 8
        assert body["id"] == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
