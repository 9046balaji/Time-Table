"""Database-backed regression coverage for the administrative setup journey."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from main import app
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch
from app.models.section_subject import SectionSubject
from app.core.auth import create_access_token
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_institution_curriculum_and_reference_rename_lifecycle(async_db_session, monkeypatch):
    from app.core.database import get_auth_db
    from app.core.redis_cache import RedisCacheManager
    from app.core.security import hash_password
    from app.models.user import User

    async_db_session.add(User(
        institution_id=1,
        email="phase12-test-admin@vfstr.test",
        password_hash=hash_password("RouteFixtureOnly-NotUsedForLogin-2026!"),
        role="INSTITUTION_ADMIN",
        is_active=True,
    ))
    await async_db_session.flush()

    async def override_db():
        yield async_db_session

    class SharedTestRedis:
        def __init__(self):
            self.values = {}

        async def get(self, key):
            return self.values.get(key)

        async def set(self, key, value, ex=None):
            self.values[key] = value
            return True

        async def keys(self, pattern="*"):
            return []

        async def delete(self, *keys):
            for k in keys:
                self.values.pop(k, None)
            return len(keys)

    monkeypatch.setattr(
        RedisCacheManager, "get_client", staticmethod(lambda: SharedTestRedis())
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_db] = override_db
    try:
        # This journey tests master-data operations, not token issuance time.
        # The Docker VM clock can step backward by ~1s while these requests run;
        # use an already-issued fixture token, keeping real JWT checks intact.
        token = create_access_token(
            {"sub": "phase12-test-admin@vfstr.test", "institution_id": 1,
             "role": "INSTITUTION_ADMIN", "dept_id": 1},
            issued_at=datetime.now(timezone.utc) - timedelta(seconds=5),
        )
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            async def create(resource, body):
                response = await client.post(f"/api/v1/configure/{resource}", json=body)
                assert response.status_code in (200, 201), response.text
                return response.json()

            department = await create("departments", {"code": "TEST", "name": "Test department"})
            branch = await create("branches", {"dept_id": department["id"], "code": "TEST-AI", "name": "Test AI"})
            year = await create("academic-years", {"year": 2026, "semester": 1, "is_current": True})
            room = await create("rooms", {"code": "T101", "dept_id": department["id"], "room_type": "classroom", "capacity": 60, "block": "A"})
            course = await create("subjects", {"code": "TEST101", "full_name": "Test computing", "dept_id": department["id"]})
            teacher = await create("faculty", {
                "name": "Test instructor", "dept_id": department["id"], "employee_id": "TEST-F01",
                "designation": "Assistant Professor", "relief_hours": 0, "max_hours_per_week": 16, "max_daily_classes": 5,
            })
            sections = []
            for label in ("A", "B"):
                sections.append(await create("sections", {
                    "name": f"II TEST-{label}", "label": label, "branch_id": branch["id"],
                    "academic_year_id": year["id"], "year_level": 2, "strength": 30,
                }))
            anchored = await client.put(f"/api/v1/configure/sections/{sections[0]['id']}", json={"anchor_room_id": room["id"]})
            assert anchored.status_code == 200, anchored.text
            assert anchored.json()["anchor_room_code"] == "T101"
            cleared = await client.put(f"/api/v1/configure/sections/{sections[0]['id']}", json={"anchor_room_id": None})
            assert cleared.status_code == 200, cleared.text
            assert cleared.json()["anchor_room_id"] is None
            assert cleared.json()["anchor_room_code"] is None
            mapping = await create("assignments", {
                "section_id": sections[0]["id"], "subject_id": course["id"],
                "lecture_faculty_id": teacher["id"], "lecture_slots_needed": 3,
                "tutorial_slots_needed": 0, "lab_slots_needed": 0,
            })
            clone = await create("assignments/clone", {
                "source_section_id": sections[0]["id"], "target_section_id": sections[1]["id"],
            })
            assert clone["copied_assignments"] == 1
            rows = (await client.get("/api/v1/configure/assignments")).json()
            assert len(rows) == 2
            assert (await client.delete(f"/api/v1/configure/assignments/{mapping['id']}")).status_code == 204
            csv_content = (
                "section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,lecture_faculty_id\n"
                f"{sections[0]['id']},{course['id']},3,0,0,{teacher['id']}\n"
            ).encode()
            preview = await client.post("/api/v1/configure/import-csv/preview?entity_type=assignments", files={"file": ("assignments.csv", csv_content, "text/csv")})
            assert preview.status_code == 200, preview.text
            assert preview.json()["can_commit"] is True
            imported = await client.post("/api/v1/configure/import-csv?entity_type=assignments", files={"file": ("assignments.csv", csv_content, "text/csv")})
            assert imported.json()["imported_count"] == 1, imported.text
            duplicate = await client.post("/api/v1/configure/import-csv?entity_type=assignments", files={"file": ("assignments.csv", csv_content, "text/csv")})
            assert duplicate.json()["success"] is False
            assert len((await client.get("/api/v1/configure/assignments")).json()) == 2
            cohort = await create("combined-cohorts", {
                "code": "TEST-COMB", "primary_section_id": sections[0]["id"],
                "primary_section_name": sections[0]["name"], "secondary_section_names": [sections[1]["name"]],
                "subject_code": course["code"], "designated_room_id": room["id"], "room_capacity_needed": 60,
            })
            for resource, row_id, body in (
                ("sections", sections[1]["id"], {"name": "II TEST-RENAMED"}),
                ("subjects", course["id"], {"code": "TEST102"}),
                ("rooms", room["id"], {"code": "T102"}),
            ):
                response = await client.put(f"/api/v1/configure/{resource}/{row_id}", json=body)
                assert response.status_code == 200, response.text
            saved = (await client.get("/api/v1/configure/combined-cohorts")).json()[0]
            stale = await client.put(f"/api/v1/configure/subjects/{course['id']}", json={
                "full_name": "Stale editor overwrite", "expected_updated_at": course["updated_at"],
            })
            assert stale.status_code == 409, stale.text
            assert saved["secondary_section_names"] == ["II TEST-RENAMED"]
            assert saved["subject_code"] == "TEST102"
            assert saved["designated_room_code"] == "T102"
            assert saved["id"] == cohort["id"]
            history = (await client.get(f"/api/v1/configure/history?entity_type=subjects&entity_id={course['id']}")).json()
            assert [row["action"] for row in history] == ["MASTER_UPDATE", "MASTER_CREATE"]
            assert history[0]["before"]["code"] == "TEST101"
            assert history[0]["after"]["code"] == "TEST102"
            assert history[0]["actor"]
            current_sections = (await client.get("/api/v1/configure/sections")).json()
            batch = {"entity_type": "sections", "reason": "Test reversible availability", "changes": [
                {"id": row["id"], "value": False, "expected_updated_at": row["updated_at"]} for row in current_sections
            ]}
            changed = await client.post("/api/v1/configure/bulk-state", json=batch)
            assert changed.status_code == 200, changed.text
            assert not any(row["is_active"] for row in (await client.get("/api/v1/configure/sections")).json())
            undo = await client.post("/api/v1/configure/bulk-state", json={"entity_type": "sections", "reason": "Undo test availability", "changes": changed.json()["undo_changes"]})
            assert undo.status_code == 200, undo.text
            assert all(row["is_active"] for row in (await client.get("/api/v1/configure/sections")).json())
            assert (await client.post("/api/v1/configure/bulk-state", json=batch)).status_code == 409
            current_cohort = (await client.get("/api/v1/configure/combined-cohorts")).json()[0]
            cohort_batch = await client.post("/api/v1/configure/bulk-state", json={"entity_type": "combined_cohorts", "reason": "Review cohort activation", "changes": [{"id": current_cohort["id"], "value": False, "expected_updated_at": current_cohort["updated_at"]}]})
            assert cohort_batch.status_code == 200, cohort_batch.text
            cohort_undo = await client.post("/api/v1/configure/bulk-state", json={"entity_type": "combined_cohorts", "reason": "Restore reviewed cohort", "changes": cohort_batch.json()["undo_changes"]})
            assert cohort_undo.status_code == 200, cohort_undo.text
            impact = await client.get(f"/api/v1/configure/impact?entity_type=subjects&entity_id={course['id']}")
            assert impact.status_code == 200, impact.text
            assert any(reference["relationship"] == "combined cohort course" for reference in impact.json()["references"])
            assert (await client.delete(f"/api/v1/configure/departments/{department['id']}")).status_code == 409
            invalid = await client.put(f"/api/v1/configure/sections/{sections[0]['id']}", json={"strength": -1})
            assert invalid.status_code == 422
            tea = await create("time-slots", {"day": "MON", "period": 0, "slot_label": "TEA BREAK", "start_time": "09:55", "end_time": "10:10", "is_blocked": True})
            assert tea["period"] == 0
            overlapping = await client.post("/api/v1/configure/time-slots", json={"day": "MON", "period": 1, "start_time": "09:50", "end_time": "10:20"})
            assert overlapping.status_code == 409
            exported = await client.get("/api/v1/configure/export-data")
            assert exported.status_code == 200
            assert len(exported.json()["sections"]) == 2
            next_year = await create("academic-years", {"year": 2027, "semester": 1, "is_current": True})
            periods = (await client.get("/api/v1/configure/academic-years")).json()
            assert [period["id"] for period in periods if period["is_current"]] == [next_year["id"]]
            readiness = await client.get("/api/v1/configure/readiness")
            assert readiness.status_code == 200, readiness.text
            assert readiness.json()["counts"]["sections"] == 2
            assert not any(issue["code"] == "MISSING_PROTECTION" for issue in readiness.json()["issues"])
            legacy = (await async_db_session.execute(select(SectionSubject).where(
                SectionSubject.section_id == sections[0]["id"],
            ))).scalar_one()
            legacy.lecture_slots_needed = 37
            await async_db_session.commit()
            readiness = (await client.get("/api/v1/configure/readiness")).json()
            assert any(issue["code"] == "WEEKLY_QUOTA_UNCONFIGURED" for issue in readiness["issues"])
            repair = {"section_id": sections[0]["id"], "subject_id": course["id"],
                      "lecture_faculty_id": teacher["id"], "lecture_slots_needed": 37,
                      "tutorial_slots_needed": 0, "lab_slots_needed": 0}
            corrected = await client.post("/api/v1/configure/assignments", json=repair)
            assert corrected.status_code == 200, corrected.text
            increased = await client.post("/api/v1/configure/assignments", json={**repair, "lecture_slots_needed": 38})
            assert increased.status_code == 200, increased.text
            reduced = await client.post("/api/v1/configure/assignments", json={**repair, "lecture_slots_needed": 36})
            assert reduced.status_code == 200, reduced.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_auth_db, None)


@pytest.mark.asyncio
async def test_academic_period_uniqueness_cannot_be_bypassed_by_direct_writes(async_db_session):
    async_db_session.add(AcademicYear(year=2026, semester=1, is_current=True))
    await async_db_session.commit()
    async_db_session.add(AcademicYear(year=2027, semester=1, is_current=True))
    with pytest.raises(IntegrityError):
        await async_db_session.commit()
    await async_db_session.rollback()
    department = Department(code="UNIQUE", name="Uniqueness test")
    async_db_session.add(department)
    await async_db_session.flush()
    async_db_session.add(Branch(dept_id=department.id, code="AI", name="AI"))
    await async_db_session.commit()
    async_db_session.add(Branch(dept_id=department.id, code="ai", name="Duplicate AI"))
    with pytest.raises(IntegrityError):
        await async_db_session.commit()
    await async_db_session.rollback()
    async_db_session.add(AcademicYear(year=2026, semester=1, is_current=False))
    with pytest.raises(IntegrityError):
        await async_db_session.commit()
    await async_db_session.rollback()
