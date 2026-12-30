import os
from celery import Celery

try:
    from app.core.security_mitigations import apply_pillow_imagemath_mitigation as _apply_pillow_mitigation
except ImportError:
    from backend.app.core.security_mitigations import apply_pillow_imagemath_mitigation as _apply_pillow_mitigation
_apply_pillow_mitigation()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

celery_app = Celery(
    "vfstr_timetable_tasks",
    broker=CELERY_BROKER_URL,
    backend=CELERY_RESULT_BACKEND,
    include=["backend.tasks.solver_tasks", "backend.tasks.solve_job_tasks", "backend.tasks.exam_tasks", "backend.tasks.substitute_offer_tasks", "backend.tasks.analytics_report_tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    # Keep the current Celery 5 behavior explicit until tasks are verified as
    # safe to cancel and redeliver when the Redis connection drops.
    worker_cancel_long_running_tasks_on_connection_loss=False,
    broker_transport_options={"visibility_timeout": 3600},
    task_default_queue="celery",
    task_routes={
        "analytics_reports.dispatch_delivery": {"queue": "notifications"},
        "analytics_reports.poll_due": {"queue": "notifications"},
        "execute_durable_solve_job": {"queue": "solver"},
        "run_solver_task": {"queue": "solver"},
        "run_async_local_repair": {"queue": "solver"},
        "run_exam_task": {"queue": "solver"},
        "dispatch_substitute_whatsapp_task": {"queue": "notifications"},
        "substitute_offer.deliver_outbox": {"queue": "notifications"},
        "substitute_offer.process_response": {"queue": "notifications"},
    },
    beat_schedule={
        "analytics-reports-poll-due-every-minute": {
            "task": "analytics_reports.poll_due",
            "schedule": 60.0,
        },
    },
)

try:
    from celery.signals import after_setup_logger, after_setup_task_logger
    from app.core.logging_config import setup_backend_logging

    @after_setup_logger.connect
    @after_setup_task_logger.connect
    def _setup_celery_logging(**kwargs):
        setup_backend_logging()
except Exception:
    pass
