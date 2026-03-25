"""
ToolTimeoutGuard — OWASP ASI05
================================
Wraps every tool call with a per-tool configurable timeout and provides
bulkhead error isolation so one stuck tool cannot cascade into the full run.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError


class ToolTimeoutConfig(BaseModel):
    default_timeout_seconds: float = 30.0
    """Timeout applied to any tool not listed in per_tool_timeouts."""

    per_tool_timeouts: dict[str, float] = Field(default_factory=dict)
    """Override timeout (seconds) for specific tools by name."""

    isolate_errors: bool = True
    """
    Bulkhead mode: when True a TimeoutError is caught and converted to a
    structured error string rather than crashing the run.
    """


class ToolTimeoutGuard:
    """
    BeeAI middleware guard — per-tool execution timeouts + bulkhead isolation.

    Stores per-call ``asyncio.Task`` references so it can cancel the right
    task on timeout even when multiple tools run concurrently.

    OWASP: ASI05 (Agent Impact without Recovery)
    """

    owasp_ref = "ASI05"

    def __init__(self, config: ToolTimeoutConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = ToolTimeoutConfig(**kwargs)
        self.config = config
        self._start_times: dict[str, float] = {}

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._on_start, EmitterOptions(priority=6))
        ctx.emitter.on("finish", self._on_finish, EmitterOptions(priority=6))
        ctx.emitter.on("error", self._on_error, EmitterOptions(priority=6))

    async def _on_start(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None:
            return

        timeout = self.config.per_tool_timeouts.get(
            tool_name, self.config.default_timeout_seconds
        )
        key = self._call_key(data, tool_name)
        self._start_times[key] = time.monotonic()

        # Schedule timeout cancellation
        task = asyncio.current_task()
        if task is not None:
            asyncio.get_event_loop().call_later(
                timeout,
                lambda: self._maybe_cancel(task, tool_name, timeout),
            )

    async def _on_finish(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name:
            self._start_times.pop(self._call_key(data, tool_name), None)

    async def _on_error(self, data: Any, meta: Any) -> None:
        error = getattr(data, "error", None)
        if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
            tool_name = self._resolve_tool_name(data) or "unknown"
            timeout = self.config.per_tool_timeouts.get(
                tool_name, self.config.default_timeout_seconds
            )
            if self.config.isolate_errors:
                # Bulkhead: replace exception with structured message
                if hasattr(data, "output"):
                    data.output = (
                        f"[ToolTimeoutGuard] Tool '{tool_name}' timed out after "
                        f"{timeout}s. The tool was cancelled to protect system stability."
                    )
                data.error = None  # suppress the exception
            else:
                raise SecurityError(
                    "ToolTimeoutGuard",
                    f"Tool '{tool_name}' exceeded timeout of {timeout}s",
                    self.owasp_ref,
                )

    def _maybe_cancel(self, task: asyncio.Task, tool_name: str, timeout: float) -> None:
        if not task.done():
            task.cancel()

    @staticmethod
    def _resolve_tool_name(data: Any) -> str | None:
        for attr in ("tool_name", "name", "tool"):
            val = getattr(data, attr, None)
            if val and isinstance(val, str):
                return val
        inp = getattr(data, "input", None)
        if isinstance(inp, dict):
            return inp.get("tool_name") or inp.get("name")
        return None

    @staticmethod
    def _call_key(data: Any, tool_name: str) -> str:
        return f"{id(data)}:{tool_name}"
