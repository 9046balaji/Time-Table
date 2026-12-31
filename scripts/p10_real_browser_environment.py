"""Run the opt-in P10 real browser flow against only owned disposable services.

The isolated Docker network is internal (no external egress), PostgreSQL and
Redis start empty, and cleanup is limited to resources carrying this run's
unique Docker ownership label. Shutdown stops but retains every created
container, volume, network and artifact under logs/p10-real-browser/<run-id>/.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time
import uuid
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
LABEL_KEY = "timetable.p10.run"


class HarnessError(RuntimeError):
    pass


def write_json_once(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")


def capture_once(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        timeout: int = 120, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        env=env,
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise HarnessError(
            f"Command failed ({result.returncode}): {Path(command[0]).name}; output tail:\n"
            + "\n".join(result.stdout.splitlines()[-50:])
        )
    return result


def docker(*args: str, timeout: int = 120, check: bool = True) -> str:
    result = subprocess.run(
        ["docker", *args], text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )
    if check and result.returncode:
        raise HarnessError(
            f"Docker command failed ({result.returncode}): docker {args[0]}; output tail:\n"
            + "\n".join(result.stdout.splitlines()[-50:])
        )
    return result.stdout.strip()


def source_mounts(output_dir: Path) -> list[str]:
    # Backend sources and dependencies are frozen into the unique P10 image.
    # Only the run-specific artifact directory is a writable host bind mount.
    return ["--mount", f"type=bind,source={output_dir.resolve().as_posix()},target=/app/logs"]


def wait_docker_exec(container: str, command: list[str], *, timeout: int, check: bool = True) -> str:
    deadline = time.monotonic() + timeout
    last = "not ready"
    while time.monotonic() < deadline:
        result = subprocess.run(["docker", "exec", container, *command], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip()
        last = (result.stdout + result.stderr).strip()
        time.sleep(1)
    if check:
        raise HarnessError(f"Container readiness timed out: {container}; last output={last[-800:]}")
    return last


def docker_label_value(resource: str, name: str) -> str | None:
    kind = "container" if resource.startswith("container:") else "network"
    resource_name = resource.split(":", 1)[1]
    labels_path = ".Config.Labels" if kind == "container" else ".Labels"
    output = docker(kind, "inspect", resource_name, "--format",
                    f"{{{{index {labels_path} \"{LABEL_KEY}\"}}}}", check=False)
    if not output or output == "<no value>":
        return None
    return output


def create_internal_network(name: str, run_id: str) -> str:
    """Create an owned internal /24 in the inspected, currently unused 10.250/16 lane."""
    existing_subnets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    network_ids = docker("network", "ls", "--quiet").splitlines()
    for network_id in network_ids:
        raw_subnets = docker("network", "inspect", network_id, "--format",
                             "{{range .IPAM.Config}}{{.Subnet}} {{end}}", check=False)
        for value in raw_subnets.split():
            try:
                existing_subnets.append(ipaddress.ip_network(value, strict=False))
            except ValueError as exc:
                raise HarnessError(f"Could not parse existing Docker network subnet {value!r}") from exc

    start = int(hashlib.sha256(run_id.encode("ascii")).hexdigest()[:2], 16)
    failures: list[str] = []
    for offset in range(256):
        third_octet = (start + offset) % 256
        subnet = ipaddress.ip_network(f"10.250.{third_octet}.0/24")
        if any(subnet.overlaps(existing) for existing in existing_subnets):
            continue
        result = subprocess.run(
            ["docker", "network", "create", "--internal", "--subnet", str(subnet),
             "--label", f"{LABEL_KEY}={run_id}", "--label", "timetable.p10.kind=isolated-network", name],
            text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, check=False,
        )
        if result.returncode == 0:
            return name
        failures.append(f"{subnet}: {result.stdout.strip()[-300:]}")
        if "overlap" not in result.stdout.lower() and "pool overlaps" not in result.stdout.lower():
            raise HarnessError(f"Could not create isolated P10 Docker network: {result.stdout.strip()}")
    raise HarnessError("No unused 10.250/16 /24 available for the internal P10 network. "
                       + "; ".join(failures[-5:]))


def assert_new_resource_names(names: list[tuple[str, str]], images: list[str]) -> None:
    """Refuse every name/tag collision instead of reusing or retagging anything."""
    for kind, name in names:
        if kind == "network":
            existing = docker("network", "ls", "--filter", f"name=^{name}$", "--format", "{{.Name}}")
        else:
            existing = docker("ps", "--all", "--filter", f"name=^{name}$", "--format", "{{.Names}}")
        if name in existing.splitlines():
            raise HarnessError(f"Refusing P10 resource-name collision; existing {kind} {name} is preserved.")
    for image in images:
        existing = docker("image", "ls", "--quiet", image)
        if existing.strip():
            raise HarnessError(f"Refusing P10 image-tag collision; existing image {image} is preserved.")


def stop_owned_resources(containers: list[str], network: str | None, run_id: str,
                         output_dir: Path, capture_logs: bool) -> dict[str, Any]:
    logs_saved: list[str] = []
    stopped: list[str] = []
    errors: list[str] = []
    for name in reversed(containers):
        owner = docker_label_value(f"container:{name}", name)
        if owner is None:
            continue
        if owner != run_id:
            errors.append(f"Refused to stop {name}: run label mismatch")
            continue
        if capture_logs:
            result = subprocess.run(["docker", "logs", name], text=True, encoding="utf-8", errors="replace",
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
            if result.returncode == 0:
                path = output_dir / f"{name}.log"
                try:
                    capture_once(path, result.stdout)
                    logs_saved.append(path.name)
                except FileExistsError:
                    errors.append(f"Preserved preexisting log artifact: {path.name}")
        state = docker("inspect", name, "--format", "{{.State.Running}}", check=False)
        if state == "true":
            result = subprocess.run(["docker", "stop", "--timeout", "15", name],
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
            if result.returncode == 0:
                stopped.append(name)
            else:
                errors.append(f"Could not stop owned container {name}: {result.stdout[-500:]}")

    network_retained = False
    if network:
        owner = docker_label_value(f"network:{network}", network)
        if owner is not None:
            if owner != run_id:
                errors.append(f"Refused to alter network {network}: run label mismatch")
            else:
                network_retained = True
    return {"created_containers": containers, "stopped_containers": stopped,
            "containers_retained": True, "volumes_retained": True,
            "network": network, "network_retained": network_retained,
            "logs_retained": logs_saved, "errors": errors}


def create_container_name(prefix: str, run_id: str) -> str:
    unique_suffix = run_id.rsplit("-", 1)[-1]
    return f"timetable-p10-{prefix}-{unique_suffix}"


def p10_bootstrap_environment(run_id: str, database_name: str, admin_password: str,
                              app_password: str, secret_key: str) -> dict[str, str]:
    if not re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{10}", run_id):
        raise HarnessError("P10 bootstrap run ID must match the strict timestamp plus 10-hex format.")
    if not re.fullmatch(r"p07_fresh_[0-9a-f]{12}", database_name):
        raise HarnessError("P10 bootstrap database must match p07_fresh_<12 lowercase hex>.")
    target_url = f"postgresql+asyncpg://codex:{admin_password}@p10-postgres:5432/{database_name}"
    return {
        "P07_BOOTSTRAP_DATABASE_URL": target_url,
        "P07_BOOTSTRAP_P10_NETWORK": run_id,
        "MIGRATION_DATABASE_URL": target_url,
        "TIMETABLE_APP_PASSWORD": app_password,
        "SECRET_KEY": secret_key,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    }


def wait_internal_api(api_container: str, path: str, *, timeout: int,
                      expected_status: str) -> dict[str, Any]:
    """Probe the isolated API from inside its container; internal networks publish no host port."""
    if not path.startswith("/") or "\n" in path or "'" in path:
        raise HarnessError("P10 API readiness path is malformed.")
    probe = """import json, sys, urllib.error, urllib.request
