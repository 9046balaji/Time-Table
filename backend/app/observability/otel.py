"""Opt-in OpenTelemetry tracing setup (strictly disabled unless OTEL_ENABLED=true).

When OTEL_ENABLED is unset or false, initialization is a zero-overhead no-op and
requires no extra packages beyond the default runtime image.

When enabled, all exported spans, attributes, URLs, query strings, events, and
recorded exceptions are sanitized through ``sanitize_span_data`` /
``_SanitizingSpanExporter`` before reaching the OTLP collector so credentials,
signed URLs, and sensitive query parameters are never exported.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Optional, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.logging_config import _SensitiveDataRedactionFilter

logger = logging.getLogger(__name__)

_TRUTH_VALUES = {"1", "true", "yes", "on"}
_REDACTED = "[REDACTED]"

# Query parameter names whose values must always be redacted in telemetry.
_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "sig",
        "signature",
        "hmac",
        "hmac_key",
        "key",
        "secret",
        "secret_key",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "id_token",
        "password",
        "passwd",
        "auth",
        "authorization",
        "code",
        "state",
        "credential",
        "credentials",
        "session",
        "session_id",
        "cookie",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "x-goog-signature",
        "x-goog-credential",
        "x-api-key",
    }
)

# Span attribute keys whose values are treated as sensitive headers/credentials.
_SENSITIVE_ATTR_KEYS = re.compile(
    r"(?i)(?:authorization|cookie|set-cookie|password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|hmac|signature|x-api-key|x-auth-token|db\.password)"
)

# Span attribute keys containing URLs or raw query strings.
_URL_ATTR_KEYS = frozenset(
    {
        "url.full",
        "http.url",
        "http.target",
        "url.query",
        "http.request.query",
    }
)


def is_otel_enabled() -> bool:
    """Return True only when OTEL_ENABLED is explicitly enabled."""
    return os.getenv("OTEL_ENABLED", "false").strip().lower() in _TRUTH_VALUES


def sanitize_url_or_query(value: str) -> str:
    """Redact sensitive query parameters (and embedded URL credentials) from a URL or query string."""
    if not value:
        return value

    # Handle bare query string (no scheme/path separator before '=')
    if "://" not in value and not value.startswith("/") and "=" in value and "?" not in value:
        pairs = parse_qsl(value, keep_blank_values=True)
        redacted_pairs = [
            (k, _REDACTED if k.lower() in _SENSITIVE_QUERY_KEYS else _SensitiveDataRedactionFilter.redact(v))
            for k, v in pairs
        ]
        return urlencode(redacted_pairs)

    try:
        parts = urlsplit(value)
    except ValueError:
        return _SensitiveDataRedactionFilter.redact(value)

    netloc = parts.netloc
    if "@" in netloc:
        # Strip user:pass@ credentials from URL authority
        _, host_part = netloc.rsplit("@", 1)
        netloc = f"{_REDACTED}@{host_part}"

    query = parts.query
    if query:
        pairs = parse_qsl(query, keep_blank_values=True)
        redacted_pairs = [
            (k, _REDACTED if k.lower() in _SENSITIVE_QUERY_KEYS else _SensitiveDataRedactionFilter.redact(v))
            for k, v in pairs
        ]
        query = urlencode(redacted_pairs)

    fragment = _SensitiveDataRedactionFilter.redact(parts.fragment) if parts.fragment else ""
    rebuilt = urlunsplit((parts.scheme, netloc, parts.path, query, fragment))
    return _SensitiveDataRedactionFilter.redact(rebuilt)


def sanitize_telemetry_value(key: str, value: Any) -> Any:
    """Sanitize a single telemetry attribute value based on its key and content."""
    if _SENSITIVE_ATTR_KEYS.search(key):
        return _REDACTED

    if isinstance(value, str):
        if key.lower() in _URL_ATTR_KEYS or ("://" in value and "?" in value):
            return sanitize_url_or_query(value)
        if key.lower() in ("exception.message", "exception.stacktrace"):
            return _SensitiveDataRedactionFilter.redact(value)
        return _SensitiveDataRedactionFilter.redact(value)

    if isinstance(value, (list, tuple)):
        return type(value)(sanitize_telemetry_value(key, item) for item in value)

    return value


def sanitize_attributes(attributes: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Return a sanitized copy of a span or event attribute mapping."""
    if not attributes:
        return {}
    return {str(k): sanitize_telemetry_value(str(k), v) for k, v in attributes.items()}


def _redact_span_attributes_on_hook(span: Any) -> None:
    """Best-effort sanitization hook invoked by FastAPI/HTTPX instrumentors."""
    if span is None or not hasattr(span, "is_recording") or not span.is_recording():
        return
    attrs = getattr(span, "attributes", None) or {}
    for key, val in list(attrs.items()):
        clean = sanitize_telemetry_value(str(key), val)
        if clean != val:
            span.set_attribute(key, clean)


