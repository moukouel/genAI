"""Tests for core/observability.py"""

import os
import pytest
from core.observability import (
    is_otel_enabled,
    get_otel_endpoint,
    get_service_name,
)


class TestIsOtelEnabled:
    def test_disabled_by_default(self, monkeypatch):
        monkeypatch.delenv("OTEL_ENABLED", raising=False)
        assert is_otel_enabled() is False

    def test_enabled_with_true(self, monkeypatch):
        monkeypatch.setenv("OTEL_ENABLED", "true")
        assert is_otel_enabled() is True

    def test_enabled_with_1(self, monkeypatch):
        monkeypatch.setenv("OTEL_ENABLED", "1")
        assert is_otel_enabled() is True

    def test_enabled_with_yes(self, monkeypatch):
        monkeypatch.setenv("OTEL_ENABLED", "yes")
        assert is_otel_enabled() is True

    def test_disabled_with_false(self, monkeypatch):
        monkeypatch.setenv("OTEL_ENABLED", "false")
        assert is_otel_enabled() is False

    def test_disabled_with_random_string(self, monkeypatch):
        monkeypatch.setenv("OTEL_ENABLED", "maybe")
        assert is_otel_enabled() is False


class TestGetOtelEndpoint:
    def test_default_endpoint(self, monkeypatch):
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
        assert get_otel_endpoint() == "http://localhost:6006/v1/traces"

    def test_explicit_traces_endpoint(self, monkeypatch):
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://jaeger:4318/v1/traces")
        assert get_otel_endpoint() == "http://jaeger:4318/v1/traces"

    def test_base_endpoint_with_path(self, monkeypatch):
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318")
        assert get_otel_endpoint() == "http://collector:4318/v1/traces"

    def test_traces_takes_precedence_over_base(self, monkeypatch):
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://specific:4318/v1/traces")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://base:4318")
        assert get_otel_endpoint() == "http://specific:4318/v1/traces"


class TestGetServiceName:
    def test_default_name(self, monkeypatch):
        monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
        assert get_service_name() == "masbeeaifrmwork"

    def test_custom_name(self, monkeypatch):
        monkeypatch.setenv("OTEL_SERVICE_NAME", "my-production-agents")
        assert get_service_name() == "my-production-agents"
