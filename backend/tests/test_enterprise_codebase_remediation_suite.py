import os
import pytest
import re
from unittest.mock import AsyncMock, patch
from httpx import AsyncClient, ASGITransport
from datetime import datetime


from backend.main import app
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.conflict_explainer import SolverConflictExplainer
from app.services.calendar_sync_service import CalendarSyncService
from app.services.substitute_dispatcher import SubstituteDispatcher
from app.core.rate_limit import SolverRateLimiterMiddleware


# ============================================================================
# 1. Celery Worker & Redis Visibility Timeout Configuration Tests
# ============================================================================

def test_celery_config_and_visibility_timeout():
    """Validates that Celery visibility_timeout is set to 3600s to prevent duplicate solver tasks."""
    celery_candidates = [
        "backend/tasks/celery_app.py",
        "tasks/celery_app.py",
        "/app/backend/tasks/celery_app.py",
        "/app/tasks/celery_app.py",
        os.path.join(os.path.dirname(__file__), "..", "tasks", "celery_app.py"),
    ]
    celery_path = next((p for p in celery_candidates if os.path.exists(p)), celery_candidates[0])
    with open(celery_path, "r", encoding="utf-8") as f:
        celery_file = f.read()
    assert '"visibility_timeout": 3600' in celery_file or "'visibility_timeout': 3600" in celery_file

    # Also verify docker-compose.yml specifies --max-tasks-per-child=50
    compose_candidates = [
        "docker-compose.yml",
        "../docker-compose.yml",
        "/app/docker-compose.yml",
        os.path.join(os.path.dirname(__file__), "..", "..", "docker-compose.yml"),
    ]
    compose_path = next((p for p in compose_candidates if os.path.exists(p)), None)
    if compose_path and os.path.exists(compose_path):
        with open(compose_path, "r", encoding="utf-8") as f:
            compose_text = f.read()
        assert "--max-tasks-per-child=50" in compose_text



# ============================================================================
# 2. Conflict Explainer & CP-SAT Single-Worker Invariant Tests
# ============================================================================

@pytest.mark.no_db
def test_conflict_explainer_single_worker_invariant():
    """Validates that ConflictExplainer uses num_search_workers = 1 for deterministic minimal conflict cores."""
    from pathlib import Path

    candidates = [
        Path(__file__).resolve().parents[1] / "solver" / "conflict_explainer.py",
        Path(__file__).resolve().parents[2] / "backend" / "solver" / "conflict_explainer.py",
        Path("/app/solver/conflict_explainer.py"),
    ]
    explainer_path = next((p for p in candidates if p.exists()), None)
    assert explainer_path and explainer_path.exists(), "conflict_explainer.py not found"
    explainer_code = explainer_path.read_text(encoding="utf-8")
    assert "solver.parameters.num_search_workers = 1" in explainer_code


