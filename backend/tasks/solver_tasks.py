import json
import inspect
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


def _normalize_genetic_algorithm_result(raw_result: Any, expected_entries: int) -> Dict[str, Any]:
    """Adapt GA's legacy candidate key to the worker's common acceptance contract."""
    result = dict(raw_result) if isinstance(raw_result, dict) else {}
    if result.get("status") is not None:
        result.setdefault("solver_status", result["status"])
    candidate = result.get("optimized_entries")
    if not isinstance(candidate, list) or any(not isinstance(entry, dict) for entry in candidate):
        try:
            prior_violations = max(0, int(result.get("hard_violations", 0) or 0))
        except (TypeError, ValueError):
            prior_violations = 0
        result.update({
            "entries": [],
            "entries_count": 0,
            "status": "INVALID_OUTPUT",
            "is_validated": False,
            "candidate_output_error": "Genetic Algorithm returned a malformed candidate entry list.",
            "hard_violations": prior_violations + 1,
        })
        return result

    entries = [dict(entry) for entry in candidate]
    result["entries"] = entries
    result["entries_count"] = len(entries)
    if len(entries) != expected_entries:
        result.update({
            "status": "PARTIAL",
            "is_complete": False,
            "candidate_output_error": (
                f"Genetic Algorithm returned {len(entries)} entries for {expected_entries} requested slots."
            ),
        })
    elif not result.get("status"):
        result["status"] = "FEASIBLE" if result.get("is_validated") is True else "CANDIDATE"
    return result


def _looks_dynamic_calendar(time_slots: Any) -> bool:
    return isinstance(time_slots, list) and any(
        isinstance(row, dict) and (
            str(row.get("day") or "").strip().upper() in {"SUN", "SUNDAY"}
            or (isinstance(row.get("period"), int) and not isinstance(row.get("period"), bool) and row["period"] > 8)
            or row.get("shift_id") is not None
            or row.get("interval_type") is not None
        )
        for row in time_slots
    )


def _calendar_candidate_errors(
    entries: Any,
    time_slots: Any,
    *,
    allow_dynamic: Optional[bool] = None,
) -> list[str]:
    """Check every candidate period against the explicit tenant grid (legacy 6x8 or dynamic)."""
    try:
        from app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
        from backend.solver.dynamic_constraint_compiler import TimeGridTopology
    except ImportError:
        from backend.app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
        from solver.dynamic_constraint_compiler import TimeGridTopology
    try:
        from backend.solver.constraints import ConstraintRules
    except ImportError:
        from solver.constraints import ConstraintRules

    has_dynamic_metadata = _looks_dynamic_calendar(time_slots)
    use_dynamic = has_dynamic_metadata if allow_dynamic is None else allow_dynamic

    aliases = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
    }
    if use_dynamic:
        if not isinstance(time_slots, list) or not time_slots:
            return ["An explicit non-empty solver time-slot list is required"]
        topology = TimeGridTopology.from_time_slots(time_slots)
        available = set(topology.slot_by_day_period.keys())
        max_span_bound = topology.max_period
    else:
        try:
            available = validate_legacy_solver_time_slots(time_slots)
        except (TypeError, ValueError) as exc:
            return [str(exc)]
        # Solver-specific global exclusions are stricter than calendar availability.
        row_by_coordinate = {}
        for row in time_slots:
            if not isinstance(row, dict) or row.get("period") in (None, 0):
                continue
            raw_day = str(row.get("day") or "").strip().upper()
            day = aliases.get(raw_day, raw_day[:3])
            period = int(row["period"])
            row_by_coordinate[(day, period)] = row
        available = {
            (day, period) for day, period in available
            if not ConstraintRules.is_break_slot(
                period,
                str(row_by_coordinate[(day, period)].get("slot_name")
                    or row_by_coordinate[(day, period)].get("slot_label") or ""),
            )
            and not ConstraintRules.is_saturday_period_8_blocked(day, period)
        }
        max_span_bound = 8

    if not isinstance(entries, list):
        return ["Candidate entries are not a list"]
    errors: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"candidate row {index} is not a mapping")
            continue
        raw_day = str(entry.get("day") or "").strip().upper()
        day = aliases.get(raw_day, raw_day[:3])
        raw_period = entry.get("period")
        if isinstance(raw_period, bool):
            errors.append(f"candidate row {index} has an invalid period")
            continue
        try:
            period = int(raw_period)
            span = int(entry.get("span_periods", entry.get("duration_periods", 1)) or 1)
        except (TypeError, ValueError):
            errors.append(f"candidate row {index} has an invalid period or span")
            continue
        if str(raw_period).strip() not in {str(period), f"{period}.0"} or span < 1 or span > max_span_bound:
            errors.append(f"candidate row {index} has an invalid period or span")
            continue
        missing = [(day, p) for p in range(period, period + span) if (day, p) not in available]
        if missing:
            errors.append(f"candidate row {index} occupies unavailable coordinates {missing}")
    return errors


