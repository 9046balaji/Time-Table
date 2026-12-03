"""Helpers for declaring API routes with distinct OpenAPI operations."""

from collections.abc import Callable, Iterable
from typing import Any

from fastapi import APIRouter


def api_route_by_method(
    router: APIRouter,
    path: str,
    *,
    methods: Iterable[str],
    **route_options: Any,
) -> Callable:
    """Register one APIRoute per method so each OpenAPI operation has a unique ID."""

    def decorate(endpoint: Callable) -> Callable:
        base_name = route_options.get("name") or endpoint.__name__
        for method in methods:
            method_name = method.upper()
            options = dict(route_options)
            options["name"] = f"{base_name}_{method_name.lower()}"
            if options.get("operation_id"):
                options["operation_id"] = f"{options['operation_id']}_{method_name.lower()}"
            router.add_api_route(path, endpoint, methods=[method_name], **options)
        return endpoint

    return decorate
