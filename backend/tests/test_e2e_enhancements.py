"""End-to-end regression tests for recent timetable pipeline enhancements:
1. GNN warm-start compatibility adjacency & checkpoint gate
2. Bounded Cross-Stage LNS recovery in CPSATSolver.solve_hierarchically
3. FastBulkIngester TimetableEntryFaculty join-table sync
4. AutomatedFacultyAllocator fail-closed behavior on unqualified subjects
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from app.models.timetable import TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.fast_bulk_ingester import FastBulkIngester
from solver.automated_faculty_allocator import AutomatedFacultyAllocator
from solver.csat_solver import CPSATSolver, SolverConfig
from solver import neural_warm_start
from solver.neural_warm_start import HeterogeneousGNNWarmStarter


def test_gnn_warm_start_compatibility_adjacency_and_checkpoint_gate():
    gnn = HeterogeneousGNNWarmStarter()
    assert gnn._inference_enabled is False
    assert gnn.load_checkpoint("nonexistent_checkpoint_12345.pt") is False
    assert gnn._inference_enabled is False

    sections = [{"id": "SEC_1", "name": "II CS-A", "student_count": 60}]
    section_subjects = [
        {
            "section_id": "SEC_1",
            "subject_id": "SUB_THEORY",
            "subject_code": "CS201",
            "subject_type": "L",
            "continuous_slots": 1,
        },
        {
            "section_id": "SEC_1",
            "subject_id": "SUB_LAB",
            "subject_code": "CS201L",
            "subject_type": "P",
            "continuous_slots": 2,
        },
    ]
    rooms = [
        {"id": "RM_CLS", "code": "601", "capacity": 70, "room_type": "classroom"},
        {"id": "RM_LAB", "code": "604", "capacity": 70, "room_type": "lab"},
    ]

    if not neural_warm_start.HAS_TORCH:
        hints = gnn.generate_warm_start_hints(sections, section_subjects, rooms)
        assert isinstance(hints, list)  # The documented deterministic fallback remains available.
        with pytest.raises(RuntimeError, match="requires the optional PyTorch dependency"):
            gnn._build_feature_tensors(sections, section_subjects, rooms)
        return

    _x_s, _x_c, _x_r, _x_f, _adj_sc, adj_cr, _s_map, c_meta, r_meta = gnn._build_feature_tensors(
        sections, section_subjects, rooms
    )
    assert len(c_meta) == 2
    assert len(r_meta) == 2

    # Course 0 is theory (L), Course 1 is lab (P)
    # Room 0 is classroom, Room 1 is lab
    assert adj_cr[0, 0].item() == 1.0
    assert adj_cr[0, 1].item() == 0.0
    assert adj_cr[1, 0].item() == 0.0
    assert adj_cr[1, 1].item() == 1.0


def test_cross_stage_lns_rescues_starved_stage(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(
        ConflictChecker,
        "detect",
        lambda self, entries, context=None: SimpleNamespace(
            faculty_clashes=0,
            physical_room_clashes=0,
            total_hard_violations=0,
        ),
    )

    sections = [
        {"id": 1, "name": "III CS-A", "year_level": 3, "student_count": 30},
        {"id": 2, "name": "II CS-B", "year_level": 2, "student_count": 60},
    ]
    subjects = [
        {
            "id": 11,
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "CS201",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr Shared",
        },
        {
            "id": 12,
            "section_id": 2,
            "subject_id": 102,
            "subject_code": "CS202",
            "subject_name": "Algorithms",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr Shared",
        },
    ]
    rooms = [
        {"id": 201, "code": "R101", "room_type": "classroom", "capacity": 40},
        {"id": 202, "code": "R102", "room_type": "classroom", "capacity": 70},
    ]
    time_slots = [
        {"id": "MON3", "day": "MON", "period": 3, "slot_type": "regular"},
        {"id": "TUE3", "day": "TUE", "period": 3, "slot_type": "regular"},
    ]

    orig_solve = CPSATSolver.solve
    solve_calls = []

    def _wrapped_solve(self, **kwargs):
        sec_names = [s.get("name") for s in kwargs.get("sections", [])]
        solve_calls.append(sec_names)
        # Force Stage 1 alone to make the greedy choice MON3 on first call, starving Stage 2
        if len(solve_calls) == 1 and sec_names == ["III CS-A"]:
            return {
                "status": "OPTIMAL",
                "entries": [
                    {
                        "section_id": 1,
                        "section": "III CS-A",
                        "subject_id": 101,
                        "subject_code": "CS201",
                        "subject_name": "Data Structures",
                        "entry_type": "L",
                        "room_id": 201,
                        "room": "R101",
                        "room_code": "R101",
                        "time_slot_id": "MON3",
                        "day": "MON",
                        "period": 3,
                        "faculty": "Dr Shared",
                        "faculty_name": "Dr Shared",
                        "span_periods": 1,
                    }
                ],
                "runtime_seconds": 0.01,
                "solver_diagnostics": {},
            }
        return orig_solve(self, **kwargs)

    monkeypatch.setattr(CPSATSolver, "solve", _wrapped_solve)

    cfg = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=True,
        timeout_seconds=15.0,
        enable_multi_start=False,
    )
    res = CPSATSolver.solve_hierarchically(
        sections=sections,
        section_subjects=subjects,
        rooms=rooms,
        time_slots=time_slots,
        faculty_subject_map={},
        config=cfg,
        blocked_room_slots={("R102", "TUE_3"), ("R102", "TUE3")},
    )

    entries = res.get("entries", [])
    assert len(entries) == 2
    assert any(len(c) == 2 for c in solve_calls), f"Expected joint LNS call, got {solve_calls}"
    manifest = res.get("manifest", [])
    assert any(row.get("lns_recovery") is True for row in manifest)


def test_fast_bulk_ingester_syncs_entry_faculty():
    import datetime as dt
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    added_objects = []
    snap = build_period_config_snapshot(
        institution_id=3,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[{
            "id": 30, "day": "MON", "period": 3, "slot_name": "P3",
            "start_time": "10:00", "end_time": "10:50",
            "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False,
        }],
        blocked_intervals=[],
    )
    fake_version = SimpleNamespace(
        id=7, institution_id=3, is_current=False,
        period_config_snapshot=snap, session_contract_snapshot=None, academic_year_id=1,
    )
    fake_slot = SimpleNamespace(
        id=30, institution_id=3, academic_year_id=1, shift_code="REGULAR",
        day="MON", period=3, slot_label="P3",
        start_time=dt.time(10, 0), end_time=dt.time(10, 50),
        coordinate_span=1, is_blocked=False,
    )
    fake_section = SimpleNamespace(id=1, institution_id=3, shift_profile_id=None, academic_year_id=1)

    fake_profile = SimpleNamespace(section_id=1, shift_code="REGULAR", academic_year_id=1)

    class _FakeDB:
        info = {"institution_id": 3}
        bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def add_all(self, objs):
            added_objects.extend(objs)

        async def execute(self, stmt, *args, **kwargs):
            stmt_str = str(stmt)
            if "FROM section_profiles" in stmt_str:
                rows = [fake_profile]
                scalar = fake_profile
            elif "FROM sections" in stmt_str:
                rows = [fake_section]
                scalar = fake_section
            elif "FROM time_slots" in stmt_str:
                rows = [fake_slot]
                scalar = fake_slot
            else:
                rows = [fake_version]
                scalar = fake_version
            return SimpleNamespace(
                scalar_one_or_none=lambda: scalar,
                all=lambda: rows,
                scalars=lambda: SimpleNamespace(all=lambda: rows),
            )

        async def flush(self):
            next_id = 100
            for obj in added_objects:
                if isinstance(obj, TimetableEntry) and getattr(obj, "id", None) is None:
                    obj.id = next_id
                    next_id += 1

        async def connection(self):
            raise AssertionError("COPY path must be skipped when faculty_ids are present")

    db = _FakeDB()
    entries = [
        {
            "section": "II CS-A",
            "day": "MON",
            "period": 3,
            "room": "R101",
            "subject": "CS201",
            "entry_type": "L",
            "faculty_ids": [501, 502],
        }
    ]

    inserted = asyncio.run(
        FastBulkIngester.bulk_publish_timetable(
            version_id=7,
            entries=entries,
            section_map={"IICSA": 1},
            room_map={"R101": 20},
            slot_map={("MON", 3): 30},
            subject_map={"CS201": 10},
            db=db,
        )
    )

    assert inserted == 1
    entry_rows = [o for o in added_objects if isinstance(o, TimetableEntry)]
    fac_rows = [o for o in added_objects if isinstance(o, TimetableEntryFaculty)]
    assert len(entry_rows) == 1
    assert len(fac_rows) == 2
    assert {r.faculty_id for r in fac_rows} == {501, 502}
    assert fac_rows[0].role == "LEAD"
    assert fac_rows[1].role == "CO_FACULTY"
    assert all(r.institution_id == 3 for r in fac_rows)


def test_automated_faculty_allocator_fails_closed_when_unqualified():
    allocator = AutomatedFacultyAllocator(timeout_seconds=2)
    res = allocator.allocate(
        sections=[{"id": "S1", "name": "II CS-A", "year": 2, "strength": 60, "branch": "CS"}],
        curriculum_requirements=[
            {
                "section_id": "S1",
                "subject_code": "QUANTUM_999",
                "subject_name": "Quantum Computing",
                "subject_type": "L",
                "weekly_hours": 3,
                "continuous_slots": 1,
            }
        ],
        faculty_pool=[
            {
                "id": "F1",
                "name": "Prof. Ada",
                "designation": "Professor",
                "cadre": "Professor",
                "max_hours": 12,
                "qualified_subjects": ["CS201"],
                "is_leadership": False,
            }
        ],
    )
    assert res["status"] == "INFEASIBLE"


def test_mcts_resolves_multiple_independent_disruptions():
    from solver.prm_mcts_scheduler import MCTSLookaheadScheduler

    s1 = {
        "id": "E1", "section": "II CS-A", "subject": "CS201", "entry_type": "L",
        "day": "MON", "period": 3, "room": "R101", "roomCode": "R101",
        "faculty": "Prof A", "room_capacity": 70, "enrollment": 60,
    }
    s2 = {
        "id": "E2", "section": "II CS-B", "subject": "CS202", "entry_type": "L",
        "day": "MON", "period": 3, "room": "R101", "roomCode": "R101",
        "faculty": "Prof B", "room_capacity": 70, "enrollment": 60,
    }
    s3 = {
        "id": "E3", "section": "III CS-A", "subject": "CS301", "entry_type": "L",
        "day": "TUE", "period": 4, "room": "R102", "roomCode": "R102",
        "faculty": "Prof C", "room_capacity": 70, "enrollment": 60,
    }
    s4 = {
        "id": "E4", "section": "III CS-B", "subject": "CS302", "entry_type": "L",
        "day": "TUE", "period": 4, "room": "R102", "roomCode": "R102",
        "faculty": "Prof D", "room_capacity": 70, "enrollment": 60,
    }
    rooms = [
        {"code": "R101", "capacity": 70},
        {"code": "R102", "capacity": 70},
        {"code": "R103", "capacity": 70},
    ]

    mcts = MCTSLookaheadScheduler()
    res = mcts.search(
        base_schedule=[s1, s2, s3, s4],
        disrupted_slots=[s2, s4],
        available_rooms=rooms,
        iterations=30,
        allow_period_moves=False,
    )
    assert res["resolved"] is True
    assert res["final_violations"] == 0


def test_gnn_checkpoint_save_load_and_room_faculty_heads(tmp_path):
    ckpt = tmp_path / "gnn_test.pt"
    gnn_src = HeterogeneousGNNWarmStarter()
    if not neural_warm_start.HAS_TORCH:
        assert gnn_src.save_checkpoint(str(ckpt)) is False
        assert gnn_src.load_checkpoint(str(ckpt)) is False
        assert gnn_src._inference_enabled is False
        return
    assert gnn_src.save_checkpoint(str(ckpt)) is True

    gnn_dst = HeterogeneousGNNWarmStarter()
    import hashlib, json
    ckpt_sha = hashlib.sha256(ckpt.read_bytes()).hexdigest()
    ckpt.with_name(f"{ckpt.name}.manifest.json").write_text(
        json.dumps({"training_verified": True, "sha256": ckpt_sha}), encoding="utf-8"
    )
    assert gnn_dst.load_checkpoint(str(ckpt), allowed_base_dir=str(tmp_path)) is True
    assert gnn_dst._inference_enabled is True

    hints = gnn_dst.generate_warm_start_hints(
        sections=[{"id": "SEC_1", "name": "II CS-A", "student_count": 60}],
        section_subjects=[
            {"section_id": "SEC_1", "subject_id": "SUB_1", "subject_code": "CS201", "subject_type": "L", "continuous_slots": 1},
            {"section_id": "SEC_1", "subject_id": "SUB_2", "subject_code": "CS201L", "subject_type": "P", "continuous_slots": 2},
        ],
        rooms=[
            {"id": "RM_CLS", "code": "601", "capacity": 70, "room_type": "classroom"},
            {"id": "RM_LAB", "code": "604", "capacity": 70, "room_type": "lab"},
        ],
        confidence_threshold=0.0,
    )
    assert len(hints) == 2
    by_sub = {h["subject_id"]: h["room_id"] for h in hints}
    assert by_sub["SUB_1"] == "RM_CLS"
    assert by_sub["SUB_2"] == "RM_LAB"


def test_rl_alns_state_persistence_roundtrip(tmp_path):
    from solver.adaptive_lns_rl import DestroyOperatorType, RLAdaptiveLNS

    state_file = tmp_path / "rl_alns_state.json"
    rl1 = RLAdaptiveLNS(seed=42)
    rl1.destroy_weights[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY] = 24.5
    rl1.operator_call_counts[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value] = 7
    assert rl1.save_state(str(state_file)) is True

    rl2 = RLAdaptiveLNS(seed=42)
    assert rl2.load_state(str(state_file)) is True
    assert rl2.destroy_weights[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY] == 24.5
    assert rl2.operator_call_counts[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value] == 7


def test_laya_integrator_reports_honest_hint_source():
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator

    slots = [
        {"id": f"{d}{p}", "day": d, "period": p, "slot_type": "regular"}
        for d in ("MON", "TUE", "WED", "THU", "FRI")
        for p in range(1, 9)
    ]
    hints = LayaCPSATIntegrator.generate_warm_start_hints(
        sections=[{"id": "S1", "name": "II CS-A", "student_count": 60}],
        section_subjects=[{"section_id": "S1", "subject_id": "CS201", "subject_code": "CS201", "subject_type": "L"}],
        rooms=[{"id": "R1", "code": "601", "capacity": 70, "room_type": "classroom"}],
        time_slots=slots,
    )
    assert len(hints) > 0
    assert LayaCPSATIntegrator.last_hint_source in ("deterministic_rule_based", "heuristic_rotation")


def test_remote_laya_gpu_gnn_offload_when_local_torch_absent(monkeypatch):
    import httpx
    import solver.neural_warm_start as nws

    monkeypatch.setattr(nws, "HAS_TORCH", False)
    monkeypatch.setenv("LAYA_SERVICE_URL", "http://127.0.0.1:8002")
    monkeypatch.setenv("GNN_REMOTE_WARM_START_ENABLED", "true")
    monkeypatch.setenv("GNN_REMOTE_CHECKPOINT_PATH", "/app/models/verified-timetable-gnn.pt")

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return self._payload

    expected_hints = [{"section_id": "S1", "subject_id": "CS201", "room_id": "R1", "time_slot_id": "MON3"}]
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, json=None, **kwargs: _FakeResp({
            "hints": expected_hints,
            "inference_enabled": True,
            "policy_status": {"status": "enabled_verified_checkpoint", "available": True},
        }),
    )

    gnn = nws.HeterogeneousGNNWarmStarter()
    hints = gnn.generate_warm_start_hints(
        sections=[{"id": "S1", "name": "II CS-A"}],
        section_subjects=[{"section_id": "S1", "subject_id": "CS201"}],
        rooms=[{"id": "R1", "code": "601", "room_type": "classroom"}],
    )
    assert hints == expected_hints
    assert gnn._inference_enabled is True
