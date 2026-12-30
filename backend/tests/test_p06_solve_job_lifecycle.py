"""Focused P06 lifecycle contract tests; synthetic SQLite only, not P07 acceptance."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from app.services import durable_solve_jobs as jobs
from backend.main import app


@pytest.mark.no_db
def test_room_pending_wizard_terminal_outcome_preserves_response_contract():
    from app.api.v1.wizard_solve import _durable_wizard_outcome

    demand_report = {
        "is_complete": True,
        "total_normalized_demand": 1742,
        "total_valid_covered_periods": 1742,
        "section_details": [{"section_name": "II SYN-A", "is_complete": True}],
    }
    outcome = _durable_wizard_outcome(
        result={
            "status": "OPTIMAL",
            "is_complete": True,
            "completion_rate": 100.0,
            "unscheduled_demand": 0,
            "candidate_assignment_periods": 1742,
            "valid_demand_covered_periods": 1742,
            "excess_assignment_periods": 0,
            "unmapped_assignment_periods": 0,
            "duplicate_assignment_periods": 0,
            "demand_report": demand_report,
            "hard_violations": 0,
            "soft_violations": 0,
        },
        matrix={"is_valid": True},
        room_pending=True,
        publication_status="DRAFT",
        version_id=261,
        candidate_entries_count=1742,
        persisted_entry_count=1742,
    )

    assert outcome["status"] == "CLASS_COMPLETE_ROOM_PENDING"
    assert outcome["acceptance_profile"] == "CLASS_COMPLETE_ROOM_PENDING"
    assert outcome["room_assignment_status"] == "PENDING"
    assert outcome["class_coverage_status"] == "COMPLETE"
    assert outcome["validation_status"] == "ROOM_PENDING"
    assert outcome["publication_status"] == "DRAFT"
    assert outcome["persistence_status"] == "COMMITTED"
    assert outcome["valid_demand_covered_periods"] == 1742
    assert outcome["excess_assignment_periods"] == 0
    assert outcome["unmapped_assignment_periods"] == 0
    assert outcome["duplicate_assignment_periods"] == 0
    assert outcome["demand_report"] == demand_report
    assert outcome["constraint_matrix"] == {"is_valid": True}


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_retry_clears_previous_completion_timestamp_without_database(monkeypatch):
    previous_completion = datetime(2026, 11, 17, 10, tzinfo=timezone.utc)
    retry_completion = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)
    job = SimpleNamespace(
        id="p06-retry-timestamp", institution_id=1, status="failed",
        request_kind="solve_config", input_sha256="input", policy_sha256="policy",
        source_sha256="source", policy_snapshot_status="CAPTURED_NOT_COMPILED",
        attempt_count=1, max_attempts=3, cancel_requested=False,
        lease_expires_at=None, error_code="SOLVER_ERROR", error_message="failed",
        dispatch_attempts=1, dispatch_next_at=None, dispatch_lease_expires_at=None,
        dispatch_sent_at=None, dispatch_error=None, celery_task_id="p06-retry-timestamp",
        completed_at=previous_completion, outcome_json={"status": "FAILED_CANDIDATE"},
        solver_run_id=None, committed_version_id=None, created_at=previous_completion,
        started_at=previous_completion,
        event_sequence=0, updated_at=previous_completion,
    )

    class FakeSession:
        async def commit(self):
            pass

    session = FakeSession()
    monkeypatch.setattr(jobs, "get_job", lambda *_args, **_kwargs: _return(job))
    monkeypatch.setattr(jobs, "_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(jobs, "_now", lambda: retry_completion)

    retried = await jobs.retry_job(session, 1, job.id)
    assert retried is not None
    assert retried.status == "queued"
    assert retried.completed_at is None
    assert retried.error_code is None and retried.error_message is None
    assert retried.outcome_json is None
    assert jobs.job_payload(retried)["outcome"] is None

    completed = await jobs.transition_job(session, 1, job.id, "running")
    completed = await jobs.transition_job(session, 1, job.id, "failed")
    assert completed is not None
    assert completed.completed_at == retry_completion


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_retry_cannot_clear_an_active_dispatch_lease_without_database(monkeypatch):
    from fastapi import HTTPException

    now = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)
    lease_expiry = now + timedelta(seconds=10)
    job = SimpleNamespace(
        id="p06-retry-active-dispatch", institution_id=1, status="queued",
        dispatch_attempts=1, dispatch_lease_expires_at=lease_expiry,
        dispatch_next_at=now, dispatch_sent_at=None, dispatch_error=None,
        celery_task_id=None, lease_expires_at=None, attempt_count=0,
        max_attempts=3, cancel_requested=False,
    )

    class FakeSession:
        commits = 0

        async def commit(self):
            self.commits += 1

    session = FakeSession()

    async def get_job(_db, _institution_id, _job_id, *, for_update=False):
        assert for_update is True
        return job

    monkeypatch.setattr(jobs, "get_job", get_job)
    monkeypatch.setattr(jobs, "_now", lambda: now)

    with pytest.raises(HTTPException) as error:
        await jobs.retry_job(session, 1, job.id)

    assert error.value.status_code == 409
    assert job.status == "queued"
    assert job.dispatch_attempts == 1
    assert job.dispatch_lease_expires_at == lease_expiry
    assert session.commits == 0


@pytest.mark.no_db
@pytest.mark.asyncio
@pytest.mark.parametrize("stale_status", ["candidate", "validating"])
async def test_expired_candidate_or_validation_attempt_can_be_retried_without_database(
    monkeypatch, stale_status,
):
    now = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)
    job = SimpleNamespace(
        id=f"p06-retry-{stale_status}", institution_id=1, status=stale_status,
        attempt_count=1, max_attempts=3, cancel_requested=False,
        lease_expires_at=now - timedelta(seconds=1), error_code=None, error_message=None,
        dispatch_attempts=1, dispatch_next_at=None, dispatch_lease_expires_at=None,
        dispatch_sent_at=now, dispatch_error=None, celery_task_id="p06-worker",
        completed_at=None, event_sequence=0, updated_at=now,
    )
    events = []

    class FakeSession:
        async def commit(self):
            pass

    async def get_job(_db, _institution_id, _job_id, *, for_update=False):
        assert for_update is True
        return job

    monkeypatch.setattr(jobs, "get_job", get_job)
    monkeypatch.setattr(jobs, "_event", lambda _db, current, kind, payload: events.append((kind, payload)))
    monkeypatch.setattr(jobs, "_now", lambda: now)

    retried = await jobs.retry_job(FakeSession(), 1, job.id)
    assert retried is not None
    assert retried.status == "queued"
    assert retried.attempt_count == 1  # the next worker claim increments this fence
    assert retried.dispatch_attempts == 0
    assert retried.dispatch_next_at == now
    assert retried.completed_at is None
    assert events == [("retry_queued", {"next_attempt": 2})]


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_active_dispatch_lease_accepts_naive_timestamp_from_sqlite_or_legacy_rows(monkeypatch):
    now = datetime(2026, 11, 18, 10, tzinfo=timezone.utc)
    job = SimpleNamespace(
        id="p06-naive-dispatch-lease", status="queued",
        dispatch_lease_expires_at=datetime(2026, 11, 18, 10, 1),
        dispatch_error=None,
    )

    async def claimed_without_attempt(*_args, **_kwargs):
        return job, None

    async def must_not_send(_job):
        raise AssertionError("An active dispatch lease must prevent another publish")

    monkeypatch.setattr(jobs, "_claim_dispatch", claimed_without_attempt)
    monkeypatch.setattr(jobs, "_now", lambda: now)

    actual, warning = await jobs.ensure_job_dispatched(
        None, 1, job.id, sender=must_not_send,
    )

    assert actual is job
    assert warning is None


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_ack_loss_replay_uses_production_lifecycle_transitions_without_database(monkeypatch):
    """Exercise real dispatch/worker transitions against one in-memory job.

    This validates deterministic service state-machine behavior and duplicate
    worker no-op semantics. It does not model PostgreSQL transaction rollback,
    row-lock concurrency, or cross-process durability.
    """
    now = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    job = SimpleNamespace(
        id="p06-no-db-ack-loss", institution_id=1, status="queued",
        dispatch_attempts=0, dispatch_next_at=None, dispatch_lease_expires_at=None,
        dispatch_sent_at=None, dispatch_error=None, celery_task_id=None,
        attempt_count=0, max_attempts=3, cancel_requested=False,
        lease_expires_at=None, started_at=None, completed_at=None,
        error_code=None, error_message=None, solver_run_id=None,
        committed_version_id=None, outcome_json=None, event_sequence=1,
        updated_at=now,
    )

    class _Result:
        def scalar_one_or_none(self):
            return job

    class _InMemorySession:
        def __init__(self):
            self.events = []
            self.commits = 0

        async def execute(self, _statement):
            return _Result()

        def add(self, event):
            self.events.append(event)

        async def commit(self):
            self.commits += 1

    db = _InMemorySession()
    monkeypatch.setattr(jobs, "_now", lambda: now)
    accepted_messages = []

    async def broker_sender(current_job):
        accepted_messages.append(current_job.id)
        if len(accepted_messages) == 1:
            # Broker accepted the logical task ID, but producer saw an ACK loss.
            raise TimeoutError("synthetic broker ACK loss")

    after_ack_loss, warning = await jobs.ensure_job_dispatched(
        db, 1, job.id, sender=broker_sender,
    )
    assert warning is not None
    assert after_ack_loss is not None
    assert after_ack_loss.dispatch_attempts == 1
    assert after_ack_loss.dispatch_error == "TimeoutError"
    assert accepted_messages == [job.id]

    # Advance the durable backoff timestamp to model the retry becoming due.
    job.dispatch_next_at = now - timedelta(seconds=1)
    after_replay, warning = await jobs.ensure_job_dispatched(
        db, 1, job.id, sender=broker_sender,
    )
    assert warning is None
    assert after_replay is not None
    assert after_replay.dispatch_attempts == 2
    assert after_replay.dispatch_sent_at == now
    assert accepted_messages == [job.id, job.id]

    # Both broker deliveries carry the same logical job. The first production
    # worker claim owns the attempt; a redelivery after terminal commit is a no-op.
    worker_claim = await jobs.claim_job(db, 1, job.id)
    assert worker_claim is job
    assert worker_claim.status == "running" and worker_claim.attempt_count == 1
    terminal = await jobs.transition_job(
        db, 1, job.id, "draft", expected_attempt_count=1,
        committed_version_id=707,
        outcome={"status": "DRAFT", "persistence_status": "COMMITTED", "version_id": 707},
    )
    assert terminal is not None
    assert terminal.status == "draft"
    assert terminal.committed_version_id == 707
    assert terminal.outcome_json is not None
    assert terminal.outcome_json["persistence_status"] == "COMMITTED"

    duplicate_claim = await jobs.claim_job(db, 1, job.id)
    assert duplicate_claim is None
    assert job.status == "draft" and job.attempt_count == 1
    assert job.committed_version_id == 707
    assert [event.event_type for event in db.events] == [
        "dispatch_started", "dispatch_retry_scheduled", "dispatch_started",
        "dispatch_submitted", "running", "draft",
    ]


async def _return(value):
    return value


@pytest.mark.asyncio
async def test_job_creation_idempotency_and_replayable_cursor(async_db_session):
    db = async_db_session
    first, created = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config",
        request_snapshot={"algorithm": "CP-SAT", "scope": "ALL"},
        idempotency_key="p06-same-request",
    )
    assert created is True
    assert first.status == "queued"
    assert len(first.input_sha256) == len(first.policy_sha256) == len(first.source_sha256) == 64
    assert first.policy_snapshot_status == "CAPTURED_NOT_COMPILED"

    same, created_again = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config",
        request_snapshot={"scope": "ALL", "algorithm": "CP-SAT"},
        idempotency_key="p06-same-request",
    )
    assert created_again is False
    assert same.id == first.id

    with pytest.raises(Exception) as error:
        await jobs.create_job(
            db, institution_id=1, request_kind="solve_config",
            request_snapshot={"algorithm": "GA"}, idempotency_key="p06-same-request",
        )
    assert getattr(error.value, "status_code", None) == 409

    events = await jobs.events_after(db, 1, first.id, 0)
    assert [event.sequence for event in events] == [1]
    assert events[0].event_type == "queued"
    assert await jobs.events_after(db, 2, first.id, 0) == []


@pytest.mark.asyncio
async def test_idempotency_key_cannot_replay_a_different_request_kind(async_db_session):
    db = async_db_session
    request = {"algorithm": "CP-SAT", "scope": "ALL"}
    original, created = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config",
        request_snapshot=request, idempotency_key="p06-kind-bound-key",
    )
    assert created is True

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        await jobs.create_job(
            db, institution_id=1, request_kind="wizard",
            request_snapshot=request, idempotency_key="p06-kind-bound-key",
        )
    assert error.value.status_code == 409
    assert "request kind" in error.value.detail.lower()

    replay, replay_created = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config",
        request_snapshot=request, idempotency_key="p06-kind-bound-key",
    )
    assert replay_created is False
    assert replay.id == original.id


@pytest.mark.no_db
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("winner_kind", "winner_hash_matches", "expect_replay"),
    [("wizard", True, True), ("solve_config", False, False)],
)
async def test_concurrent_idempotency_insert_recovery_checks_kind_and_payload(
    monkeypatch, winner_kind, winner_hash_matches, expect_replay,
):
    request = {"algorithm": "CP-SAT", "scope": "ALL"}
    request_hash = jobs.canonical_hash(request)
    winner = SimpleNamespace(
        id="p06-concurrent-idempotency-winner", institution_id=1,
        request_kind=winner_kind,
        input_sha256=request_hash if winner_hash_matches else "different-payload-hash",
    )

    class FakeResult:
        def __init__(self, value):
            self.value = value

        def scalar_one_or_none(self):
            return self.value

    class FakeSession:
        def __init__(self):
            self.query_count = 0
            self.added = []

        async def execute(self, _statement):
            self.query_count += 1
            # Initial lookup misses; the recovery lookup sees the row inserted
            # by the concurrent request that won the unique-key race.
            return FakeResult(None if self.query_count == 1 else winner)

        def add(self, value):
            self.added.append(value)

        async def flush(self):
            pass

        async def commit(self):
            raise RuntimeError("simulated concurrent unique-key insert")

        async def rollback(self):
            pass

    async def no_policy_refs(_db, _institution_id):
        return []

    async def stable_fingerprint(_db, _institution_id):
        return "source-fingerprint"

    monkeypatch.setattr(jobs, "approved_policy_references", no_policy_refs)
    monkeypatch.setattr(jobs, "tenant_source_fingerprint", stable_fingerprint)

    db = FakeSession()
    if expect_replay:
        job, created = await jobs.create_job(
            db, institution_id=1, request_kind="wizard",
            request_snapshot=request, idempotency_key="p06-concurrent-key",
        )
        assert (job, created) == (winner, False)
    else:
        with pytest.raises(RuntimeError, match="simulated concurrent unique-key insert"):
            await jobs.create_job(
                db, institution_id=1, request_kind="wizard",
                request_snapshot=request, idempotency_key="p06-concurrent-key",
            )
    assert db.query_count == 2


@pytest.mark.asyncio
async def test_source_fingerprint_covers_combined_cohorts_and_institution_calendar(async_db_session):
    from app.models.combined_cohort import CombinedCohort
    from app.models.institution import Institution

    db = async_db_session
    before = await jobs.tenant_source_fingerprint(db, 1)
    db.add(CombinedCohort(
        institution_id=1,
        code="P06-FINGERPRINT-JOINT",
        primary_section_name="II P06-A",
        secondary_section_names=["II P06-B"],
        subject_code="DS",
    ))
    await db.flush()
    with_cohort = await jobs.tenant_source_fingerprint(db, 1)
    assert with_cohort != before

    institution = await db.get(Institution, 1)
    institution.working_days = ["MON", "TUE", "WED", "THU", "FRI"]
    await db.flush()
    with_calendar_change = await jobs.tenant_source_fingerprint(db, 1)
    assert with_calendar_change != with_cohort


@pytest.mark.asyncio
async def test_duplicate_delivery_claim_is_noop_and_progress_is_monotonic(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-claim",
    )
    claim = await jobs.claim_job(db, 1, job.id)
    assert claim is not None and claim.status == "running" and claim.attempt_count == 1
    assert await jobs.claim_job(db, 1, job.id) is None

    await jobs.append_job_event(db, 1, job.id, "candidate_available", {"entries": 12}, status="candidate")
    await jobs.append_job_event(db, 1, job.id, "validation_started", {"rules": 15}, status="validating")
    events = await jobs.events_after(db, 1, job.id, 1)
    assert [event.sequence for event in events] == [2, 3, 4]
    assert [event.status for event in events] == ["running", "candidate", "validating"]

    with pytest.raises(Exception) as error:
        await jobs.transition_job(db, 1, job.id, "running")
    assert getattr(error.value, "status_code", None) == 409


@pytest.mark.asyncio
async def test_cancel_before_start_and_after_commit_are_truthful(async_db_session):
    db = async_db_session
    queued, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-cancel-queued",
    )
    cancelled = await jobs.request_cancel(db, 1, queued.id)
    assert cancelled is not None
    assert cancelled.status == "cancelled"
    assert cancelled.cancel_requested is True
    assert await jobs.claim_job(db, 1, queued.id) is None

    committed, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-cancel-terminal",
    )
    await jobs.claim_job(db, 1, committed.id)
    await jobs.transition_job(db, 1, committed.id, "candidate")
    await jobs.transition_job(db, 1, committed.id, "validating")
    await jobs.transition_job(db, 1, committed.id, "draft", committed_version_id=123)
    observed = await jobs.request_cancel(db, 1, committed.id)
    assert observed is not None
    assert observed.status == "draft"
    assert observed.cancel_requested is False
    assert observed.committed_version_id == 123


@pytest.mark.asyncio
async def test_expired_worker_lease_can_be_retried_with_same_logical_id(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-worker-recovery",
    )
    await jobs.claim_job(db, 1, job.id)
    job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()

    retry = await jobs.retry_job(db, 1, job.id)
    assert retry is not None
    assert retry.id == job.id
    assert retry.status == "queued"
    claim = await jobs.claim_job(db, 1, job.id)
    assert claim is not None
    assert claim.status == "running"
    assert claim.attempt_count == 2
    assert len(await jobs.events_after(db, 1, job.id, 0)) == 4


@pytest.mark.asyncio
async def test_dispatch_intent_backoff_and_expired_dispatch_lease_recovery(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-dispatch-recovery",
    )
    calls = 0

    async def unavailable(_job):
        nonlocal calls
        calls += 1
        raise ConnectionError("synthetic broker unavailable")

    failed, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=unavailable)
    assert failed is not None
    assert warning and failed.status == "queued"
    assert failed.dispatch_attempts == 1
    assert failed.dispatch_error == "ConnectionError"
    assert failed.dispatch_next_at is not None and failed.dispatch_lease_expires_at is None

    # Backoff prevents an immediate repeated request from hammering Redis.
    still_waiting, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=unavailable)
    assert still_waiting is not None
    assert int(still_waiting.dispatch_attempts) == 1
    assert calls == 1
    assert warning is not None

    # A process that died after claiming the outbox intent is recoverable once
    # the short dispatch lease expires.
    still_waiting.dispatch_lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    still_waiting.dispatch_next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()

    async def available(_job):
        return None

    still_waiting.dispatch_lease_expires_at = datetime.now(timezone.utc) + timedelta(seconds=30)
    still_waiting.dispatch_next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()
    publishing, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=available)
    assert publishing is not None
    assert int(publishing.dispatch_attempts) == 1 and warning is None
    assert jobs.job_payload(publishing)["dispatch_status"] == "PUBLISHING"

    recovered, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=available)
    assert recovered is not None
    # The active dispatch lease prevents another sender until it expires.
    assert int(recovered.dispatch_attempts) == 1
    assert getattr(recovered, "dispatch_sent_at", None) is None
    recovered.dispatch_lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()
    recovered, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=available)
    assert recovered is not None
    assert warning is None and str(recovered.status) == "queued"
    assert int(recovered.dispatch_attempts) == 2
    assert recovered.dispatch_sent_at is not None
    assert recovered.dispatch_lease_expires_at is None and recovered.dispatch_next_at is not None
    events = await jobs.events_after(db, 1, job.id, 0)
    assert [event.event_type for event in events] == [
        "queued", "dispatch_started", "dispatch_retry_scheduled",
        "dispatch_started", "dispatch_submitted",
    ]


@pytest.mark.asyncio
async def test_dispatch_retry_limit_is_observable_and_explicit_retry_resets_it(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-dispatch-limit",
    )
    calls = 0
    warning = None

    async def unavailable(_job):
        nonlocal calls
        calls += 1
        raise ConnectionError("synthetic broker unavailable")

    for attempt in range(1, jobs.MAX_DISPATCH_ATTEMPTS + 1):
        if attempt > 1:
            assert job is not None
            job.dispatch_next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
        assert job is not None
        job, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=unavailable)
        assert job is not None
        assert job.dispatch_attempts == attempt

    assert job is not None
    assert warning and job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED"
    assert job.dispatch_next_at is None and calls == jobs.MAX_DISPATCH_ATTEMPTS
    _, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=unavailable)
    assert warning and calls == jobs.MAX_DISPATCH_ATTEMPTS

    retry = await jobs.retry_job(db, 1, job.id)
    assert retry is not None
    assert retry.status == "queued" and retry.dispatch_attempts == 0
    assert retry.dispatch_error is None and retry.dispatch_next_at is not None
    recovered, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=lambda _job: _available_noop())
    assert recovered is not None
    assert warning is None and recovered.dispatch_sent_at is not None


@pytest.mark.asyncio
async def test_published_but_unclaimed_queued_job_is_republished_after_confirmation_deadline(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db, institution_id=1, request_kind="solve_config", request_snapshot={"algorithm": "CP-SAT"},
        idempotency_key="p06-unclaimed-republish",
    )
    sends = 0

    async def sender(_job):
        nonlocal sends
        sends += 1

    first, _ = await jobs.ensure_job_dispatched(db, 1, job.id, sender=sender)
    assert first is not None
    assert sends == 1
    assert int(first.dispatch_attempts) == 1
    assert first.dispatch_sent_at is not None and first.dispatch_next_at is not None

    waiting, warning = await jobs.ensure_job_dispatched(db, 1, job.id, sender=sender)
    assert waiting is not None
    assert warning is None
    assert sends == 1
    assert int(waiting.dispatch_attempts) == 1

    waiting.dispatch_next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()
    resent, _ = await jobs.ensure_job_dispatched(db, 1, job.id, sender=sender)
    assert resent is not None
    assert sends == 2
    assert int(resent.dispatch_attempts) == 2
    assert resent.dispatch_sent_at is not None and resent.dispatch_next_at is not None


@pytest.mark.asyncio
async def test_api_poll_recovers_publish_before_ack_crash_and_worker_claim_is_idempotent(
    async_db_session, monkeypatch,
):
    """Exercise DB intent -> accepted send -> lost ack -> API poll -> worker claim.

    The async fixture is an in-memory SQLite database. The broker is represented
    by a sender that records accepted logical task IDs; no Celery/Redis service is
    contacted. Raising before `_finish_dispatch` models process loss after broker
    acceptance but before the durable acknowledgment is committed.
    """
    from sqlalchemy import select
    from app.api.v1 import solve_jobs as solve_jobs_api
    from app.models.solve_job import SolveJob

    db = async_db_session
    now = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(jobs, "_now", lambda: now)
    accepted_task_ids = []

    async def broker_sender(job):
        accepted_task_ids.append(job.id)

    monkeypatch.setattr(solve_jobs_api, "dispatch_job", broker_sender)
    finish_dispatch = jobs._finish_dispatch
    crash_once = True

    async def crash_before_ack_commit(*args, **kwargs):
        nonlocal crash_once
        if crash_once:
            crash_once = False
            raise RuntimeError("simulated API process loss before dispatch acknowledgment")
        return await finish_dispatch(*args, **kwargs)

    monkeypatch.setattr(jobs, "_finish_dispatch", crash_before_ack_commit)
    with pytest.raises(RuntimeError, match="before dispatch acknowledgment"):
        await solve_jobs_api.enqueue_solve_config(
            {"algorithm": "CP-SAT", "scope": "ALL", "timeout_seconds": 5},
            db, "p06-publish-before-ack-crash",
        )

    job = (await db.execute(select(SolveJob).where(
        SolveJob.institution_id == 1,
        SolveJob.idempotency_key == "p06-publish-before-ack-crash",
    ))).scalar_one()
    job_id = job.id
    assert accepted_task_ids == [job_id]
    assert job.status == "queued" and job.dispatch_attempts == 1
    assert job.dispatch_sent_at is None
    assert job.dispatch_lease_expires_at is not None

    # Simulate elapsed lease after the API process exited. GET polling is the
    # existing recovery trigger and republishes the same logical job ID.
    job.dispatch_lease_expires_at = now - timedelta(seconds=1)
    job.dispatch_next_at = now - timedelta(seconds=1)
    await db.commit()
    recovered = await solve_jobs_api.read_solve_job(job_id, 0, db)
    assert accepted_task_ids == [job_id, job_id]
    assert recovered["dispatch_attempts"] == 2
    assert recovered["dispatch_status"] == "SUBMITTED_WAITING_FOR_WORKER"
    assert [event["type"] for event in recovered["events"]] == [
        "queued", "dispatch_started", "dispatch_started", "dispatch_submitted",
    ]

    # Both accepted messages carry one durable ID. Only the first worker owns
    # attempt 1; redelivery after completion is a no-op.
    claimed = await jobs.claim_job(db, 1, job_id)
    assert claimed is not None and claimed.attempt_count == 1
    assert await jobs.claim_job(db, 1, job_id) is None
    terminal = await jobs.transition_job(
        db, 1, job_id, "draft", expected_attempt_count=1,
        committed_version_id=909,
        outcome={"persistence_status": "COMMITTED", "version_id": 909},
    )
    assert terminal is not None
    assert terminal.status == "draft" and terminal.committed_version_id == 909
    assert await jobs.claim_job(db, 1, job_id) is None


@pytest.mark.asyncio
async def test_dispatch_job_publishes_through_explicit_celery_app(monkeypatch):
    from types import SimpleNamespace

    from app.core.config import settings
    from celery import Celery
    from backend.tasks.solve_job_tasks import execute_durable_solve_job
    from urllib.parse import urlsplit

    calls = []
    configured_broker = "redis://127.0.0.1:16379/0"
    monkeypatch.setattr(settings, "REDIS_URL", configured_broker)

    def capture_send_task(publisher, name, **options):
        connection = options.pop("connection")
        broker = f"{connection.hostname}:{connection.port}/{connection.virtual_host.lstrip('/')}"
        calls.append((name, options, broker, settings.REDIS_URL))

    monkeypatch.setattr(Celery, "send_task", capture_send_task)
    job = SimpleNamespace(institution_id=41, id="p06-explicit-app-task")

    await jobs.dispatch_job(job)

    assert calls == [(
        execute_durable_solve_job.name,
        {
            "kwargs": {"institution_id": 41, "job_id": "p06-explicit-app-task"},
            "task_id": "p06-explicit-app-task",
            "ignore_result": True,
            "retry": False,
        },
        "127.0.0.1:16379/0",
        configured_broker,
    )]


async def _available_noop():
    return None


def test_authenticated_api_queues_and_replays_status(monkeypatch):
    from fastapi import HTTPException

    async def no_dispatch(_job):
        return None

    monkeypatch.setattr(jobs, "dispatch_job", no_dispatch)
    from app.api.v1 import solve_jobs as solve_jobs_api
    monkeypatch.setattr(solve_jobs_api, "dispatch_job", no_dispatch)

    readiness_calls = 0

    async def ready(_db, _institution_id, _config):
        nonlocal readiness_calls
        readiness_calls += 1
        if readiness_calls > 1:
            raise HTTPException(status_code=409, detail="Readiness changed after the first request")
        return None

    monkeypatch.setattr(solve_jobs_api, "_require_solve_config_readiness", ready)
    client = TestClient(app)
    response = client.post(
        "/api/v1/solve/jobs",
        headers={"Idempotency-Key": "p06-api-key"},
        json={"algorithm": "CP-SAT", "scope": "ALL", "timeout_seconds": 5,
              "academic_year_id": 2026, "shift_code": "REGULAR"},
    )
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["status"] == "queued"
    assert queued["created"] is True
    assert queued["dispatch_status"] == "SUBMITTED_WAITING_FOR_WORKER"
    status_response = client.get(f"/api/v1/solve/jobs/{queued['run_id']}?after_sequence=0")
    assert status_response.status_code == 200, status_response.text
    state = status_response.json()
    assert state["run_id"] == queued["run_id"]
    assert [event["sequence"] for event in state["events"]] == [1, 2, 3]
    assert [event["type"] for event in state["events"]] == [
        "queued", "dispatch_started", "dispatch_submitted",
    ]
    assert state["dispatch_sent_at"] is not None
    assert state["dispatch_status"] == "SUBMITTED_WAITING_FOR_WORKER"
    recent_response = client.get("/api/v1/solve/jobs/recent?limit=6")
    assert recent_response.status_code == 200, recent_response.text
    recent = recent_response.json()
    assert recent["returned"] == len(recent["items"])
    matching = next(item for item in recent["items"] if item["run_id"] == queued["run_id"])
    assert matching["status"] == "queued"
    assert matching["dispatch_status"] == "SUBMITTED_WAITING_FOR_WORKER"
    assert "request_snapshot" not in matching and "outcome" not in matching
    repeated = client.post(
        "/api/v1/solve/jobs",
        headers={"Idempotency-Key": "p06-api-key"},
        json={"scope": "ALL", "timeout_seconds": 5, "algorithm": "CP-SAT",
              "academic_year_id": 2026, "shift_code": "REGULAR"},
    )
    assert repeated.status_code == 202
    assert repeated.json()["run_id"] == queued["run_id"]
    assert repeated.json()["created"] is False
    assert readiness_calls == 1

    changed_payload = client.post(
        "/api/v1/solve/jobs",
        headers={"Idempotency-Key": "p06-api-key"},
        json={"algorithm": "CP-SAT", "scope": "ALL", "timeout_seconds": 6,
              "academic_year_id": 2026, "shift_code": "REGULAR"},
    )
    assert changed_payload.status_code == 409
    assert readiness_calls == 1


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_wizard_idempotent_replay_skips_changed_readiness(monkeypatch):
    from app.api.v1 import solve_jobs as solve_jobs_api
    from app.services.durable_solve_jobs import canonical_hash

    snapshot = {"sections": ["II CSE-A"], "institution_id": 91}
    existing = SimpleNamespace(
        id="p06-wizard-replay", institution_id=91, request_kind="wizard",
        input_sha256=canonical_hash(snapshot), source_sha256="source", status="queued",
    )

    class Result:
        def scalar_one_or_none(self):
            return existing

    class FakeDB:
        info = {"institution_id": 91}

        async def execute(self, _statement):
            return Result()

    async def readiness_must_not_run(*_args, **_kwargs):
        raise AssertionError("matching idempotency replay must precede mutable readiness")

    async def create_replay(_db, **kwargs):
        assert kwargs["request_snapshot"] == snapshot
        return existing, False

    async def no_dispatch(_db, _institution_id, job_id, *, sender=None):
        assert job_id == existing.id
        return existing, None

    monkeypatch.setattr(solve_jobs_api, "_require_wizard_readiness", readiness_must_not_run)
    monkeypatch.setattr(solve_jobs_api, "create_job", create_replay)
    monkeypatch.setattr(solve_jobs_api, "ensure_job_dispatched", no_dispatch)
    monkeypatch.setattr(solve_jobs_api, "job_payload", lambda _job: {"run_id": existing.id, "status": "queued"})

    class Request:
        def model_dump(self, *, mode):
            assert mode == "json"
            return {"sections": ["II CSE-A"]}

    result = await solve_jobs_api.enqueue_wizard_job(Request(), FakeDB(), "p06-wizard-key")
    assert result["run_id"] == existing.id
    assert result["created"] is False


def test_sqlite_legacy_wizard_fallback_keeps_http_200(monkeypatch):
    from app.api.v1 import wizard_solve

    async def fake_inline(_request, **_kwargs):
        return {"status": "FAILED", "persistence_status": "NOT_ATTEMPTED"}

    monkeypatch.setattr(wizard_solve, "execute_wizard_generation", fake_inline)
    response = TestClient(app).post("/api/v1/solve/generate-from-wizard", json={"sections": ["II AIML-A"]})
    assert response.status_code == 200
    assert response.json()["status"] == "FAILED"

