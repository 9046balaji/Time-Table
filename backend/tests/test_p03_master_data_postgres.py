"""Authenticated, tenant-scoped P03 preflight acceptance on disposable PostgreSQL."""
import asyncio
import csv
import io
import json
import os
from pathlib import Path
import sys
import uuid
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.auth import create_access_token
from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from main import app

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


async def test_p03_authenticated_postgres_preview_is_tenant_scoped_and_read_only(monkeypatch, tmp_path):
    url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert url, "Use the automatic router to provision the disposable master PostgreSQL server"
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), "Only disposable master PostgreSQL is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(url)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER", async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    prefix = f"p03-{uuid.uuid4().hex[:10]}"
    ids: dict[int, dict[str, Any]] = {}
    try:
        async with admin.begin() as conn:
            # The disposable clone can contain stale sequences from historical fixtures.
            for table in ("institutions", "academic_years", "users", "departments", "branches", "sections",
                          "subjects", "faculty", "rooms", "section_subjects", "combined_cohorts"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            tenants = []
            for index in range(2):
                tenant = (await conn.execute(text("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                    VALUES (:name,:short,'["MON","TUE"]',4,50,'08:00',true,now(),now()) RETURNING id"""),
                    {"name": f"P03 Synthetic {prefix} {index}", "short": f"{prefix}-{index}"})).scalar_one()
                tenants.append(tenant)
                year = (await conn.execute(text("""INSERT INTO academic_years
                    (institution_id,year,semester,is_current,created_at,updated_at)
                    VALUES (:tenant,2099,1,false,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
                department = (await conn.execute(text("""INSERT INTO departments
                    (institution_id,code,name,created_at,updated_at) VALUES (:tenant,:code,'Synthetic department',now(),now()) RETURNING id"""),
                    {"tenant": tenant, "code": f"{prefix}-{index}"})).scalar_one()
                branch = (await conn.execute(text("""INSERT INTO branches
                    (institution_id,dept_id,code,name,created_at,updated_at) VALUES (:tenant,:dept,:code,'Synthetic branch',now(),now()) RETURNING id"""),
                    {"tenant": tenant, "dept": department, "code": f"{prefix}-{index}"})).scalar_one()
                subject = (await conn.execute(text("""INSERT INTO subjects
                    (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
                    VALUES (:tenant,:dept,:code,'Synthetic subject',3,0,0,false,false,'L',now(),now()) RETURNING id"""),
                    {"tenant": tenant, "dept": department, "code": f"S{prefix}{index}"})).scalar_one()
                faculty_id = (await conn.execute(text("""INSERT INTO faculty
                    (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
                    VALUES (:tenant,:dept,:employee,'Synthetic faculty','Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
                    {"tenant": tenant, "dept": department, "employee": f"E{prefix}{index}"})).scalar_one()
                room_id = (await conn.execute(text("""INSERT INTO rooms
                    (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
                    VALUES (:tenant,:dept,:code,'classroom',70,'1','Synthetic',false,true,now(),now()) RETURNING id"""),
                    {"tenant": tenant, "dept": department, "code": f"R{prefix}{index}"})).scalar_one()
                sec_ids = []
                for label in ("A", "B"):
                    sec_ids.append((await conn.execute(text("""INSERT INTO sections
                        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
                        VALUES (:tenant,:branch,2,:label,:name,30,:year,true,now(),now()) RETURNING id"""),
                        {"tenant": tenant, "branch": branch, "label": label,
                         "name": f"II {prefix}-{index}-{label}", "year": year})).scalar_one())
                assignment_id = (await conn.execute(text("""INSERT INTO section_subjects
                    (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
                     lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
                    VALUES (:tenant,:section,:subject,3,0,0,:faculty,'[]'::json,now(),now()) RETURNING id"""),
                    {"tenant": tenant, "section": sec_ids[0], "subject": subject, "faculty": faculty_id})).scalar_one()
                unassigned_assignment_id = (await conn.execute(text("""INSERT INTO section_subjects
                    (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
                     lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
                    VALUES (:tenant,:section,:subject,2,0,0,NULL,'[]'::json,now(),now()) RETURNING id"""),
                    {"tenant": tenant, "section": sec_ids[1], "subject": subject})).scalar_one()
                code = f"COHORT-{prefix}-{index}"
                await conn.execute(text("""INSERT INTO combined_cohorts
                    (institution_id,code,primary_section_id,primary_section_name,secondary_section_names,subject_code,
                     subject_name,designated_room_id,designated_room_code,room_capacity_needed,is_active,created_at,updated_at)
                    VALUES (:tenant,:code,:primary,:primary_name,CAST(:members AS jsonb),:subject_code,'Synthetic subject',
                     :room,:room_code,30,true,now(),now())"""),
                    {"tenant": tenant, "code": code, "primary": sec_ids[0],
                     "primary_name": f"II {prefix}-{index}-A", "members": json.dumps([f"II {prefix}-{index}-B"]),
                     "subject_code": f"S{prefix}{index}", "room": room_id, "room_code": f"R{prefix}{index}"})
                user_ids = []
                for num, role in ((1, "DEPT_COORDINATOR"), (2, "ADMIN"), (3, "FACULTY"), (4, "ADMIN")):
                    email = f"{prefix}-{index}-{num}@synthetic.test"
                    uid = (await conn.execute(text("""INSERT INTO users
                        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                        VALUES (:tenant,:email,'JWT-preflight-fixture-no-password',:role,true,now(),now()) RETURNING id"""),
                        {"tenant": tenant, "email": email, "role": role})).scalar_one()
                    user_ids.append({"sub": email, "institution_id": tenant, "role": role, "id": uid})
                ids[index] = {"tenant": tenant, "year": year, "department": department, "branch": branch,
                              "subject": subject, "subject_code": f"S{prefix}{index}", "faculty": faculty_id,
                              "room": room_id, "sections": sec_ids, "assignment": assignment_id,
                              "unassigned_assignment": unassigned_assignment_id,
                              "cohort": code, "users": user_ids}

        def auth(member):
            return {"Authorization": "Bearer " + create_access_token({k: v for k, v in member.items() if k != "id"})}

        a: dict[str, Any] = ids[0]
        b: dict[str, Any] = ids[1]
        canonical_key = f"{a['tenant']}:{a['year']}:{a['sections'][0]}:{a['subject']}:{a['assignment']}:L"
        curriculum_row = {
            "canonical_key": canonical_key, "institution_id": str(a["tenant"]), "academic_year_id": str(a["year"]),
            "section_id": str(a["sections"][0]), "section_name": f"II {prefix}-0-A", "subject_id": str(a["subject"]),
            "subject_code": a["subject_code"], "section_subject_id": str(a["assignment"]), "component": "L",
            "activity_id": f"{a['assignment']}:L", "database_requirement_value": "3", "source_unit": "synthetic",
            "approved_contact_periods": "3", "protected_empty_periods": "", "credit_only_value": "NOT_DERIVED",
            "faculty_id": str(a["faculty"]), "co_faculty_ids": "[]", "recorded_span_override": "1",
            "status": "NEEDS_ACADEMIC_APPROVAL", "source": "synthetic fixture", "owner": "Synthetic owner",
            "acceptance": "Synthetic approval fixture only",
        }
        missing_faculty_key = (
            f"{a['tenant']}:{a['year']}:{a['sections'][1]}:{a['subject']}:{a['unassigned_assignment']}:L"
        )
        missing_faculty_row = {
            **curriculum_row,
            "canonical_key": missing_faculty_key,
            "section_id": str(a["sections"][1]),
            "section_name": f"II {prefix}-0-B",
            "section_subject_id": str(a["unassigned_assignment"]),
            "database_requirement_value": "2",
            "approved_contact_periods": "2",
            "activity_id": f"{a['unassigned_assignment']}:L",
            "faculty_id": "",
        }
        cohort_row = {
            "code": a["cohort"], "institution_id": str(a["tenant"]), "subject_code": a["subject_code"],
            "sections": json.dumps([f"II {prefix}-0-A", f"II {prefix}-0-B"]), "room_id": str(a["room"]),
            "room_code": f"R{prefix}0", "declared_attendance": "30", "recorded_capacity": "70",
            "shortfall": "0", "sum_unverified_section_strengths": "60", "status": "SYNTHETIC",
            "source": "synthetic fixture", "owner": "Synthetic owner", "next_action": "None",
            "acceptance": "Synthetic attendance equals stored cohort requirement",
        }
        headers = auth(a["users"][1])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p03-test") as client:
            assert (await client.post("/api/v1/master-data/preview", params={"academic_year_id": a["year"]},
                files={"curriculum": ("curriculum.csv", _csv([curriculum_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})).status_code == 401
            no_role = await client.post("/api/v1/master-data/preview", headers=auth(a["users"][2]), params={"academic_year_id": a["year"]},
                files={"curriculum": ("curriculum.csv", _csv([curriculum_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert no_role.status_code == 403, no_role.text

            policy_body = {
                "academic_year_id": a["year"], "topic": "CREDITS",
                "scope": {"section_ids": a["sections"], "components": ["L"]},
                "rule_version": "p03-synthetic-v1", "effective_from": "2099-01-01", "effective_to": "2099-12-31",
                "parameters": {
                    "unit": "weekly_periods",
                    "coverage_scope": "all_selected_components",
                    "component_count": 2,
                    "component_manifest_sha256": "A" * 64,
                    "source_ref": "synthetic://credits/p03-manifest-v1",
                },
                "source_authority": "Synthetic approval record; not ACSE authority", "reason": "Exercise P03 snapshot preflight",
            }
            proposed = await client.post("/api/v1/academic-policies", headers=auth(a["users"][0]), json=policy_body)
            assert proposed.status_code == 201, proposed.text
            policy_id = proposed.json()["id"]
            curriculum_row["approval_reference"] = str(policy_id)
            missing_faculty_row["approval_reference"] = str(policy_id)
            preview_url = "/api/v1/master-data/preview"
            preview_args = {"params": {"academic_year_id": a["year"], "policy_as_of": "2099-06-01"}, "headers": headers}
            pending = await client.post(preview_url, **preview_args,
                files={"curriculum": ("curriculum.csv", _csv([curriculum_row, missing_faculty_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert pending.status_code == 200, pending.text
            assert pending.json()["approval_counts"]["approved_contact_period_rows_with_complete_p02_evidence"] == 0
            assert pending.json()["ready_for_solver_input"] is False

            action = {"expected_sequence": 1, "reason": "Independent synthetic review", "source_evidence": "Disposable test evidence"}
            assert (await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=auth(a["users"][0]),
                json={**action, "action": "REVIEWED"})).status_code == 403
            reviewed = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=headers,
                json={**action, "action": "REVIEWED"})
            assert reviewed.status_code == 200, reviewed.text
            approved = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions", headers=auth(a["users"][3]),
                json={**action, "expected_sequence": 2, "action": "APPROVED"})
            assert approved.status_code == 200, approved.text

            async def counts():
                async with admin.connect() as conn:
                    return {table: (await conn.execute(text(f"SELECT count(*) FROM {table} WHERE institution_id IN (:a,:b)"),
                        {"a": a["tenant"], "b": b["tenant"]})).scalar_one() for table in (
                        "sections", "subjects", "faculty", "rooms", "section_subjects", "combined_cohorts",
                        "academic_policy_versions", "academic_policy_events", "audit_logs")}
            before = await counts()
            accepted = await client.post(preview_url, **preview_args,
                files={"curriculum": ("curriculum.csv", _csv([curriculum_row, missing_faculty_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert accepted.status_code == 200, accepted.text
            result = accepted.json()
            assert result["database_reconciliation"]["linked_records_match"] is True
            assert result["database_reconciliation"]["unverified_role_evidence_count"] == 2
            assert result["p02_policy_reconciliation"]["matched_approved_contact_period_rows"] == 2
            assert result["ready_for_solver_input"] is False, "P03 is not complete from this synthetic fixture"
            faculty_diagnostics = result["faculty_assignment_diagnostics"]
            assert faculty_diagnostics["diagnostic_count"] == 1
            missing_diagnostic = faculty_diagnostics["items"][0]
            assert missing_diagnostic["canonical_key"] == missing_faculty_key
            assert missing_diagnostic["same_subject_component_reference_candidate_ids"] == [a["faculty"]]
            assert missing_diagnostic["candidate_capacity_signal"] == "SOME_REFERENCE_CANDIDATE_NUMERIC_DIFFERENCE_POSITIVE_UNIT_UNVERIFIED"
            candidate_cap_evidence = missing_diagnostic["candidate_workload_evidence"][0]
            assert candidate_cap_evidence["cap_period_unit_compatibility"] == "UNVERIFIED"
            assert candidate_cap_evidence["numeric_difference_cap_minus_linked_periods_unit_unverified"] == 13
            assert missing_diagnostic["qualification_status"] == "UNKNOWN_NOT_REPRESENTED_IN_SOURCE_SCHEMA"
            assert missing_diagnostic["availability_status"] == "UNKNOWN_OR_NOT_COMPARED_WITH_OCCURRENCE_COORDINATES"
            assert missing_diagnostic["section_or_time_conflict_status"] == "NOT_EVALUATED_NO_SCHEDULE_COORDINATES"
            assert missing_diagnostic["root_cause_status"] == "UNDETERMINED_FROM_AVAILABLE_EVIDENCE"
            role_decisions = [item for item in result["owner_decision_queue"]
                              if item["finding_type"] == "UNVERIFIED_FACULTY_ROLE_EVIDENCE"]
            assert {item["source_reference"] for item in role_decisions} == {
                curriculum_row["canonical_key"], missing_faculty_key,
            }
            assert all(item["decision_status"] == "UNSET" for item in role_decisions)
            assert all(item["approved_by"] == "" for item in role_decisions)

            # Exercise the documented CLI's optional DB mode with a restricted
            # non-superuser URL and a PostgreSQL READ ONLY transaction.
            curriculum_path = tmp_path / "curriculum.csv"
            cohort_path = tmp_path / "cohorts.csv"
            curriculum_path.write_bytes(_csv([curriculum_row, missing_faculty_row]))
            cohort_path.write_bytes(_csv([cohort_row]))
            output_dir = tmp_path / "cli-output"
            cli_command = [
                sys.executable, str(Path(__file__).resolve().parents[2] / "scripts" / "timetable_p03_master_data_preflight.py"),
                "--curriculum", str(curriculum_path), "--cohorts", str(cohort_path), "--output-dir", str(output_dir),
                "--institution-id", str(a["tenant"]), "--academic-year-id", str(a["year"]),
                "--actor-email", a["users"][1]["sub"], "--actor-role", "ADMIN", "--policy-as-of", "2099-06-01",
            ]
            # `str(URL)` redacts passwords as ***; this subprocess needs the
            # real disposable credential in its private environment only.
            readonly_url = parsed.set(username="timetable_app").render_as_string(hide_password=False)
            env = dict(os.environ, P03_READONLY_DATABASE_URL=readonly_url)
            cli_proc = await asyncio.create_subprocess_exec(*cli_command, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env=env)
            cli_stdout, cli_stderr = await cli_proc.communicate()
            assert cli_proc.returncode == 0, cli_stderr.decode(errors="replace")
            assert b'"matched_approved_contact_period_rows": 2' in cli_stdout
            cli_report = json.loads((output_dir / "preflight.json").read_text(encoding="utf-8"))
            assert cli_report["database_reconciliation"]["transaction_mode"] == "READ ONLY"
            assert cli_report["database_reconciliation"]["linked_records_match"] is True
            assert (output_dir / "owner_decision_queue.csv").is_file()
            assert cli_report["owner_decision_queue_count"] == len(cli_report["owner_decision_queue"])

            foreign_row = {**curriculum_row, "section_id": str(b["sections"][0]), "section_name": f"II {prefix}-1-A",
                           "subject_id": str(b["subject"]), "subject_code": b["subject_code"],
                           "section_subject_id": str(b["assignment"]), "faculty_id": str(b["faculty"]),
                           "canonical_key": "foreign-tenant-probe"}
            foreign = await client.post(preview_url, **preview_args,
                files={"curriculum": ("curriculum.csv", _csv([foreign_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert foreign.status_code == 422 and "another tenant" not in foreign.text.lower()

            missing_row = {**curriculum_row, "section_id": "999999999", "section_subject_id": "999999999",
                           "canonical_key": "missing-record-probe"}
            missing = await client.post(preview_url, **preview_args,
                files={"curriculum": ("curriculum.csv", _csv([missing_row])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert missing.status_code == 422 and "another tenant" not in missing.text.lower()

            duplicate = {**curriculum_row, "canonical_key": "duplicate-record-probe"}
            duplicate_response = await client.post(preview_url, **preview_args,
                files={"curriculum": ("curriculum.csv", _csv([curriculum_row, duplicate])), "cohorts": ("cohorts.csv", _csv([cohort_row]))})
            assert duplicate_response.status_code == 422, duplicate_response.text
            after = await counts()
            assert before == after, "Preview must not insert/update/delete any master or policy rows"
    finally:
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()


async def test_p03_activation_requires_exact_demand_and_preserves_current_until_valid(monkeypatch):
    """The direct activation endpoint enforces L/T/P parity without promoting a mismatch."""
    from alembic import command
    from alembic.config import Config
    from datetime import time
    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.services.version_lifecycle_service import VersionLifecycleService

    raw_url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(raw_url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Activation gate regression may only use the disposable master PostgreSQL database"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    sessions = async_sessionmaker(restricted, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    prefix = f"P03PUB{uuid.uuid4().hex[:8].upper()}"
    fixture: dict[str, int] = {}
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections",
                          "subjects", "faculty", "rooms", "section_subjects", "time_slots",
                          "timetable_versions", "timetable_entries"):
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            tenant = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\"]',8,50,'08:15',true,now(),now()) RETURNING id"""),
                {"name": f"P03 activation {prefix}", "short": prefix})).scalar_one()
            year = (await conn.execute(text("""INSERT INTO academic_years
                (institution_id,year,semester,is_current,created_at,updated_at)
                VALUES (:tenant,2099,1,true,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
            dept = (await conn.execute(text("""INSERT INTO departments
                (institution_id,code,name,created_at,updated_at)
                VALUES (:tenant,:code,'Synthetic activation gate',now(),now()) RETURNING id"""),
                {"tenant": tenant, "code": prefix})).scalar_one()
            branch = (await conn.execute(text("""INSERT INTO branches
                (institution_id,dept_id,code,name,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'Synthetic activation gate',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": prefix})).scalar_one()
            section = (await conn.execute(text("""INSERT INTO sections
                (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
                VALUES (:tenant,:branch,2,'A',:name,30,:year,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "branch": branch, "name": f"II {prefix}-A", "year": year})).scalar_one()
            subject = (await conn.execute(text("""INSERT INTO subjects
                (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'Synthetic lecture demand',1,0,0,false,false,'L',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": f"S{prefix}"})).scalar_one()
            faculty = (await conn.execute(text("""INSERT INTO faculty
                (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
                VALUES (:tenant,:dept,:employee,'Synthetic faculty','Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "employee": f"E{prefix}"})).scalar_one()
            room = (await conn.execute(text("""INSERT INTO rooms
                (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'classroom',60,'1','P03',false,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": f"R{prefix}"})).scalar_one()
            await conn.execute(text("""INSERT INTO section_subjects
                (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
                 lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
                VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
                {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})
            slot = (await conn.execute(text("""INSERT INTO time_slots
                (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
                VALUES (:tenant,'MON',1,'P1','08:15','09:05',false,now(),now()) RETURNING id"""),
                {"tenant": tenant})).scalar_one()
            old_version = (await conn.execute(text("""INSERT INTO timetable_versions
                (institution_id,academic_year_id,version_label,is_current,source,period_config_snapshot,constraint_config_snapshot,created_at,updated_at)
                VALUES (:tenant,:year,:old,true,'MANUAL',CAST(:period_snapshot AS json),CAST(:constraint_snapshot AS json),now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year, "old": f"OLD-{prefix[-8:]}",
                 "period_snapshot": json.dumps({"periods": 8}), "constraint_snapshot": json.dumps({"rules": True})})).scalar_one()
            target_version = (await conn.execute(text("""INSERT INTO timetable_versions
                (institution_id,academic_year_id,version_label,is_current,source,period_config_snapshot, constraint_config_snapshot,created_at,updated_at)
                VALUES (:tenant,:year,:new,false,'MANUAL',CAST(:period_snapshot AS json),CAST(:constraint_snapshot AS json),now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year, "new": f"NEW-{prefix[-8:]}",
                 "period_snapshot": json.dumps({"periods": 8}), "constraint_snapshot": json.dumps({"rules": True})})).scalar_one()
            # One source lecture exists, but the candidate labels it practical.
            await conn.execute(text("""INSERT INTO timetable_entries
                (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,entry_type,
                 is_global_sync,span_periods,version_token,created_at,updated_at)
                VALUES (:tenant,:version,:section,:subject,:room,:slot,CAST(:faculty AS jsonb),'P',false,1,1,now(),now())"""),
                {"tenant": tenant, "version": target_version, "section": section, "subject": subject,
                 "room": room, "slot": slot, "faculty": json.dumps([faculty])})
            fixture = {"tenant": tenant, "year": year, "old_version": old_version,
                       "target_version": target_version}

        from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
        token = set_current_institution_id(fixture["tenant"])
        try:
            async with sessions() as db:
                db.info["institution_id"] = fixture["tenant"]
                with pytest.raises(HTTPException) as exc_info:
                    await VersionLifecycleService.publish_version(
                        db=db, version_id=fixture["target_version"],
                        enforce_section_coverage=True, enforce_snapshots=True,
                        enforce_room_completeness=True,
                    )
                assert exc_info.value.status_code == 422
                assert "EXACT_CURRICULUM_DEMAND_MISMATCH" in exc_info.value.detail
        finally:
            reset_current_institution_id(token)

        async with admin.connect() as conn:
            assert await conn.scalar(text("SELECT is_current FROM timetable_versions WHERE id=:id"),
                                     {"id": fixture["old_version"]}) is True
            assert await conn.scalar(text("SELECT is_current FROM timetable_versions WHERE id=:id"),
                                     {"id": fixture["target_version"]}) is False

        # The same otherwise-valid candidate can activate after its component
        # label matches the exact source demand. This also proves that no fixed
        # weekly quota or workload estimate became an accidental gate.
        async with admin.begin() as conn:
            await conn.execute(text("""UPDATE timetable_entries SET entry_type='L'
                WHERE institution_id=:tenant AND timetable_version_id=:version"""),
                {"tenant": fixture["tenant"], "version": fixture["target_version"]})
        token = set_current_institution_id(fixture["tenant"])
        try:
            async with sessions() as db:
                db.info["institution_id"] = fixture["tenant"]
                result = await VersionLifecycleService.publish_version(
                    db=db, version_id=fixture["target_version"],
                    enforce_section_coverage=True, enforce_snapshots=True,
                    enforce_room_completeness=True,
                )
                assert result["status"] == "PUBLISHED"
        finally:
            reset_current_institution_id(token)
        async with admin.connect() as conn:
            assert await conn.scalar(text("SELECT is_current FROM timetable_versions WHERE id=:id"),
                                     {"id": fixture["old_version"]}) is False
            assert await conn.scalar(text("SELECT is_current FROM timetable_versions WHERE id=:id"),
                                     {"id": fixture["target_version"]}) is True
    finally:
        await restricted.dispose()
        await admin.dispose()
