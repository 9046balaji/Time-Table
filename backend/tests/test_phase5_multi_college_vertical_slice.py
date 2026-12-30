"""Phase 5 vertical slice verification: multi-tenant lifecycle, readiness, concurrent solves, provenance & dynamic export."""

from __future__ import annotations

import asyncio
from datetime import date, time
import io
import json
from types import SimpleNamespace
from typing import Any, Dict, List

import openpyxl
import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.constraint_definition import ConstraintDefinition
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.institution_config import (
    ElectiveBasket,
    ElectiveBasketSubject,
    InstitutionPeriodConfig,
    SectionBatch,
)
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.constraint_context_service import ConstraintContextService
from app.services.export_service import ExportService
from app.services.institution_service import InstitutionService
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService
from app.schemas.multi_campus import TimeGridPresetRequest
from app.services.solver_calendar_inputs import (
    build_dynamic_timegrid_inputs,
    load_tenant_solver_calendar,
    load_tenant_solver_calendar_inputs,
)
from app.services.wizard_generation_provenance import build_period_config_snapshot
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.tasks.solver_tasks import _calendar_candidate_errors, _ga_available_coordinates
from main import app


async def _seed_vfstr_base(session: AsyncSession) -> int:
    inst1 = await session.get(Institution, 1)
    if inst1 is None:
        inst1 = Institution(
            id=1,
            name="VFSTR University ACSE",
            short_name="VFSTR",
            working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
            daily_periods=8,
            is_active=True,
        )
        session.add(inst1)
        await session.flush()

    session.info["institution_id"] = 1
    tg = MultiCampusTimeGridService(session, institution_id=1)
    await tg.generate_timegrid_from_preset(
        TimeGridPresetRequest(
            preset_key="INDIAN_AICTE_6X8",
            shift_code="REGULAR",
            sync_legacy_time_slots=True,
        )
    )
    return 1


