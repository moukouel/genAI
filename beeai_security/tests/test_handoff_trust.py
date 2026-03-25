"""Tests for HandoffTrustGuard (ASI02)."""

import pytest

from beeai_security import HandoffTrustGuard, HandoffTrustConfig, SecurityError, ActionVerdict
from beeai_security.tests.conftest import MockEventData, call_guard_start


class TestHandoffTrustGuardIsAllowed:
    def test_empty_allowlist_permits_all(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents=set()))
        assert g.is_allowed("any-agent") == ActionVerdict.ALLOW

    def test_known_agent_allowed(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents={"research-agent"}))
        assert g.is_allowed("research-agent") == ActionVerdict.ALLOW

    def test_unknown_agent_blocked(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents={"research-agent"}))
        assert g.is_allowed("evil-agent") == ActionVerdict.BLOCK


class TestHandoffTrustGuardAsync:
    @pytest.mark.asyncio
    async def test_non_handoff_tool_passes(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents={"research-agent"}))
        data = MockEventData(tool_name="search_web", input={"query": "test"})
        await call_guard_start(g, data)  # not a handoff — should pass

    @pytest.mark.asyncio
    async def test_allowed_agent_handoff_passes(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents={"research-agent"}))
        data = MockEventData(
            tool_name="HandoffTool",
            input={"target": "research-agent", "query": "find facts"},
        )
        await call_guard_start(g, data)

    @pytest.mark.asyncio
    async def test_unknown_agent_handoff_raises(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents={"research-agent"}))
        data = MockEventData(
            tool_name="HandoffTool",
            input={"target": "evil-agent"},
        )
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert exc_info.value.owasp_ref == "ASI02"

    @pytest.mark.asyncio
    async def test_empty_payload_raises(self):
        g = HandoffTrustGuard(HandoffTrustConfig(
            allowed_agents={"research-agent"},
            require_non_empty_payload=True,
        ))
        data = MockEventData(tool_name="handoff", input=None)
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert "empty payload" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_empty_allowlist_any_agent_passes(self):
        g = HandoffTrustGuard(HandoffTrustConfig(allowed_agents=set()))
        data = MockEventData(
            tool_name="HandoffTool",
            input={"target": "random-agent"},
        )
        await call_guard_start(g, data)  # empty allowlist = all allowed
