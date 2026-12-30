"""P06 regression tests for worker crash recovery, lease expiry fencing, duplicate delivery no-op, and idempotency replay."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.services import durable_solve_jobs as jobs
from backend.tasks import solve_job_tasks


pytestmark = [pytest.mark.no_db, pytest.mark.asyncio]


class _InMemorySolveJobSession:
    def __init__(self, job: SimpleNamespace):
        self.job = job
        self.events = []
        self.commits = 0
        self.refreshes = 0
        self.info = {"institution_id": job.institution_id}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def execute(self, statement):
        class _Result:
            def __init__(self, item):
                self._item = item
            def scalar_one_or_none(self):
                return self._item
            def scalars(self):
                class _Scalars:
                    def __init__(self, items):
                        self._items = items
                    def all(self):
                        return self._items
                return _Scalars([self._item] if self._item else [])
        stmt_text = str(statement).lower()
        if "institutions.is_active" in stmt_text:
            return _Result(True)
        return _Result(self.job)

    def add(self, event):
        self.events.append(event)

    async def commit(self):
        self.commits += 1

    async def refresh(self, _obj):
        self.refreshes += 1


@pytest.fixture
def base_job():
    now = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    return SimpleNamespace(
        id="job-p06-crash-recovery",
        institution_id=1,
        request_kind="wizard",
        idempotency_key="idemp-key-crash-recovery-1",
        status="queued",
        input_sha256="abc123inputhash",
        policy_sha256="def456policyhash",
        source_sha256="789sourcehash",
        policy_snapshot_status="CAPTURED_NOT_COMPILED",
        request_snapshot={"sections": ["II ACSE-A"], "publish_if_complete": True},
        attempt_count=0,
        max_attempts=3,
        cancel_requested=False,
        dispatch_attempts=0,
        dispatch_next_at=now,
        dispatch_lease_expires_at=None,
        dispatch_sent_at=None,
        dispatch_error=None,
        celery_task_id=None,
        lease_expires_at=None,
        started_at=None,
        completed_at=None,
        solver_run_id=None,
        committed_version_id=None,
        outcome_json=None,
        error_code=None,
        error_message=None,
        event_sequence=0,
        created_at=now,
        updated_at=now,
    )


async def test_worker_crash_lease_expiry_allows_reclaim_and_fences_stale_worker(base_job, monkeypatch):
    """Test 1: Worker A crashes mid-solve; worker B reclaims expired lease; worker A is fenced out."""
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=timezone.utc)
    session = _InMemorySolveJobSession(base_job)
    monkeypatch.setattr(jobs, "_now", lambda: now)

    # 1. Worker A claims the queued job
    worker_a_job = await jobs.claim_job(session, 1, base_job.id)
    assert worker_a_job is not None
    assert worker_a_job.status == "running"
    assert worker_a_job.attempt_count == 1
    assert worker_a_job.lease_expires_at == now + timedelta(seconds=jobs.JOB_LEASE_SECONDS)

    # 2. While worker A lease is active, another worker cannot claim it
    active_reclaim = await jobs.claim_job(session, 1, base_job.id)
    assert active_reclaim is None

    # 3. Simulate Worker A crashing (heartbeat stops) and lease expiring
    expired_time = now + timedelta(seconds=jobs.JOB_LEASE_SECONDS + 10)
    monkeypatch.setattr(jobs, "_now", lambda: expired_time)

    # 4. Worker B claims the expired job
    worker_b_job = await jobs.claim_job(session, 1, base_job.id)
    assert worker_b_job is not None
    assert worker_b_job.status == "running"
    assert worker_b_job.attempt_count == 2
    assert worker_b_job.lease_expires_at == expired_time + timedelta(seconds=jobs.JOB_LEASE_SECONDS)

    # 5. Worker A wakes up late and tries to append progress with stale attempt_count=1 -> FENCED OUT (409)
    with pytest.raises(HTTPException) as exc_stale_progress:
        await jobs.append_job_event(
            session, 1, base_job.id, "worker_a_late_progress",
            expected_attempt_count=1,
        )
    assert exc_stale_progress.value.status_code == 409
    assert "Stale solve worker attempt" in exc_stale_progress.value.detail

    # 6. Worker A tries to commit a terminal transition with stale attempt_count=1 -> FENCED OUT (409)
    with pytest.raises(HTTPException) as exc_stale_trans:
        await jobs.transition_job(
            session, 1, base_job.id, "draft",
            expected_attempt_count=1,
            committed_version_id=999,
        )
    assert exc_stale_trans.value.status_code == 409
    assert "Stale solve worker attempt" in exc_stale_trans.value.detail

    # 7. Worker B transitions successfully with current attempt_count=2
    terminal = await jobs.transition_job(
        session, 1, base_job.id, "draft",
        expected_attempt_count=2,
        committed_version_id=888,
        outcome={"status": "DRAFT", "version_id": 888},
    )
    assert terminal is not None
    assert terminal.status == "draft"
    assert terminal.committed_version_id == 888
    assert terminal.attempt_count == 2


async def test_duplicate_delivery_on_terminal_job_is_noop(base_job, monkeypatch):
    """Test 2: Re-delivery of a completed/terminal job exits as a no-op with duplicate_delivery=True."""
    now = datetime(2026, 11, 18, 12, 30, 0, tzinfo=timezone.utc)
    base_job.status = "draft"
    base_job.attempt_count = 1
    base_job.committed_version_id = 101
    base_job.completed_at = now
    base_job.outcome_json = {"status": "DRAFT", "version_id": 101}
    session = _InMemorySolveJobSession(base_job)

    monkeypatch.setattr(jobs, "_now", lambda: now)

    # 1. Direct claim on terminal job must return None
    claim_result = await jobs.claim_job(session, 1, base_job.id)
    assert claim_result is None

    # 2. Celery _execute task execution simulation on terminal job
    with patch("app.core.database.AsyncSessionLocal", return_value=session):
        exec_result = await solve_job_tasks._execute(1, base_job.id)

    assert exec_result == {
        "run_id": base_job.id,
        "status": "draft",
        "duplicate_delivery": True,
    }
    # Verify no state changes occurred
    assert base_job.status == "draft"
    assert base_job.attempt_count == 1
    assert base_job.committed_version_id == 101


async def test_cancel_during_source_verification_failure_is_terminal_cancel(base_job, monkeypatch):
    """A committed cancellation during fingerprinting takes precedence over its failure."""
    now = datetime(2026, 11, 18, 12, 30, 0, tzinfo=timezone.utc)
    session = _InMemorySolveJobSession(base_job)
    monkeypatch.setattr(jobs, "_now", lambda: now)

    async def cancel_then_reject(_db, job):
        # Simulate the API committing its cancel request while the worker awaits
        # source fingerprint verification.
        job.cancel_requested = True
        raise HTTPException(status_code=409, detail="Source changed")

    monkeypatch.setattr(jobs, "verify_source_fingerprint", cancel_then_reject)
    with patch("app.core.database.AsyncSessionLocal", return_value=session):
        result = await solve_job_tasks._execute(1, base_job.id)

    assert result == {"run_id": base_job.id, "status": "cancelled"}
    assert base_job.status == "cancelled"
    assert base_job.error_code is None
    assert session.events[-1].event_type == "cancelled"
    assert session.events[-1].payload == {"cancelled_during_source_verification": True}


async def test_idempotency_key_replay_and_conflict_verification(base_job, monkeypatch):
    """Test 3: Idempotent create_job returns existing job; mismatched payload or request_kind raises 409."""
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=timezone.utc)
    base_job.idempotency_key = "idemp-test-fixed-key"
    base_job.request_kind = "wizard"
    base_job.input_sha256 = jobs.canonical_hash(base_job.request_snapshot)
    session = _InMemorySolveJobSession(base_job)

    monkeypatch.setattr(jobs, "_now", lambda: now)
    monkeypatch.setattr(jobs, "approved_policy_references", AsyncMock(return_value=[]))
    monkeypatch.setattr(jobs, "tenant_source_fingerprint", AsyncMock(return_value="mock_source_hash"))

    # 1. Matching payload and kind -> returns existing job, created=False
    existing_job, created = await jobs.create_job(
        session,
        institution_id=1,
        request_kind="wizard",
        request_snapshot=base_job.request_snapshot,
        idempotency_key="idemp-test-fixed-key",
    )
    assert created is False
    assert existing_job.id == base_job.id

    # 2. Mismatched payload -> raises 409 Conflict
    with pytest.raises(HTTPException) as exc_payload:
        await jobs.create_job(
            session,
            institution_id=1,
            request_kind="wizard",
            request_snapshot={"sections": ["DIFFERENT SECTION"]},
            idempotency_key="idemp-test-fixed-key",
        )
    assert exc_payload.value.status_code == 409
    assert "Idempotency-Key is already bound to a different request kind or payload" in exc_payload.value.detail

    # 3. Mismatched request_kind -> raises 409 Conflict
    with pytest.raises(HTTPException) as exc_kind:
        await jobs.create_job(
            session,
            institution_id=1,
            request_kind="solve_config",
            request_snapshot=base_job.request_snapshot,
            idempotency_key="idemp-test-fixed-key",
        )
    assert exc_kind.value.status_code == 409
    assert "Idempotency-Key is already bound to a different request kind or payload" in exc_kind.value.detail


async def test_dispatch_reconciler_reclaims_stale_dispatch_lease(base_job, monkeypatch):
    """Test 4: Dispatch crash lease recovery: if broker publisher dies, dispatch lease expires and recovers."""
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=timezone.utc)
    base_job.status = "queued"
    session = _InMemorySolveJobSession(base_job)
    monkeypatch.setattr(jobs, "_now", lambda: now)

    published = []
    async def mock_publisher(job):
        published.append(job.id)

    # 1. Claim initial dispatch intent
    job_claimed, attempt = await jobs._claim_dispatch(session, 1, base_job.id)
    assert job_claimed is not None
    assert attempt == 1
    assert job_claimed.dispatch_attempts == 1
    assert job_claimed.dispatch_lease_expires_at == now + timedelta(seconds=jobs.DISPATCH_LEASE_SECONDS)

    # 2. While lease is active, a concurrent dispatch claim returns None
    busy_job, busy_attempt = await jobs._claim_dispatch(session, 1, base_job.id)
    assert busy_attempt is None

    # 3. Simulate publisher crash; lease expires
    after_lease_expiry = now + timedelta(seconds=jobs.DISPATCH_LEASE_SECONDS + 5)
    monkeypatch.setattr(jobs, "_now", lambda: after_lease_expiry)

    # 4. ensure_job_dispatched claims and recovers the dispatch
    recovered_job, warning = await jobs.ensure_job_dispatched(
        session, 1, base_job.id, sender=mock_publisher,
    )
    assert warning is None
    assert recovered_job is not None
    assert recovered_job.dispatch_attempts == 2
    assert base_job.id in published
    assert recovered_job.dispatch_sent_at == after_lease_expiry