def _ga_available_coordinates(time_slots: Any) -> list[tuple[str, int]]:
    """Return only tenant calendar coordinates the GA may assign to genes."""
    if _looks_dynamic_calendar(time_slots):
        try:
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
        except ImportError:
            from solver.dynamic_constraint_compiler import TimeGridTopology
        topo = TimeGridTopology.from_time_slots(time_slots or [])
        return sorted(
            (str(s["day"]), int(s["period"]))
            for s in topo.usable_teaching_slots
            if s.get("day") and isinstance(s.get("period"), int)
        )
    try:
        from app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
    except ImportError:
        from backend.app.services.solver_calendar_inputs import validate_legacy_solver_time_slots
    try:
        from backend.solver.constraints import ConstraintRules
    except ImportError:
        from solver.constraints import ConstraintRules
    available = validate_legacy_solver_time_slots(time_slots)
    row_by_coordinate = {}
    aliases = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT",
    }
    for row in time_slots:
        if not isinstance(row, dict) or row.get("period") in (None, 0):
            continue
        raw_day = str(row.get("day") or "").strip().upper()
        day = aliases.get(raw_day, raw_day[:3])
        row_by_coordinate[(day, int(row["period"]))] = row
    return sorted(
        coordinate for coordinate in available
        if not ConstraintRules.is_break_slot(
            coordinate[1],
            str(row_by_coordinate[coordinate].get("slot_name")
                or row_by_coordinate[coordinate].get("slot_label") or ""),
        )
        and not ConstraintRules.is_saturday_period_8_blocked(*coordinate)
    )


def _optimize_ga_candidate(optimizer: Any, entries: list[dict], time_slots: Any,
                          *, output_roomless: bool, validation_context: Optional[dict] = None) -> Any:
    """Pass calendar/class-only controls to the production GA, preserving legacy adapters."""
    try:
        parameters = inspect.signature(optimizer.optimize).parameters
    except (TypeError, ValueError):
        parameters = {}
    accepts_kwargs = any(parameter.kind == inspect.Parameter.VAR_KEYWORD
                         for parameter in parameters.values())
    options: dict[str, Any] = {}
    if accepts_kwargs or "available_coordinates" in parameters:
        options["available_coordinates"] = _ga_available_coordinates(time_slots)
    if "time_slots" in parameters:
        options["time_slots"] = time_slots
    if "validation_context" in parameters:
        options["validation_context"] = validation_context
    if accepts_kwargs or "output_roomless" in parameters:
        options["output_roomless"] = output_roomless
    return optimizer.optimize(entries, **options)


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
        from app.core.database import AsyncSessionLocal
        from app.services.constraint_context_service import ConstraintContextService
        from backend.tasks.worker_runtime import run_worker_async

        async def _do_refresh():
            async with AsyncSessionLocal() as db:
                if not isinstance(institution_id, int) or institution_id < 1:
                    raise ValueError("Solver task requires an authenticated institution membership")
                db.info["institution_id"] = institution_id
                await ConstraintContextService.refresh_if_needed(db, force=True)

        run_worker_async(_do_refresh)
    except Exception as exc:  # noqa: BLE001 - worker startup must remain available
        logger.exception("Constraint refresh failed; refusing to run an unscoped solver", exc_info=exc)
        raise RuntimeError("Could not load tenant-scoped solver constraints") from exc


