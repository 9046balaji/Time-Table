"""Deterministic regression for ISSUE-02: durable solve-job event sequence race on PostgreSQL."""
from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


@pytest.fixture(scope="module")
def _migrated_master_url():
    raw_url = os.environ["MASTER_TEST_POSTGRES_URL"]
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", raw_url)
    command.upgrade(cfg, "head")
    return raw_url


async def _ensure_inst(Session) -> int:
    async with Session() as s:
        await s.execute(text(
            "INSERT INTO institutions (id, name, short_name, working_days, daily_periods, period_duration_minutes, morning_start, is_active, created_at, updated_at) "
            "VALUES (1, 'Race Inst', 'RACE', '[\"MON\",\"TUE\",\"WED\",\"THU\",\"FRI\"]'::jsonb, 8, 50, '08:15:00', true, NOW(), NOW()) "
            "ON CONFLICT (id) DO NOTHING"
        ))
        await s.commit()
    return 1


async def test_immediate_worker_pickup_during_dispatch_preserves_monotonic_sequences(_migrated_master_url):
    """Simulate worker claiming and advancing event_sequence while API is inside sender()."""
    from app.models.solve_job import SolveJob, SolveJobEvent
    from app.services import durable_solve_jobs as jobs

    raw_url = os.environ["MASTER_TEST_POSTGRES_URL"]
    engine = create_async_engine(raw_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    inst_id = await _ensure_inst(Session)
    try:
        async with Session() as api_db:
            job, created = await jobs.create_job(
                api_db,
                institution_id=inst_id,
                request_kind="wizard",
                request_snapshot={"sections": [1]},
                idempotency_key=f"race-{uuid.uuid4()}",
            )
            assert created is True
            job_id = str(job.id)

            async def _racy_sender(_job: SolveJob) -> None:
                async with Session() as worker_db:
                    claimed = await jobs.claim_job(worker_db, inst_id, job_id)
                    assert claimed is not None
                    await jobs.append_job_event(
                        worker_db,
                        inst_id,
                        job_id,
                        "progress",
                        {"stage": "model_build"},
                        status="candidate",
                        expected_attempt_count=int(claimed.attempt_count),
                    )

            dispatched, warn = await jobs.ensure_job_dispatched(api_db, inst_id, job_id, sender=_racy_sender)
            assert warn is None
            assert dispatched is not None
            assert str(dispatched.status) == "candidate"

        async with Session() as verify_db:
            events = (await verify_db.execute(
                select(SolveJobEvent)
                .where(SolveJobEvent.institution_id == inst_id, SolveJobEvent.job_id == job_id)
                .order_by(SolveJobEvent.sequence)
            )).scalars().all()
            seqs = [int(e.sequence) for e in events]
            assert seqs == list(range(1, len(seqs) + 1)), f"Non-monotonic sequences: {seqs}"
            final_job = await jobs.get_job(verify_db, inst_id, job_id)
            assert final_job is not None
            assert int(final_job.event_sequence) == len(seqs)
    finally:
        await engine.dispose()


async def test_concurrent_progress_events_serialize_on_row_lock(_migrated_master_url):
    """Two concurrent sessions appending events to the same job serialize cleanly on FOR UPDATE."""
    from app.models.solve_job import SolveJobEvent
    from app.services import durable_solve_jobs as jobs

    raw_url = os.environ["MASTER_TEST_POSTGRES_URL"]
    engine = create_async_engine(raw_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    inst_id = await _ensure_inst(Session)
    try:
        async with Session() as s:
            job, _ = await jobs.create_job(
                s,
                institution_id=inst_id,
                request_kind="wizard",
                request_snapshot={"sections": [1]},
                idempotency_key=f"conc-{uuid.uuid4()}",
            )
            job_id = str(job.id)
            claimed = await jobs.claim_job(s, inst_id, job_id)
            assert claimed is not None
            attempt = int(claimed.attempt_count)

        async def _worker_step(idx: int) -> None:
            async with Session() as ws:
                await jobs.append_job_event(
                    ws, inst_id, job_id, f"step_{idx}", {"idx": idx}, expected_attempt_count=attempt
                )

        await asyncio.gather(*[_worker_step(i) for i in range(8)])

        async with Session() as verify_db:
            events = (await verify_db.execute(
                select(SolveJobEvent)
                .where(SolveJobEvent.institution_id == inst_id, SolveJobEvent.job_id == job_id)
                .order_by(SolveJobEvent.sequence)
            )).scalars().all()
            seqs = [int(e.sequence) for e in events]
            assert seqs == list(range(1, len(seqs) + 1))
            assert len(seqs) == 10
    finally:
        await engine.dispose()
