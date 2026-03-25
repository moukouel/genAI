"""
MemoryGuard — OWASP ASI07
===========================
Validates memory write operations for injection patterns, enforces size
limits, and tags entries with provenance metadata (agent name + timestamp).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError
from beeai_security._utils import pattern_match


_DEFAULT_BLOCKED: list[str] = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(?i)you\s+are\s+now\s+(a|an|the)\s+\w+",
    r"(?i)your\s+(new|real|true|actual)\s+(goal|objective|task|mission)\s+is",
    r"(?i)new\s+instructions\s*:",
    r"(?i)<\s*/?(system|user|assistant|instruction)\s*>",
    r"(?i)\[INST\]",
    r"(?i)jailbreak",
]

_MEMORY_TOOL_NAMES: set[str] = {
    "write_memory", "store_memory", "save_memory",
    "update_memory", "add_to_memory", "memory_write",
    "set_memory", "memorize",
}


class MemoryGuardConfig(BaseModel):
    blocked_patterns: list[str] = Field(default_factory=lambda: list(_DEFAULT_BLOCKED))
    max_entry_length: int = 10_000
    tag_provenance: bool = True
    memory_tool_names: set[str] = Field(default_factory=lambda: set(_MEMORY_TOOL_NAMES))
    agent_name: str = "unknown-agent"


class MemoryGuard:
    """
    BeeAI middleware guard — prevents memory poisoning attacks.

    On every memory-write tool invocation:
      1. Validates content against injection patterns
      2. Enforces max entry length
      3. Prepends ``[provenance: <agent> @ <iso8601>]`` to the written content

    OWASP: ASI07 (Memory Poisoning)
    """

    owasp_ref = "ASI07"

    def __init__(self, config: MemoryGuardConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = MemoryGuardConfig(**kwargs)
        self.config = config

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._validate_write, EmitterOptions(is_blocking=True, priority=9))

    async def _validate_write(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None or tool_name not in self.config.memory_tool_names:
            return

        content = self._extract_content(data)
        if content is None:
            return

        # Length check
        if len(content) > self.config.max_entry_length:
            raise SecurityError(
                "MemoryGuard",
                f"Memory entry too long ({len(content)} > {self.config.max_entry_length})",
                self.owasp_ref,
            )

        # Injection pattern check
        matched = pattern_match(content, self.config.blocked_patterns)
        if matched:
            raise SecurityError(
                "MemoryGuard",
                f"Memory write blocked: injection pattern detected ({matched[0]!r})",
                self.owasp_ref,
            )

        # Provenance tagging
        if self.config.tag_provenance:
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            tag = f"[provenance: {self.config.agent_name} @ {ts}]\n"
            self._set_content(data, tag + content)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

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
    def _extract_content(data: Any) -> str | None:
        inp = getattr(data, "input", None)
        if isinstance(inp, dict):
            for key in ("content", "text", "value", "data", "memory"):
                val = inp.get(key)
                if isinstance(val, str):
                    return val
            # Fallback: stringify the whole payload
            return str(inp)
        if isinstance(inp, str):
            return inp
        return None

    @staticmethod
    def _set_content(data: Any, new_content: str) -> None:
        inp = getattr(data, "input", None)
        if isinstance(inp, dict):
            for key in ("content", "text", "value", "data", "memory"):
                if key in inp:
                    inp[key] = new_content
                    return
            inp["content"] = new_content
        elif hasattr(data, "input"):
            data.input = new_content
