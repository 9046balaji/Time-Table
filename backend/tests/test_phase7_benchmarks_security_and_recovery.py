"""Phase 7 release hardening tests: multi-scale benchmarks, adversarial security, tamper proof & recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.academic_year import AcademicYear
from app.models.institution import Institution
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services import durable_solve_jobs as jobs
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService
from app.schemas.multi_campus import TimeGridPresetRequest
from backend.solver.multi_scale_benchmark import generate_workload, run_benchmark_tier
from main import app


@pytest.mark.no_db
def test_benchmark_small_gulf_10_sections_and_large_100_preflight():
    # Full end-to-end CP-SAT benchmark on 10 Gulf sections (SUN-THU, CBCS, FPGA batches)
    small = run_benchmark_tier("SMALL_GULF_10", seed=42, timeout_seconds=30, use_hierarchical=True)
    assert small["preflight_feasible"] is True
    assert small["preflight_ms"] < 500.0
    assert small["graph_feasible"] is True
    assert small["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert small["demand_completion_pct"] == 100.0
    assert small["checker_is_valid"] is True
    assert small["hard_violations"] == 0
    assert small["shift_domains_valid"] is True

    # Verify Large 100-section / 150-faculty / 60-room Dual-Shift preflight & graph throughput
    large_wl = generate_workload("LARGE_DUALSHIFT_100", seed=42)
    assert len(large_wl.sections) == 100
    assert len(large_wl.rooms) == 60
    assert large_wl.max_period == 10
    from backend.solver.dynamic_constraint_compiler import preflight_pigeonhole_audit
    from backend.solver.graph_feasibility import TimetableConflictGraph

    pf = preflight_pigeonhole_audit(
        sections=large_wl.sections,
        section_subjects=large_wl.section_subjects,
        rooms=large_wl.rooms,
        time_slots=large_wl.time_slots,
        room_profiles=large_wl.room_profiles,
        section_profiles=large_wl.section_profiles,
        subject_profiles=large_wl.subject_profiles,
        section_batches=large_wl.section_batches,
    )
    assert pf["feasible"] is True
    assert pf["max_period"] == 10
    assert pf["usable_slots"] == 60

    ga = TimetableConflictGraph(
        sections=large_wl.sections,
        section_subjects=large_wl.section_subjects,
        time_slots=large_wl.time_slots,
        elective_baskets=large_wl.elective_baskets,
    ).audit_feasibility()
    assert ga["is_feasible"] is True
    assert ga["max_clique_size"] <= 60


@pytest.mark.slow
@pytest.mark.no_db
def test_benchmark_medium_44_and_large_100_cpsat_full_solve():
    # Forty-five seconds is too close to the 44-stage sequential solve wall
    # time on supported Windows/CI hosts; preserve a complete-demand budget.
    med = run_benchmark_tier("MEDIUM_MULTI_44", seed=42, timeout_seconds=90, use_hierarchical=True)
    assert med["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert med["demand_completion_pct"] == 100.0
    assert med["hard_violations"] == 0
    assert med["shift_domains_valid"] is True

    large = run_benchmark_tier("LARGE_DUALSHIFT_100", seed=42, timeout_seconds=180, use_hierarchical=True)
    assert large["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert large["demand_completion_pct"] == 100.0
    assert large["hard_violations"] == 0
    assert large["shift_domains_valid"] is True


@pytest.mark.asyncio
async def test_adversarial_penetration_rbac_and_sha256_certificate_tamper_detection(async_db_session: AsyncSession):
    # Seed Tenant 1 (VFSTR) and Tenant 2 (College B)
    if await async_db_session.get(Institution, 1) is None:
        async_db_session.add(
            Institution(id=1, short_name="VFSTR", name="VFSTR Univ", working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"], daily_periods=8, is_active=True)
        )
        await async_db_session.flush()
    async_db_session.info["institution_id"] = 1
    await MultiCampusTimeGridService(async_db_session, 1).generate_timegrid_from_preset(
        TimeGridPresetRequest(preset_key="INDIAN_AICTE_6X8", shift_code="REGULAR", sync_legacy_time_slots=True)
    )

    async def override_db():
        yield async_db_session

    actor: Dict[str, Any] = {"sub": "super@platform.io", "role": "SUPER_ADMIN", "institution_id": 1}

    async def override_user():
        return actor

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            c_res = await client.post(
                "/api/v1/institutions",
                json={
                    "name": "Adversarial Target College",
                    "short_name": "ADV-COL",
                    "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                    "daily_periods": 7,
                    "morning_start": "09:00",
                },
            )
            assert c_res.status_code == 201
            b_id = int(c_res.json()["institution"]["id"])

            bootstrap_payload = {
                "department_code": "ADV",
                "department_name": "Adversarial Dept",
                "branch_code": "ADV",
                "branch_name": "Adversarial Branch",
                "academic_year": 2026,
                "semester": 1,
                "academic_label": "2026-27 ODD",
                "campus_code": "MAIN",
                "campus_name": "Main Campus",
                "building_code": "A",
                "building_name": "Block A",
                "rooms": [
                    {"code": "R101", "room_type": "classroom", "capacity": 70, "block": "A", "gpu_capable": False, "is_ada_accessible": False},
                    {"code": "R102", "room_type": "classroom", "capacity": 70, "block": "A", "gpu_capable": False, "is_ada_accessible": False},
                ],
                "faculty": [{
                    "employee_id": "AF1",
                    "name": "Prof. Adversarial",
                    "designation": "Assistant Professor",
                    "max_hours_per_week": 16,
                    "max_daily_classes": 4,
                }],
                "subjects": [{
                    "code": "CS101",
                    "full_name": "Intro CS",
                    "lecture_hours": 2,
                    "tutorial_hours": 0,
                    "lab_hours": 0,
                    "is_lab": False,
                    "gpu_required": False,
                    "slot_type": "L",
                    "delivery_modality": "IN_PERSON",
                    "lab_batch_required": False,
                }],
                "sections": [{"year_level": 2, "label": "A", "name": "ADV-A", "strength": 60, "shift_code": "REGULAR"}],
                "assignments": [{
                    "section_name": "ADV-A",
                    "subject_code": "CS101",
                    "lecture_slots": 2,
                    "tutorial_slots": 0,
                    "lab_slots": 0,
                    "lecture_faculty_emp_id": "AF1",
                }],
            }
            prev = await client.post(
                f"/api/v1/institutions/{b_id}/bootstrap/preview",
                json=bootstrap_payload,
            )
            assert prev.status_code == 200, prev.text
            boot = await client.post(
                f"/api/v1/institutions/{b_id}/bootstrap",
                json={"payload": bootstrap_payload, "preview_token": prev.json()["preview_token"]},
            )
            assert boot.status_code == 200, boot.text

            # Seed version & two non-clashing entries for College B
            async_db_session.info["institution_id"] = b_id
            ay_b = (await async_db_session.execute(select(AcademicYear).where(AcademicYear.institution_id == b_id))).scalar_one()
            ver = TimetableVersion(institution_id=b_id, academic_year_id=int(ay_b.id), version_label="ADV-V1", is_current=True, source="SOLVER")
            async_db_session.add(ver)
            await async_db_session.flush()
            ver_id = int(ver.id)

            from app.models.faculty import Faculty
            from app.models.room import Room
            from app.models.section import Section
            from app.models.subject import Subject

            sec_row = (await async_db_session.execute(select(Section).where(Section.institution_id == b_id))).scalar_one()
            sub_row = (await async_db_session.execute(select(Subject).where(Subject.institution_id == b_id))).scalar_one()
            rms = (await async_db_session.execute(select(Room).where(Room.institution_id == b_id).order_by(Room.id))).scalars().all()
            fac_row = (await async_db_session.execute(select(Faculty).where(Faculty.institution_id == b_id))).scalar_one()
            ts_rows = (await async_db_session.execute(select(TimeSlot).where(TimeSlot.institution_id == b_id, TimeSlot.period.isnot(None)).order_by(TimeSlot.id))).scalars().all()

            e1 = TimetableEntry(
                institution_id=b_id, timetable_version_id=ver_id, section_id=int(sec_row.id),
                subject_id=int(sub_row.id), room_id=int(rms[0].id), time_slot_id=int(ts_rows[0].id),
                faculty_ids=[int(fac_row.id)], entry_type="L", span_periods=1,
            )
            e2 = TimetableEntry(
                institution_id=b_id, timetable_version_id=ver_id, section_id=int(sec_row.id),
                subject_id=int(sub_row.id), room_id=int(rms[0].id), time_slot_id=int(ts_rows[1].id),
                faculty_ids=[int(fac_row.id)], entry_type="L", span_periods=1,
            )
            async_db_session.add_all([e1, e2])
            await async_db_session.commit()

            # Initial clean SHA-256 certificate
            cert_1 = (await client.get(f"/api/v1/institutions/{b_id}/versions/{ver_id}/certificate")).json()
            assert cert_1["is_verified_conflict_free"] is True
            sha_before = cert_1["certificate_sha256"]

            # Tamper entry 2 to another room -> certificate SHA-256 MUST detect the change immediately!
            e2.room_id = int(rms[1].id)
            await async_db_session.commit()
            cert_2 = (await client.get(f"/api/v1/institutions/{b_id}/versions/{ver_id}/certificate")).json()
            assert cert_2["certificate_sha256"] != sha_before

            # Adversarial RBAC & cross-tenant penetration checks
            for bad_role in ("STUDENT", "FACULTY", "ADMIN", "INSTITUTION_ADMIN"):
                actor = {"sub": f"{bad_role.lower()}@adv.edu", "role": bad_role, "institution_id": b_id}
                r_create = await client.post("/api/v1/institutions", json={"name": "Rogue", "short_name": "ROGUE"})
                assert r_create.status_code == 403, f"Role {bad_role} should be denied institution creation"

                # Attempting to access Tenant 1 resources while holding Tenant B token -> 403
                assert (await client.get("/api/v1/institutions/1")).status_code == 403
                assert (await client.get("/api/v1/institutions/1/readiness")).status_code == 403
                assert (await client.get("/api/v1/institutions/1/versions/1/certificate")).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_multi_tenant_worker_crash_recovery_fencing_and_cross_tenant_cancel_guard(async_db_session: AsyncSession):
    db = async_db_session
    for iid, code in ((1, "T1"), (2, "T2")):
        if await db.get(Institution, iid) is None:
            db.add(Institution(id=iid, short_name=code, name=f"Inst {code}", is_active=True))
    await db.flush()

    db.info["institution_id"] = 2
    job, _ = await jobs.create_job(
        db,
        institution_id=2,
        request_kind="solve_config",
        request_snapshot={"algorithm": "CP-SAT", "institution_id": 2, "allow_dynamic_calendar": True},
        idempotency_key="phase7-recovery-tenant2",
    )

    # Tenant 1 cannot inspect or cancel Tenant 2's durable job
    assert await jobs.get_job(db, 1, job.id) is None
    assert await jobs.request_cancel(db, 1, job.id) is None

    # Simulate worker attempt 1 crashing after lease expiry -> retry claim -> attempt 1 fenced (409)
    a1 = await jobs.claim_job(db, 2, job.id)
    assert a1 is not None and int(a1.attempt_count) == 1
    setattr(a1, "lease_expires_at", datetime.now(timezone.utc) - timedelta(seconds=2))
    await db.commit()

    await jobs.retry_job(db, 2, job.id)
    a2 = await jobs.claim_job(db, 2, job.id)
    assert a2 is not None and int(a2.attempt_count) == 2

    with pytest.raises(HTTPException) as fenced:
        await jobs.transition_job(db, 2, job.id, "failed", expected_attempt_count=1)
    assert fenced.value.status_code == 409

    # Cooperative cancellation by owning Tenant 2 succeeds cleanly
    cancelled = await jobs.request_cancel(db, 2, job.id)
    assert cancelled is not None and cancelled.cancel_requested is True
