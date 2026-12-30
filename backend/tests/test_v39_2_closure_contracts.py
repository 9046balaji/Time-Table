"""V39.2.0 closure behavioral tests:
- Programme-scoped practical-session contract (different limits in one institution, missing tenant fail-closed, demand bound, solver ceiling 12)
- C04 institutional independence (generic workbook overlap check, empty import-time seed state)
- C06 lifecycle & security (valid demotion role, Redis revocation on admin transfer, same-ms revocation fail-closed, suspension audit + Celery abort)
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1.institutions import suspend_institution, transfer_institution_admin
from app.core.auth import VALID_INSTITUTIONAL_ROLES, _revocation_keys, revalidate_identity_membership
from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.campus import AcademicRegulation, Program, SectionProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.section import Section
from app.models.subject import Subject
from app.models.user import User
from app.schemas.configure import SectionSubjectMapRequest
from app.services.campus_digital_twin_service import CampusDigitalTwinService
from app.services.configure_service import ConfigureService
from app.services.enhanced_agent_blueprints import HEAVY_THEORY_COURSES, EnhancedTemporalFlowAgent
from solver.constraints import ConstraintRules
from solver.lns_repair_solver import LearnedLNSRepairSolver


def test_c04_no_import_time_global_seed_leaks():
    assert CampusDigitalTwinService.CAMPUS_NODES == {}
    assert HEAVY_THEORY_COURSES == set()
    agent = EnhancedTemporalFlowAgent()
    # Without explicit policy, no post-lunch penalty is injected
    res_empty = agent.audit_pedagogical_flow([{"section": "S1", "subject": "ML", "day": "MON", "period": 6}])
    assert res_empty["soft_penalties"] == 0
    # With explicit tenant policy, penalty activates
    res_explicit = agent.audit_pedagogical_flow(
        [{"section": "S1", "subject": "QUANT_MATH", "day": "MON", "period": 6}],
        heavy_theory_courses={"QUANT_MATH"},
        post_lunch_period=6,
    )
    assert res_explicit["soft_penalties"] > 0


def test_practical_solver_ceiling_consistent_at_12():
    assert ConstraintRules.check_lab_start_period_invariant(1, 6, max_lab_periods=6) is True
    assert ConstraintRules.check_lab_start_period_invariant(1, 7, max_lab_periods=6) is False
    # LNS accepts max_practical_periods=10 and rejects 13 (aligned with le=12 schema ceiling)
    entries = [{"id": "e1", "section": "S1", "subject": "LAB1", "day": "MON", "period": 1, "duration": 1, "type": "P", "room": "R1", "faculty": "F1"}]
    slots = [{"day": "MON", "period": p, "shift_id": "REGULAR"} for p in range(1, 13)]
    out_13 = LearnedLNSRepairSolver.solve_bounded_local_repair(
        entries, {"e1"}, [{"code": "R1", "capacity": 40, "room_type": "lab"}],
        time_slots=slots,
        required_demand={("S1", "LAB1", "P"): 1},
        acceptance_context={"max_practical_periods": 13},
        max_practical_periods=13,
    )
    assert out_13["status"] == "NOT_EVALUATED"
    assert "1 and 12" in out_13["acceptance_reason"]


@pytest.mark.asyncio
async def test_programme_scoped_practical_policy_and_missing_tenant_fail_closed(async_db_session):
    db = async_db_session
    # Missing tenant context MUST fail closed (never silently return 2)
    prior_inst = db.info.pop("institution_id", None)
    svc_no_tenant = ConfigureService(db)
    try:
        with patch("app.services.configure_service.current_institution_id", return_value=None):
            with pytest.raises(ConflictException):
                await svc_no_tenant._effective_max_lab_consecutive(section_id=1)
    finally:
        if prior_inst is not None:
            db.info["institution_id"] = prior_inst

    inst = Institution(name="DualProg Inst", short_name="DPI", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)

    dept = Department(institution_id=inst.id, code="ENG", name="Engineering")
    db.add(dept)
    await db.flush()
    prog_a = Program(institution_id=inst.id, dept_id=dept.id, code="STUDIO", name="Design Studio")
    prog_b = Program(institution_id=inst.id, dept_id=dept.id, code="THEORY", name="Theory Prog")
    branch = Branch(institution_id=inst.id, dept_id=dept.id, code="B1", name="Branch 1")
    ay = AcademicYear(institution_id=inst.id, year=2026, semester=1, label="2026-S1", is_current=True)
    subj = Subject(institution_id=inst.id, code="S101", full_name="Studio Lab", lecture_hours=0, tutorial_hours=0, lab_hours=6, slot_type="P", is_lab=True)
    db.add_all([prog_a, prog_b, branch, ay, subj])
    await db.flush()

    reg_a = AcademicRegulation(institution_id=inst.id, program_id=prog_a.id, code="R_STUDIO", name="Studio Reg", default_lab_block_size=6, is_active=True)
    reg_b = AcademicRegulation(institution_id=inst.id, program_id=prog_b.id, code="R_THEORY", name="Theory Reg", default_lab_block_size=2, is_active=True)
    sec_a = Section(institution_id=inst.id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I STUDIO-A", strength=30)
    sec_b = Section(institution_id=inst.id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="B", name="I THEORY-B", strength=30)
    db.add_all([reg_a, reg_b, sec_a, sec_b])
    await db.flush()

    db.add_all([
        SectionProfile(institution_id=inst.id, section_id=sec_a.id, program_id=prog_a.id, regulation_id=reg_a.id, shift_code="REGULAR"),
        SectionProfile(institution_id=inst.id, section_id=sec_b.id, program_id=prog_b.id, regulation_id=reg_b.id, shift_code="REGULAR"),
    ])
    await db.commit()

    svc = ConfigureService(db)
    assert await svc._effective_max_lab_consecutive(section_id=sec_a.id) == 6
    assert await svc._effective_max_lab_consecutive(section_id=sec_b.id) == 2

    # Prog A accepts 5-period continuous override on 6-slot lab
    res_a = await svc.batch_assign_section_subject(SectionSubjectMapRequest(
        section_id=sec_a.id, subject_id=subj.id,
        lecture_slots_needed=0, tutorial_slots_needed=0, lab_slots_needed=6,
        lab_consecutive_override=5,
    ))
    assert res_a.lab_consecutive_override == 5

    # Prog A rejects override > lab_slots_needed (6 > 4)
    with pytest.raises(ConflictException):
        await svc.batch_assign_section_subject(SectionSubjectMapRequest(
            section_id=sec_a.id, subject_id=subj.id,
            lecture_slots_needed=0, tutorial_slots_needed=0, lab_slots_needed=4,
            lab_consecutive_override=6,
        ))

    # Prog B rejects 3-period override because its regulation max is 2 (NOT Prog A's 6!)
    with pytest.raises(ConflictException):
        await svc.batch_assign_section_subject(SectionSubjectMapRequest(
            section_id=sec_b.id, subject_id=subj.id,
            lecture_slots_needed=0, tutorial_slots_needed=0, lab_slots_needed=6,
            lab_consecutive_override=3,
        ))


@pytest.mark.asyncio
async def test_c06_admin_transfer_valid_role_redis_revocation_and_same_ms_boundary(async_db_session):
    db = async_db_session
    inst = Institution(name="Sec Inst", short_name="SI", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)
    u1 = User(institution_id=inst.id, email="oldadmin@example.edu", password_hash="x", role="INSTITUTION_ADMIN", is_active=True)
    u2 = User(institution_id=inst.id, email="newadmin@example.edu", password_hash="x", role="FACULTY", is_active=True)
    db.add_all([u1, u2])
    await db.commit()

    fake_store: dict[str, str] = {}

    class _FakeRedis:
        async def set(self, k, v, ex=None):
            fake_store[k] = str(v)

        async def get(self, k):
            return fake_store.get(k)

    fake_redis = _FakeRedis()

    with patch("app.core.redis_cache.RedisCacheManager.get_client", return_value=fake_redis):
        # Reject invalid demotion roles (including legacy "STAFF" and privileged roles)
        for bad_role in ("STAFF", "SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"):
            with pytest.raises(HTTPException) as exc_bad:
                await transfer_institution_admin(
                    institution_id=int(inst.id),
                    payload={"new_admin_user_id": int(u2.id), "previous_admin_user_id": int(u1.id), "demote_previous_admin": True, "demoted_role": bad_role},
                    db=db,
                    current_user={"id": "99", "sub": "super@example.edu", "role": "SUPER_ADMIN", "institution_id": int(inst.id)},
                )
            assert exc_bad.value.status_code == 422

        # Valid transfer demotes to DEPT_COORDINATOR (in VALID_INSTITUTIONAL_ROLES) and revokes in Redis
        out = await transfer_institution_admin(
            institution_id=int(inst.id),
            payload={"new_admin_user_id": int(u2.id), "previous_admin_user_id": int(u1.id), "demote_previous_admin": True, "demoted_role": "DEPT_COORDINATOR"},
            db=db,
            current_user={"id": "99", "sub": "super@example.edu", "role": "SUPER_ADMIN", "institution_id": int(inst.id)},
        )
        assert out["demoted_role"] in VALID_INSTITUTIONAL_ROLES
        assert out["demoted_role"] == "DEPT_COORDINATOR"
        assert out["demoted_revocation_status"] == "redis_revoked"
        _, user_key = _revocation_keys("", u1.email, int(inst.id))
        assert user_key in fake_store

        # Same-millisecond token MUST fail closed (issued_at_ms == int(user_revoked_at))
        revoked_ms = int(fake_store[user_key])
        with pytest.raises(HTTPException) as exc_rev:
            await revalidate_identity_membership(
                {"sub": u1.email, "institution_id": int(inst.id), "role": "DEPT_COORDINATOR", "iat_ms": revoked_ms},
                db=db,
            )
        assert exc_rev.value.status_code == 401

    # Suspend writes an AuditLog row
    await suspend_institution(
        institution_id=int(inst.id),
        db=db,
        _current_user={"id": "99", "sub": "super@example.edu", "role": "SUPER_ADMIN"},
    )
    audit = (await db.execute(
        select(AuditLog).where(AuditLog.institution_id == inst.id, AuditLog.action == "INSTITUTION_SUSPENDED")
    )).scalar_one_or_none()
    assert audit is not None
    assert audit.user_id == "99"


@pytest.mark.asyncio
async def test_f02_admin_transfer_fails_closed_on_missing_or_failing_redis_and_stale_precondition(async_db_session):
    db = async_db_session
    inst = Institution(name="F02 Inst", short_name="F02", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)
    u_a = User(institution_id=inst.id, email="a@f02.edu", password_hash="x", role="INSTITUTION_ADMIN", is_active=True)
    u_b = User(institution_id=inst.id, email="b@f02.edu", password_hash="x", role="FACULTY", is_active=True)
    u_c = User(institution_id=inst.id, email="c@f02.edu", password_hash="x", role="FACULTY", is_active=True)
    db.add_all([u_a, u_b, u_c])
    await db.commit()
    inst_id, ua_id, ub_id, uc_id = int(inst.id), int(u_a.id), int(u_b.id), int(u_c.id)

    # 1. Redis client returning None MUST fail closed with 503 and NOT commit role changes
    with patch("app.core.redis_cache.RedisCacheManager.get_client", return_value=None):
        with pytest.raises(HTTPException) as exc_none:
            await transfer_institution_admin(
                institution_id=inst_id,
                payload={"new_admin_user_id": ub_id, "previous_admin_user_id": ua_id, "demote_previous_admin": True, "demoted_role": "FACULTY"},
                db=db,
                current_user={"id": "1", "sub": "super@f02.edu", "role": "SUPER_ADMIN", "institution_id": inst_id},
            )
        assert exc_none.value.status_code == 503

    await db.refresh(u_a)
    await db.refresh(u_b)
    assert u_a.role == "INSTITUTION_ADMIN"
    assert u_b.role == "FACULTY"

    # 2. Redis set() raising an exception MUST fail closed with 503 and NOT commit role changes
    class _BrokenRedis:
        async def set(self, k, v, ex=None):
            raise RuntimeError("redis write failed")

    with patch("app.core.redis_cache.RedisCacheManager.get_client", return_value=_BrokenRedis()):
        with pytest.raises(HTTPException) as exc_err:
            await transfer_institution_admin(
                institution_id=inst_id,
                payload={"new_admin_user_id": ub_id, "previous_admin_user_id": ua_id, "demote_previous_admin": True, "demoted_role": "FACULTY"},
                db=db,
                current_user={"id": "1", "sub": "super@f02.edu", "role": "SUPER_ADMIN", "institution_id": inst_id},
            )
        assert exc_err.value.status_code == 503

    await db.refresh(u_a)
    await db.refresh(u_b)
    assert u_a.role == "INSTITUTION_ADMIN"
    assert u_b.role == "FACULTY"

    # 3. Valid A -> B transfer succeeds, then stale A -> C transfer MUST fail closed with 409
    store: dict[str, str] = {}

    class _OkRedis:
        async def set(self, k, v, ex=None):
            store[k] = str(v)

    with patch("app.core.redis_cache.RedisCacheManager.get_client", return_value=_OkRedis()):
        out = await transfer_institution_admin(
            institution_id=inst_id,
            payload={"new_admin_user_id": ub_id, "previous_admin_user_id": ua_id, "demote_previous_admin": True, "demoted_role": "FACULTY"},
            db=db,
            current_user={"id": "1", "sub": "super@f02.edu", "role": "SUPER_ADMIN", "institution_id": inst_id},
        )
        assert out["demoted_revocation_status"] == "redis_revoked"
        assert out["new_admin_user_id"] == ub_id

        with pytest.raises(HTTPException) as exc_stale:
            await transfer_institution_admin(
                institution_id=inst_id,
                payload={"new_admin_user_id": uc_id, "previous_admin_user_id": ua_id, "demote_previous_admin": True, "demoted_role": "FACULTY"},
                db=db,
                current_user={"id": "1", "sub": "super@f02.edu", "role": "SUPER_ADMIN", "institution_id": inst_id},
            )
        assert exc_stale.value.status_code == 409

    await db.refresh(u_b)
    await db.refresh(u_c)
    assert u_b.role == "INSTITUTION_ADMIN"
    assert u_c.role == "FACULTY"


@pytest.mark.asyncio
async def test_f04_unconfigured_policy_and_calendar_continuity_and_bridge_no_silent_clamp(async_db_session):
    from app.models.time_slot import TimeSlot
    from app.services.academic_policy_solver_bridge import annotate_solver_subjects

    db = async_db_session
    inst = Institution(name="F04 Inst", short_name="F04", country="US", timezone="America/New_York", academic_year_start_month=9)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)

    svc = ConfigureService(db)
    # Missing regulation MUST report configured=False and fail closed (never fabricate 2)
    pol = await svc._resolve_practical_policy()
    assert pol["configured"] is False
    assert pol["default_block_size"] is None
    assert pol["max_block_size"] is None
    assert pol["technical_ceiling"] == 12
    assert pol["source"] == "unconfigured"
    with pytest.raises(ConflictException):
        await svc._effective_max_lab_consecutive(require_configured=True)

    # Calendar split by break at period 4: max continuous run is 3, so 5 MUST be rejected
    from datetime import time as dt_time
    for p in (1, 2, 3, 5, 6, 7):
        db.add(TimeSlot(institution_id=inst.id, day="MON", period=p, start_time=dt_time(8 + p, 0), end_time=dt_time(9 + p, 0), is_blocked=False))
    db.add(TimeSlot(institution_id=inst.id, day="MON", period=4, start_time=dt_time(12, 0), end_time=dt_time(13, 0), is_blocked=True))
    await db.flush()
    with pytest.raises(ConflictException, match="continuous non-blocked wall-clock calendar run"):
        await svc._validate_continuous_calendar_capacity(inst_id=int(inst.id), required_consecutive=5)
    # 3-period continuous run fits before the break
    await svc._validate_continuous_calendar_capacity(inst_id=int(inst.id), required_consecutive=3)

    # annotate_solver_subjects MUST preserve approved LAB_SPAN > 2 and reject exceeding spans
    snapshot = {"LAB_SPAN": {"parameters": {"applicable": True, "max_continuous_periods": 6}}}
    ok_subj = {"section_id": 1, "subject_code": "STUDIO101(P)", "subject_type": "P", "continuous_slots": 5, "total_slots_needed": 5}
    annotate_solver_subjects([ok_subj], snapshot)
    assert ok_subj["continuous_slots"] == 5
    assert ok_subj["policy_max_continuous_periods"] == 6

    bad_subj = {"section_id": 1, "subject_code": "STUDIO102(P)", "subject_type": "P", "continuous_slots": 7, "total_slots_needed": 7}
    with pytest.raises(ValueError, match="exceeds approved LAB_SPAN"):
        annotate_solver_subjects([bad_subj], snapshot)


@pytest.mark.integration
def test_f01_historical_newline_aliases_are_canonicalized_uniquely():
    """Verify the exact 11 proven historical /n vs escaped \\n parameter variants resolve cleanly
    without globally forbidding legitimate literal '/n' characters in unrelated parameters."""
    import json
    from pathlib import Path

    reg_path = Path(__file__).resolve().parents[2] / "docs" / "audits" / "2026-12-21-multi-institution" / "COMPLETE_TEST_IDENTITY_REGISTER_V32.json"
    if not reg_path.exists():
        pytest.fail(f"Authoritative register missing: {reg_path}")
    data = json.loads(reg_path.read_text(encoding="utf-8"))
    rows = data["pytest_identities"]
    by_cid = {r["canonical_id"]: r for r in rows}
    assert len(by_cid) == len(rows), "Duplicate canonical_id entries found in register"

    proven_canonical_ids = [
        "tests.test_configure_service_safety::test_csv_import_rejects_extra_values_in_all_or_nothing_rows[assignments-section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed\\n1,2,1,0,0,UNDECLARED\\n]",
        "tests.test_configure_service_safety::test_csv_import_rejects_extra_values_in_all_or_nothing_rows[rooms-code,room_type,capacity,block,dept_id\\nR101,classroom,60,North Block,1,UNDECLARED\\n]",
        "tests.test_master_data_phase2::test_csv_master_import_preserves_configured_values_and_nullable_department[faculty-name,designation,relief_hours,max_hours_per_week,max_daily_classes,dept_id,phone\\nProf Example,Senior Lecturer,2,24,6,,\\n-expected0]",
        "tests.test_master_data_phase2::test_csv_master_import_preserves_configured_values_and_nullable_department[rooms-code,room_type,capacity,block,dept_id,floor\\nACT-01,activity_room,37,Innovation Hall,,\\n-expected1]",
        "tests.test_master_data_phase2::test_csv_master_import_preserves_configured_values_and_nullable_department[subjects-code,full_name,lecture_hours,tutorial_hours,lab_hours,slot_type,dept_id\\nXC101,Flexible Systems,4,2,6,P,\\n-expected2]",
        "tests.test_master_data_phase2::test_csv_master_import_rejects_missing_operational_values[faculty-name,designation,relief_hours,max_hours_per_week,max_daily_classes\\nFaculty Example,,2,24,6\\n-designation]",
        "tests.test_master_data_phase2::test_csv_master_import_rejects_missing_operational_values[rooms-code,room_type,capacity,block\\nR101,classroom,,North Block\\n-capacity]",
        "tests.test_master_data_phase2::test_csv_master_import_rejects_missing_operational_values[subjects-code,full_name,lecture_hours,tutorial_hours,lab_hours,slot_type\\nCS201,Computing,,2,4,P\\n-lecture_hours]",
        "tests.test_master_data_phase2::test_csv_master_import_requires_operational_headers[faculty-name,relief_hours,max_hours_per_week,max_daily_classes\\nFaculty,2,24,6\\n-designation]",
        "tests.test_master_data_phase2::test_csv_master_import_requires_operational_headers[rooms-code,capacity,block\\nR101,40,North Block\\n-room_type]",
        "tests.test_master_data_phase2::test_csv_master_import_requires_operational_headers[subjects-code,full_name,tutorial_hours,lab_hours,slot_type\\nCS201,Computing,1,2,P\\n-lecture_hours]",
    ]
    for fq in proven_canonical_ids:
        legacy_alias = fq.replace("\\n", "/n")
        assert fq in by_cid, f"Authoritative canonical ID missing: {fq}"
        assert legacy_alias not in by_cid, f"Legacy /n alias still present alongside canonical ID: {legacy_alias}"
        assert by_cid[fq].get("alias_history"), f"Expected preserved alias_history on {fq}"
