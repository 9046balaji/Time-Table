"""Test suite for MasterDataReconciliationService (reconciled from legacy P03 Stream A CSV module)."""

import pytest

from app.services.master_data_reconciliation_service import MasterDataReconciliationService

pytestmark = pytest.mark.no_db


def test_normalize_co_faculty_ids_filters_primary_invalid_and_duplicates():
    assert MasterDataReconciliationService._normalize_co_faculty_ids([10, "11", 10, 5, 0, -1, "bad"], primary_id=5) == [10, 11]
    assert MasterDataReconciliationService._normalize_co_faculty_ids(None, primary_id=1) == []


@pytest.mark.asyncio
async def test_audit_master_data_returns_tenant_scoped_summary(async_db_session):
    from app.models.institution import Institution

    db = async_db_session
    inst = Institution(name="Reconcile Univ", short_name="REC", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    summary = await MasterDataReconciliationService.audit_master_data(db, institution_id=int(inst.id))
    assert summary["institution_id"] == int(inst.id)
    assert summary["active_sections"] == 0
