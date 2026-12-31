"""Fail-closed guards for destructive operational drill helpers.

These drills mutate/drop databases and, in one case, create/remove a migration
file. They may only be run against a deliberately provisioned local test clone.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse


OPT_IN_VALUE = "I_UNDERSTAND_THIS_IS_DISPOSABLE"
TEST_PORT = "15433"


def require_explicit_drill_opt_in() -> None:
    if os.environ.get("TIMETABLE_ALLOW_DESTRUCTIVE_DRILL") != OPT_IN_VALUE:
        raise RuntimeError(
            "Refusing destructive drill: set TIMETABLE_ALLOW_DESTRUCTIVE_DRILL="
            f"{OPT_IN_VALUE} only in an isolated disposable test environment."
        )


def require_disposable_database_name(database: str) -> None:
    if not re.fullmatch(r"disposable_[A-Za-z0-9_]+", database):
        raise RuntimeError(
            "Refusing destructive drill: database name must match disposable_[A-Za-z0-9_]+."
        )


def require_disposable_database_url(variable: str) -> str:
    require_explicit_drill_opt_in()
    value = os.environ.get(variable)
    if not value:
        raise RuntimeError(f"Refusing destructive drill: {variable} must be set explicitly.")
    parsed = urlparse(value)
    database = (parsed.path or "").lstrip("/")
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+asyncpg"}:
        raise RuntimeError(f"Refusing destructive drill: {variable} is not a PostgreSQL URL.")
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or str(parsed.port) != TEST_PORT:
        raise RuntimeError(
            f"Refusing destructive drill: {variable} must target loopback port {TEST_PORT}; "
            "container DNS names and live service ports are prohibited."
        )
    try:
        require_disposable_database_name(database)
    except RuntimeError:
        raise RuntimeError(
            f"Refusing destructive drill: invalid disposable database name {database!r}."
        ) from None
    return value


def require_disposable_test_container(container_name: str) -> None:
    require_explicit_drill_opt_in()
    if not re.fullmatch(r"timetable-test-pg-[A-Za-z0-9_-]+", container_name):
        raise RuntimeError(
            "Refusing destructive drill: PostgreSQL container name must be a uniquely named "
            "timetable-test-pg-* container, never the live application container."
        )
    inspected = subprocess.run(
        ["docker", "inspect", container_name, "--format", "{{json .HostConfig.PortBindings}}"],
        check=True,
        capture_output=True,
        text=True,
    )
    bindings = inspected.stdout.strip()
    # The project test router publishes only PostgreSQL on loopback port 15433.
    # Parse and compare the complete binding map: a substring check would accept
    # a container that also exposes PostgreSQL on 0.0.0.0 or publishes extra ports.
    try:
        parsed_bindings = json.loads(bindings)
    except (TypeError, json.JSONDecodeError):
        parsed_bindings = None
    expected_bindings = {
        "5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": TEST_PORT}],
    }
    if parsed_bindings != expected_bindings:
        raise RuntimeError(
            "Refusing destructive drill: container must expose only the expected loopback-only "
            "test PostgreSQL port binding (127.0.0.1:15433)."
        )


def require_drill_sandbox_path(variable: str) -> Path:
    """Require file mutations to remain inside a dedicated OS temp sandbox."""
    require_explicit_drill_opt_in()
    raw_path = os.environ.get(variable)
    if not raw_path:
        raise RuntimeError(f"Refusing destructive drill: {variable} must be set explicitly.")
    root = (Path(tempfile.gettempdir()) / "timetable-drill-sandbox").resolve()
    candidate = Path(raw_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise RuntimeError(
            f"Refusing destructive drill: {variable} must be inside {root}."
        ) from None
    if candidate == root:
        raise RuntimeError(f"Refusing destructive drill: {variable} must name a child of {root}.")
    return candidate
