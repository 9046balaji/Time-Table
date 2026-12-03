import pytest
from fastapi import FastAPI


pytestmark = pytest.mark.no_db


def test_api_v1_openapi_ids_are_unique_and_legacy_methods_remain_available():
    from app.api.v1.router import api_v1_router

    app = FastAPI()
    app.include_router(api_v1_router, prefix="/api/v1")
    schema = app.openapi()

    operation_ids = [
        operation["operationId"]
        for path_item in schema["paths"].values()
        for operation in path_item.values()
        if isinstance(operation, dict) and "operationId" in operation
    ]
    assert len(operation_ids) == len(set(operation_ids))

    method_routes = {
        method
        for route in app.routes
        if getattr(route, "path", None) == "/api/v1/export/excel"
        for method in (getattr(route, "methods", None) or set())
    }
    assert {"GET", "POST", "HEAD"} <= method_routes

    faculty_get_routes = [
        route
        for route in app.routes
        if getattr(route, "path", None) == "/api/v1/faculty"
        and "GET" in (getattr(route, "methods", None) or set())
    ]
    assert len(faculty_get_routes) == 1
    assert any(
        getattr(route, "path", None) == "/api/v1/configure/faculty"
        and "GET" in (getattr(route, "methods", None) or set())
        for route in app.routes
    )