def test_cpsat_solver_hierarchical_and_linearization_config():
    """Validates SolverConfig parameters (linearization_level, use_hierarchical) and solve_hierarchically."""
    cfg = SolverConfig(linearization_level=2, use_hierarchical=True)
    assert cfg.linearization_level == 2
    assert cfg.use_hierarchical is True

    solver = CPSATSolver(cfg)
    assert hasattr(solver, "solve_hierarchically")

    # Multi-cohort decomposition smoke test
    sections = [
        {"id": "IV CSBS", "name": "IV CSBS", "year_level": 4, "student_count": 60},
        {"id": "III AIML-A", "name": "III AIML-A", "year_level": 3, "student_count": 60},
        {"id": "II CSE-A", "name": "II CSE-A", "year_level": 2, "student_count": 60},
    ]
    section_subjects = [
        {"section_id": "IV CSBS", "subject_id": "IV_DL", "subject_code": "DL", "subject_type": "L", "total_slots_needed": 1},
        {"section_id": "III AIML-A", "subject_id": "III_ML", "subject_code": "ML", "subject_type": "L", "total_slots_needed": 1},
        {"section_id": "II CSE-A", "subject_id": "II_DS", "subject_code": "DS", "subject_type": "L", "total_slots_needed": 1},
    ]
    rooms = [
        {"id": "NB-601", "code": "NB-601", "capacity": 68, "room_type": "classroom"},
        {"id": "NB-602", "code": "NB-602", "capacity": 68, "room_type": "classroom"},
    ]
    time_slots = [
        {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        {"id": "MON_4", "day": "MON", "period": 4, "is_blocked": False},
    ]

    res = solver.solve_hierarchically(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        config=cfg
    )
    assert res["status"] in ("FEASIBLE", "OPTIMAL")
    assert res.get("decomposition_stages") == 3
    assert len(res["entries"]) >= 1


# ============================================================================
# 4. RFC 5545 / RFC 5546 iTIP Exception Synchronization Tests
# ============================================================================

def test_calendar_sync_rfc5545_exception_generation():
    """Validates single-day delta exception VEVENT generation with RECURRENCE-ID and SEQUENCE."""
    ics = CalendarSyncService.generate_exception_ical(
        event_uid="slot_II_AIML_A_MON_P3_12@timetable.vfstr.ac.in",
        occurrence_date="2026-09-28",
        period=3,
        subject="Machine Learning",
        section="II AIML-A",
        new_faculty="Dr. T. Pavani",
        new_room="NB-602",
        sequence=2,
        reason="Medical emergency cover",
        timezone_name="Asia/Kolkata",
    )

    assert "BEGIN:VCALENDAR" in ics
    assert "METHOD:REQUEST" in ics
    assert "UID:slot_II_AIML_A_MON_P3_12@timetable.vfstr.ac.in" in ics
    assert "SEQUENCE:2" in ics
    assert "RECURRENCE-ID;TZID=Asia/Kolkata:20260928T101000" in ics
    assert "LOCATION:NB-602" in ics
    assert "Instructor: Dr. T. Pavani" in ics
    assert "END:VCALENDAR" in ics


@pytest.mark.asyncio
async def test_calendar_sync_exception_rest_endpoints():
    """Tests /api/v1/export/ical/entry/{id}/exception and /api/v1/export/ical/exception endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Arbitrary JSON exceptions are disabled because their UID and
        #    occurrence cannot be bound to a tenant-owned canonical series.
        resp = await client.post(
            "/api/v1/export/ical/exception",
            json={
                "event_uid": "slot_test@timetable.vfstr.ac.in",
                "occurrence_date": "2026-10-05",
                "period": 4,
                "subject": "Deep Learning",
                "section": "IV AIML",
                "new_faculty": "Dr. Ramesh",
                "new_room": "AFTF-12",
                "sequence": 3,
                "reason": "Relocated to GPU Lab"
            }
        )
        assert resp.status_code == 409
        assert "tenant-owned published timetable" in resp.json()["detail"]
        assert "/api/v1/export/ical/entry/{entry_id}/exception" in resp.json()["detail"]

        # 2. Entry-based exception export remains disabled until the requested
        #    substitution/relocation is persisted and has a durable sequence.
        resp_entry = await client.get(
            "/api/v1/export/ical/entry/1/exception?occurrence_date=2026-09-28&new_faculty=Dr.+Kalpana"
        )
        assert resp_entry.status_code == 409
        assert "approved timetable mutation" in resp_entry.json()["detail"]
        assert "RECURRENCE-ID" not in resp_entry.text


# ============================================================================
# 5. Lazy Cell Explanations API Endpoint Tests
# ============================================================================

@pytest.mark.asyncio
async def test_lazy_cell_explanation_endpoint():
    """Validates on-demand cell rationale calculation (/api/v1/timetable/entries/{id}/explain)."""
    from datetime import date, time
    from app.core.database import AsyncSessionLocal
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    async with AsyncSessionLocal() as db:
        if await db.get(Institution, 1) is None:
            db.add(Institution(id=1, name="Explain Test Inst", code="ETI", working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"], daily_periods=8))
            await db.flush()
        snap = build_period_config_snapshot(
            institution_id=1, academic_year_id=1, shift_code="REGULAR",
            calendar_status="ACTIVE",
            teaching_slots=[{"id": 1, "day": "MON", "period": 1, "slot_name": "P1", "start_time": "08:00", "end_time": "08:50", "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False}],
            blocked_intervals=[],
        )
        db.add_all([
            AcademicYear(id=1, institution_id=1, year=2025, semester=1, label="2025-26", is_current=True),
            Department(id=1, institution_id=1, code="CSE", name="CSE"),
            Branch(id=1, institution_id=1, dept_id=1, code="AIML", name="AIML"),
            Section(id=1, institution_id=1, branch_id=1, year_level=2, label="A", name="II AIML-A", strength=60, academic_year_id=1),
            Subject(id=1, institution_id=1, dept_id=1, code="DS", name="Data Structures", subject_type="L"),
            Faculty(id=1, institution_id=1, dept_id=1, employee_id="EXP01", name="Dr. Explain", designation="Professor", cadre="PROFESSOR", max_hours_per_week=16),
            Room(id=1, institution_id=1, dept_id=1, code="601", room_type="CLASSROOM", capacity=60, block="A"),
            TimeSlot(id=1, institution_id=1, academic_year_id=1, shift_code="REGULAR", day="MON", period=1, slot_label="P1", start_time=time(8, 0), end_time=time(8, 50), coordinate_span=1, is_blocked=False),
            TimetableVersion(id=1, institution_id=1, academic_year_id=1, version_label="v1-explain", is_current=True, source="WIZARD", valid_from=date.today(), period_config_snapshot=snap),
        ])
        await db.flush()
        db.add(TimetableEntry(id=1, institution_id=1, timetable_version_id=1, section_id=1, subject_id=1, room_id=1, time_slot_id=1, faculty_ids=[1], entry_type="L", span_periods=1))
        await db.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/timetable/entries/1/explain")
        assert resp.status_code == 200
        data = resp.json()

        assert data["entry_id"] == 1
        assert "room_rationale" in data
        assert "temporal_rationale" in data
        assert "faculty_rationale" in data
        assert data["verification_status"] == "NOT_EVALUATED"
        assert isinstance(data["hard_constraints_satisfied"], list)
        assert isinstance(data["alternative_venues"], list)
        assert "not evaluated" in data["explanation"].lower()


# ============================================================================
# 6. Meta WhatsApp Interactive Quick Reply Webhook Parsing Tests
# ============================================================================

@pytest.mark.asyncio
async def test_meta_whatsapp_quick_reply_button_webhook():
    """Validates parsing of Meta WhatsApp Cloud API button_reply interactive payloads."""
    # Register synthetic pending substitute request
    token = "TESTBTN1"
    SubstituteDispatcher._pending_requests[token] = {
        "institution_id": 1,
        "token": token,
        "session_id": 1,
        "entry_id": 42,
        "substitute_faculty_id": 99,
        "substitute_name": "Dr. Test Substitute",
        "phone_number": "+919999999999",
        "original_faculty_name": "Dr. Absent",
        "reason": "Test Meta Webhook",
        "slot_info": {"day": "MON", "period": 3},
        "candidate_queue": [],
        "status": "PENDING"
    }

    # Meta Quick Reply decline button
    meta_payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {"display_phone_number": "12345", "phone_number_id": "67890"},
                    "messages": [{
                        "from": "+919999999999",
                        "id": "wamid.HBgLM...",
                        "timestamp": "1727400000",
                        "type": "interactive",
                        "interactive": {
                            "type": "button_reply",
                            "button_reply": {
                                "id": "sub_decline_42_99",
                                "title": "Decline"
                            }
                        }
                    }]
                },
                "field": "messages"
            }]
        }]
    }

    mock_db = AsyncMock()
    mock_db.info = {"institution_id": 1}
    res = await SubstituteDispatcher.handle_whatsapp_webhook(mock_db, meta_payload)
    assert res["status"] in ("REJECTED", "CASCADED", "REJECTED_EXHAUSTED")
    assert res["action"] == "REJECT"
    assert SubstituteDispatcher._pending_requests[token]["status"] == "REJECTED"


# ============================================================================
# 7. Solver Rate Limiter Middleware Tests
# ============================================================================

@pytest.mark.asyncio
async def test_solver_rate_limiter_middleware():
    """Validates sliding-window rate limiting on solver execution triggers (HTTP 429)."""
    limiter = SolverRateLimiterMiddleware(app=None, max_requests=3, window_seconds=10)
    client_ip = "192.168.1.100"

    # First 3 requests allowed
    assert limiter.is_rate_limited(client_ip)[0] is False
    assert limiter.is_rate_limited(client_ip)[0] is False
    assert limiter.is_rate_limited(client_ip)[0] is False

    # 4th request must be rate limited (HTTP 429)
    limited, retry_after = limiter.is_rate_limited(client_ip)
    assert limited is True
    assert retry_after > 0
