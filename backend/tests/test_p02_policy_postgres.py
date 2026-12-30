"""Real P02 HTTP/membership/RLS checks on the routed disposable master only."""
import asyncio
import os
from pathlib import Path
import uuid
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from httpx import AsyncClient, ASGITransport
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.core.auth import create_access_token
from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from app.core.alembic_filter import include_object
from app.models.base import BaseModel
from main import app

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


async def test_disposable_postgres_policy_http_rls_append_only_and_concurrency(monkeypatch):
    url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert url, "Run through the automatic pytest router to provision disposable master PostgreSQL"
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), "Only the disposable master is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(url)
    async with admin.connect() as conn:
        baseline_revision = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
        baseline_versions = (await conn.execute(text("SELECT count(*) FROM academic_policy_versions"))).scalar_one()
        baseline_events = (await conn.execute(text("SELECT count(*) FROM academic_policy_events"))).scalar_one()
    if baseline_versions or baseline_events:
        # A preceding routed acceptance test may have created append-only test
        # history in this shared disposable master DB. Verify that downgrade is
        # refused without erasing rows or changing the Alembic revision.
        with pytest.raises((DBAPIError, RuntimeError)) as refused_downgrade:
            await asyncio.to_thread(command.downgrade, config, "20261113_harden_login_resolver")
        err_msg = str(getattr(refused_downgrade.value, "orig", refused_downgrade.value))
        assert (
            "retained history" in err_msg
            or "Refusing to downgrade" in err_msg
            or "Refusing to restore cascading" in err_msg
            or "Cannot downgrade" in err_msg
        )
        async with admin.connect() as conn:
            assert (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == baseline_revision
            assert (await conn.execute(text("SELECT count(*) FROM academic_policy_versions"))).scalar_one() == baseline_versions
            assert (await conn.execute(text("SELECT count(*) FROM academic_policy_events"))).scalar_one() == baseline_events
    else:
        # Keep clean-schema downgrade/upgrade coverage when this test receives
        # a fresh disposable database with no append-only history.
        try:
            await asyncio.to_thread(command.downgrade, config, "20261113_harden_login_resolver")
        except (DBAPIError, RuntimeError) as exc:
            err_text = str(getattr(exc, "orig", exc))
            if (
                "Refusing to downgrade notification retention" not in err_text
                and "Refusing to restore cascading academic-year calendar deletes" not in err_text
            ):
                raise
        await asyncio.to_thread(command.upgrade, config, "head")
    async with admin.connect() as conn:
        differences = await conn.run_sync(lambda sync: compare_metadata(
            MigrationContext.configure(sync, opts={"include_object": include_object, "compare_type": True}),
            BaseModel.metadata))
        assert differences == [], f"Current-head schema must match current metadata: {differences!r}"
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    import app.core.database as database
    factory = async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER", factory)
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    prefix = f"p02-{uuid.uuid4().hex[:10]}"
    tenants, years, members = [], [], []
    try:
        async with admin.begin() as conn:
            # The historical clone contains manually assigned IDs whose
            # sequences are stale. Repair only this disposable fixture server.
            for table in ("institutions", "academic_years", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            for index in range(2):
                tenant = (await conn.execute(text("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                    VALUES (:name,:short,'["MON","TUE"]',4,50,'08:00',true,now(),now()) RETURNING id"""),
                    {"name": f"Synthetic policy {prefix} {index}", "short": f"{prefix}-{index}"})).scalar_one()
                tenants.append(tenant)
                year = (await conn.execute(text("""INSERT INTO academic_years
                    (institution_id,year,semester,is_current,created_at,updated_at)
                    VALUES (:tenant,2099,1,false,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
                years.append(year)
                for number, role in ((1, "DEPT_COORDINATOR"), (2, "ADMIN"), (3, "HOD")):
                    email = f"{prefix}-{index}-{number}@synthetic.test"
                    uid = (await conn.execute(text("""INSERT INTO users (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                        VALUES (:tenant,:email,'JWT-membership-fixture-no-password',:role,true,now(),now()) RETURNING id"""),
                        {"tenant": tenant, "email": email, "role": role})).scalar_one()
                    members.append({"id": uid, "sub": email, "institution_id": tenant, "role": role})

        def headers(member):
            return {"Authorization": "Bearer " + create_access_token({key: value for key, value in member.items() if key != "id"})}

        coordinator, approver, reviewer = members[:3]
        async with restricted.connect() as conn:
            resolved = (await conn.execute(text("SELECT id FROM public.resolve_login_user(:email)"), {"email": coordinator["sub"]})).scalars().all()
            assert resolved == [coordinator["id"]], "Actual restricted-role login lookup must resolve the synthetic member"
        body = {"academic_year_id": years[0], "topic": "COUNSELLING", "rule_version": "synthetic-pg-1",
                "effective_from": "2099-01-01", "effective_to": "2099-12-31", "parameters": {"day": "WED", "period": 3},
                "source_authority": "Synthetic authorized test committee", "reason": "Test workflow, not ACSE policy"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://policy-test") as client:
            assert (await client.get("/api/v1/academic-policies/topics")).status_code == 401
            fake = await client.post("/api/v1/academic-policies", headers=headers(coordinator), json={**body, "approved": True})
            assert fake.status_code == 422, fake.text
            wrong = await client.post("/api/v1/academic-policies", headers=headers(coordinator), json={**body, "academic_year_id": years[1]})
            assert wrong.status_code == 404, wrong.text
            response = await client.post("/api/v1/academic-policies", headers=headers(coordinator), json=body)
            assert response.status_code == 201, response.text
            policy = response.json()
            policy_id = policy["id"]
            assert policy["proposer_user_id"] == coordinator["id"]
            assert policy["status"] == "PROPOSED" and policy["solver_effective"] is False
            denied = await client.get(f"/api/v1/academic-policies/{policy_id}", headers=headers(members[3]))
            assert denied.status_code == 404, denied.text
            action = {"action": "REVIEWED", "expected_sequence": 1, "reason": "Independent synthetic review", "source_evidence": "Test authority record"}
            denied = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=headers(coordinator), json=action)
            assert denied.status_code == 403, denied.text
            reviewed = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=headers(reviewer), json=action)
            assert reviewed.status_code == 200, reviewed.text
            action.update(action="APPROVED", expected_sequence=2)
            same_reviewer_denied = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=headers(reviewer), json=action)
            assert same_reviewer_denied.status_code == 403, same_reviewer_denied.text
            approvals = await asyncio.gather(*[client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=headers(approver), json=action) for _ in range(2)])
            assert sorted(r.status_code for r in approvals) == [200, 409], [r.text for r in approvals]
            ready = await client.post(f"/api/v1/academic-policies/readiness?academic_year_id={years[0]}&on_date=2099-06-01", headers=headers(approver), json={})
            assert ready.status_code == 200, ready.text
            assert ready.json()["approved_topics"]["COUNSELLING"]["version_id"] == policy_id
            assert ready.json()["publication_ready"] is False
            async with admin.begin() as conn:
                await conn.execute(text("UPDATE users SET is_active=false WHERE id=:id"), {"id": approver["id"]})
            rejected = await client.get(f"/api/v1/academic-policies/{policy_id}", headers=headers(approver))
            assert rejected.status_code == 401, rejected.text
            async with admin.begin() as conn:
                await conn.execute(text("UPDATE institutions SET is_active=false WHERE id=:id"), {"id": tenants[0]})
            rejected = await client.get(f"/api/v1/academic-policies/{policy_id}", headers=headers(coordinator))
            assert rejected.status_code == 401, rejected.text

        async with restricted.begin() as conn:
            flags = (await conn.execute(text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"))).one()
            assert flags == (False, False)
            # No tenant context is default deny.
            assert (await conn.execute(text("SELECT count(*) FROM academic_policy_versions"))).scalar_one() == 0
            await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[1])})
            assert (await conn.execute(text("SELECT count(*) FROM academic_policy_versions WHERE id=:id"), {"id": policy_id})).scalar_one() == 0
        for table, where in (("academic_policy_versions", "id"), ("academic_policy_events", "policy_version_id")):
            for statement in (f"UPDATE {table} SET updated_at=now() WHERE {where}=:id",
                              f"DELETE FROM {table} WHERE {where}=:id", f"TRUNCATE {table} CASCADE"):
                with pytest.raises(DBAPIError) as immutable:
                    async with admin.begin() as conn:
                        await conn.execute(text(statement), {"id": policy_id})
                assert getattr(immutable.value.orig, "sqlstate", None) == "55000"
        with pytest.raises(DBAPIError) as cross_tenant:
            async with admin.begin() as conn:
                await conn.execute(text("""INSERT INTO academic_policy_versions
                    SELECT id+1000000,created_at,updated_at,:tenant,academic_year_id,topic,scope,scope_key,
                        revision,rule_version,effective_from,effective_to,parameters,exceptions,source_authority,
                        proposal_reason,proposer_user_id,proposer_email,supersedes_id,content_hash
                    FROM academic_policy_versions WHERE id=:id"""), {"tenant": tenants[1], "id": policy_id})
        assert getattr(cross_tenant.value.orig, "sqlstate", None) == "23503"
        async with admin.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM academic_policy_events WHERE policy_version_id=:id"), {"id": policy_id})).scalar_one() == 3
    finally:
        # The entire routed server is disposable. Append-only fixture history is
        # retained until server cleanup; no trigger disabling or live DB cleanup.
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()
