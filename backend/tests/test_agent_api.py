from datetime import time
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import func, select, update
from main import app
from app.core.database import async_session_factory
from app.models.academic_year import AcademicYear
from app.models.agent import AgentSession
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion


async def _seed_source_timetable_version() -> int:
    """Create a real tenant-owned version with persisted entries so repair exercises its identity guard."""
    async with async_session_factory() as db:
        inst = await db.get(Institution, 1)
        if inst is None:
            inst = Institution(id=1, short_name="VFSTR-T", name="Test Institution", domain="vfstr.test")
            db.add(inst)
            await db.flush()
        dept = Department(institution_id=1, code="ACSE-T", name="ACSE Test Dept")
        db.add(dept)
        await db.flush()
        branch = Branch(institution_id=1, dept_id=dept.id, code="AIML-T", name="AIML Test Branch")
        db.add(branch)
        await db.flush()
        year = AcademicYear(
            institution_id=1,
            year=2098,
            semester=1,
            label="Test source timetable",
            is_current=True,
        )
        db.add(year)
        await db.flush()
        room_outage = Room(institution_id=1, dept_id=dept.id, code="AFTF-12", room_type="gpu_lab", capacity=70, block="AF", gpu_capable=True, is_available=True)
        room_alt = Room(institution_id=1, dept_id=dept.id, code="604", room_type="gpu_lab", capacity=70, block="NB", gpu_capable=True, is_available=True)
        db.add_all([room_outage, room_alt])
        await db.flush()
        subj = Subject(institution_id=1, dept_id=dept.id, code="22CS301L", full_name="Test GPU Lab", lecture_hours=0, tutorial_hours=0, lab_hours=2, is_lab=True, gpu_required=True, slot_type="P")
        fac = Faculty(institution_id=1, dept_id=dept.id, name="Dr. Test Faculty", employee_id="T-001", designation="Professor")
        sec_a = Section(institution_id=1, branch_id=branch.id, academic_year_id=year.id, year_level=3, label="A", name="III AIML-A", strength=60, is_active=True)
        sec_b = Section(institution_id=1, branch_id=branch.id, academic_year_id=year.id, year_level=3, label="B", name="III AIML-B", strength=60, is_active=True)
        slot_1 = TimeSlot(institution_id=1, academic_year_id=year.id, shift_code="REGULAR", day="MON", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 5), coordinate_span=1, is_blocked=False)
        slot_2 = TimeSlot(institution_id=1, academic_year_id=year.id, shift_code="REGULAR", day="TUE", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 5), coordinate_span=1, is_blocked=False)
        db.add_all([subj, fac, sec_a, sec_b, slot_1, slot_2])
        await db.flush()
        from app.services.wizard_generation_provenance import build_period_config_snapshot
        period_snap = build_period_config_snapshot(
            institution_id=1,
            academic_year_id=year.id,
            shift_code="REGULAR",
            calendar_status="ACTIVE",
            teaching_slots=[
                {"id": slot_1.id, "day": "MON", "period": 1, "slot_name": "P1", "start_time": "08:15", "end_time": "09:05", "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False},
                {"id": slot_2.id, "day": "TUE", "period": 1, "slot_name": "P1", "start_time": "08:15", "end_time": "09:05", "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False},
            ],
            blocked_intervals=[],
        )
        # Isolate from leftover is_current=True versions left by other tests in shared xdist worker DB.
        await db.execute(
            update(TimetableVersion)
            .where(TimetableVersion.institution_id == 1, TimetableVersion.is_current == True)
            .values(is_current=False)
        )
        version = TimetableVersion(
            institution_id=1,
            academic_year_id=year.id,
            version_label="TEST-SOURCE",
            is_current=True,
            source="MANUAL",
            period_config_snapshot=period_snap,
        )
        db.add(version)
        await db.flush()
        db.add_all([
            TimetableEntry(institution_id=1, timetable_version_id=version.id, section_id=sec_a.id, subject_id=subj.id, room_id=room_outage.id, time_slot_id=slot_1.id, faculty_ids=[fac.id], entry_type="P"),
            TimetableEntry(institution_id=1, timetable_version_id=version.id, section_id=sec_b.id, subject_id=subj.id, room_id=room_outage.id, time_slot_id=slot_2.id, faculty_ids=[fac.id], entry_type="P"),
        ])
        await db.commit()
        return int(version.id)


@pytest.mark.asyncio
async def test_create_agent_session_and_room_failure_event(monkeypatch):
    # Same tenant/version IDs recur in unrelated per-test SQLite databases.
    # Give this database its own cache, including expiration metadata.
    from app.core.redis_cache import RedisCacheManager
    monkeypatch.setattr(RedisCacheManager, "_in_memory_cache", {})
    monkeypatch.setattr(RedisCacheManager, "_in_memory_expires", {})
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: None))
    source_version_id = await _seed_source_timetable_version()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session_response = await client.post(
            "/api/v1/agent/sessions",
            json={
                "goal": "Repair timetable after room outage",
                "priority": ["final_year", "hard_constraints"],
            },
        )
        assert session_response.status_code == 200, session_response.text
        session_data = session_response.json()
        assert session_data["goal"] == "Repair timetable after room outage"
        assert "id" in session_data

        event_response = await client.post(
            "/api/v1/agent/simulate-room-failure",
            json={
                "session_id": session_data["id"],
                "room_code": "AFTF-12",
                "severity": "high",
                "affected_sections": ["III AIML-A", "III AIML-B"],
            },
        )
        assert event_response.status_code == 200, event_response.text
        data = event_response.json()
        assert data["event_type"] == "ROOM_UNAVAILABLE"
        assert data["severity"] == "high"
        assert data["room_code"] == "AFTF-12"
        assert data["affected_sections"] == ["III AIML-A", "III AIML-B"]
        assert "summary" in data

        repair_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-suggestion",
            json={
                "room_code": "AFTF-12",
                "affected_sections": ["III AIML-A", "III AIML-B"],
                "proposed_room": "604",
                "risk_level": "medium",
                "reason": "Shift affected labs to the nearest available classroom-lab block.",
            },
        )
        assert repair_response.status_code == 200, repair_response.text
        repair_data = repair_response.json()
        assert repair_data["event_type"] == "REPAIR_SUGGESTED"
        assert repair_data["payload"]["proposed_room"] == "604"
        assert repair_data["payload"]["risk_level"] == "medium"

        # Isolate the persistence identity guard from fixture-dependent agent
        # votes; this test asserts that a candidate mismatch is reported as a
        # non-write even after the approval gate passes.
        import app.api.v1.agent as agent_api
        monkeypatch.setattr(
            agent_api,
            "_evaluate_multi_agent_entries",
            lambda _candidate: {"unanimous": True, "status": "APPROVED", "votes": []},
        )
        async with async_session_factory() as db:
            sess = await db.get(AgentSession, session_data["id"])
            assert sess is not None
            ctx = dict(sess.context or {})
            corrupted = [dict(item) for item in (ctx.get("candidate_entries") or [])]
            assert len(corrupted) == 2
            corrupted[0].pop("id", None)
            ctx["candidate_entries"] = corrupted
            sess.context = ctx
            await db.commit()

        decision_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-decision",
            json={
                "decision": "approved",
                "rationale": "The swap keeps all critical labs in the same teaching block.",
            },
        )
        # The approval gate accepted the repair candidate, but the apply step
        # refused it because the candidate did not preserve the exact source
        # entry identity set. The route must report that truthful non-write
        # outcome rather than claim application or attribute it to dissent.
        assert decision_response.status_code == 200, decision_response.text
        decision = decision_response.json()
        assert decision["payload"]["decision"] == "approved"
        assert decision["payload"]["apply_result"] is None
        assert decision["payload"]["apply_error"]
        assert "NOT applied" in decision["summary"]
        async with async_session_factory() as db:
            persisted_entries = (
                await db.execute(
                    select(TimetableEntry).where(
                        TimetableEntry.institution_id == 1,
                        TimetableEntry.timetable_version_id == source_version_id,
                    )
                )
            ).scalars().all()
            outage_room = (
                await db.execute(
                    select(Room).where(Room.institution_id == 1, Room.code == "AFTF-12")
                )
            ).scalar_one()
        assert len(persisted_entries) == 2
        assert all(entry.room_id == outage_room.id for entry in persisted_entries)

        validation_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-validation",
            json={
                "room_code": "604",
                "affected_sections": ["III AIML-A", "III AIML-B"],
                "check_type": "room_capacity_and_conflict",
            },
        )
        assert validation_response.status_code == 200, validation_response.text
        validation_data = validation_response.json()
        assert validation_data["event_type"] == "REPAIR_VALIDATION"
        assert validation_data["payload"]["passed"] is True
        assert validation_data["payload"]["session_id"] == session_data["id"]
