from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.seed_service import _lock_tenant_timetable_outputs


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_seed_locks_tenant_version_outputs_in_stable_order():
    result = MagicMock()
    result.scalars.return_value.all.return_value = [9, 2, 5]
    db = SimpleNamespace(execute=AsyncMock(return_value=result))
    lock = AsyncMock()

    with patch(
        "app.services.timetable_output_integrity.lock_timetable_output_version",
        lock,
    ):
        await _lock_tenant_timetable_outputs(db, institution_id=17)

    assert [call.kwargs["version_id"] for call in lock.await_args_list] == [2, 5, 9]
    assert all(call.kwargs["institution_id"] == 17 for call in lock.await_args_list)
