"""Focused tests verifying OpenTelemetry sensitive-data sanitization."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from app.observability.otel import (
    _build_sanitizing_exporter,
    _fastapi_server_request_hook,
    _httpx_request_hook,
    configure_opentelemetry,
    is_otel_enabled,
    sanitize_attributes,
    sanitize_url_or_query,
)

SYNTHETIC_SECRETS = (
    "SynTok9911",
    "SynSig8822",
    "SynHmac7733",
    "SynBearer6644",
    "SynPass5533",
    "SynApiKey4422",
    "SynCookie3311",
)


def test_otel_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    assert is_otel_enabled() is False
    result = configure_opentelemetry()
    assert result["enabled"] is False
    assert result["configured"] is False


def test_sanitize_url_and_query_redacts_sensitive_params_and_credentials() -> None:
    url = (
        "https://user:SynPass5533@timetable.example/api/v1/calendar/feed.ics"
        "?token=SynTok9911&sig=SynSig8822&hmac=SynHmac7733&format=ics"
    )
    cleaned = sanitize_url_or_query(url)
    for secret in ("SynPass5533", "SynTok9911", "SynSig8822", "SynHmac7733"):
        assert secret not in cleaned
    assert "format=ics" in cleaned
    assert "/api/v1/calendar/feed.ics" in cleaned

    bare_qs = "api_key=SynApiKey4422&sig=SynSig8822&section=A"
    cleaned_qs = sanitize_url_or_query(bare_qs)
    assert "SynApiKey4422" not in cleaned_qs
    assert "SynSig8822" not in cleaned_qs
    assert "section=A" in cleaned_qs


def test_sanitize_attributes_redacts_headers_dsns_and_tokens() -> None:
    raw = {
        "http.request.header.authorization": "Bearer SynBearer6644",
        "http.request.header.cookie": "session=SynCookie3311",
        "db.connection_string": "postgresql://app:SynPass5533@db:5432/tt",
        "url.full": "https://example.org/hook?token=SynTok9911&ok=1",
        "custom.note": "failed with api_key=SynApiKey4422",
        "http.response.status_code": 200,
    }
    clean = sanitize_attributes(raw)
    serialized = json.dumps(clean)
    for secret in SYNTHETIC_SECRETS:
        assert secret not in serialized
    assert clean["http.response.status_code"] == 200
    assert "ok=1" in clean["url.full"]


def test_hooks_redact_incoming_and_outgoing_request_spans() -> None:
    recorded: dict[str, object] = {}

    class _FakeSpan:
        def __init__(self, initial: dict[str, object]) -> None:
            self.attributes = dict(initial)

        def is_recording(self) -> bool:
            return True

        def set_attribute(self, key: str, value: object) -> None:
            self.attributes[key] = value
            recorded[key] = value

    incoming = _FakeSpan(
        {
            "http.target": "/api/v1/calendar/feed.ics?token=SynTok9911&sig=SynSig8822&view=week",
            "http.request.header.authorization": "Bearer SynBearer6644",
        }
    )
    _fastapi_server_request_hook(
        incoming,
        {"query_string": b"token=SynTok9911&hmac=SynHmac7733&view=week"},
    )
    in_dump = json.dumps(incoming.attributes)
    assert "SynTok9911" not in in_dump
    assert "SynSig8822" not in in_dump
    assert "SynHmac7733" not in in_dump
    assert "SynBearer6644" not in in_dump
    assert "view=week" in str(incoming.attributes["url.query"])

    outgoing = _FakeSpan({})
    req = SimpleNamespace(url="https://hooks.example/cb?api_key=SynApiKey4422&sig=SynSig8822&ok=true")
    _httpx_request_hook(outgoing, req)
    out_dump = json.dumps(outgoing.attributes)
    assert "SynApiKey4422" not in out_dump
    assert "SynSig8822" not in out_dump
    assert "ok=true" in str(outgoing.attributes["url.full"])


def test_sanitizing_exporter_strips_secrets_from_spans_events_and_exceptions() -> None:
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.trace.status import Status, StatusCode

    sink = InMemorySpanExporter()
    safe_exporter = _build_sanitizing_exporter(sink)
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(safe_exporter))
    tracer = provider.get_tracer("test.otel.sanitization")

    with tracer.start_as_current_span("GET /api/v1/calendar/feed.ics") as span:
        span.set_attribute("url.full", "https://example.org/feed.ics?token=SynTok9911&sig=SynSig8822&hmac=SynHmac7733")
        span.set_attribute("http.request.header.authorization", "Bearer SynBearer6644")
        span.set_attribute("http.request.header.cookie", "session=SynCookie3311")
        span.set_attribute("custom.dsn", "redis://:SynPass5533@redis:6379/0")
        span.set_attribute("custom.safe", "inst-alpha")
        span.record_exception(RuntimeError("upstream rejected api_key=SynApiKey4422 bearer SynBearer6644"))
        span.set_status(Status(StatusCode.ERROR, "auth failed with token=SynTok9911"))

    provider.force_flush()
    spans = sink.get_finished_spans()
    assert len(spans) == 1
    exported = spans[0]

    dump_parts = [
        json.dumps(dict(exported.attributes or {})),
        exported.status.description or "",
    ]
    for ev in exported.events:
        dump_parts.append(json.dumps(dict(ev.attributes or {})))
    full_dump = "\n".join(dump_parts)

    for secret in SYNTHETIC_SECRETS:
        assert secret not in full_dump, f"Secret leaked into exported span: {secret}"
    assert exported.attributes["custom.safe"] == "inst-alpha"
