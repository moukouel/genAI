"""Tests for TokenBudgetGuard (LLM10/ASI10)."""

import pytest

from beeai_security import TokenBudgetGuard, TokenBudgetConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_start, call_guard_success


class TestTokenBudgetGuard:
    def _guard(self, session_limit=10_000, per_call_limit=1_000, method="estimate"):
        return TokenBudgetGuard(TokenBudgetConfig(
            session_token_limit=session_limit,
            per_call_token_limit=per_call_limit,
            count_method=method,
        ))

    @pytest.mark.asyncio
    async def test_initial_budget_passes(self):
        g = self._guard(session_limit=1000)
        data = MockEventData()
        await call_guard_start(g, data)

    @pytest.mark.asyncio
    async def test_exhausted_budget_raises(self):
        g = self._guard(session_limit=5)
        # Simulate consuming 5 tokens
        g._session_tokens = 5
        data = MockEventData()
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_start(g, data)
        assert exc_info.value.owasp_ref == "LLM10/ASI10"
        assert "exhausted" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_token_deduction_on_success(self):
        g = self._guard(session_limit=10_000)
        # 40 chars = ~10 tokens
        data = MockEventData(output="x" * 40)
        await call_guard_success(g, data)
        assert g.session_tokens_used > 0

    @pytest.mark.asyncio
    async def test_per_call_limit_exceeded_raises(self):
        g = self._guard(session_limit=100_000, per_call_limit=10)
        # 100 chars = ~25 tokens — exceeds per_call_limit=10
        data = MockEventData(output="x" * 100)
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_success(g, data)
        assert "per-call" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_exact_method_uses_usage_object(self):
        g = self._guard(session_limit=100_000, per_call_limit=5_000, method="exact")

        class FakeUsage:
            total_tokens = 100

        data = MockEventData(output="x" * 400, usage=FakeUsage())
        await call_guard_success(g, data)
        assert g.session_tokens_used == 100

    def test_reset_session(self):
        g = self._guard()
        g._session_tokens = 500
        g.reset_session()
        assert g.session_tokens_used == 0

    @pytest.mark.asyncio
    async def test_cumulative_across_calls(self):
        g = self._guard(session_limit=30, per_call_limit=20)
        # Each call ~= 10 tokens (40 chars / 4)
        data = MockEventData(output="x" * 40)
        await call_guard_success(g, data)
        await call_guard_success(g, data)
        await call_guard_success(g, data)
        assert g.session_tokens_used >= 20
