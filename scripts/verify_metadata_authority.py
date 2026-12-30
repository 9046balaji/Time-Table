"""Run once on an empty isolated P07 bootstrap. No external services or live data."""
import asyncio
import os
import re
import secrets
import sys
from pathlib import Path

import asyncpg
import httpx
from fastapi import FastAPI
from sqlalchemy.engine import make_url


async def main():
    url = make_url(os.environ["P07_BOOTSTRAP_DATABASE_URL"])
    if (url.host != "127.0.0.1" or url.port not in {16433, 15433, 15434}
            or not re.fullmatch(r"p07_fresh_[0-9a-f]{12}", url.database or "")
            or url.username != "postgres" or not __debug__):
        raise RuntimeError("Requires disposable local P07 database with assertions enabled")
    def dsn(user, password, driver="postgresql+asyncpg"):
        return url.set(username=user, password=password, drivername=driver).render_as_string(hide_password=False)

    password = secrets.token_hex(24)
    admin = await asyncpg.connect(dsn("postgres", url.password, "postgresql"))
    if await admin.fetchval("SELECT count(*) FROM public.institutions"):
        raise RuntimeError("Expected empty test database")
    await admin.execute(f"CREATE ROLE v11_writer LOGIN PASSWORD '{password}' IN ROLE timetable_metadata_writer")
    await admin.execute("""
        INSERT INTO institutions (id,name,short_name,domain,working_days,daily_periods,
            period_duration_minutes,morning_start,is_active,created_at,updated_at)
        VALUES (101,'First','F1','one.test','["MON"]',6,45,'08:00',true,now(),now()),
               (102,'Second','S2','two.test','["TUE","WED"]',4,60,'09:00',true,now(),now())
    """)
    app_password = os.environ["TIMETABLE_APP_PASSWORD"]
    os.environ["DATABASE_URL"] = dsn("timetable_app", app_password)
    os.environ["METADATA_DATABASE_URL"] = dsn("v11_writer", password)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.api.v1.institutions import router
    from app.core.auth import get_current_user
    from app.core.database import engine

    app = FastAPI()
    app.include_router(router, prefix="/institutions")
    actor = {"role": "ADMIN", "institution_id": 101, "id": 77}
    app.dependency_overrides[get_current_user] = lambda: actor
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        async def put(expected, target=101, **values):
            response = await client.put(f"/institutions/{target}", json=values)
            assert response.status_code == expected, (expected, response.status_code, response.text[:150])
            return response.json()
        await put(403, 102, name="Denied")
        actor["role"] = "FACULTY"
        await put(403, name="Denied")
        actor["role"] = "INSTITUTION_ADMIN"
        for bad in ({"short_name":"X"}, {"is_active":False}, {"name":"  "},
                    {"timezone":"Invalid/Zone"}, {"academic_year_start_month":13}):
            await put(422, **bad)
        await put(409, domain="TWO.TEST")
        changed = await put(200, name="Updated", timezone="UTC", logo_url="/image.png")
        assert changed["name"] == "Updated" and changed["logo_url"] == "/image.png"
        assert (await client.get("/institutions/101")).json()["name"] == "Updated"
        print("PASS HTTP role, tenant, field restrictions, duplicate, update and read-back (synthetic identity)")
    assert await admin.fetchval("""SELECT count(*) FROM audit_logs WHERE institution_id=101
        AND action='INSTITUTION_METADATA_UPDATED' AND user_id='77'
        AND old_values->>'name'='First' AND new_values->>'name'='Updated'""") == 1
    call = "SELECT public.update_institution_metadata(101,true,'Rollback',p_actor_user_id=>'77')"
    for user, secret, tenant, statements in (
        ("timetable_app", app_password, 101, [call, "UPDATE institutions SET name='Denied' WHERE id=101",
                                               "SELECT public.set_institution_logo_url(101,'/denied')"]),
        ("v11_writer", password, 102, [call]),
    ):
        conn = await asyncpg.connect(dsn(user, secret, "postgresql"))
        await conn.execute("SELECT set_config('app.current_institution_id',$1,false)", str(tenant))
        for sql in statements:
            try:
                await conn.execute(sql)
            except asyncpg.InsufficientPrivilegeError:
                continue
            raise AssertionError("Unauthorized write succeeded")
        await conn.close()
    writer = await asyncpg.connect(dsn("v11_writer", password, "postgresql"))
    tx = writer.transaction()
    await tx.start()
    await writer.execute("SET LOCAL app.current_institution_id='101'")
    assert await writer.fetchval(call)
    await tx.rollback()
    assert await admin.fetchval("SELECT name FROM institutions WHERE id=101") == "Updated"
    assert await admin.fetchval("SELECT count(*) FROM audit_logs WHERE action='INSTITUTION_METADATA_UPDATED'") == 1
    print("PASS app role denied even with matching tenant, writer mismatch denied, audit and rollback")
    await writer.close()
    await admin.close()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
