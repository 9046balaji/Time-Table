"""Celery entry point for P06 durable wizard solve jobs."""
import asyncio
import logging
from datetime import datetime, timezone

from backend.tasks.celery_app import celery_app
from backend.tasks.solver_tasks import _tenant_scoped_task

logger = logging.getLogger(__name__)


def _safe_error(exc: Exception) -> tuple[str, str]:
    name = type(exc).__name__
    if name == "UnsupportedCustomRuleError":
        return "UNSUPPORTED_ACTIVE_RULE", "An active hard rule could not be compiled; timetable generation was blocked."
    if name == "HTTPException" or hasattr(exc, "detail"):
        detail = getattr(exc, "detail", None)
        if isinstance(detail, dict):
            msg = detail.get("message")
            blockers = detail.get("blockers")
            if blockers and isinstance(blockers, list):
                reasons = "; ".join(f"{b.get('topic')}: {b.get('reason')}" for b in blockers if isinstance(b, dict))
                return detail.get("code", "SOURCE_OR_REQUEST_REJECTED"), f"{msg} ({reasons})"
            return detail.get("code", "SOURCE_OR_REQUEST_REJECTED"), msg or "The solve request could not be executed against its captured tenant inputs."
        elif isinstance(detail, str):
            return "SOURCE_OR_REQUEST_REJECTED", detail
        return "SOURCE_OR_REQUEST_REJECTED", "The solve request could not be executed against its captured tenant inputs."
    return "SOLVE_EXECUTION_FAILED", "The solve worker failed before confirming a committed timetable version."


async def _load_job(institution_id: int, job_id: str):
    from app.core.database import AsyncSessionLocal
    from app.models.solve_job import SolveJob
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        db.info["institution_id"] = institution_id
        return (await db.execute(select(SolveJob).where(
            SolveJob.id == job_id, SolveJob.institution_id == institution_id,
        ))).scalar_one_or_none()


async def _heartbeat(institution_id: int, job_id: str, attempt_count: int, stop: asyncio.Event):
    from app.core.database import AsyncSessionLocal
    from app.services.durable_solve_jobs import renew_job_lease

    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
            break
        except asyncio.TimeoutError:
            pass
        try:
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                if not await renew_job_lease(db, institution_id, job_id, attempt_count):
                    return
        except Exception:
            logger.exception("Could not renew durable solve lease for %s", job_id)


