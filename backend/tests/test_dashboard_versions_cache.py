import pytest

from app.core.redis_cache import RedisCacheManager


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_version_cache_invalidation_evicts_only_the_tenant_version_list(monkeypatch):
    RedisCacheManager.reset_in_memory()
    monkeypatch.setattr(RedisCacheManager, "get_client", classmethod(lambda cls: None))

    await RedisCacheManager.set_json(
        "cache:timetable:versions:list:1", [{"id": 11}], institution_id=1
    )
    await RedisCacheManager.set_json(
        "cache:timetable:versions:list:2", [{"id": 22}], institution_id=2
    )

    await RedisCacheManager.invalidate_version_cache(11, institution_id=1)

    assert await RedisCacheManager.get_json(
        "cache:timetable:versions:list:1", institution_id=1
    ) is None
    assert await RedisCacheManager.get_json(
        "cache:timetable:versions:list:2", institution_id=2
    ) == [{"id": 22}]
