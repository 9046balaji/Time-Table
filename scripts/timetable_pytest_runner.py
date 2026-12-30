"""Run each selected pytest node exactly once in its required environment."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET


def docker_targets(targets, invocation_directory, root):
    result = []
    for target in targets:
        filename, *selectors = str(target).split("::")
        resolved = (Path(invocation_directory) / filename).resolve()
        tests = (root / "backend" / "tests").resolve()
        if not resolved.is_relative_to(tests):
            raise ValueError("Automatic routing supports backend/tests targets; use --local-only for other paths")
        relative = resolved.relative_to(root / "backend").as_posix()
        result.append("::".join([relative, *selectors]))
    return result


def lane_nodes(plan, lane):
    return [row["nodeid"] for row in plan if row["lane"] == lane]


def merge_results(paths, expected):
    """Reject duplicate, missing and unexpected execution, not merely nonzero exits."""
    merged = ET.Element("testsuites")
    actual = []
    for path in paths:
        root = ET.parse(path).getroot()
        suites = list(root) if root.tag == "testsuites" else [root]
        for suite in suites:
            merged.append(deepcopy(suite))
            for case in suite.iter("testcase"):
                values = [p.get("value") for p in case.findall("./properties/property") if p.get("name") == "timetable_nodeid"]
                if not values:
                    raise ValueError(f"Missing execution identity in {path.name}: {case.get('name')}")
                if len(set(values)) != 1:
                    raise ValueError("Inconsistent execution identities in JUnit")
                actual.append(values[0])
    duplicates = [node for node, count in Counter(actual).items() if count > 1]
    missing, unexpected = sorted(set(expected) - set(actual)), sorted(set(actual) - set(expected))
    if duplicates or missing or unexpected:
        raise ValueError(f"Execution coverage mismatch: duplicates={duplicates}, missing={missing}, unexpected={unexpected}")
    return merged


def summarize(merged):
    cases = list(merged.iter("testcase"))
    summary = {"tests": len(cases), "failed": sum(c.find("failure") is not None for c in cases),
               "errors": sum(c.find("error") is not None for c in cases),
               "skipped": sum(c.find("skipped") is not None for c in cases)}
    summary["passed"] = summary["tests"] - sum(summary[key] for key in ("failed", "errors", "skipped"))
    return summary


def preflight_error(message):
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name="environment_setup", tests="1", errors="1", failures="0", skipped="0")
    case = ET.SubElement(suite, "testcase", classname="timetable.environments", name="environment_setup")
    ET.SubElement(case, "error", message=message).text = message
    return root


def partial_results(paths, message):
    root = preflight_error(message)
    for path in paths:
        if path.is_file():
            try:
                parsed = ET.parse(path).getroot()
                for suite in (list(parsed) if parsed.tag == "testsuites" else [parsed]):
                    root.append(deepcopy(suite))
            except ET.ParseError:
                pass  # The explicit infrastructure error remains authoritative.
    return root


def source_hashes(root):
    # Test configuration is part of the executable evidence: the root config
    # is used in Docker, while backend/pytest.ini is used by host lanes. A
    # concurrent edit to either can change collection/selection without any
    # Python source changing, so include both in run provenance.
    paths = [
        *root.joinpath("backend").rglob("*.py"),
        *root.joinpath("scripts").glob("*.py"),
        root / "conftest.py",
        root / "pytest.ini",
        root / "backend" / "pytest.ini",
    ]
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in paths if path.is_file() and "__pycache__" not in path.parts}


def run(config, root):
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    output = Path(config.getoption("environments_report") or root / "logs" / "pytest-environments" / run_id).resolve()
    # A reused report directory must never let a failed child look successful
    # by accidentally reading a previous run's XML or collection manifest.
    if output.exists() and any(output.iterdir()):
        output = output / run_id
    output.mkdir(parents=True, exist_ok=True)
    report_target = Path(config.getoption("xmlpath") or output / "combined.xml").resolve()
    merged, exit_code, plan = None, 1, []
    backend_container = os.getenv("TIMETABLE_BACKEND_CONTAINER", "vfstr_backend")
    environment = os.environ.copy()
    environment.update(TIMETABLE_PYTEST_CHILD="1", PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1")
    outputs = []
    before = source_hashes(root)
    coverage_complete = False
    excluded_services = []
    exclude_live_services = config.getoption("exclude_live_service_tests")
    retained_p08_target = None

    def container_path(path):
        try:
            relative = path.resolve().relative_to((root / "logs").resolve())
        except ValueError as exc:
            raise ValueError("--environments-report must be inside the checkout's logs/ directory, mounted into the backend") from exc
        return "/app/logs/" + relative.as_posix()

    def docker_command(extra_environment, arguments):
        command = ["docker", "exec"]
        for key, value in extra_environment.items():
            command.extend(["-e", f"{key}={value}"])
        return command + [backend_container, "/opt/venv/bin/python", "-m", "pytest", "-c", "/app/pytest.ini", *arguments]

    def execute(lane, nodes, host_environment=None):
        if not nodes:
            return
        selection = output / f"{lane}_selection.json"
        selection.write_text(json.dumps(nodes, indent=2), encoding="utf-8")
        xml = output / f"{lane}.xml"
        files = sorted({node.split("::", 1)[0] for node in nodes})
        # Clone and master cases use sequential restricted connections and the
        # fixed disposable guards. Unit/host files can use the configured pool.
        workers = config.getoption("numprocesses", default=0) if lane == "backend" else 0
        arguments = [*files, "-n", str(workers or 0), "--dist=loadfile", "--fail-on-skip", "-q", "--tb=short"]
        maxfail = config.getoption("maxfail")
        if maxfail:
            arguments.extend(["--maxfail", str(maxfail)])
        if lane in {"backend", "sequential_solver", "services", "retained_p08"}:
            extra = {"TIMETABLE_PYTEST_CHILD": "1", "TIMETABLE_SELECTED_NODEIDS": container_path(selection)}
            if lane == "services":
                extra.update(RUN_LAYA_SERVICE_TESTS="1", RUN_LIVE_PROVIDER_TESTS="1")
            if lane == "retained_p08":
                if retained_p08_target is None:
                    raise RuntimeError("Retained P08 lane was selected without validated explicit targets")
                extra.update(retained_p08_target.child_environment())
                canonical_csv = os.getenv("TIMETABLE_CANONICAL_DEMAND_CSV_PATH")
                if not canonical_csv:
                    raise ValueError("Retained P08 lane requires a hash-verified TIMETABLE_CANONICAL_DEMAND_CSV_PATH under logs/")
                canonical_csv_path = Path(canonical_csv)
                if not canonical_csv_path.is_absolute():
                    canonical_csv_path = (root / canonical_csv_path).resolve()
                logs_root = (root / "logs").resolve()
                try:
                    canonical_csv_relative = canonical_csv_path.resolve().relative_to(logs_root)
                except ValueError as exc:
                    raise ValueError("Canonical demand CSV override must remain under the shared logs/ mount") from exc
                if not canonical_csv_path.is_file():
                    raise ValueError("Canonical demand CSV override does not exist on the host")
                extra["TIMETABLE_CANONICAL_DEMAND_CSV_PATH"] = "/app/logs/" + canonical_csv_relative.as_posix()
                extra["TIMETABLE_CANONICAL_DEMAND_CSV_SHA256"] = hashlib.sha256(
                    canonical_csv_path.read_bytes()
                ).hexdigest().upper()
            command = docker_command(extra, [*arguments, "--junitxml=" + container_path(xml)])
            child_environment = environment
        else:
            child_environment = (host_environment or environment).copy()
            child_environment.update(TIMETABLE_PYTEST_CHILD="1", TIMETABLE_SELECTED_NODEIDS=str(selection),
                                     TIMETABLE_TEST_REPO_ROOT=str(root))
            # Host pytest's default Windows temp location can have restrictive
            # ownership; every run gets a fresh workspace-owned temporary root.
            arguments = [str(root / "backend" / filename) for filename in files] + arguments[len(files):]
            command = [sys.executable, "-m", "pytest", "-c", str(root / "backend" / "pytest.ini"),
                       *arguments, "--basetemp=" + str(output / f"{lane}_tmp"), "--junitxml=" + str(xml)]
        print(f"[environments] {lane}: running {len(nodes)} selected cases", flush=True)
        with (output / f"{lane}.log").open("w", encoding="utf-8") as log:
            completed = subprocess.run(command, cwd=root, env=child_environment, stdout=log, stderr=subprocess.STDOUT)
        outputs.append((lane, xml, completed.returncode))
        print(f"[environments] {lane}: exit {completed.returncode}; log {output / (lane + '.log')}", flush=True)
        if not xml.exists():
            raise RuntimeError(f"{lane} did not produce JUnit; inspect its lane log")

    try:
        retained_opt_in = os.getenv("TIMETABLE_P08_RETAINED_TARGET", "0")
        if retained_opt_in == "1":
            tests_dir = str(root / "backend" / "tests")
            if tests_dir not in sys.path:
                sys.path.insert(0, tests_dir)
            from p08_retained_target import validate_retained_target_environment
            retained_p08_target = validate_retained_target_environment(os.environ.copy())
        elif retained_opt_in not in {"0", ""}:
            raise ValueError("TIMETABLE_P08_RETAINED_TARGET must be exactly '1' or '0'")
        unsupported = [name for name in ("lf", "failedfirst", "newfirst", "stepwise", "usepdb", "trace", "deselect", "ignore", "ignore_glob", "pyargs")
                       if config.getoption(name, default=False)]
        if unsupported:
            raise ValueError(f"Use --local-only for these native pytest modes: {', '.join(unsupported)}. Routing supports targets, -k, -m, -n, --maxfail and merged --junitxml.")
        if not shutil.which("docker"):
            raise RuntimeError("Docker CLI is required for automatic environments; use Conda heart on the host")
        manifest = output / "collection.json"
        targets = docker_targets(config.args, config.invocation_params.dir, root)
        collect_args = [*targets, "-n0", "--collect-only", "-q"]
        for option, flag in [("keyword", "-k"), ("markexpr", "-m")]:
            expression = config.getoption(option)
            if expression:
                collect_args.extend([flag, expression])
        print(f"[environments] collecting selected tests; artifacts: {output}", flush=True)
        collect_environment = {
            "TIMETABLE_PYTEST_CHILD": "1",
            "TIMETABLE_COLLECTION_MANIFEST": container_path(manifest),
            # Force host-selected routing in the backend collection process;
            # never inherit an accidental retained-lane opt-in from the image.
            "TIMETABLE_P08_RETAINED_TARGET": retained_opt_in or "0",
        }
        if exclude_live_services:
            excluded_manifest = output / "excluded_services.json"
            collect_environment.update(
                TIMETABLE_EXCLUDE_LIVE_SERVICE_TESTS="1",
                TIMETABLE_EXCLUDED_SERVICE_MANIFEST=container_path(excluded_manifest),
            )
        if retained_opt_in == "1":
            # pytest imports test modules during collection. Disable model
            # selection before top-level imports, not only in the test worker.
            collect_environment.update(
                DECISION_ENGINE_BACKEND="disabled",
                DECISION_MODEL_BACKEND="disabled",
                LAYA_BACKEND="disabled",
                LAYA_SERVICE_URL="http://127.0.0.1:9",
                HF_TOKEN="",
                HUGGINGFACEHUB_API_TOKEN="",
                HUGGINGFACE_TOKEN="",
                GEMINI_API_KEY="",
                GOOGLE_API_KEY="",
                ANTHROPIC_API_KEY="",
                OPENAI_API_KEY="",
                LAYA_API_KEY="",
            )
        command = docker_command(collect_environment, collect_args)
        with (output / "collection.log").open("w", encoding="utf-8") as log:
            collected = subprocess.run(command, cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT)
        if collected.returncode not in (0, 5) or not manifest.exists():
            raise RuntimeError("Backend collection failed; check Docker/backend availability and collection.log")
        plan = json.loads(manifest.read_text(encoding="utf-8"))
        if exclude_live_services:
            excluded_manifest = output / "excluded_services.json"
            if not excluded_manifest.is_file():
                raise RuntimeError("Live service exclusion manifest is missing")
            excluded_services = json.loads(excluded_manifest.read_text(encoding="utf-8"))
            if any(row["lane"] == "services" for row in plan):
                raise ValueError("Live-service lane remained in the selected plan despite exclusion")
        identities = [row["nodeid"] for row in plan]
        if len(set(identities)) != len(identities):
            raise ValueError("Collection returned duplicate test identities")
        (output / "plan.json").write_text(json.dumps({"lanes": dict(Counter(row["lane"] for row in plan)), "cases": plan}, indent=2), encoding="utf-8")
        if not plan:
            merged, exit_code = ET.Element("testsuites"), 5
        else:
            execute("backend", lane_nodes(plan, "backend"))
            execute("sequential_solver", lane_nodes(plan, "sequential_solver"))
            execute("host", lane_nodes(plan, "host"))
            if lane_nodes(plan, "clone") or lane_nodes(plan, "master"):
                from timetable_test_environments import disposable_databases
                with disposable_databases(
                    output,
                    preserve_artifacts=config.getoption("preserve_temp_artifacts"),
                ) as (clone_environment, master_environment):
                    if config.getoption("preserve_temp_artifacts"):
                        fixture_manifest = output / "fixture_dump_manifest.json"
                        if fixture_manifest.is_file():
                            fixture_metadata = json.loads(fixture_manifest.read_text(encoding="utf-8"))
                            print(f"[environments] preserved fixture dump: {fixture_metadata['path']}", flush=True)
                    execute("clone", lane_nodes(plan, "clone"), clone_environment)
                    execute("master", lane_nodes(plan, "master"), master_environment)
            execute("retained_p08", lane_nodes(plan, "retained_p08"))
            execute("services", lane_nodes(plan, "services"))
            merged = merge_results([xml for _, xml, _ in outputs], identities)
            coverage_complete = True
            summary = summarize(merged)
            exit_code = int(any(code for _, _, code in outputs) or any(summary[key] for key in ("failed", "errors", "skipped")))
    except KeyboardInterrupt:
        merged, exit_code = partial_results([xml for _, xml, _ in outputs], "Environment run interrupted; disposable resource cleanup was attempted"), 2
    except Exception as exc:
        # CalledProcessError's argv can contain details unrelated to this task;
        # log a safe failure description instead of child environments/secrets.
        message = (f"Environment command failed (exit {exc.returncode}); inspect lane logs and Docker prerequisites"
                   if isinstance(exc, subprocess.CalledProcessError) else str(exc))
        print(f"[environments] ERROR: {message}", flush=True)
        merged = partial_results([xml for _, xml, _ in outputs], message)
    after = source_hashes(root)
    drift = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    if drift:
        for suite in preflight_error("Source files changed during the routed run; results need re-verification"):
            merged.append(suite)
        exit_code = 1
    (output / "source_provenance.json").write_text(json.dumps({"before": before, "after": after, "changed": drift}, indent=2), encoding="utf-8")
    report_target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(merged).write(report_target, encoding="utf-8", xml_declaration=True)
    summary = summarize(merged)
    summary.update(exit_code=exit_code, junit=str(report_target), lanes={lane: code for lane, _, code in outputs},
                   selected=len(plan), coverage_complete=coverage_complete, source_changed=drift)
    summary["excluded_services"] = excluded_services
    summary["full_suite_complete"] = bool(coverage_complete and not exclude_live_services)
    summary["preserved_test_artifacts"] = config.getoption("preserve_temp_artifacts")
    summary["keyword_filter"] = config.getoption("keyword") or None
    fixture_manifest = output / "fixture_dump_manifest.json"
    if fixture_manifest.is_file():
        summary["fixture_dump_path"] = json.loads(fixture_manifest.read_text(encoding="utf-8"))["path"]
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n{summary['passed']} passed, {summary['failed']} failed, {summary['errors']} errors, {summary['skipped']} skipped ({summary['tests']} tests across environments)", flush=True)
    print(f"Combined JUnit: {report_target}", flush=True)
    return exit_code
