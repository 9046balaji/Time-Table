import asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from app.models.solver_execution import SolverExecution
from app.services.solver_execution import list_executions, record_execution


def test_execution_http_roles():
    import httpx
    from fastapi import FastAPI
    from app.api.v1.telemetry import router, get_db
    from app.core.auth import get_current_user, get_auth_db

    async def exercise():
        app = FastAPI()
        app.include_router(router, prefix="/api/v1/telemetry")
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(SolverExecution.__table__.create)
        async with AsyncSession(engine) as db:
            for tenant in (1, 2):
                db.info["institution_id"] = tenant
                assert await record_execution(db, dict(requested_solver="BEAM", selection_reason="TEST",
                    elapsed_seconds=0.1), solver_status="PARTIAL", validation_status="REJECTED",
                    persistence_status="NOT_ATTEMPTED")
            await db.commit()
            db.info["institution_id"] = 1
            async def scoped():
                return db
            app.dependency_overrides[get_db] = scoped
            app.dependency_overrides[get_auth_db] = scoped
            path = "/api/v1/telemetry/solver-executions"
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
                assert (await client.get(path)).status_code == 401
                for role in ("ADMIN","INSTITUTION_ADMIN","HOD","DEPT_COORDINATOR","STUDENT","FACULTY"):
                    async def actor():
                        return {"role":role,"institution_id":1}
                    app.dependency_overrides[get_current_user] = actor
                    reply = await client.get(path+"?institution_id=2",headers={"X-Institution-ID":"2"})
                    if role in ("STUDENT","FACULTY"):
                        assert reply.status_code == 403
                    else:
                        assert reply.status_code == 200
                        assert [r["institution_id"] for r in reply.json()["items"]] == [1]
        await engine.dispose()
    asyncio.run(exercise())


def test_curriculum_has_total_order():
    from app.api.v1.wizard_solve import _ordered_curriculum
    from app.models.section_subject import SectionSubject
    query = _ordered_curriculum(sa.select(SectionSubject))
    assert str(query).endswith("ORDER BY section_subjects.section_id, section_subjects.id")


def test_telemetry_isolation_retry_and_failed_write():
    async def exercise():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(SolverExecution.__table__.create)
        async with AsyncSession(engine) as db:
            data = dict(requested_solver="BEAM", actual_executed_solver="BEAM",
                        selection_reason="EXPLICIT_BEAM", elapsed_seconds=1.5)
            state = dict(solver_status="FEASIBLE", validation_status="VALIDATED",
                         persistence_status="NOT_ATTEMPTED")
            assert await record_execution(db, data, **state) is None
            db.info["institution_id"] = 1
            key = await record_execution(db, data, **state)
            assert key is not None
            assert await record_execution(db, data, execution_id=key, **state) == key
            assert await record_execution(db, dict(data, elapsed_seconds=2), execution_id=key, **state) is None
            assert await record_execution(db, data, attempt=0, **state) is None
            await db.commit()
            items = (await list_executions(db))["items"]
            assert len(items)==1 and items[0]["soft_penalty"]=="NOT_EVALUATED"
            db.info["institution_id"] = 2
            assert not (await list_executions(db))["items"]
        await engine.dispose()
    asyncio.run(exercise())
