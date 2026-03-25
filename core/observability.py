"""
Observability Module
=====================
Configures OpenTelemetry tracing with the BeeAI OpenInference instrumentor.

Supports multiple backends:
  - Arize Phoenix (default, local: http://localhost:6006)
  - Jaeger (http://localhost:4318)
  - LangFuse, LangSmith, or any OTLP-compatible collector

Setup is called once before any BeeAI imports. Tracing is opt-in:
  - Set OTEL_ENABLED=true to activate
  - Set OTEL_EXPORTER_OTLP_TRACES_ENDPOINT to your collector URL

Usage:
    from core.observability import setup_observability, is_otel_enabled

    if is_otel_enabled():
        setup_observability()

    # Then import and use BeeAI components...
"""

import os
from typing import Optional


def is_otel_enabled() -> bool:
    """Check if OpenTelemetry tracing is enabled via env var."""
    return os.getenv("OTEL_ENABLED", "false").lower() in ("true", "1", "yes")


def get_otel_endpoint() -> str:
    """
    Get the OTLP traces endpoint.

    Priority:
      1. OTEL_EXPORTER_OTLP_TRACES_ENDPOINT env var
      2. OTEL_EXPORTER_OTLP_ENDPOINT env var (+ /v1/traces)
      3. Default: http://localhost:6006/v1/traces (Arize Phoenix)
    """
    explicit = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if explicit:
        return explicit

    base = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if base:
        return f"{base.rstrip('/')}/v1/traces"

    return "http://localhost:6006/v1/traces"


def get_service_name() -> str:
    """Get the OTel service name."""
    return os.getenv("OTEL_SERVICE_NAME", "masbeeaifrmwork")


def setup_observability() -> Optional[object]:
    """
    Initialize OpenTelemetry with BeeAI instrumentation.

    MUST be called before importing any BeeAI Framework components.
    Returns the tracer provider (or None if setup fails).

    What gets instrumented automatically:
      - Agent execution (start/stop, prompts, responses)
      - Tool invocations (input, output, timing, errors)
      - Chat model calls (tokens, latency, parameters)
      - Workflow steps (state transitions, ordering)
    """
    if not is_otel_enabled():
        return None

    try:
        from opentelemetry import trace as trace_api
        from opentelemetry.sdk import trace as trace_sdk
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            SimpleSpanProcessor,
        )
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
    except ImportError:
        print(
            "  ⚠️  OpenTelemetry packages not installed. Run:\n"
            "     pip install opentelemetry-sdk "
            "opentelemetry-exporter-otlp-proto-http "
            "openinference-instrumentation-beeai"
        )
        return None

    endpoint = get_otel_endpoint()
    service_name = get_service_name()

    # Build resource with service metadata
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": "1.0.0",
            "deployment.environment": os.getenv("OTEL_ENVIRONMENT", "development"),
        }
    )

    # Create tracer provider
    tracer_provider = trace_sdk.TracerProvider(resource=resource)

    # Use BatchSpanProcessor for production (buffers spans, exports in batches)
    # Use SimpleSpanProcessor for development (exports immediately, easier debugging)
    use_batch = os.getenv("OTEL_BATCH_EXPORT", "true").lower() in ("true", "1", "yes")

    exporter = OTLPSpanExporter(endpoint=endpoint)

    if use_batch:
        processor = BatchSpanProcessor(exporter)
    else:
        processor = SimpleSpanProcessor(exporter)

    tracer_provider.add_span_processor(processor)
    trace_api.set_tracer_provider(tracer_provider)

    # Instrument BeeAI Framework
    try:
        from openinference.instrumentation.beeai import BeeAIInstrumentor

        BeeAIInstrumentor().instrument()
        print(f"  📡 OpenTelemetry enabled → {endpoint}")
        print(f"     Service: {service_name}")
    except ImportError:
        print(
            "  ⚠️  openinference-instrumentation-beeai not installed. Run:\n"
            "     pip install openinference-instrumentation-beeai"
        )
        return tracer_provider

    return tracer_provider


def get_tracer(name: str = "masbeeaifrmwork"):
    """
    Get a tracer for creating custom spans.

    Usage:
        from core.observability import get_tracer

        tracer = get_tracer("my-component")
        with tracer.start_as_current_span("my-operation") as span:
            span.set_attribute("agent.name", "research_agent")
            # ... do work ...
    """
    from opentelemetry import trace

    return trace.get_tracer(name)


def shutdown_observability():
    """Flush and shut down the tracer provider. Call at process exit."""
    if not is_otel_enabled():
        return

    try:
        from opentelemetry import trace

        provider = trace.get_tracer_provider()
        if hasattr(provider, "shutdown"):
            provider.shutdown()
    except Exception:
        pass