async def _provision_college_b_via_api(client: AsyncClient) -> Dict[str, Any]:
    create_resp = await client.post(
        "/api/v1/institutions",
        json={
            "name": "Bharat Engineering College",
            "short_name": "BHARAT-ENG",
            "domain": "bharat.edu",
            "country": "India",
            "timezone": "Asia/Kolkata",
            "preset_key": "CUSTOM",
            "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
            "daily_periods": 7,
            "period_duration_minutes": 50,
            "morning_start": "09:00",
            "breaks": [
                {
                    "label": "LUNCH",
                    "interval_type": "MEAL_INTERVAL",
                    "after_period": 4,
                    "duration_minutes": 45,
                }
            ],
            "seed_default_constraints": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created_data = create_resp.json()
    b_id = int(created_data["institution"]["id"])

    bootstrap_payload = {
            "department_code": "CSE",
            "department_name": "Computer Science",
            "branch_code": "CSE",
            "branch_name": "B.Tech CSE",
            "academic_year": 2026,
            "semester": 1,
            "academic_label": "2026-27 Odd",
            "campus_code": "BHARAT-MAIN",
            "campus_name": "Bharat Main Campus",
            "building_code": "BLK-A",
            "building_name": "Block A",
            "rooms": [
                {"code": "B101", "room_type": "classroom", "capacity": 70, "block": "BLK-A", "gpu_capable": False, "is_ada_accessible": True, "equipment_tags": ["PROJECTOR"], "allowed_shift_codes": ["REGULAR"]},
                {"code": "B102", "room_type": "classroom", "capacity": 70, "block": "BLK-A", "gpu_capable": False, "is_ada_accessible": True, "equipment_tags": ["PROJECTOR"], "allowed_shift_codes": ["REGULAR"]},
                {"code": "B-LAB1", "room_type": "computer_lab", "capacity": 35, "block": "BLK-A", "gpu_capable": False, "is_ada_accessible": True, "equipment_tags": ["FPGA", "LAB"], "allowed_shift_codes": ["REGULAR"]},
            ],
            "faculty": [
                {"employee_id": "BF1", "name": "Prof. Aarav", "designation": "Assistant Professor", "max_hours_per_week": 20, "max_daily_classes": 5},
                {"employee_id": "BF2", "name": "Prof. Diya", "designation": "Assistant Professor", "max_hours_per_week": 20, "max_daily_classes": 5},
                {"employee_id": "BF3", "name": "Prof. Kabir", "designation": "Assistant Professor", "max_hours_per_week": 20, "max_daily_classes": 5},
                {"employee_id": "BF4", "name": "Prof. Meera", "designation": "Assistant Professor", "max_hours_per_week": 20, "max_daily_classes": 5},
            ],
            "subjects": [
                {"code": "CS201", "full_name": "Algorithms", "lecture_hours": 3, "tutorial_hours": 0, "lab_hours": 0, "is_lab": False, "gpu_required": False, "slot_type": "L", "delivery_modality": "THEORY", "lab_batch_required": False},
                {"code": "CS202", "full_name": "Operating Systems", "lecture_hours": 3, "tutorial_hours": 0, "lab_hours": 0, "is_lab": False, "gpu_required": False, "slot_type": "L", "delivery_modality": "THEORY", "lab_batch_required": False},
                {"code": "CS301L", "full_name": "FPGA Architecture Lab", "lecture_hours": 0, "tutorial_hours": 0, "lab_hours": 2, "is_lab": True, "gpu_required": False, "slot_type": "P", "delivery_modality": "LABORATORY", "required_equipment_tags": ["FPGA"], "lab_batch_required": True},
                {"code": "PE301", "full_name": "Cloud Economics", "lecture_hours": 2, "tutorial_hours": 0, "lab_hours": 0, "is_lab": False, "gpu_required": False, "slot_type": "L", "delivery_modality": "THEORY", "lab_batch_required": False},
                {"code": "PE302", "full_name": "Edge Robotics", "lecture_hours": 2, "tutorial_hours": 0, "lab_hours": 0, "is_lab": False, "gpu_required": False, "slot_type": "L", "delivery_modality": "THEORY", "lab_batch_required": False},
            ],
            "sections": [
                {
                    "year_level": 3,
                    "label": "A",
                    "name": "B-CSE-A",
                    "strength": 60,
                    "shift_code": "REGULAR",
                    "batches": [
                        {"batch_name": "B1", "student_count": 30},
                        {"batch_name": "B2", "student_count": 30},
                    ],
                },
                {
                    "year_level": 3,
                    "label": "B",
                    "name": "B-CSE-B",
                    "strength": 60,
                    "shift_code": "REGULAR",
                    "batches": [
                        {"batch_name": "B1", "student_count": 30},
                        {"batch_name": "B2", "student_count": 30},
                    ],
                },
            ],
            "elective_baskets": [
                {
                    "code": "CBCS-PE1",
                    "name": "Professional Elective I",
                    "year_level": 3,
                    "slots_per_week": 2,
                    "subject_codes": ["PE301", "PE302"],
                }
            ],
            "assignments": [
                {"section_name": "B-CSE-A", "subject_code": "CS201", "lecture_slots": 3, "tutorial_slots": 0, "lab_slots": 0, "lecture_faculty_emp_id": "BF1"},
                {"section_name": "B-CSE-A", "subject_code": "CS301L", "lecture_slots": 0, "tutorial_slots": 0, "lab_slots": 2, "lab_faculty_emp_id": "BF3"},
                {"section_name": "B-CSE-A", "subject_code": "PE301", "lecture_slots": 2, "tutorial_slots": 0, "lab_slots": 0, "lecture_faculty_emp_id": "BF4"},
                {"section_name": "B-CSE-B", "subject_code": "CS202", "lecture_slots": 3, "tutorial_slots": 0, "lab_slots": 0, "lecture_faculty_emp_id": "BF2"},
                {"section_name": "B-CSE-B", "subject_code": "PE302", "lecture_slots": 2, "tutorial_slots": 0, "lab_slots": 0, "lecture_faculty_emp_id": "BF1"},
            ],
        }
    preview_resp = await client.post(
        f"/api/v1/institutions/{b_id}/bootstrap/preview",
        json=bootstrap_payload,
    )
    assert preview_resp.status_code == 200, preview_resp.text
    preview_token = preview_resp.json()["preview_token"]
    bootstrap_resp = await client.post(
        f"/api/v1/institutions/{b_id}/bootstrap",
        json={"payload": bootstrap_payload, "preview_token": preview_token},
    )
    assert bootstrap_resp.status_code == 200, bootstrap_resp.text
    return {
        "b_id": b_id,
        "created": created_data,
        "bootstrap": bootstrap_resp.json(),
        "bootstrap_payload": bootstrap_payload,
    }


@pytest.mark.asyncio
async def test_super_admin_rbac_provisioning_and_cross_tenant_isolation(async_db_session: AsyncSession):
    await _seed_vfstr_base(async_db_session)

    async def override_db():
        yield async_db_session

    current_actor: Dict[str, Any] = {"sub": "admin1@vfstr.edu", "role": "ADMIN", "institution_id": 1}

    async def override_user():
        return current_actor

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Non-SUPER_ADMIN cannot create new institutions
            denied_create = await client.post(
                "/api/v1/institutions",
                json={"name": "Unauthorized Univ", "short_name": "UNAUTH"},
            )
            assert denied_create.status_code == 403

            # Promote actor to SUPER_ADMIN -> creates College B
            current_actor = {"sub": "super@platform.io", "role": "SUPER_ADMIN", "institution_id": 1}
            create_res = await client.post(
                "/api/v1/institutions",
                json={
                    "name": "Apex Institute of Tech",
                    "short_name": "APEX",
                    "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                    "daily_periods": 7,
                    "morning_start": "09:00",
                },
            )
            assert create_res.status_code == 201, create_res.text
            apex_id = int(create_res.json()["institution"]["id"])
            assert apex_id > 1
            assert create_res.json()["timegrid"]["teaching_slots_created"] == 35
            assert create_res.json()["constraints_seeded"] == 6

            all_list = await client.get("/api/v1/institutions")
            assert all_list.status_code == 200
            assert {item["id"] for item in all_list.json()} >= {1, apex_id}

            # College B admin sees strictly College B and is blocked (403) from College A
            current_actor = {"sub": "admin@apex.edu", "role": "INSTITUTION_ADMIN", "institution_id": apex_id}
            b_list = await client.get("/api/v1/institutions")
            assert b_list.status_code == 200
            assert [item["id"] for item in b_list.json()] == [apex_id]

            for forbidden_path in (
                "/api/v1/institutions/1",
                "/api/v1/institutions/1/readiness",
                "/api/v1/institutions/1/versions/1/certificate",
            ):
                resp = await client.get(forbidden_path)
                assert resp.status_code == 403, f"Expected 403 on {forbidden_path}, got {resp.status_code}"

            cross_boot = await client.post(
                "/api/v1/institutions/1/bootstrap/preview",
                json={
                    "department_code": "ACSE",
                    "department_name": "Advanced CSE",
                    "branch_code": "AIML",
                    "branch_name": "B.Tech AIML",
                    "academic_year": 2026,
                    "semester": 1,
                    "academic_label": "2026-27",
                    "campus_code": "MAIN",
                    "campus_name": "Main Campus",
                    "building_code": "NB",
                    "building_name": "North Block",
                },
            )
            assert cross_boot.status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_readiness_score_progression_and_preflight_unsat_blocker(async_db_session: AsyncSession):
    await _seed_vfstr_base(async_db_session)

    async def override_db():
        yield async_db_session

    async def super_user():
        return {"sub": "super@platform.io", "role": "SUPER_ADMIN", "institution_id": 1}

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = super_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            create_res = await client.post(
                "/api/v1/institutions",
                json={
                    "name": "Delta Engineering",
                    "short_name": "DELTA",
                    "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                    "daily_periods": 7,
                },
            )
            assert create_res.status_code == 201
            b_id = int(create_res.json()["institution"]["id"])

            initial_r = await client.get(f"/api/v1/institutions/{b_id}/readiness")
            assert initial_r.status_code == 200
            r_json = initial_r.json()
            assert r_json["gate_status"] == "NEEDS_CONFIGURATION"
            assert r_json["readiness_score"] == 20
            assert r_json["usable_weekly_slots"] == 35

            # Bootstrap valid College B dataset
            prov = await _provision_college_b_via_api(client)
            ready_r = await client.get(f"/api/v1/institutions/{prov['b_id']}/readiness")
            assert ready_r.status_code == 200
            ready_json = ready_r.json()
            assert ready_json["readiness_score"] == 100
            assert ready_json["gate_status"] == "READY"
            assert ready_json["preflight_diagnostics"]["feasible"] is True
            assert ready_json["graph_audit"]["is_feasible"] is True
            assert ready_json["blockers"] == []

            # Readiness validates the solver's tenant-scoped constraint rows
            # without consulting a process-wide worker cache.
            await async_db_session.execute(insert(ConstraintDefinition).values(
                institution_id=1,
                code="SYNTH-FOREIGN-BAD",
                name="Foreign unsupported constraint",
                type="HARD",
                category="CUSTOM",
                weight=100,
                default_weight=100,
                is_active=True,
                is_locked=False,
                is_custom=True,
                parameters=json.dumps({"kind": "not_implemented"}),
            ))
            await async_db_session.commit()
            foreign_invalid_r = await client.get(f"/api/v1/institutions/{prov['b_id']}/readiness")
            assert foreign_invalid_r.status_code == 200
            assert foreign_invalid_r.json()["gate_status"] == "READY"

            await async_db_session.execute(insert(ConstraintDefinition).values(
                institution_id=prov["b_id"],
                code="SYNTH-OWN-BAD",
                name="Unsupported active constraint",
                type="HARD",
                category="CUSTOM",
                weight=100,
                default_weight=100,
                is_active=True,
                is_locked=False,
                is_custom=True,
                parameters=json.dumps({"kind": "not_implemented"}),
            ))
            await async_db_session.commit()
            invalid_constraint_r = await client.get(f"/api/v1/institutions/{prov['b_id']}/readiness")
            assert invalid_constraint_r.status_code == 200
            invalid_constraint_json = invalid_constraint_r.json()
            assert invalid_constraint_json["gate_status"] != "READY"
            assert any("SYNTH-OWN-BAD" in message for message in invalid_constraint_json["blockers"])
            assert "CONSTRAINT_COMPILER_ERROR" in {
                issue["code"] for issue in invalid_constraint_json["master_data_issues"]
            }
            selected_year = (await async_db_session.execute(select(AcademicYear).where(
                AcademicYear.institution_id == prov["b_id"],
            ))).scalar_one()
            scoped_invalid_r = await client.get(
                f"/api/v1/institutions/{prov['b_id']}/readiness",
                params={"academic_year_id": int(selected_year.id), "shift_code": "REGULAR"},
            )
            assert scoped_invalid_r.status_code == 200
            assert scoped_invalid_r.json()["gate_status"] != "READY"
            assert any("SYNTH-OWN-BAD" in message for message in scoped_invalid_r.json()["blockers"])

            await async_db_session.execute(update(ConstraintDefinition).where(
                ConstraintDefinition.institution_id == prov["b_id"],
                ConstraintDefinition.code == "SYNTH-OWN-BAD",
            ).values(is_active=False))
            await async_db_session.commit()

            # Add impossible hardware requirement ("QUANTUM_RIG") -> readiness must flip BLOCKED_UNSAT
            impossible_payload = {
                **prov["bootstrap_payload"],
                "subjects": [
                    *prov["bootstrap_payload"]["subjects"],
                    {
                        "code": "Q401",
                        "full_name": "Quantum Fabrication Lab",
                        "lecture_hours": 0,
                        "tutorial_hours": 0,
                        "lab_hours": 2,
                        "is_lab": True,
                        "gpu_required": False,
                        "slot_type": "P",
                        "delivery_modality": "LABORATORY",
                        "required_equipment_tags": ["QUANTUM_RIG"],
                        "lab_batch_required": False,
                    },
                ],
                "assignments": [
                    *prov["bootstrap_payload"]["assignments"],
                    {"section_name": "B-CSE-A", "subject_code": "Q401", "lecture_slots": 0, "tutorial_slots": 0, "lab_slots": 2, "lab_faculty_emp_id": "BF1"},
                ],
            }
            impossible_preview = await client.post(
                f"/api/v1/institutions/{prov['b_id']}/bootstrap/preview",
                json=impossible_payload,
            )
            assert impossible_preview.status_code == 200, impossible_preview.text
            impossible_boot = await client.post(
                f"/api/v1/institutions/{prov['b_id']}/bootstrap",
                json={
                    "payload": impossible_payload,
                    "preview_token": impossible_preview.json()["preview_token"],
                },
            )
            assert impossible_boot.status_code == 200
            blocked_r = await client.get(f"/api/v1/institutions/{prov['b_id']}/readiness")
            assert blocked_r.status_code == 200
            blocked_json = blocked_r.json()
            assert blocked_json["gate_status"] == "BLOCKED_UNSAT"
            assert blocked_json["preflight_diagnostics"]["feasible"] is False
            assert any("Q401" in msg for msg in blocked_json["blockers"])
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_concurrent_multi_college_solves_certificate_and_zero_leak_dynamic_export(async_db_session: AsyncSession):
    await _seed_vfstr_base(async_db_session)

    async def override_db():
        yield async_db_session

    current_actor: Dict[str, Any] = {"sub": "super@platform.io", "role": "SUPER_ADMIN", "institution_id": 1}

    async def override_user():
        return current_actor

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            prov = await _provision_college_b_via_api(client)
            b_id = prov["b_id"]

            # Seed simple VFSTR College A (Institution 1) workload alongside College B
            dept1 = Department(institution_id=1, code="ACSE", name="Advanced CSE")
            ay1 = AcademicYear(institution_id=1, year=2026, semester=1, label="2026-27", is_current=True)
            async_db_session.info["institution_id"] = 1
            async_db_session.add_all([dept1, ay1])
            await async_db_session.flush()
            br1 = Branch(institution_id=1, dept_id=int(dept1.id), code="AIML", name="B.Tech AIML")
            rm1 = Room(institution_id=1, dept_id=int(dept1.id), code="NB601", room_type="classroom", capacity=70, block="NB")
            fac1 = Faculty(institution_id=1, dept_id=int(dept1.id), employee_id="VF1", name="Dr. Rao", max_hours_per_week=16, max_daily_classes=4)
            sub1 = Subject(institution_id=1, dept_id=int(dept1.id), code="22CS201", full_name="Data Structures", lecture_hours=3, slot_type="L")
            async_db_session.add_all([br1, rm1, fac1, sub1])
            await async_db_session.flush()
            sec1 = Section(institution_id=1, branch_id=int(br1.id), academic_year_id=int(ay1.id), year_level=2, label="A", name="II AIML-A", strength=60)
            async_db_session.add(sec1)
            await async_db_session.flush()
            async_db_session.add(
                SectionSubject(institution_id=1, section_id=int(sec1.id), subject_id=int(sub1.id), lecture_slots_needed=3, lecture_faculty_id=int(fac1.id))
            )
            await async_db_session.commit()

            # Load College A & College B calendars + contexts strictly per tenant
            a_slots = await load_tenant_solver_calendar(async_db_session, 1, allow_dynamic=False)
            assert len(a_slots) == 48

            async_db_session.info["institution_id"] = b_id
            b_ay = (await async_db_session.execute(select(AcademicYear).where(
                AcademicYear.institution_id == b_id,
            ))).scalar_one()
            b_calendar = await load_tenant_solver_calendar_inputs(
                async_db_session,
                b_id,
                shift_id="REGULAR",
                academic_year_id=int(b_ay.id),
                allow_dynamic=True,
            )
            b_slots = b_calendar.teaching_slots
            assert len(b_slots) == 35
            assert all(s["day"] in {"MON", "TUE", "WED", "THU", "FRI"} and 1 <= int(s["period"]) <= 7 for s in b_slots)
            assert len(_ga_available_coordinates(b_slots)) == 35
            assert _calendar_candidate_errors([{"day": "SAT", "period": 1}], b_slots, allow_dynamic=True)

            # Hydrate ConstraintContextService strictly for Institution B
            tok_b = set_current_institution_id(b_id)
            try:
                await ConstraintContextService.refresh_if_needed(async_db_session, force=True)
                b_baskets = ConstraintContextService.get_elective_baskets()
                b_room_profiles = ConstraintContextService.get_room_profiles()
                b_sec_profiles = ConstraintContextService.get_section_profiles()
                b_sub_profiles = ConstraintContextService.get_subject_profiles()
                b_batches = ConstraintContextService.get_section_batches()
            finally:
                reset_current_institution_id(tok_b)

            # Prepare DB-backed solver inputs for both tenants
            b_secs = (await async_db_session.execute(select(Section).where(Section.institution_id == b_id))).scalars().all()
            b_rms = (await async_db_session.execute(select(Room).where(Room.institution_id == b_id))).scalars().all()
            b_subs = {int(s.id): s for s in (await async_db_session.execute(select(Subject).where(Subject.institution_id == b_id))).scalars().all()}
            b_facs = {int(f.id): f for f in (await async_db_session.execute(select(Faculty).where(Faculty.institution_id == b_id))).scalars().all()}
            b_ss_rows = (await async_db_session.execute(select(SectionSubject).where(SectionSubject.institution_id == b_id))).scalars().all()
            expected_basket_subject_ids = {
                int(subject.id) for subject in b_subs.values()
                if subject.code in {"PE301", "PE302"}
            }
            assert len(b_baskets) == 1
            assert set(b_baskets[0]["subject_ids"]) == expected_basket_subject_ids
            assert int(b_baskets[0]["academic_year_id"]) == int(b_secs[0].academic_year_id)

            b_sec_inputs = [{
                "id": int(s.id),
                "name": str(s.name),
                "student_count": int(s.strength),
                "year_level": int(s.year_level),
                "academic_year_id": int(s.academic_year_id) if s.academic_year_id is not None else None,
            } for s in b_secs]
            b_room_inputs = [{"id": int(r.id), "code": str(r.code), "capacity": int(r.capacity), "room_type": str(r.room_type), "block": str(r.block)} for r in b_rms]
            b_ss_inputs: List[Dict[str, Any]] = []
            for ss in b_ss_rows:
                subj = b_subs[int(ss.subject_id)]
                if ss.lecture_slots_needed > 0:
                    fac_n = str(b_facs[int(ss.lecture_faculty_id)].name) if ss.lecture_faculty_id else ""
                    b_ss_inputs.append({
                        "section_id": int(ss.section_id),
                        "subject_id": int(ss.subject_id),
                        "subject_code": str(subj.code),
                        "name": str(subj.full_name),
                        "subject_type": "L",
                        "total_slots_needed": int(ss.lecture_slots_needed),
                        "faculty_name": fac_n,
                    })
                if ss.lab_slots_needed > 0:
                    fac_n = str(b_facs[int(ss.lab_lead_faculty_id)].name) if ss.lab_lead_faculty_id else ""
                    b_ss_inputs.append({
                        "section_id": int(ss.section_id),
                        "subject_id": int(ss.subject_id),
                        "subject_code": str(subj.code),
                        "name": str(subj.full_name),
                        "subject_type": "P",
                        "total_slots_needed": int(ss.lab_slots_needed),
                        "continuous_slots": 2,
                        "faculty_name": fac_n,
                    })

            a_solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=False))
            b_solver = CPSATSolver(SolverConfig(timeout_seconds=15, use_hierarchical=False, allow_dynamic_calendar=True))

            # Execute BOTH tenant solves concurrently!
            res_a, res_b = await asyncio.gather(
                asyncio.to_thread(
                    a_solver.solve,
                    sections=[{"id": int(sec1.id), "name": "II AIML-A", "student_count": 60, "year_level": 2}],
                    section_subjects=[{
                        "section_id": int(sec1.id),
                        "subject_id": int(sub1.id),
                        "subject_code": "22CS201",
                        "name": "Data Structures",
                        "subject_type": "L",
                        "total_slots_needed": 3,
                        "faculty_name": "Dr. Rao",
                    }],
                    rooms=[{"id": int(rm1.id), "code": "NB601", "capacity": 70, "room_type": "classroom", "block": "NB"}],
                    time_slots=a_slots,
                ),
                asyncio.to_thread(
                    b_solver.solve,
                    sections=b_sec_inputs,
                    section_subjects=b_ss_inputs,
                    rooms=b_room_inputs,
                    time_slots=b_slots,
                    elective_baskets=b_baskets,
                    room_profiles=b_room_profiles,
                    section_profiles=b_sec_profiles,
                    subject_profiles=b_sub_profiles,
                    section_batches=b_batches,
                ),
            )

            assert res_a["status"] in {"OPTIMAL", "FEASIBLE"}
            assert res_b["status"] in {"OPTIMAL", "FEASIBLE"}

            # Verify zero SAT/P8 in College B, CBCS elective sync, FPGA room routing & zero clashes
            b_entries = res_b["entries"]
            assert len(b_entries) == 12  # 3 + 2 + 2 + 3 + 2 = 12 periods
            assert all(e["day"] in {"MON", "TUE", "WED", "THU", "FRI"} for e in b_entries)
            assert all(1 <= int(e["period"]) <= 7 for e in b_entries)

            pe301_coords = {(e["day"], int(e["period"])) for e in b_entries if e["subject_code"] == "PE301"}
            pe302_coords = {(e["day"], int(e["period"])) for e in b_entries if e["subject_code"] == "PE302"}
            assert len(pe301_coords) == 2 and pe301_coords == pe302_coords

            cs301l_entries = [e for e in b_entries if e["subject_code"] == "CS301L"]
            assert cs301l_entries and all(e["room_code"] == "B-LAB1" for e in cs301l_entries)
            # Ensure CS301L lab never spans across P4 -> P5 lunch break
            for e in cs301l_entries:
                span = int(e.get("span_periods") or 1)
                if span > 1:
                    assert int(e["period"]) != 4

            checker_a = ConflictChecker()
            rep_a = checker_a.detect(res_a["entries"])
            assert rep_a.is_valid and rep_a.total_hard_violations == 0

            checker_b = ConflictChecker(
                operating_days=["MON", "TUE", "WED", "THU", "FRI"],
                max_period=7,
                time_slots=b_slots,
                allow_dynamic_calendar=True,
            )
            rep_b = checker_b.detect(
                b_entries,
                context={"subject_profiles": b_sub_profiles, "section_batches": b_batches},
            )
            assert rep_b.is_valid and rep_b.total_hard_violations == 0

            # Persist College B solved timetable to DB
            async_db_session.info["institution_id"] = b_id
            b_ver = TimetableVersion(
                institution_id=b_id,
                academic_year_id=int(b_ay.id),
                version_label="B-V1",
                is_current=True,
                source="SOLVER",
                period_config_snapshot=build_period_config_snapshot(
                    institution_id=b_id,
                    academic_year_id=int(b_ay.id),
                    shift_code="REGULAR",
                    calendar_status="READY",
                    teaching_slots=b_calendar.teaching_slots,
                    blocked_intervals=b_calendar.blocked_intervals,
                ),
            )
            async_db_session.add(b_ver)
            await async_db_session.flush()
            b_ver_id = int(b_ver.id)

            b_year_time_slots = [
                TimeSlot(
                    institution_id=b_id,
                    academic_year_id=int(b_ay.id),
                    shift_code="REGULAR",
                    day=str(slot["day"]),
                    period=int(slot["period"]),
                    slot_label=str(slot.get("slot_name") or slot.get("slot_label") or f"P{slot['period']}"),
                    start_time=time.fromisoformat(str(slot["start_time"])),
                    end_time=time.fromisoformat(str(slot["end_time"])),
                    is_blocked=False,
                )
                for slot in b_calendar.teaching_slots
            ]
            async_db_session.add_all(b_year_time_slots)
            await async_db_session.flush()
            ts_by_dp = {(str(t.day), int(t.period)): int(t.id) for t in b_year_time_slots}
            sec_id_by_name = {str(s.name): int(s.id) for s in b_secs}
            sub_id_by_code = {str(s.code): int(s.id) for s in b_subs.values()}
            rm_id_by_code = {str(r.code): int(r.id) for r in b_rms}
            fac_id_by_name = {str(f.name): int(f.id) for f in b_facs.values()}

            for e in b_entries:
                span = int(e.get("span_periods") or 1)
                tid = ts_by_dp[(str(e["day"]), int(e["period"]))]
                fname = str(e.get("faculty") or e.get("faculty_name") or "").strip()
                fids = [fac_id_by_name[fname]] if fname in fac_id_by_name else []
                async_db_session.add(
                    TimetableEntry(
                        institution_id=b_id,
                        timetable_version_id=b_ver_id,
                        section_id=sec_id_by_name[str(e["section"])],
                        subject_id=sub_id_by_code[str(e["subject_code"])],
                        room_id=rm_id_by_code[str(e["room_code"])],
                        time_slot_id=tid,
                        faculty_ids=fids,
                        entry_type=str(e.get("subject_type") or "L"),
                        span_periods=span,
                    )
                )
            await async_db_session.commit()

            # Verify SHA-256 provenance certificate via API for College B
            cert_resp = await client.get(f"/api/v1/institutions/{b_id}/versions/{b_ver_id}/certificate")
            assert cert_resp.status_code == 200, cert_resp.text
            cert = cert_resp.json()
            assert cert["institution_id"] == b_id
            assert cert["is_verified_conflict_free"] is True
            assert cert["hard_violations"] == 0
            assert cert["operating_days"] == ["MON", "TUE", "WED", "THU", "FRI"]
            assert cert["max_period"] == 7
            assert len(cert["certificate_sha256"]) == 64

            # Cross-tenant certificate access blocked cleanly (College A admin cannot read College B cert)
            current_actor = {"sub": "admin@vfstr.edu", "role": "ADMIN", "institution_id": 1}
            denied_cert = await client.get(f"/api/v1/institutions/{b_id}/versions/{b_ver_id}/certificate")
            assert denied_cert.status_code == 403

            # Verify dynamic multi-tenant Excel export for College B (MON-FRI, P1-P7 + LUNCH, zero SAT/P8/VFSTR leakage)
            tok_b_exp = set_current_institution_id(b_id)
            async_db_session.info["institution_id"] = b_id
            try:
                snapshot_periods = {
                    int(slot["period"])
                    for slot in b_ver.period_config_snapshot["teaching_slots"]
                }
                assert snapshot_periods == set(range(1, 8))
                export_layout = await ExportService._load_tenant_calendar_layout(async_db_session, version_id=b_ver_id)
                assert export_layout["time_slots"]
                assert {int(slot["period"]) for slot in export_layout["time_slots"] if slot["period"] is not None and int(slot["period"]) > 0} == set(range(1, 8))
                xlsx_bytes = await ExportService.generate_excel_export(async_db_session, version_id=b_ver_id)
                wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
                assert "Master Department View" in wb.sheetnames
                assert "B-CSE-A" in wb.sheetnames
                assert "2nd Year AIML Master" not in wb.sheetnames  # Zero VFSTR cohort tabs leaked!

                ws_sec = wb["B-CSE-A"]
                rendered_periods = [ws_sec.cell(row=5, column=c).value for c in range(1, ws_sec.max_column + 1)]
                # Keep the configured teaching periods and lunch exact while allowing
                # the exporter to label additional calendar-gap columns as BREAK.
                allowed_period_headers = {"Period", "LUNCH", "BREAK", *(str(period) for period in range(1, 8))}
                assert rendered_periods[0] == "Period"
                assert all(rendered_periods.count(str(period)) == 1 for period in range(1, 8))
                assert rendered_periods.count("LUNCH") == 1
                assert set(rendered_periods) <= allowed_period_headers
                rendered_days = [ws_sec.cell(row=r, column=1).value for r in range(7, 12)]
                assert rendered_days == ["MON", "TUE", "WED", "THU", "FRI"]
                assert ws_sec.cell(row=12, column=1).value != "SAT"

                # Missing-version exports fail closed instead of returning data from another tenant.
                with pytest.raises(HTTPException) as missing_export:
                    await ExportService.generate_single_section_excel(
                        async_db_session,
                        section_id="B-CSE-A",
                        version_id=999999,
                    )
                assert missing_export.value.status_code == 404
            finally:
                reset_current_institution_id(tok_b_exp)
    finally:
        app.dependency_overrides.clear()
