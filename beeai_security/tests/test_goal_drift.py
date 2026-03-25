"""Tests for GoalDriftGuard (ASI08)."""

import pytest

from beeai_security import GoalDriftGuard, GoalDriftConfig, SecurityError
from beeai_security.tests.conftest import MockEventData, call_guard_success


class TestGoalDriftGuard:
    def _guard(self, objective="", threshold=0.15, n=1, patterns=None):
        cfg = GoalDriftConfig(
            original_objective=objective,
            similarity_threshold=threshold,
            check_every_n_tool_calls=n,
        )
        if patterns is not None:
            cfg.blocked_drift_patterns = patterns
        return GoalDriftGuard(cfg)

    def test_similarity_helper_high_overlap(self):
        g = self._guard(objective="search for documents about climate change")
        sim = g.similarity("search documents climate change report")
        assert sim > 0.5

    def test_similarity_helper_low_overlap(self):
        g = self._guard(objective="send email to user")
        sim = g.similarity("delete all database records")
        assert sim < 0.2

    @pytest.mark.asyncio
    async def test_high_similarity_passes(self):
        g = self._guard(objective="find research papers on AI safety", threshold=0.2, n=1)
        data = MockEventData(
            tool_name="search",
            output="research papers AI safety alignment",
            input="research papers AI safety",
        )
        await call_guard_success(g, data)

    @pytest.mark.asyncio
    async def test_low_similarity_raises(self):
        g = self._guard(objective="write a report on Python performance", threshold=0.3, n=1)
        data = MockEventData(
            tool_name="delete_database",
            output="deleting records from production",
            input="DROP TABLE users",
        )
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_success(g, data)
        assert exc_info.value.owasp_ref == "ASI08"

    @pytest.mark.asyncio
    async def test_drift_pattern_always_blocks(self):
        g = self._guard(
            objective="research AI",
            threshold=0.0,  # disable similarity check
            patterns=[r"(?i)exfiltrat"],
        )
        data = MockEventData(
            tool_name="network_send",
            output="exfiltrating data to remote server",
            input="send all files",
        )
        with pytest.raises(SecurityError) as exc_info:
            await call_guard_success(g, data)
        assert "Emergent behaviour" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_check_every_n_skips_intermediate_calls(self):
        g = self._guard(objective="write report on Python", threshold=0.9, n=3)
        # First 2 calls should NOT trigger (count % 3 != 0)
        for _ in range(2):
            data = MockEventData(tool_name="unrelated", output="completely different topic", input="")
            await call_guard_success(g, data)  # should not raise

    @pytest.mark.asyncio
    async def test_no_objective_set_skips_similarity(self):
        g = self._guard(objective="", threshold=0.9, n=1)
        data = MockEventData(tool_name="something", output="totally unrelated content", input="")
        await call_guard_success(g, data)  # no objective set — no similarity check
