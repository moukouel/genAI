"""
TokenBudgetGuard — OWASP LLM10 / ASI10
=========================================
Tracks cumulative token consumption across a session and enforces hard caps
at both the session level and per-call level to prevent resource exhaustion.
"""

from __future__ import annotations

import threading
from typing import Any, Literal

from pydantic import BaseModel

from beeai_security._types import SecurityError
from beeai_security._utils import token_count_estimate


class TokenBudgetConfig(BaseModel):
    session_token_limit: int = 100_000
    """Maximum total tokens consumed across the entire session."""

    per_call_token_limit: int = 8_000
    """Maximum tokens in a single LLM call (input + output)."""

    count_method: Literal["estimate", "exact"] = "estimate"
    """
    'exact': use ``usage.total_tokens`` from the model response if available.
    'estimate': always use the 4-chars-per-token heuristic.
    """

    warn_at_percent: float = 0.8
    """Log a warning when session usage crosses this fraction of the limit."""


class TokenBudgetGuard:
    """
    BeeAI middleware guard — session + per-call token budget enforcement.

    On ``start``: checks whether remaining budget allows the call.
    On ``success``: deducts tokens consumed by the call from the session budget.

    OWASP: LLM10 (Unbounded Consumption) / ASI10 (Resource Exhaustion)
    """

    owasp_ref = "LLM10/ASI10"

    def __init__(self, config: TokenBudgetConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = TokenBudgetConfig(**kwargs)
        self.config = config
        self._lock = threading.Lock()
        self._session_tokens: int = 0

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._check_budget, EmitterOptions(is_blocking=True, priority=10))
        ctx.emitter.on("success", self._deduct_tokens, EmitterOptions(priority=10))

    async def _check_budget(self, data: Any, meta: Any) -> None:
        with self._lock:
            remaining = self.config.session_token_limit - self._session_tokens
            if remaining <= 0:
                raise SecurityError(
                    "TokenBudgetGuard",
                    (
                        f"Session token budget exhausted "
                        f"({self._session_tokens} >= {self.config.session_token_limit})"
                    ),
                    self.owasp_ref,
                )

            # Warn threshold
            used_pct = self._session_tokens / self.config.session_token_limit
            if used_pct >= self.config.warn_at_percent:
                import logging
                logging.getLogger(__name__).warning(
                    "[ASI10] Token budget %.0f%% consumed (%d / %d)",
                    used_pct * 100,
                    self._session_tokens,
                    self.config.session_token_limit,
                )

    async def _deduct_tokens(self, data: Any, meta: Any) -> None:
        tokens = self._count_tokens(data)
        if tokens > self.config.per_call_token_limit:
            raise SecurityError(
                "TokenBudgetGuard",
                (
                    f"Single call exceeded per-call token limit "
                    f"({tokens} > {self.config.per_call_token_limit})"
                ),
                self.owasp_ref,
            )
        with self._lock:
            self._session_tokens += tokens

    def _count_tokens(self, data: Any) -> int:
        if self.config.count_method == "exact":
            # Try to read usage object from BeeAI/Anthropic response
            usage = getattr(data, "usage", None)
            if usage is not None:
                total = getattr(usage, "total_tokens", None)
                if total is not None:
                    return int(total)
                inp = getattr(usage, "input_tokens", 0) or 0
                out = getattr(usage, "output_tokens", 0) or 0
                if inp or out:
                    return int(inp + out)
        # Fall back to heuristic
        out = getattr(data, "output", None)
        if out is None:
            return 0
        text = str(out)
        return token_count_estimate(text)

    @property
    def session_tokens_used(self) -> int:
        return self._session_tokens

    def reset_session(self) -> None:
        """Reset the session counter (e.g. between test runs)."""
        with self._lock:
            self._session_tokens = 0
