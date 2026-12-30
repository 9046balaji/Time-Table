"""Disposable PostgreSQL/Redis resources shared by the pytest router.

Only pg_dump reads the explicitly named existing source clone. All mutations,
role changes and migrations happen on a new labelled server, never production.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time
import uuid


def _default_test_pool_lock_path(pool_label: str) -> Path:
    lock_root = Path(os.getenv("TIMETABLE_TEST_LOCK_DIR", tempfile.gettempdir()))
    lock_root.mkdir(parents=True, exist_ok=True)
    return lock_root / f"timetable-test-pool-{pool_label}.lock"


@contextmanager
def _pool_file_lock(lock_path: Path, timeout_seconds: float = 180.0, run_id: str = ""):
    """Acquire an exclusive cross-process lock for the shared PG/Redis test pool."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    acquired = False
    deadline = time.monotonic() + timeout_seconds
    try:
        while not acquired:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Timed out after {timeout_seconds:.1f}s waiting for test-pool lock {lock_path}"
                    )
                time.sleep(0.1)
        handle.seek(0)
        handle.truncate()
        handle.write(f"run_id={run_id} pid={os.getpid()} ts={time.time():.3f}\n".encode("utf-8"))
        handle.flush()
        yield {"lock_path": str(lock_path), "lock_acquired": True}
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


async def seed_clone_credentials(password, env, postgres_port):
    import asyncpg
    from argon2 import PasswordHasher
    connection = await asyncpg.connect(user="codex", password=password, host="127.0.0.1",
                                        port=postgres_port, database="phase1_staging_clone")
    try:
        revision = await connection.fetchval("SELECT version_num FROM alembic_version")
        if revision != "20261111_tenant_fk_integrity":
            raise RuntimeError("Source clone does not match the required frozen Phase 1 revision")
        for role, prefix in [("ADMIN", "PHASE1A_ADMIN"), ("DEPT_COORDINATOR", "PHASE1A_COORDINATOR")]:
            row = await connection.fetchrow("SELECT id,email FROM users WHERE institution_id=1 AND is_active AND role=$1 ORDER BY id LIMIT 1", role)
            if not row:
                raise RuntimeError(f"Disposable clone lacks active {role} fixture")
            clear = secrets.token_urlsafe(32)
            await connection.execute("UPDATE users SET password_hash=$1 WHERE id=$2", PasswordHasher().hash(clear), row["id"])
            env[prefix + "_EMAIL"], env[prefix + "_PASSWORD"] = row["email"], clear
        return {"revision": revision, "institutions": await connection.fetchval("SELECT count(*) FROM institutions"),
                "source": "vfstr_postgres/phase1_staging_clone (read-only pg_dump)",
                "mutations": "temporary server only; clone-only credential reset"}
    finally:
        await connection.close()


@contextmanager
def fixture_dump_directory(output: Path, preserve_artifacts: bool):
    """Keep fixture archives under the run report when preservation is requested."""
    output.mkdir(parents=True, exist_ok=True)
    if preserve_artifacts:
        directory = output / f"timetable-test-clone-{uuid.uuid4().hex}"
        directory.mkdir()
        yield directory
        return
    with tempfile.TemporaryDirectory(dir=output, prefix="timetable-test-clone-") as temporary:
        yield Path(temporary)


