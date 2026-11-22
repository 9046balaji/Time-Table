import os
from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "vfstr_timetable_tasks",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["backend.tasks.solver_tasks", "backend.tasks.solve_job_tasks", "backend.tasks.exam_tasks", "backend.tasks.substitute_offer_tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    # Keep the current Celery 5 behavior explicit until tasks are verified as
    # safe to cancel and redeliver when the Redis connection drops.
    worker_cancel_long_running_tasks_on_connection_loss=False,
    broker_transport_options={"visibility_timeout": 3600},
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
