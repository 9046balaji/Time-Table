import pytest
from httpx import AsyncClient, ASGITransport
from main import app
from backend.solver.conflict_checker import faculty_identity_key


@pytest.mark.asyncio
async def test_health_check_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "Timetable" in data["project"]


@pytest.mark.asyncio
async def test_list_sections_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/sections")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] >= 40
        assert any(s["name"] == "II AIML-A" for s in data["items"])


@pytest.mark.asyncio
async def test_list_faculty_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/faculty")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["count"] > 0
        assert any(faculty_identity_key(f["name"]) == faculty_identity_key("Dr. P. Kalpana") for f in data["items"])


@pytest.mark.asyncio
async def test_list_rooms_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/rooms?type=classroom")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert all((r.get("room_type") or r.get("type")) == "classroom" for r in data["items"])



@pytest.mark.asyncio
async def test_validate_timetable_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/validate/5")
        assert response.status_code == 404
        assert response.json()["detail"] == "Timetable version not found"


@pytest.mark.asyncio
async def test_trigger_solver_endpoint(monkeypatch):
    from app.api.v1 import solve_jobs

    async def no_dispatch(_job):
        return None

    readiness_calls = 0

    async def ready(_db, _institution_id, _config):
        nonlocal readiness_calls
        readiness_calls += 1
        if readiness_calls > 1:
            from fastapi import HTTPException
            raise HTTPException(status_code=409, detail="Readiness changed after the first request")
        return None

    monkeypatch.setattr(solve_jobs, "dispatch_job", no_dispatch)
    monkeypatch.setattr(solve_jobs, "_require_solve_config_readiness", ready)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        payload = {
            "algorithm": "CP-SAT", "timeout_seconds": 30,
            "academic_year_id": 2026, "shift_code": "REGULAR",
        }
        response = await client.post("/api/v1/solve", json=payload,
                                     headers={"Idempotency-Key": "test-solve-job"})
        assert response.status_code == 202
        data = response.json()
        assert "run_id" in data
        assert data["status"] == "queued"
        assert data["created"] is True
        replay = await client.post("/api/v1/solve", json=payload,
                                   headers={"Idempotency-Key": "test-solve-job"})
        assert replay.status_code == 202
        assert replay.json()["run_id"] == data["run_id"]
        assert replay.json()["created"] is False
        assert readiness_calls == 1


@pytest.mark.asyncio
async def test_trigger_solver_rejects_missing_scope_before_enqueue(monkeypatch):
    from app.api.v1 import solve_jobs

    async def should_not_enqueue(*_args, **_kwargs):
        raise AssertionError("invalid solve scope must be rejected before enqueue")

    monkeypatch.setattr(solve_jobs, "enqueue_solve_config", should_not_enqueue, raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/solve",
            json={"algorithm": "CP-SAT"},
            headers={"Idempotency-Key": "missing-scope-solve"},
        )
    assert response.status_code == 422
    missing_fields = {item["loc"][-1] for item in response.json()["detail"]}
    assert {"academic_year_id", "shift_code"}.issubset(missing_fields)


def test_public_solver_openapi_requires_year_and_shift():
    schema = app.openapi()
    for path in ("/api/v1/solve", "/api/v1/solve/jobs"):
        request_schema = schema["paths"][path]["post"]["requestBody"]["content"]["application/json"]["schema"]
        component_name = request_schema["$ref"].rsplit("/", 1)[-1]
        required = set(schema["components"]["schemas"][component_name]["required"])
        assert {"academic_year_id", "shift_code"}.issubset(required)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/solve", "/api/v1/solve/jobs"])
async def test_public_solver_routes_reject_missing_scope(path):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            path,
            json={"algorithm": "CP-SAT"},
            headers={"Idempotency-Key": "missing-scope-solve"},
        )
    assert response.status_code == 422
    missing_fields = {item["loc"][-1] for item in response.json()["detail"]}
    assert {"academic_year_id", "shift_code"}.issubset(missing_fields)


@pytest.mark.asyncio
async def test_validate_slot_move_requires_a_resolvable_version():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        payload = {
            "entry_id": 999999,
            "version_id": 5,
            "to_day": "TUE",
            "to_period": 3,
            "room_code": "601",
            "section_name": "II AIML A",
            "faculty_names": ["Dr. S. Srikantha Reddy"],
        }
        response = await client.post("/api/v1/timetable/validate-move", json=payload)
        assert response.status_code == 404
        assert response.json()["detail"] == "No timetable version is available for this institution"


@pytest.mark.asyncio
async def test_delete_slot_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Test deleting a non-existent entry gracefully returns 404
        response = await client.delete("/api/v1/timetable/slot/99999999?version_id=5")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

