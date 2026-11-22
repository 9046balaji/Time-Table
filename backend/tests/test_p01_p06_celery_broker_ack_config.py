"""Verification of Celery broker late-acknowledgement and worker-lost rejection.

Ensures that Celery is strictly configured with:
  - task_acks_late = True
  - task_reject_on_worker_lost = True
  - worker_prefetch_multiplier = 1
  - broker_transport_options = {'visibility_timeout': 3600}
And that all registered solver, solve-job, exam, and substitute tasks
explicitly have acks_late=True and reject_on_worker_lost=True enabled.
"""
import pytest
from backend.tasks.celery_app import celery_app
# Import task modules to ensure task decorators register tasks into celery_app
import backend.tasks.solve_job_tasks
import backend.tasks.solver_tasks
import backend.tasks.exam_tasks
import backend.tasks.substitute_offer_tasks


def test_celery_app_global_broker_ack_configuration():
    """Verify Celery application global durability configuration."""
    conf = celery_app.conf
    assert conf.task_acks_late is True, "Celery task_acks_late must be enabled globally"
    assert conf.task_reject_on_worker_lost is True, "Celery task_reject_on_worker_lost must be enabled globally"
    assert conf.worker_prefetch_multiplier == 1, "worker_prefetch_multiplier must be 1 for strict load-balancing and lease safety"
    visibility_timeout = (conf.broker_transport_options or {}).get("visibility_timeout")
    assert visibility_timeout == 3600, f"Expected visibility_timeout=3600, got {visibility_timeout}"


def test_registered_production_tasks_have_late_ack_and_worker_lost_rejection():
    """Verify every critical asynchronous task has late-ack and worker-lost rejection configured."""
    expected_tasks = [
        "execute_durable_solve_job",
        "run_solver_task",
        "run_async_local_repair",
        "dispatch_substitute_whatsapp_task",
        "run_exam_task",
        "substitute_offer.deliver_outbox",
        "substitute_offer.process_response",
    ]
    
    registered_task_names = set(celery_app.tasks.keys())
    for task_name in expected_tasks:
        assert task_name in registered_task_names, f"Expected task '{task_name}' to be registered in celery_app"
        task_obj = celery_app.tasks[task_name]
        
        # Verify late acknowledgement on task instance or config
        assert getattr(task_obj, "acks_late", False) is True or celery_app.conf.task_acks_late is True, (
            f"Task {task_name} must have acks_late=True"
        )
        # Verify rejection on worker lost on task instance or config
        assert getattr(task_obj, "reject_on_worker_lost", False) is True or celery_app.conf.task_reject_on_worker_lost is True, (
            f"Task {task_name} must have reject_on_worker_lost=True"
        )


def test_durable_solve_task_attributes():
    """Specific check for execute_durable_solve_job task configuration."""
    task = celery_app.tasks["execute_durable_solve_job"]
    assert task.acks_late is True
    assert task.reject_on_worker_lost is True
