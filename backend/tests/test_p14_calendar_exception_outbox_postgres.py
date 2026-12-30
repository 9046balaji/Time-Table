"""P14 durable exception outbox checks on the routed disposable PostgreSQL DB."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.models.calendar_exception import (
    CalendarEventSeries, CalendarOccurrenceMutation, CalendarExceptionOutbox,
)
from app.models.timetable import TimetableVersion
from app.models.user import User
from app.services.calendar_sync_service import (
    CalendarExceptionContractUnavailable, CalendarSyncService,
)
from app.services.calendar_publication_service import (
    CalendarPublicationUnavailable, approve_and_provision_calendar_series,
)
from app.schemas.calendar_exception import OccurrenceMutationDecision, OccurrenceMutationProposal
from app.services.calendar_mutation_service import (
    CalendarMutationUnavailable, submit_occurrence_mutation, decide_occurrence_mutation,
)

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _test_db_url() -> str:
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P14 requires the automatic router's disposable master PostgreSQL lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P14 may only use the labelled disposable master database"
    return raw


async def _seed_base(conn, prefix: str) -> dict[str, int]:
    # Reuse the repository's established minimum tenant/timetable fixture.
    module_path = Path(__file__).with_name("test_p11_occ_postgres.py")
    spec = importlib.util.spec_from_file_location("p11_fixture_for_p14", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return await module._seed_minimal_tenant(conn, prefix)


async def test_p14_outbox_approval_sequence_replay_retry_and_tenant_isolation(monkeypatch):
    url = _test_db_url()
    parsed = make_url(url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    await asyncio.to_thread(command.upgrade, config, "head")

    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    prefix = f"P14{uuid.uuid4().hex[:7]}"
    async with engine.begin() as conn:
        for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                      "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                      "timetable_entry_faculty"):
            await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(
                f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
            ))
        fixture = await _seed_base(conn, prefix)
    # P04 fixture is one canonical session bound to two sections and two
    # periods; it must provision exactly one recurring event series.
    fixture_module_path = Path(__file__).with_name("test_p04_session_contract.py")
    fixture_spec = importlib.util.spec_from_file_location("p04_fixture_for_p14", fixture_module_path)
    fixture_module = importlib.util.module_from_spec(fixture_spec)
    assert fixture_spec and fixture_spec.loader
    fixture_spec.loader.exec_module(fixture_module)
    snapshot = fixture_module.make_bridge_fixture()[-1]
    calendar = snapshot.calendar.model_copy(update={"institution_id": fixture["tenant"]})
    sessions = tuple(item.model_copy(update={"institution_id": fixture["tenant"]}) for item in snapshot.sessions)
    snapshot = snapshot.model_copy(update={"calendar": calendar, "sessions": sessions, "content_sha256": ""})
    from app.services.session_compatibility_bridge import snapshot_digest
    snapshot = snapshot.model_copy(update={"content_sha256": snapshot_digest(snapshot)})
    monday = date(2026, 11, 18)  # Wednesday, fixture's recurring day
    zone = ZoneInfo("Asia/Kolkata")
    series_id = mutation_id = None
    async with factory() as db:
        db.info["institution_id"] = fixture["tenant"]
        source_version_id = fixture["version"]
        academic_year_id = await db.scalar(select(TimetableVersion.academic_year_id).where(
            TimetableVersion.id == source_version_id,
        ))
        await db.execute(TimetableVersion.__table__.update().where(
            TimetableVersion.id == source_version_id,
        ).values(is_current=False))
        await db.commit()
        version_id = (await db.execute(text("""INSERT INTO timetable_versions
            (institution_id,academic_year_id,version_label,valid_from,is_current,source,notes,
             period_config_snapshot,constraint_config_snapshot,session_contract_snapshot,created_at,updated_at)
            VALUES (:tenant,:year,:label,'2026-01-01',false,'MANUAL','Synthetic approved P14 snapshot',
             NULL,NULL,CAST(:snapshot AS jsonb),now(),now()) RETURNING id"""), {
                "tenant": fixture["tenant"], "year": academic_year_id,
                "label": f"{prefix}-CANONICAL", "snapshot": json.dumps(snapshot.model_dump(mode="json")),
            })).scalar_one()
        await db.execute(text("""INSERT INTO timetable_entries
            (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
             entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,created_at,updated_at)
            SELECT institution_id,:new_version,section_id,subject_id,room_id,time_slot_id,faculty_ids,
             entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,now(),now()
            FROM timetable_entries WHERE institution_id=:tenant AND timetable_version_id=:old_version"""), {
                "new_version": version_id, "tenant": fixture["tenant"], "old_version": source_version_id,
            })
        await db.commit()
        fixture["version"] = version_id
        await db.execute(TimetableVersion.__table__.update().where(
            TimetableVersion.id == fixture["version"],
        ).values(is_current=False))
        await db.commit()
        with pytest.raises(CalendarPublicationUnavailable, match="Draft timetable versions"):
            await approve_and_provision_calendar_series(
                db, version_id=fixture["version"], approver_id=1,
                approval_ref=f"{prefix}-PUBLISH-APPROVAL", provenance="synthetic committee approval",
            )
        await db.execute(TimetableVersion.__table__.update().where(TimetableVersion.id == fixture["version"]).values(is_current=True))
        await db.commit()
        publication = await approve_and_provision_calendar_series(
            db, version_id=fixture["version"], approver_id=1,
            approval_ref=f"{prefix}-PUBLISH-APPROVAL", provenance="synthetic committee approval",
        )
        assert publication["series_count"] == 1 and publication["series_created"] == 1
        replay_publication = await approve_and_provision_calendar_series(
            db, version_id=fixture["version"], approver_id=2,
            approval_ref=f"{prefix}-PUBLISH-APPROVAL", provenance="synthetic committee approval",
        )
        assert replay_publication["approval_id"] == publication["approval_id"]
        assert replay_publication["series_created"] == 0
        series = (await db.execute(select(CalendarEventSeries).where(
            CalendarEventSeries.institution_id == fixture["tenant"],
            CalendarEventSeries.version_id == fixture["version"],
            CalendarEventSeries.teaching_session_id == "teach-42",
        ))).scalar_one()
        assert series.uid == "teach-42@synthetic-irregular.timetable.local"
        assert series.weekdays_iso == "3" and series.local_start_time == "08:00:00"
        assert series.local_end_time == "10:00:00"
        series_id = series.id
        proposer = User(institution_id=fixture["tenant"], email=f"{prefix.lower()}-proposer@example.test",
                        password_hash="synthetic", role="ADMIN", is_active=True)
        approver = User(institution_id=fixture["tenant"], email=f"{prefix.lower()}-approver@example.test",
                        password_hash="synthetic", role="ADMIN", is_active=True)
        db.add_all([proposer, approver])
        await db.flush()
        proposer_claims = {"sub": proposer.email, "role": "ADMIN"}
        approver_claims = {"sub": approver.email, "role": "ADMIN"}
        occurrence = datetime.combine(monday, time(8), tzinfo=zone)
        proposal = OccurrenceMutationProposal(
            occurrence_start=occurrence,
            replacement_start=datetime.combine(monday, time(9), tzinfo=zone),
            replacement_end=datetime.combine(monday, time(11), tzinfo=zone),
            summary="Approved timetable change", room="P14-ROOM", faculty="P14-FACULTY",
            reason="Synthetic room maintenance scenario",
        )
        pending = await submit_occurrence_mutation(
            db, claims=proposer_claims, series_id=series_id, payload=proposal,
            idempotency_key=f"{prefix}-IDEMPOTENCY",
        )
        mutation_id = pending["mutation_id"]
        assert pending["status"] == "PENDING"
        replayed = await submit_occurrence_mutation(
            db, claims=proposer_claims, series_id=series_id, payload=proposal,
            idempotency_key=f"{prefix}-IDEMPOTENCY",
        )
        assert replayed["mutation_id"] == mutation_id and replayed["replayed"] is True
        with pytest.raises(CalendarExceptionContractUnavailable, match="no persisted approval evidence"):
            await CalendarSyncService.create_approved_occurrence_exception(db, mutation_id)
        with pytest.raises(CalendarMutationUnavailable, match="cannot approve or reject their own"):
            await decide_occurrence_mutation(
                db, claims=proposer_claims, mutation_id=mutation_id,
                payload=OccurrenceMutationDecision(
                    decision="APPROVED", expected_revision=1, reference="self", provenance="synthetic",
                ), idempotency_key=f"{prefix}-SELF-DECISION",
            )
        approved = await decide_occurrence_mutation(
            db, claims=approver_claims, mutation_id=mutation_id,
            payload=OccurrenceMutationDecision(
                decision="APPROVED", expected_revision=1,
                reference=f"{prefix}-CHANGE-APPROVAL", provenance="synthetic committee approval",
            ), idempotency_key=f"{prefix}-DECISION-IDEMPOTENCY",
        )
        assert approved["status"] == "APPROVED" and approved["revision"] == 2

    async def render_once() -> str:
        async with factory() as db:
            db.info["institution_id"] = fixture["tenant"]
            return await CalendarSyncService.create_approved_occurrence_exception(
                db, mutation_id, expected_series_id=series_id,
            )

    first, replay = await asyncio.gather(render_once(), render_once())
    assert first == replay
    assert first.count("BEGIN:VEVENT") == 1 and "RRULE:" not in first
    assert "UID:teach-42@synthetic-irregular.timetable.local" in first
    assert "SEQUENCE:1\r\n" in first
    assert "RECURRENCE-ID;TZID=Asia/Kolkata:20261118T080000" in first
    assert "DTSTART;TZID=Asia/Kolkata:20261118T090000" in first
    assert "DTEND;TZID=Asia/Kolkata:20261118T110000" in first

    async with factory() as db:
        db.info["institution_id"] = fixture["tenant"]
        assert await db.scalar(select(func.count()).select_from(CalendarExceptionOutbox).where(
            CalendarExceptionOutbox.mutation_id == mutation_id,
        )) == 1
        assert await db.scalar(select(CalendarEventSeries.sequence).where(CalendarEventSeries.id == series_id)) == 1
        outbox = (await db.execute(select(CalendarExceptionOutbox).where(
            CalendarExceptionOutbox.mutation_id == mutation_id,
        ))).scalar_one()
        assert outbox.status == "PENDING" and outbox.attempts == 0
        from hashlib import sha256
        assert outbox.payload_digest == sha256(first.encode("utf-8")).hexdigest()
        assert await CalendarSyncService.mark_exception_outbox_retry(
            db, outbox.id, "synthetic no-provider retry", datetime.now(timezone.utc) + timedelta(minutes=1),
        )
        await db.refresh(outbox)
        assert outbox.status == "RETRY" and outbox.attempts == 1

    async with factory() as other_tenant:
        other_tenant.info["institution_id"] = fixture["tenant"] + 100000
        with pytest.raises(CalendarExceptionContractUnavailable, match="not found in this tenant"):
            await CalendarSyncService.create_approved_occurrence_exception(other_tenant, mutation_id)

    # An unapproved change is rejected without changing the series sequence or
    # creating an outbox item. This exercises the service's fail-closed gate.
    async with factory() as db:
        db.info["institution_id"] = fixture["tenant"]
        pending = CalendarOccurrenceMutation(
            institution_id=fixture["tenant"], series_id=series_id,
            occurrence_start=datetime.combine(monday + timedelta(days=7), time(8), tzinfo=zone),
            replacement_start=datetime.combine(monday + timedelta(days=7), time(9), tzinfo=zone),
            replacement_end=datetime.combine(monday + timedelta(days=7), time(10), tzinfo=zone),
            summary="Not approved", room="P14-ROOM", faculty="P14-FACULTY",
            proposed_by=proposer.id, proposal_reason="synthetic pending",
            proposal_sha256="0" * 64, status="PENDING", revision=1,
            idempotency_key=f"{prefix}-PENDING",
        )
        db.add(pending)
        await db.commit()
        with pytest.raises(CalendarExceptionContractUnavailable, match="no persisted approval evidence"):
            await CalendarSyncService.create_approved_occurrence_exception(db, pending.id)
        assert await db.scalar(select(CalendarEventSeries.sequence).where(CalendarEventSeries.id == series_id)) == 1

    await engine.dispose()
