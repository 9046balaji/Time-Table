"""Verification-only 44-section wizard/Celery generation acceptance.

All people, courses, sections, rooms, policy approvals, and the year are
synthetic. The test exercises the current authenticated durable path in the
router-owned PostgreSQL/Redis environment; it is not ACSE policy approval or
real 44-section acceptance.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import re
from datetime import date, time, timedelta
from pathlib import Path
import subprocess
import sys
import uuid
from unittest.mock import patch

try:
    import pytest
except ImportError:  # pragma: no cover — allows p10_browser_seed.py to import _seed_synthetic_44 in prod images
    class _MarkStub:
        def __getattr__(self, _name):
            def _dec(*args, **kwargs):
                if len(args) == 1 and callable(args[0]) and not kwargs:
                    return args[0]
                return lambda fn: fn
            return _dec

    class _PytestStub:
        mark = _MarkStub()

    pytest = _PytestStub()  # type: ignore[assignment]
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from main import app
from p08_retained_target import (
    _sqlalchemy_async_url,
    bootstrap_retained_database,
    validate_retained_target_environment,
)

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "synthetic_full44_20261117"
P08_LAYA_SENTINEL_URL = "http://127.0.0.1:9"
_P08_DISABLED_MODEL_CREDENTIALS = (
    "HF_TOKEN", "HUGGINGFACEHUB_API_TOKEN", "HUGGINGFACE_TOKEN",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY", "LAYA_API_KEY",
)


def _p08_repo_root() -> Path:
    """Resolve the host checkout or Docker's flattened, bind-mounted /app tree."""
    module_path = Path(__file__).resolve()
    if module_path.as_posix().startswith("/app/tests/"):
        return Path("/app")
    return module_path.parents[2]


def _p08_artifact_root() -> Path:
    """Use the shared writable logs mount so container evidence survives."""
    return _p08_repo_root() / "logs" / "verification_artifacts"


def _build_p08_worker_env(base_env: dict[str, str], *, database_url: str,
                          redis_url: str, diagnostic_path: str,
                          solver_input_snapshot_path: str | None = None,
                          source_revision: str | None = None,
                          snapshot_scenario_id: str | None = None) -> dict[str, str]:
    """Build an isolated worker environment that cannot initialize Laya."""
    worker_env = dict(base_env)
    worker_env.update(
        DATABASE_URL=database_url,
        REDIS_URL=redis_url,
        CELERY_BROKER_URL=redis_url,
        CELERY_RESULT_BACKEND=redis_url,
        TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC=diagnostic_path,
        DECISION_ENGINE_BACKEND="disabled",
        DECISION_MODEL_BACKEND="disabled",
        LAYA_BACKEND="disabled",
        LAYA_SERVICE_URL=P08_LAYA_SENTINEL_URL,
    )
    for key in _P08_DISABLED_MODEL_CREDENTIALS:
        worker_env.pop(key, None)
    worker_env.pop("TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH", None)
    # The backend container may carry the live deployment's migration-role
    # credential; the synthetic worker only uses its explicit P08 app URL.
    worker_env.pop("TIMETABLE_APP_PASSWORD", None)
    worker_env.pop("TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION", None)
    worker_env.pop("TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID", None)
    worker_env.pop("TIMETABLE_SOLVER_SOURCE_REVISION", None)
    if solver_input_snapshot_path:
        if not snapshot_scenario_id or not snapshot_scenario_id.startswith("synthetic-acse-"):
            raise ValueError("solver input snapshots require an explicit synthetic ACSE test scenario ID")
        worker_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH"] = solver_input_snapshot_path
        worker_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION"] = (
            "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
        )
        worker_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID"] = snapshot_scenario_id
    if source_revision:
        worker_env["TIMETABLE_SOLVER_SOURCE_REVISION"] = source_revision
    return worker_env


def _p08_source_revision(repo_root: Path) -> str:
    """Bind the replay snapshot to HEAD and the active solver/test source bytes."""
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True, check=False,
        )
        head = revision.stdout.strip() if revision.returncode == 0 else "unavailable"
    except FileNotFoundError:
        # Minimal backend images omit git; the digest below still binds the
        # solver and test source bytes used by the replay snapshot.
        head = "unavailable-git-not-installed"
    container_layout = repo_root == Path("/app")
    source_paths = (
        ("backend/solver/csat_solver.py", repo_root / "solver/csat_solver.py" if container_layout else repo_root / "backend/solver/csat_solver.py"),
        ("backend/solver/demand_ledger.py", repo_root / "solver/demand_ledger.py" if container_layout else repo_root / "backend/solver/demand_ledger.py"),
        ("backend/solver/diagnostics.py", repo_root / "solver/diagnostics.py" if container_layout else repo_root / "backend/solver/diagnostics.py"),
        ("backend/app/api/v1/wizard_solve.py", repo_root / "app/api/v1/wizard_solve.py" if container_layout else repo_root / "backend/app/api/v1/wizard_solve.py"),
        ("backend/tests/test_p08_synthetic_full44_postgres.py", repo_root / "tests/test_p08_synthetic_full44_postgres.py" if container_layout else repo_root / "backend/tests/test_p08_synthetic_full44_postgres.py"),
    )
    digest = hashlib.sha256()
    for relative, path in source_paths:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return f"git:{head};solver-source-sha256:{digest.hexdigest().upper()}"


async def test_p08_source_revision_hashes_sources_without_git(monkeypatch):
    def missing_git(*_args, **_kwargs):
        raise FileNotFoundError("git executable is not installed")

    monkeypatch.setattr(subprocess, "run", missing_git)
    revision = _p08_source_revision(_p08_repo_root())
    assert revision.startswith("git:unavailable-git-not-installed;solver-source-sha256:")
    assert len(revision.rsplit(":", 1)[-1]) == 64


async def test_p08_worker_env_disables_all_laya_backends_and_credentials():
    env = _build_p08_worker_env(
        {
            "DECISION_ENGINE_BACKEND": "auto",
            "DECISION_MODEL_BACKEND": "laya_gpu",
            "LAYA_BACKEND": "laya_local",
            "LAYA_SERVICE_URL": "http://laya_gpu:8001",
            "TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION": "inherited-live-data-marker",
            "TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID": "synthetic-acse-should-not-be-inherited",
            "HF_TOKEN": "do-not-inherit",
            "GEMINI_API_KEY": "do-not-inherit",
            "TIMETABLE_APP_PASSWORD": "do-not-inherit-live-database-credential",
        },
        database_url="postgresql://synthetic",
        redis_url="redis://synthetic:6379/0",
        diagnostic_path="candidate-diagnostic.json",
    )
    assert {key: env[key] for key in (
        "DECISION_ENGINE_BACKEND", "DECISION_MODEL_BACKEND", "LAYA_BACKEND",
    )} == {
        "DECISION_ENGINE_BACKEND": "disabled",
        "DECISION_MODEL_BACKEND": "disabled",
        "LAYA_BACKEND": "disabled",
    }
    assert env["LAYA_SERVICE_URL"] == P08_LAYA_SENTINEL_URL
    assert not set(_P08_DISABLED_MODEL_CREDENTIALS).intersection(env)
    assert "TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION" not in env
    assert "TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID" not in env
    assert "TIMETABLE_APP_PASSWORD" not in env
    assert env["DATABASE_URL"] == "postgresql://synthetic"
    assert env["REDIS_URL"] == "redis://synthetic:6379/0"
    replay_env = _build_p08_worker_env(
        {"TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH": "inherited.json"},
        database_url="postgresql://synthetic",
        redis_url="redis://synthetic:6379/0",
        diagnostic_path="candidate-diagnostic.json",
        solver_input_snapshot_path="solver-input.json",
        source_revision="git:test;source_sha256:synthetic",
        snapshot_scenario_id="synthetic-acse-unit-test-v1",
    )
    assert replay_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH"] == "solver-input.json"
    assert replay_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION"] == (
        "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
    )
    assert replay_env["TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID"] == "synthetic-acse-unit-test-v1"
    assert replay_env["TIMETABLE_SOLVER_SOURCE_REVISION"] == "git:test;source_sha256:synthetic"
    with pytest.raises(ValueError, match="explicit synthetic ACSE test scenario ID"):
        _build_p08_worker_env(
            {},
            database_url="postgresql://synthetic",
            redis_url="redis://synthetic:6379/0",
            diagnostic_path="candidate-diagnostic.json",
            solver_input_snapshot_path="unclassified-input.json",
            snapshot_scenario_id="real-acse-current-semester",
        )
    from app.services.laya_service import LayaDecisionEngine

    # Exercise the same initialization branch without an extra process or
    # network probe. A fresh instance avoids the already-imported singleton.
    isolated_engine = object.__new__(LayaDecisionEngine)
    isolated_engine._router = None
    with patch.dict(os.environ, env, clear=True):
        isolated_engine._initialize_model()
    assert isolated_engine._router is None


def _write_candidate_diagnostic_summary(raw_path: Path, summary_path: Path) -> dict:
    """Write a bounded derivative while preserving the solver diagnostic byte-for-byte."""
    raw_bytes = raw_path.read_bytes()
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest().upper()
    candidate_diagnostic = json.loads(raw_bytes.decode("utf-8"))
    candidate_diagnostic.pop("candidate_entries", None)
    stage_results = candidate_diagnostic.pop("stage_results", [])
    candidate_diagnostic["stage_results_summary"] = [
        {key: stage.get(key) for key in (
            "stage", "sections", "status", "entries", "runtime_seconds",
            "budget_seconds", "used_seconds",
        )}
        for stage in stage_results if isinstance(stage, dict)
    ]
    summary_provenance = {
        "summary_version": 1,
        "raw_source_path": str(raw_path),
        "raw_source_bytes": len(raw_bytes),
        "raw_source_sha256": raw_sha256,
    }
    candidate_diagnostic["raw_diagnostic_provenance"] = summary_provenance
    # Exclusive creation makes the evidence derivative versioned and prevents
    # accidental overwrite when a test artifact path is reused.
    with summary_path.open("x", encoding="utf-8") as stream:
        json.dump(candidate_diagnostic, stream, indent=2, default=str)
        stream.write("\n")
    raw_after_sha256 = hashlib.sha256(raw_path.read_bytes()).hexdigest().upper()
    if raw_after_sha256 != raw_sha256:
        raise AssertionError("Raw candidate diagnostic changed while writing its summary derivative")
    summary_bytes = summary_path.read_bytes()
    return {
        **summary_provenance,
        "summary_path": str(summary_path),
        "summary_bytes": len(summary_bytes),
        "summary_sha256": hashlib.sha256(summary_bytes).hexdigest().upper(),
    }


@pytest.mark.no_db
async def test_candidate_diagnostic_summary_is_a_provenanced_derivative():
    evidence_dir = _p08_artifact_root() / "p08_diagnostic_provenance_unit"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:12]
    raw_path = evidence_dir / f"candidate-diagnostic-{token}-raw-v1.json"
    summary_path = evidence_dir / f"candidate-diagnostic-{token}-summary-v1.json"
    raw_payload = {
        "candidate_entries": [{"section_id": 1, "subject_code": "SYNTH101"}],
        "stage_results": [{"stage": 1, "sections": ["II SYNTH-A"], "status": "OPTIMAL",
                           "entries": 1, "runtime_seconds": 0.1, "private": "large-payload"}],
        "demand_report": {"total_unscheduled_periods": 0},
    }
    raw_bytes = json.dumps(raw_payload).encode("utf-8")
    raw_path.write_bytes(raw_bytes)

    provenance = _write_candidate_diagnostic_summary(raw_path, summary_path)

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert raw_path.read_bytes() == raw_bytes
    assert provenance["raw_source_sha256"] == hashlib.sha256(raw_bytes).hexdigest().upper()
    assert summary["raw_diagnostic_provenance"]["raw_source_sha256"] == provenance["raw_source_sha256"]
    assert "candidate_entries" not in summary
    assert summary["stage_results_summary"] == [{
        "stage": 1, "sections": ["II SYNTH-A"], "status": "OPTIMAL", "entries": 1,
        "runtime_seconds": 0.1, "budget_seconds": None, "used_seconds": None,
    }]
    assert summary["demand_report"] == {"total_unscheduled_periods": 0}


def _credits_projection(records: list[dict]) -> list[dict]:
    """Canonical rows bound by the synthetic CREDITS policy digest."""
    projected = [{
        "section_id": int(row["section_id"]),
        "subject_code": str(row["subject_code"]).strip().upper(),
        "component_type": str(row["component_type"]).strip().upper(),
        "weekly_periods": int(row["weekly_periods"]),
    } for row in records]
    return sorted(projected, key=lambda row: (
        row["section_id"], row["subject_code"], row["component_type"], row["weekly_periods"],
    ))


