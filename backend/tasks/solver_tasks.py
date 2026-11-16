import json
import logging
import os
import time
from functools import wraps
from typing import Any, Dict, List, Optional
import redis
from backend.tasks.celery_app import celery_app
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer

logger = logging.getLogger(__name__)


def _tenant_scoped_task(fn):
    """Set and always reset the trusted institution argument for task execution."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

        institution_id = kwargs.get("institution_id")
        if institution_id is None:
            # Bound Celery task arguments after `self` remain positional.
            institution_id = args[1] if len(args) > 1 else None
        token = set_current_institution_id(institution_id)
        try:
            return fn(*args, **kwargs)
        finally:
            reset_current_institution_id(token)
    return wrapped

REDIS_URL = os.getenv("REDIS_URL", os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"))

# Reuse Redis connection pool across task invocations
_redis_pool = redis.ConnectionPool.from_url(REDIS_URL)


def _hydrate_constraints(institution_id: int) -> None:
    """Ensure worker has the latest active constraints from DB."""
    try:
        import asyncio
        from app.core.database import AsyncSessionLocal
        from app.services.constraint_context_service import ConstraintContextService

        async def _do_refresh():
            async with AsyncSessionLocal() as db:
                if not isinstance(institution_id, int) or institution_id < 1:
                    raise ValueError("Solver task requires an authenticated institution membership")
                db.info["institution_id"] = institution_id
                await ConstraintContextService.refresh_if_needed(db, force=True)

        asyncio.run(_do_refresh())
    except Exception as exc:  # noqa: BLE001 - worker startup must remain available
        logger.exception("Constraint refresh failed; refusing to run an unscoped solver", exc_info=exc)
        raise RuntimeError("Could not load tenant-scoped solver constraints") from exc


@celery_app.task(bind=True, name="run_solver_task")
@_tenant_scoped_task
def run_solver_task(
    self,
    institution_id: int,
    config_dict: Dict[str, Any],
    sections: List[Dict[str, Any]],
    section_subjects: List[Dict[str, Any]],
    rooms: List[Dict[str, Any]],
    time_slots: List[Dict[str, Any]],
    faculty_map: Optional[Dict[str, List[str]]] = None
) -> Dict[str, Any]:
    """Celery task running the CP-SAT or Genetic Algorithm timetable solver asynchronously."""
    if not isinstance(institution_id, int) or institution_id < 1:
        raise ValueError("Solver task requires an authenticated institution membership")
    _hydrate_constraints(institution_id)
    algorithm = config_dict.get("algorithm", "CP-SAT")
    timeout = config_dict.get("timeout_seconds", 120)
    task_id = self.request.id or "default_task"

    r_client = None
    try:
        r_client = redis.Redis(connection_pool=_redis_pool)
    except redis.RedisError as exc:
        logger.warning("Could not initialize Redis Pub/Sub client", exc_info=exc)
    except Exception as exc:  # noqa: BLE001 - defensive fallback if redis init raises generic exception
        logger.warning("Could not initialize Redis Pub/Sub client", exc_info=exc)

    def publish_progress(meta_dict: dict) -> None:
        try:
            self.update_state(state="PROGRESS", meta=meta_dict)
        except Exception as exc:  # noqa: BLE001 - progress reporting must not fail the task
            logger.debug("Celery update_state failed", exc_info=exc)
        if r_client:
            try:
                r_client.publish(f"solver_progress:{task_id}", json.dumps(meta_dict))
            except redis.RedisError as exc:
                logger.debug("Redis progress publish failed", exc_info=exc)
            except Exception as exc:  # noqa: BLE001 - progress publishing must not fail the task
                logger.debug("Redis progress publish failed", exc_info=exc)

    publish_progress({
        "type": "status",
        "message": f"Initializing {algorithm} engine for {len(sections)} sections across {len(rooms)} rooms...",
        "generation": 0,
        "hard_violations": None,
        "soft_violations": None,
        "metrics_status": "NOT_MEASURED",
        "runtime_seconds": 0.0
    })

    def progress_callback(update_dict: dict) -> None:
        update_dict["type"] = "progress"
        publish_progress(update_dict)

    from app.services.constraint_context_service import ConstraintContextService

    if algorithm == "GeneticAlgorithm" and not ConstraintContextService.get_active_custom_rules():
        # Build initial seed entries from section_subjects for GA optimization
        initial_entries = []
        for sec in sections:
            s_id = sec["id"]
            sec_subjs = [ss for ss in section_subjects if ss.get("section_id") == s_id]
            for ss in sec_subjs:
                sub_id = ss.get("subject_id")
                needed = ss.get("total_slots_needed", 3)
                for _ in range(needed):
                    initial_entries.append({
                        "section_id": s_id,
                        "section": sec.get("name", str(s_id)),
                        "subject_id": sub_id,
                        "subject": ss.get("subject_code", str(sub_id)),
                        "room": rooms[0]["code"] if rooms else "601",
                        "day": "MON",
                        "period": 1,
                        "faculty": ss.get("faculty_name", "")
                    })

        ga = GeneticAlgorithmOptimizer(
            population_size=config_dict.get("population_size", 50),
            generations=config_dict.get("generations", 200),
            mutation_rate=config_dict.get("mutation_rate", 0.05)
        )
        result = ga.optimize(initial_entries)
    else:
        cfg = SolverConfig(algorithm=algorithm, timeout_seconds=timeout)
        solver = CPSATSolver(cfg)
        result = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
            faculty_subject_map=faculty_map or {},
            progress_callback=progress_callback
        )

    raw_solver_status = result.get("status")
    # The worker is an independent entry point, so it applies the same exact
    # demand acceptance gate even when the selected optimizer is GA or a
    # future solver implementation.
    try:
        from backend.solver.demand_ledger import CurriculumDemandLedger
        demand = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections,
            section_subjects=section_subjects,
            institution_id=institution_id,
            inject_institutional_slots=bool(len(sections) >= 30),
        ).reconcile_solution(result.get("entries", []))
        result.update({
            "demand_report": demand.to_dict(),
            "unscheduled_demand": demand.total_unscheduled_periods,
            "completion_rate": demand.overall_completion_rate,
            "is_complete": demand.is_complete,
            "candidate_assignment_periods": demand.total_candidate_assignment_periods,
            "valid_demand_covered_periods": demand.total_valid_covered_periods,
            "excess_assignment_periods": demand.total_excess_periods,
            "unmapped_assignment_periods": demand.total_unmapped_periods,
            "duplicate_assignment_periods": demand.total_duplicate_periods,
        })
        integrity = (demand.total_unscheduled_periods + demand.total_excess_periods
                     + demand.total_unmapped_periods + demand.total_duplicate_periods)
        if integrity:
            result["hard_violations"] = int(result.get("hard_violations", 0)) + integrity
            if result.get("status") in ("OPTIMAL", "FEASIBLE"):
                result["status"] = "PARTIAL"
    except Exception:
        logger.exception("Celery solver demand gate failed; marking result incomplete")
        result["is_complete"] = False
        result["status"] = "PARTIAL"
        result["hard_violations"] = int(result.get("hard_violations", 0)) + 1

    complete_msg = {
        "type": "complete",
        # This task generates candidates; no persistence path is executed here.
        "version_id": None,
        "solver_status": raw_solver_status,
        "validation_status": "DEMAND_VALIDATED" if result.get("is_complete") else "REJECTED",
        "persistence_status": "NOT_ATTEMPTED",
        "publication_status": "NOT_APPLICABLE",
        "metrics_status": "MEASURED",
        "hard_violations": result.get("hard_violations", 0),
        "soft_violations": result.get("soft_violations", 0),
        "runtime_seconds": result.get("runtime_seconds", 0.0),
        "entries_count": result.get("entries_count", 0),
        "unscheduled_demand": result.get("unscheduled_demand", 0),
        "completion_rate": result.get("completion_rate", 0.0),
        "is_complete": result.get("is_complete", False),
        "message": (f"{algorithm} candidate complete and demand-validated."
                    if result.get("is_complete") else
                    f"{algorithm} candidate incomplete or demand validation failed; publication is blocked.")
    }
    result.update({
        "solver_status": raw_solver_status, "version_id": None,
        "validation_status": complete_msg["validation_status"],
        "persistence_status": "NOT_ATTEMPTED", "publication_status": "NOT_APPLICABLE",
        "persisted_entry_count": 0,
    })
    publish_progress(complete_msg)

    return result


@celery_app.task(bind=True, name="run_async_local_repair")
@_tenant_scoped_task
def run_async_local_repair(
    self,
    institution_id: int,
    session_id: int,
    current_entries: List[Dict[str, Any]],
    available_rooms: List[Dict[str, Any]],
    disrupted_room_code: Optional[str] = None,
    disrupted_faculty_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Celery task running local repair algorithm off the main event loop."""
    if not isinstance(institution_id, int) or institution_id < 1:
        raise ValueError("Repair task requires an authenticated institution membership")
    _hydrate_constraints(institution_id)
    solver = CPSATSolver()
    return solver.solve_local_repair(
        current_entries=current_entries,
        available_rooms=available_rooms,
        disrupted_room_code=disrupted_room_code,
        disrupted_faculty_name=disrupted_faculty_name,
    )


@celery_app.task(bind=True, name="dispatch_substitute_whatsapp_task")
@_tenant_scoped_task
def dispatch_substitute_whatsapp_task(
    self,
    institution_id: int,
    session_id: int,
    entry_id: int,
    substitute_faculty_id: Optional[int] = None,
    phone_number: str = "",
    original_faculty_name: str = "",
    reason: str = "Faculty medical / emergency leave",
) -> Dict[str, Any]:
    """Celery task to dispatch interactive WhatsApp substitute notifications asynchronously."""
    import asyncio
    from app.core.database import AsyncSessionLocal
    from app.services.substitute_dispatcher import SubstituteDispatcher

    if not isinstance(institution_id, int) or institution_id < 1:
        raise ValueError("Substitute task requires an authenticated institution membership")

    async def _run():
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = institution_id
            return await SubstituteDispatcher.request_substitute_via_whatsapp(
                db=db,
                session_id=session_id,
                entry_id=entry_id,
                substitute_faculty_id=substitute_faculty_id,
                phone_number=phone_number,
                original_faculty_name=original_faculty_name,
                reason=reason,
            )

    return asyncio.run(_run())


