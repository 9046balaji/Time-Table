"""Synthetic authenticated HTTP acceptance for tenant-scoped MCP reads."""
from datetime import time

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1.agent import router as agent_router
from app.api.v1.auth import router as auth_router
from app.core.auth import get_current_user
from app.core.database import establish_tenant_context, get_auth_db, get_db
from app.core.redis_cache import RedisCacheManager
from app.core.security import hash_password
from app.models.base import BaseModel

pytestmark = [pytest.mark.no_db, pytest.mark.asyncio]


class _TestRedis:
    async def get(self, key):
        return None


@pytest_asyncio.fixture
async def authenticated_mcp_clients(monkeypatch):
    import importlib

    importlib.import_module("app.models")
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.models.user import User

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)

    password = "SyntheticTenantMCP-Pass-2026!"
    async with session_factory() as session:
        session.add_all([
            Institution(id=11, name="Synthetic North Institute", short_name="SNI", domain="north.synthetic.test"),
            Institution(id=22, name="Synthetic South Institute", short_name="SSI", domain="south.synthetic.test"),
        ])
        await session.commit()

    for institution_id in (11, 22):
        is_north = institution_id == 11
        year_id = 110 if is_north else 220
        department_id = 111 if is_north else 221
        branch_id = 112 if is_north else 222
        room_id = 113 if is_north else 223
        slot_id = 114 if is_north else 224
        version_id = 511 if is_north else 522
        entry_count = 3 if is_north else 2
        label_prefix = "N" if is_north else "S"
        name_prefix = "North" if is_north else "South"
        email = "admin@north.synthetic.test" if is_north else "admin@south.synthetic.test"
        room_code = "N-ROOM" if is_north else "S-ROOM"

        async with session_factory() as session:
            session.info["institution_id"] = institution_id
            session.add_all([
                User(institution_id=institution_id, email=email, password_hash=hash_password(password), role="ADMIN", is_active=True),
                AcademicYear(id=year_id, institution_id=institution_id, year=2026, semester=1,
                             label=f"{name_prefix} 2026-27", is_current=True),
                Department(id=department_id, institution_id=institution_id,
                           code=f"SYN-{label_prefix}", name=f"Synthetic {name_prefix}"),
            ])
            await session.flush()
            session.add_all([
                Branch(id=branch_id, institution_id=institution_id, dept_id=department_id,
                       code=f"{label_prefix}CS", name=f"{name_prefix} Computing"),
                Room(id=room_id, institution_id=institution_id, code=room_code,
                     room_type="classroom", capacity=60, block=name_prefix),
                TimeSlot(id=slot_id, institution_id=institution_id, day="MON", period=1,
                         start_time=time(8, 15), end_time=time(9, 5)),
                TimetableVersion(id=version_id, institution_id=institution_id,
                                 academic_year_id=year_id,
                                 version_label=f"{label_prefix}ORTH-SYNTH" if is_north else "SOUTH-SYNTH",
                                 is_current=True),
            ])
            await session.flush()
            sections = [
                Section(id=(115 if is_north else 225) + index,
                        institution_id=institution_id, branch_id=branch_id, year_level=2,
                        label=f"{label_prefix}{index}", name=f"{name_prefix} Synthetic {index}",
                        strength=20, academic_year_id=year_id)
                for index in range(1, entry_count + 1)
            ]
            session.add_all(sections)
            await session.flush()

            # Distinct collision counts make wrong-tenant reads observable at the HTTP boundary.
            session.add_all([
                TimetableEntry(institution_id=institution_id, timetable_version_id=version_id,
                               section_id=section.id, room_id=room_id, time_slot_id=slot_id,
                               entry_type="L", raw_subject_text="SYNTH101", raw_room_text=room_code)
                for section in sections
            ])
            await session.commit()

    test_app = FastAPI()
    test_app.include_router(auth_router, prefix="/api/v1/auth")
    test_app.include_router(
        agent_router,
        prefix="/api/v1/agent",
        dependencies=[Depends(establish_tenant_context)],
    )

    async def override_auth_db():
        async with session_factory() as session:
            yield session

    async def override_db(current_user=Depends(get_current_user)):
        async with session_factory() as session:
            session.info["institution_id"] = current_user["institution_id"]
            yield session

    test_app.dependency_overrides[get_auth_db] = override_auth_db
    test_app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: _TestRedis()))

    async def no_cache_read(*args, **kwargs):
        return None

    async def no_cache_write(*args, **kwargs):
        return None

    monkeypatch.setattr(RedisCacheManager, "get_version_timetable", no_cache_read)
    monkeypatch.setattr(RedisCacheManager, "get_section_timetable", no_cache_read)
    monkeypatch.setattr(RedisCacheManager, "set_version_timetable", no_cache_write)
    monkeypatch.setattr(RedisCacheManager, "set_section_timetable", no_cache_write)
    monkeypatch.setattr("app.core.seed_cache.get_seed_data", lambda: {"entries": []})

    try:
        yield test_app, password
    finally:
        test_app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_authenticated_mcp_read_is_tenant_scoped_and_foreign_versions_are_not_found(authenticated_mcp_clients):
    test_app, password = authenticated_mcp_clients
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://synthetic.test") as client:
        unauthenticated = await client.post(
            "/api/v1/agent/mcp/rpc",
            json={"jsonrpc": "2.0", "id": "no-auth", "method": "tools/list", "params": {}},
        )
        assert unauthenticated.status_code == 401

        north_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin@north.synthetic.test", "password": password},
        )
        south_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin@south.synthetic.test", "password": password},
        )
        assert north_login.status_code == south_login.status_code == 200
        north_token = north_login.json()["access_token"]
        south_token = south_login.json()["access_token"]

        async def read_clashes(token, version_id, request_id):
            response = await client.post(
                "/api/v1/agent/mcp/rpc",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": "tools/call",
                    "params": {
                        "name": "detect_room_clashes",
                        "arguments": {"version_id": version_id},
                    },
                },
            )
            assert response.status_code == 200, response.text
            return response.json()

        north_own = await read_clashes(north_token, 511, "north-own")
        south_own = await read_clashes(south_token, 522, "south-own")
        north_foreign = await read_clashes(north_token, 522, "north-foreign")
        south_foreign = await read_clashes(south_token, 511, "south-foreign")

        assert north_own["result"]["room_clashes"] == 3
        assert south_own["result"]["room_clashes"] == 1
        assert north_foreign["error"]["code"] == -32004
        assert south_foreign["error"]["code"] == -32004
        assert "result" not in north_foreign and "result" not in south_foreign
