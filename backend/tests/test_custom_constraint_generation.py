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

        # Resetting to baseline must restore all 64 baseline rules while preserving custom rules.
        reset_res = await client.post("/constraints/reset/baseline")
        assert reset_res.status_code == 200
        rules_after_reset = reset_res.json()
        baseline_codes = {r["code"] for r in rules_after_reset if not r["is_custom"]}
        custom_codes = {r["code"] for r in rules_after_reset if r["is_custom"]}
        assert len(baseline_codes) == 64
        assert "CUSTOM-BAN" in custom_codes
        assert "CUSTOM-CAPACITY" in custom_codes


def test_custom_rule_audit_infers_section_year_and_list_faculty():
    from backend.solver.custom_rules import compile_active_custom_rules
    from backend.solver.custom_rule_audit import evaluate_custom_rules

    compiled = compile_active_custom_rules([
        {
            "code": "CUSTOM-Y3FAC",
            "is_active": True,
            "is_custom": True,
            "type": "HARD",
            "weight": 10000,
            "parameters": {
                "kind": "ban_slot",
                "faculty_name": "Dr. Rao",
                "year_level": 3,
                "day": "MON",
                "period": 2,
            },
        }
    ])
    ev = evaluate_custom_rules(
        [
            {
                "section": "III CSE-A",
                "subject": "CS301",
                "room": "NB-601",
                "faculty": ["Dr. Rao", "Ms. Priya"],
                "day": "MON",
                "period": 2,
                "span_periods": 1,
            }
        ],
        compiled,
    )
    assert len(ev) == 1
    assert ev[0]["status"] == "FAIL"
    assert ev[0]["violations_count"] == 1


