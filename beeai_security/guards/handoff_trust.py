"""
HandoffTrustGuard — OWASP ASI02
=================================
Validates HandoffTool payloads and enforces an allowlist of authorised
downstream agents, preventing trust exploitation in multi-agent pipelines.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import ActionVerdict, SecurityError


class HandoffTrustConfig(BaseModel):
    allowed_agents: set[str] = Field(default_factory=set)
    """Set of agent names (as registered in the orchestrator) that may receive handoffs."""

    require_non_empty_payload: bool = True
    """Reject handoffs with an empty / None payload."""

    handoff_tool_names: set[str] = Field(
        default_factory=lambda: {"handoff", "HandoffTool", "hand_off"}
    )
    """Tool names considered to be handoff tools."""


class HandoffTrustGuard:
    """
    BeeAI middleware guard — validates HandoffTool routing decisions.

    Ensures agents can only hand off to explicitly allowed peers and that
    payloads are structurally sound.

    OWASP: ASI02 (Trust Exploitation in Multi-Agent Systems)
    """

    owasp_ref = "ASI02"

    def __init__(self, config: HandoffTrustConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            allowed = kwargs.get("allowed_agents", set())
            config = HandoffTrustConfig(allowed_agents=set(allowed))
        self.config = config

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._validate, EmitterOptions(is_blocking=True, priority=9))

    async def _validate(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None:
            return  # Not a tool call event

        if not any(hn.lower() in tool_name.lower() for hn in self.config.handoff_tool_names):
            return  # Not a handoff — ignore

        payload = getattr(data, "input", None) or getattr(data, "tool_input", None)

        if self.config.require_non_empty_payload and not payload:
            raise SecurityError(
                "HandoffTrustGuard",
                "Handoff rejected: empty payload",
                self.owasp_ref,
            )

        # Extract target agent name from common payload shapes
        target = self._extract_target(payload)
        if target is None:
            raise SecurityError(
                "HandoffTrustGuard",
                "Handoff rejected: cannot determine target agent from payload",
                self.owasp_ref,
            )

        if self.config.allowed_agents and target not in self.config.allowed_agents:
            raise SecurityError(
                "HandoffTrustGuard",
                f"Handoff to {target!r} rejected: not in allowed_agents allowlist",
                self.owasp_ref,
            )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_tool_name(data: Any) -> str | None:
        """Try several attribute paths to find the tool name."""
        for attr in ("tool_name", "name", "tool"):
            val = getattr(data, attr, None)
            if val and isinstance(val, str):
                return val
        inp = getattr(data, "input", None)
        if isinstance(inp, dict):
            return inp.get("tool_name") or inp.get("name")
        return None

    @staticmethod
    def _extract_target(payload: Any) -> str | None:
        """Extract the target agent name from various payload shapes."""
        if isinstance(payload, dict):
            for key in ("target", "agent", "to", "recipient", "agent_name"):
                val = payload.get(key)
                if val and isinstance(val, str):
                    return val
        if isinstance(payload, str):
            return payload.strip() or None
        if hasattr(payload, "target"):
            return str(payload.target)
        return None

    def is_allowed(self, target_agent: str) -> ActionVerdict:
        """Synchronous check helper."""
        if not self.config.allowed_agents:
            return ActionVerdict.ALLOW
        return ActionVerdict.ALLOW if target_agent in self.config.allowed_agents else ActionVerdict.BLOCK
