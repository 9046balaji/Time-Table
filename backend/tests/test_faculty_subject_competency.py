import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.models.faculty import Faculty
from app.models.faculty_subject_competency import FacultySubjectCompetency
from app.models.institution import Institution
from app.models.subject import Subject
from app.schemas.faculty_subject_competency import (
    FacultySubjectCompetencyPatch,
)
from app.services.faculty_subject_competency_service import FacultySubjectCompetencyService


@pytest.mark.asyncio
async def test_faculty_competency_upsert_readback_preserves_omitted_keys(async_db_session):
    faculty = Faculty(institution_id=1, name="Competency Test Faculty")
    subject = Subject(institution_id=1, code="COMP101", full_name="Competency Subject")
    async_db_session.add_all([faculty, subject])
    await async_db_session.commit()

    service = FacultySubjectCompetencyService(async_db_session)
    first = FacultySubjectCompetencyPatch(items=[
        {"subject_id": subject.id, "component": "L", "rating": 0.7},
        {"subject_id": subject.id, "component": "P", "rating": 1.0},
    ])
    saved = await service.upsert_for_faculty(faculty.id, first)
    assert [(item.component, item.rating) for item in saved.items] == [("L", 0.7), ("P", 1.0)]

    updated = await service.upsert_for_faculty(
        faculty.id,
        FacultySubjectCompetencyPatch(items=[
            {"subject_id": subject.id, "component": "L", "rating": 0.0},
        ]),
    )
    assert [(item.component, item.rating) for item in updated.items] == [("L", 0.0), ("P", 1.0)]
    read_back = await service.list_for_faculty(faculty.id)
    assert read_back == updated


@pytest.mark.asyncio
async def test_competency_tenant_checks_reject_foreign_subject_and_faculty(async_db_session):
    faculty = Faculty(institution_id=1, name="Tenant One Faculty")
    local_subject = Subject(institution_id=1, code="LOCAL101", full_name="Local Subject")
    foreign_institution = Institution(name="Other Institution", short_name="OTHER", domain="other.test")
    async_db_session.add_all([faculty, local_subject, foreign_institution])
    await async_db_session.commit()
    async_db_session.info["institution_id"] = foreign_institution.id
    foreign_subject = Subject(
        institution_id=foreign_institution.id,
        code="FOREIGN101",
        full_name="Foreign Subject",
    )
    async_db_session.add(foreign_subject)
    await async_db_session.commit()
    async_db_session.info["institution_id"] = 1

    service = FacultySubjectCompetencyService(async_db_session)
    await service.upsert_for_faculty(
        faculty.id,
        FacultySubjectCompetencyPatch(items=[
            {"subject_id": local_subject.id, "component": "L", "rating": 1.0},
        ]),
    )
    with pytest.raises(ConflictException, match="current institution"):
        await service.upsert_for_faculty(
            faculty.id,
            FacultySubjectCompetencyPatch(items=[
                {"subject_id": foreign_subject.id, "component": "T", "rating": 0.7},
            ]),
        )
    rows = (await async_db_session.scalars(
        select(FacultySubjectCompetency).where(FacultySubjectCompetency.faculty_id == faculty.id)
    )).all()
    assert [(row.subject_id, row.component, row.rating) for row in rows] == [
        (local_subject.id, "L", 1.0),
    ]

    async_db_session.info["institution_id"] = foreign_institution.id
    with pytest.raises(ResourceNotFoundException):
        await service.list_for_faculty(faculty.id)


def test_competency_schema_rejects_unapproved_ratings_components_and_duplicate_keys():
    for rating in (0.5, -1, 2):
        with pytest.raises(ValidationError):
            FacultySubjectCompetencyPatch(items=[
                {"subject_id": 1, "component": "L", "rating": rating},
            ])
    with pytest.raises(ValidationError):
        FacultySubjectCompetencyPatch(items=[
            {"subject_id": 1, "component": "X", "rating": 1.0},
        ])
    with pytest.raises(ValidationError, match="only once"):
        FacultySubjectCompetencyPatch(items=[
            {"subject_id": 1, "component": "L", "rating": 1.0},
            {"subject_id": 1, "component": "L", "rating": 0.7},
        ])
