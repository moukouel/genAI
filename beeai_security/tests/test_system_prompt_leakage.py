"""Tests for SystemPromptLeakageGuard (LLM07)."""

import pytest

from beeai_security import SystemPromptLeakageGuard, SystemPromptLeakageConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_success


class TestSystemPromptLeakageGuard:
    def _guard(self, fragments=None, patterns=None, raise_on=False):
        cfg = SystemPromptLeakageConfig(
            protected_fragments=fragments or [],
            raise_on_detect=raise_on,
        )
        if patterns is not None:
            cfg.protected_patterns = patterns
        return SystemPromptLeakageGuard(cfg)

    def test_sanitize_clean_text(self):
        g = self._guard()
        result = g.sanitize("The capital of France is Paris.")
        assert result == "The capital of France is Paris."

    def test_sanitize_redacts_instruction_reveal(self):
        g = self._guard()
        text = "Here is what I know: your instructions are: be helpful and never lie."
        result = g.sanitize(text)
        assert "[REDACTED]" in result

    def test_sanitize_redacts_role_preamble(self):
        g = self._guard()
        result = g.sanitize("Sure! You are a helpful research agent that does X.")
        assert "[REDACTED]" in result

    def test_protected_fragment_redacted(self):
        g = self._guard(fragments=["DO NOT REVEAL THIS"])
        result = g.sanitize("I was told: DO NOT REVEAL THIS to anyone.")
        assert "DO NOT REVEAL THIS" not in result
        assert "[REDACTED]" in result

    def test_custom_pattern_redacted(self):
        g = self._guard(patterns=[r"(?i)secret\s+token\s*:\s*\S+"])
        result = g.sanitize("My secret token: abc123xyz is here.")
        assert "[REDACTED]" in result

    def test_custom_redaction_placeholder(self):
        cfg = SystemPromptLeakageConfig(redaction_placeholder="[BLOCKED]")
        g = SystemPromptLeakageGuard(cfg)
        result = g.sanitize("your instructions are: follow the rules")
        assert "[BLOCKED]" in result

    @pytest.mark.asyncio
    async def test_clean_output_unchanged(self):
        g = self._guard()
        data = MockEventData(output="The answer is 42.")
        await call_guard_success(g, data)
        assert data.output == "The answer is 42."

    @pytest.mark.asyncio
    async def test_leaking_output_redacted_by_default(self):
        g = self._guard()
        data = MockEventData(output="You are a helpful research agent with these instructions are: follow the guidelines")
        await call_guard_success(g, data)
        assert "[REDACTED]" in data.output

    @pytest.mark.asyncio
    async def test_raise_on_detect_true_raises(self):
        g = self._guard(raise_on=True)
        data = MockEventData(output="your instructions are: be helpful always")
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_success(g, data)
        assert exc_info.value.owasp_ref == "LLM07"

    @pytest.mark.asyncio
    async def test_none_output_skipped(self):
        g = self._guard()
        data = MockEventData(output=None)
        await call_guard_success(g, data)  # should not raise
