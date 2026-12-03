"""Focused checks for bounded CSV upload reads."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import configure

pytestmark = pytest.mark.no_db


class _Upload:
    def __init__(self, content: bytes):
        self.content = content
        self.read_size = None

    async def read(self, size: int = -1) -> bytes:
        self.read_size = size
        return self.content[:size] if size >= 0 else self.content


@pytest.mark.asyncio
async def test_csv_upload_reads_only_limit_plus_one(monkeypatch):
    monkeypatch.setattr(configure, "settings", SimpleNamespace(MAX_UPLOAD_SIZE_BYTES=4))
    upload = _Upload(b"abcd")

    content = await configure._read_limited_csv_upload(upload)

    assert content == b"abcd"
    assert upload.read_size == 5


@pytest.mark.asyncio
async def test_oversized_csv_upload_is_rejected_after_bounded_read(monkeypatch):
    monkeypatch.setattr(configure, "settings", SimpleNamespace(MAX_UPLOAD_SIZE_BYTES=4))
    upload = _Upload(b"abcdefghij")

    with pytest.raises(HTTPException) as exc_info:
        await configure._read_limited_csv_upload(upload)

    assert exc_info.value.status_code == 413
    assert upload.read_size == 5


@pytest.mark.asyncio
async def test_invalid_csv_upload_limit_fails_before_reading_upload(monkeypatch):
    monkeypatch.setattr(configure, "settings", SimpleNamespace(MAX_UPLOAD_SIZE_BYTES=-1))
    upload = _Upload(b"payload")

    with pytest.raises(HTTPException) as exc_info:
        await configure._read_limited_csv_upload(upload)

    assert exc_info.value.status_code == 500
    assert upload.read_size is None
