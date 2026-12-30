"""End-to-end verification of the structured timetable generation trace framework."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from app.observability import (
    TraceMode,
    analyze_trace_root_causes,
    attach_distributed_trace_context,
    build_capability_execution_register,
    canonical_digest,
    export_distributed_trace_context,
    finalize_trace_bundle,
    reset_trace_session,
    resolve_requested_trace_mode,
    sanitize_trace_data,
    set_trace_session,
    start_trace_session,
)
from app.observability.wizard_trace_hooks import (
    record_validation_agents_and_persistence,
    verify_database_readback_parity,
)
from backend.solver.beam_search import HierarchicalBeamSearch
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.graph_feasibility import TimetableConflictGraph

pytestmark = pytest.mark.no_db


def _build_48_slots() -> List[Dict[str, Any]]:
    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    slots: List[Dict[str, Any]] = []
    idx = 1
    for d in days:
        for p in range(1, 9):
            slots.append({"id": idx, "day": d, "period": p, "slot_type": "regular", "is_blocked": False})
            idx += 1
    return slots


def _build_rooms() -> List[Dict[str, Any]]:
    return [
        {"id": 1, "code": "NB501", "room_type": "classroom", "capacity": 70},
        {"id": 2, "code": "NB502", "room_type": "classroom", "capacity": 70},
        {"id": 3, "code": "LAB 1", "room_type": "computer_lab", "capacity": 66},
    ]


def test_trace_sanitization_and_distributed_context():
    raw = {
        "database_url": "postgresql+asyncpg://admin:SuperSecret99@db.local:5432/timetable_db",
        "token": "Bearer eyJhbGciOi...",
        "nested": {"password": "xyz", "institution_id": 1},
    }
    cleaned = sanitize_trace_data(raw)
    assert "SuperSecret99" not in json.dumps(cleaned)
    assert "eyJhbGciOi" not in json.dumps(cleaned)
    assert cleaned["nested"]["password"] == "<redacted>"
    assert cleaned["nested"]["institution_id"] == 1


@pytest.mark.asyncio
async def test_database_readback_queries_are_explicitly_tenant_scoped(tmp_path):
    class Result:
        def __init__(self, statement):
            self.statement = statement

        def scalar_one_or_none(self):
            return None

        def scalars(self):
            return self

        def all(self):
            return []

    class FakeSession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            return Result(statement)

    session = FakeSession()
    trace = start_trace_session(mode=TraceMode.STANDARD, institution_id=71, output_dir=tmp_path / "readback")
    token = set_trace_session(trace)
    try:
        await verify_database_readback_parity(
            db_session=session,
            institution_id=71,
            db_version_id=19,
            all_candidate_slots=[],
            locked_sections=[],
            room_pending_mode=False,
        )
    except Exception:
        pass
    finally:
        reset_trace_session(token)

    sql = [str(statement.compile(compile_kwargs={"literal_binds": True})) for statement in session.statements]
    assert any("timetable_versions.institution_id = 71" in statement for statement in sql)
    assert (
        any("timetable_entries.institution_id = 71" in statement for statement in sql)
        or len(sql) == 1  # fail-closed before reading entries when version is absent for tenant
    )
    assert canonical_digest({"a": 1, "b": 2}) == canonical_digest({"b": 2, "a": 1})
    assert resolve_requested_trace_mode("deep") == TraceMode.DEEP
    assert resolve_requested_trace_mode("standard") == TraceMode.STANDARD
    assert resolve_requested_trace_mode("off") == TraceMode.OFF


def test_trace_bundle_end_to_end_solver_graph_and_validator(tmp_path: Path):
    slots = _build_48_slots()
    rooms = _build_rooms()
    sections = [{"id": 101, "name": "III TEST-A", "year_level": 3, "student_count": 60}]
    section_subjects = [
        {
            "section_id": 101,
            "subject_id": 501,
            "subject_code": "22CS301",
            "subject_name": "Operating Systems",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Prof. Ananya",
        },
        {
            "section_id": 101,
            "subject_id": 502,
            "subject_code": "22CS302",
            "subject_name": "OS Lab",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": "Prof. Bhaskar",
        },
    ]

    sess = start_trace_session(
        mode="deep",
        institution_id=1,
        academic_year_id=2025,
        durable_job_id="job-unit-001",
        output_dir=tmp_path / "trace_bundle_deep",
    )
    tok = set_trace_session(sess)
    try:
        # Simulate worker context propagation round-trip
        ctx = export_distributed_trace_context()
        assert ctx is not None and ctx["trace_id"] == sess.trace_id
        reattached = attach_distributed_trace_context(ctx)
        assert reattached is sess

        # 1. Graph feasibility
        graph = TimetableConflictGraph(sections=sections, section_subjects=section_subjects)
        audit = graph.audit_feasibility()
        assert audit["is_feasible"] is True

        # 2. Laya fallback signal test
        from app.services.laya_service import LayaDecisionEngine
        eng = LayaDecisionEngine()
        orig_router = eng._router
        try:
            eng._router = None
            eng.predict("test schedule repair context", {"root_cause_conflict": {"type": "choice"}})
        finally:
            eng._router = orig_router

        # 3. CP-SAT solve
        cfg = SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, num_search_workers=2)
        solver = CPSATSolver(cfg)
        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=slots,
            faculty_subject_map={"Prof. Ananya": ["22CS301"], "Prof. Bhaskar": ["22CS302"]},
        )
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        sess.raw_candidate = list(res["entries"])

        # 4. ConflictChecker validation
        checker = ConflictChecker()
        rep = checker.detect(res["entries"])
        assert rep.total_hard_violations == 0

        # 5. Bundle finalization
        out_dir = finalize_trace_bundle(sess)
    finally:
        reset_trace_session(tok)

    assert out_dir is not None and out_dir.exists()
    assert sess.observability_failures == []

    # Required files exist + hashes match
    hashes_path = out_dir / "artifact_hashes.json"
    assert hashes_path.exists()
    hashes = json.loads(hashes_path.read_text(encoding="utf-8"))
    for rel_path, expected_sha in hashes.items():
        fpath = out_dir / rel_path
        assert fpath.exists(), f"Missing hashed artifact: {rel_path}"
        assert hashlib.sha256(fpath.read_bytes()).hexdigest() == expected_sha

    # Verify capability register truthfulness
    cap_csv = out_dir / "00_manifest" / "capability_execution_register.csv"
    with cap_csv.open("r", encoding="utf-8") as fh:
        rows = {r["capability_id"]: r for r in csv.DictReader(fh)}
    assert rows["CAP-OPT-01"]["INVOKED"] == "True"
    assert rows["CAP-OPT-01"]["APPLIED_TO_MODEL"] == "True"
    assert rows["CAP-GRF-01"]["INVOKED"] == "True"
    assert rows["CAP-SYS-03"]["INVOKED"] == "True"
    assert rows["CAP-AIML-01"]["FALLBACK_USED"] == "True"
    # Uninvoked capability in this run must NOT claim INVOKED
    assert rows["CAP-AGT-03"]["INVOKED"] == "False"

    # Unexecuted DB parity phase must clearly report NOT_EXECUTED
    parity = json.loads((out_dir / "09_persistence" / "database_readback_parity.json").read_text(encoding="utf-8"))
    assert parity["status"] == "NOT_EXECUTED"


def test_root_cause_engine_classifies_and_deduplicates_failures(tmp_path: Path):
    sess = start_trace_session(mode="standard", institution_id=1, output_dir=tmp_path / "rc_trace")
    tok = set_trace_session(sess)
    try:
        sess.policy_snapshot = {"status": "INCOMPLETE", "missing_topics": ["BELL_TIMES", "FACULTY_CAPS"]}
        sess.database_readback_parity = {
            "executed": True, "parity_ok": False, "parity_passed": False,
            "missing_in_db_count": 2, "extra_in_db_count": 0, "field_mismatches_count": 1,
        }
        sess.ai_inference_trace.append({
            "operation": "warm_start_hints",
            "model": "HeterogeneousGNNWarmStarter",
            "fallback_used": True,
            "reason": "disabled_untrained",
        })
        sess.mark_capability("CAP-AIML-02", invoked=True, fallback_used=True, reason="disabled_untrained")
        record_validation_agents_and_persistence(
            result={"status": "PARTIAL", "conflict_checker_hard_violations": 1, "unscheduled_demand": 4},
            candidate_matrix={"is_valid": False, "hard_rules": []},
            all_agent_votes=[],
            all_candidate_slots=[],
            is_validated=False,
            unanimous=False,
            persistence_status="ROLLED_BACK",
            persistence_error="Conflict detected",
            db_version_id=None,
            persisted_entry_count=0,
            is_current_val=False,
            provisional_class_coverage_mode=False,
            room_pending_mode=False,
        )
        analysis = analyze_trace_root_causes(sess)
        issues = analysis["root_cause_issue_register"]
        categories = [i["category"] for i in issues]
        assert "POLICY_APPROVAL_BLOCKER" in categories
        assert "PERSISTENCE_DEFECT" in categories
        assert "SOLVER_MODEL_DEFECT" in categories
        assert "MODEL_INFERENCE_DEFECT" in categories
        # Verify deduplication (issue_ids unique)
        issue_ids = [i["issue_id"] for i in issues]
        assert len(issue_ids) == len(set(issue_ids))
        cap_reg = {r["capability_id"]: r for r in build_capability_execution_register(sess)}
        assert cap_reg["CAP-AIML-02"]["primary_state"] == "FALLBACK_USED"
    finally:
        reset_trace_session(tok)


def test_beam_search_trace_hook(tmp_path: Path):
    slots = _build_48_slots()
    rooms = _build_rooms()
    sections = [{"id": 101, "name": "III BEAM-A", "year_level": 3, "student_count": 60}]
    section_subjects = [
        {
            "section_id": 101,
            "subject_id": 601,
            "subject_code": "22CS401",
            "subject_name": "Compilers",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Prof. Charan",
        }
    ]
    sess = start_trace_session(mode="standard", institution_id=1, output_dir=tmp_path / "beam_trace")
    tok = set_trace_session(sess)
    try:
        beam = HierarchicalBeamSearch(beam_width=1, branch_seeds=1)
        cfg = SolverConfig(algorithm="CP-SAT", timeout_seconds=5, use_hierarchical=False, num_search_workers=2)
        res = beam.solve(
            solver_cls=CPSATSolver,
            base_config=cfg,
            stages=[sections],
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=slots,
            timeout_seconds=10.0,
        )
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        out_dir = finalize_trace_bundle(sess)
    finally:
        reset_trace_session(tok)
    assert out_dir is not None
    cap_reg = {r["capability_id"]: r for r in build_capability_execution_register(sess)}
    assert cap_reg["CAP-GRF-06"]["INVOKED"] is True
    assert cap_reg["CAP-GRF-06"]["AFFECTED_FINAL_CANDIDATE"] is True
