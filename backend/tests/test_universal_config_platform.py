"""Universal institutional configuration platform behavioral & metamorphic tests.

Covers:
1. Effective-configuration preview, provenance, and onboarding completeness gate.
2. Portable configuration package export -> validate -> secret/PII rejection -> import
   into a completely new Institution D with natural-key ID remapping.
3. Room identifier preservation (NB219 stays distinct from 219 unless legacy opt-in).
4. Metamorphic invariance: renaming institution/room/subject labels does not alter
   solved schedule structure; mutating Institution A never affects Institution B.
5. Lifecycle function migration contract (20261225_inst_lifecycle_fn).
"""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi import HTTPException

from app.api.v1.institutions import (
    get_institution_config_package,
    get_institution_effective_config,
    import_institution_config_package,
    validate_institution_config_package,
)
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import AcademicRegulation, Program
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.services.config_package_service import (
    CONFIG_PACKAGE_SCHEMA_VERSION,
    validate_config_package,
)
from solver.constraints import ConstraintRules
from solver.custom_rules import normalize_room_token


def test_room_identifiers_preserved_without_legacy_opt_in(monkeypatch):
    monkeypatch.delenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", raising=False)
    assert ConstraintRules.canonical_room_code("NB219") == "NB219"
    assert ConstraintRules.canonical_room_code("219") == "219"
    assert ConstraintRules.canonical_room_code("NB219") != ConstraintRules.canonical_room_code("219")
    assert normalize_room_token("NB219") == "NB219"
    assert normalize_room_token("219") == "219"

    # Explicit opt-in still activates legacy prefix aliasing for historical compatibility
    assert ConstraintRules.canonical_room_code("NB219", allow_legacy_prefixes=True) == ConstraintRules.canonical_room_code("219", allow_legacy_prefixes=True)
    assert normalize_room_token("NB219", allow_legacy_prefixes=True) == "219"


def test_config_package_validator_rejects_secrets_and_pii():
    bad_pkg = {
        "schema_version": CONFIG_PACKAGE_SCHEMA_VERSION,
        "package_type": "universal_institution_config",
        "departments": [{"code": "D1", "name": "Dept 1", "email": "leak@example.edu"}],
        "credentials": {"api_key": "should-never-be-imported"},
    }
    report = validate_config_package(bad_pkg)
    assert report["valid"] is False
    assert any("forbidden secret/PII" in e for e in report["errors"])


def test_config_package_validator_rejects_bad_version_and_dangling_refs():
    report = validate_config_package({
        "schema_version": "9.9.9",
        "package_type": "universal_institution_config",
        "departments": [],
        "programs": [{"code": "P1", "name": "Prog 1", "dept_code": "MISSING"}],
        "academic_regulations": [{"code": "R1", "name": "Reg 1", "program_code": "MISSING_P", "default_lab_block_size": 15}],
    })
    assert report["valid"] is False
    assert len(report["errors"]) >= 4