def _credits_projection_sha256(records: list[dict]) -> str:
    payload = json.dumps(_credits_projection(records), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _relief_projection(records: list[dict]) -> list[dict]:
    projected = [{
        "faculty_id": int(row["faculty_id"]),
        "cadre": str(row["cadre"]).strip().upper(),
        "relief_periods": int(row["relief_periods"]),
    } for row in records]
    return sorted(projected, key=lambda row: (
        row["faculty_id"], row["cadre"], row["relief_periods"],
    ))


def _relief_projection_sha256(records: list[dict]) -> str:
    payload = json.dumps(_relief_projection(records), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def _master_url() -> tuple[str, URL]:
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P08 synthetic acceptance requires the automatic router's disposable master PostgreSQL lane"
    if os.getenv("TIMETABLE_P08_RETAINED_TARGET") == "1":
        target = validate_retained_target_environment(os.environ.copy())
        assert raw == target.admin_url, "P08 retained database URL must come from the explicit retained target"
        return raw, make_url(raw)
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P08 test is permitted only on the labeled disposable master_test database"
    return raw, parsed


async def _seed_synthetic_44(
    conn, scenario: dict, source_fixture: dict, password: str, *, raw_source_only: bool = False,
) -> dict:
    """Seed all 44 source-shaped sections and 680 component rows as a test-only tenant."""
    from collections import defaultdict
    from copy import deepcopy
    from app.core.security import hash_password

    token = uuid.uuid4().hex[:8]
    days = scenario["working_days"]
    periods_per_day = int(scenario["daily_periods"])
    sections_source = source_fixture["sections"]
    source_rows = deepcopy(source_fixture["rows"])
    source_section_by_id = {int(item["source_section_id"]): item for item in sections_source}
    source_section_by_name = {item["source_section_name"]: item for item in sections_source}

    # The opt-in class-only E2E keeps the original 680-row/1,618-period
    # source candidate. Default policy E2E retains its 1,742-period fixture.
    normalized = [dict(row) for row in source_rows]
    if not raw_source_only:
        normalized = []
        for raw in source_rows:
            row = dict(raw)
            year = int(source_section_by_id[int(row["source_section_id"])]["year_level"])
            code = row["subject_code"]
            if code == "22LB001":
                if year != 2:
                    continue
                row["weekly_periods_candidate"] = 1
            normalized.append(row)
        year2_sections = [item for item in sections_source if int(item["year_level"]) == 2]
        represented_library = {int(row["source_section_id"]) for row in normalized if row["subject_code"] == "22LB001"}
        for item in year2_sections:
            source_id = int(item["source_section_id"])
            if source_id not in represented_library:
                normalized.append({"source_component_id": f"SYN-LIB-{source_id}",
                    "source_section_id": source_id, "subject_code": "22LB001", "subject_name": "Synthetic Library",
                    "component": "L", "weekly_periods_candidate": 1, "requires_gpu_candidate": False,
                    "mapping_status": "SYNTHETIC_UNAPPROVED_ADDITION", "synthetic_addition": "library_missing_year2"})
        represented_counselling = {int(row["source_section_id"]) for row in normalized if row["subject_code"] == "22CN001"}
        for item in sections_source:
            source_id = int(item["source_section_id"])
            if source_id not in represented_counselling:
                normalized.append({"source_component_id": f"SYN-COUNSEL-{source_id}",
                    "source_section_id": source_id, "subject_code": "22CN001", "subject_name": "Synthetic Counselling",
                    "component": "L", "weekly_periods_candidate": 1, "requires_gpu_candidate": False,
                    "mapping_status": "SYNTHETIC_UNAPPROVED_ADDITION", "synthetic_addition": "counselling_missing_section"})
        for item in sections_source:
            if int(item["year_level"]) == 4:
                normalized.append({"source_component_id": f"SYN-SL-EL-{item['source_section_id']}",
                    "source_section_id": int(item["source_section_id"]), "subject_code": "22SL401",
                    "subject_name": "Synthetic Self-Learning / Experiential Learning", "component": "L",
                    "weekly_periods_candidate": int(scenario["normalization_assumptions"]["year4_sl_el"]["candidate_periods_per_section"]),
                    "requires_gpu_candidate": False, "mapping_status": "SYNTHETIC_UNAPPROVED_ADDITION",
                    "synthetic_addition": "year4_sl_el"})
    expected_candidate_periods = (
        sum(int(row["weekly_periods_candidate"]) for row in source_rows) if raw_source_only
        else int(scenario["normalization_assumptions"]["normalized_candidate_periods"])
    )
    assert sum(int(row["weekly_periods_candidate"]) for row in normalized) == expected_candidate_periods
    assert len({row["source_component_id"] for row in normalized}) == len(normalized)

    institution_id = (await conn.execute(text("""INSERT INTO institutions
        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
        VALUES (:name,:short,CAST(:days AS jsonb),:periods,50,'08:15',true,now(),now()) RETURNING id"""),
        {"name": f"Synthetic 44 Acceptance {token}", "short": f"S44-{token}",
         "days": json.dumps(days), "periods": periods_per_day})).scalar_one()
    year_id = (await conn.execute(text("""INSERT INTO academic_years
        (institution_id,year,semester,is_current,created_at,updated_at)
        VALUES (:institution,:year,:semester,true,now(),now()) RETURNING id"""),
        {"institution": institution_id, "year": scenario["academic_year"],
         "semester": scenario["semester"]})).scalar_one()
    dept_id = (await conn.execute(text("""INSERT INTO departments
        (institution_id,code,name,created_at,updated_at)
        VALUES (:institution,:code,:name,now(),now()) RETURNING id"""),
        {"institution": institution_id, "code": f"S44D-{token}", "name": "Synthetic 44 Department"})).scalar_one()
    branch_id = (await conn.execute(text("""INSERT INTO branches
        (institution_id,dept_id,code,name,created_at,updated_at)
        VALUES (:institution,:dept,:code,:name,now(),now()) RETURNING id"""),
        {"institution": institution_id, "dept": dept_id, "code": f"S44B-{token}", "name": "Synthetic 44 Branch"})).scalar_one()

    venue_profile = scenario.get("operational_venue_profile")
    if venue_profile:
        assert venue_profile["status"] == "SYNTHETIC_UNAPPROVED_OPERATIONAL_SHAPE"
        room_rows = [(item["code"], item["room_type"], bool(item["gpu_capable"]), int(item["capacity"]))
                     for item in venue_profile["room_manifest"]]
        expected_counts = venue_profile["inventory_counts"]
        assert len(room_rows) == venue_profile["total_physical_venues"] == 39
        assert sum(row[1] == "classroom" for row in room_rows) == expected_counts["classroom"] == 24
        assert sum(row[1] == "computer_lab" for row in room_rows) == expected_counts["computer_lab"] == 12
        assert sum(row[1] == "gpu_lab" for row in room_rows) == expected_counts["gpu_lab"] == 3
        room_codes = {row[0] for row in room_rows}
        for requirement in scenario["tas_candidate_decisions"]["required_joint_sessions"]:
            assert requirement["room_code"] in room_codes, requirement
            room = next(row for row in room_rows if row[0] == requirement["room_code"])
            expected_type = "computer_lab" if requirement["component_type"] == "P" else "classroom"
            assert room[1] == expected_type, (requirement, room)
            assert room[3] >= 48, (requirement, room)
    else:
        room_rows = []
        for index in range(1, 45):
            room_rows.append((f"S44-{token}-CR{index:02d}", "classroom", False, 1000))
        for index in range(1, 21):
            room_rows.append((f"S44-{token}-LAB{index:02d}", "computer_lab", False, 1000))
        for item in scenario["tas_candidate_decisions"]["required_joint_sessions"]:
            room_type = "computer_lab" if item["component_type"] == "P" else "classroom"
            room_rows.append((item["room_code"], room_type, False, 1000))
        if any(item.get("requires_gpu_candidate") for item in source_rows):
            for index in range(1, 21):
                room_rows.append((f"S44-{token}-GPU{index:02d}", "gpu_lab", True, 1000))
    room_ids_by_code = {}
    for index, (code, room_type, gpu, capacity) in enumerate(room_rows):
        if code in room_ids_by_code:
            continue
        room_ids_by_code[code] = int((await conn.execute(text("""INSERT INTO rooms
            (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
            VALUES (:institution,:dept,:code,:room_type,:capacity,'SYN','SYNTHETIC',:gpu,true,now(),now()) RETURNING id"""),
            {"institution": institution_id, "dept": dept_id, "code": code,
             "room_type": room_type, "capacity": capacity, "gpu": gpu})).scalar_one())

    shift_profile_id = int((await conn.execute(text("""INSERT INTO calendar_shifts
        (institution_id,academic_year_id,code,name,start_time,end_time,is_default,is_active,created_at,updated_at)
        VALUES (:institution,:year_id,'REGULAR','Regular Shift','08:15','16:05',true,true,now(),now()) RETURNING id"""),
        {"institution": institution_id, "year_id": year_id})).scalar_one())

    synthetic_section_ids: dict[int, int] = {}
    section_names: list[str] = []
    source_section_name_to_id: dict[str, int] = {}
    for index, item in enumerate(sections_source, start=1):
        source_id = int(item["source_section_id"])
        name = f"{item['synthetic_section_name']} {token}"
        section_id = int((await conn.execute(text("""INSERT INTO sections
            (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
            VALUES (:institution,:branch,:year,:label,:name,24,:year_id,true,now(),now()) RETURNING id"""),
            {"institution": institution_id, "branch": branch_id, "year": int(item["year_level"]),
             "label": f"{index:02d}", "name": name, "year_id": year_id})).scalar_one())
        await conn.execute(text("""INSERT INTO section_profiles
            (institution_id,section_id,shift_code,shift_profile_id,created_at,updated_at)
            VALUES (:institution,:section_id,'REGULAR',:shift_profile_id,now(),now())"""),
            {"institution": institution_id, "section_id": section_id, "shift_profile_id": shift_profile_id})
        synthetic_section_ids[source_id] = section_id
        source_section_name_to_id[item["source_section_name"]] = section_id
        section_names.append(name)

    availability = {day: list(range(1, periods_per_day + 1)) for day in days}
    component_faculty: dict[tuple[int, str, str], tuple[int, list[int]]] = {}
    # Create subject rows per course and demand rows per section/course.
    rows_by_code: dict[str, list[dict]] = defaultdict(list)
    demand_by_section_code: dict[tuple[int, str], dict[str, int]] = defaultdict(lambda: {"L": 0, "T": 0, "P": 0})
    for row in normalized:
        source_id, code, component = int(row["source_section_id"]), str(row["subject_code"]), str(row["component"])
        if component not in "LTP":
            raise AssertionError(f"Unsupported synthetic component {component!r} in {row['source_component_id']}")
        periods = int(row["weekly_periods_candidate"])
        demand_by_section_code[(source_id, code)][component] += periods
        rows_by_code[code].append(row)

    subject_ids = {}
    for code, course_rows in rows_by_code.items():
        components = {str(row["component"]) for row in course_rows}
        slot_type = "P" if "P" in components else "T" if "T" in components else "L"
        subject_ids[code] = int((await conn.execute(text("""INSERT INTO subjects
            (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
            VALUES (:institution,:dept,:code,:name,0,0,0,:is_lab,:gpu,:slot,now(),now()) RETURNING id"""),
            {"institution": institution_id, "dept": dept_id, "code": code,
             "name": str(course_rows[0].get("subject_name") or code), "is_lab": "P" in components,
             "gpu": any(bool(row.get("requires_gpu_candidate")) for row in course_rows), "slot": slot_type})).scalar_one())

    demand_by_section: dict[int, int] = defaultdict(int)
    joint_group_by_component: dict[tuple[int, str, str], str] = {}
    joint_requirements = [] if raw_source_only else scenario["tas_candidate_decisions"]["required_joint_sessions"]
    for requirement in joint_requirements:
        group_sections = [source_section_name_to_id[name] for name in requirement["section_names"]]
        for section_id in group_sections:
            source_id = next(key for key, value in synthetic_section_ids.items() if value == section_id)
            key = (source_id, requirement["subject_code"], requirement["component_type"])
            prior = joint_group_by_component.setdefault(key, requirement["group_id"])
            assert prior == requirement["group_id"], f"Ambiguous synthetic shared staffing for {key}: {prior} / {requirement['group_id']}"

    shared_staff: dict[str, tuple[int, list[int]]] = {}
    staff_serial = 0
    async def create_synthetic_staff(label: str, *, co: bool = False) -> int:
        nonlocal staff_serial
        staff_serial += 1
        staff_number = staff_serial
        employee = f"S44-{token}-F{staff_number:04d}"
        return int((await conn.execute(text("""INSERT INTO faculty
            (institution_id,dept_id,employee_id,name,designation,cadre,relief_hours,max_hours_per_week,max_daily_classes,is_external,availability,created_at,updated_at)
            VALUES (:institution,:dept,:employee,:name,'Assistant Professor','ASSISTANT_PROFESSOR',0,40,8,false,CAST(:availability AS json),now(),now()) RETURNING id"""),
            {"institution": institution_id, "dept": dept_id, "employee": employee,
             "name": f"Synthetic {'Co-' if co else ''}Faculty {token}-{label}-{staff_number:04d}",
             "availability": json.dumps(availability)})).scalar_one())

    faculty_pool_size = int(scenario["synthetic_faculty_pool"]["pool_size"])
    synthetic_faculty_pool = [
        await create_synthetic_staff(f"POOL-{index:03d}")
        for index in range(1, faculty_pool_size + 1)
    ]
    pool_cursor = 0

    def take_pool_faculty() -> int:
        nonlocal pool_cursor
        faculty_id = synthetic_faculty_pool[pool_cursor % len(synthetic_faculty_pool)]
        pool_cursor += 1
        return faculty_id

    for (source_id, code), components in demand_by_section_code.items():
        faculty_ids = {}
        for component, amount in components.items():
            if amount <= 0:
                continue
            joint_group = joint_group_by_component.get((source_id, code, component))
            if joint_group:
                if joint_group not in shared_staff:
                    lead = take_pool_faculty()
                    shared_staff[joint_group] = (lead, [])
                faculty_ids[component] = shared_staff[joint_group]
            else:
                lead = take_pool_faculty()
                co_ids = [take_pool_faculty()] if component == "P" else []
                faculty_ids[component] = (lead, co_ids)
            component_faculty[(source_id, code, component)] = faculty_ids[component]
        lecture_faculty = faculty_ids.get("L", (None, []))[0]
        tutorial_faculty = faculty_ids.get("T", (None, []))[0]
        lab_faculty, lab_co = faculty_ids.get("P", (None, []))
        await conn.execute(text("""INSERT INTO section_subjects
            (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
             lecture_faculty_id,tutorial_faculty_id,lab_lead_faculty_id,lab_co_faculty_ids,created_at,updated_at)
            VALUES (:institution,:section,:subject,:lecture,:tutorial,:lab,:lecture_faculty,:tutorial_faculty,:lab_faculty,CAST(:co AS json),now(),now())"""),
            {"institution": institution_id, "section": synthetic_section_ids[source_id], "subject": subject_ids[code],
             "lecture": components["L"], "tutorial": components["T"], "lab": components["P"],
             "lecture_faculty": lecture_faculty, "tutorial_faculty": tutorial_faculty,
             "lab_faculty": lab_faculty, "co": json.dumps(lab_co)})
        demand_by_section[synthetic_section_ids[source_id]] += sum(components.values())

    intervals = ((time(8,15),time(9,5)),(time(9,5),time(9,55)),(time(10,10),time(11,0)),
        (time(11,0),time(11,50)),(time(11,50),time(12,40)),(time(13,40),time(14,30)),
        (time(14,30),time(15,20)),(time(15,20),time(16,5)))
    for day in days:
        for period in range(1, periods_per_day + 1):
            start_at, end_at = intervals[period - 1]
            await conn.execute(text("""INSERT INTO time_slots
                (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
                VALUES (:institution,:day,:period,:label,:start,:end,false,now(),now())"""),
                {"institution": institution_id, "day": day, "period": period,
                 "label": f"P{period}", "start": start_at, "end": end_at})

    # Create one synthetic CombinedCohort row per scoped component group so
    # the route has coherent, explicitly synthetic source master data.
    for item in joint_requirements:
        source_names = item["section_names"]
        primary_id = source_section_name_to_id[source_names[0]]
        room_id = room_ids_by_code[item["room_code"]]
        await conn.execute(text("""INSERT INTO combined_cohorts
            (institution_id,code,primary_section_id,primary_section_name,secondary_section_names,subject_code,subject_name,
             designated_room_id,designated_room_code,room_capacity_needed,is_active,created_at,updated_at)
            VALUES (:institution,:code,:primary_id,:primary_name,CAST(:secondary AS json),:subject,:subject_name,
             :room_id,:room_code,48,true,now(),now())"""),
            {"institution": institution_id, "code": item["group_id"], "primary_id": primary_id,
             "primary_name": next(item["synthetic_section_name"] + " " + token for item in sections_source
                                   if item["source_section_name"] == source_names[0]),
             "secondary": json.dumps([next(item["synthetic_section_name"] + " " + token for item in sections_source
                                           if item["source_section_name"] == name) for name in source_names[1:]]),
             "subject": item["subject_code"], "subject_name": item["subject_code"],
             "room_id": room_id, "room_code": item["room_code"]})

    base_version_id = int((await conn.execute(text("""INSERT INTO timetable_versions
        (institution_id,academic_year_id,version_label,is_current,source,notes,created_at,updated_at)
        VALUES (:institution,:year,'SYNTHETIC-BASE',true,'MANUAL',:notes,now(),now()) RETURNING id"""),
        {"institution": institution_id, "year": year_id,
         "notes": "Synthetic 44-section source-derived fixture; not an ACSE timetable."})).scalar_one())
    credit_component_rows: dict[tuple[int, str, str], dict] = {}
    omitted_credit_periods = 0
    special_types = {"22LB001": "LIBRARY", "22CN001": "COUNSELLING",
                     "22SL401": "SL_EL", "SL_EL": "SL_EL",
                     "22MH301": "MINORS", "22OE301": "OE"}
    for row in normalized:
        source_section_id = int(row["source_section_id"])
        source_code = str(row["subject_code"]).strip().upper()
        component = str(row["component"]).strip().upper()
        year_level = int(source_section_by_id[source_section_id]["year_level"])
        # The wizard intentionally omits Year 3/4 Library rows before creating
        # its solver-facing component list; CREDITS must cover that exact list.
        if source_code == "22LB001" and year_level in (3, 4):
            omitted_credit_periods += int(row["weekly_periods_candidate"])
            continue
        # wizard_solve rewrites fourth-year pure SL source rows to this solver
        # identity while preserving their 12-period candidate demand.
        code = "SL_EL" if source_code == "22SL401" and year_level == 4 else source_code
        component_type = special_types.get(code, component) if component == "L" else component
        section_id = synthetic_section_ids[source_section_id]
        identity = (section_id, code, component_type)
        record = credit_component_rows.setdefault(identity, {
            "section_id": section_id, "subject_code": code,
            "component_type": component_type, "weekly_periods": 0,
            "source_subject_code": source_code, "source_refs": [],
        })
        record["weekly_periods"] += int(row["weekly_periods_candidate"])
        record["source_refs"].append(str(row["source_component_id"]))
    credits_components = []
    credits_source_ref_map = {}
    for index, (_, record) in enumerate(sorted(credit_component_rows.items()), start=1):
        source_ref = f"S44C:{index:04d}"
        credits_components.append({
            "section_id": record["section_id"], "subject_code": record["subject_code"],
            "component_type": record["component_type"], "weekly_periods": record["weekly_periods"],
            "source_subject_code": record["source_subject_code"],
            "source_ref": source_ref,
        })
        credits_source_ref_map[source_ref] = {
            "section_id": record["section_id"], "subject_code": record["subject_code"],
            "component_type": record["component_type"], "weekly_periods": record["weekly_periods"],
            "source_component_ids": sorted(record["source_refs"]),
            "provenance": "synthetic_full44_20261117/source_components.json rows; see canonical key IDs",
        }
    credits_component_count = len(credits_components)
    credits_manifest_sha256 = _credits_projection_sha256(credits_components)
    credits_source_ref = f"S44-MANIFEST:{token}"
    special_self_directed_codes = {"22LB001", "22CN001", "22SL401", "22MH301", "22OE301"}
    eligible_synthetic_faculty_ids: set[int] = set()
    for (source_id, code, component), (lead_id, co_ids) in component_faculty.items():
        year_level = int(source_section_by_id[source_id]["year_level"])
        if code == "22LB001" and year_level in (3, 4):
            continue
        if not (component == "L" and code in special_self_directed_codes):
            eligible_synthetic_faculty_ids.add(lead_id)
        eligible_synthetic_faculty_ids.update(co_ids)
    faculty_rows = (await conn.execute(text("""SELECT id, cadre, relief_hours FROM faculty
        WHERE institution_id=:institution ORDER BY id"""), {"institution": institution_id})).all()
    faculty_rows = [(faculty_id, cadre, relief_hours)
                    for faculty_id, cadre, relief_hours in faculty_rows
                    if int(faculty_id) in eligible_synthetic_faculty_ids]
    assert {int(faculty_id) for faculty_id, _, _ in faculty_rows} == eligible_synthetic_faculty_ids
    assert len(faculty_rows) == faculty_pool_size
    relief_limits = [{
        "faculty_id": int(faculty_id), "cadre": str(cadre),
        "weekly_limit": int(scenario["synthetic_policy_parameters"]["RELIEF"][
            "limits_by_cadre"][str(cadre).strip().upper()]["weekly_limit"]),
        "relief_periods": int(relief_hours or 0),
        "source_ref": f"synthetic_full44_20261117#faculty:{int(faculty_id)};zero-relief-test-assumption",
    } for faculty_id, cadre, relief_hours in faculty_rows]
    relief_faculty_count = len(relief_limits)
    relief_manifest_sha256 = _relief_projection_sha256(relief_limits)
    relief_source_ref = f"S44-RELIEF:{token}"
    admin_email = f"s44-{token}-admin@synthetic.test"
    proposer_email = f"s44-{token}-proposer@synthetic.test"
    reviewer_email = f"s44-{token}-reviewer@synthetic.test"
    admin_id = int((await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:institution,:email,:hash,'ADMIN',true,now(),now()) RETURNING id"""),
        {"institution": institution_id, "email": admin_email, "hash": hash_password(password)})).scalar_one())
    proposer_id = int((await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:institution,:email,:hash,'HOD',true,now(),now()) RETURNING id"""),
        {"institution": institution_id, "email": proposer_email, "hash": hash_password(password)})).scalar_one())
    reviewer_id = int((await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:institution,:email,:hash,'HOD',true,now(),now()) RETURNING id"""),
        {"institution": institution_id, "email": reviewer_email, "hash": hash_password(password)})).scalar_one())
    return {"institution": int(institution_id), "year": int(year_id),
        "sections": list(synthetic_section_ids.values()), "section_names": section_names,
        "rooms": list(room_ids_by_code.values()), "base_version": base_version_id,
        "admin": admin_id, "admin_email": admin_email, "proposer": proposer_id,
        "proposer_email": proposer_email, "reviewer": reviewer_id,
        "reviewer_email": reviewer_email, "password": password, "token": token,
        "source_section_ids": synthetic_section_ids, "source_section_name_to_id": source_section_name_to_id,
        "section_years": {synthetic_section_ids[int(item["source_section_id"])]: int(item["year_level"]) for item in sections_source},
        "demand_by_section": dict(demand_by_section), "normalized_component_ledger_rows": len(normalized),
        "seeded_section_subject_rows": len(demand_by_section_code),
        "normalized_candidate_periods": expected_candidate_periods, "source_component_rows": len(source_rows),
        "source_candidate_periods": sum(int(row["weekly_periods_candidate"]) for row in source_rows),
        "credits_components": credits_components,
        "credits_source_ref_map": credits_source_ref_map,
        "credits_component_count": credits_component_count,
        "credits_manifest_sha256": credits_manifest_sha256,
        "credits_source_ref": credits_source_ref,
        "credits_omitted_periods": omitted_credit_periods,
        "relief_faculty_limits": relief_limits,
        "relief_faculty_count": relief_faculty_count,
        "faculty_pool_size": faculty_pool_size,
        "relief_manifest_sha256": relief_manifest_sha256,
        "relief_source_ref": relief_source_ref,
        "synthetic_component_additions": [row for row in normalized if row.get("synthetic_addition")],
        "gpu_room_codes": [code for code, room_type, gpu, _capacity in room_rows if gpu],
        "room_count": len(room_ids_by_code),
        "venue_inventory_counts": ({room_type: sum(row[1] == room_type for row in room_rows)
                                     for room_type in ("classroom", "computer_lab", "gpu_lab")}
                                    if venue_profile else None),
        "venue_profile_id": scenario.get("profile_id", "existing_99_room_test_pool"),
        "shared_staffing_by_group": {group: {"mode": "SHARED_LEAD", "lead_faculty_id": ids[0],
            "co_faculty_ids": ids[1], "member_section_ids": [synthetic_section_ids[int(next(
                item["source_section_id"] for item in sections_source
                if item["source_section_name"] == name))] for name in next(
                    req["section_names"] for req in joint_requirements
                    if req["group_id"] == group)]} for group, ids in shared_staff.items()}}


async def _approve_all_synthetic_topics(client: AsyncClient, fixture: dict, scenario: dict,
                                         proposer_headers: dict, reviewer_headers: dict,
                                         approver_headers: dict) -> None:
    section_ids = [int(value) for value in fixture["sections"]]
    section_map = {str(section_id): (1 if fixture["section_years"][section_id] == 2 else 0)
                   for section_id in section_ids}
    quota_map = {str(section_id): int(fixture["demand_by_section"][section_id]) for section_id in section_ids}
    days = list(scenario["working_days"])
    tas = []
    source_name_to_id = fixture["source_section_name_to_id"]
    for requirement in scenario["tas_candidate_decisions"]["required_joint_sessions"]:
        tas.append({
            "group_id": requirement["group_id"],
            "section_ids": [int(source_name_to_id[name]) for name in requirement["section_names"]],
            "subject_code": requirement["subject_code"],
            "component_type": requirement["component_type"],
            "periods": int(requirement["periods"]),
            "source_ref": requirement["source_ref"],
            "room_code": requirement["room_code"],
            "faculty_mode": requirement["faculty_mode"],
        })
    source_rows = json.loads((FIXTURE_DIR / "source_components.json").read_text(encoding="utf-8"))["rows"]
    gpu_courses = {row["subject_code"]: list(fixture["gpu_room_codes"])
                   for row in source_rows if row.get("requires_gpu_candidate")}
    policy_profile = scenario["synthetic_policy_parameters"]
    credits_payload = {"unit": "weekly_periods", "coverage_scope": "all_selected_components",
                       "component_count": fixture["credits_component_count"],
                       "component_manifest_sha256": fixture["credits_manifest_sha256"],
                       "source_ref": fixture["credits_source_ref"]}
    assert len(json.dumps(credits_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) < 64 * 1024
    assert fixture["credits_component_count"] == 722 == policy_profile["CREDITS"]["component_count"]
    assert len(fixture["credits_manifest_sha256"]) == 64
    assert _credits_projection_sha256(fixture["credits_components"]) == fixture["credits_manifest_sha256"]
    assert fixture["credits_source_ref"] == f"S44-MANIFEST:{fixture['token']}"
    assert set(fixture["credits_source_ref_map"]) == {
        row["source_ref"] for row in fixture["credits_components"]}
    mapped_source_ids = [source_id for value in fixture["credits_source_ref_map"].values()
                         for source_id in value["source_component_ids"]]
    assert len(mapped_source_ids) == len(set(mapped_source_ids))
    assert all(value["source_component_ids"] for value in fixture["credits_source_ref_map"].values())
    params = {
        "BELL_TIMES": {"working_days": days, "daily_periods": 8,
                       "periods": [{"day": day, "period": period} for day in days for period in range(1, 9)]},
        "COUNSELLING": {"day": "WED", "period": 5},
        "CREDITS": {"unit": "weekly_periods", "coverage_scope": "all_selected_components",
                    "component_count": fixture["credits_component_count"],
                    "component_manifest_sha256": fixture["credits_manifest_sha256"],
                    "source_ref": fixture["credits_source_ref"]},
        "GPU_ROOMS": {"applicable": bool(gpu_courses), "course_room_codes": gpu_courses},
        "LAB_SPAN": {"max_continuous_periods": 2},
        "LIBRARY": {"required_periods_by_section": section_map, "allowed_days": ["WED"],
                    "allowed_periods": [3, 4, 5]},
        "MINORS": {
            "applicable": True,
            "weekdays": ["WED", "THU"],
            "periods": [7, 8],
            "scope_mode": policy_profile["MINORS"]["scope_mode"],
        },
        "RELIEF": {"unit": "weekly_contact_periods",
                    "coverage_scope": "all_solver_eligible_faculty",
                    "faculty_count": fixture["relief_faculty_count"],
                    "faculty_manifest_sha256": fixture["relief_manifest_sha256"],
                    "limits_by_cadre": policy_profile["RELIEF"]["limits_by_cadre"],
                    "source_ref": fixture["relief_source_ref"]},
        "SAT_P8": {"blocked": True, "day": "SAT", "period": 8},
        "TAS": {"required_joint_sessions": tas, "not_applicable_reason": ""},
        "WEEKLY_QUOTAS": {"periods_by_section": quota_map},
        "YEAR3_SL": {"applicable": policy_profile["YEAR3_SL"]["applicable"],
                     "allowed_slots": policy_profile["YEAR3_SL"]["allowed_slots"]},
        "YEAR4_SL": {"applicable": policy_profile["YEAR4_SL"]["applicable"],
                     "allowed_slots": policy_profile["YEAR4_SL"]["allowed_slots"]},
    }
    assert set(params["YEAR3_SL"]) == {"applicable", "allowed_slots"}
    assert set(params["YEAR4_SL"]) == {"applicable", "allowed_slots"}
    today = date.today()
    for topic, parameters in params.items():
        proposal = await client.post("/api/v1/academic-policies", headers=proposer_headers, json={
            "academic_year_id": fixture["year"], "topic": topic,
            "scope": {"cohort_years": sorted(set(fixture["section_years"].values())), "section_ids": section_ids},
            "rule_version": "synthetic-full44-v2",
            "effective_from": today.isoformat(),
            "effective_to": (today + timedelta(days=365)).isoformat(),
            "parameters": parameters,
            "source_authority": "Synthetic test-only policy. No institutional authority.",
            "reason": "Explicit synthetic P08 44-section software acceptance fixture.",
        })
        assert proposal.status_code == 201, f"{topic}: {proposal.text}"
        policy_id = proposal.json()["id"]
        for action, sequence, actor_headers in (
            ("REVIEWED", 1, reviewer_headers),
            ("APPROVED", 2, approver_headers),
        ):
            decision = await client.post(f"/api/v1/academic-policies/{policy_id}/decisions",
                headers=actor_headers, json={
                    "action": action, "expected_sequence": sequence,
                    "reason": f"Synthetic test-only {action.lower()}.",
                    "source_evidence": "synthetic_full44_20261117/scenario.json",
                })
            assert decision.status_code == 200, f"{topic}/{action}: {decision.text}"


async def test_p08_synthetic_full44_authenticated_wizard_celery_uses_digest_bound_policies(
    monkeypatch,
):
    provisional_class_coverage = os.getenv("P08_PROVISIONAL_CLASS_ONLY") == "1"
    # The pytest process may already have imported main.py through conftest.
    # Disable every decision-engine selector and clear any initialized router
    # before exercising the model-independent solver path.
    from app.services.laya_service import laya_engine

    for name in ("DECISION_ENGINE_BACKEND", "DECISION_MODEL_BACKEND", "LAYA_BACKEND"):
        monkeypatch.setenv(name, "disabled")
    monkeypatch.setenv("LAYA_SERVICE_URL", P08_LAYA_SENTINEL_URL)
    monkeypatch.setattr(laya_engine, "_router", None)
    assert laya_engine._router is None

    from urllib.parse import urlsplit

    from app.api.v1 import solve_jobs as solve_jobs_api
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
    from backend.tasks.solve_job_tasks import execute_durable_solve_job

    configured_scenario = Path(os.environ.get("P08_SYNTHETIC_SCENARIO_PATH", FIXTURE_DIR / "scenario.json")).resolve()
    assert configured_scenario.parent == FIXTURE_DIR.resolve(), configured_scenario
    scenario = json.loads(configured_scenario.read_text(encoding="utf-8"))
    source_fixture = json.loads((FIXTURE_DIR / "source_components.json").read_text(encoding="utf-8"))
    source_rows = source_fixture["rows"]
    canonical_csv_path = Path(os.environ.get("TIMETABLE_CANONICAL_DEMAND_CSV_PATH") or
                              (_p08_repo_root() / "data" / "TIMETABLE_CANONICAL_CURRICULUM_DEMAND.csv"))
    assert canonical_csv_path.is_file(), f"Canonical demand CSV is unavailable at {canonical_csv_path}"
    canonical_csv_sha256 = hashlib.sha256(canonical_csv_path.read_bytes()).hexdigest().upper()
    expected_csv_sha256 = os.environ.get("TIMETABLE_CANONICAL_DEMAND_CSV_SHA256")
    if expected_csv_sha256:
        assert canonical_csv_sha256 == expected_csv_sha256, "Mounted canonical demand CSV hash differs from host preflight"
    elif os.getenv("TIMETABLE_P08_RETAINED_TARGET") == "1":
        raise AssertionError("Retained P08 requires the host-verified canonical demand CSV SHA-256")
    with canonical_csv_path.open("r", encoding="utf-8-sig", newline="") as canonical_csv_file:
        canonical_rows = list(csv.DictReader(canonical_csv_file))
    source_ids = [row["source_component_id"] for row in source_rows]
    assert len(source_rows) == int(scenario["source_components"]) == 680
    assert len(source_ids) == len(set(source_ids))
    assert set(source_ids) == {row["canonical_key"] for row in canonical_rows}
    canonical_by_key = {row["canonical_key"]: row for row in canonical_rows}
    fixture_by_key = {row["source_component_id"]: row for row in source_rows}
    for canonical_key, canonical_row in canonical_by_key.items():
        fixture_row = fixture_by_key[canonical_key]
        assert (
            fixture_row["section_name"], fixture_row["subject_code"], fixture_row["component"],
            int(fixture_row["weekly_periods_candidate"]),
        ) == (
            canonical_row["section_name"], canonical_row["subject_code"], canonical_row["component"],
            int(canonical_row["database_requirement_value"]),
        ), f"Canonical source mismatch for {canonical_key}"
    assert sum(int(row["weekly_periods_candidate"]) for row in source_rows) == scenario["source_periods_candidate"] == 1618
    assert {component: sum(int(row["weekly_periods_candidate"]) for row in source_rows
                           if row["component"] == component)
            for component in "LTP"} == scenario["source_periods_by_component"]
    normalization = scenario["normalization_assumptions"]
    assert source_fixture["normalization"]["normalized_candidate_periods"] == normalization["normalized_candidate_periods"] == 1742
    assert normalization["library"]["source_periods"] == 19
    assert normalization["library"]["first_year_periods_removed"] == 4
    assert normalization["library"]["year2_existing_periods"] == 15
    assert normalization["library"]["year2_existing_periods_after_dedup"] == 11
    assert normalization["library"]["year2_duplicate_periods_removed"] == 4
    assert normalization["library"]["year2_missing_periods_added"] == 9
    assert normalization["library"]["new_year2_sections_added"] == 9
    assert len(normalization["library"]["normalization_steps"]) == 3
    assert all(step["status"] == "SYNTHETIC_UNAPPROVED" for step in normalization["library"]["normalization_steps"])
    assert normalization["library"]["year2_target_periods"] == 20
    assert normalization["library"]["net_period_change"] == 1
    assert normalization["counselling"]["source_periods"] == 17
    assert normalization["counselling"]["new_sections_added"] == 27
    assert normalization["counselling"]["added_periods"] == 27
    assert normalization["year4_sl_el"]["added_periods"] == 96
    assert 1742 == 1618 + 1 + 27 + 96
    source_tas_evidence = scenario["tas_candidate_decisions"]["source_candidate_evidence"]
    tas = scenario["tas_candidate_decisions"]["required_joint_sessions"]
    assert len(source_tas_evidence) == 17 and len({item["group_id"] for item in source_tas_evidence}) == 17
    assert len(tas) == 15 and len({item["group_id"] for item in tas}) == 15
    assert scenario["tas_candidate_decisions"]["deduplication"]["executable_group_count"] == 15
    aliases = {item["group_id"]: item.get("directive_aliases", []) for item in tas if item.get("directive_aliases")}
    assert aliases == {"COMB_05-L": ["COMB_16-L"], "COMB_05-P": ["COMB_16-P"]}
    for item in tas:
        assert len(item["section_names"]) >= 2 and "canonical_keys=" in item["source_ref"]
        assert item["faculty_mode"] == "SHARED_LEAD"
        assert "|" in item["source_ref"] and "synthetic_transform=" in item["source_ref"]
    mismatch = scenario["historical_pre_p06_quota_trim_observation"]
    expected_after_fix = scenario["expected_after_p06_demand_gate"]
    mismatch_rows = {row["source_component_id"]: row for row in source_rows}
    assert sum(int(row["weekly_periods_candidate"]) for row in source_rows
               if row["source_section_id"] == mismatch["source_section_id"]) == mismatch["raw_source_periods"] == 44
    assert mismatch_rows["1:1:685:129:59:T"]["weekly_periods_candidate"] == 4
    assert mismatch_rows["1:1:685:127:197:L"]["weekly_periods_candidate"] == 5
    assert not any(row["subject_code"] == "22CN001" and row["source_section_id"] == 685 for row in source_rows)
    assert expected_after_fix["canonical_demand"] == expected_after_fix["approved_synthetic_quota"] == expected_after_fix["working_solver_demand"] == 45
    assert expected_after_fix["periods_trimmed"] == 0 and expected_after_fix["source_rows_unchanged"] is True
    assert scenario["expected_unwired_topics"] == []
    assert scenario["expected_connected_policy_topics"] == ["CREDITS", "MINORS", "YEAR3_SL", "YEAR4_SL", "RELIEF"]
    assert scenario["synthetic_policy_parameters"]["MINORS"]["scope_mode"] == "section_enrollment"
    policy_profile = scenario["synthetic_policy_parameters"]
    assert policy_profile["status"] == "SYNTHETIC_UNAPPROVED"
    assert policy_profile["CREDITS"]["unit"] == "weekly_periods"
    assert policy_profile["CREDITS"]["coverage_scope"] == "all_selected_components"
    assert policy_profile["RELIEF"]["limits_by_cadre"]["ASSISTANT_PROFESSOR"]["weekly_limit"] == 16
    assert len(policy_profile["YEAR3_SL"]["allowed_slots"]) == 30
    assert len(policy_profile["YEAR4_SL"]["allowed_slots"]) == 12
    assert set(policy_profile["YEAR3_SL"]) == {"applicable", "allowed_slots", "rationale"}
    assert set(policy_profile["YEAR4_SL"]) == {"applicable", "allowed_slots", "rationale"}
    assert all(item["day"] in scenario["working_days"] and 1 <= item["period"] <= 8
               for topic in ("YEAR3_SL", "YEAR4_SL")
               for item in policy_profile[topic]["allowed_slots"])
    assert scenario["classification"] == "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
    assert scenario["publishable_as_real_timetable"] is False
    # Optional, separately labeled reconstruction of the November 23 export.
    # This modifies only the disposable synthetic tenant input after verifying
    # the checked-in baseline and never promotes the historical data to policy.
    historical_export = os.environ.get("P08_PROVISIONAL_EXPORT_COMPONENTS")
    if historical_export:
        assert provisional_class_coverage, "Historical export is class-only and nonpublishable"
        from copy import deepcopy
        export_path = Path(historical_export).resolve()
        with export_path.open(encoding="utf-8-sig", newline="") as export_file:
            export_rows = list(csv.DictReader(export_file))
        export_by_key = {(int(row["section_subject_id"]), row["activity"]): row for row in export_rows}
        assert len(export_rows) == len(export_by_key) == 688
        assert sum(int(row["periods"]) for row in export_rows) == 1622
        source_fixture = deepcopy(source_fixture)
        rows_by_key = {(int(row["source_section_subject_id"]), row["component"]): row
                       for row in source_fixture["rows"]}
        section_by_name = {row["source_section_name"]: row for row in source_fixture["sections"]}
        template = next(row for row in source_fixture["rows"] if row["subject_code"] == "22LB001")
        for key, export_row in export_by_key.items():
            if key in rows_by_key:
                item = rows_by_key[key]
                assert (item["section_name"], item["subject_code"]) == (export_row["section"], export_row["subject_code"])
                item["weekly_periods_candidate"] = int(export_row["periods"])
            else:
                assert export_row["subject_code"] == "22LB001" and export_row["activity"] == "L"
                section = section_by_name[export_row["section"]]
                item = dict(template)
                item.update(source_component_id=f"EXPORT23:{key[0]}:{key[1]}",
                            section_name=export_row["section"],
                            source_section_id=section["source_section_id"],
                            source_section_subject_id=key[0],
                            synthetic_section_name=section["synthetic_section_name"],
                            weekly_periods_candidate=int(export_row["periods"]),
                            mapping_status="SYNTHETIC_UNAPPROVED_EXPORT_20261123")
                source_fixture["rows"].append(item)
        assert len(source_fixture["rows"]) == 688
        assert sum(int(row["weekly_periods_candidate"]) for row in source_fixture["rows"]) == 1622
        scenario = deepcopy(scenario)
        scenario["scenario_id"] += "-export23-provisional-1622"
    raw_url, parsed = _master_url()
    redis_url = os.environ.get("REDIS_URL", "")
    retained_target = None
    if os.getenv("TIMETABLE_P08_RETAINED_TARGET") == "1":
        retained_target = validate_retained_target_environment(os.environ.copy())
        assert redis_url == retained_target.redis_url
        # Ownership and empty-schema checks precede loading the checked-in
        # schema-only baseline; no live clone or owner rows are imported.
        await bootstrap_retained_database(
            retained_target,
            evidence_dir=_p08_artifact_root(),
        )
    else:
        redis_parts = urlsplit(redis_url)
        assert (redis_parts.hostname in {"127.0.0.1", "localhost"}
                and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
                and redis_parts.path == "/0"), \
            "P08 must use only the automatic router's disposable Redis"
    monkeypatch.setattr(settings, "DATABASE_URL", _sqlalchemy_async_url(raw_url))
    monkeypatch.setattr(settings, "REDIS_URL", redis_url)
    probe = Redis.from_url(redis_url, decode_responses=True)
    await probe.ping()
    await probe.aclose()

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    if retained_target is None:
        await asyncio.to_thread(command.upgrade, config, "head")
    # The non-superuser owner remains the configured admin/test URL. The
    # migration/bootstrap role may seed or inspect only the synthetic fixture
    # tables when Alembic owns them; requests and Celery still use app_url.
    fixture_database_url = _sqlalchemy_async_url(retained_target.migration_url) if retained_target else raw_url
    admin_engine = create_async_engine(fixture_database_url)
    restricted_url = (make_url(_sqlalchemy_async_url(retained_target.app_url)) if retained_target
                      else parsed.set(username="timetable_app"))
    restricted_engine = create_async_engine(restricted_url)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted_engine, expire_on_commit=False, autoflush=False))
    monkeypatch.setattr(RedisCacheManager, "_redis", None)
    monkeypatch.setattr(RedisCacheManager, "_redis_available", None)

    password = f"synthetic-{uuid.uuid4().hex}-test"
    repo_root = _p08_repo_root()
    evidence_name = (
        "p08_provisional_class_coverage_full44_20261118" if provisional_class_coverage else
        "p08_synthetic_full44_operational39_20261117" if scenario.get("operational_venue_profile") else
        "p08_synthetic_full44_20261117"
    )
    evidence_dir = _p08_artifact_root() / evidence_name
    evidence_dir.mkdir(parents=True, exist_ok=True)
    worker_dir = evidence_dir / "worker_logs" / uuid.uuid4().hex
    worker_dir.mkdir(parents=True, exist_ok=True)
    worker_log_path = worker_dir / "worker.log"
    worker_log = None
    worker = None
    fixture = None
    terminal = None
    job_id = None
    diagnostic_token = uuid.uuid4().hex[:8]
    candidate_diagnostic_path = evidence_dir / f"candidate-diagnostic-{diagnostic_token}-raw-v1.json"
    candidate_diagnostic_summary_path = evidence_dir / f"candidate-diagnostic-{diagnostic_token}-summary-v1.json"
    solver_input_snapshot_path = evidence_dir / f"solver-input-{diagnostic_token}-v1.json"
    source_revision = _p08_source_revision(repo_root)

    def worker_text() -> str:
        return worker_log_path.read_text(encoding="utf-8", errors="replace") if worker_log_path.exists() else ""

    try:
        async with admin_engine.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections",
                          "subjects", "faculty", "rooms", "section_subjects", "time_slots", "combined_cohorts",
                          "academic_policy_versions", "academic_policy_events", "timetable_versions",
                          "timetable_entries", "timetable_entry_faculty", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                                        f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            fixture = await _seed_synthetic_44(
                conn, scenario, source_fixture, password,
                raw_source_only=provisional_class_coverage,
            )
            credit_keys = [(row["section_id"], row["subject_code"], row["component_type"])
                           for row in fixture["credits_components"]]
            assert len(credit_keys) == len(set(credit_keys))
            assert all(row["weekly_periods"] > 0 and row["source_ref"].startswith("S44C:")
                       for row in fixture["credits_components"])
            assert (sum(row["weekly_periods"] for row in fixture["credits_components"])
                    + fixture["credits_omitted_periods"]
                    == fixture["normalized_candidate_periods"]
                    == (1622 if historical_export else 1618 if provisional_class_coverage else 1742))
            assert len(fixture["relief_faculty_limits"]) == len({
                row["faculty_id"] for row in fixture["relief_faculty_limits"]})
            assert fixture["faculty_pool_size"] == 163 == scenario["synthetic_faculty_pool"]["pool_size"]
            assert fixture["relief_faculty_count"] == 163 == policy_profile["RELIEF"]["faculty_count"]
            assert len(fixture["relief_manifest_sha256"]) == 64
            assert _relief_projection_sha256(fixture["relief_faculty_limits"]) == fixture["relief_manifest_sha256"]
            assert fixture["relief_source_ref"] == f"S44-RELIEF:{fixture['token']}"
            relief_payload = {
                "unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
                "faculty_count": fixture["relief_faculty_count"],
                "faculty_manifest_sha256": fixture["relief_manifest_sha256"],
                "limits_by_cadre": policy_profile["RELIEF"]["limits_by_cadre"],
                "source_ref": fixture["relief_source_ref"],
            }
            assert len(json.dumps(relief_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) < 64 * 1024
            assert all(row["weekly_limit"] == 16 and row["relief_periods"] == 0
                       and row["source_ref"].startswith("synthetic_full44_20261117#faculty:")
                       for row in fixture["relief_faculty_limits"])
            credit_map_path = evidence_dir / "source_maps" / f"credits-source-map-{fixture['token']}.json"
            credit_map_path.parent.mkdir(parents=True, exist_ok=True)
            credit_map_bytes = json.dumps(fixture["credits_source_ref_map"], indent=2,
                                          ensure_ascii=False).encode("utf-8")
            credit_map_path.write_bytes(credit_map_bytes)
            credit_map_sha256 = hashlib.sha256(credit_map_bytes).hexdigest().upper()
            relief_map_path = evidence_dir / "source_maps" / f"relief-source-map-{fixture['token']}.json"
            relief_map_path.parent.mkdir(parents=True, exist_ok=True)
            relief_map_bytes = json.dumps({
                "classification": "SYNTHETIC_UNAPPROVED",
                "scenario_id": scenario["scenario_id"],
                "source_ref": fixture["relief_source_ref"],
                "faculty_count": fixture["relief_faculty_count"],
                "manifest_sha256": fixture["relief_manifest_sha256"],
                "projection": _relief_projection(fixture["relief_faculty_limits"]),
                "faculty_limits": fixture["relief_faculty_limits"],
            }, indent=2, ensure_ascii=False).encode("utf-8")
            relief_map_path.write_bytes(relief_map_bytes)
            relief_map_sha256 = hashlib.sha256(relief_map_bytes).hexdigest().upper()
            assert len(fixture["shared_staffing_by_group"]) == (0 if provisional_class_coverage else 15)
            assert all(value["mode"] == "SHARED_LEAD" and len(value["member_section_ids"]) == 2
                       and len(set(value["member_section_ids"])) == 2 and value["lead_faculty_id"] > 0
                       and value["co_faculty_ids"] == []
                       for value in fixture["shared_staffing_by_group"].values())
            faculty_column = {"L": "lecture_faculty_id", "T": "tutorial_faculty_id", "P": "lab_lead_faculty_id"}
            for requirement in ([] if provisional_class_coverage else scenario["tas_candidate_decisions"]["required_joint_sessions"]):
                member_ids = [fixture["source_section_name_to_id"][name] for name in requirement["section_names"]]
                rows = (await conn.execute(text(f"""SELECT ss.section_id, ss.{faculty_column[requirement['component_type']]} AS faculty_id,
                    ss.lab_co_faculty_ids FROM section_subjects ss JOIN subjects s ON s.id=ss.subject_id
                    WHERE ss.institution_id=:tenant AND s.code=:code AND ss.section_id IN (:section_a,:section_b)"""),
                    {"tenant": fixture["institution"], "code": requirement["subject_code"],
                     "section_a": member_ids[0], "section_b": member_ids[1]})).all()
                assert len(rows) == 2 and {int(row.section_id) for row in rows} == set(member_ids), rows
                assert {int(row.faculty_id) for row in rows} == {fixture["shared_staffing_by_group"][requirement["group_id"]]["lead_faculty_id"]}, rows
                if requirement["component_type"] == "P":
                    assert all(not row.lab_co_faculty_ids for row in rows), rows

        worker_env = _build_p08_worker_env(
            os.environ,
            database_url=restricted_url.render_as_string(hide_password=False),
            redis_url=redis_url,
            diagnostic_path=str(candidate_diagnostic_path),
            solver_input_snapshot_path=str(solver_input_snapshot_path),
            source_revision=source_revision,
            snapshot_scenario_id=str(scenario["scenario_id"]),
        )
        worker_env["PYTHONPATH"] = os.pathsep.join(
            item for item in (str(repo_root), str(repo_root / "backend"), worker_env.get("PYTHONPATH", "")) if item
        )
        worker_database = make_url(worker_env["DATABASE_URL"])
        expected_worker_role = retained_target.app_user if retained_target else "timetable_app"
        assert worker_database.username == expected_worker_role, "Celery worker must use the restricted app role"
        assert (worker_database.host, worker_database.port, worker_database.database) == (
            restricted_url.host, restricted_url.port, restricted_url.database,
        ), "Celery worker database must be the same isolated database used for restricted API operations"
        import_probe = subprocess.run(
            [sys.executable, "-c", (
                "import importlib,json,pathlib; "
                "celery=importlib.import_module('backend.tasks.celery_app'); "
                "solve=importlib.import_module('backend.tasks.solve_job_tasks'); "
                "print(json.dumps({'celery':str(pathlib.Path(celery.__file__).resolve()),"
                "'solve_job':str(pathlib.Path(solve.__file__).resolve())}))"
            )],
            cwd=repo_root, env=worker_env, capture_output=True, text=True, check=False,
        )
        assert import_probe.returncode == 0, f"Celery current-source probe failed: {import_probe.stderr[-2000:]}"
        worker_source_provenance = json.loads(import_probe.stdout.strip().splitlines()[-1])
        current_task_root = repo_root / ("tasks" if repo_root == Path("/app") else "backend/tasks")
        for module_name in ("celery", "solve_job"):
            module_path = Path(worker_source_provenance[module_name]).resolve()
            expected_module_path = (current_task_root / ("celery_app.py" if module_name == "celery" else "solve_job_tasks.py")).resolve()
            assert module_path == expected_module_path, (
                f"Celery {module_name} imported stale/unmounted source {module_path}; expected {expected_module_path}"
            )
            worker_source_provenance[module_name + "_sha256"] = hashlib.sha256(module_path.read_bytes()).hexdigest().upper()
        worker_log = worker_log_path.open("w", encoding="utf-8")
        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
             "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
             f"--hostname=p08-s44-{uuid.uuid4().hex[:8]}@%h", "--without-gossip",
             "--without-mingle", "--without-heartbeat", "-Q", "celery"],
            cwd=repo_root, env=worker_env, stdout=worker_log, stderr=subprocess.STDOUT,
        )
        deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < deadline:
            if worker.poll() is not None:
                raise AssertionError(f"Disposable P08 worker exited before readiness:\n{worker_text()}")
            worker_log.flush()
            if "ready." in worker_text().lower():
                break
            await asyncio.sleep(0.1)
        else:
            raise AssertionError(f"Disposable P08 worker did not become ready:\n{worker_text()}")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p08-synthetic") as client:
            async def login(email: str) -> dict[str, str]:
                response = await client.post("/api/v1/auth/login", json={"username": email, "password": password})
                assert response.status_code == 200, response.text
                token = response.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}
                me = await client.get("/api/v1/auth/me", headers=headers)
                assert me.status_code == 200 and me.json()["institution_id"] == fixture["institution"]
                return headers

            admin_headers = await login(fixture["admin_email"])
            proposer_headers = await login(fixture["proposer_email"])
            reviewer_headers = await login(fixture["reviewer_email"])
            if not provisional_class_coverage:
                await _approve_all_synthetic_topics(
                    client, fixture, scenario, proposer_headers, reviewer_headers, admin_headers
                )

            before = await client.get("/api/v1/timetable/versions", params={"nocache": "true"}, headers=admin_headers)
            assert before.status_code == 200, before.text
            before_version_ids = {int(row["id"]) for row in before.json()}
            idempotency_key = f"synthetic-full44-{fixture['token']}"
            enqueue = await client.post("/api/v1/solve/generate-from-wizard",
                headers={**admin_headers, "Idempotency-Key": idempotency_key},
                json={"sections": fixture["section_names"], "generation_mode": "fresh",
                      "is_incremental": False, "defer_room_assignment": True,
                      "provisional_class_coverage": provisional_class_coverage,
                      "publish_if_complete": False,
                 "solver_timeout_seconds": int(scenario["solver_timeout_seconds"])})
            assert enqueue.status_code == 202, enqueue.text
            job_id = enqueue.json()["run_id"]
            assert enqueue.json()["status"] == "queued"

            terminal = None
            route_poll_timeout_seconds = int(scenario["route_poll_timeout_seconds"])
            end = asyncio.get_running_loop().time() + route_poll_timeout_seconds
            while asyncio.get_running_loop().time() < end:
                response = await client.get(f"/api/v1/solve/jobs/{job_id}?after_sequence=0", headers=admin_headers)
                assert response.status_code == 200, response.text
                body = response.json()
                if body["status"] in {"published", "draft", "failed", "cancelled"}:
                    terminal = body
                    break
                await asyncio.sleep(0.25)
            if terminal is None:
                evidence_dir = _p08_artifact_root() / evidence_name
                evidence_dir.mkdir(parents=True, exist_ok=True)
                raw_worker_lines = worker_text().splitlines()
                progress_lines = [line for line in raw_worker_lines if
                                  "Hierarchical Solver" in line or "[CP-SAT Solver]" in line]
                timeout_evidence = {
                    "classification": scenario["classification"],
                    "scenario_id": scenario["scenario_id"],
                    "publishable_as_real_timetable": False,
                    "tenant_id": fixture["institution"],
                    "section_count": len(fixture["sections"]),
                    "canonical_source_component_count": fixture["source_component_rows"],
                    "normalized_component_ledger_row_count": fixture["normalized_component_ledger_rows"],
                    "normalized_candidate_periods": fixture["normalized_candidate_periods"],
                    "credits_component_count": fixture["credits_component_count"],
                    "credits_manifest_sha256": fixture["credits_manifest_sha256"],
                    "credits_source_ref_map_path": str(credit_map_path),
                    "credits_source_ref_map_sha256": credit_map_sha256,
                    "relief_faculty_count": fixture["relief_faculty_count"],
                    "relief_manifest_sha256": fixture["relief_manifest_sha256"],
                    "relief_source_ref_map_path": str(relief_map_path),
                    "relief_source_ref_map_sha256": relief_map_sha256,
                    "job_id": job_id,
                    "last_observed_job_status": body.get("status") if body else None,
                    "outcome": f"RUNNING_AT_{route_poll_timeout_seconds}_SECOND_CLIENT_POLL_TIMEOUT",
                    "solver_started_observed": any("[CP-SAT Solver] Entering solve()" in line
                                                    for line in raw_worker_lines),
                    "last_observed_job_events": body.get("events", []) if body else [],
                    "hierarchical_solver_progress": progress_lines,
                    "persistence_readback_export": "NOT_COMPLETED_BEFORE_CLIENT_POLL_TIMEOUT",
                    "worker_log_path": str(worker_log_path),
                }
                (evidence_dir / f"attempt-{fixture['token']}.json").write_text(
                    json.dumps(timeout_evidence, indent=2, default=str), encoding="utf-8")
                raise AssertionError(
                    f"Synthetic 44 solve was still running after the bounded client poll; "
                    f"stage/evidence saved in attempt-{fixture['token']}.json."
                )
            evidence_dir = _p08_artifact_root() / evidence_name
            evidence_dir.mkdir(parents=True, exist_ok=True)
            raw_worker_lines = worker_text().splitlines()
            policy_lines = [line for line in raw_worker_lines
                            if "APPROVED_POLICY_EXECUTION_COVERAGE_INCOMPLETE" in line
                            or "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH" in line
                            or "Blocking CP-SAT because approved topic semantics" in line]
            worker_diagnostic_tail = "\n".join(raw_worker_lines[-100:])
            worker_diagnostic_tail = re.sub(r"(?:postgres(?:ql)?|redis)://[^\s]+", "<redacted-connection-uri>", worker_diagnostic_tail)
            run_evidence = {
                "classification": scenario["classification"],
                "scenario_id": scenario["scenario_id"],
                "publishable_as_real_timetable": False,
                "canonical_demand_csv_path": str(canonical_csv_path),
                "canonical_demand_csv_sha256": canonical_csv_sha256,
                "celery_worker_database_role": worker_database.username,
                "celery_current_source_modules": worker_source_provenance,
                "tenant_id": fixture["institution"],
                "section_count": len(fixture["sections"]),
                "venue_profile_id": fixture["venue_profile_id"],
                "venue_count": fixture["room_count"],
                "venue_inventory_counts": fixture["venue_inventory_counts"],
                "venue_capacity_assumptions": (scenario.get("operational_venue_profile", {}).get("capacities_by_type")
                                                if scenario.get("operational_venue_profile") else None),
                "canonical_source_component_count": fixture["source_component_rows"],
                "canonical_source_candidate_periods": fixture["source_candidate_periods"],
                "normalized_component_ledger_row_count": fixture["normalized_component_ledger_rows"],
                "seeded_section_subject_course_row_count": fixture["seeded_section_subject_rows"],
                "normalized_candidate_periods": fixture["normalized_candidate_periods"],
                "credits_component_count": len(fixture["credits_components"]),
                "credits_manifest_sha256": fixture["credits_manifest_sha256"],
                "credits_source_ref": fixture["credits_source_ref"],
                "credits_policy_payload_bytes": len(json.dumps(
                    {"unit": "weekly_periods", "coverage_scope": "all_selected_components",
                     "component_count": fixture["credits_component_count"],
                     "component_manifest_sha256": fixture["credits_manifest_sha256"],
                     "source_ref": fixture["credits_source_ref"]}, separators=(",", ":"),
                    ensure_ascii=False).encode("utf-8")),
                "credits_source_ref_map_path": str(credit_map_path),
                "credits_source_ref_map_sha256": credit_map_sha256,
                "relief_faculty_count": fixture["relief_faculty_count"],
                "relief_manifest_sha256": fixture["relief_manifest_sha256"],
                "relief_source_ref": fixture["relief_source_ref"],
                "relief_source_ref_map_path": str(relief_map_path),
                "relief_source_ref_map_sha256": relief_map_sha256,
                "synthetic_addition_counts": {
                    "library_components": sum(1 for row in fixture["synthetic_component_additions"]
                                               if row.get("synthetic_addition") == "library_missing_year2"),
                    "counselling_components": sum(1 for row in fixture["synthetic_component_additions"]
                                                   if row.get("synthetic_addition") == "counselling_missing_section"),
                    "year4_sl_el_components": sum(1 for row in fixture["synthetic_component_additions"]
                                                  if row.get("synthetic_addition") == "year4_sl_el"),
                },
                "tas_source_candidate_count": len(scenario["tas_candidate_decisions"]["source_candidate_evidence"]),
                "tas_executable_group_count": len(scenario["tas_candidate_decisions"]["required_joint_sessions"]),
                "tas_group_ids": [item["group_id"] for item in scenario["tas_candidate_decisions"]["required_joint_sessions"]],
                "tas_shared_staffing": fixture["shared_staffing_by_group"],
                "historical_pre_p06_quota_trim_observation": scenario["historical_pre_p06_quota_trim_observation"],
                "expected_after_p06_demand_gate": scenario["expected_after_p06_demand_gate"],
                "job_id": job_id,
                "terminal_status": terminal.get("status"),
                "terminal_error_code": terminal.get("error_code"),
                "terminal_error_message": terminal.get("error_message"),
                "terminal_solver_run_id": terminal.get("solver_run_id"),
                "terminal_committed_version_id": terminal.get("committed_version_id"),
                "terminal_validation_status": next((
                    event.get("payload", {}).get("validation_status")
                    for event in reversed(terminal.get("events", []))
                    if event.get("type") == "failed"
                ), None),
                "terminal_solver_started": any(
                    event.get("type") == "solver_started" for event in terminal.get("events", [])
                ),
                "events": terminal.get("events", []),
                "expected_no_persisted_version_or_export": True,
                "worker_policy_lines": policy_lines,
                "worker_diagnostic_tail": worker_diagnostic_tail,
                "candidate_diagnostic_path": str(candidate_diagnostic_path),
                "candidate_diagnostic_summary_expected_path": str(candidate_diagnostic_summary_path),
                "solver_input_snapshot_expected_path": str(solver_input_snapshot_path),
                "source_revision": source_revision,
            }
            if candidate_diagnostic_path.is_file():
                diagnostic_provenance = _write_candidate_diagnostic_summary(
                    candidate_diagnostic_path, candidate_diagnostic_summary_path,
                )
                assert candidate_diagnostic_summary_path.is_file(), candidate_diagnostic_summary_path
                candidate_diagnostic = json.loads(candidate_diagnostic_summary_path.read_text(encoding="utf-8"))
                # Independently verify the postprocessor's source artifact
                # still matches the recorded immutable raw manifest after the
                # separate summary derivative has been created.
                raw_hash_after_summary = hashlib.sha256(candidate_diagnostic_path.read_bytes()).hexdigest().upper()
                summary_raw_provenance = candidate_diagnostic.get("raw_diagnostic_provenance", {})
                assert raw_hash_after_summary == diagnostic_provenance["raw_source_sha256"]
                assert summary_raw_provenance.get("raw_source_path") == str(candidate_diagnostic_path)
                assert summary_raw_provenance.get("raw_source_sha256") == raw_hash_after_summary
                assert summary_raw_provenance.get("raw_source_bytes") == candidate_diagnostic_path.stat().st_size
                solver_reproducibility = candidate_diagnostic.get("solver_reproducibility") or {}
                snapshot_metadata = solver_reproducibility.get("hierarchical_input_snapshot") or {}
                assert snapshot_metadata.get("status") == "written", snapshot_metadata
                assert solver_input_snapshot_path.is_file(), solver_input_snapshot_path
                snapshot_bytes = solver_input_snapshot_path.read_bytes()
                snapshot_file_sha256 = hashlib.sha256(snapshot_bytes).hexdigest().upper()
                snapshot_envelope = json.loads(snapshot_bytes.decode("utf-8"))
                assert snapshot_envelope.get("data_classification") == (
                    "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
                )
                assert snapshot_envelope.get("scenario_id") == scenario["scenario_id"]
                snapshot_payload = snapshot_envelope["payload"]
                snapshot_solver_inputs = snapshot_payload["solver_inputs"]
                assert {
                    "sections", "section_subjects", "rooms", "time_slots", "faculty_subject_map",
                    "combined_groups", "faculty_cadres", "faculty_weekly_caps", "faculty_daily_caps",
                    "max_classes_per_teacher_per_day", "warm_start_hints", "locked_slot_assignments",
                    "other_solver_kwargs",
                } <= set(snapshot_solver_inputs)
                assert len(snapshot_solver_inputs["sections"]) == len(fixture["sections"]) == 44
                # Solver input expands/normalizes source course rows to the
                # 722 component ledger rows. The DB row count (435) is tracked
                # separately below and must not be compared to this boundary.
                assert len(snapshot_solver_inputs["section_subjects"]) == fixture["normalized_component_ledger_rows"]
                assert len(fixture["rooms"]) == fixture["room_count"]
                if fixture["venue_profile_id"] == "operational_shape_39_venues":
                    assert fixture["room_count"] == 39
                assert snapshot_solver_inputs["rooms"]
                assert all(str(room.get("code") or "").startswith("ROOM-PENDING-")
                           for room in snapshot_solver_inputs["rooms"])
                assert snapshot_solver_inputs["time_slots"]
                captured_solver_config = snapshot_payload["execution"].get("solver_config") or {}
                assert captured_solver_config.get("class_coverage_only") is True
                if provisional_class_coverage:
                    assert captured_solver_config.get("inject_institutional_slots") is False
                    assert snapshot_solver_inputs["faculty_subject_map"] == {}
                    assert snapshot_solver_inputs["combined_groups"] == []
                else:
                    assert captured_solver_config.get("inject_institutional_slots") is None
                assert captured_solver_config.get("minors_honors_scope_mode") == (
                    "section_enrollment"
                )
                assert snapshot_payload["execution"].get("stage_order")
                assert {
                    "blocked_room_slots_input", "blocked_faculty_slots_input",
                    "initial_occupied_room_slots", "initial_occupied_faculty_slots",
                } <= set(snapshot_payload["resource_locks_and_occupancy"])
                canonical_payload = json.dumps(
                    snapshot_envelope["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                ).encode("utf-8")
                snapshot_payload_sha256 = hashlib.sha256(canonical_payload).hexdigest().upper()
                assert snapshot_envelope.get("source_revision") == source_revision
                assert snapshot_envelope.get("snapshot_sha256") == snapshot_payload_sha256
                assert snapshot_metadata.get("path") == str(solver_input_snapshot_path)
                assert snapshot_metadata.get("snapshot_sha256") == snapshot_payload_sha256
                assert snapshot_metadata.get("file_sha256") == snapshot_file_sha256
                assert snapshot_envelope["payload"]["execution"].get("stage_order")
                assert snapshot_envelope["payload"]["resource_locks_and_occupancy"].get("initial_occupied_room_slots") is not None
                assert snapshot_envelope["payload"]["resource_locks_and_occupancy"].get("initial_occupied_faculty_slots") is not None
                run_evidence["solver_input_snapshot_path"] = str(solver_input_snapshot_path)
                run_evidence["solver_input_snapshot_sha256"] = snapshot_payload_sha256
                run_evidence["solver_input_snapshot_file_sha256"] = snapshot_file_sha256
                run_evidence["solver_input_snapshot_bytes"] = len(snapshot_bytes)
                run_evidence["solver_input_snapshot_classification"] = snapshot_envelope["data_classification"]
                run_evidence["solver_input_snapshot_scenario_id"] = snapshot_envelope["scenario_id"]
                demand_report = candidate_diagnostic.get("demand_report") or {}
                run_evidence["candidate_diagnostic_sha256"] = raw_hash_after_summary
                run_evidence["candidate_diagnostic_bytes"] = candidate_diagnostic_path.stat().st_size
                run_evidence["candidate_diagnostic_version"] = "raw-v1"
                run_evidence["candidate_diagnostic_summary_path"] = diagnostic_provenance["summary_path"]
                run_evidence["candidate_diagnostic_summary_sha256"] = diagnostic_provenance["summary_sha256"]
                run_evidence["candidate_diagnostic_summary_bytes"] = diagnostic_provenance["summary_bytes"]
                run_evidence["candidate_diagnostic_summary_source_sha256"] = diagnostic_provenance["raw_source_sha256"]
                run_evidence["candidate_diagnostic_status"] = "RAW_AND_SUMMARY_VERIFIED"
                run_evidence["demand_diagnostic_summary"] = {
                    key: demand_report.get(key) for key in (
                        "total_raw_periods", "total_normalized_demand", "total_assigned_periods",
                        "total_unscheduled_periods", "total_excess_periods", "total_unmapped_periods",
                        "total_duplicate_periods", "overall_completion_rate", "is_complete",
                        "identity_alias_matches", "unscheduled_by_year_component", "discrepancies_count",
                    )
                }
                # The canonical demand report must preserve every component-level
                # discrepancy so the artifact can support a replay diagnosis.
                reported_discrepancies = len(demand_report.get("discrepancies") or [])
                total_discrepancies = int(demand_report.get("discrepancies_count") or 0)
                run_evidence["demand_discrepancy_details_count"] = reported_discrepancies
                run_evidence["demand_discrepancies_truncated"] = False
                assert reported_discrepancies == total_discrepancies, {
                    "reported": reported_discrepancies,
                    "count": total_discrepancies,
                }
            else:
                solver_started_for_diagnostic = any(
                    event.get("type") == "solver_started" for event in terminal.get("events", [])
                )
                run_evidence["candidate_diagnostic_status"] = (
                    "MISSING_AFTER_SOLVER_STARTED" if solver_started_for_diagnostic
                    else "NOT_EMITTED_PRE_SOLVER"
                )
                run_evidence["candidate_diagnostic_absence_evidence"] = {
                    "solver_started": solver_started_for_diagnostic,
                    "terminal_status": terminal.get("status"),
                    "terminal_error_code": terminal.get("error_code"),
                    "terminal_error_message": terminal.get("error_message"),
                    "terminal_solver_run_id": terminal.get("solver_run_id"),
                    "events": terminal.get("events", []),
                    "worker_diagnostic_tail": worker_diagnostic_tail,
                    "interpretation": (
                        "No solver candidate diagnostic is expected because the job terminated before solver_started."
                        if not solver_started_for_diagnostic else
                        "A candidate diagnostic is required after solver_started; absence indicates an acceptance failure."
                    ),
                }
            (evidence_dir / f"attempt-{fixture['token']}.json").write_text(
                json.dumps(run_evidence, indent=2, default=str), encoding="utf-8")
            assert terminal["status"] in {"published", "draft", "failed"}, terminal
            demand_diagnostic = scenario["expected_after_p06_demand_gate"]
            if not provisional_class_coverage:
                assert demand_diagnostic["source_section_id"] == 685
                assert demand_diagnostic["canonical_demand"] == demand_diagnostic["approved_synthetic_quota"] == 45
                assert demand_diagnostic["working_solver_demand"] == 45 and demand_diagnostic["periods_trimmed"] == 0
            assert not any("APPROVED_POLICY_EXECUTION_COVERAGE_INCOMPLETE" in line for line in policy_lines), policy_lines
            assert not scenario["expected_unwired_topics"]
            solver_started = any(event.get("type") == "solver_started"
                                 for event in terminal.get("events", []))
            if solver_started:
                assert candidate_diagnostic_path.is_file(), run_evidence["candidate_diagnostic_absence_evidence"]
                assert candidate_diagnostic_summary_path.is_file(), run_evidence["candidate_diagnostic_absence_evidence"]
                assert run_evidence.get("candidate_diagnostic_status") == "RAW_AND_SUMMARY_VERIFIED", run_evidence
                assert run_evidence.get("candidate_diagnostic_summary_source_sha256") == run_evidence.get("candidate_diagnostic_sha256"), run_evidence
            else:
                # A pre-solver terminal rejection is the sole no-file branch;
                # retain its event/error proof in the attempt artifact above.
                assert run_evidence.get("candidate_diagnostic_status") == "NOT_EMITTED_PRE_SOLVER", run_evidence
                assert not candidate_diagnostic_path.exists(), candidate_diagnostic_path
                assert not candidate_diagnostic_summary_path.exists(), candidate_diagnostic_summary_path
            if not solver_started:
                assert terminal["status"] == "failed", terminal
                assert terminal.get("error_code") != "SOLVE_EXECUTION_FAILED", terminal
                assert terminal.get("solver_run_id") is None, terminal
                assert terminal.get("committed_version_id") is None, terminal
            elif terminal.get("status") == "failed":
                failed_event = next((event for event in reversed(terminal.get("events", []))
                                     if event.get("type") == "failed"), {})
                assert terminal.get("error_code") == "CANDIDATE_REJECTED", terminal
                assert failed_event.get("payload", {}).get("validation_status") in {"NOT_EVALUATED", "REJECTED"}, terminal
                assert terminal.get("committed_version_id") is None, terminal
                failed_outcome = terminal.get("outcome") or {}
                assert failed_outcome.get("validation_status") != "VALIDATED", terminal
                assert failed_outcome.get("is_complete") is not True, terminal

            async with admin_engine.connect() as conn:
                seeded = (await conn.execute(text("""SELECT
                    (SELECT count(*) FROM sections WHERE institution_id=:tenant AND is_active) AS sections,
                    (SELECT count(*) FROM section_subjects WHERE institution_id=:tenant) AS demand_rows,
                    (SELECT count(*) FROM combined_cohorts WHERE institution_id=:tenant AND is_active) AS cohort_rows,
                    (SELECT count(*) FROM academic_policy_versions WHERE institution_id=:tenant) AS policy_rows,
                    (SELECT count(*) FROM rooms WHERE institution_id=:tenant AND is_available) AS rooms,
                    (SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant AND academic_year_id=:year) AS versions,
                    (SELECT count(*) FROM timetable_entries WHERE institution_id=:tenant) AS entries,
                    (SELECT count(*) FROM solver_runs WHERE institution_id=:tenant AND solve_job_id=:job) AS solver_runs"""),
                    {"tenant": fixture["institution"], "year": fixture["year"], "job": job_id})).one()
                # Demand rows include source courses and synthetic additions; check
                # the separately counted source and normalization ledgers above.
                demand_row_count = (await conn.execute(text(
                    "SELECT count(*) FROM section_subjects WHERE institution_id=:tenant"),
                    {"tenant": fixture["institution"]})).scalar_one()
                assert seeded.sections == 44
                assert seeded.demand_rows == demand_row_count == fixture["seeded_section_subject_rows"]
                assert seeded.cohort_rows == (0 if provisional_class_coverage else 15)
                assert seeded.policy_rows == (0 if provisional_class_coverage else 13)
                assert seeded.rooms == fixture["room_count"]
                run_evidence["post_solve_state_counts"] = {
                    "sections": int(seeded.sections),
                    "demand_rows": int(seeded.demand_rows),
                    "combined_cohorts": int(seeded.cohort_rows),
                    "approved_policy_versions": int(seeded.policy_rows),
                    "available_rooms": int(seeded.rooms),
                    "timetable_versions_before": len(before_version_ids),
                    "timetable_versions_after": int(seeded.versions),
                    "timetable_entries_after": int(seeded.entries),
                    "solver_run_telemetry_rows": int(seeded.solver_runs),
                    "version_or_entry_commit_detected": (
                        int(seeded.versions) != len(before_version_ids) or int(seeded.entries) != 0
                    ),
                }
                if scenario.get("operational_venue_profile"):
                    assert fixture["venue_inventory_counts"] == {"classroom": 24, "computer_lab": 12, "gpu_lab": 3}
                if terminal.get("status") in {"published", "draft"}:
                    assert solver_started, terminal
                    assert terminal.get("solver_run_id") is not None, terminal
                    assert terminal["status"] == "draft", terminal
                    outcome = terminal.get("outcome") or {}
                    assert outcome.get("validation_status") == (
                        "CLASS_COVERAGE_ONLY" if provisional_class_coverage else "ROOM_PENDING"
                    ), outcome
                    assert outcome.get("publication_status") == "DRAFT", outcome
                    assert outcome.get("room_assignment_status") == (
                        "OUT_OF_SCOPE" if provisional_class_coverage else "PENDING"
                    ), outcome
                    assert outcome.get("class_coverage_status") == (
                        "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND" if provisional_class_coverage else "COMPLETE"
                    ), outcome
                    assert outcome.get("persistence_status") == "COMMITTED", outcome
                    assert outcome.get("is_complete") is True, outcome
                    assert outcome.get("unscheduled_demand") == 0, outcome
                    expected_periods = 1622 if historical_export else 1618 if provisional_class_coverage else 1742
                    assert outcome.get("valid_demand_covered_periods") == expected_periods, outcome
                    assert outcome.get("excess_assignment_periods") == 0, outcome
                    assert outcome.get("unmapped_assignment_periods") == 0, outcome
                    assert outcome.get("duplicate_assignment_periods") == 0, outcome
                    demand_report = outcome.get("demand_report") or {}
                    assert demand_report.get("is_complete") is True, demand_report
                    assert demand_report.get("total_normalized_demand") == expected_periods, demand_report
                    assert demand_report.get("total_valid_covered_periods") == expected_periods, demand_report
                    assert demand_report.get("total_unscheduled_periods") == 0, demand_report
                    assert demand_report.get("total_excess_periods") == 0, demand_report
                    assert demand_report.get("total_unmapped_periods") == 0, demand_report
                    assert demand_report.get("total_duplicate_periods") == 0, demand_report
                    section_details = demand_report.get("section_details") or []
                    assert len(section_details) == 44, demand_report
                    assert {row["section_name"] for row in section_details} == set(fixture["section_names"])
                    assert all(row["is_complete"] and row["missing_periods"] == 0 for row in section_details)
                    assert all(
                        item["valid_covered_periods"] == item["normalized_required_periods"]
                        and item["missing_periods"] == 0
                        and item["excess_periods"] == 0
                        and item["duplicate_periods"] == 0
                        for section in section_details for item in section["items"]
                    )
                    demand_stage_trace = outcome.get("demand_stage_trace") or {}
                    stages = demand_stage_trace.get("stages") or []
                    expected_stage_names = [
                        "database_source_components", "wizard_solver_input",
                        "solver_demand_ledger", "api_acceptance_demand_ledger",
                    ]
                    assert [stage.get("name") for stage in stages] == expected_stage_names, outcome
                    assert [stage.get("periods") for stage in stages] == [
                        expected_periods, expected_periods, expected_periods, expected_periods,
                    ], demand_stage_trace
                    assert demand_stage_trace.get("source_to_wizard_component_deltas") == [], demand_stage_trace
                    assert demand_stage_trace.get("unmatched_source_component_count") == 0, demand_stage_trace
                    assert demand_stage_trace.get("unmatched_wizard_component_count") == 0, demand_stage_trace
                    assert fixture["normalized_candidate_periods"] == expected_periods
                    assert outcome.get("hard_violations") == 0, outcome
                    matrix = outcome.get("constraint_matrix") or {}
                    assert matrix.get("is_valid") is (not provisional_class_coverage), matrix
                    if provisional_class_coverage:
                        assert matrix.get("operational_validation_status") == "NOT_EVALUATED", matrix
                        assert matrix.get("class_coverage_acceptance", {}).get("accepted") is True, matrix
                        assert matrix.get("class_coverage_acceptance", {}).get("publishable") is False, matrix
                    else:
                        assert matrix.get("operational_validation_status") != "NOT_EVALUATED", matrix
                    hard_rules = [rule for rule in (matrix.get("rules") or {}).values()
                                  if rule.get("category") == "HARD"]
                    assert hard_rules, matrix
                    if not provisional_class_coverage:
                        assert all(rule.get("status") in {"PASS", "NOT_APPLICABLE", "DEFERRED"} for rule in hard_rules), hard_rules
                        assert {code for code, rule in (matrix.get("rules") or {}).items()
                                if rule.get("status") == "DEFERRED"} == {
                                    "HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS",
                                }, matrix
                        hc04 = (matrix.get("rules") or {}).get("HC-04", {})
                        assert hc04.get("status") == "PASS", hc04
                        assert hc04.get("evaluated_items_count") == fixture["normalized_candidate_periods"] == 1742, hc04
                        assert hc04.get("violations_count") == 0, hc04
                    else:
                        hc04 = None
                    assert seeded.solver_runs >= 1, seeded
                    assert seeded.versions == len(before_version_ids) + 1
                    assert seeded.entries == outcome.get("persisted_entry_count"), (seeded, outcome)
                    version_id = int(terminal["committed_version_id"])
                    readback = await client.get("/api/v1/timetable", params={"version_id": version_id}, headers=admin_headers)
                    assert readback.status_code == 200, readback.text
                    readback_entries = readback.json().get("entries", [])
                    assert len(readback_entries) == seeded.entries
                    assert {int(row["section_id"]) for row in readback_entries} == set(fixture["sections"])
                    assert all(row.get("room_id") is None for row in readback_entries)
                    if provisional_class_coverage:
                        assert all(not row.get("faculty") and not row.get("faculty_name")
                                   and not row.get("faculty_ids") and not row.get("faculty_assignments")
                                   for row in readback_entries)
                        async with admin_engine.connect() as conn:
                            persisted_slots = (await conn.execute(text("""SELECT te.section_id, ts.day, ts.period
                                FROM timetable_entries te JOIN time_slots ts ON ts.id=te.time_slot_id
                                WHERE te.timetable_version_id=:version"""), {"version": version_id})).all()
                        persisted_slot_keys = [(int(row.section_id), str(row.day).upper(), int(row.period))
                                               for row in persisted_slots]
                        assert len(persisted_slot_keys) == expected_periods
                        assert len(set(persisted_slot_keys)) == len(persisted_slot_keys), (
                            "Persisted class-only draft contains a section/time overlap",
                        )
                    async with admin_engine.connect() as conn:
                        room_pending_version = (await conn.execute(text("""SELECT is_current,
                            constraint_config_snapshot->>'acceptance_profile' AS acceptance_profile,
                            constraint_config_snapshot->'generation_provenance_v1' AS generation_provenance
                            FROM timetable_versions WHERE id=:version"""), {"version": version_id})).one()
                    assert room_pending_version.is_current is False
                    assert room_pending_version.acceptance_profile == (
                        "PROVISIONAL_CLASS_COVERAGE_ONLY" if provisional_class_coverage
                        else "CLASS_COMPLETE_ROOM_PENDING"
                    )
                    generation_provenance = room_pending_version.generation_provenance
                    assert generation_provenance["integrity_status"] == "VERIFIED", generation_provenance
                    assert generation_provenance["status"] == "HASHED_PROVENANCE_AVAILABLE", generation_provenance
                    assert len(generation_provenance["api_provenance_sha256"]) == 64
                    assert not ({"sections", "section_subjects", "rooms", "faculty", "request_body"}
                                & set(generation_provenance))
                    after = await client.get("/api/v1/timetable/versions", params={"nocache": "true"}, headers=admin_headers)
                    assert after.status_code == 200, after.text
                    assert {int(row["id"]) for row in after.json()} == before_version_ids | {version_id}
                    run_evidence["expected_no_persisted_version_or_export"] = False
                    run_evidence["readback_status"] = "VERIFIED"
                    run_evidence["readback_entry_count"] = len(readback_entries)
                    run_evidence["readback_section_count"] = len({int(row["section_id"]) for row in readback_entries})
                    run_evidence["export_status"] = (
                        "NOT_RUN_PROVISIONAL_NONPUBLISHABLE_DRAFT" if provisional_class_coverage
                        else "NOT_RUN_ROOM_PENDING_DRAFT"
                    )
                    run_evidence["roomless_readback_entries"] = sum(1 for row in readback_entries if row.get("room_id") is None)
                    run_evidence["current_version"] = room_pending_version.is_current
                    run_evidence["acceptance_profile"] = room_pending_version.acceptance_profile
                    run_evidence["generation_provenance_status"] = generation_provenance["status"]
                    run_evidence["generation_provenance_integrity"] = generation_provenance["integrity_status"]
                    run_evidence["class_coverage_status"] = outcome.get("class_coverage_status")
                    run_evidence["coverage_sections"] = len(section_details)
                    run_evidence["normalized_required_periods"] = demand_report["total_normalized_demand"]
                    run_evidence["valid_covered_periods"] = demand_report["total_valid_covered_periods"]
                    run_evidence["demand_stage_trace"] = demand_stage_trace
                    run_evidence["constraint_matrix_is_valid"] = not provisional_class_coverage
                    run_evidence["hard_rule_count"] = len(hard_rules)
                    if hc04 is not None:
                        run_evidence["hc04_demand_periods_evaluated"] = hc04["evaluated_items_count"]
                else:
                    # A solver-started event records execution, not persistence.
                    # An incomplete/rejected candidate must not create a version
                    # or timetable entries; failed SolverRun telemetry is allowed.
                    assert terminal["status"] == "failed", terminal
                    assert terminal.get("committed_version_id") is None, terminal
                    assert seeded.entries == 0
                    assert seeded.versions == len(before_version_ids)
                    after = await client.get("/api/v1/timetable/versions", params={"nocache": "true"}, headers=admin_headers)
                    assert after.status_code == 200, after.text
                    assert {int(row["id"]) for row in after.json()} == before_version_ids
                    run_evidence["readback_status"] = "NO_VERSION_CREATED"
                    run_evidence["export_status"] = "NOT_RUN_NO_VERSION"
                    run_evidence["solver_run_telemetry_count"] = seeded.solver_runs
            (evidence_dir / f"attempt-{fixture['token']}.json").write_text(
                json.dumps(run_evidence, indent=2, default=str), encoding="utf-8")
    finally:
        if worker is not None:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)
        if worker_log is not None:
            worker_log.close()
        await admin_engine.dispose()
        await restricted_engine.dispose()