def _fastapi_server_request_hook(span: Any, scope: dict[str, Any]) -> None:
    """Sanitize incoming FastAPI request span attributes before export."""
    _redact_span_attributes_on_hook(span)
    if span is None or not hasattr(span, "is_recording") or not span.is_recording():
        return
    raw_qs = scope.get("query_string")
    if isinstance(raw_qs, (bytes, bytearray)) and raw_qs:
        clean_qs = sanitize_url_or_query(raw_qs.decode("latin-1", errors="replace"))
        span.set_attribute("url.query", clean_qs)


def _httpx_request_hook(span: Any, request: Any) -> None:
    """Sanitize outgoing HTTPX client request span attributes before export."""
    _redact_span_attributes_on_hook(span)
    if span is None or not hasattr(span, "is_recording") or not span.is_recording():
        return
    url = getattr(request, "url", None)
    if url is not None:
        clean_url = sanitize_url_or_query(str(url))
        span.set_attribute("url.full", clean_url)
        span.set_attribute("http.url", clean_url)


def _build_sanitizing_exporter(inner_exporter: Any) -> Any:
    """Wrap an OpenTelemetry SpanExporter so every exported span is sanitized."""
    from opentelemetry.sdk.trace import Event, ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExporter
    from opentelemetry.trace.status import Status

    class _SanitizingSpanExporter(SpanExporter):
        def __init__(self, wrapped: Any) -> None:
            self._wrapped = wrapped

        def export(self, spans: Sequence[Any]) -> Any:
            sanitized_spans = []
            for span in spans:
                clean_attrs = sanitize_attributes(dict(span.attributes or {}))
                clean_events = [
                    Event(
                        name=ev.name,
                        attributes=sanitize_attributes(dict(ev.attributes or {})),
                        timestamp=ev.timestamp,
                    )
                    for ev in (span.events or ())
                ]
                status = span.status
                clean_status = status
                if status is not None and status.description:
                    clean_desc = _SensitiveDataRedactionFilter.redact(status.description)
                    if clean_desc != status.description:
                        clean_status = Status(status_code=status.status_code, description=clean_desc)

                sanitized_spans.append(
                    ReadableSpan(
                        name=span.name,
                        context=span.context,
                        parent=span.parent,
                        resource=span.resource,
                        attributes=clean_attrs,
                        events=clean_events,
                        links=span.links,
                        kind=span.kind,
                        instrumentation_scope=span.instrumentation_scope,
                        status=clean_status,
                        start_time=span.start_time,
                        end_time=span.end_time,
                    )
                )
            return self._wrapped.export(sanitized_spans)

        def shutdown(self) -> None:
            if hasattr(self._wrapped, "shutdown"):
                self._wrapped.shutdown()

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            if hasattr(self._wrapped, "force_flush"):
                return bool(self._wrapped.force_flush(timeout_millis))
            return True

    return _SanitizingSpanExporter(inner_exporter)


def configure_opentelemetry(
    app: Optional[Any] = None,
    service_name: Optional[str] = None,
    endpoint: Optional[str] = None,
    exporter: Optional[Any] = None,
) -> dict[str, Any]:
    """Configure OTLP tracing if enabled and optional otel dependencies are installed."""
    if not is_otel_enabled():
        return {"enabled": False, "configured": False, "reason": "OTEL_ENABLED is false"}

    otlp_endpoint = (endpoint if endpoint is not None else os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")).strip()
    if not otlp_endpoint and exporter is None:
        return {
            "enabled": True,
            "configured": False,
            "reason": "OTEL_EXPORTER_OTLP_ENDPOINT is unset",
        }

    resolved_service = (
        service_name if service_name is not None else os.getenv("OTEL_SERVICE_NAME", "timetable-backend")
    ).strip()

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
    except ImportError as exc:
        logger.warning("OpenTelemetry enabled but optional 'otel' group missing: %s", exc)
        return {
            "enabled": True,
            "configured": False,
            "reason": f"optional otel packages missing: {exc.name}",
        }

    raw_exporter = exporter if exporter is not None else OTLPSpanExporter(endpoint=otlp_endpoint)
    safe_exporter = _build_sanitizing_exporter(raw_exporter)

    provider = TracerProvider(resource=Resource.create({"service.name": resolved_service}))
    processor = SimpleSpanProcessor(safe_exporter) if exporter is not None else BatchSpanProcessor(safe_exporter)
    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)

    instrumented: list[str] = []
    if app is not None:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(
                app,
                server_request_hook=_fastapi_server_request_hook,
            )
            instrumented.append("fastapi")
        except Exception as exc:  # pragma: no cover - optional instrumentation
            logger.warning("FastAPI OTel instrumentation skipped: %s", exc)

    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

        HTTPXClientInstrumentor().instrument(request_hook=_httpx_request_hook)
        instrumented.append("httpx")
    except Exception as exc:  # pragma: no cover - optional instrumentation
        logger.warning("HTTPX OTel instrumentation skipped: %s", exc)

    return {
        "enabled": True,
        "configured": True,
        "service_name": resolved_service,
        "endpoint": otlp_endpoint,
        "instrumented": instrumented,
        "sanitization_enabled": True,
    }