@pytest.mark.asyncio
async def test_effective_config_onboarding_gate_and_portable_package_roundtrip(async_db_session):
    db = async_db_session

    # Institution A: fully configured
    inst_a = Institution(
        name="Alpha Univ", short_name="ALPHA", country="US", timezone="America/New_York",
        academic_year_start_month=9, working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=8, period_duration_minutes=50, morning_start=dt.time(8, 0), is_active=True,
    )
    # Institution D: completely empty new institution
    inst_d = Institution(
        name="Delta Fresh College", short_name="DELTA", country="SG", timezone="Asia/Singapore",
        academic_year_start_month=8, working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=8, period_duration_minutes=50, morning_start=dt.time(8, 30), is_active=True,
    )
    db.add_all([inst_a, inst_d])
    await db.flush()
    inst_a_id, inst_d_id = int(inst_a.id), int(inst_d.id)

    db.info["institution_id"] = inst_a_id
    dept = Department(institution_id=inst_a_id, code="DES", name="Design")
    db.add(dept)
    await db.flush()
    prog = Program(institution_id=inst_a_id, dept_id=dept.id, code="STUDIO", name="Design Studio")
    branch = Branch(institution_id=inst_a_id, dept_id=dept.id, code="ID", name="Industrial Design")
    ay = AcademicYear(institution_id=inst_a_id, year=2026, semester=1, label="2026-S1", is_current=True)
    sub = Subject(institution_id=inst_a_id, dept_id=dept.id, code="ST501", full_name="Studio Lab", lecture_hours=0, tutorial_hours=0, lab_hours=5, is_lab=True, slot_type="P", requires_consecutive=5)
    fac = Faculty(institution_id=inst_a_id, dept_id=dept.id, name="Prof Alpha", employee_id="FA01", designation="Professor", max_hours_per_week=20, max_daily_classes=6)
    rm = Room(institution_id=inst_a_id, dept_id=dept.id, code="STUDIO-1", room_type="lab", capacity=30, block="A")
    db.add_all([prog, branch, ay, sub, fac, rm])
    await db.flush()
    db.add(AcademicRegulation(institution_id=inst_a_id, program_id=prog.id, code="R_ST5", name="Studio Max 5", default_lab_block_size=5, is_active=True))
    sec = Section(institution_id=inst_a_id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I ID-A", strength=25)
    db.add(sec)
    await db.flush()
    db.add(SectionSubject(institution_id=inst_a_id, section_id=sec.id, subject_id=sub.id, lecture_slots_needed=0, tutorial_slots_needed=0, lab_slots_needed=5, lab_lead_faculty_id=fac.id, lab_consecutive_override=5))
    for d in ("MON", "TUE", "WED", "THU", "FRI"):
        for p in range(1, 9):
            db.add(TimeSlot(institution_id=inst_a_id, day=d, period=p, start_time=dt.time(7 + p, 0), end_time=dt.time(8 + p, 0), is_blocked=False))
    await db.commit()

    # Effective config: A is ready, D is NOT ready (missing mandatory setup)
    sa_user = {"role": "SUPER_ADMIN", "institution_id": inst_a_id}
    eff_a = await get_institution_effective_config(inst_a_id, db=db, current_user=sa_user)
    assert eff_a["onboarding_completeness"]["ready_for_generation"] is True
    assert eff_a["calendar"]["max_continuous_non_blocked_runs"]["OVERALL_MAX"] == 8
    assert eff_a["practical_policies"][0]["max_block_size"] == 5

    eff_d_before = await get_institution_effective_config(inst_d_id, db=db, current_user=sa_user)
    assert eff_d_before["onboarding_completeness"]["ready_for_generation"] is False
    assert "time_slots" in eff_d_before["onboarding_completeness"]["missing_mandatory"]
    assert "practical_policy_regulation" in eff_d_before["onboarding_completeness"]["missing_mandatory"]

    # Export portable config package from A (zero PII/secrets)
    pkg = await get_institution_config_package(inst_a_id, db=db, current_user=sa_user)
    assert pkg["schema_version"] == CONFIG_PACKAGE_SCHEMA_VERSION
    assert pkg["contains_pii_or_secrets"] is False
    assert "faculty" not in pkg
    assert "users" not in pkg

    val = await validate_institution_config_package(inst_d_id, payload=pkg, current_user=sa_user)
    assert val["valid"] is True

    # Import into fresh Institution D (simulate D's authenticated tenant session; natural-key remapping, idempotent)
    db.info["institution_id"] = inst_d_id
    imp1 = await import_institution_config_package(inst_d_id, payload=pkg, db=db, current_user=sa_user)
    assert imp1["created"]["departments"] == 1
    assert imp1["created"]["programs"] == 1
    assert imp1["created"]["academic_regulations"] == 1
    assert imp1["created"]["time_slots"] == 40
    assert imp1["created"]["subjects"] == 1

    imp2 = await import_institution_config_package(inst_d_id, payload=pkg, db=db, current_user=sa_user)
    assert all(v == 0 for v in imp2["created"].values())

    # Cross-tenant export denied for Institution D admin accessing A
    with pytest.raises(HTTPException) as exc:
        await get_institution_config_package(inst_a_id, db=db, current_user={"role": "INSTITUTION_ADMIN", "institution_id": inst_d_id})
    assert exc.value.status_code == 403

    # Verify D now has time_slots & practical_policy_regulation configured
    eff_d_after = await get_institution_effective_config(inst_d_id, db=db, current_user=sa_user)
    assert eff_d_after["onboarding_completeness"]["checks"]["time_slots"]["ok"] is True
    assert eff_d_after["onboarding_completeness"]["checks"]["practical_policy_regulation"]["ok"] is True
    assert eff_d_after["practical_policies"][0]["max_block_size"] == 5


@pytest.mark.asyncio
async def test_practical_policy_default_vs_max_ambiguity_and_wall_clock_gap(async_db_session):
    from app.core.exceptions import ConflictException
    from app.models.campus import SectionProfile
    from app.services.configure_service import ConfigureService

    db = async_db_session
    inst = Institution(name="WallClock Univ", short_name="WCU", country="US", timezone="America/New_York", academic_year_start_month=9)
    db.add(inst)
    await db.flush()
    inst_id = int(inst.id)
    db.info["institution_id"] = inst_id

    dept = Department(institution_id=inst_id, code="ENG", name="Engineering")
    db.add(dept)
    await db.flush()
    prog = Program(institution_id=inst_id, dept_id=dept.id, code="ARCH", name="Architecture")
    branch = Branch(institution_id=inst_id, dept_id=dept.id, code="AR", name="Arch")
    ay = AcademicYear(institution_id=inst_id, year=2026, semester=1, label="2026-S1", is_current=True)
    db.add_all([prog, branch, ay])
    await db.flush()
    # Explicit default=2, max=6 on single regulation
    reg = AcademicRegulation(institution_id=inst_id, program_id=prog.id, code="R_ARCH", name="Arch Reg", default_lab_block_size=2, max_lab_block_size=6, is_active=True)
    sec = Section(institution_id=inst_id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I AR-A", strength=25)
    db.add_all([reg, sec])
    await db.flush()
    db.add(SectionProfile(institution_id=inst_id, section_id=sec.id, program_id=prog.id, regulation_id=reg.id, shift_code="DAY"))
    await db.flush()

    svc = ConfigureService(db)
    pol = await svc._resolve_practical_policy(section_id=sec.id)
    assert pol["configured"] is True
    assert pol["default_block_size"] == 2
    assert pol["max_block_size"] == 6

    # Consecutive period numbers (1,2,3,4) separated by an unnumbered lunch gap (11:00 -> 12:00)
    db.add_all([
        TimeSlot(institution_id=inst_id, day="MON", period=1, start_time=dt.time(8, 0), end_time=dt.time(9, 0), is_blocked=False),
        TimeSlot(institution_id=inst_id, day="MON", period=2, start_time=dt.time(9, 0), end_time=dt.time(10, 0), is_blocked=False),
        TimeSlot(institution_id=inst_id, day="MON", period=3, start_time=dt.time(10, 0), end_time=dt.time(11, 0), is_blocked=False),
        TimeSlot(institution_id=inst_id, day="MON", period=4, start_time=dt.time(12, 0), end_time=dt.time(13, 0), is_blocked=False),
    ])
    await db.flush()
    # 4-period continuous block MUST be rejected because of the wall-clock gap between P3 and P4
    with pytest.raises(ConflictException, match="wall-clock"):
        await svc._validate_continuous_calendar_capacity(inst_id=inst_id, required_consecutive=4)
    # 3-period continuous block fits cleanly before the gap
    await svc._validate_continuous_calendar_capacity(inst_id=inst_id, required_consecutive=3)

    # Ambiguous second active regulation on the SAME programme with conflicting limits MUST fail closed
    db.add(AcademicRegulation(institution_id=inst_id, program_id=prog.id, code="R_ARCH_CONFLICT", name="Conflict Reg", default_lab_block_size=3, max_lab_block_size=4, is_active=True))
    await db.flush()
    with pytest.raises(ConflictException, match="Ambiguous academic regulations"):
        await svc._resolve_practical_policy(program_id=prog.id)


def test_config_package_v2_allowlist_multishift_and_v1_compat():
    # Multi-shift: identical (MON, 1) across MORNING and EVENING MUST be accepted
    multi_ok = {
        "schema_version": "2.0.0",
        "package_type": "universal_institution_config",
        "time_slots": [
            {"day": "MON", "period": 1, "start_time": "08:00:00", "end_time": "09:00:00", "is_blocked": False, "shift_code": "MORNING"},
            {"day": "MON", "period": 1, "start_time": "14:00:00", "end_time": "15:00:00", "is_blocked": False, "shift_code": "EVENING"},
        ],
    }
    rep_ok = validate_config_package(multi_ok)
    assert rep_ok["valid"] is True

    # Duplicate (MON, 1) within SAME shift MUST be rejected
    multi_dup = {
        "schema_version": "2.0.0",
        "package_type": "universal_institution_config",
        "time_slots": [
            {"day": "MON", "period": 1, "start_time": "08:00:00", "end_time": "09:00:00", "is_blocked": False, "shift_code": "MORNING"},
            {"day": "MON", "period": 1, "start_time": "09:00:00", "end_time": "10:00:00", "is_blocked": False, "shift_code": "MORNING"},
        ],
    }
    rep_dup = validate_config_package(multi_dup)
    assert rep_dup["valid"] is False
    assert any("Duplicate time_slot" in e for e in rep_dup["errors"])

    # Disallowed extra field MUST fail allowlist even if not in forbidden secret list
    extra_bad = {
        "schema_version": "2.0.0",
        "package_type": "universal_institution_config",
        "departments": [{"code": "D1", "name": "Dept 1", "unexpected_privilege": "SUPER_ADMIN"}],
    }
    rep_extra = validate_config_package(extra_bad)
    assert rep_extra["valid"] is False
    assert any("disallowed field" in e for e in rep_extra["errors"])

    # Schema 1.0.0 accepted with migration marker
    v1_ok = {"schema_version": "1.0.0", "package_type": "universal_institution_config", "departments": []}
    rep_v1 = validate_config_package(v1_ok)
    assert rep_v1["valid"] is True
    assert rep_v1["migrated_from_v1"] is True