@celery_app.task(bind=True, name="run_solver_task", acks_late=True, reject_on_worker_lost=True)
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
    headers = getattr(self.request, "headers", None)
    trace_context = headers.get("trace_context") if isinstance(headers, dict) else None
    trace_sess = None
    trace_token = None
    owns_trace = False
    try:
        from app.observability import (
            TraceMode,
            attach_distributed_trace_context,
            current_trace_session,
            resolve_requested_trace_mode,
            set_trace_session,
            start_trace_session,
        )

        trace_sess = current_trace_session()
        if trace_sess is None:
            if trace_context:
                trace_sess = attach_distributed_trace_context(trace_context)
                owns_trace = trace_sess is not None
            elif resolve_requested_trace_mode() != TraceMode.OFF:
                trace_sess = start_trace_session(institution_id=institution_id, durable_job_id=str(task_id))
                owns_trace = True
            if trace_sess is not None:
                trace_token = set_trace_session(trace_sess)
        if trace_sess is not None:
            trace_sess.mark_capability(
                "CAP-SYS-04",
                invoked=True,
                completed=True,
                runtime_caller="backend.tasks.solver_tasks.run_solver_task",
                output_summary=f"algorithm={algorithm}, sections={len(sections)}",
            )
            trace_sess.emit(
                "COMPONENT_STARTED",
                phase="celery_worker",
                component="solver_tasks.run_solver_task",
                algorithm_or_tool=algorithm,
                entity_ids={"institution_id": institution_id, "task_id": str(task_id)},
            )
    except Exception:
        trace_sess = None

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

    use_genetic_algorithm_adapter = (
        algorithm == "GeneticAlgorithm"
        and not ConstraintContextService.get_active_custom_rules()
    )
    if use_genetic_algorithm_adapter:
        # Build initial seed entries from section_subjects for GA optimization
        initial_entries = []
        class_coverage_only = bool(config_dict.get("class_coverage_only", False))
        for sec in sections:
            s_id = sec["id"]
            sec_subjs = [ss for ss in section_subjects if ss.get("section_id") == s_id]
            for ss in sec_subjs:
                sub_id = ss.get("subject_id")
                needed = ss.get("total_slots_needed", 3)
                subject_code = str(ss.get("subject_code") or ss.get("subject") or sub_id)
                subject_type = str(ss.get("subject_type") or ss.get("type") or "L")
                faculty = ss.get("faculty_name") or ss.get("faculty") or ""
                faculty_list = faculty if isinstance(faculty, list) else [
                    name.strip() for name in str(faculty).split(",") if name.strip()
                ]
                for _ in range(needed):
                    first_room = rooms[0] if rooms else {}
                    room_code = (f"__CLASS_ONLY__:{s_id}" if class_coverage_only else
                                 str(first_room.get("code") or first_room.get("id") or ""))
                    initial_entries.append({
                        "section_id": s_id,
                        "section": sec.get("name", str(s_id)),
                        "subject_id": sub_id,
                        "subject": subject_code,
                        "subject_code": subject_code,
                        "subject_type": subject_type,
                        "entry_type": subject_type,
                        "room": room_code,
                        "room_code": room_code,
                        "day": "MON",
                        "period": 1,
                        "faculty": faculty,
                        "faculty_list": faculty_list,
                    })

        ga = GeneticAlgorithmOptimizer(
            population_size=config_dict.get("population_size", 50),
            generations=config_dict.get("generations", 200),
            mutation_rate=config_dict.get("mutation_rate", 0.05)
        )
        result = _normalize_genetic_algorithm_result(
            _optimize_ga_candidate(
                ga, initial_entries, time_slots, output_roomless=class_coverage_only,
                validation_context={"sections": sections, "rooms": rooms, "section_subjects": section_subjects},
            ),
            expected_entries=len(initial_entries),
        )
    else:
        cfg = SolverConfig.model_validate(config_dict)
        if not cfg.allow_dynamic_calendar and _looks_dynamic_calendar(time_slots):
            cfg = cfg.model_copy(update={"allow_dynamic_calendar": True})
        if "use_hierarchical" not in config_dict:
            from backend.solver.strategy_selector import select_solver_strategy
            _strat = select_solver_strategy(
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                timeout_seconds=cfg.timeout_seconds,
            )
            cfg = cfg.model_copy(update={"use_hierarchical": _strat.use_hierarchical})
            logger.info("[SolverTask] Strategy selected: %s (%s) metrics=%s", _strat.strategy, _strat.reason, _strat.metrics)
        solver = CPSATSolver(cfg)
        from backend.solver.legacy_compat import legacy_policy_scope
        import time as _time
        _task_deadline = _time.monotonic() + max(1.0, float(cfg.timeout_seconds or 300.0))

        def _celery_cancel_check() -> bool:
            try:
                if r_client is not None and r_client.get(f"solver_cancel:{task_id}"):
                    return True
            except Exception:
                pass
            return False

        _policy_scope_dict = config_dict.get("legacy_compatibility") if isinstance(config_dict.get("legacy_compatibility"), dict) else {"enable_legacy_vfstr_room_aliases": False, "enable_legacy_vfstr_subject_aliases": False}
        with legacy_policy_scope(_policy_scope_dict):
            result = solver.solve(
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                faculty_subject_map=faculty_map or {},
                elective_baskets=ConstraintContextService.get_elective_baskets(),
                room_profiles=ConstraintContextService.get_room_profiles(),
                section_profiles=ConstraintContextService.get_section_profiles(),
                subject_profiles=ConstraintContextService.get_subject_profiles(),
                section_batches=ConstraintContextService.get_section_batches(),
                progress_callback=progress_callback,
                deadline_monotonic=_task_deadline,
                cancel_check=_celery_cancel_check,
            )

    try:
        requested_cancel = r_client is not None and r_client.get(f"solver_cancel:{task_id}")
    except Exception:
        logger.warning("Redis cancellation check unavailable")
        requested_cancel = False
    if result.get("status") == "CANCELLED" or requested_cancel:
        return {**result, "status":"CANCELLED", "entries":[], "is_complete":False,
                "accepted":False, "validation_status":"NOT_EVALUATED",
                "persistence_status":"NOT_ATTEMPTED", "optimality_scope":"NONE"}
    raw_solver_status = result.get("status")
    calendar_errors = _calendar_candidate_errors(result.get("entries", []), time_slots)
    if calendar_errors:
        # A complete curriculum ledger does not prove the assignment is on this
        # tenant's calendar. Keep it as an unaccepted candidate.
        result["calendar_validation_status"] = "REJECTED"
        result["calendar_validation_errors"] = calendar_errors
        result["is_complete"] = False
        result["hard_violations"] = int(result.get("hard_violations", 0) or 0) + len(calendar_errors)
        result["status"] = "INVALID_CALENDAR"
    else:
        result["calendar_validation_status"] = "PASSED"
        result["calendar_validation_errors"] = []
    # The worker is an independent entry point, so it applies the same exact
    # demand acceptance gate even when the selected optimizer is GA or a
    # future solver implementation.
    try:
        from backend.solver.demand_ledger import CurriculumDemandLedger
        demand = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections,
            section_subjects=section_subjects,
            institution_id=institution_id,
            # The GA adapter creates exactly one candidate entry per supplied
            # component period. Do not compare it to CP-SAT's separate policy
            # normalization/institutional-injection profile: that invents
            # Year-2 library / Year-4 SL-EL demand or rewrites supplied values,
            # causing an otherwise exact alternative candidate to fail.
            inject_institutional_slots=(
                (len(sections) >= 30) and not use_genetic_algorithm_adapter
            ),
            apply_academic_normalizations=not use_genetic_algorithm_adapter,
        ).reconcile_solution(result.get("entries", []))
        result.update({
            "demand_report": demand.to_dict(),
            "unscheduled_demand": demand.total_unscheduled_periods,
            "completion_rate": demand.overall_completion_rate,
            "is_complete": demand.is_complete and not calendar_errors,
            "candidate_assignment_periods": demand.total_candidate_assignment_periods,
            "valid_demand_covered_periods": demand.total_valid_covered_periods,
            "excess_assignment_periods": demand.total_excess_periods,
            "unmapped_assignment_periods": demand.total_unmapped_periods,
            "duplicate_assignment_periods": demand.total_duplicate_periods,
        })
        demand_integrity = (demand.total_unscheduled_periods + demand.total_excess_periods
                            + demand.total_unmapped_periods + demand.total_duplicate_periods)
        if demand_integrity:
            result["hard_violations"] = int(result.get("hard_violations", 0)) + demand_integrity
            if result.get("status") in ("OPTIMAL", "FEASIBLE"):
                result["status"] = "PARTIAL"
    except Exception:
        logger.exception("Celery solver demand gate failed; marking result incomplete")
        result["is_complete"] = False
        result["status"] = "PARTIAL"
        result["hard_violations"] = int(result.get("hard_violations", 0)) + 1

    from backend.solver.strategy_selector import dispatch_fields
    dispatch = dispatch_fields(result, algorithm)
    if use_genetic_algorithm_adapter:
        dispatch.update(actual_executed_solver="GA", selection_reason="EXPLICIT_GENETIC_ADAPTER")
    result.update(dispatch)
    complete_msg = {
        **dispatch,
        "type": "complete",
        # This task generates candidates; no persistence path is executed here.
        "version_id": None,
        "solver_status": raw_solver_status,
        "optimality_scope": result.get("optimality_scope"),
        "all_stages_optimal": result.get("all_stages_optimal"),
        "relative_gap_limit": result.get("relative_gap_limit"),
        "relative_gap_achieved": result.get("relative_gap_achieved"),
        "objective_value": result.get("objective_value"),
        "best_objective_bound": result.get("best_objective_bound"),
        "validation_status": "DEMAND_VALIDATED" if result.get("is_complete") and not calendar_errors else "REJECTED",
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
        # This legacy task has no approved acceptance context and does not run
        # the full independent hard-rule matrix. A GA-local ConflictChecker
        # flag must never be surfaced as authoritative schedule validation.
        "is_validated": False,
        "accepted": False,
        "hard_rule_validation_status": "NOT_EVALUATED",
        "persistence_status": "NOT_ATTEMPTED", "publication_status": "NOT_APPLICABLE",
        "persisted_entry_count": 0,
    })
    publish_progress(complete_msg)

    if trace_sess is not None:
        try:
            trace_sess.validation_outcome = {
                "final_status": result.get("status"),
                "validation_status": result.get("validation_status"),
                "is_complete": result.get("is_complete"),
                "valid_demand_covered_periods": result.get("valid_demand_covered_periods"),
                "unscheduled_demand": result.get("unscheduled_demand"),
            }
            trace_sess.emit(
                "RUN_COMPLETED" if result.get("is_complete") else "CANDIDATE_REJECTED",
                phase="celery_worker",
                component="solver_tasks.run_solver_task",
                algorithm_or_tool=algorithm,
                status=str(result.get("status")),
                metadata=trace_sess.validation_outcome,
            )
            if owns_trace:
                from app.observability import finalize_trace_bundle, reset_trace_session
                finalize_trace_bundle(trace_sess)
                if trace_token is not None:
                    reset_trace_session(trace_token)
        except Exception:
            pass

    return result


