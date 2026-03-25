"""Tests for ToolTimeoutGuard (ASI05)."""

import asyncio
import pytest

from beeai_security import ToolTimeoutGuard, ToolTimeoutConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, MockEventMeta


class TestToolTimeoutGuard:
    @pytest.mark.asyncio
    async def test_start_and_finish_no_error(self):
        g = ToolTimeoutGuard(ToolTimeoutConfig(default_timeout_seconds=5.0))
        data = MockEventData(tool_name="search")
        meta = MockEventMeta()
        await g._on_start(data, meta)
        await g._on_finish(data, meta)

    @pytest.mark.asyncio
    async def test_timeout_error_isolated(self):
        g = ToolTimeoutGuard(ToolTimeoutConfig(isolate_errors=True))
        data = MockEventData(tool_name="slow_tool", error=asyncio.TimeoutError(), output=None)
        meta = MockEventMeta()
        await g._on_error(data, meta)
        # Bulkhead: error cleared, output set
        assert data.error is None
        assert data.output is not None
        assert "timed out" in data.output.lower()

    @pytest.mark.asyncio
    async def test_timeout_error_raises_when_not_isolated(self):
        g = ToolTimeoutGuard(ToolTimeoutConfig(isolate_errors=False))
        data = MockEventData(tool_name="slow_tool", error=asyncio.TimeoutError())
        meta = MockEventMeta()
        with pytest.raises(SecurityError) as exc_info:
            await g._on_error(data, meta)
        assert exc_info.value.owasp_ref == "ASI05"

    @pytest.mark.asyncio
    async def test_per_tool_timeout_used(self):
        g = ToolTimeoutGuard(ToolTimeoutConfig(
            default_timeout_seconds=30.0,
            per_tool_timeouts={"fast_tool": 1.0},
            isolate_errors=True,
        ))
        data = MockEventData(tool_name="fast_tool", error=asyncio.TimeoutError(), output=None)
        meta = MockEventMeta()
        await g._on_error(data, meta)
        assert "1.0s" in data.output

    @pytest.mark.asyncio
    async def test_non_timeout_error_not_intercepted(self):
        g = ToolTimeoutGuard(ToolTimeoutConfig(isolate_errors=True))
        original_err = ValueError("some other error")
        data = MockEventData(tool_name="search", error=original_err)
        meta = MockEventMeta()
        await g._on_error(data, meta)
        # Non-timeout errors not touched
        assert data.error is original_err
