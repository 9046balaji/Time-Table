"""Tests covering all newly implemented gaps from report.md:
- Gap B: Portable config package v2.1.0 (campuses, buildings, shifts, constraint_definitions, combined_cohorts)
- Gap C: Dry-run import preview & per-section effective-config endpoint
- Gap E: Reconciled authoritative rule catalog (HC-01..HC-15, SC-01..SC-12, 13 policy topics)
- Gap F: Onboarding draft save/resume
- Gap H: Declarative custom activity definitions (rejects executable/extra fields)
"""
from __future__ import annotations

import datetime as dt
import json

import pytest
from fastapi import HTTPException

from app.api.v1.constraints import get_rule_catalog
from app.api.v1.institutions import (
    dry_run_institution_config_package,
    get_custom_activity_definitions,
    get_institution_config_package,
    get_onboarding_draft,
    get_section_effective_config,
    import_institution_config_package,
    save_custom_activity_definitions,
    save_onboarding_draft,
)
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import AcademicRegulation, Building, CalendarShift, Campus, Program, SectionProfile
from app.models.combined_cohort import CombinedCohort
from app.models.constraint_definition import ConstraintDefinition
from app.models.department import Department
from app.models.institution import Institution
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot


@pytest.mark.asyncio
async def test_rule_catalog_reconciles_all_hc_sc_and_policy_topics():
    cat = await get_rule_catalog()
    hc_codes = {r["code"] for r in cat["hard_constraints"]}
    sc_codes = {r["code"] for r in cat["soft_constraints"]}
    topics = {t["topic"] for t in cat["policy_topics"]}
    assert len(hc_codes) == 15
    assert len(sc_codes) == 12
    assert len(topics) == 13
    integrity = {r["code"]: r["can_disable"] for r in cat["hard_constraints"] if r["level"] == "integrity"}
    assert integrity == {"HC-01": False, "HC-02": False, "HC-03": False}
    hc09 = next(r for r in cat["hard_constraints"] if r["code"] == "HC-09")
    assert hc09["historical_alias_note"]


