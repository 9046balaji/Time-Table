from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.analytics import (
    _analytics_tenant_scope,
    _validate_version_scope,
    get_analytics_overview,
)
from app.services.analytics_service import AnalyticsService


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_analytics_cache_scope_and_implicit_version_require_valid_tenant():
    db = SimpleNamespace(info={"institution_id": True})

    with pytest.raises(HTTPException) as cache_error:
        _analytics_tenant_scope(db)
    assert cache_error.value.status_code == 403

    with pytest.raises(HTTPException) as version_error:
        await _validate_version_scope(db, None)
    assert version_error.value.status_code == 403

    with pytest.raises(HTTPException) as route_error:
        await get_analytics_overview(version_id=None, nocache=False, db=db)
    assert route_error.value.status_code == 403


@pytest.mark.no_db
def test_analytics_service_rejects_malformed_explicit_tenant_scope():
    db = SimpleNamespace(info={"institution_id": True})

    with pytest.raises(ValueError, match="valid institution scope"):
        AnalyticsService._tenant_id(db)
