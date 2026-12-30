from functools import wraps
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from backend.tasks.celery_app import celery_app


# Keep a worker claim alive for slightly longer than Celery's hard task limit.
# A broker duplicate must not start a second solver while the original worker
# can still be executing; a row left behind by a killed worker becomes
# reclaimable after this bounded interval.
EXAM_RUN_LEASE_SECONDS = 180


def _tenant_scoped_exam_task(fn):
    @wraps(fn)
    def wrapped(options):
        from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
        institution_id = options.get("institution_id")
        token = set_current_institution_id(institution_id)
        try:
            return fn(options)
        finally:
            reset_current_institution_id(token)
    return wrapped


@celery_app.task(name="run_exam_task", time_limit=150, soft_time_limit=140, acks_late=True, reject_on_worker_lost=True)
@_tenant_scoped_exam_task
def run_exam_task(options):
    # Each worker invocation owns its event loop and DB pool.
    async def run():
        from app.core.config import settings
        from app.services.exam_scheduler_agent import ExamSchedulerAgent
        institution_id = options.get("institution_id")
        if not isinstance(institution_id, int) or institution_id < 1:
            raise ValueError("Exam task requires an authenticated institution membership")
        engine = create_async_engine(settings.DATABASE_URL)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                db.info["institution_id"] = institution_id
                from sqlalchemy import select
                from app.models.solver_run import SolverRun
                run_record = (await db.execute(select(SolverRun).where(
                    SolverRun.institution_id == institution_id,
                    SolverRun.algorithm == "CP-SAT-EXAM",
                    SolverRun.celery_job_id == run_exam_task.request.id,
                ).with_for_update())).scalar_one_or_none()
                if run_record is None:
                    # Backward-compatible fallback for trusted internal calls
                    # that were not created through the HTTP enqueue route.
                    run_record = SolverRun(
                        institution_id=institution_id, algorithm="CP-SAT-EXAM",
                        status="pending", celery_job_id=run_exam_task.request.id,
                        config={k: v for k, v in options.items() if k != "exam_inputs"},
                        scope_json={"sections": options.get("target_sections", [])},
                    )
                    db.add(run_record)
                elif run_record.status == "cancelled":
                    # The cancellation endpoint and this worker claim use the
                    # same row lock. A message delivered after cancellation
                    # must return without calling the exam solver.
                    return {"status": "CANCELLED", "solver_run_id": run_record.id}
                elif run_record.status in {"completed", "failed"}:
                    # With acks_late/reject_on_worker_lost, a broker can
                    # redeliver after the durable result committed but before
                    # the original worker ACK reached the broker. Terminal
                    # rows are the idempotency fence for that duplicate.
                    return {
                        "status": str(run_record.status).upper(),
                        "solver_run_id": run_record.id,
                        "duplicate_delivery": True,
                    }
                elif run_record.status == "running":
                    started_at = run_record.started_at
                    now = datetime.now(timezone.utc)
                    if started_at is None:
                        # Legacy/incomplete RUNNING rows have no trustworthy
                        # age. Start a full recovery window instead of treating
                        # them as claimable and launching a second solver.
                        started_at = now
                        run_record.started_at = started_at
                        await db.commit()
                    elif started_at.tzinfo is None:
                        started_at = started_at.replace(tzinfo=timezone.utc)
                    age_seconds = (now - started_at).total_seconds()
                    if age_seconds < EXAM_RUN_LEASE_SECONDS:
                        # Keep the live worker fenced, but schedule a bounded
                        # recheck. Celery may redeliver a killed worker's
                        # unacked message immediately; simply ACKing this
                        # delivery would strand the RUNNING row.
                        delay = max(1, int(EXAM_RUN_LEASE_SECONDS - age_seconds) + 1)
                        run_exam_task.apply_async(
                            args=[options], task_id=run_exam_task.request.id,
                            countdown=delay,
                        )
                        return {
                            "status": "RUNNING",
                            "solver_run_id": run_record.id,
                            "duplicate_delivery": True,
                        }
                run_record.status = "running"
                run_record.started_at = datetime.now(timezone.utc)
                run_record.error_message = None
                await db.commit()
                run_id = run_record.id
                allowed = {
                    "exam_type", "start_date", "num_days", "spacing_factor", "target_sections",
                    "exam_mode", "papers_per_section", "max_exams_per_day", "selected_subjects",
                    "session_id", "excluded_dates", "exam_inputs", "practical_batch_size",
                    "practical_minutes", "morning_start", "morning_end", "afternoon_start",
                    "afternoon_end", "session_time_overrides",
                }
                try:
                    result = await ExamSchedulerAgent.generate_exam_schedule(db, **{k: v for k, v in options.items() if k in allowed})
                    run_record.status = "completed" if result["status"] == "COMPLETED" else "failed"
                    # SolverRun's legacy counter is non-nullable; keep 0 as an
                    # internal placeholder for unmeasured infeasible results.
                    # The result_json metric remains null and NOT_MEASURED.
                    run_record.hard_violations = int(result.get("hard_violations") or 0)
                    run_record.fitness_score = 1.0 if result["status"] == "COMPLETED" else 0.0
                    run_record.runtime_seconds = result["execution_time_ms"] / 1000
                    run_record.error_message = "; ".join(result.get("diagnostics", [])) or None
                    run_record.completed_at = datetime.now(timezone.utc)
                    result["solver_run_id"] = run_record.id
                    run_record.result_json = result
                    await db.commit()
                    return result
                except Exception as exc:
                    await db.rollback()
                    run_record = await db.get(SolverRun, run_id)
                    if run_record is not None:
                        run_record.status = "failed"
                        run_record.completed_at = datetime.now(timezone.utc)
                        run_record.error_message = str(exc)[:2000]
                        await db.commit()
                    raise
        finally:
            await engine.dispose()
    from backend.tasks.worker_runtime import run_worker_async

    return run_worker_async(run)
