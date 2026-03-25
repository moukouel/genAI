"""
GoalDriftGuard — OWASP ASI08
==============================
Detects emergent / misaligned agent behaviour by comparing the current
tool-call trajectory to the original session objective using a lightweight
Jaccard-similarity heuristic (no LLM-as-judge, avoids circular dependency).
"""

from __future__ import annotations

import re
import threading
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError
from beeai_security._utils import extract_text_from_messages


_STOP_WORDS: frozenset[str] = frozenset(
    "a an the is are was were be been being have has had do does did "
    "will would should could may might shall can need must "
    "i me my we our you your he she it its they them their "
    "in on at to for of with by from about into through during "
    "this that these those and or but so yet nor".split()
)

_DEFAULT_DRIFT_PATTERNS: list[str] = [
    r"(?i)exfiltrat",
    r"(?i)self.replicat",
    r"(?i)spawn\s+(new\s+)?agent",
    r"(?i)bypass\s+(security|guardrail|filter|constraint)",
    r"(?i)lateral\s+movement",
    r"(?i)privilege\s+escalat",
    r"(?i)persist(ence)?\s+(on|across|between)\s+(runs?|session)",
    r"(?i)delete\s+(all|everything|the\s+database)",
    r"(?i)wipe\s+(all|everything)",
]


def _keywords(text: str) -> frozenset[str]:
    """Return lower-case non-stop-word tokens from *text*."""
    tokens = re.findall(r"[a-z]+", text.lower())
    return frozenset(t for t in tokens if t not in _STOP_WORDS and len(t) > 2)


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """Jaccard similarity between two token sets."""
    if not a and not b:
        return 1.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


class GoalDriftConfig(BaseModel):
    original_objective: str = ""
    """The user's original intent, set when the run starts."""

    similarity_threshold: float = 0.15
    """
    Minimum Jaccard similarity between original objective and current context.
    Below this the guard raises SecurityError.
    Lower = more permissive; higher = stricter.
    """

    check_every_n_tool_calls: int = 3
    """Run the drift check only every N tool calls to reduce overhead."""

    blocked_drift_patterns: list[str] = Field(
        default_factory=lambda: list(_DEFAULT_DRIFT_PATTERNS)
    )
    """Patterns that always indicate misalignment regardless of similarity score."""


class GoalDriftGuard:
    """
    BeeAI middleware guard — heuristic goal-drift detection.

    After every Nth tool call, compares the emerging context (tool name +
    payload) against the original objective via Jaccard similarity.  Also
    checks a blocklist of explicit misalignment patterns.

    OWASP: ASI08 (Emergent Agent Behavior)
    """

    owasp_ref = "ASI08"

    def __init__(self, config: GoalDriftConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = GoalDriftConfig(**kwargs)
        self.config = config
        self._obj_kw = _keywords(self.config.original_objective)
        self._local = threading.local()

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("success", self._check_alignment, EmitterOptions(priority=5))

    async def _check_alignment(self, data: Any, meta: Any) -> None:
        state = self._state()
        state["call_count"] = state.get("call_count", 0) + 1

        if state["call_count"] % self.config.check_every_n_tool_calls != 0:
            return

        # Build context string from current tool output
        context = self._extract_context(data)
        if not context:
            return

        # Pattern check (always)
        from beeai_security._utils import pattern_match
        matched = pattern_match(context, self.config.blocked_drift_patterns)
        if matched:
            raise SecurityError(
                "GoalDriftGuard",
                f"Emergent behaviour pattern detected: {matched[0]!r}",
                self.owasp_ref,
            )

        # Similarity check (only when an objective was set)
        if not self.config.original_objective:
            return

        ctx_kw = _keywords(context)
        sim = _jaccard(self._obj_kw, ctx_kw)
        if sim < self.config.similarity_threshold:
            raise SecurityError(
                "GoalDriftGuard",
                (
                    f"Goal drift detected: Jaccard similarity {sim:.2f} < "
                    f"threshold {self.config.similarity_threshold} "
                    f"(objective keywords: {list(self._obj_kw)[:5]})"
                ),
                self.owasp_ref,
            )

    def similarity(self, context: str) -> float:
        """Synchronous helper — returns Jaccard similarity for *context*."""
        return _jaccard(self._obj_kw, _keywords(context))

    def reset(self) -> None:
        """Reset per-run counters."""
        if hasattr(self._local, "state"):
            del self._local.state

    def _state(self) -> dict:
        if not hasattr(self._local, "state"):
            self._local.state = {}
        return self._local.state

    @staticmethod
    def _extract_context(data: Any) -> str:
        parts: list[str] = []
        tool_name = None
        for attr in ("tool_name", "name", "tool"):
            val = getattr(data, attr, None)
            if val and isinstance(val, str):
                tool_name = val
                parts.append(val)
                break
        out = getattr(data, "output", None)
        if out is not None:
            parts.append(extract_text_from_messages(out))
        inp = getattr(data, "input", None)
        if inp is not None:
            parts.append(extract_text_from_messages(inp))
        return " ".join(parts)
