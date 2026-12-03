"""P15 tenant-scoped durable checkpoint and approval API acceptance.

All database records are synthetic and the routed master lane provisions a
disposable PostgreSQL container. This test never connects to the running app DB.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.exc import DBAPIError

pytestmark = [pytest.mark.no_db, pytest.mark.asyncio]


def _master_target():
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    if not raw:
        pytest.skip("Run through automatic pytest routing to provision disposable master PostgreSQL")
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Only the routed disposable master PostgreSQL database is permitted"
    return raw, parsed


@pytest.fixture
async def isolated_auth_session_store(monkeypatch):
    """Bind auth revocation checks to this routed test's disposable Redis."""
    from redis.asyncio import Redis
    from app.core.redis_cache import RedisCacheManager

    raw = os.environ.get("REDIS_URL")
    expected_redis_port = int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
    if not raw or (make_url(raw).port != expected_redis_port):
        pytest.skip("Run through automatic pytest routing to provision disposable Redis")
    redis_url = make_url(raw)
    assert redis_url.host in {"127.0.0.1", "localhost"} and redis_url.port == expected_redis_port, \
        "Only the routed disposable Redis service is permitted"
    client = Redis.from_url(raw, decode_responses=True)
    await client.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: client)
    try:
        yield client
    finally:
        await client.aclose()


