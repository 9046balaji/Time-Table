from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.timetable import _assert_requested_entry_version


@pytest.mark.no_db
def test_manual_entry_update_rejects_wrong_request_version():
    entry = SimpleNamespace(timetable_version_id=41)

    with pytest.raises(HTTPException) as raised:
        _assert_requested_entry_version(entry, 42)

    assert raised.value.status_code == 409
    assert isinstance(raised.value.detail, dict)
    assert raised.value.detail["code"] == "ENTRY_VERSION_MISMATCH"
    assert raised.value.detail["entry_version_id"] == 41
    assert raised.value.detail["requested_version_id"] == 42


@pytest.mark.no_db
def test_manual_entry_update_accepts_matching_request_version():
    _assert_requested_entry_version(SimpleNamespace(timetable_version_id=41), "41")