@contextmanager
def disposable_databases(output: Path, preserve_artifacts: bool = False):
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI is required to prepare disposable database environments")
    run_id = uuid.uuid4().hex
    postgres_port = int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
    if postgres_port not in {15433, 15434, 16433}:
        raise ValueError("TIMETABLE_TEST_POSTGRES_PORT must be a designated loopback test port")
    redis_port = int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
    if redis_port not in {16379, 16380, 16381}:
        raise ValueError("TIMETABLE_TEST_REDIS_PORT must be a designated loopback test port")
    pg, redis = "timetable-test-pg-shared", "timetable-test-redis-shared"
    pool_label = "shared"
    lock_timeout = float(os.getenv("TIMETABLE_TEST_LOCK_TIMEOUT", "180"))
    lock_path = _default_test_pool_lock_path(pool_label)
    # Use one ephemeral, ASCII-alphanumeric credential per run for the isolated
    # test PostgreSQL roles so every run remains credential-isolated while
    # reusing the same persistent PG/Redis container pair.
    password = secrets.token_hex(32)
    env = os.environ.copy()
    env.update(POSTGRES_USER="codex", POSTGRES_PASSWORD=password,
               PYTHONIOENCODING="utf-8", REDIS_URL=f"redis://127.0.0.1:{redis_port}/0",
               TIMETABLE_PYTEST_CHILD="1")
    created = []
    dump_cleaned = False
    error_message = None
    with _pool_file_lock(lock_path, timeout_seconds=lock_timeout, run_id=run_id) as lock_info:
        try:
            pg_image = docker("inspect", "vfstr_postgres", "--format", "{{.Image}}", capture_output=True, text=True).stdout.strip()
            redis_image = docker("inspect", "vfstr_redis", "--format", "{{.Image}}", capture_output=True, text=True).stdout.strip()
            for name, image, port, extra in [
                (pg, pg_image, f"127.0.0.1:{postgres_port}:5432", ["-e", "POSTGRES_USER", "-e", "POSTGRES_PASSWORD"]),
                (redis, redis_image, f"127.0.0.1:{redis_port}:6379", []),
            ]:
                inspect_res = subprocess.run(
                    ["docker", "inspect", name, "--format", '{{.State.Running}}|{{index .Config.Labels "timetable.test-pool"}}'],
                    capture_output=True, text=True,
                )
                created.append(name)
                if inspect_res.returncode == 0:
                    running, lbl = (inspect_res.stdout.strip().split("|", 1) + [""])[:2]
                    if lbl != pool_label:
                        raise RuntimeError(f"Refusing to reuse container {name}: unexpected test-pool label {lbl!r}")
                    if running != "true":
                        docker("start", name, env=env, capture_output=True)
                else:
                    docker("run", "-d", "--name", name, "--label", f"timetable.test-pool={pool_label}",
                           "--label", f"timetable.test-run={run_id}",
                           "-p", port, *extra, image, env=env, capture_output=True)
            for _ in range(60):
                ready = subprocess.run(["docker", "exec", pg, "pg_isready", "-h", "127.0.0.1", "-U", "codex"], capture_output=True)
                if ready.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("Disposable PostgreSQL did not become ready")
            # Reset Redis state completely for the new run.
            docker("exec", redis, "redis-cli", "FLUSHALL", capture_output=True)
            # Ensure roles exist with fresh ephemeral password, and cleanly recreate both DBs.
            sql = f"""
            DO $$
            BEGIN
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'vfstr') THEN
                CREATE ROLE vfstr NOLOGIN SUPERUSER;
              END IF;
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_auth_lookup') THEN
                CREATE ROLE timetable_auth_lookup NOLOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT;
              END IF;
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
                CREATE ROLE timetable_app LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT NOCREATEDB NOCREATEROLE PASSWORD '{password}';
              ELSE
                ALTER ROLE timetable_app WITH PASSWORD '{password}';
              END IF;
              ALTER ROLE codex WITH PASSWORD '{password}';
            END
            $$;
            SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('phase1_staging_clone', 'master_test') AND pid <> pg_backend_pid();
            DROP DATABASE IF EXISTS phase1_staging_clone;
            DROP DATABASE IF EXISTS master_test;
            CREATE DATABASE phase1_staging_clone;
            CREATE DATABASE master_test;
            """
            docker("exec", "-i", pg, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "codex", "-d", "postgres",
                   input=sql.encode(), capture_output=True)
            with fixture_dump_directory(output, preserve_artifacts) as fixture_directory:
                dump = fixture_directory / "fixture.dump"
                with dump.open("wb") as handle:
                    docker("exec", "vfstr_postgres", "pg_dump", "-U", "vfstr", "-Fc", "-d", "phase1_staging_clone", stdout=handle, stderr=subprocess.PIPE)
                if preserve_artifacts:
                    dump_digest = hashlib.sha256(dump.read_bytes()).hexdigest().upper()
                    (output / "fixture_dump_manifest.json").write_text(json.dumps({
                        "path": str(dump), "size_bytes": dump.stat().st_size, "sha256": dump_digest,
                        "preserved": True,
                    }, indent=2), encoding="utf-8")
                docker("cp", str(dump), f"{pg}:/tmp/fixture.dump", capture_output=True)
                try:
                    for database in ("phase1_staging_clone", "master_test"):
                        restored = subprocess.run(["docker", "exec", pg, "pg_restore", "--exit-on-error", "-U", "codex", "-d", database, "/tmp/fixture.dump"], capture_output=True)
                        if restored.returncode:
                            raise RuntimeError(f"Failed to restore disposable {database}; source fixture/schema prerequisites need review")
                finally:
                    rm_res = subprocess.run(["docker", "exec", pg, "rm", "-f", "/tmp/fixture.dump"], capture_output=True)
                    dump_cleaned = (rm_res.returncode == 0)
            clone = f"postgresql+asyncpg://timetable_app:{password}@127.0.0.1:{postgres_port}/phase1_staging_clone"
            for phase in "ABCDEG":
                env[f"PHASE1{phase}_CLONE_DATABASE_URL"] = clone
            env["FACULTY_AUDIT_DATABASE_URL"] = clone
            provenance = asyncio.run(seed_clone_credentials(password, env, postgres_port))
            if preserve_artifacts:
                provenance["fixture_dump_path"] = str(dump)
                provenance["fixture_dump_sha256"] = dump_digest
                provenance["fixture_dump_preserved"] = True
            output.mkdir(parents=True, exist_ok=True)
            (output / "database_provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
            master = env.copy()
            url = f"postgresql+asyncpg://codex:{password}@127.0.0.1:{postgres_port}/master_test"
            master.update(MASTER_TEST_POSTGRES_URL=url, DATABASE_URL=url, MIGRATION_DATABASE_URL=url,
                          TIMETABLE_APP_PASSWORD=password)
            yield env, master
        except BaseException as exc:
            error_message = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            stopped = []
            for name in reversed(created):
                inspection = subprocess.run(["docker", "inspect", name, "--format", '{{index .Config.Labels "timetable.test-pool"}}'], capture_output=True, text=True)
                if inspection.returncode:
                    continue  # docker run may have failed before creating anything.
                if inspection.stdout.strip() != pool_label:
                    raise RuntimeError("Refusing cleanup: shared test container label mismatch")
                # Stop the reusable test container so future runs reuse it without sprawl.
                docker("stop", name, capture_output=True)
                stopped.append(name)
            output.mkdir(parents=True, exist_ok=True)
            (output / "cleanup.json").write_text(json.dumps({
                "run_id": run_id,
                "created": created,
                "stopped": stopped,
                "removed": [],
                "reusable_pool": True,
                "dump_cleaned": dump_cleaned,
                "lock_path": lock_info["lock_path"],
                "lock_acquired": lock_info["lock_acquired"],
                "error": error_message,
            }), encoding="utf-8")
