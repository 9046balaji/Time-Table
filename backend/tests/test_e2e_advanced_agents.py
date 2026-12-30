import pytest
from datetime import date, timedelta
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_e2e_advanced_agents_api(monkeypatch):
    from types import SimpleNamespace
    from backend.tasks.exam_tasks import run_exam_task
    from uuid import UUID

    enqueued = []

    def fake_apply_async(*, args, task_id):
        enqueued.append({"args": args, "task_id": task_id})
        return SimpleNamespace(id=task_id)

    exam_start_date = (date.today() + timedelta(days=1)).isoformat()

    monkeypatch.setattr(run_exam_task, "apply_async", fake_apply_async)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Substitute candidates API
        sub_res = await client.post(
            "/api/v1/agent/substitute/find-candidates",
            json={"faculty_name": "Dr. S. Srikantha Reddy", "day": "MON", "period": 1, "subject": "DS", "version_id": 5}
        )
        assert sub_res.status_code == 200
        sub_data = sub_res.json()
        assert "candidates" in sub_data
        assert sub_data["candidates"] == []

        # 2. Exam scheduler API
        exam_res = await client.post(
            "/api/v1/agent/exam/generate",
            json={"exam_type": "MID_TERM_1", "start_date": exam_start_date, "num_days": 3, "target_sections": ["II AIML-A", "II AIML-B"]}
        )
        assert exam_res.status_code == 200
        exam_data = exam_res.json()
        assert exam_data["status"] == "QUEUED"
        UUID(exam_data["job_id"])
        assert enqueued == [{
            "args": [{
                "exam_type": "MID_TERM_1",
                "start_date": exam_start_date,
                "num_days": 3,
                "target_sections": ["II AIML-A", "II AIML-B"],
                "institution_id": 1,
            }],
            "task_id": exam_data["job_id"],
        }]

        # 3. Pareto evaluation API
        from app.core.database import AsyncSessionLocal
        from wizard_persistence_support import seed_published_timetable
        async with AsyncSessionLocal() as db:
            await seed_published_timetable(db, version_id=5)
        pareto_res = await client.post(
            "/api/v1/agent/pareto/evaluate",
            json={"version_id": 5}
        )
        assert pareto_res.status_code == 200
        pareto_data = pareto_res.json()
        assert "profile_scores" in pareto_data
        assert "FACULTY_CENTRIC" in pareto_data["profile_scores"]

        # 6. Hierarchical decomposition API
        hier_res = await client.post(
            "/api/v1/agent/hierarchical/solve",
            json={"version_id": 5, "timeout_seconds": 10}
        )
        assert hier_res.status_code == 200
        hier_data = hier_res.json()
        assert hier_data["status"] == "NOT_EVALUATED"
        assert hier_data["total_slots"] == 1
        assert hier_data["is_feasible"] is False

        # 7. iCalendar Exports
        sec_ical = await client.get("/api/v1/export/ical/section/II_AIML_A")
        assert sec_ical.status_code == 409
        assert "verified canonical session snapshot" in sec_ical.json()["detail"]

        cohort_ical = await client.get("/api/v1/export/ical/cohort/YEAR_2")
        assert cohort_ical.status_code == 409
        assert "verified canonical session snapshot" in cohort_ical.json()["detail"]

        master_ical = await client.get("/api/v1/export/ical/master")
        assert master_ical.status_code == 409
        assert "verified canonical session snapshot" in master_ical.json()["detail"]
