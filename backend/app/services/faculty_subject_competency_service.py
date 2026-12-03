"""Tenant-safe persistence operations for faculty subject competence."""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.core.tenant_context import current_institution_id
from app.models.faculty import Faculty
from app.models.faculty_subject_competency import FacultySubjectCompetency
from app.models.subject import Subject
from app.schemas.faculty_subject_competency import (
    FacultySubjectCompetencyCollection,
    FacultySubjectCompetencyPatch,
    FacultySubjectCompetencyResponse,
)


class FacultySubjectCompetencyService:
    def __init__(self, db: AsyncSession):
        self.db = db

    def _tenant_id(self) -> Optional[int]:
        info = getattr(self.db, "info", {})
        tenant_id = info.get("institution_id") if isinstance(info, dict) else None
        if type(tenant_id) is not int or tenant_id < 1:
            tenant_id = current_institution_id()
        return tenant_id if type(tenant_id) is int and tenant_id > 0 else None

    def _require_tenant(self) -> int:
        tenant_id = self._tenant_id()
        if tenant_id is None:
            raise ConflictException("An authenticated institution context is required.")
        return tenant_id

    async def _require_faculty(self, tenant_id: int, faculty_id: int) -> None:
        found = await self.db.scalar(
            select(Faculty.id).where(
                Faculty.institution_id == tenant_id,
                Faculty.id == faculty_id,
            )
        )
        if found is None:
            raise ResourceNotFoundException("Faculty member", faculty_id)

    async def list_for_faculty(self, faculty_id: int) -> FacultySubjectCompetencyCollection:
        tenant_id = self._require_tenant()
        await self._require_faculty(tenant_id, faculty_id)
        rows = (await self.db.scalars(
            select(FacultySubjectCompetency)
            .where(
                FacultySubjectCompetency.institution_id == tenant_id,
                FacultySubjectCompetency.faculty_id == faculty_id,
            )
            .order_by(FacultySubjectCompetency.subject_id, FacultySubjectCompetency.component)
        )).all()
        return FacultySubjectCompetencyCollection(
            faculty_id=faculty_id,
            items=[FacultySubjectCompetencyResponse.model_validate(row) for row in rows],
        )

    async def upsert_for_faculty(
        self, faculty_id: int, payload: FacultySubjectCompetencyPatch
    ) -> FacultySubjectCompetencyCollection:
        tenant_id = self._require_tenant()
        await self._require_faculty(tenant_id, faculty_id)

        requested_subject_ids = {item.subject_id for item in payload.items}
        subject_ids = set((await self.db.scalars(
            select(Subject.id).where(
                Subject.institution_id == tenant_id,
                Subject.id.in_(requested_subject_ids),
            )
        )).all())
        missing_ids = sorted(requested_subject_ids - subject_ids)
        if missing_ids:
            raise ConflictException(
                "Competencies must reference subjects in the current institution; unknown subject ID(s): "
                + ", ".join(str(subject_id) for subject_id in missing_ids)
            )

        existing_rows = (await self.db.scalars(
            select(FacultySubjectCompetency).where(
                FacultySubjectCompetency.institution_id == tenant_id,
                FacultySubjectCompetency.faculty_id == faculty_id,
                FacultySubjectCompetency.subject_id.in_(requested_subject_ids),
            )
        )).all()
        existing_by_key = {
            (row.subject_id, row.component): row
            for row in existing_rows
        }
        for item in payload.items:
            row = existing_by_key.get((item.subject_id, item.component))
            if row is None:
                self.db.add(FacultySubjectCompetency(
                    institution_id=tenant_id,
                    faculty_id=faculty_id,
                    subject_id=item.subject_id,
                    component=item.component,
                    rating=float(item.rating),
                ))
            else:
                row.rating = float(item.rating)

        try:
            await self.db.commit()
        except Exception as exc:
            await self.db.rollback()
            raise ConflictException("Could not save faculty subject competencies.") from exc
        return await self.list_for_faculty(faculty_id)

    async def delete_for_faculty(
        self, faculty_id: int, subject_id: int, component: str
    ) -> None:
        tenant_id = self._require_tenant()
        await self._require_faculty(tenant_id, faculty_id)
        row = await self.db.scalar(
            select(FacultySubjectCompetency).where(
                FacultySubjectCompetency.institution_id == tenant_id,
                FacultySubjectCompetency.faculty_id == faculty_id,
                FacultySubjectCompetency.subject_id == subject_id,
                FacultySubjectCompetency.component == component,
            )
        )
        if row is None:
            raise ResourceNotFoundException("Faculty subject competency", f"{subject_id}/{component}")
        await self.db.delete(row)
        await self.db.commit()