@pytest.mark.asyncio
async def test_config_package_v2_1_dry_run_full_roundtrip_and_section_preview(async_db_session):
    db = async_db_session
    inst_src = Institution(
        name="Source Univ", short_name="SRC", country="US", timezone="America/New_York",
        academic_year_start_month=9, working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=10, period_duration_minutes=50, morning_start=dt.time(8, 0), is_active=True,
    )
    inst_dst = Institution(
        name="Dest Univ", short_name="DST", country="AE", timezone="Asia/Dubai",
        academic_year_start_month=9, working_days=["SUN", "MON", "TUE", "WED", "THU"],
        daily_periods=6, period_duration_minutes=50, morning_start=dt.time(8, 0), is_active=True,
    )
    db.add_all([inst_src, inst_dst])
    await db.flush()
    src_id, dst_id = int(inst_src.id), int(inst_dst.id)

    db.info["institution_id"] = src_id
    campus = Campus(institution_id=src_id, code="NORTH", name="North Campus", timezone="America/New_York", is_default=True, is_active=True)
    dept = Department(institution_id=src_id, code="ARCH", name="Architecture")
    db.add_all([campus, dept])
    await db.flush()
    bldg = Building(institution_id=src_id, campus_id=campus.id, code="B1", name="Studio Hall", floors_count=3, is_active=True)
    prog = Program(institution_id=src_id, dept_id=dept.id, code="BARCH", name="B.Arch", degree_level="UG", duration_years=5)
    branch = Branch(institution_id=src_id, dept_id=dept.id, code="AR", name="Architecture")
    ay = AcademicYear(institution_id=src_id, year=2026, semester=1, label="2026-S1", is_current=True)
    shift = CalendarShift(institution_id=src_id, code="DAY", name="Day Shift", start_time=dt.time(8, 0), end_time=dt.time(18, 0), is_default=True, is_active=True)
    sub = Subject(institution_id=src_id, dept_id=dept.id, code="AR501", full_name="Design Studio", lecture_hours=0, tutorial_hours=0, lab_hours=5, is_lab=True, slot_type="P", requires_consecutive=5)
    db.add_all([bldg, prog, branch, ay, shift, sub])
    await db.flush()
    reg = AcademicRegulation(institution_id=src_id, program_id=prog.id, code="R_AR", name="Arch Reg", default_lab_block_size=2, max_lab_block_size=6, is_active=True)
    sec = Section(institution_id=src_id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I AR-A", strength=25)
    db.add_all([reg, sec])
    await db.flush()
    db.add(SectionProfile(institution_id=src_id, section_id=sec.id, campus_id=campus.id, program_id=prog.id, regulation_id=reg.id, shift_code="DAY"))
    db.add(TimeSlot(institution_id=src_id, day="MON", period=1, start_time=dt.time(8, 0), end_time=dt.time(9, 0), is_blocked=False))
    db.add(ConstraintDefinition(institution_id=src_id, code="CUSTOM-1", name="Custom Rule", type="SOFT", category="GENERAL", default_weight=10.0, weight=15.0, is_active=True, is_locked=False, is_custom=True, parameters=json.dumps({"kind": "prefer_slot"})))
    db.add(CombinedCohort(institution_id=src_id, code="COH-1", primary_section_name="I AR-A", secondary_section_names=["I AR-B"], subject_code="AR501", subject_name="Design Studio", is_active=True))
    await db.commit()

    sa = {"role": "SUPER_ADMIN", "institution_id": src_id}

    # Per-section effective-config preview
    sec_eff = await get_section_effective_config(src_id, int(sec.id), db=db, current_user=sa)
    assert sec_eff["practical_policy"]["configured"] is True
    assert sec_eff["practical_policy"]["default_block_size"] == 2
    assert sec_eff["practical_policy"]["max_block_size"] == 6

    # Seed a custom activity definition & attempt to import a disabled HC-01
    await save_custom_activity_definitions(
        src_id,
        payload=[{"code": "studio_crit", "name": "Studio Critique", "requires_equipment": True, "consecutive_periods": 3}],
        db=db,
        current_user=sa,
    )
    db.add(ConstraintDefinition(institution_id=src_id, code="HC-01", name="No Faculty Clash", type="SOFT", category="INTEGRITY", default_weight=0.0, weight=0.0, is_active=False, is_locked=False, is_custom=False))
    await db.commit()

    # Export v2.2.0 package
    pkg = await get_institution_config_package(src_id, db=db, current_user=sa)
    assert pkg["schema_version"] == "2.2.0"
    assert len(pkg["campuses"]) == 1
    assert len(pkg["buildings"]) == 1
    assert len(pkg["shifts"]) == 1
    assert len(pkg["constraint_definitions"]) == 2
    assert len(pkg["combined_cohorts"]) == 1
    assert len(pkg["activity_definitions"]) == 1
    assert pkg["activity_definitions"][0]["code"] == "STUDIO_CRIT"

    # Dry-run on destination does NOT commit any rows
    db.info["institution_id"] = dst_id
    dr = await dry_run_institution_config_package(dst_id, payload=pkg, db=db, current_user=sa)
    assert dr["dry_run"] is True
    assert dr["would_create"]["campuses"] == 1
    assert dr["would_create"]["buildings"] == 1
    assert dr["would_create"]["shifts"] == 1
    assert dr["would_create"]["constraint_definitions"] == 2
    assert dr["would_create"]["combined_cohorts"] == 1
    assert dr["would_create"]["activity_definitions"] == 1

    # Real import commits cleanly and enforces integrity lock on HC-01
    imp1 = await import_institution_config_package(dst_id, payload=pkg, db=db, current_user=sa)
    assert imp1["created"]["campuses"] == 1
    assert imp1["created"]["buildings"] == 1
    assert imp1["created"]["shifts"] == 1
    assert imp1["created"]["constraint_definitions"] == 2
    assert imp1["created"]["combined_cohorts"] == 1
    assert imp1["created"]["activity_definitions"] == 1

    from sqlalchemy import select
    hc01_dst = (await db.execute(select(ConstraintDefinition).where(ConstraintDefinition.institution_id == dst_id, ConstraintDefinition.code == "HC-01"))).scalar_one()
    assert hc01_dst.is_active is True
    assert hc01_dst.is_locked is True
    assert hc01_dst.type == "HARD"

    # Effective-config helper reads custom activity definition
    from app.services.configure_service import ConfigureService
    act_eff = await ConfigureService(db).get_effective_activity_definition("studio_crit")
    assert act_eff is not None and act_eff["consecutive_periods"] == 3

    # Second import is 100% idempotent
    imp2 = await import_institution_config_package(dst_id, payload=pkg, db=db, current_user=sa)
    assert all(v == 0 for v in imp2["created"].values())
    assert imp2["skipped"]["campuses"] == 1
    assert imp2["skipped"]["shifts"] == 1
    assert imp2["skipped"]["activity_definitions"] == 1

    # Cross-tenant denied
    with pytest.raises(HTTPException) as exc_xt:
        await get_section_effective_config(src_id, int(sec.id), db=db, current_user={"role": "INSTITUTION_ADMIN", "institution_id": dst_id})
    assert exc_xt.value.status_code == 403


@pytest.mark.asyncio
async def test_onboarding_draft_and_declarative_custom_activities(async_db_session):
    db = async_db_session
    inst = Institution(name="Draft Univ", short_name="DFT", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    iid = int(inst.id)
    db.info["institution_id"] = iid
    admin = {"role": "INSTITUTION_ADMIN", "institution_id": iid}

    empty_d = await get_onboarding_draft(iid, db=db, current_user=admin)
    assert empty_d["draft"] == {}

    saved_d = await save_onboarding_draft(iid, payload={"step": 4, "completed": [1, 2, 3]}, db=db, current_user=admin)
    assert saved_d["saved"] is True
    read_d = await get_onboarding_draft(iid, db=db, current_user=admin)
    assert read_d["draft"]["step"] == 4

    payload = {
        "format": "institution-v1", "step": "calendar",
        "fields": {
            "bootstrapJson": '{"rooms":[]}', "packageJson": "{}", "adminEmail": "",
            "metadata": {"country": "CA", "timezone": "America/Toronto", "month": 9},
            "year": 14, "shift": "EVENING",
        },
    }
    await save_onboarding_draft(iid, payload=payload, db=db, current_user=admin)
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(db.bind) as reader:
        reader.info["institution_id"] = iid
        assert (await get_onboarding_draft(iid, db=reader, current_user=admin))["draft"] == payload
        for operation, kwargs in ((get_onboarding_draft, {}), (save_onboarding_draft, {"payload": {}})):
            with pytest.raises(HTTPException) as denied:
                await operation(iid + 1, db=reader, current_user=admin, **kwargs)
            assert denied.value.status_code == 403

    acts = await save_custom_activity_definitions(
        iid,
        payload=[{"code": "clinic", "name": "Clinical Practice", "requires_faculty": True, "requires_room": True, "requires_equipment": True, "consecutive_periods": 4}],
        db=db,
        current_user=admin,
    )
    assert acts["count"] == 1
    assert acts["activities"][0]["code"] == "CLINIC"
    got_a = await get_custom_activity_definitions(iid, db=db, current_user=admin)
    assert got_a["activities"][0]["consecutive_periods"] == 4

    # Reject arbitrary executable code field (extra="forbid")
    with pytest.raises(HTTPException) as exc_exec:
        await save_custom_activity_definitions(
            iid,
            payload=[{"code": "BAD", "name": "Bad", "python_expr": "os.system('id')"}],
            db=db,
            current_user=admin,
        )
    assert exc_exec.value.status_code == 422

    # Reject duplicate codes
    with pytest.raises(HTTPException) as exc_dup:
        await save_custom_activity_definitions(
            iid,
            payload=[{"code": "ST", "name": "A"}, {"code": "st", "name": "B"}],
            db=db,
            current_user=admin,
        )
    assert exc_dup.value.status_code == 422


def test_persist_run_workbook_atomic_and_bounded(tmp_path, monkeypatch):
    """Concurrent writes use atomic replace and enforce both max-files and max-bytes bounds."""
    from concurrent.futures import ThreadPoolExecutor
    from app.services.solve_service import _persist_run_workbook

    monkeypatch.setenv("TIMETABLE_EXPORT_DIR", str(tmp_path))
    monkeypatch.setenv("TIMETABLE_EXPORT_MAX_FILES_PER_TENANT", "4")
    monkeypatch.setenv("TIMETABLE_EXPORT_MAX_BYTES_PER_TENANT", "250")
    payload = b"PK\x03\x04" + b"X" * 96  # 100 bytes each -> max 2 fit inside 250 bytes

    with ThreadPoolExecutor(max_workers=6) as ex:
        paths = list(ex.map(lambda i: _persist_run_workbook(77, f"run-{i}", payload), range(8)))

    tenant_dir = tmp_path / "institution_77"
    assert tenant_dir.exists()
    leftovers = list(tenant_dir.glob(".tmp_*"))
    assert leftovers == []
    kept = list(tenant_dir.glob("timetable_*.xlsx"))
    assert len(kept) <= 2
    total_bytes = sum(p.stat().st_size for p in kept)
    assert total_bytes <= 250
    for p in kept:
        assert p.read_bytes() == payload
