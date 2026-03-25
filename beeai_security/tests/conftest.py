"""
Shared test fixtures for beeai_security test suite.

Provides lightweight mock objects that simulate BeeAI's RunContext /
emitter event system without requiring a live BeeAI installation.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Minimal BeeAI event data mock
# ---------------------------------------------------------------------------

class MockEventData:
    """Simulates the ``data`` object passed to BeeAI emitter callbacks."""

    def __init__(
        self,
        tool_name: str | None = None,
        input: Any = None,
        output: Any = None,
        error: Exception | None = None,
        usage: Any = None,
        messages: Any = None,
    ) -> None:
        self.tool_name = tool_name
        self.name = tool_name
        self.input = input
        self.output = output
        self.error = error
        self.usage = usage
        self.messages = messages


class MockEventMeta:
    """Simulates the ``meta`` object passed to BeeAI emitter callbacks."""
    pass


# ---------------------------------------------------------------------------
# Async call helper
# ---------------------------------------------------------------------------

async def call_guard_start(guard: Any, data: MockEventData) -> None:
    """Invoke a guard's _check / _validate / _process start handler directly."""
    meta = MockEventMeta()
    handler_names = [
        "_check", "_validate", "_process", "_check_tool",
        "_maybe_suspend", "_on_start", "_validate_write",
        "_inject_identity", "_check_budget", "_sanitize_output",
        "_check_alignment",
    ]
    for name in handler_names:
        handler = getattr(guard, name, None)
        if handler is not None:
            await handler(data, meta)
            return
    raise AttributeError(f"Guard {guard!r} has no recognised start handler")


async def call_guard_success(guard: Any, data: MockEventData) -> None:
    """Invoke a guard's success handler directly."""
    meta = MockEventMeta()
    for name in ("_sanitize_output", "_deduct_tokens", "_check_alignment", "_on_finish"):
        handler = getattr(guard, name, None)
        if handler is not None:
            await handler(data, meta)
            return


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def event_data() -> MockEventData:
    return MockEventData()


@pytest.fixture
def event_meta() -> MockEventMeta:
    return MockEventMeta()
