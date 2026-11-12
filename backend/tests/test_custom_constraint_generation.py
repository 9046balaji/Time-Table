import httpx
import pytest
from fastapi import FastAPI

from app.api.v1.constraints import router
from app.core.database import get_db
from app.services.constraint_context_service import ConstraintContextService
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.asyncio
async def test_saved_custom_rules_affect_generation(async_db_session, monkeypatch):
    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {})
    app = FastAPI()
    app.include_router(router, prefix="/constraints")

    async def session():
        yield async_db_session

    app.dependency_overrides[get_db] = session

    async def solve(*days):
        await ConstraintContextService.refresh_if_needed(async_db_session, force=True)
        return CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
            [{"id": 1, "name": "SEC-A"}],
            [{"section_id": 1, "subject_id": 101, "total_slots_needed": 1}],
            [{"id": 1, "code": "NB-601", "room_type": "classroom", "capacity": 60}],
            [
                {"id": index, "day": day, "period": 3, "is_blocked": False}
                for index, day in enumerate(days, 1)
            ],
            warm_start_hints=[{"section_id": -1}],
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/constraints")).status_code == 200

        async def create(code, rule_type, **parameters):
            return await client.post(
                "/constraints",
                json={
                    "code": code,
                    "name": code,
                    "type": rule_type,
                    "weight": 10000,
                    "is_locked": False,
                    "parameters": parameters,
                },
            )

        assert (await create("INVALID", "HARD", kind="ban_slot", day="MON", period=9)).status_code == 422
        assert (await create("CUSTOM-CODE-THAT-IS-TOO-LONG", "SOFT", kind="prefer_slot", day="TUE", period=3)).status_code == 422
        assert (await create("BAN", "HARD", kind="ban_slot", day="MON", period=3)).status_code == 201
        assert (await solve("MON"))["status"] == "INFEASIBLE"
        assert (await solve("MON", "TUE"))["entries"][0]["day"] == "TUE"
        assert (await client.put("/constraints/CUSTOM-BAN", json={"is_active": False})).status_code == 200
        assert (await solve("MON"))["entries"][0]["day"] == "MON"

        assert (await create("PREFER", "SOFT", kind="prefer_slot", day="TUE", period=3)).status_code == 201
        assert (await solve("MON", "TUE"))["entries"][0]["day"] == "TUE"
        assert (await client.delete("/constraints/CUSTOM-PREFER")).status_code == 204
        assert (await solve("MON", "TUE"))["entries"][0]["day"] == "MON"

        assert (await create("CAPACITY", "HARD", kind="minimum_room_capacity", minimum_capacity=100)).status_code == 201
        assert (await solve("MON"))["status"] == "INFEASIBLE"

