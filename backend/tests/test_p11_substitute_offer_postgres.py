"""P11 offer/outbox RLS and mutation acceptance on disposable PostgreSQL."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.models.agent import AgentSession
from app.models.faculty import Faculty
from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox
from app.models.timetable import TimetableEntry
from app.services.substitute_offer_service import (
    authorize_retry,
    create_offer,
    deliver_outbox,
    queue_callback_response,
)

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _test_db_url() -> tuple[str, URL]:
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P11 offers require the automatic router's disposable PostgreSQL lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P11 offers may only use the labelled disposable master database"
    return raw, parsed


async def _seed_minimal_tenant(conn, prefix: str) -> dict[str, int]:
    path = Path(__file__).with_name("test_p11_occ_postgres.py")
    spec = importlib.util.spec_from_file_location("p11_offer_seed", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return await module._seed_minimal_tenant(conn, prefix)


async def test_p11_durable_offer_outbox_hmac_rls_and_operator_retry(monkeypatch):
    raw, parsed = _test_db_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw)
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID", "p11-test-v1")
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {
        "p11-test-v1": "disposable-postgres-synthetic-hmac-key-at-least-32-bytes",
    })
    await asyncio.to_thread(command.upgrade, config, "head")

    admin = create_async_engine(raw)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    factory = async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)
    prefix = f"P11O{uuid.uuid4().hex[:8]}"
    offer_id = candidate_id = foreign_tenant_id = None
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                          "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                          "timetable_entry_faculty", "agent_sessions"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            fixture = await _seed_minimal_tenant(conn, prefix)
            foreign = await _seed_minimal_tenant(conn, f"{prefix}B")
            foreign_tenant_id = foreign["tenant"]
            candidate_id = (await conn.execute(text("""INSERT INTO faculty
                (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,
                 max_daily_classes,is_external,phone,created_at,updated_at)
                SELECT :tenant,dept_id,:employee,:name,'Assistant Professor',0,16,5,false,
                       '+919876543210',now(),now() FROM faculty WHERE institution_id=:tenant
                ORDER BY id LIMIT 1 RETURNING id"""), {
                    "tenant": fixture["tenant"], "employee": f"{prefix}C", "name": f"P11 Candidate {prefix}",
                })).scalar_one()

        async with factory() as db:
            db.info["institution_id"] = fixture["tenant"]
            entry = (await db.execute(select(TimetableEntry).where(
                TimetableEntry.institution_id == fixture["tenant"],
                TimetableEntry.id == fixture["entry_1"],
            ))).scalar_one()
            absent_id = int(entry.faculty_ids[0])
            absent = (await db.execute(select(Faculty).where(
                Faculty.institution_id == fixture["tenant"], Faculty.id == absent_id,
            ))).scalar_one()
            candidate = (await db.execute(select(Faculty).where(
                Faculty.institution_id == fixture["tenant"], Faculty.id == candidate_id,
            ))).scalar_one()
            session = AgentSession(institution_id=fixture["tenant"], goal=f"P11 offer {prefix}", status="active")
            db.add(session)
            await db.flush()
            snapshot = {
                "institution_id": fixture["tenant"],
                "version_id": int(entry.timetable_version_id),
                "entry_id": int(entry.id),
                "section_id": int(entry.section_id),
                "subject_id": int(entry.subject_id) if entry.subject_id is not None else None,
                "room_id": int(entry.room_id) if entry.room_id is not None else None,
                "time_slot_id": int(entry.time_slot_id),
                "faculty_ids": list(entry.faculty_ids or []),
                "span_periods": int(entry.span_periods or 1),
                "version_token": int(entry.version_token or 1),
            }
            digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
            offer, outbox, token = await create_offer(
                db,
                institution_id=fixture["tenant"],
                version_id=int(entry.timetable_version_id),
                entry_id=int(entry.id),
                session_id=int(session.id),
                original_faculty_id=absent_id,
                candidate_faculty_id=int(candidate.id),
                recipient_phone=str(candidate.phone),
                original_faculty_name=absent.name,
                candidate_name=candidate.name,
                reason="Synthetic PostgreSQL acceptance",
                slot_snapshot={"day": "MON", "period": 1, "subject": "P11 synthetic"},
                candidate_queue=[],
                source_version_token=int(entry.version_token or 1),
                source_snapshot_sha256=digest,
                idempotency_key=f"{prefix}-offer-1",
            )
            offer_id = int(offer.id)
            await db.commit()
            assert token.startswith("V1.P11-TEST-V1.")
            assert token != offer.token_digest and len(offer.token_digest) == 64
            assert outbox.status == "PENDING"

        class SyntheticGateway:
            async def send_substitute_request(self, **kwargs):
                assert kwargs["callback_token"].startswith("V1.P11-TEST-V1.")
                assert kwargs["to_phone"] == "+919876543210"
                return {"status": "DELIVERY_UNCERTAIN", "error": "synthetic timeout"}

        import app.services.notification_gateway as gateway
        monkeypatch.setattr(gateway, "get_notification_gateway", lambda: SyntheticGateway())
        async with factory() as db:
            db.info["institution_id"] = fixture["tenant"]
            ambiguous = await deliver_outbox(db, fixture["tenant"], int(outbox.id))
            assert ambiguous["status"] == "AMBIGUOUS"
            with pytest.raises(ValueError, match="confirmation that the provider did not deliver"):
                await authorize_retry(db, fixture["tenant"], int(outbox.id),
                                      confirmed_not_delivered=False, reason="Uncertain provider outcome")
            retry = await authorize_retry(db, fixture["tenant"], int(outbox.id),
                                          confirmed_not_delivered=True,
                                          reason="Synthetic provider confirmed non-delivery")
            assert retry.status == "RETRY"
            queued = await queue_callback_response(
                db, token=token, sender_phone="+919876543210", action="REJECT",
            )
            assert queued["status"] == "RESPONSE_QUEUED"

        async with factory() as foreign_db:
            foreign_db.info["institution_id"] = foreign_tenant_id
            assert (await foreign_db.execute(select(SubstituteOffer.id).where(
                SubstituteOffer.id == offer_id,
            ))).scalar_one_or_none() is None
            assert (await foreign_db.execute(select(SubstituteOfferOutbox.id).where(
                SubstituteOfferOutbox.offer_id == offer_id,
            ))).scalar_one_or_none() is None

        async with factory() as own_db:
            own_db.info["institution_id"] = fixture["tenant"]
            loaded = (await own_db.execute(select(SubstituteOffer).where(SubstituteOffer.id == offer_id))).scalar_one()
            assert str(loaded.status) == "RESPONSE_QUEUED"
            issued_digest = loaded.token_digest
            loaded.token_digest = "F" * 64
            with pytest.raises(DBAPIError):
                await own_db.commit()
            await own_db.rollback()
            loaded = (await own_db.execute(select(SubstituteOffer).where(SubstituteOffer.id == offer_id))).scalar_one()
            assert loaded.token_digest == issued_digest
            with pytest.raises(DBAPIError):
                await own_db.execute(text("DELETE FROM substitute_offers WHERE id=:id"), {"id": offer_id})
                await own_db.commit()
            await own_db.rollback()
    finally:
        await restricted.dispose()
        await admin.dispose()
