"""Tests for AgentIdentityGuard (ASI09)."""

import os
import pytest

from beeai_security import AgentIdentityGuard, AgentIdentityConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_start


class TestAgentIdentityGuard:
    def _guard(self, agent_name="test-agent", scoped_key="", enforce=True):
        cfg = AgentIdentityConfig(
            agent_name=agent_name,
            scoped_api_key=scoped_key,
            inject_into_context=False,  # no RunContext in tests
            enforce_isolation=enforce,
        )
        return AgentIdentityGuard(cfg)

    def test_get_scoped_key_from_config(self):
        g = self._guard(scoped_key="sk-agent-1234")
        assert g.get_scoped_key() == "sk-agent-1234"

    def test_get_scoped_key_from_env(self, monkeypatch):
        monkeypatch.setenv("BEEAI_API_KEY_TEST_AGENT", "sk-env-5678")
        g = self._guard(agent_name="test-agent", scoped_key="")
        assert g.get_scoped_key() == "sk-env-5678"

    def test_get_scoped_key_empty_when_missing(self, monkeypatch):
        monkeypatch.delenv("BEEAI_API_KEY_TEST_AGENT", raising=False)
        g = self._guard(scoped_key="")
        assert g.get_scoped_key() == "" or g.get_scoped_key() is None

    @pytest.mark.asyncio
    async def test_same_as_global_key_raises(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "global-key")
        g = AgentIdentityGuard(AgentIdentityConfig(
            agent_name="test-agent",
            scoped_api_key="global-key",  # same as global
            inject_into_context=False,
            enforce_isolation=True,
        ))
        data = MockEventData()
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert exc_info.value.owasp_ref == "ASI09"

    @pytest.mark.asyncio
    async def test_different_key_passes(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "global-key")
        g = AgentIdentityGuard(AgentIdentityConfig(
            agent_name="test-agent",
            scoped_api_key="agent-specific-key",
            inject_into_context=False,
            enforce_isolation=True,
        ))
        data = MockEventData()
        await call_guard_start(g, data)  # different key — OK

    @pytest.mark.asyncio
    async def test_enforcement_disabled_no_raise(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "global-key")
        g = self._guard(scoped_key="global-key", enforce=False)
        data = MockEventData()
        await call_guard_start(g, data)  # enforce=False — no raise
