"""Pure safety-guard tests; never starts Docker or mutates a database."""

import json
from types import SimpleNamespace

import pytest

# In the backend test image, this repository directory is mounted at /app,
# so backend/scripts maps to the top-level scripts namespace.
from scripts import drill_safety


@pytest.mark.no_db
def test_disaster_drill_container_requires_exact_loopback_only_port_map(monkeypatch):
    monkeypatch.setenv("TIMETABLE_ALLOW_DESTRUCTIVE_DRILL", drill_safety.OPT_IN_VALUE)
    monkeypatch.setattr(
        drill_safety.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=json.dumps({
            "5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "15433"}],
        })),
    )

    drill_safety.require_disposable_test_container("timetable-test-pg-unit")


@pytest.mark.no_db
@pytest.mark.parametrize("port_bindings", [
    {
        "5432/tcp": [
            {"HostIp": "127.0.0.1", "HostPort": "15433"},
            {"HostIp": "0.0.0.0", "HostPort": "15433"},
        ],
    },
    {
        "5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "15433"}],
        "6379/tcp": [{"HostIp": "127.0.0.1", "HostPort": "16379"}],
    },
])
def test_disaster_drill_container_rejects_additional_or_public_bindings(monkeypatch, port_bindings):
    monkeypatch.setenv("TIMETABLE_ALLOW_DESTRUCTIVE_DRILL", drill_safety.OPT_IN_VALUE)
    monkeypatch.setattr(
        drill_safety.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=json.dumps(port_bindings)),
    )

    with pytest.raises(RuntimeError, match="only the expected loopback-only"):
        drill_safety.require_disposable_test_container("timetable-test-pg-unit")
