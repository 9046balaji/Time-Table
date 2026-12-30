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
            [{"id": 1, "name": "SEC-A", "student_count": 60}],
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

        assert (await create("INVALID", "HARD", kind="ban_slot", day="MON", period=17)).status_code == 422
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


@pytest.mark.asyncio
async def test_custom_rules_pin_faculty_sections_rooms_ban_day_and_delete_roundtrip(async_db_session, monkeypatch):
    """End-to-end API + Context refresh + CP-SAT + ConflictChecker for expressive custom rules & deletes."""
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {})
    app = FastAPI()
    app.include_router(router, prefix="/constraints")

    async def session():
        yield async_db_session

    app.dependency_overrides[get_db] = session

    sections = [
        {"id": 1, "name": "II CSE-A", "year_level": 2, "student_count": 60},
        {"id": 2, "name": "II CSE-B", "year_level": 2, "student_count": 60},
    ]
    rooms = [
        {"id": 1, "code": "NB-601", "room_type": "classroom", "capacity": 70},
        {"id": 2, "code": "NB-602", "room_type": "classroom", "capacity": 70},
    ]
    slots = [
        {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
        {"id": 2, "day": "MON", "period": 4, "is_blocked": False},
        {"id": 3, "day": "TUE", "period": 3, "is_blocked": False},
    ]

    async def solve(assignments):
        await ConstraintContextService.refresh_if_needed(async_db_session, force=True)
        return CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
            sections, assignments, rooms, slots, warm_start_hints=[{"section_id": -1}],
        )

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def add_rule(code, **parameters):
            return await client.post("/constraints", json={
                "code": code, "name": code, "type": "HARD",
                "weight": 10000, "is_locked": False, "parameters": parameters,
            })

        # 1. pin_slot: fix Section II CSE-A CS201 at MON P4 in NB-602; II CSE-B fills automatically
        assert (await add_rule(
            "PIN1", kind="pin_slot", section="II CSE-A", subject_code="CS201",
            day="MON", period=4, room_code="NB-602",
        )).status_code == 201
        multi_assign = [
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
            {"section_id": 2, "subject_id": 102, "subject_code": "CS202", "faculty_name": "Ms. Anu", "total_slots_needed": 1},
        ]
        res = await solve(multi_assign)
        assert res["status"] in {"OPTIMAL", "FEASIBLE"}
        sec_a_entry = next(e for e in res["entries"] if e["section"] == "II CSE-A")
        assert (sec_a_entry["day"], sec_a_entry["period"]) == ("MON", 4)
        assert sec_a_entry["room"] in {"NB-602", "NB602", "602"}
        assert any(e["section"] == "II CSE-B" for e in res["entries"])
        assert ConflictChecker().detect(res["entries"]).custom_rule_violations == 0

        # Verify ConflictChecker independently catches missing pin when violated
        tampered = [{**sec_a_entry, "day": "TUE", "period": 3}] + [
            e for e in res["entries"] if e["section"] != "II CSE-A"
        ]
        bad_report = ConflictChecker().detect(tampered)
        assert bad_report.custom_rule_violations == 1
        assert bad_report.is_valid is False

        # Delete pin_slot + require_room_code -> verify deletion lifts pin while require_room_code holds
        assert (await client.delete("/constraints/CUSTOM-PIN1")).status_code == 204
        assert (await add_rule(
            "ROOMA", kind="require_room_code", section="II CSE-A", allowed_rooms=["NB-601"],
        )).status_code == 201
        res_room = await solve([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
            {"section_id": 2, "subject_id": 102, "subject_code": "CS202", "faculty_name": "Ms. Anu", "total_slots_needed": 1},
        ])
        assert res_room["status"] in {"OPTIMAL", "FEASIBLE"}
        assert next(e for e in res_room["entries"] if e["section"] == "II CSE-A")["room"] in {"NB-601", "NB601", "601"}
        assert (await client.delete("/constraints/CUSTOM-ROOMA")).status_code == 204

        # 2. faculty_allowed_sections: Dr. Rao restricted exclusively to II CSE-A
        assert (await add_rule(
            "FACSEC", kind="faculty_allowed_sections",
            faculty_name="Dr. Rao", allowed_sections=["II CSE-A"],
        )).status_code == 201
        res_ok = await solve([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_ok["status"] in {"OPTIMAL", "FEASIBLE"}
        res_blocked = await solve([
            {"section_id": 2, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_blocked["status"] == "INFEASIBLE"
        # Deleting custom rule immediately allows scheduling Dr. Rao for II CSE-B
        assert (await client.delete("/constraints/CUSTOM-FACSEC")).status_code == 204
        res_after_del = await solve([
            {"section_id": 2, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_after_del["status"] in {"OPTIMAL", "FEASIBLE"}

        # 3. ban_day: Dr. Rao banned all of MON -> forced onto TUE, then deleted -> MON allowed again
        assert (await add_rule(
            "BANDAY", kind="ban_day", day="MON", faculty_name="Dr. Rao",
        )).status_code == 201
        res_tue = await solve([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_tue["status"] in {"OPTIMAL", "FEASIBLE"}
        assert res_tue["entries"][0]["day"] == "TUE"
        assert ConflictChecker().detect(res_tue["entries"]).custom_rule_violations == 0
        assert (await client.delete("/constraints/CUSTOM-BANDAY")).status_code == 204

        # 4. time_window + require_building + max_daily_periods + soft preference rules
        multi_rooms = [
            {"id": 1, "code": "NB-601", "room_type": "classroom", "building": "NB", "capacity": 70},
            {"id": 2, "code": "AFTF-12", "room_type": "computer_lab", "building": "AF", "capacity": 70},
        ]

        async def solve_multi(assignments):
            await ConstraintContextService.refresh_if_needed(async_db_session, force=True)
            return CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
                sections, assignments, multi_rooms, slots, warm_start_hints=[{"section_id": -1}],
            )

        # Keep CS201 lectures strictly in TUE P3 (time_window) and New Block (require_building)
        assert (await add_rule(
            "WIN1", kind="time_window", subject_code="CS201", subject_type="L",
            allowed_days=["TUE"], allowed_periods=[3],
        )).status_code == 201
        assert (await add_rule(
            "BLD1", kind="require_building", section="II CSE-A", allowed_buildings=["NB"],
        )).status_code == 201
        res_win = await solve_multi([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "subject_type": "L", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_win["status"] in {"OPTIMAL", "FEASIBLE"}
        assert (res_win["entries"][0]["day"], res_win["entries"][0]["period"]) == ("TUE", 3)
        assert res_win["entries"][0]["room"] in {"NB-601", "NB601", "601"}
        assert ConflictChecker().detect(res_win["entries"]).custom_rule_violations == 0

        # max_daily_periods: limit Dr. Rao to at most 1 period/day -> 2 classes on MON only becomes INFEASIBLE
        assert (await client.delete("/constraints/CUSTOM-WIN1")).status_code == 204
        assert (await client.delete("/constraints/CUSTOM-BLD1")).status_code == 204
        assert (await add_rule(
            "CAP1", kind="max_daily_periods", faculty_name="Dr. Rao", day="MON", max_periods=1,
        )).status_code == 201
        assert (await client.post("/constraints", json={
            "code": "SOFTDAY", "name": "SOFTDAY", "type": "SOFT",
            "weight": 500, "is_locked": False,
            "parameters": {"kind": "prefer_day", "faculty_name": "Dr. Rao", "allowed_days": ["TUE"]},
        })).status_code == 201
        res_cap = await solve_multi([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_cap["status"] in {"OPTIMAL", "FEASIBLE"}
        assert res_cap["entries"][0]["day"] == "TUE"
        # Hard daily cap of 0 on TUE forces MON even with soft prefer_day TUE
        assert (await client.put("/constraints/CUSTOM-CAP1", json={
            "parameters": {"kind": "max_daily_periods", "faculty_name": "Dr. Rao", "day": "TUE", "max_periods": 0},
        })).status_code == 200
        res_forced_mon = await solve_multi([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_forced_mon["status"] in {"OPTIMAL", "FEASIBLE"}
        assert res_forced_mon["entries"][0]["day"] == "MON"
        assert (await client.delete("/constraints/CUSTOM-CAP1")).status_code == 204
        assert (await client.delete("/constraints/CUSTOM-SOFTDAY")).status_code == 204

        # Soft avoid_slot & prefer_room_code (falls back cleanly when preferred lab is incompatible with L)
        assert (await client.post("/constraints", json={
            "code": "AVOID1", "name": "AVOID1", "type": "SOFT", "weight": 800, "is_locked": False,
            "parameters": {"kind": "avoid_slot", "day": "MON", "period": 3},
        })).status_code == 201
        assert (await client.post("/constraints", json={
            "code": "PREFRM", "name": "PREFRM", "type": "SOFT", "weight": 800, "is_locked": False,
            "parameters": {"kind": "prefer_room_code", "section": "II CSE-A", "allowed_rooms": ["AFTF-12"]},
        })).status_code == 201
        res_soft = await solve_multi([
            {"section_id": 1, "subject_id": 101, "subject_code": "CS201", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_soft["status"] in {"OPTIMAL", "FEASIBLE"}
        assert (res_soft["entries"][0]["day"], res_soft["entries"][0]["period"]) != ("MON", 3)
        assert res_soft["entries"][0]["room"] in {"NB-601", "NB601", "601"}
        # Now prefer AFTF-12 for a Practical lab (P) where AFTF-12 IS valid
        res_soft_lab = await solve_multi([
            {"section_id": 1, "subject_id": 102, "subject_code": "CS201P", "subject_type": "P", "faculty_name": "Dr. Rao", "total_slots_needed": 1},
        ])
        assert res_soft_lab["status"] in {"OPTIMAL", "FEASIBLE"}
        assert res_soft_lab["entries"][0]["room"] in {"AFTF-12", "AFTF12"}
        assert (await client.delete("/constraints/CUSTOM-AVOID1")).status_code == 204
        assert (await client.delete("/constraints/CUSTOM-PREFRM")).status_code == 204




