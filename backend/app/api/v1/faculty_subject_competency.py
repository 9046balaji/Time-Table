"""Administrative API for per-faculty subject component competence ratings."""

from typing import Literal

from fastapi import APIRouter, Depends, status

from app.api.v1.configure import get_configure_service
from app.schemas.faculty_subject_competency import (
    FacultySubjectCompetencyCollection,
    FacultySubjectCompetencyPatch,
)
from app.services.faculty_subject_competency_service import FacultySubjectCompetencyService
from app.services.configure_service import ConfigureService


router = APIRouter()


@router.get(
    "/faculty/{faculty_id}/competencies",
    response_model=FacultySubjectCompetencyCollection,
    summary="List faculty subject component competence ratings",
)
async def list_faculty_subject_competencies(
    faculty_id: int,
    configure_service: ConfigureService = Depends(get_configure_service),
):
    return await FacultySubjectCompetencyService(configure_service.db).list_for_faculty(faculty_id)


@router.patch(
    "/faculty/{faculty_id}/competencies",
    response_model=FacultySubjectCompetencyCollection,
    summary="Upsert faculty subject component competence ratings",
    description=(
        "Upserts the listed subject/component keys. Omitted keys retain their current values. "
        "Ratings are restricted to 0.0, 0.7, and 1.0."
    ),
)
async def upsert_faculty_subject_competencies(
    faculty_id: int,
    payload: FacultySubjectCompetencyPatch,
    configure_service: ConfigureService = Depends(get_configure_service),
):
    return await FacultySubjectCompetencyService(configure_service.db).upsert_for_faculty(faculty_id, payload)


@router.delete(
    "/faculty/{faculty_id}/competencies/{subject_id}/{component}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove one faculty subject component competence rating",
)
async def delete_faculty_subject_competency(
    faculty_id: int,
    subject_id: int,
    component: Literal["L", "T", "P"],
    configure_service: ConfigureService = Depends(get_configure_service),
):
    await FacultySubjectCompetencyService(configure_service.db).delete_for_faculty(
        faculty_id, subject_id, component
    )
    return None
