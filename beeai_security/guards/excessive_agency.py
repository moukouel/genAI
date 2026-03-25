"""
ExcessiveAgencyGuard — OWASP LLM06 / ASI03
============================================
Enforces an explicit tool allowlist, per-run call limits, and nesting-depth
limits to prevent agents from taking disproportionate or unauthorised actions.
"""

from __future__ import annotations

import threading
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError


class ExcessiveAgencyConfig(BaseModel):
    allowed_tools: set[str] = Field(default_factory=set)
    """
    Explicit set of tool names the agent is allowed to invoke.
    An empty set means *all* tools are permitted (allowlist disabled).
    """

    max_tool_calls_per_run: int = 20
    """Hard ceiling on total tool invocations per agent run."""

    max_action_depth: int = 5
    """Maximum nesting depth of tool calls (guards against recursive loops)."""

    always_allowed_tools: set[str] = Field(
        default_factory=lambda: {"ThinkTool", "think"}
    )
    """Tools that bypass the allowlist check (e.g. ThinkTool)."""


class ExcessiveAgencyGuard:
    """
    BeeAI middleware guard — tool allowlist + call-count + depth limits.

    Tracks counters in thread-local storage so each run is isolated even
    when multiple agents run concurrently in the same process.

    OWASP: LLM06 (Excessive Agency) / ASI03
    """

    owasp_ref = "LLM06/ASI03"

    def __init__(self, config: ExcessiveAgencyConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            allowed = kwargs.get("allowed_tools", set())
            config = ExcessiveAgencyConfig(allowed_tools=set(allowed))
        self.config = config
        self._local = threading.local()

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._check_tool, EmitterOptions(is_blocking=True, priority=9))
        ctx.emitter.on("finish", self._on_finish, EmitterOptions(priority=9))

    def _state(self) -> dict:
        if not hasattr(self._local, "state"):
            self._local.state = {"call_count": 0, "depth": 0}
        return self._local.state

    async def _check_tool(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None:
            return

        state = self._state()

        # Always-allowed bypass
        if tool_name in self.config.always_allowed_tools:
            state["depth"] += 1
            return

        # Allowlist check
        if self.config.allowed_tools and tool_name not in self.config.allowed_tools:
            raise SecurityError(
                "ExcessiveAgencyGuard",
                f"Tool {tool_name!r} not in allowed_tools allowlist",
                self.owasp_ref,
            )

        # Call count check
        state["call_count"] += 1
        if state["call_count"] > self.config.max_tool_calls_per_run:
            raise SecurityError(
                "ExcessiveAgencyGuard",
                f"Tool call limit exceeded ({state['call_count']} > {self.config.max_tool_calls_per_run})",
                self.owasp_ref,
            )

        # Depth check
        state["depth"] += 1
        if state["depth"] > self.config.max_action_depth:
            raise SecurityError(
                "ExcessiveAgencyGuard",
                f"Action nesting depth exceeded ({state['depth']} > {self.config.max_action_depth})",
                self.owasp_ref,
            )

    async def _on_finish(self, data: Any, meta: Any) -> None:
        state = self._state()
        state["depth"] = max(0, state["depth"] - 1)

    def reset(self) -> None:
        """Reset per-run counters (call between runs in tests)."""
        if hasattr(self._local, "state"):
            del self._local.state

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
