"""Synthetic SQLite acceptance for authenticated calendar publication routes."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.auth import create_access_token
from app.core.database import get_auth_db, get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.academic_year import AcademicYear
from app.models.calendar_exception import CalendarEventSeries, CalendarPublicationApproval
from app.models.institution import Institution
from app.models.timetable import TimetableVersion
from app.models.user import User
from app.services.session_compatibility_bridge import snapshot_digest
from app.api.v1.export import router as export_router


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_calendar_publish_route_is_authenticated_and_tenant_scoped(async_db_session, monkeypatch):
    """Run the real route and publication service against only the in-memory test DB."""
    try:
        from backend.tests.test_p04_session_contract import make_bridge_fixture
    except ImportError:
        from test_p04_session_contract import make_bridge_fixture
    from app.core.redis_cache import RedisCacheManager

    class SyntheticAuthRedis:
        async def get(self, _key):
            return None

    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: SyntheticAuthRedis()))

    # async_db_session comes from the repository's function-scoped in-memory SQLite
    # engine; no routed PostgreSQL fixture or shared application database is used.
    engine = async_db_session.bind
    assert engine is not None and engine.url.database in (None, "", ":memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    tenant_b = Institution(name="Synthetic tenant B", short_name="SYNTHB")
    async_db_session.add(tenant_b)
    await async_db_session.flush()
    tenant_ids = (1, int(tenant_b.id))

    versions: dict[int, int] = {}
    actors: dict[int, str] = {}
    original_session_tenant = async_db_session.info.get("institution_id")
    for tenant_id in tenant_ids:
        tenant_token = set_current_institution_id(tenant_id)
        async_db_session.info["institution_id"] = tenant_id
        try:
            year = AcademicYear(
                institution_id=tenant_id,
                year=2026,
                semester=1,
                label=f"Synthetic {tenant_id} 2026",
                is_current=True,
                start_date=date(2026, 1, 1),
            )
            async_db_session.add(year)
            actor = User(
                institution_id=tenant_id,
                email=f"publisher-{tenant_id}@example.test",
                password_hash="synthetic-only",
                role="ADMIN",
                is_active=True,
            )
            async_db_session.add(actor)
            await async_db_session.flush()

            snapshot = make_bridge_fixture()[-1]
            calendar = snapshot.calendar.model_copy(update={
                "institution_id": tenant_id,
                "academic_year_id": year.year,
            })
            sessions = tuple(item.model_copy(update={
                "institution_id": tenant_id,
                "academic_year_id": year.year,
            }) for item in snapshot.sessions)
            snapshot = snapshot.model_copy(update={
                "calendar": calendar,
                "sessions": sessions,
                "content_sha256": "",
            })
            snapshot = snapshot.model_copy(update={"content_sha256": snapshot_digest(snapshot)})
            version = TimetableVersion(
                institution_id=tenant_id,
                academic_year_id=year.id,
                version_label=f"SYNTH-{tenant_id}",
                valid_from=date(2026, 1, 1),
                is_current=True,
                source="MANUAL",
                session_contract_snapshot=snapshot.model_dump(mode="json"),
            )
            async_db_session.add(version)
            await async_db_session.flush()
        finally:
            reset_current_institution_id(tenant_token)
        versions[tenant_id] = int(version.id)
        actors[tenant_id] = str(actor.email)
    async_db_session.info["institution_id"] = original_session_tenant
    await async_db_session.commit()

    selected_tenant = {"id": 1}

    async def override_session():
        async with factory() as session:
            session.info["institution_id"] = selected_tenant["id"]
            yield session

    test_app = FastAPI()
    test_app.include_router(export_router, prefix="/api/v1/export")
    test_app.dependency_overrides[get_db] = override_session
    test_app.dependency_overrides[get_auth_db] = override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            selected_tenant["id"] = tenant_ids[0]
            headers_a = {"Authorization": "Bearer " + create_access_token({
                "sub": actors[tenant_ids[0]],
                "role": "ADMIN",
                "institution_id": tenant_ids[0],
            })}
            own_a = await client.post(
                f"/api/v1/export/ical/versions/{versions[tenant_ids[0]]}/publish",
                headers=headers_a,
                json={"approval_ref": "SYNTH-A-APPROVAL", "provenance": "synthetic route acceptance"},
            )
            assert own_a.status_code == 200, own_a.text
            assert own_a.json()["status"] == "PUBLISHED"
            assert own_a.json()["series_created"] == 1

            selected_tenant["id"] = tenant_ids[1]
            headers_b = {"Authorization": "Bearer " + create_access_token({
                "sub": actors[tenant_ids[1]],
                "role": "ADMIN",
                "institution_id": tenant_ids[1],
            })}
            foreign_a = await client.post(
                f"/api/v1/export/ical/versions/{versions[tenant_ids[0]]}/publish",
                headers=headers_b,
                json={"approval_ref": "SYNTH-B-FOREIGN", "provenance": "cross-tenant denial check"},
            )
            assert foreign_a.status_code == 409, foreign_a.text
            assert foreign_a.json()["detail"] == "Timetable version was not found in this tenant."

            own_b = await client.post(
                f"/api/v1/export/ical/versions/{versions[tenant_ids[1]]}/publish",
                headers=headers_b,
                json={"approval_ref": "SYNTH-B-APPROVAL", "provenance": "synthetic route acceptance"},
            )
            assert own_b.status_code == 200, own_b.text
            assert own_b.json()["status"] == "PUBLISHED"
            assert own_b.json()["series_created"] == 1

        approvals = (await async_db_session.execute(select(
            CalendarPublicationApproval.institution_id,
            CalendarPublicationApproval.version_id,
        ))).all()
        assert set(approvals) == {
            (tenant_ids[0], versions[tenant_ids[0]]),
            (tenant_ids[1], versions[tenant_ids[1]]),
        }
        foreign_series = await async_db_session.scalar(select(CalendarEventSeries.id).where(
            CalendarEventSeries.institution_id == tenant_ids[1],
            CalendarEventSeries.version_id == versions[tenant_ids[0]],
        ))
        assert foreign_series is None
    finally:
        test_app.dependency_overrides.clear()
