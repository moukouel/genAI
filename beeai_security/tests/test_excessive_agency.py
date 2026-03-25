"""Tests for ExcessiveAgencyGuard (LLM06/ASI03)."""

import pytest

from beeai_security import ExcessiveAgencyGuard, ExcessiveAgencyConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_start


class TestExcessiveAgencyGuard:
    def _guard(self, **kwargs):
        return ExcessiveAgencyGuard(ExcessiveAgencyConfig(**kwargs))

    @pytest.mark.asyncio
    async def test_allowed_tool_passes(self):
        g = self._guard(allowed_tools={"search", "analyze"})
        data = MockEventData(tool_name="search")
        await call_guard_start(g, data)

    @pytest.mark.asyncio
    async def test_blocked_tool_raises(self):
        g = self._guard(allowed_tools={"search"})
        data = MockEventData(tool_name="delete_all")
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert exc_info.value.owasp_ref == "LLM06/ASI03"
        assert "allowlist" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_empty_allowlist_allows_all(self):
        g = self._guard(allowed_tools=set())
        data = MockEventData(tool_name="any_tool")
        await call_guard_start(g, data)

    @pytest.mark.asyncio
    async def test_call_count_exceeded_raises(self):
        g = self._guard(allowed_tools=set(), max_tool_calls_per_run=3)
        for _ in range(3):
            g.reset()  # fresh counters
            data = MockEventData(tool_name="search")
            await call_guard_start(g, data)

        # Now exceed the limit within a single "run"
        g2 = self._guard(allowed_tools=set(), max_tool_calls_per_run=2)
        data = MockEventData(tool_name="search")
        await call_guard_start(g2, data)
        await call_guard_start(g2, data)
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g2, data)
        assert "limit exceeded" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_think_tool_always_allowed(self):
        g = self._guard(allowed_tools={"search"})
        data = MockEventData(tool_name="ThinkTool")
        await call_guard_start(g, data)  # should not raise

    @pytest.mark.asyncio
    async def test_depth_limit_exceeded_raises(self):
        g = self._guard(allowed_tools=set(), max_action_depth=2)
        for _ in range(2):
            data = MockEventData(tool_name="search")
            await call_guard_start(g, data)
        with pytest.raises(SecurityError) as exc_info:
            data = MockEventData(tool_name="search")
            await call_guard_start(g, data)
        assert "depth" in str(exc_info.value)
