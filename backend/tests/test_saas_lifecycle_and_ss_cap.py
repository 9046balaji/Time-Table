"""Focused tests for widened SectionSubject 168-slot cap, RESOURCE_MANAGER RBAC,
and tenant lifecycle (suspend, reactivate, scoped recovery bundle)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.institutions import (
    export_institution_recovery_bundle,
    get_institution_quotas,
    reactivate_institution,
    suspend_institution,
    transfer_institution_admin,
    update_institution_quotas,
)
from app.core.auth import VALID_INSTITUTIONAL_ROLES
from app.core.rate_limit import SolverRateLimiterMiddleware
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.institution import Institution
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.user import User


def test_resource_manager_role_registered():
    assert "RESOURCE_MANAGER" in VALID_INSTITUTIONAL_ROLES


@pytest.mark.asyncio
async def test_section_subject_accepts_60_slots_and_rejects_169(async_db_session):
    db = async_db_session
    inst = Institution(name="HighFreq Univ", short_name="HFU", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)
    dept = Department(institution_id=inst.id, code="ENG", name="Engineering")
    db.add(dept)
    await db.flush()
    branch = Branch(institution_id=inst.id, dept_id=dept.id, code="ME", name="Mechanical")
    ay = AcademicYear(institution_id=inst.id, year=2026, semester=1, label="2026-27 Sem 1", is_current=True)
    subj = Subject(institution_id=inst.id, code="HF101", full_name="Studio", lecture_hours=60, tutorial_hours=0, lab_hours=0, slot_type="L", is_lab=False)
    db.add_all([branch, ay, subj])
    await db.flush()
    sec = Section(institution_id=inst.id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I ME-A", strength=40)
    db.add(sec)
    await db.flush()

    ok_row = SectionSubject(institution_id=inst.id, section_id=sec.id, subject_id=subj.id, lecture_slots_needed=60, tutorial_slots_needed=0, lab_slots_needed=0)
    db.add(ok_row)
    await db.flush()
    assert int(ok_row.lecture_slots_needed) == 60

    subj2 = Subject(institution_id=inst.id, code="HF102", full_name="Invalid", lecture_hours=1, tutorial_hours=0, lab_hours=0, slot_type="L", is_lab=False)
    db.add(subj2)
    await db.flush()
    bad_row = SectionSubject(institution_id=inst.id, section_id=sec.id, subject_id=subj2.id, lecture_slots_needed=169, tutorial_slots_needed=0, lab_slots_needed=0)
    db.add(bad_row)
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


@pytest.mark.asyncio
async def test_institution_suspend_reactivate_and_scoped_export_bundle(async_db_session):
    db = async_db_session
    inst_a = Institution(name="Tenant A", short_name="TA", country="IN", timezone="Asia/Kolkata", academic_year_start_month=7)
    inst_b = Institution(name="Tenant B", short_name="TB", country="US", timezone="America/New_York", academic_year_start_month=9)
    db.add_all([inst_a, inst_b])
    await db.flush()
    db.info["institution_id"] = int(inst_a.id)
    db.add(Department(institution_id=inst_a.id, code="DA", name="Dept A"))
    await db.flush()
    db.info["institution_id"] = int(inst_b.id)
    db.add(Department(institution_id=inst_b.id, code="DB", name="Dept B"))
    await db.commit()

    susp = await suspend_institution(institution_id=int(inst_b.id), db=db, _current_user={"role": "SUPER_ADMIN"})
    assert susp["is_active"] is False
    assert susp["status"] == "SUSPENDED"

    # Neighboring tenant A remains active and unaffected
    refreshed_a = (await db.execute(select(Institution).where(Institution.id == inst_a.id))).scalar_one()
    assert refreshed_a.is_active is True

    react = await reactivate_institution(institution_id=int(inst_b.id), db=db, _current_user={"role": "SUPER_ADMIN"})
    assert react["is_active"] is True
    assert react["status"] == "ACTIVE"

    bundle_b = await export_institution_recovery_bundle(
        institution_id=int(inst_b.id),
        db=db,
        current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_b.id)},
    )
    assert bundle_b["institution"]["short_name"] == "TB"
    assert bundle_b["counts"]["departments"] == 1

    # Cross-tenant export denied
    with pytest.raises(HTTPException) as exc_cross:
        await export_institution_recovery_bundle(
            institution_id=int(inst_a.id),
            db=db,
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_b.id)},
        )
    assert exc_cross.value.status_code == 403


@pytest.mark.asyncio
async def test_transfer_admin_and_quotas_enforce_tenant_scope(async_db_session):
    db = async_db_session
    inst_a = Institution(name="Quota A", short_name="QA", country="IN", timezone="UTC", academic_year_start_month=7)
    inst_b = Institution(name="Quota B", short_name="QB", country="US", timezone="America/New_York", academic_year_start_month=9)
    db.add_all([inst_a, inst_b])
    await db.flush()

    db.info["institution_id"] = int(inst_a.id)
    u_a1 = User(institution_id=inst_a.id, email="a1@example.edu", password_hash="x", role="INSTITUTION_ADMIN", is_active=True)
    u_a2 = User(institution_id=inst_a.id, email="a2@example.edu", password_hash="x", role="STAFF", is_active=True)
    db.add_all([u_a1, u_a2])
    await db.flush()

    db.info["institution_id"] = int(inst_b.id)
    u_b1 = User(institution_id=inst_b.id, email="b1@example.edu", password_hash="x", role="INSTITUTION_ADMIN", is_active=True)
    db.add(u_b1)
    await db.commit()

    # Cross-tenant transfer target is rejected
    with pytest.raises(HTTPException) as exc_target:
        await transfer_institution_admin(
            institution_id=int(inst_a.id),
            payload={"new_admin_user_id": int(u_b1.id)},
            db=db,
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_a.id)},
        )
    assert exc_target.value.status_code == 404

    # Same-tenant transfer promotes new admin and demotes previous admin (with Redis revocation)
    from unittest.mock import patch
    _rev_store: dict[str, str] = {}

    class _FakeRedis:
        async def set(self, k, v, ex=None):
            _rev_store[k] = str(v)

        async def get(self, k):
            return _rev_store.get(k)

    with patch("app.core.redis_cache.RedisCacheManager.get_client", return_value=_FakeRedis()):
        db.info["institution_id"] = int(inst_a.id)
        res = await transfer_institution_admin(
            institution_id=int(inst_a.id),
            payload={"new_admin_user_id": int(u_a2.id), "previous_admin_user_id": int(u_a1.id), "demote_previous_admin": True},
            db=db,
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_a.id)},
        )
    assert res["new_admin_user_id"] == int(u_a2.id)
    assert res["new_admin_role"] == "INSTITUTION_ADMIN"
    assert res["demoted_user_id"] == int(u_a1.id)
    assert res["demoted_role"] in VALID_INSTITUTIONAL_ROLES
    assert res["demoted_revocation_status"] == "redis_revoked"
    assert len(_rev_store) == 1

    # Quotas report real counts and unlimited (None) defaults when unconfigured
    quotas = await get_institution_quotas(
        institution_id=int(inst_a.id),
        db=db,
        current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_a.id)},
    )
    assert quotas["institution_id"] == int(inst_a.id)
    assert quotas["source"] == "unconfigured"
    assert quotas["usage"] == {"sections": 0, "rooms": 0, "faculty": 0, "subjects": 0}
    assert all(v is None for v in quotas["limits"].values())

    # Reject non-positive / boolean quota values
    for bad in (0, -5, True, 3.5):
        with pytest.raises(HTTPException) as exc_bad:
            await update_institution_quotas(
                institution_id=int(inst_a.id),
                payload={"rooms": bad},
                db=db,
                _current_user={"role": "SUPER_ADMIN"},
            )
        assert exc_bad.value.status_code == 422

    # Persist real quota in system_settings and read back
    db.info["institution_id"] = int(inst_a.id)
    saved = await update_institution_quotas(
        institution_id=int(inst_a.id),
        payload={"rooms": 25, "sections": None},
        db=db,
        _current_user={"role": "SUPER_ADMIN"},
    )
    assert saved["source"] == "system_settings:institution_quotas"
    assert saved["limits"]["rooms"] == 25
    assert saved["limits"]["sections"] is None

    quotas_after = await get_institution_quotas(
        institution_id=int(inst_a.id),
        db=db,
        current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_a.id)},
    )
    assert quotas_after["source"] == "system_settings:institution_quotas"
    assert quotas_after["limits"]["rooms"] == 25

    with pytest.raises(HTTPException) as exc_q:
        await get_institution_quotas(
            institution_id=int(inst_b.id),
            db=db,
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": int(inst_a.id)},
        )
    assert exc_q.value.status_code == 403


def test_solver_rate_limiter_separates_tenant_buckets():
    limiter = SolverRateLimiterMiddleware(app=None, max_requests=2, window_seconds=60)
    assert limiter.is_rate_limited("tenant:1:10.0.0.1")[0] is False
    assert limiter.is_rate_limited("tenant:1:10.0.0.1")[0] is False
    assert limiter.is_rate_limited("tenant:1:10.0.0.1")[0] is True
    # Neighboring tenant behind the same IP is unaffected
    assert limiter.is_rate_limited("tenant:2:10.0.0.1")[0] is False


@pytest.mark.asyncio
async def test_quota_enforcement_and_dynamic_demand_bounds(async_db_session):
    from app.core.quotas import enforce_institution_quota
    from app.models.room import Room
    from app.models.system_setting import SystemSetting
    from app.services.assignment_demand_validation import invalid_assignment_demand_components

    # Dynamic calendar bound check (no hardcoded 48 ceiling)
    row_60 = {"lecture_slots_needed": 60, "tutorial_slots_needed": 0, "lab_slots_needed": 0}
    assert invalid_assignment_demand_components(row_60) == {}
    assert "lecture_slots_needed" in invalid_assignment_demand_components(row_60, max_slots=40)
    row_169 = {"lecture_slots_needed": 169, "tutorial_slots_needed": 0, "lab_slots_needed": 0}
    assert "lecture_slots_needed" in invalid_assignment_demand_components(row_169)

    db = async_db_session
    inst = Institution(name="Quota Enforce", short_name="QE", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)

    # Unlimited when unconfigured
    await enforce_institution_quota(db, int(inst.id), "rooms")

    # Configure room quota = 1, add 1 room, next create check fails with 409 QUOTA_EXCEEDED
    db.add(SystemSetting(institution_id=inst.id, key="institution_quotas", value={"rooms": 1}))
    db.add(Room(institution_id=inst.id, code="R-101", room_type="Classroom", capacity=40, block="A"))
    await db.flush()

    with pytest.raises(HTTPException) as exc_lim:
        await enforce_institution_quota(db, int(inst.id), "rooms")
    assert exc_lim.value.status_code == 409
    assert exc_lim.value.detail["code"] == "QUOTA_EXCEEDED"
