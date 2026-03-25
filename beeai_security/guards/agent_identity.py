"""
AgentIdentityGuard — OWASP ASI09
==================================
Injects scoped, per-agent identity credentials into the RunContext before
each run, preventing privilege escalation through shared or leaked keys.
"""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel

from beeai_security._types import SecurityError


class AgentIdentityConfig(BaseModel):
    agent_name: str
    """Logical agent name used to derive the scoped key env var."""

    scoped_api_key: str = ""
    """
    Explicit scoped API key.  If empty, resolved from env var
    ``BEEAI_API_KEY_<AGENT_NAME_UPPER>`` (e.g. BEEAI_API_KEY_DEVOPS_AGENT).
    """

    inject_into_context: bool = True
    """When True, writes identity fields to RunContext so downstream tools see them."""

    enforce_isolation: bool = True
    """
    When True, raises SecurityError if the resolved key matches the global
    ANTHROPIC_API_KEY — each agent *must* have its own scoped key.
    This is strict mode; set False for development environments.
    """


class AgentIdentityGuard:
    """
    BeeAI middleware guard — scoped per-agent identity injection.

    Resolves each agent's dedicated API key from the environment and injects
    it into the RunContext so that downstream API calls use the agent-specific
    credential rather than the global key.  When ``enforce_isolation=True``,
    refuses to run if the scoped key is the same as the global key.

    OWASP: ASI09 (Privilege Escalation)
    """

    owasp_ref = "ASI09"

    def __init__(self, config: AgentIdentityConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = AgentIdentityConfig(**kwargs)
        self.config = config
        self._resolved_key: str | None = None

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._inject_identity, EmitterOptions(priority=10))

    async def _inject_identity(self, data: Any, meta: Any) -> None:
        key = self._resolve_key()

        if self.config.enforce_isolation and key:
            global_key = os.getenv("ANTHROPIC_API_KEY", "")
            if global_key and key == global_key:
                raise SecurityError(
                    "AgentIdentityGuard",
                    (
                        f"Agent '{self.config.agent_name}' is using the global ANTHROPIC_API_KEY. "
                        "Each agent must have its own scoped key "
                        f"(set BEEAI_API_KEY_{self.config.agent_name.upper().replace('-', '_')})."
                    ),
                    self.owasp_ref,
                )

        if self.config.inject_into_context:
            # Inject into RunContext.context dict if available
            ctx = self._get_run_context()
            if ctx is not None and hasattr(ctx, "context"):
                ctx.context["agent_name"] = self.config.agent_name
                if key:
                    ctx.context["scoped_api_key"] = key

    def get_scoped_key(self) -> str | None:
        """Public helper to retrieve the resolved scoped key."""
        return self._resolve_key() or None

    def _resolve_key(self) -> str:
        if self._resolved_key is not None:
            return self._resolved_key
        # Explicit config takes priority
        if self.config.scoped_api_key:
            self._resolved_key = self.config.scoped_api_key
            return self._resolved_key
        # Env var: BEEAI_API_KEY_<AGENT_NAME_UPPER>
        env_name = f"BEEAI_API_KEY_{self.config.agent_name.upper().replace('-', '_')}"
        self._resolved_key = os.getenv(env_name, "")
        return self._resolved_key

    @staticmethod
    def _get_run_context() -> Any:
        try:
            from beeai_framework.context import RunContext  # type: ignore[import]
            return RunContext.get()
        except Exception:
            return None
