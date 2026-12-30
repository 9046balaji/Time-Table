"""Regression test for PostgreSQL DataError / integer-overflow 422 handling."""
from fastapi import Request
from sqlalchemy.exc import DataError
import pytest

from main import database_data_error_handler


@pytest.mark.asyncio
async def test_database_data_error_returns_422_instead_of_500():
    scope = {"type": "http", "method": "DELETE", "path": "/api/v1/faculty/9223372036854775808", "headers": []}
    request = Request(scope)
    exc = DataError("DELETE FROM faculty WHERE id = $1", {"id": 9223372036854775808}, OverflowError("int64"))
    response = await database_data_error_handler(request, exc)
    assert response.status_code == 422
    assert b"out of range" in response.body
