"""Unit tests for feature-flagged OpenTelemetry initialization."""
from __future__ import annotations

from app.observability.otel import configure_opentelemetry, is_otel_enabled


def test_otel_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert is_otel_enabled() is False
    status = configure_opentelemetry()
    assert status == {
        "enabled": False,
        "configured": False,
        "reason": "OTEL_ENABLED is false",
    }


def test_otel_enabled_without_endpoint_is_safe_noop(monkeypatch):
    monkeypatch.setenv("OTEL_ENABLED", "true")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert is_otel_enabled() is True
    status = configure_opentelemetry()
    assert status["enabled"] is True
    assert status["configured"] is False
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" in status["reason"]


def test_otel_enabled_with_endpoint_handles_missing_optional_sdk(monkeypatch):
    monkeypatch.setenv("OTEL_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318/v1/traces")
    status = configure_opentelemetry(service_name="vfstr-test")
    assert status["enabled"] is True
    assert isinstance(status["configured"], bool)
    if not status["configured"]:
        assert "optional otel packages missing" in status["reason"]