url = 'http://127.0.0.1:8000' + sys.argv[1]
try:
    response = urllib.request.urlopen(url, timeout=4)
    code, body = response.status, response.read()
except urllib.error.HTTPError as exc:
    code, body = exc.code, exc.read()
print(json.dumps({'http_status': code, 'payload': json.loads(body.decode('utf-8'))}))
"""
    deadline = time.monotonic() + timeout
    last_error = "no response"
    while time.monotonic() < deadline:
        try:
            raw = docker("exec", api_container, "/opt/venv/bin/python", "-c", probe, path,
                         timeout=10, check=False)
            payload = json.loads(raw.splitlines()[-1])
            body = payload.get("payload")
            if payload.get("http_status") == 200 and isinstance(body, dict) and body.get("status") == expected_status:
                return body
            last_error = f"HTTP {payload.get('http_status')}: {body}"
        except (HarnessError, json.JSONDecodeError, IndexError, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(2)
    raise HarnessError(f"Readiness timed out for isolated API path {path}: {last_error}")


def run_harness(output_dir: Path, run_id: str) -> int:
    created_containers: list[str] = []
    network: str | None = None
    api_name = create_container_name("api", run_id)
    worker_name = create_container_name("worker", run_id)
    postgres_name = create_container_name("pg", run_id)
    redis_name = create_container_name("redis", run_id)
    migration_name = create_container_name("migrate", run_id)
    browser_name = create_container_name("browser", run_id)
    selected_image = None
    browser_image = None
    outcome: dict[str, Any] = {"run_id": run_id, "status": "starting", "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    runner_log = output_dir / "runner.log"

    def record(message: str) -> None:
        with runner_log.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(message.rstrip() + "\n")
        print(message.encode("ascii", "backslashreplace").decode("ascii"), flush=True)

    try:
        if not (ROOT / "frontend" / "node_modules" / "typescript" / "bin" / "tsc").is_file():
            raise HarnessError("Frontend node_modules are unavailable; install dependencies before P10.")
        if not (ROOT / "frontend" / "node_modules" / "@playwright" / "test" / "cli.js").is_file():
            raise HarnessError("Playwright dependencies are unavailable; install frontend dependencies before P10.")
        node = shutil.which("node")
        if not node:
            raise HarnessError("Node.js is required for type-check and Playwright execution.")
        if not (ROOT / "scripts" / "p07_postgres_bootstrap.py").is_file():
            raise HarnessError("Guarded P07 fresh-database bootstrap script is unavailable.")
        if not (ROOT / "backend" / "Dockerfile").is_file() or not (ROOT / "backend" / "requirements.txt").is_file():
            raise HarnessError("Current backend Dockerfile and pinned requirements are required for the disposable P10 image.")

        record("Running frontend type-check before creating disposable services.")
        try:
            checked = run([node, "node_modules/typescript/bin/tsc", "--noEmit"], cwd=ROOT / "frontend", timeout=300)
            capture_once(output_dir / "typecheck.log", checked.stdout)
        except HarnessError as exc:
            capture_once(output_dir / "typecheck.log", str(exc) + "\n")
            raise

        browser_image = f"vfstr-p10-playwright:1.61.1-{run_id.rsplit('-', 1)[-1]}"
        selected_image = f"vfstr-p10-backend:{run_id.rsplit('-', 1)[-1]}"
        network = create_container_name("net", run_id)
        resource_names = [
            ("network", network),
            ("container", postgres_name),
            ("container", redis_name),
            ("container", migration_name),
            ("container", api_name),
            ("container", worker_name),
            ("container", browser_name),
        ]
        assert_new_resource_names(resource_names, [browser_image, selected_image])
        write_json_once(output_dir / "resource_manifest.json", {
            "run_id": run_id,
            "owner_label": {LABEL_KEY: run_id},
            "planned_containers": [postgres_name, redis_name, migration_name, api_name, worker_name, browser_name],
            "planned_network": network,
            "planned_test_images": [browser_image, selected_image],
            "live_resource_policy": "Read-only inspect of PostgreSQL/Redis image tags only; no live container is exec'd, restarted, remounted, or written.",
            "laya_policy": "No Laya container, image, volume, or endpoint is referenced or changed.",
            "retention_policy": "Stop only run-label-owned P10 containers; retain containers, image tags, network, volumes, and logs. Never remove resources.",
        })
        image_build_command = [
            "docker", "build", "--pull", "--progress=plain",
            "--file", str(ROOT / "frontend" / "Dockerfile.p10"),
            "--tag", browser_image,
            "--label", f"timetable.p10.runner={run_id}",
            str(ROOT / "frontend"),
        ]
        record(f"Building the test-only browser image {browser_image} from the pinned official Playwright 1.61.1 base.")
        try:
            built = subprocess.run(image_build_command, text=True, encoding="utf-8", errors="replace",
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800, check=False)
        except subprocess.TimeoutExpired as exc:
            capture_once(output_dir / "browser-image-build.log", f"Timed out after 1800 seconds: {exc}\n")
            raise HarnessError("P10 browser image build timed out; see browser-image-build.log.") from exc
        capture_once(output_dir / "browser-image-build.log", built.stdout)
        if built.returncode:
            raise HarnessError(
                f"P10 browser image build failed ({built.returncode}); full output is in browser-image-build.log."
            )

        backend_build_command = [
            "docker", "build", "--pull", "--progress=plain",
            "--file", str(ROOT / "backend" / "Dockerfile"),
            "--tag", selected_image,
            "--label", f"timetable.p10.backend={run_id}",
            str(ROOT / "backend"),
        ]
        record(f"Building disposable backend image {selected_image} from frozen source and pinned requirements.")
        try:
            backend_built = subprocess.run(backend_build_command, text=True, encoding="utf-8", errors="replace",
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=2400, check=False)
        except subprocess.TimeoutExpired as exc:
            capture_once(output_dir / "backend-image-build.log", f"Timed out after 2400 seconds: {exc}\n")
            raise HarnessError("Disposable P10 backend image build timed out; see backend-image-build.log.") from exc
        capture_once(output_dir / "backend-image-build.log", backend_built.stdout)
        if backend_built.returncode:
            raise HarnessError(
                f"Disposable P10 backend image build failed ({backend_built.returncode}); full output is in backend-image-build.log."
            )

        # The existing live PostgreSQL/Redis containers are inspected only for
        # immutable image tags. No live container is exec'd, restarted or remounted.
        postgres_image = docker("inspect", "vfstr_postgres", "--format", "{{.Config.Image}}")
        redis_image = docker("inspect", "vfstr_redis", "--format", "{{.Config.Image}}")
        for image in (postgres_image, redis_image, selected_image):
            docker("image", "inspect", image)
        create_internal_network(network, run_id)
        network_subnet = docker("network", "inspect", network, "--format",
                                 "{{range .IPAM.Config}}{{.Subnet}}{{end}}")
        record(f"Created isolated internal network {network} on non-overlapping subnet {network_subnet}.")

        pg_admin_password = secrets.token_hex(32)
        app_password = secrets.token_hex(32)
        secret_key = secrets.token_hex(48)
        database_name = f"p07_fresh_{uuid.uuid4().hex[:12]}"
        if not re.fullmatch(r"p07_fresh_[0-9a-f]{12}", database_name):
            raise HarnessError("Generated database name did not match the P07 disposable target guard.")
        api_origin = "http://p10-api:8000"
        frontend_origin = "http://127.0.0.1:3138"
        app_url_async = f"postgresql+asyncpg://timetable_app:{app_password}@p10-postgres:5432/{database_name}"
        app_url_sync = f"postgresql://timetable_app:{app_password}@p10-postgres:5432/{database_name}"
        origins = json.dumps([frontend_origin, "http://localhost:3138"])
        isolated_env = {
            "DATABASE_URL": app_url_async,
            "SYNC_DATABASE_URL": app_url_sync,
            "TIMETABLE_APP_PASSWORD": app_password,
            "REDIS_URL": "redis://p10-redis:6379/0",
            "CELERY_BROKER_URL": "redis://p10-redis:6379/0",
            "CELERY_RESULT_BACKEND": "redis://p10-redis:6379/1",
            "SECRET_KEY": secret_key,
            "ALLOWED_ORIGINS": origins,
            "DECISION_ENGINE_BACKEND": "disabled",
            "LAYA_SERVICE_URL": "http://p10-laya-disabled.invalid:1",
            "WHATSAPP_GATEWAY_MODE": "console",
            "LOG_DIR": "/app/logs",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "USE_TF": "0",
            "RUN_LAYA_SERVICE_TESTS": "0",
            "RUN_LIVE_PROVIDER_TESTS": "0",
        }

        def add_environment(command: list[str], values: dict[str, str]) -> list[str]:
            for key, value in values.items():
                command.extend(["-e", f"{key}={value}"])
            return command

        pg_command = ["docker", "run", "--detach", "--name", postgres_name,
                      "--label", f"{LABEL_KEY}={run_id}", "--label", "timetable.p10.kind=postgres",
                      "--network", network, "--network-alias", "p10-postgres",
                      "-e", "POSTGRES_USER=codex", "-e", f"POSTGRES_PASSWORD={pg_admin_password}",
                      "-e", f"POSTGRES_DB={database_name}", postgres_image]
        docker(*pg_command[1:])
        created_containers.append(postgres_name)

        redis_command = ["docker", "run", "--detach", "--name", redis_name,
                         "--label", f"{LABEL_KEY}={run_id}", "--label", "timetable.p10.kind=redis",
                         "--network", network, "--network-alias", "p10-redis", redis_image]
        docker(*redis_command[1:])
        created_containers.append(redis_name)
        record(f"Started empty, isolated PG/Redis resources under run label {run_id}.")
        wait_docker_exec(postgres_name, ["pg_isready", "-h", "127.0.0.1", "-U", "codex"], timeout=90)
        wait_docker_exec(redis_name, ["redis-cli", "ping"], timeout=90)
        docker("exec", postgres_name, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "codex", "-d", database_name,
               "-c", "CREATE ROLE vfstr NOLOGIN SUPERUSER;")
        docker("exec", postgres_name, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "codex", "-d", database_name,
               "-c", "CREATE ROLE timetable_auth_lookup NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;")
        docker("exec", postgres_name, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "codex", "-d", database_name,
               "-c", f"CREATE ROLE timetable_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD '{app_password}';")

        bootstrap_env = p10_bootstrap_environment(
            run_id, database_name, pg_admin_password, app_password, secret_key,
        )
        migration_mounts = [
            (ROOT / "scripts" / "p07_postgres_bootstrap.py", "/app/scripts/p07_postgres_bootstrap.py"),
            (ROOT / "backend" / "alembic", "/app/backend/alembic"),
            (ROOT / "backend" / "alembic.ini", "/app/backend/alembic.ini"),
        ]
        migration_command = ["docker", "run", "--name", migration_name,
                             "--label", f"{LABEL_KEY}={run_id}", "--label", "timetable.p10.kind=migration",
                             "--network", network]
        for source, target in migration_mounts:
            if not source.exists():
                raise HarnessError(f"Required guarded bootstrap mount is missing: {source}")
            migration_command.extend(["--mount", f"type=bind,source={source.resolve().as_posix()},target={target},readonly"])
        migration_command = add_environment(migration_command, bootstrap_env)
        migration_command.extend([selected_image, "python", "/app/scripts/p07_postgres_bootstrap.py", "--bootstrap"])
        record(f"Loading the checksum-verified P07 schema baseline and migrating {database_name} to Alembic head.")
        created_containers.append(migration_name)
        try:
            migrated = run(migration_command, timeout=900)
            capture_once(output_dir / "migration.log", migrated.stdout)
        except HarnessError as exc:
            capture_once(output_dir / "migration.log", str(exc) + "\n")
            raise

        # The P07 SQL schema baseline intentionally contains no ACL statements.
        # It is stamped at 20261111_tenant_fk_integrity, so the earlier RLS
        # migrations that grant the application role table access are skipped.
        # Recreate their baseline grants in this disposable DB, then reinstate
        # the later append-only / catalogue protections expected at Alembic head.
        record("Applying isolated timetable_app baseline grants and restoring head-level revokes.")
        app_acl_sql = """GRANT USAGE ON SCHEMA public TO timetable_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO timetable_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO timetable_app;
