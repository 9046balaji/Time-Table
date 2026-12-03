"""Field-level persistence and fresh-readback coverage for academic-year dates."""

from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.auth import create_access_token
from app.core.database import get_auth_db, get_db
from app.core.security import hash_password
from app.core.redis_cache import RedisCacheManager
from app.models.user import User
from main import app


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_academic_year_dates_validate_persist_and_read_back(async_db_session, monkeypatch):
    """The saved dates must survive a new list request and invalid edits must not persist."""
    async_db_session.add(
        User(
            institution_id=1,
            email="p4-academic-year-roundtrip@vfstr.test",
            password_hash=hash_password("P4-Roundtrip-Fixture-Only-2026!"),
            role="INSTITUTION_ADMIN",
            is_active=True,
        )
    )
    await async_db_session.flush()

    async def override_db():
        yield async_db_session

    class TestRedis:
        async def get(self, key):
            return None

        async def keys(self, pattern="*"):
            return []

        async def delete(self, *keys):
            return len(keys)

    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: TestRedis()))
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_db] = override_db
    token = create_access_token(
        {
            "sub": "p4-academic-year-roundtrip@vfstr.test",
            "institution_id": 1,
            "role": "INSTITUTION_ADMIN",
            "dept_id": 1,
        },
        issued_at=datetime.now(timezone.utc) - timedelta(seconds=5),
    )

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            existing = await client.get("/api/v1/configure/academic-years")
            assert existing.status_code == 200, existing.text
            used = {(row["year"], row["semester"]) for row in existing.json()}
            year = next((candidate for candidate in range(2199, 1999, -1) if (candidate, 3) not in used), None)
            assert year is not None, "test fixture has no unused year/semester identity"

            created = await client.post(
                "/api/v1/configure/academic-years",
                json={
                    "year": year,
                    "semester": 3,
                    "label": "P4 date roundtrip",
                    "is_current": False,
                    "start_date": f"{year}-08-01",
                    "end_date": f"{year}-12-20",
                },
            )
            assert created.status_code in (200, 201), created.text
            year_id = created.json()["id"]

            updated = await client.put(
                f"/api/v1/configure/academic-years/{year_id}",
                json={"label": "P4 dates verified", "start_date": f"{year}-08-15", "end_date": f"{year}-12-22"},
            )
            assert updated.status_code == 200, updated.text

            # A separate request proves persisted read-back rather than trusting
            # only the immediate write response or client-side editor state.
            reloaded = await client.get("/api/v1/configure/academic-years")
            assert reloaded.status_code == 200, reloaded.text
            saved = next(row for row in reloaded.json() if row["id"] == year_id)
            assert saved["label"] == "P4 dates verified"
            assert saved["start_date"] == f"{year}-08-15"
            assert saved["end_date"] == f"{year}-12-22"

            invalid = await client.put(
                f"/api/v1/configure/academic-years/{year_id}",
                json={"start_date": f"{year}-12-23"},
            )
            assert invalid.status_code == 409, invalid.text

            after_rejection = await client.get("/api/v1/configure/academic-years")
            persisted = next(row for row in after_rejection.json() if row["id"] == year_id)
            assert persisted["start_date"] == f"{year}-08-15"
            assert persisted["end_date"] == f"{year}-12-22"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_auth_db, None)