async def _seed_base(conn, prefix):
    tenants = []
    for suffix in ("a", "b"):
        tenant = (await conn.execute(text("""INSERT INTO institutions
            (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
            VALUES (:name,:short,'[\"MON\"]',2,60,'08:00',true,now(),now()) RETURNING id"""),
            {"name": f"P15 synthetic {prefix} {suffix}", "short": f"{prefix}-{suffix}"})).scalar_one()
        tenants.append(tenant)
    data = []
    for tenant_idx, tenant in enumerate(tenants):
        users = []
        for role_suffix, role in (("proposer", "ADMIN"), ("approver", "ADMIN"), ("admin2", "ADMIN"), ("super", "SUPER_ADMIN")):
            email = f"{prefix}-{tenant_idx}-{role_suffix}@synthetic.test"
            user_id = (await conn.execute(text("""INSERT INTO users
                (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                VALUES (:tenant,:email,'synthetic-no-password',:role,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "email": email, "role": role})).scalar_one()
            users.append({"id": user_id, "email": email, "role": role})
        department = (await conn.execute(text("""INSERT INTO departments
            (institution_id,code,name,created_at,updated_at)
            VALUES (:tenant,:code,:name,now(),now()) RETURNING id"""),
            {"tenant": tenant, "code": f"{prefix}D{tenant_idx}", "name": "Synthetic P15 Department"})).scalar_one()
        branch = (await conn.execute(text("""INSERT INTO branches
            (institution_id,dept_id,code,name,created_at,updated_at)
            VALUES (:tenant,:dept,:code,:name,now(),now()) RETURNING id"""),
            {"tenant": tenant, "dept": department, "code": f"{prefix}B{tenant_idx}", "name": "Synthetic P15 Branch"})).scalar_one()
        year = (await conn.execute(text("""INSERT INTO academic_years
            (institution_id,year,semester,label,is_current,created_at,updated_at)
            VALUES (:tenant,2098,1,'P15 synthetic',true,now(),now()) RETURNING id"""),
            {"tenant": tenant})).scalar_one()
        version = (await conn.execute(text("""INSERT INTO timetable_versions
            (institution_id,academic_year_id,version_label,is_current,source,notes,created_at,updated_at)
            VALUES (:tenant,:year,:label,true,'MANUAL','P15 synthetic source',now(),now()) RETURNING id"""),
            {"tenant": tenant, "year": year, "label": f"P15-{tenant_idx}"})).scalar_one()
        section_name = f"II {prefix}{tenant_idx}-A"
        section = (await conn.execute(text("""INSERT INTO sections
            (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
            VALUES (:tenant,:branch,2,'A',:name,20,:year,true,now(),now()) RETURNING id"""),
            {"tenant": tenant, "branch": branch, "name": section_name, "year": year})).scalar_one()
        slot = (await conn.execute(text("""INSERT INTO time_slots
            (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
            VALUES (:tenant,'MON',1,'P1','08:00','09:00',false,now(),now()) RETURNING id"""),
            {"tenant": tenant})).scalar_one()
        await conn.execute(text("""INSERT INTO time_slots
            (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
            VALUES (:tenant,'MON',2,'P2','09:00','10:00',false,now(),now())"""), {"tenant": tenant})
        entry = (await conn.execute(text("""INSERT INTO timetable_entries
            (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
             entry_type,is_global_sync,span_periods,version_token,created_at,updated_at)
            VALUES (:tenant,:version,:section,NULL,NULL,:slot,'[]'::jsonb,'L',false,1,1,now(),now()) RETURNING id"""),
            {"tenant": tenant, "version": version, "section": section, "slot": slot})).scalar_one()
        workflow_candidate = [{
            "id": entry, "day": "MON", "period": 2,
            "section": section_name, "entry_type": "L", "version_token": 1,
        }]
        session_context = {"version_id": version, "candidate_entries": workflow_candidate,
                           "active_disruption": {"version_id": version}}
        session = (await conn.execute(text("""INSERT INTO agent_sessions
            (institution_id,goal,status,current_step,priority,summary,context,iteration,total_iterations,
             approval_required,approval_status,completed_actions,failed_actions,created_at,updated_at)
            VALUES (:tenant,'P15 synthetic repair','active','approve','[]'::json,'synthetic',CAST(:context AS jsonb),
                    1,1,true,'pending_approval','[]'::json,'[]'::json,now(),now()) RETURNING id"""),
            {"tenant": tenant, "context": json.dumps(session_context)})).scalar_one()
        data.append({"tenant": tenant, "users": users, "version": version, "entry": entry,
                     "session": session, "candidate": workflow_candidate})
    return data


async def test_p15_durable_checkpoint_approval_resume_and_tenant_fencing(monkeypatch, isolated_auth_session_store):
    raw_url, parsed = _master_target()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    prefix = f"p15-{uuid.uuid4().hex[:8]}"
    from app.core.auth import create_access_token
    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph
    from main import app
    import app.core.database as database
    import app.api.v1.agent as agent_api

    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    monkeypatch.setattr(database, "engine", restricted)

    async def synthetic_coverage_gate(_db, _version_id, _candidate):
        return {"accepted": True, "authority": "synthetic-test-only"}

    async def synthetic_repair_acceptance(_db, _version_id, _candidate):
        return {"hard_violations": 0, "demand": {"synthetic": True}, "matrix": {"is_valid": True}}

    monkeypatch.setattr(agent_api, "_validate_builder_candidate_coverage", synthetic_coverage_gate)
    monkeypatch.setattr(agent_api, "_evaluate_multi_agent_entries", lambda _candidate: {"unanimous": True})
    import app.services.write_tools as write_tools
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", synthetic_repair_acceptance)
    from app.services.laya_service import laya_engine
    monkeypatch.setattr(laya_engine, "evaluate_repair_risk", lambda **_kwargs: {"requires_human": False})

    async with admin.begin() as conn:
        for table in ("institutions", "users", "departments", "branches", "academic_years", "timetable_versions",
                      "sections", "time_slots", "timetable_entries", "agent_sessions"):
            await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
        tenant_data = await _seed_base(conn, prefix)

    def token(user):
        return create_access_token({"sub": user["email"], "institution_id": user["institution_id"], "role": user["role"]})

    a, b = tenant_data
    # Carry the institution claim on each actor used by store authorization.
    for item in tenant_data:
        for user in item["users"]:
            user["institution_id"] = item["tenant"]
    proposer = a["users"][0]
    approver = a["users"][1]
    approver2 = a["users"][2]
    foreign_admin = b["users"][1]
    super_admin_a = a["users"][3]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p15-workflow.test") as client:
        proposer_headers = {"Authorization": f"Bearer {token(proposer)}"}
        create_response = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-create"},
        )
        assert create_response.status_code == 201, create_response.text
        created = create_response.json()
        workflow_id = created["workflow_id"]
        assert created["status"] == "pending_approval"
        assert created["revision"] == 1
        assert created["persistence_status"] == "NOT_ATTEMPTED"
        assert created["candidate_sha256"] and created["base_version_sha256"]

        replay_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-create"},
        )
        assert replay_create.status_code == 201
        assert replay_create.json()["workflow_id"] == workflow_id

        get_url = f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{workflow_id}"
        fresh_read = await client.get(get_url, headers=proposer_headers)
        assert fresh_read.status_code == 200
        assert fresh_read.json()["candidate_entries"] == a["candidate"]
        assert fresh_read.json()["audit_chain_valid"] is True
        assert [event["event_type"] for event in fresh_read.json()["events"]] == ["CHECKPOINT_CREATED"]

        decision_url = f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{workflow_id}/decision"
        self_approval = await client.post(
            decision_url,
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-self"},
            json={"decision": "approved", "rationale": "same actor", "expected_revision": 1},
        )
        assert self_approval.status_code == 403

        wrong_revision = await client.post(
            decision_url,
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-stale-revision"},
            json={"decision": "approved", "rationale": "stale test", "expected_revision": 4},
        )
        assert wrong_revision.status_code == 409

        decision = await client.post(
            decision_url,
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-approve"},
            json={"decision": "approved", "rationale": "approved after synthetic test gates", "expected_revision": 1},
        )
        assert decision.status_code == 200, decision.text
        approved = decision.json()
        assert approved["approval_status"] == "approved"
        assert approved["status"] == "approved"
        assert approved["revision"] == 2
        assert approved["persistence_status"] == "NOT_ATTEMPTED"

        replay_decision = await client.post(
            decision_url,
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-approve"},
            json={"decision": "approved", "rationale": "approved after synthetic test gates", "expected_revision": 1},
        )
        assert replay_decision.status_code == 200
        assert replay_decision.json()["revision"] == 2

        changed_decision_body = await client.post(
            decision_url,
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-approve"},
            json={"decision": "approved", "rationale": "changed rationale", "expected_revision": 1},
        )
        assert changed_decision_body.status_code == 409
        changed_decision_revision = await client.post(
            decision_url,
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-approve"},
            json={"decision": "approved", "rationale": "approved after synthetic test gates", "expected_revision": 2},
        )
        assert changed_decision_revision.status_code == 409

        foreign_read = await client.get(
            f"/api/v1/agent/sessions/{b['session']}/workflow-checkpoints/{workflow_id}",
            headers=proposer_headers,
        )
        assert foreign_read.status_code == 404
        super_cross_tenant = await client.get(
            f"/api/v1/agent/sessions/{b['session']}/workflow-checkpoints/{workflow_id}",
            headers={"Authorization": f"Bearer {token(super_admin_a)}"},
        )
        assert super_cross_tenant.status_code == 404

        # A new request/process path must reconstruct from PostgreSQL, not the
        # volatile graph dictionary. The graph is deliberately cleared here.
        TimetableAgentWorkflowGraph._checkpoints.clear()
        resume_url = f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{workflow_id}/resume"
        resumed = await client.post(
            resume_url,
            headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-resume"},
            json={"expected_revision": 2},
        )
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["status"] == "applied"
        assert resumed.json()["completion_status"] == "REPAIR_APPLIED"
        assert resumed.json()["persistence_status"] == "COMMITTED"
        assert resumed.json()["revision"] == 3

        async with admin.begin() as conn:
            stored_period = await conn.scalar(text("""SELECT ts.period FROM timetable_entries te
                JOIN time_slots ts ON ts.id=te.time_slot_id WHERE te.id=:entry"""), {"entry": a["entry"]})
            stored_token = await conn.scalar(text("SELECT version_token FROM timetable_entries WHERE id=:entry"),
                                             {"entry": a["entry"]})
        assert stored_period == 2
        assert stored_token == 2

        replay_resume = await client.post(
            resume_url,
            headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-resume"},
            json={"expected_revision": 2},
        )
        assert replay_resume.status_code == 200
        assert replay_resume.json()["revision"] == 3
        changed_resume_revision = await client.post(
            resume_url,
            headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-resume"},
            json={"expected_revision": 3},
        )
        assert changed_resume_revision.status_code == 409

        rejected_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-rejected-create"},
        )
        assert rejected_create.status_code == 201
        rejected_id = rejected_create.json()["workflow_id"]
        rejected_decision = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{rejected_id}/decision",
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-reject"},
            json={"decision": "rejected", "rationale": "synthetic rejection", "expected_revision": 1},
        )
        assert rejected_decision.status_code == 200
        rejected_resume = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{rejected_id}/resume",
            headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-rejected-resume"},
            json={"expected_revision": 2},
        )
        assert rejected_resume.status_code == 409
        assert "Only an approved workflow" in rejected_resume.text

        final_read = await client.get(get_url, headers=proposer_headers)
        assert final_read.status_code == 200
        assert final_read.json()["audit_chain_valid"] is True
        assert [event["sequence"] for event in final_read.json()["events"]] == [1, 2, 3]
        assert [event["event_type"] for event in final_read.json()["events"]] == [
            "CHECKPOINT_CREATED", "APPROVED", "REPAIR_APPLIED",
        ]
        assert final_read.json()["persistence_status"] == "COMMITTED"

        # Inject failure after the schedule mutation has flushed but before its
        # durable outcome event; all three state components must roll back.
        rollback_candidate = [{**a["candidate"][0], "period": 1, "version_token": 2}]
        async with admin.begin() as conn:
            await conn.execute(text("UPDATE agent_sessions SET context=CAST(CAST(context AS jsonb) || jsonb_build_object('candidate_entries', CAST(:candidate AS jsonb)) AS json) WHERE id=:session"),
                               {"candidate": json.dumps(rollback_candidate), "session": a["session"]})
        rollback_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-rollback-create"},
        )
        assert rollback_create.status_code == 201, rollback_create.text
        rollback_id = rollback_create.json()["workflow_id"]
        rollback_decision = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{rollback_id}/decision",
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-rollback-approve"},
            json={"decision": "approved", "rationale": "synthetic rollback path", "expected_revision": 1},
        )
        assert rollback_decision.status_code == 200, rollback_decision.text
        import app.services.agent_workflow_store as workflow_store
        original_append_event = workflow_store._append_event

        async def fail_applied_event(*args, **kwargs):
            if kwargs.get("event_type") == "REPAIR_APPLIED":
                from fastapi import HTTPException
                raise HTTPException(status_code=503, detail="injected applied-event failure")
            return await original_append_event(*args, **kwargs)

        monkeypatch.setattr(workflow_store, "_append_event", fail_applied_event)
        failed_apply = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{rollback_id}/resume",
            headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-rollback-resume"},
            json={"expected_revision": 2},
        )
        assert failed_apply.status_code == 503
        monkeypatch.setattr(workflow_store, "_append_event", original_append_event)
        async with admin.begin() as conn:
            period_after_rollback = await conn.scalar(text("""SELECT ts.period FROM timetable_entries te
                JOIN time_slots ts ON ts.id=te.time_slot_id WHERE te.id=:entry"""), {"entry": a["entry"]})
            token_after_rollback = await conn.scalar(text("SELECT version_token FROM timetable_entries WHERE id=:entry"),
                                                    {"entry": a["entry"]})
            status_after_rollback, revision_after_rollback = (await conn.execute(text("""SELECT status,revision
                FROM agent_workflow_checkpoints WHERE workflow_id=:workflow"""), {"workflow": rollback_id})).one()
            events_after_rollback = await conn.scalar(text("SELECT count(*) FROM agent_workflow_events WHERE workflow_id=:workflow"),
                                                      {"workflow": rollback_id})
        assert (period_after_rollback, token_after_rollback) == (2, 2)
        assert (status_after_rollback, revision_after_rollback, events_after_rollback) == ("approved", 2, 2)

        concurrent_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-concurrent-create"},
        )
        assert concurrent_create.status_code == 201, concurrent_create.text
        concurrent_id = concurrent_create.json()["workflow_id"]
        concurrent_url = f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{concurrent_id}/decision"
        concurrent_results = await asyncio.gather(
            client.post(
                concurrent_url,
                headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-concurrent-approve"},
                json={"decision": "approved", "rationale": "concurrent approve", "expected_revision": 1},
            ),
            client.post(
                concurrent_url,
                headers={"Authorization": f"Bearer {token(approver2)}", "Idempotency-Key": f"{prefix}-concurrent-reject"},
                json={"decision": "rejected", "rationale": "concurrent reject", "expected_revision": 1},
            ),
        )
        assert sorted(response.status_code for response in concurrent_results) == [200, 409]

        # A new checkpoint becomes stale if its exact source timetable changes.
        stale_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-stale-create"},
        )
        assert stale_create.status_code == 201
        stale_cp = stale_create.json()
        tamper_create = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints",
            headers={**proposer_headers, "Idempotency-Key": f"{prefix}-tamper-create"},
        )
        assert tamper_create.status_code == 201
        tamper_cp = tamper_create.json()
        async with admin.begin() as conn:
            await conn.execute(text("UPDATE timetable_entries SET version_token=version_token+1 WHERE id=:entry"),
                               {"entry": a["entry"]})
        stale_decision = await client.post(
            f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{stale_cp['workflow_id']}/decision",
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-stale-version"},
            json={"decision": "approved", "rationale": "stale version test", "expected_revision": 1},
        )
        assert stale_decision.status_code == 409
        assert "Source timetable changed" in stale_decision.text

        # Database-side privileges prevent ordinary app-role mutation of the
        # append-only event and candidate-snapshot tables.
        for statement in (
            "UPDATE agent_workflow_events SET event_type='APPROVED' WHERE workflow_id=:workflow",
            "DELETE FROM agent_workflow_candidate_snapshots WHERE workflow_id=:workflow",
            "TRUNCATE agent_workflow_events",
        ):
            with pytest.raises(DBAPIError):
                async with restricted.begin() as conn:
                    await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(a["tenant"])})
                    await conn.execute(text(statement), {"workflow": workflow_id})

        # Admin-only tamper probe: bypass the append-only trigger deliberately
        # in this disposable database, and prove the API detects a broken chain.
        async with admin.begin() as conn:
            await conn.execute(text("ALTER TABLE public.agent_workflow_events DISABLE TRIGGER agent_workflow_events_immutable"))
            try:
                await conn.execute(text("UPDATE public.agent_workflow_events SET rationale='tampered' WHERE workflow_id=:workflow AND sequence=1"),
                                   {"workflow": tamper_cp["workflow_id"]})
            finally:
                await conn.execute(text("ALTER TABLE public.agent_workflow_events ENABLE TRIGGER agent_workflow_events_immutable"))
        tamper_url = f"/api/v1/agent/sessions/{a['session']}/workflow-checkpoints/{tamper_cp['workflow_id']}"
        tampered = await client.get(tamper_url, headers=proposer_headers)
        assert tampered.status_code == 200
        assert tampered.json()["audit_chain_valid"] is False
        blocked_decision = await client.post(
            f"{tamper_url}/decision",
            headers={"Authorization": f"Bearer {token(approver)}", "Idempotency-Key": f"{prefix}-tamper-decision"},
            json={"decision": "approved", "rationale": "tamper detected", "expected_revision": 1},
        )
        assert blocked_decision.status_code == 409
        assert "audit history" in blocked_decision.text.lower()

    await restricted.dispose()
    await admin.dispose()
