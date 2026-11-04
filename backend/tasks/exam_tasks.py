import asyncio
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from backend.tasks.celery_app import celery_app


@celery_app.task(name="run_exam_task", time_limit=150, soft_time_limit=140)
def run_exam_task(options):
    # Each worker invocation owns its event loop and DB pool.
    async def run():
        from app.core.config import settings
        from app.services.exam_scheduler_agent import ExamSchedulerAgent
        engine = create_async_engine(settings.DATABASE_URL)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                from app.models.solver_run import SolverRun
                run_record = SolverRun(started_at=datetime.now(timezone.utc), algorithm="CP-SAT-EXAM",
                    status="running", celery_job_id=run_exam_task.request.id,
                    config={k: v for k, v in options.items() if k != "exam_inputs"}, scope_json={"sections": options.get("target_sections", [])})
                db.add(run_record)
                await db.commit()
                run_id = run_record.id
                allowed = {"exam_type", "start_date", "num_days", "spacing_factor", "target_sections", "exam_mode", "papers_per_section", "max_exams_per_day", "selected_subjects", "session_id", "excluded_dates", "exam_inputs", "practical_batch_size", "practical_minutes"}
                try:
                    result = await ExamSchedulerAgent.generate_exam_schedule(db, **{k: v for k, v in options.items() if k in allowed})
                    run_record.status = "completed" if result["status"] == "COMPLETED" else "failed"
                    run_record.hard_violations = result["hard_violations"]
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
                    run_record.status = "failed"
                    run_record.completed_at = datetime.now(timezone.utc)
                    run_record.error_message = str(exc)[:2000]
                    await db.commit()
                    raise
        finally:
            await engine.dispose()
    return asyncio.run(run())
