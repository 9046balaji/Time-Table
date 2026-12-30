"""P01 commit-acknowledgement recovery on router-provisioned disposable PostgreSQL."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import time

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from unittest.mock import AsyncMock

from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from app.services import write_tools

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _master_url():
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "Run through the automatic router's disposable PostgreSQL lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P01 acknowledgement recovery may only use the labelled disposable master database"
    return raw, parsed


async def test_acknowledgement_loss_recovers_and_retries_by_run_and_candidate(monkeypatch):
    """A committed draft survives lost ACK, retries once, and fences changed output."""
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    raw_url, parsed = _master_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    await asyncio.to_thread(command.upgrade, config, "head")

    admin_engine = create_async_engine(raw_url)
    app_engine = create_async_engine(parsed.set(username="timetable_app"))
    import app.core.database as database
    restricted_sessions = async_sessionmaker(app_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER", restricted_sessions)
    monkeypatch.setattr(RedisCacheManager, "invalidate_version_cache", AsyncMock())
    monkeypatch.setattr(write_tools.TimetableService, "get_version_timetable", AsyncMock(return_value={}))

    prefix = f"P01ACK{uuid.uuid4().hex[:8].upper()}"
    fixture: dict[str, int] = {}
    try:
        async with admin_engine.begin() as conn:
            # Keep generated IDs correct even when this disposable lane has
            # accumulated rows from an earlier focused test.
            for table in ("institutions", "academic_years", "departments", "branches", "sections",
                          "subjects", "faculty", "rooms", "section_subjects", "time_slots",
                          "timetable_versions", "solver_runs", "agent_sessions"):
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            tenant = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\",\"TUE\",\"WED\",\"THU\",\"FRI\",\"SAT\"]',8,50,'08:15',true,now(),now()) RETURNING id"""),
                {"name": f"P01 ACK {prefix}", "short": prefix})).scalar_one()
            year = (await conn.execute(text("""INSERT INTO academic_years
                (institution_id,year,semester,is_current,created_at,updated_at)
                VALUES (:tenant,2099,1,true,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
            dept = (await conn.execute(text("""INSERT INTO departments
                (institution_id,code,name,created_at,updated_at)
                VALUES (:tenant,:code,'P01 ACK synthetic',now(),now()) RETURNING id"""),
                {"tenant": tenant, "code": prefix})).scalar_one()
            branch = (await conn.execute(text("""INSERT INTO branches
                (institution_id,dept_id,code,name,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'P01 ACK synthetic',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": prefix})).scalar_one()
            section = (await conn.execute(text("""INSERT INTO sections
                (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
                VALUES (:tenant,:branch,3,'A',:name,30,:year,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "branch": branch, "name": f"III {prefix}-A", "year": year})).scalar_one()
            subject = (await conn.execute(text("""INSERT INTO subjects
                (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'P01 ACK subject',1,0,0,false,false,'L',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": f"S{prefix}"})).scalar_one()
            faculty = (await conn.execute(text("""INSERT INTO faculty
                (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
                VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "employee": f"E{prefix}", "name": f"Faculty {prefix}"})).scalar_one()
            room = (await conn.execute(text("""INSERT INTO rooms
                (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'classroom',60,'1','P01',false,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": dept, "code": f"R{prefix}"})).scalar_one()
            await conn.execute(text("""INSERT INTO section_subjects
                (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
                 lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
                VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
                {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})
            shift_profile_id = (await conn.execute(text("""INSERT INTO calendar_shifts
                (institution_id,academic_year_id,code,name,is_default,is_active,created_at,updated_at)
                VALUES (:tenant,:year,'REGULAR','Regular Shift',true,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year})).scalar_one()
            await conn.execute(text("""INSERT INTO section_profiles
                (institution_id,section_id,shift_code,shift_profile_id)
                VALUES (:tenant,:section,'REGULAR',:shift_profile_id)"""),
                {"tenant": tenant, "section": section, "shift_profile_id": shift_profile_id})
            day_offsets = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5}
            slot_times = [((8, 15), (9, 5)), ((9, 5), (9, 55)), ((10, 10), (11, 0)),
                          ((11, 0), (11, 50)), ((11, 50), (12, 40)), ((13, 40), (14, 30)),
                          ((14, 30), (15, 20)), ((15, 20), (16, 5))]
            teaching_slots = []
            for day, offset in day_offsets.items():
                for period, (start, end) in enumerate(slot_times, 1):
                    slot_id = (await conn.execute(text("""INSERT INTO time_slots
                        (institution_id,academic_year_id,shift_code,shift_profile_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
                        VALUES (:tenant,:year,'REGULAR',:shift_profile_id,:day,:period,:label,:start,:end,false,now(),now()) RETURNING id"""),
                        {"tenant": tenant, "year": year, "shift_profile_id": shift_profile_id, "day": day, "period": period, "label": f"P{period}",
                         "start": time(*start), "end": time(*end)})).scalar_one()
                    teaching_slots.append({
                        "id": slot_id,
                        "day": day,
                        "period": period,
                        "start_time": time(*start).strftime("%H:%M"),
                        "end_time": time(*end).strftime("%H:%M"),
                        "coordinate_span": 1,
                    })
            import json
            from app.services.wizard_generation_provenance import build_period_config_snapshot
            src_snapshot = build_period_config_snapshot(
                institution_id=int(tenant),
                academic_year_id=int(year),
                shift_code="REGULAR",
                calendar_status="CONFIGURED",
                teaching_slots=teaching_slots,
                blocked_intervals=[],
            )
            source_version = (await conn.execute(text("""INSERT INTO timetable_versions
                (institution_id,academic_year_id,version_label,is_current,source,notes,period_config_snapshot,created_at,updated_at)
                VALUES (:tenant,:year,:label,false,'MANUAL','P01 ACK source',CAST(:snapshot AS jsonb),now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year, "label": f"SRC-{prefix[-8:]}", "snapshot": json.dumps(src_snapshot)})).scalar_one()
            solver_run = (await conn.execute(text("""INSERT INTO solver_runs
                (institution_id,algorithm,status,hard_violations,soft_violations,fitness_score,
                 generation_count,runtime_seconds,created_at,updated_at)
                VALUES (:tenant,'CP-SAT','completed',0,0,0,1,0,now(),now()) RETURNING id"""),
                {"tenant": tenant})).scalar_one()
            agent_session = (await conn.execute(text("""INSERT INTO agent_sessions
                (institution_id,goal,status,current_step,priority,iteration,total_iterations,
                 approval_required,approval_status,completed_actions,failed_actions,created_at,updated_at)
                VALUES (:tenant,'P01 ACK test','active','observe','[]'::json,1,1,false,'none','[]'::json,'[]'::json,now(),now()) RETURNING id"""),
                {"tenant": tenant})).scalar_one()
            fixture = {"tenant": tenant, "year": year, "section": section, "subject": subject,
                       "faculty": faculty, "room": room, "source_version": source_version,
                       "solver_run": solver_run, "agent_session": agent_session,
                       "section_name": f"III {prefix}-A", "subject_code": f"S{prefix}",
                       "room_code": f"R{prefix}"}

        # Synthetic approvals live only in this disposable DB and establish
        # the policy snapshot required by the real writer acceptance path.
        from sqlalchemy.ext.asyncio import AsyncSession
        from wizard_persistence_support import seed_approved_policy_bundle
        admin_sessions = async_sessionmaker(admin_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
        async with admin_sessions() as seed_db:
            seed_db.info["institution_id"] = fixture["tenant"]
            await seed_approved_policy_bundle(
                seed_db, institution_id=fixture["tenant"], academic_year_id=fixture["year"],
                section_ids={fixture["section"]}, year_levels={3}, quota_by_section={fixture["section"]: 1},
            )

        monkeypatch.setattr(write_tools.ConflictChecker, "generate_constraint_satisfaction_matrix",
                            lambda *args, **kwargs: {"is_valid": True, "rules": {}})
        base_entry = {
            "section": fixture["section_name"], "section_id": fixture["section"],
            "subject": fixture["subject_code"], "subject_code": fixture["subject_code"],
            "subject_id": fixture["subject"], "subject_name": "P01 ACK subject",
            "day": "WED", "period": 3, "room": fixture["room_code"], "room_id": fixture["room"],
            "faculty": f"Faculty {prefix}", "faculty_ids": [fixture["faculty"]], "entry_type": "L",
            "span_periods": 1,
        }
        arguments = {
            "session_id": fixture["agent_session"], "source_version_id": fixture["source_version"],
            "solver_run_id": fixture["solver_run"], "version_label": f"DRAFT-{prefix[-8:]}",
            "entries": [base_entry],
        }

        original_commit = AsyncSession.commit
        lost_ack: bool = False
        from app.services.solve_service import SolveService, SolverConfig, CPSATSolver
        original_publish = write_tools.publish_schedule

        async def mark_target_publish(db, *args, **kwargs):
            # The SolveService opens its own session. Mark precisely the
            # session entering the direct publication call so the commit
            # injector does not depend on SQLAlchemy identity-map timing.
            db.info["p01_ack_publish_in_progress"] = True
            return await original_publish(db, *args, **kwargs)

        monkeypatch.setattr(write_tools, "publish_schedule", mark_target_publish)

        def deterministic_candidate(*args, **kwargs):
            return {"status": "OPTIMAL", "entries": [base_entry], "hard_violations": 0,
                    "soft_violations": 0, "is_complete": True}

        monkeypatch.setattr(CPSATSolver, "solve", deterministic_candidate)

        async def commit_then_lose_ack(session, *args, **kwargs):
            nonlocal lost_ack
            await original_commit(session, *args, **kwargs)
            if session.info.get("p01_ack_publish_in_progress") and not lost_ack:
                async with admin_engine.connect() as verify_conn:
                    committed = await verify_conn.scalar(text("""SELECT count(*) FROM timetable_versions
                        WHERE institution_id=:tenant AND solver_run_id=:run"""),
                        {"tenant": fixture["tenant"], "run": fixture["solver_run"]})
                if committed == 1:
                    lost_ack = True
                    raise RuntimeError("P01 injected post-commit acknowledgement loss")

        monkeypatch.setattr(AsyncSession, "commit", commit_then_lose_ack)
        run_id = f"p01_ack_{prefix[-8:].lower()}"
        SolveService._solver_runs_memory[run_id] = {
            "run_id": run_id, "institution_id": fixture["tenant"], "status": "RUNNING",
            "generation": 0, "hard_violations": None, "soft_violations": None,
            "fitness_score": None, "metrics_status": "NOT_MEASURED", "solver_status": None,
            "validation_status": "NOT_EVALUATED", "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE", "version_id": None, "entries_count": 0,
            "persisted_entry_count": 0, "excel_exported": False, "runtime_seconds": 0.0,
        }
        try:
            await SolveService._execute_solver_async(
                run_id, SolverConfig(scope="ALL", academic_year_id=fixture["year"]), fixture["tenant"], fixture["agent_session"],
                solver_run_record_id=fixture["solver_run"],
            )
            solve_outcome = SolveService.get_run_status(run_id, fixture["tenant"])
        finally:
            SolveService._solver_runs_memory.pop(run_id, None)
        assert lost_ack is True
        assert solve_outcome is not None
        assert solve_outcome["status"] == "COMPLETED"
        assert solve_outcome["persistence_status"] == "COMMITTED"
        assert solve_outcome["publication_status"] == "DRAFT"
        assert solve_outcome["entries_count"] == solve_outcome["persisted_entry_count"] == 1
        assert solve_outcome["warnings"]
        assert "acknowledgement failed" in solve_outcome["warnings"][0].lower()
        recovered = {
            "status": "draft", "persistence_status": solve_outcome["persistence_status"],
            "publication_status": solve_outcome["publication_status"],
            "version_id": solve_outcome["version_id"], "entries_written": solve_outcome["persisted_entry_count"],
            "warnings": solve_outcome["warnings"],
        }

        # A separate fresh restricted session establishes that recovery was
        # based on committed rows and the stored canonical candidate digest.
        from app.models.timetable import TimetableEntry, TimetableVersion
        from app.models.solver_run import SolverRun
        from backend.solver.diagnostics import canonical_snapshot_sha256
        expected_digest = canonical_snapshot_sha256(arguments["entries"])
        async with restricted_sessions() as verify_db:
            verify_db.info["institution_id"] = fixture["tenant"]
            version = (await verify_db.execute(select(TimetableVersion).where(
                TimetableVersion.institution_id == fixture["tenant"],
                TimetableVersion.solver_run_id == fixture["solver_run"],
            ))).scalars().one()
            count = await verify_db.scalar(select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.institution_id == fixture["tenant"],
                TimetableEntry.timetable_version_id == version.id,
            ))
            run = await verify_db.get(SolverRun, fixture["solver_run"])
            assert run is not None
            assert version.is_current is False
            assert version.version_label.startswith("SOLVER-")
            assert len(version.version_label) <= 20
            assert version.academic_year_id == fixture["year"]
            assert version.constraint_config_snapshot["publication_candidate_sha256"] == expected_digest
            assert count == 1

        # Replaying the exact run/candidate from a new session returns the
        # committed version without writing another version or entry.
        async with restricted_sessions() as retry_db:
            retry_db.info["institution_id"] = fixture["tenant"]
            retried = await write_tools.publish_schedule(retry_db, **arguments)
        assert retried["version_id"] == recovered["version_id"]
        assert retried["entries_written"] == 1
        assert "no duplicate" in retried["warnings"][0].lower()

        changed = dict(base_entry, day="THU", period=4)
        with pytest.raises(ValueError, match="different candidate"):
            async with restricted_sessions() as changed_db:
                changed_db.info["institution_id"] = fixture["tenant"]
                await write_tools.publish_schedule(changed_db, **{**arguments, "entries": [changed]})

        async with admin_engine.begin() as conn:
            version_count = await conn.scalar(text("""SELECT count(*) FROM timetable_versions
                WHERE institution_id=:tenant AND solver_run_id=:run"""),
                {"tenant": fixture["tenant"], "run": fixture["solver_run"]})
            entry_count = await conn.scalar(text("""SELECT count(*) FROM timetable_entries e
                JOIN timetable_versions v ON v.id=e.timetable_version_id
                WHERE v.institution_id=:tenant AND v.solver_run_id=:run"""),
                {"tenant": fixture["tenant"], "run": fixture["solver_run"]})
        assert version_count == 1
        assert entry_count == 1
    finally:
        await app_engine.dispose()
        await admin_engine.dispose()
