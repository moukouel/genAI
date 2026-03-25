"""
HumanApprovalGuard — OWASP ASI04
==================================
Suspends execution of irreversible tool calls and waits for explicit human
(or programmatic) approval before proceeding.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError


ApprovalCallback = Callable[[str, dict], Awaitable[bool]]


async def _stdin_approval(tool_name: str, payload: dict) -> bool:
    """Default: prompt the human at the terminal and read Y/N."""
    print(f"\n⚠️  HUMAN APPROVAL REQUIRED")
    print(f"   Tool      : {tool_name}")
    print(f"   Payload   : {payload}")
    print("   Approve? [y/N]: ", end="", flush=True)

    loop = asyncio.get_event_loop()
    answer = await loop.run_in_executor(None, input)
    return answer.strip().lower() in ("y", "yes")


class HumanApprovalConfig(BaseModel):
    irreversible_tools: set[str] = Field(default_factory=set)
    """Tool names that require explicit approval before execution."""

    approval_timeout_seconds: float = 60.0
    """Seconds to wait for approval before auto-denying."""

    auto_deny_on_timeout: bool = True
    """When True, timeout = denied. When False, timeout = allowed (lenient mode)."""


class HumanApprovalGuard:
    """
    BeeAI middleware guard — suspends irreversible tool calls for human review.

    Pass a custom ``approval_callback`` for non-interactive environments
    (Slack bot, webhook, UI dialog, etc.).  The callback receives
    ``(tool_name: str, payload: dict)`` and must return ``True`` to approve.

    OWASP: ASI04 (Inadequate Human Oversight)
    """

    owasp_ref = "ASI04"

    def __init__(
        self,
        config: HumanApprovalConfig | None = None,
        approval_callback: ApprovalCallback | None = None,
        **kwargs: Any,
    ) -> None:
        if config is None:
            irreversible = kwargs.get("irreversible_tools", set())
            config = HumanApprovalConfig(irreversible_tools=set(irreversible))
        self.config = config
        self._callback: ApprovalCallback = approval_callback or _stdin_approval

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._maybe_suspend, EmitterOptions(is_blocking=True, priority=7))

    async def _maybe_suspend(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None or tool_name not in self.config.irreversible_tools:
            return

        payload = getattr(data, "input", None) or {}
        if not isinstance(payload, dict):
            payload = {"raw": str(payload)}

        try:
            approved = await asyncio.wait_for(
                self._callback(tool_name, payload),
                timeout=self.config.approval_timeout_seconds,
            )
        except asyncio.TimeoutError:
            approved = not self.config.auto_deny_on_timeout

        if not approved:
            # Short-circuit: set output so tool never executes
            if hasattr(data, "output"):
                data.output = f"[DENIED] Tool '{tool_name}' was not approved by human reviewer."
            raise SecurityError(
                "HumanApprovalGuard",
                f"Tool {tool_name!r} denied by human reviewer",
                self.owasp_ref,
            )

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
