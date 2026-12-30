"""P18 synthetic worker-loss recovery and stale-attempt fencing tests."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.services import durable_solve_jobs as jobs


@pytest.mark.asyncio
async def test_expired_worker_attempt_cannot_renew_transition_or_pass_commit_gate(async_db_session):
    db = async_db_session
    job, _ = await jobs.create_job(
        db,
        institution_id=1,
        request_kind="solve_config",
        request_snapshot={"algorithm": "CP-SAT", "scope": "ALL"},
        idempotency_key="p18-stale-attempt-fencing",
    )

    attempt_one = await jobs.claim_job(db, 1, job.id)
    assert attempt_one is not None
    assert int(attempt_one.attempt_count) == 1
    setattr(attempt_one, "lease_expires_at", datetime.now(timezone.utc) - timedelta(seconds=1))
    await db.commit()

    await jobs.retry_job(db, 1, job.id)
    attempt_two = await jobs.claim_job(db, 1, job.id)
    assert attempt_two is not None
    assert int(attempt_two.attempt_count) == 2
    current_lease = attempt_two.lease_expires_at
    current_event_sequence = attempt_two.event_sequence

    # The worker-loss recovery path reuses the logical job ID, but an older
    # worker's lease renewal, lifecycle write, and persistence gate are fenced.
    assert await jobs.renew_job_lease(db, 1, job.id, expected_attempt_count=1) is False
    await db.refresh(attempt_two)
    assert attempt_two.lease_expires_at.replace(tzinfo=timezone.utc) == current_lease.replace(tzinfo=timezone.utc)
    with pytest.raises(HTTPException) as stale_transition:
        await jobs.transition_job(
            db, 1, job.id, "failed", expected_attempt_count=1,
        )
    assert stale_transition.value.status_code == 409
    with pytest.raises(HTTPException) as stale_progress:
        await jobs.append_job_event(
            db, 1, job.id, "stale_progress", expected_attempt_count=1,
        )
    assert stale_progress.value.status_code == 409
    with pytest.raises(HTTPException) as stale_commit:
        jobs.assert_current_attempt(
            attempt_two, 1, allowed_states={"running", "candidate", "validating"},
        )
    assert stale_commit.value.status_code == 409
    await db.refresh(attempt_two)
    assert attempt_two.status == "running"
    assert attempt_two.event_sequence == current_event_sequence

    # The recovered attempt remains live and can renew and make the terminal
    # transition that the stale worker was denied.
    assert await jobs.renew_job_lease(db, 1, job.id, expected_attempt_count=2) is True
    await jobs.transition_job(
        db, 1, job.id, "failed", expected_attempt_count=2,
        error_code="SYNTHETIC_FAILURE", error_message="synthetic recovery fixture",
    )
    await db.refresh(attempt_two)
    assert attempt_two.status == "failed"
    assert attempt_two.attempt_count == 2


@pytest.mark.integration
def test_p18_dr_drill_refuses_production_database_port():
    """P18 DR drill must strictly refuse to touch live production on port 5432."""
    from scripts.p18_disaster_recovery_drill import validate_target_url

    with pytest.raises(ValueError, match="DISASTER RECOVERY DRILL REFUSED: Target port 5432"):
        validate_target_url("postgresql://vfstr:secret@127.0.0.1:5432/timetable_db")

    with pytest.raises(ValueError, match="DISASTER RECOVERY DRILL REFUSED: Target port 5432"):
        validate_target_url("postgresql://postgres:secret@localhost:5432/production_db")


@pytest.mark.integration
def test_p18_synthetic_dr_drill_rehearsal():
    """P18 DR drill rehearsal across all 15 tables must verify 100% parity, 0s RPO, <5s RTO."""
    from scripts.p18_disaster_recovery_drill import run_synthetic_dr_drill

    result = run_synthetic_dr_drill()
    assert result["status"] == "PASS"
    assert result["rpo_seconds"] == 0.0
    assert result["rto_seconds"] < 5.0
    assert result["parity_verified"] is True
    assert result["table_count"] == 15