async def _execute(
    institution_id: int,
    job_id: str,
    *,
    trace_context: dict | None = None,
) -> dict:
    from app.core.database import AsyncSessionLocal
    from app.services.durable_solve_jobs import (
        claim_job, get_job, transition_job, verify_source_fingerprint,
    )
    from fastapi import HTTPException

    solver_run_record_id: int | None = None
    async with AsyncSessionLocal() as db:
        db.info["institution_id"] = institution_id
        job = await claim_job(db, institution_id, job_id)
        if job is None:
            current = await get_job(db, institution_id, job_id, for_update=True)
            return {"run_id": job_id, "status": current.status if current else "NOT_FOUND",
                    "duplicate_delivery": True}
        attempt_count = int(job.attempt_count)
        if job.cancel_requested:
            await transition_job(db, institution_id, job_id, "cancelled", payload={"cancelled_before_start": True},
                                 expected_attempt_count=attempt_count)
            return {"run_id": job_id, "status": "cancelled"}
        from app.models.institution import Institution
        from sqlalchemy import select as _select
        _inst_active = (
            await db.execute(_select(Institution.is_active).where(Institution.id == institution_id))
        ).scalar_one_or_none()
        if _inst_active is not True:
            await transition_job(
                db,
                institution_id,
                job_id,
                "failed",
                event_type="failed",
                error_code="INSTITUTION_SUSPENDED",
                error_message="Institution is suspended; queued solve job was aborted.",
                payload={"code": "INSTITUTION_SUSPENDED"},
                expected_attempt_count=attempt_count,
            )
            return {"run_id": job_id, "status": "failed", "error_code": "INSTITUTION_SUSPENDED"}
        try:
            await verify_source_fingerprint(db, job)
        except Exception as exc:
            code, message = _safe_error(exc)
            # Cancellation can commit while fingerprinting is in progress. Re-read
            # under the job-row lock so the cancellation request wins if it was
            # committed before this failure transition.
            current = await get_job(db, institution_id, job_id, for_update=True)
            if current is not None and current.cancel_requested:
                await transition_job(db, institution_id, job_id, "cancelled", event_type="cancelled",
                                     payload={"cancelled_during_source_verification": True},
                                     expected_attempt_count=attempt_count)
                return {"run_id": job_id, "status": "cancelled"}
            await transition_job(db, institution_id, job_id, "failed", event_type="failed",
                                 error_code=code, error_message=message, payload={"code": code},
                                 expected_attempt_count=attempt_count)
            return {"run_id": job_id, "status": "failed", "error_code": code}
        request_kind = job.request_kind
        request_snapshot = dict(job.request_snapshot)
        job_source_sha256 = str(job.source_sha256)
        job_request_sha256 = str(job.input_sha256)
        # Store only safe lifecycle data in Celery state; the database is the replay log.

    trace_sess = None
    trace_token = None
    owns_trace_session = False
    try:
        from app.observability import (
            TraceMode,
            attach_distributed_trace_context,
            current_trace_session,
            resolve_requested_trace_mode,
            sanitize_trace_data,
            set_trace_session,
            start_trace_session,
        )

        trace_sess = current_trace_session()
        if trace_sess is None:
            if trace_context:
                trace_sess = attach_distributed_trace_context(trace_context)
                owns_trace_session = trace_sess is not None
            elif resolve_requested_trace_mode() != TraceMode.OFF:
                trace_sess = start_trace_session(
                    institution_id=institution_id,
                    durable_job_id=job_id,
                    worker_attempt_id=attempt_count,
                )
                owns_trace_session = True
            if trace_sess is not None:
                trace_token = set_trace_session(trace_sess)
        if trace_sess is not None:
            trace_sess.update_header(
                institution_id=institution_id,
                durable_job_id=job_id,
                worker_attempt_id=attempt_count,
            )
            trace_sess.sanitized_request = sanitize_trace_data(request_snapshot)
            trace_sess.durable_job_events.extend([
                {
                    "stage": "claim",
                    "job_id": job_id,
                    "attempt_count": attempt_count,
                    "request_kind": request_kind,
                    "source_sha256": job_source_sha256,
                    "request_sha256": job_request_sha256,
                },
                {
                    "stage": "verify_source_fingerprint",
                    "job_id": job_id,
                    "status": "PASSED",
                },
            ])
            trace_sess.mark_capability(
                "CAP-SYS-04",
                invoked=True,
                completed=True,
                output_produced=True,
                runtime_caller="backend.tasks.solve_job_tasks._execute",
                output_summary=f"claimed attempt={attempt_count}, fingerprint=PASSED",
            )
            trace_sess.emit(
                "COMPONENT_STARTED",
                phase="durable_worker",
                component="solve_job_tasks._execute",
                function="_execute",
                entity_ids={"institution_id": institution_id, "durable_job_id": job_id, "attempt": attempt_count},
                metadata={"request_kind": request_kind},
            )
    except Exception as trace_exc:
        if trace_sess is not None:
            trace_sess.record_observability_failure("solve_job_tasks._execute.init", trace_exc)

    from app.services.solve_job_context import set_solve_job_id, reset_solve_job_id
    token = set_solve_job_id(job_id, attempt_count)
    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_heartbeat(institution_id, job_id, attempt_count, stop))
    try:
        if request_kind == "wizard":
            from app.schemas.wizard import TimetableGenerationRequest
            from app.api.v1.wizard_solve import execute_wizard_generation
            req = TimetableGenerationRequest.model_validate(request_snapshot)
            from threading import Event
            from app.services.durable_solve_jobs import cancellation_requested
            cancelled = Event()

            async def watch():
                while not cancelled.is_set():
                    await asyncio.sleep(0.5)
                    try:
                        async with AsyncSessionLocal() as reader:
                            reader.info["institution_id"] = institution_id
                            if await cancellation_requested(reader, institution_id, job_id):
                                cancelled.set()
                    except Exception:
                        logger.warning("Durable cancellation check unavailable")
                        cancelled.set()

            watcher = asyncio.create_task(watch())
            try:
                result = await execute_wizard_generation(req, cancel_check=cancelled.is_set)
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
            result_data = result.model_dump(mode="json") if hasattr(result, "model_dump") else dict(result)
        elif request_kind == "solve_config":
            from backend.solver.csat_solver import SolverConfig
            from app.models.agent import AgentSession
            from app.models.solver_run import SolverRun
            from app.models.solve_job import SolveJob
            from sqlalchemy import select
            from app.services.solve_service import SolveService
            config = SolverConfig.model_validate(request_snapshot)
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                agent_session = AgentSession(
                    institution_id=institution_id, goal=f"Generate timetable ({config.algorithm})",
                    status="active", current_step="solve", priority=[],
                    summary="Durable solve job worker", context={"scope": config.scope or "ALL"},
                )
                run = SolverRun(
                    institution_id=institution_id, solve_job_id=job_id,
                    scope_json=config.scope or "ALL", algorithm=config.algorithm,
                    config=config.model_dump(mode="json"), status="running",
                )
                db.add_all([agent_session, run])
                await db.flush()
                agent_session_id = int(agent_session.id)
                solver_run_record_id = int(run.id)
                current_job = (await db.execute(select(SolveJob).where(
                    SolveJob.id == job_id, SolveJob.institution_id == institution_id,
                ).with_for_update())).scalar_one_or_none()
                if (current_job is None or int(current_job.attempt_count) != attempt_count
                        or str(current_job.status) not in {"running", "candidate", "validating"}):
                    raise RuntimeError("Stale solve worker attempt")
                current_job.solver_run_id = solver_run_record_id
                await db.commit()
            SolveService._solver_runs_memory[job_id] = {
                "run_id": job_id, "institution_id": institution_id, "status": "RUNNING",
                "solver_run_record_id": solver_run_record_id,
                "algorithm": config.algorithm, "generation": 0,
                "hard_violations": None, "soft_violations": None,
                "metrics_status": "NOT_MEASURED", "persistence_status": "NOT_ATTEMPTED",
            }
            await SolveService._execute_solver_async(
                job_id, config, institution_id, agent_session_id,
                solver_run_record_id=solver_run_record_id,
            )
            result_data = dict(SolveService.get_run_status(job_id, institution_id) or {})
        elif request_kind == "what_if":
            from app.services.what_if_scenario_service import execute_room_unavailable
            from app.services.durable_solve_jobs import cancellation_requested

            async def _cancel_check() -> bool:
                async with AsyncSessionLocal() as check_db:
                    check_db.info["institution_id"] = institution_id
                    return await cancellation_requested(check_db, institution_id, job_id)

            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                result_data = await execute_room_unavailable(
                    db, institution_id=institution_id, snapshot=request_snapshot,
                    cancel_check=_cancel_check,
                )
        else:
            raise ValueError("Unsupported durable solve request kind")
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = institution_id
            current = await get_job(db, institution_id, job_id)
            if current is None or current.status in {"draft", "published", "what_if_complete", "failed", "cancelled"}:
                return {"run_id": job_id, "status": current.status if current else "NOT_FOUND"}
            if current.cancel_requested:
                await transition_job(db, institution_id, job_id, "cancelled", outcome=None,
                                     expected_attempt_count=attempt_count)
                return {"run_id": job_id, "status": "cancelled"}
            elif request_kind == "what_if" and result_data.get("status") == "COMPLETED":
                from app.models.what_if_scenario import WhatIfScenarioEvidence
                evidence = result_data["outcome"]
                db.add(WhatIfScenarioEvidence(
                    institution_id=institution_id,
                    job_id=job_id,
                    baseline_version_id=int(evidence["baseline_version_id"]),
                    scenario_name=str(evidence["scenario_name"]),
                    status=str(result_data["evidence_status"]),
                    baseline_sha256=str(result_data["baseline_sha256"]),
                    result_sha256=str(result_data["result_sha256"]),
                    result_json=evidence,
                    started_at=result_data["started_at"],
                    completed_at=datetime.now(timezone.utc),
                ))
                await transition_job(
                    db, institution_id, job_id, "what_if_complete",
                    event_type="what_if_complete", outcome=evidence,
                    payload={"candidate_status": evidence.get("candidate_status"),
                             "baseline_version_id": evidence.get("baseline_version_id")},
                    expected_attempt_count=attempt_count,
                )
            elif request_kind == "what_if" and result_data.get("status") == "CANCELLED":
                await transition_job(db, institution_id, job_id, "cancelled", outcome=None,
                                     expected_attempt_count=attempt_count)
            elif result_data.get("persistence_status") == "COMMITTED" and result_data.get("version_id"):
                final_status = "published" if result_data.get("publication_status") == "PUBLISHED" else "draft"
                await transition_job(db, institution_id, job_id, final_status,
                                     event_type=final_status, outcome=result_data,
                                     committed_version_id=int(result_data["version_id"]),
                                     payload={"version_id": result_data["version_id"]},
                                     expected_attempt_count=attempt_count)
            elif result_data.get("status") == "CANCELLED":
                await transition_job(db, institution_id, job_id, "cancelled", outcome=result_data,
                                     expected_attempt_count=attempt_count)
            else:
                await transition_job(db, institution_id, job_id, "failed", event_type="failed",
                                     outcome=result_data, error_code="CANDIDATE_REJECTED",
                                     error_message="Candidate did not pass the timetable acceptance and persistence gates.",
                                     payload={"validation_status": result_data.get("validation_status")},
                                     expected_attempt_count=attempt_count)
        if trace_sess is not None:
            trace_sess.durable_job_events.append({
                "stage": "terminal_check",
                "job_id": job_id,
                "result_status": result_data.get("status"),
                "persistence_status": result_data.get("persistence_status"),
                "version_id": result_data.get("version_id"),
            })
            if not trace_sess.sanitized_response:
                from app.observability import sanitize_trace_data
                trace_sess.sanitized_response = sanitize_trace_data(result_data)
        return {"run_id": job_id, "status": result_data.get("status"),
                "version_id": result_data.get("version_id"),
                **({"trace_id": trace_sess.trace_id, "trace_artifact_dir": trace_sess.header.output_dir} if trace_sess is not None else {})}
    except Exception as exc:
        logger.exception("Durable wizard solve failed for %s", job_id)
        code, message = _safe_error(exc)
        if trace_sess is not None:
            trace_sess.durable_job_events.append({
                "stage": "worker_exception",
                "job_id": job_id,
                "error_code": code,
                "message": message,
            })
            trace_sess.emit(
                "RUN_FAILED",
                phase="durable_worker",
                component="solve_job_tasks._execute",
                status="FAILED",
                error_category=type(exc).__name__,
                exception_type=type(exc).__name__,
                decision_reason=message,
            )
        try:
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                current = await get_job(db, institution_id, job_id)
                # If the wizard's DB transaction committed just before its ACK was lost,
                # its same-transaction terminal job state wins over this exception path.
                if current is not None and current.status not in {"draft", "published", "what_if_complete", "failed", "cancelled"}:
                    if current.cancel_requested:
                        await transition_job(db, institution_id, job_id, "cancelled", event_type="cancelled",
                                             payload={"cancelled_before_commit": True},
                                             expected_attempt_count=attempt_count)
                        return {"run_id": job_id, "status": "cancelled"}
                    await transition_job(db, institution_id, job_id, "failed", event_type="failed",
                                         error_code=code, error_message=message, payload={"code": code},
                                         expected_attempt_count=attempt_count)
        except HTTPException as conflict_exc:
            if conflict_exc.status_code == 409:
                return {"run_id": job_id, "status": "STALE_ATTEMPT", "duplicate_delivery": True}
            raise
        return {"run_id": job_id, "status": "failed", "error_code": code}
    finally:
        reset_solve_job_id(token)
        stop.set()
        try:
            await asyncio.wait_for(heartbeat, timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            heartbeat.cancel()
        if trace_sess is not None and owns_trace_session:
            try:
                from app.observability import finalize_trace_bundle, reset_trace_session

                finalize_trace_bundle(trace_sess)
            except Exception as fin_exc:
                trace_sess.record_observability_failure("solve_job_tasks.finalize", fin_exc)
            if trace_token is not None:
                from app.observability import reset_trace_session
                reset_trace_session(trace_token)


@celery_app.task(bind=True, name="execute_durable_solve_job", acks_late=True, reject_on_worker_lost=True)
@_tenant_scoped_task
def execute_durable_solve_job(self, institution_id: int, job_id: str) -> dict:
    """Run one tenant-scoped durable job; DB claims make duplicate delivery a no-op."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("Solve job requires authenticated institution membership context")
    from backend.tasks.worker_runtime import run_worker_async

    headers = getattr(self.request, "headers", None)
    trace_context = headers.get("trace_context") if isinstance(headers, dict) else None
    return run_worker_async(lambda: _execute(institution_id, job_id, trace_context=trace_context))
