from types import SimpleNamespace

import pytest

from app.services.write_tools import create_timetable_entry


@pytest.mark.asyncio
async def test_create_timetable_entry_requires_explicit_version_before_database_work():
    with pytest.raises(ValueError, match="positive timetable version_id is required"):
        await create_timetable_entry(
            db=SimpleNamespace(info={"institution_id": 73}),
            session_id=9,
            section="II CSE-A",
            subject="CS101",
            day="MON",
            period=1,
            room="A101",
        )