@celery_app.task(bind=True, name="run_async_local_repair", acks_late=True, reject_on_worker_lost=True)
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
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("Repair task requires an authenticated institution membership")
    if any(e.get("institution_id") != institution_id for e in current_entries):
        raise ValueError("Repair task requires version entries from the authenticated institution")
    _hydrate_constraints(institution_id)
    solver = CPSATSolver()
    result = solver.solve_local_repair(
        current_entries=current_entries,
        available_rooms=available_rooms,
        disrupted_room_code=disrupted_room_code,
        disrupted_faculty_name=disrupted_faculty_name,
    )
    # This legacy task receives only a proposal, without a trusted version
    # reference. It cannot attest curriculum or policy on behalf of an API.
    result.update(status="NOT_EVALUATED", candidate_status=result.get("status"),
                  requested_solver="LOCAL_REPAIR", actual_executed_solver="LOCAL_REPAIR",
                  selection_reason="LEGACY_MISSING_AUTHORITATIVE_CONTEXT",
                  reason="LEGACY_MISSING_AUTHORITATIVE_CONTEXT",
                  fallback_reason=None,
                  persistence_status="NOT_ATTEMPTED", is_validated=False,
                  accepted=False, repair_accepted=False, validation_status="NOT_EVALUATED",
                  acceptance_reason="Version-bound repair evidence required")
    return result


@celery_app.task(bind=True, name="dispatch_substitute_whatsapp_task", acks_late=True, reject_on_worker_lost=True)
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
    from app.core.database import AsyncSessionLocal
    from app.services.substitute_dispatcher import SubstituteDispatcher
    from backend.tasks.worker_runtime import run_worker_async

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

    return run_worker_async(_run)


