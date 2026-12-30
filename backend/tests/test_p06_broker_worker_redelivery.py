"""P06 broker-level worker-loss redelivery on router-owned disposable Redis.

Unlike the durable-job duplicate-delivery tests, this test lets Celery publish
one message, kills only its prefork task child while that message is unacked,
and observes the surviving worker execute the broker-redelivered message.
It must run through the automatic router's isolated master lane.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from urllib.parse import urlsplit

import pytest
from redis import Redis


pytestmark = [
    pytest.mark.no_db,
    pytest.mark.skipif(
        not os.getenv("MASTER_TEST_POSTGRES_URL"),
        reason="Broker worker-loss test requires the automatic router's disposable services",
    ),
]


def test_prefork_child_loss_causes_redis_broker_redelivery(tmp_path: Path, monkeypatch):
    """A single published task is re-executed after its first worker child dies."""
    assert os.getenv("TIMETABLE_PYTEST_CHILD") == "1", (
        "Run only through pytest_environment_router's disposable master lane"
    )
    redis_url = os.environ.get("REDIS_URL", "")
    redis_port = int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
    parsed = urlsplit(redis_url)
    assert (
        parsed.scheme == "redis"
        and parsed.hostname in {"127.0.0.1", "localhost"}
        and parsed.port == redis_port
        and parsed.path == "/0"
    ), "Refusing broker test unless pointed at router-owned disposable Redis"
    # Celery's environment overrides constructor configuration. Pin this
    # process as well as the child to the guarded disposable URL.
    monkeypatch.setenv("CELERY_BROKER_URL", redis_url)
    monkeypatch.setenv("CELERY_RESULT_BACKEND", redis_url)

    run_key = f"p06-redelivery:{uuid.uuid4().hex}"
    attempts_key = f"{run_key}:attempts"
    deliveries_key = f"{run_key}:deliveries"
    task_name = f"p06.redelivery_probe.{uuid.uuid4().hex}"
    task_id = str(uuid.uuid4())
    queue_name = f"p06-redelivery-{uuid.uuid4().hex}"
    probe_module = tmp_path / "p06_broker_redelivery_probe.py"
    probe_source = "\n".join([
        "import json",
        "import os",
        "from redis import Redis",
        "from backend.tasks.celery_app import celery_app as app",
        "client = Redis.from_url(app.conf.broker_url, decode_responses=True)",
        f"@app.task(bind=True, name={task_name!r}, acks_late=True, "
        "reject_on_worker_lost=True, ignore_result=True)",
        "def redelivery_probe(self, attempts_key, deliveries_key, expected_task_id):",
        "    attempt = client.incr(attempts_key)",
        "    info = self.request.delivery_info or {}",
        "    client.rpush(deliveries_key, json.dumps({",
        "        'attempt': attempt, 'task_id': self.request.id,",
        "        'redelivered': bool(info.get('redelivered')),",
        "    }))",
        "    if self.request.id != expected_task_id:",
        "        raise RuntimeError('Celery task id changed across broker delivery')",
        "    if attempt == 1:",
        "        os._exit(73)",
        "    return {'attempt': attempt, 'task_id': self.request.id}",
        "",
    ])
    probe_module.write_text(probe_source, encoding="utf-8")

    repo_root = Path(__file__).resolve().parents[2]
    worker_env = os.environ.copy()
    paths = [str(tmp_path), str(repo_root), str(repo_root / "backend")]
    if worker_env.get("PYTHONPATH"):
        paths.append(worker_env["PYTHONPATH"])
    worker_env["PYTHONPATH"] = os.pathsep.join(paths)
    worker_env["REDIS_URL"] = redis_url
    worker_env["CELERY_BROKER_URL"] = redis_url
    worker_env["CELERY_RESULT_BACKEND"] = redis_url

    redis = Redis.from_url(redis_url, decode_responses=True)
    worker_log_path = tmp_path / "celery-redelivery-worker.log"
    worker_log = worker_log_path.open("w", encoding="utf-8")
    worker: subprocess.Popen | None = None
    worker_container: str | None = None

    def log_text() -> str:
        worker_log.flush()
        return worker_log_path.read_text(encoding="utf-8", errors="replace")

    try:
        assert redis.ping() is True
        assert redis.delete(attempts_key, deliveries_key) == 0
        worker_command = [
                sys.executable, "-m", "celery", "-A",
                "p06_broker_redelivery_probe:app", "worker",
                "--pool=prefork", "--concurrency=1", "--loglevel=INFO",
                f"--hostname=p06-redelivery-{uuid.uuid4().hex[:8]}@%h",
                "--without-gossip", "--without-mingle", "--without-heartbeat",
                "-Q", queue_name,
            ]
        if sys.platform == "win32":
            # Prefork is a POSIX execution model. Run the task child in a
            # separate Linux container, pointed only at disposable Redis.
            image_result = subprocess.run(
                ["docker", "inspect", "vfstr_backend", "--format", "{{.Image}}"],
                capture_output=True, text=True, timeout=10, check=True,
            )
            worker_container = f"p06-redelivery-worker-{uuid.uuid4().hex}"
            worker_command = [
                "docker", "run", "--name", worker_container,
                "--label", "timetable.redelivery-test=true",
                "--mount", f"type=bind,source={repo_root},target=/workspace,readonly",
                "--mount", f"type=bind,source={tmp_path},target=/probe,readonly",
                "-w", "/workspace",
                "-e", "PYTHONPATH=/probe:/workspace:/workspace/backend",
                "-e", f"REDIS_URL=redis://host.docker.internal:{redis_port}/0",
                "-e", f"CELERY_BROKER_URL=redis://host.docker.internal:{redis_port}/0",
                image_result.stdout.strip(),
                "python", "-m", "celery", "-A", "p06_broker_redelivery_probe:app",
                "worker", "--pool=prefork", "--concurrency=1", "--loglevel=INFO",
                "--without-gossip", "--without-mingle", "--without-heartbeat",
                "-Q", queue_name,
            ]
        worker = subprocess.Popen(
            worker_command,
            cwd=repo_root,
            env=worker_env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
        )
        ready_deadline = time.monotonic() + 30
        while time.monotonic() < ready_deadline:
            assert worker.poll() is None, f"Disposable Celery worker exited early:\n{log_text()}"
            if "ready." in log_text().lower():
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Disposable Celery worker did not become ready:\n{log_text()}")

        # Publish exactly one message. No task retry or second publish is used;
        # the second execution must come from broker redelivery after child loss.
        from celery import Celery

        publisher = Celery(
            "p06_redelivery_probe_publisher",
            broker=redis_url,
            backend=None,
            set_as_current=False,
            fixups=[],
        )
        result = publisher.send_task(
            task_name,
            args=[attempts_key, deliveries_key, task_id],
            task_id=task_id,
            queue=queue_name,
            routing_key=queue_name,
            ignore_result=True,
            retry=False,
        )
        assert result.id == task_id

        deadline = time.monotonic() + 45
        deliveries: list[dict] = []
        while time.monotonic() < deadline:
            raw = redis.lrange(deliveries_key, 0, -1)
            assert isinstance(raw, list)
            deliveries = [json.loads(item) for item in raw]
            if len(deliveries) >= 2 and f"Task {task_name}[{task_id}] succeeded" in log_text():
                break
            assert worker.poll() is None, f"Celery worker exited during recovery:\n{log_text()}"
            time.sleep(0.1)

        assert len(deliveries) == 2, (
            "Expected one original execution and one broker redelivery; "
            f"observed {deliveries!r}. Worker log:\n{log_text()}"
        )
        assert [item["attempt"] for item in deliveries] == [1, 2], deliveries
        assert [item["task_id"] for item in deliveries] == [task_id, task_id], deliveries
        assert deliveries[0]["redelivered"] is False, deliveries
        assert deliveries[1]["redelivered"] is True, deliveries
        assert f"Task {task_name}[{task_id}] succeeded" in log_text(), log_text()
        assert worker.poll() is None, "The parent Celery worker should survive the task-child loss"
    finally:
        if worker_container is not None:
            subprocess.run(["docker", "stop", "--time", "10", worker_container],
                           capture_output=True, text=True, timeout=20)
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=15)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=10)
        worker_log.close()
        redis.delete(attempts_key, deliveries_key)
        redis.close()
