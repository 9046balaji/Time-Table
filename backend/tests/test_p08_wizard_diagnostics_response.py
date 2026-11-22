"""P08 wizard response contract with synthetic persistence fixtures only."""
from typing import Any
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.schemas.wizard import TimetableGenerationRequest
from backend.app.api.v1.wizard_solve import _bind_solver_diagnostic_provenance
from backend.main import app
from backend.solver.diagnostics import canonical_snapshot_sha256


def _payload():
    faculty = [
        "Dr. S. Srikantha Reddy",
        "Dr. B. Sudha Rani",
        "P. Girija",
        "K. Nikhitha",
        "Mr. Mahendra Varma",
        "Dr. Eva Patel",
    ]
    return {
        "sections": ["II AIML-A"],
        "generation_mode": "fresh",
        "is_incremental": False,
        # Representative request content for provenance serialization. The
        # endpoint coverage test below replaces assignments with a scope whose
        # persisted source demand and synthetic quota are both zero.
        "assignments": [
            {
                "section_name": "II AIML-A",
                "subject_code": f"SYNTH-{index:02d}",
                "subject_name": f"Synthetic Course {index:02d}",
                "subject_type": "L",
                "faculty_name": faculty[(index - 1) % len(faculty)],
                "weekly_hours": 3,
            }
            for index in range(1, 13)
        ],
    }


@pytest.mark.asyncio
async def test_wizard_blocks_year_two_without_canonical_library_demand(
    wizard_persistence_prerequisites,
):
    payload = _payload()
    # This test needs one canonical non-Library period so source demand is
    # established, but deliberately no canonical Library row. The shared
    # fixture no longer grants policy authority, so seed both the minimal
    # canonical source and its exact-scope synthetic P02 bundle here.
    from app.core.database import async_session_factory
    from app.models.faculty import Faculty
    from app.models.section_subject import SectionSubject
    from app.models.section import Section
    from app.models.subject import Subject
    from wizard_persistence_support import seed_approved_policy_bundle

    async with async_session_factory() as db:
        section = (await db.execute(select(Section).where(
            Section.institution_id == 1,
            Section.name == "II AIML-A",
        ))).scalar_one()
        subject = (await db.execute(select(Subject).where(
            Subject.institution_id == 1,
            Subject.code == "DS",
        ))).scalar_one()
        faculty = (await db.execute(select(Faculty).where(
            Faculty.institution_id == 1,
            Faculty.name == "Dr. Faculty A",
        ))).scalar_one()
        db.add(SectionSubject(
            institution_id=1,
            section_id=int(section.id),
            subject_id=int(subject.id),
            lecture_slots_needed=1,
            tutorial_slots_needed=0,
            lab_slots_needed=0,
            lecture_faculty_id=int(faculty.id),
        ))
        payload["assignments"] = [{
            "section_name": "II AIML-A",
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. Faculty A",
            "weekly_hours": 1,
        }]
        await seed_approved_policy_bundle(
            db,
            institution_id=1,
            academic_year_id=int(section.academic_year_id),
            section_ids={int(section.id)},
            year_levels={2},
            quota_by_section={int(section.id): 1},
            policy_overrides={"LIBRARY": {
                "required_periods_by_section": {str(section.id): 0},
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            }},
        )
        await db.commit()
    response = TestClient(app).post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 422, response.text
    data = response.json()
    assert data["detail"]["code"] == "APPROVED_POLICY_EXECUTION_COVERAGE_INCOMPLETE"
    library_blocker = next(
        blocker for blocker in data["detail"]["blockers"] if blocker["topic"] == "LIBRARY"
    )
    assert "year 2 Library count 0 violates the hard invariant requiring 1" in library_blocker["reason"]


def test_unavailable_policy_calendar_and_source_are_explicit():
    payload = _payload()
    request_model = TimetableGenerationRequest(**payload)
    result: dict[str, Any] = {
        "status": "PARTIAL",
        "solver_diagnostics": {
            "application_status": "PARTIAL",
            "reproducibility": {"input_snapshot_sha256": "solver-hash"},
        },
    }
    _bind_solver_diagnostic_provenance(
        result,
        request=request_model,
        institution_id=1,
        tenant_context_id=None,
        approved_policy_snapshot=None,
        policy_compile_error="synthetic missing approval bundle",
        calendar_status="unavailable",
        time_slots=[],
        blocked_calendar_intervals=[],
        solver_source_snapshot={},
    )

    provenance: dict[str, Any] = result["solver_diagnostics"]["api_provenance"]
    assert provenance["policy"] == {
        "status": "unavailable",
        "policy_sha256": None,
        "academic_year_id": None,
        "source": None,
        "institutional_authority_status": "not_established_by_hash_provenance",
    }
    assert provenance["calendar"]["status"] == "unavailable_calendar_snapshot_hash_failed"
    assert provenance["calendar"]["calendar_sha256"] is None
    assert provenance["source"]["solver_input_sha256"] == "solver-hash"
    assert provenance["source"]["derived_solver_input_sha256"] is None
    assert provenance["source"]["derived_solver_input_hash_status"] == "unavailable"
    assert provenance["source"]["snapshot_id"] is None
    assert provenance["tenant"]["status"] == "sqlite_development_fixture_fallback"
    assert result["solver_diagnostics"]["reproducibility"]["api_provenance_sha256"] == provenance["provenance_sha256"]
