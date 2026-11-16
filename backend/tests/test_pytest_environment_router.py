"""Routing and evidence guards; no Docker or provider calls in these unit tests."""
import importlib
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from pytest_environment_router import canonical_nodeid, route_for

pytestmark = pytest.mark.no_db


def _runner():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("timetable_pytest_runner")


@pytest.mark.parametrize("node,fixtures,lane", [
    ("tests/test_phase1a_tenant_isolation_clone.py::test_target_guard", [], "backend"),
    ("tests/test_phase1a_tenant_isolation_clone.py::test_query", ["clone_engine"], "clone"),
    ("tests/test_master_configuration_postgres.py::test_migration", [], "master"),
    ("tests/test_p02_policy_postgres.py::test_approval_lifecycle", [], "master"),
    ("tests/test_p00_evidence_register.py::test_register_coverage", [], "host"),
    ("tests/test_logging_system.py::test_docker_session_logger_naming", [], "host"),
    ("tests/test_laya_service_live.py::test_real_laya_service_decision", [], "services"),
])
def test_routes_by_prerequisite_without_moving_plain_guard_tests(node, fixtures, lane):
    assert route_for(node, fixtures) == lane


def test_windows_and_container_nodeids_have_same_identity():
    assert canonical_nodeid(r"backend\tests\test_example.py::test_case[value]") == "tests/test_example.py::test_case[value]"


def test_non_backend_targets_are_rejected(tmp_path):
    root = tmp_path / "checkout"
    with pytest.raises(ValueError, match="backend/tests"):
        _runner().docker_targets(["../other_project/test_data.py"], root, root)


def _xml(path, nodes):
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", tests=str(len(nodes)))
    for node in nodes:
        case = ET.SubElement(suite, "testcase", name=node.rsplit("::", 1)[-1])
        properties = ET.SubElement(case, "properties")
        ET.SubElement(properties, "property", name="timetable_nodeid", value=node)
    ET.ElementTree(root).write(path, encoding="utf-8")
    return path


def test_merged_report_reconciles_exactly_once_across_lanes(tmp_path):
    first, second = "tests/test_a.py::test_one", "tests/test_b.py::test_two"
    paths = [_xml(tmp_path / "backend.xml", [first]), _xml(tmp_path / "clone.xml", [second])]
    merged = _runner().merge_results(paths, [first, second])
    assert _runner().summarize(merged) == {"tests": 2, "failed": 0, "errors": 0, "skipped": 0, "passed": 2}


@pytest.mark.parametrize("executed,expected", [
    (["test_a", "test_a"], ["test_a"]),
    (["test_a"], ["test_a", "test_b"]),
    (["test_a", "unexpected"], ["test_a"]),
])
def test_duplicates_missing_and_unexpected_execution_cannot_report_success(tmp_path, executed, expected):
    with pytest.raises(ValueError, match="coverage mismatch"):
        _runner().merge_results([_xml(tmp_path / "results.xml", executed)], expected)


def test_preflight_failure_is_a_real_error_not_an_empty_green_run():
    result = _runner().summarize(_runner().preflight_error("Docker is unavailable"))
    assert result["errors"] == 1
    assert result["passed"] == 0


def test_setup_failure_preserves_completed_lane_results(tmp_path):
    result = _runner().partial_results([_xml(tmp_path / "backend.xml", ["test_a"])], "database setup failed")
    summary = _runner().summarize(result)
    assert summary["passed"] == 1
    assert summary["errors"] == 1


def test_failed_docker_start_removes_only_its_labelled_container(tmp_path, monkeypatch):
    _runner()
    resources = importlib.import_module("timetable_test_environments")
    calls = []
    marker = "a" * 32
    monkeypatch.setattr(resources.shutil, "which", lambda _name: "docker")
    monkeypatch.setattr(resources.uuid, "uuid4", lambda: SimpleNamespace(hex=marker))

    def fake_docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "run":
            raise subprocess.CalledProcessError(125, ["docker", "run"])
        return SimpleNamespace(stdout="image-id\n", returncode=0)

    monkeypatch.setattr(resources, "docker", fake_docker)
    monkeypatch.setattr(resources.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=marker + "\n", returncode=0))
    with pytest.raises(subprocess.CalledProcessError):
        with resources.disposable_databases(tmp_path):
            pytest.fail("The failed setup must not yield a database environment")
    removals = [args for args in calls if args[0] == "rm"]
    assert removals == [("rm", "-fv", "timetable-test-pg-" + marker)]
