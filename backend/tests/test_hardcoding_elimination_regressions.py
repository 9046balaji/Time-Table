"""Focused regression tests ensuring removed institution-specific rules do not return."""
from __future__ import annotations

from pathlib import Path

from app.schemas.faculty import FacultyBase
from app.services.academic_policy_solver_bridge import _component_identity

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_component_identity_uses_activity_type_for_unfamiliar_idp_codes() -> None:
    # Works identically for arbitrary unfamiliar subject codes (no 22AM302/22AM306 gate)
    assert _component_identity(
        10, {"subject_code": "ZZ901", "subject_type": "IDP", "activity_type": "P"}
    ) == (10, "ZZ901", "P")
    assert _component_identity(
        11, {"subject_code": "BIO-404", "subject_type": "IDP", "activity_type": "L"}
    ) == (11, "BIO-404", "L")
    assert _component_identity(
        12, {"subject_code": "ARC-101", "subject_type": "IDP"}
    ) == (12, "ARC-101", "IDP")


def test_no_hardcoded_idp_or_gpu_subject_codes_in_production_services() -> None:
    bridge_txt = (REPO_ROOT / "backend/app/services/academic_policy_solver_bridge.py").read_text(encoding="utf-8")
    assert "22AM302" not in bridge_txt
    assert "22AM306" not in bridge_txt

    wizard_txt = (REPO_ROOT / "backend/app/services/wizard_defaults_service.py").read_text(encoding="utf-8")
    assert '("DL", "CV", "GENAI", "GEN AI")' not in wizard_txt
    assert "max(2, theory_hours)" not in wizard_txt

    solve_txt = (REPO_ROOT / "backend/app/services/solve_service.py").read_text(encoding="utf-8")
    assert r'\b(?:IDP|INTERDISCIPLINARY|INTER-DEPARTMENTAL)\b' not in solve_txt
    assert '"slots_needed": 2' not in solve_txt


def test_faculty_schema_and_env_example_have_no_institution_branding() -> None:
    example = FacultyBase.model_fields["name"].json_schema_extra["example"]
    assert "srikantha" not in str(example).lower()
    assert "reddy" not in str(example).lower()

    env_txt = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "vfstr" not in env_txt.lower()
    assert "vignan" not in env_txt.lower()

    for schema_rel in ("backend/app/schemas/wizard.py", "backend/app/schemas/section.py"):
        stxt = (REPO_ROOT / schema_rel).read_text(encoding="utf-8")
        assert "II AIML-A" not in stxt
        assert "Srikantha" not in stxt

    cc_txt = (REPO_ROOT / "backend/solver/conflict_checker.py").read_text(encoding="utf-8")
    assert '("22AM302", "22AM306")' not in cc_txt

    cs_txt = (REPO_ROOT / "backend/solver/csat_solver.py").read_text(encoding="utf-8")
    assert 'sc.startswith("22AM302")' not in cs_txt
    assert 'sc.startswith("22AM306")' not in cs_txt

    ct_txt = (REPO_ROOT / "backend/solver/course_typologies.py").read_text(encoding="utf-8")
    assert 'clean_sc.startswith(("22CS201", "22CS203"))' not in ct_txt
    assert 'clean_sc.startswith("22MT")' not in ct_txt

    otel_txt = (REPO_ROOT / "backend/app/observability/otel.py").read_text(encoding="utf-8")
    assert "vfstr-timetable-backend" not in otel_txt


def test_solver_and_ci_hardening_guards() -> None:
    from solver.hybrid_cpsat_solver import HybridCPSATSolver
    from solver.csat_solver import CPSATSolver

    assert HybridCPSATSolver.IDENTICAL_ROOM_CLUSTERS == []
    # IDP detection honors canonical subject_type for arbitrary unfamiliar codes
    assert CPSATSolver.is_idp_subject("ZZ-909", sub_type="IDP") is True
    assert CPSATSolver.is_idp_subject("22AM302", sub_type="L") is False
    assert CPSATSolver.is_idp_subject("22AM306", sub_type="L") is False

    cs_txt = (REPO_ROOT / "backend/solver/csat_solver.py").read_text(encoding="utf-8")
    assert '("CC", "QALR", "GEN AI", "GENAI", "GEN_AI")' not in cs_txt

    laya_txt = (REPO_ROOT / "backend/app/services/laya_cpsat_integrator.py").read_text(encoding="utf-8")
    assert '("DL", "CV", "GENAI", "MLOP", "GPU")' not in laya_txt

    rooms_txt = (REPO_ROOT / "backend/app/api/v1/rooms.py").read_text(encoding="utf-8")
    assert "actor_user_id=" in rooms_txt

    # All standard GitHub Actions are SHA-pinned across every active workflow
    import re
    for wf in (REPO_ROOT / ".github/workflows").glob("*.yml"):
        txt = wf.read_text(encoding="utf-8")
        for action in ("actions/checkout", "actions/setup-python", "actions/setup-node", "actions/upload-artifact"):
            assert not re.search(rf"uses:\s*{re.escape(action)}@v\d", txt), f"Unpinned {action} in {wf.name}"