ALTER DEFAULT PRIVILEGES FOR ROLE codex IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO timetable_app;
ALTER DEFAULT PRIVILEGES FOR ROLE codex IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO timetable_app;
GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app;
REVOKE CREATE ON SCHEMA public FROM timetable_app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.solve_jobs FROM timetable_app;
REVOKE UPDATE, DELETE, TRUNCATE ON public.solve_job_events FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.agent_workflow_checkpoints FROM timetable_app;
REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_candidate_snapshots FROM timetable_app;
REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_events FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.academic_policy_versions FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.academic_policy_events FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.substitute_offers FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.substitute_offer_outbox FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.calendar_publication_approvals FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.calendar_event_series FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.calendar_occurrence_mutations FROM timetable_app;
REVOKE DELETE, TRUNCATE ON public.calendar_exception_outbox FROM timetable_app;
"""
        app_acl = run(["docker", "exec", postgres_name, "psql", "-X", "-v", "ON_ERROR_STOP=1",
                       "-U", "codex", "-d", database_name, "-c", app_acl_sql], timeout=60)
        capture_once(output_dir / "application-role-acl.log", app_acl.stdout)

        def app_container(name: str, kind: str, command_args: list[str], *, network_alias: str | None = None,
                          disable_inherited_healthcheck: bool = False) -> None:
            container_command = ["docker", "run", "--detach", "--name", name,
                                 "--label", f"{LABEL_KEY}={run_id}", "--label", f"timetable.p10.kind={kind}",
                                 "--network", network]
            if disable_inherited_healthcheck:
                # The backend image's default healthcheck probes HTTP :8000;
                # a Celery-only worker intentionally has no HTTP listener.
                container_command.append("--no-healthcheck")
            if network_alias:
                container_command.extend(["--network-alias", network_alias])
            container_command.extend(source_mounts(output_dir))
            container_command = add_environment(container_command, isolated_env)
            container_command.extend([selected_image, *command_args])
            docker(*container_command[1:])
            created_containers.append(name)

        app_container(api_name, "api", ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"],
                      network_alias="p10-api")
        app_container(worker_name, "celery-worker", ["celery", "-A", "backend.tasks.celery_app", "worker",
                                                       "--loglevel=INFO", "--concurrency=1", "--max-tasks-per-child=1"],
                      disable_inherited_healthcheck=True)
        record(f"Waiting for isolated API on the internal DNS alias {api_origin} and its single Celery worker.")
        health = wait_internal_api(api_name, "/health", timeout=180, expected_status="ok")
        if health.get("status") != "ok":
            raise HarnessError(f"Isolated API liveness response was unexpected: {health}")
        decision = health.get("decision_engine") or {}
        if decision.get("status") == "ready" or decision.get("engine") not in {"heuristic_fallback", None}:
            raise HarnessError(f"P10 API unexpectedly initialized a model provider: {decision}")
        ready = wait_internal_api(api_name, "/ready", timeout=120, expected_status="ready")
        if ready.get("status") != "ready":
            raise HarnessError(f"P10 isolated API dependencies are not ready: {ready}")
        jobs_ready = wait_internal_api(api_name, "/ready/jobs", timeout=180, expected_status="ready")
        if jobs_ready.get("status") != "ready":
            raise HarnessError(f"P10 isolated Celery worker is not ready: {jobs_ready}")

        seed_password = secrets.token_urlsafe(32)
        seed_container = ["docker", "exec",
                          "-e", f"P10_ADMIN_DATABASE_URL=postgresql+asyncpg://codex:{pg_admin_password}@p10-postgres:5432/{database_name}",
                          "-e", f"P10_SEED_PASSWORD={seed_password}",
                          api_name, "/opt/venv/bin/python", "/app/scripts/p10_browser_seed.py"]
        try:
            seeded = run(seed_container, timeout=180)
            seed_payload = json.loads(seeded.stdout.splitlines()[-1])
        except (HarnessError, json.JSONDecodeError, IndexError) as exc:
            raise HarnessError(f"P10 synthetic tenant/policy seeding failed: {exc}") from exc
        section_names = seed_payload.get("section_names")
        expected_components = seed_payload.get("expected_components")
        if (seed_payload.get("synthetic") is not True or seed_payload.get("class_only") is not True
                or seed_payload.get("publishable") is not False
                or not isinstance(section_names, list) or len(section_names) != 44
                or len(set(section_names)) != 44
                or seed_payload.get("source_component_count") != 680
                or seed_payload.get("expected_periods") != 1618
                or not isinstance(expected_components, list) or len(expected_components) != 680
                or sum(int(row.get("required_periods", 0)) for row in expected_components) != 1618
                or not re.fullmatch(r"[A-F0-9]{64}", str(seed_payload.get("source_sha256", "")))):
            raise HarnessError("Seed helper did not report the exact synthetic raw 44-section demand fixture.")
        expected_demand = {
            "classification": "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL",
            "source_sha256": seed_payload["source_sha256"],
            "section_names": section_names,
            "component_count": seed_payload["source_component_count"],
            "period_count": seed_payload["expected_periods"],
            "periods_by_component": seed_payload.get("expected_periods_by_component"),
            "components": expected_components,
        }
        write_json_once(output_dir / "expected_class_demand.json", expected_demand)
        capture_once(output_dir / "seed_provenance.json", json.dumps({
            "synthetic": True,
            "institution_id": seed_payload.get("institution_id"),
            "academic_year_id": seed_payload.get("academic_year_id"),
            "section_count": len(section_names),
            "source_component_count": seed_payload.get("source_component_count"),
            "expected_periods": seed_payload.get("expected_periods"),
            "source_sha256": seed_payload.get("source_sha256"),
            "policy": "class-only provisional run; no academic policy approval was created",
            "credentials": "ephemeral; kept only in process memory",
        }, indent=2) + "\n")

        # The real-browser test writes its own result file with exclusive-create
        # semantics. Playwright traces/screenshots stay under this same run dir.
        browser_env = {
            "P10_TEST_ONLY": "1",
            "P10_RUN_ID": run_id,
            "P10_INTERNAL_NETWORK": "1",
            "P10_API_BASE_URL": api_origin,
            "NEXT_PUBLIC_API_URL": api_origin,
            "NEXT_PUBLIC_WS_URL": "ws://p10-api:8000",
            "P10_RESULT_PATH": "/artifacts/real_browser_result.json",
            "P10_PLAYWRIGHT_ARTIFACT_DIR": "/artifacts/playwright",
            "P10_USERNAME": seed_payload["username"],
            "P10_PASSWORD": seed_password,
            "P10_SYNTHETIC_SECTIONS_JSON": json.dumps(section_names),
            "P10_EXPECTED_COMPONENT_COUNT": str(seed_payload["source_component_count"]),
            "P10_EXPECTED_PERIODS": str(seed_payload["expected_periods"]),
            "P10_EXPECTED_PERIODS_BY_COMPONENT_JSON": json.dumps(seed_payload["expected_periods_by_component"]),
            "P10_EXPECTED_SOURCE_SHA256": seed_payload["source_sha256"],
            "P10_FRONTEND_PORT": "3138",
            "P10_TERMINAL_TIMEOUT_MS": "900000",
            "P10_LIVE_API_BASE_URL": (os.environ.get("P10_LIVE_API_BASE_URL")
                                      or os.environ.get("P10_LIVE_BASE_URL")
                                      or "http://127.0.0.1:8080"),
        }
        record(f"Running real Playwright journey inside the isolated network from {frontend_origin} to {api_origin}.")
        browser_command = ["docker", "run", "--name", browser_name,
                           "--label", f"{LABEL_KEY}={run_id}", "--label", "timetable.p10.kind=browser",
                           "--network", network, "--init", "--shm-size=1g", "--workdir", "/app/frontend",
                           "--mount", f"type=bind,source={output_dir.resolve().as_posix()},target=/artifacts"]
        for key, value in browser_env.items():
            browser_command.extend(["-e", f"{key}={value}"])
        browser_command.append(browser_image)
        created_containers.append(browser_name)
        try:
            played = run(browser_command, timeout=1100)
            capture_once(output_dir / "playwright.log", played.stdout)
        except HarnessError as exc:
            capture_once(output_dir / "playwright.log", str(exc) + "\n")
            raise

        outcome.update({"status": "passed", "api_origin": api_origin,
                        "synthetic_section_count": len(section_names),
                        "synthetic_component_count": seed_payload["source_component_count"],
                        "synthetic_expected_periods": seed_payload["expected_periods"],
                        "synthetic_source_sha256": seed_payload["source_sha256"],
                        "database_name": database_name,
                        "frontend_origin": frontend_origin,
                        "source_image_id": selected_image,
                        "browser_image": browser_image})
        record("P10 real browser lifecycle passed against isolated synthetic data.")
        return_code = 0
    except Exception as exc:
        outcome.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        record(f"P10 harness failed: {type(exc).__name__}: {exc}")
        return_code = 1
    finally:
        cleanup = stop_owned_resources(created_containers, network, run_id, output_dir, capture_logs=True)
        outcome["cleanup"] = cleanup
        outcome["completed_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_json_once(output_dir / "runner_result.json", outcome)
        write_json_once(output_dir / "cleanup.json", cleanup)
        if cleanup["errors"]:
            return_code = 1
            record(f"Cleanup reported {len(cleanup['errors'])} error(s); see cleanup.json.")
    return return_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-backend-freeze", action="store_true",
                        help="Required after P11 declares backend code/schema freeze.")
    parser.add_argument("--artifacts-root", type=Path, default=ROOT / "logs" / "p10-real-browser")
    args = parser.parse_args()
    if not args.confirm_backend_freeze:
        parser.error("refusing to run without --confirm-backend-freeze after P11 source freeze")
    if args.artifacts_root.resolve().parent != (ROOT / "logs").resolve() and not args.artifacts_root.resolve().is_relative_to((ROOT / "logs").resolve()):
        parser.error("P10 artifacts must remain under the checkout's logs/ directory")
    if not shutil.which("docker"):
        parser.error("Docker CLI is required")
    run_id = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:10]
    output_dir = args.artifacts_root.resolve() / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    return run_harness(output_dir, run_id)


if __name__ == "__main__":
    raise SystemExit(main())
