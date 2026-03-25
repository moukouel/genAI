"""Tests for HumanApprovalGuard (ASI04)."""

import pytest

from beeai_security import HumanApprovalGuard, HumanApprovalConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_start


async def _approve(_tool, _payload) -> bool:
    return True


async def _deny(_tool, _payload) -> bool:
    return False


class TestHumanApprovalGuard:
    def _guard(self, callback, irreversible=None):
        cfg = HumanApprovalConfig(irreversible_tools=set(irreversible or []))
        return HumanApprovalGuard(config=cfg, approval_callback=callback)

    @pytest.mark.asyncio
    async def test_non_irreversible_tool_passes(self):
        g = self._guard(_deny, irreversible=["send_email"])
        data = MockEventData(tool_name="search")
        await call_guard_start(g, data)  # not irreversible — no approval needed

    @pytest.mark.asyncio
    async def test_approved_tool_proceeds(self):
        g = self._guard(_approve, irreversible=["send_email"])
        data = MockEventData(tool_name="send_email", input={"to": "user@example.com"})
        await call_guard_start(g, data)  # approved — should not raise

    @pytest.mark.asyncio
    async def test_denied_tool_raises(self):
        g = self._guard(_deny, irreversible=["send_email"])
        data = MockEventData(tool_name="send_email", input={"to": "user@example.com"})
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert exc_info.value.owasp_ref == "ASI04"
        assert "denied" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_timeout_auto_denies(self):
        import asyncio

        async def slow_callback(_t, _p):
            await asyncio.sleep(5)
            return True

        cfg = HumanApprovalConfig(
            irreversible_tools={"delete_resource"},
            approval_timeout_seconds=0.05,
            auto_deny_on_timeout=True,
        )
        g = HumanApprovalGuard(config=cfg, approval_callback=slow_callback)
        data = MockEventData(tool_name="delete_resource")
        with pytest.raises(SecurityError):
            await call_guard_start(g, data)

    @pytest.mark.asyncio
    async def test_timeout_auto_approves_when_lenient(self):
        import asyncio

        async def slow_callback(_t, _p):
            await asyncio.sleep(5)
            return False

        cfg = HumanApprovalConfig(
            irreversible_tools={"delete_resource"},
            approval_timeout_seconds=0.05,
            auto_deny_on_timeout=False,  # lenient
        )
        g = HumanApprovalGuard(config=cfg, approval_callback=slow_callback)
        data = MockEventData(tool_name="delete_resource")
        await call_guard_start(g, data)  # timeout => approved (lenient)
