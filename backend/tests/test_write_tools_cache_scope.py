from unittest.mock import AsyncMock

import pytest

from app.core.redis_cache import RedisCacheManager
from app.services.write_tools import _invalidate_version_cache_after_commit


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_write_tool_cache_invalidation_uses_explicit_tenant(monkeypatch):
    invalidate = AsyncMock()
    monkeypatch.setattr(RedisCacheManager, "invalidate_version_cache", invalidate)

    warnings = await _invalidate_version_cache_after_commit(
        123, institution_id=42
    )

    assert warnings == []
    invalidate.assert_awaited_once_with(123, institution_id=42)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_write_tool_cache_invalidation_surfaces_failure(monkeypatch):
    invalidate = AsyncMock(side_effect=RuntimeError("redis unavailable"))
    monkeypatch.setattr(RedisCacheManager, "invalidate_version_cache", invalidate)

    warnings = await _invalidate_version_cache_after_commit(
        123, institution_id=42
    )

    assert warnings == ["Mutation committed; cache invalidation failed and needs retry."]
