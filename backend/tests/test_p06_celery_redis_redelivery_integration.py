"""P06 configuration contract checks for Celery's Redis broker.

These checks verify configured acknowledgement and visibility-timeout options.
They do not exercise Redis message delivery, worker-loss redelivery, task
deduplication, or idempotency fencing. Those behaviors need a separately
isolated broker/worker integration harness; this module intentionally never
connects to the shared Docker Redis service.
"""
from backend.tasks.celery_app import celery_app
# Explicitly import task modules to register tasks into celery_app
import backend.tasks.solve_job_tasks
import backend.tasks.solver_tasks
import backend.tasks.substitute_offer_tasks


def test_celery_app_redis_configuration():
    """Verify configured broker scheme and acknowledgement/visibility options."""
    conf = celery_app.conf
    broker_url = str(conf.broker_url or "")
    assert broker_url.startswith(("redis://", "rediss://")), (
        "Celery broker must be configured with a Redis URL"
    )
    assert conf.task_acks_late is True, "task_acks_late must be enabled globally"
    assert conf.task_reject_on_worker_lost is True, "task_reject_on_worker_lost must be enabled globally"
    assert conf.worker_prefetch_multiplier == 1, "worker_prefetch_multiplier must be 1"

    transport_opts = conf.broker_transport_options or {}
    assert transport_opts.get("visibility_timeout") == 3600, (
        f"Broker visibility timeout must be 3600s (1h) to prevent premature re-dispatch, got {transport_opts.get('visibility_timeout')}"
    )


def test_solve_tasks_declare_late_acknowledgement_contract():
    """Verify critical task registrations declare durable acknowledgement options.

    This is a task configuration check, not evidence that a worker-loss event
    causes a broker redelivery or that a retry is idempotent.
    """
    task_names = [
        "execute_durable_solve_job",
        "run_solver_task",
        "run_async_local_repair",
        "dispatch_substitute_whatsapp_task",
    ]
    for name in task_names:
        assert name in celery_app.tasks, f"Task {name} must be registered in celery_app"
        t = celery_app.tasks[name]
        assert getattr(t, "acks_late", False) is True
        assert getattr(t, "reject_on_worker_lost", False) is True
