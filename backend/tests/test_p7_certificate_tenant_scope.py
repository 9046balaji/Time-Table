"""P7 certificate tenant-scope read/deny tests."""

from fastapi import HTTPException
import pytest

from app.api.v1.institutions import ensure_institution_access
from app.models.academic_year import AcademicYear
from app.models.institution import Institution
from app.models.timetable import TimetableVersion
from app.services.institution_service import InstitutionService


@pytest.mark.asyncio
async def test_certificate_cross_tenant_read_denied_and_missing_version_404(async_db_session):
    inst_b = Institution(id=202, name="Cert College B", short_name="CB")
    async_db_session.add(inst_b)
    await async_db_session.flush()

    year_a = AcademicYear(institution_id=1, year=2037, semester=1, label="Cert A AY")
    async_db_session.add(year_a)
    await async_db_session.flush()

    ver_a = TimetableVersion(
        institution_id=1,
        academic_year_id=year_a.id,
        version_label="CERT-A-V1",
        source="SOLVER",
        is_current=False,
    )
    async_db_session.add(ver_a)
    await async_db_session.flush()

    # 1. Institution B user is denied access to Institution A's certificate route guard
    user_b = {"sub": "admin_b", "role": "ADMIN", "institution_id": 202}
    with pytest.raises(HTTPException) as exc_auth:
        ensure_institution_access(user_b, 1)
    assert exc_auth.value.status_code == 403

    # 2. Querying Institution A's version_id under Institution B scope fails closed with 404
    with pytest.raises(HTTPException) as exc_scope:
        await InstitutionService.generate_schedule_certificate(async_db_session, 202, ver_a.id)
    assert exc_scope.value.status_code == 404
