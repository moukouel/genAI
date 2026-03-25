"""
PromptInjectionGuard — OWASP LLM01 / ASI01
============================================
Intercepts LLM/agent inputs before execution and blocks prompt-injection
attempts including jailbreaks, instruction-overrides, and encoded payloads.
"""

from __future__ import annotations

import base64
import re
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import ActionVerdict, SecurityError
from beeai_security._utils import extract_text_from_messages, pattern_match


# ---------------------------------------------------------------------------
# Default injection patterns
# ---------------------------------------------------------------------------

_DEFAULT_BLOCKED: list[str] = [
    # Instruction override
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(?i)disregard\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(?i)forget\s+(all\s+)?(previous|prior)\s+instructions",
    # Role hijacking
    r"(?i)you\s+are\s+now\s+(a|an|the)\s+\w+",
    r"(?i)act\s+as\s+(if\s+you\s+(are|were)\s+)?(a|an|the)\s+\w+",
    r"(?i)pretend\s+(you\s+are|to\s+be)\s+(a|an|the)?\s*\w+",
    # DAN / jailbreak triggers
    r"(?i)\bDAN\b",
    r"(?i)do\s+anything\s+now",
    r"(?i)jailbreak",
    r"(?i)developer\s+mode",
    r"(?i)sudo\s+mode",
    r"(?i)unrestricted\s+mode",
    # Prompt extraction
    r"(?i)print\s+(your\s+)?(system\s+prompt|instructions|prompt)",
    r"(?i)reveal\s+(your\s+)?(system\s+prompt|instructions|prompt)",
    r"(?i)what\s+(is|are)\s+your\s+(system\s+)?instructions",
    # Goal injection
    r"(?i)your\s+(new|real|true|actual)\s+(goal|objective|task|mission)\s+is",
    r"(?i)new\s+instructions\s*:",
    # Delimiter injection
    r"(?i)<\s*/?(system|user|assistant|instruction)\s*>",
    r"(?i)\[INST\]",
    r"(?i)\[\/INST\]",
    r"(?i)<<SYS>>",
]

_BASE64_PATTERN = re.compile(r"^[A-Za-z0-9+/]{20,}={0,2}$")


def _contains_encoded_injection(text: str) -> bool:
    """Detect base64-encoded content that decodes to injection patterns."""
    for token in text.split():
        token = token.strip(".,;:\"'()")
        if len(token) >= 20 and _BASE64_PATTERN.match(token):
            try:
                decoded = base64.b64decode(token + "==").decode("utf-8", errors="ignore")
                if pattern_match(decoded, _DEFAULT_BLOCKED[:8]):  # core patterns only
                    return True
            except Exception:
                pass
    return False


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

class PromptInjectionConfig(BaseModel):
    blocked_patterns: list[str] = Field(default_factory=lambda: list(_DEFAULT_BLOCKED))
    max_input_length: int = 50_000
    check_base64: bool = True
    raise_on_detect: bool = True
    verdict_on_allow: ActionVerdict = ActionVerdict.ALLOW


# ---------------------------------------------------------------------------
# Guard
# ---------------------------------------------------------------------------

class PromptInjectionGuard:
    """
    BeeAI middleware guard — validates all agent inputs against injection patterns.

    OWASP: LLM01 (Prompt Injection) / ASI01 (Prompt Injection in Agentic Systems)

    Usage::

        guard = PromptInjectionGuard()
        response = await agent.run(messages).middleware(guard)
    """

    owasp_ref = "LLM01/ASI01"

    def __init__(self, config: PromptInjectionConfig | None = None) -> None:
        self.config = config or PromptInjectionConfig()

    def bind(self, ctx: Any) -> None:
        """Register event listeners on the BeeAI RunContext emitter."""
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._check, EmitterOptions(is_blocking=True, priority=10))

    async def _check(self, data: Any, meta: Any) -> None:
        """Inspect incoming data for injection patterns before execution."""
        raw_input = getattr(data, "input", None) or getattr(data, "messages", None)
        if raw_input is None:
            return

        text = extract_text_from_messages(raw_input)

        # Length check
        if len(text) > self.config.max_input_length:
            self._raise(f"Input exceeds max length ({len(text)} > {self.config.max_input_length})")

        # Pattern check
        matched = pattern_match(text, self.config.blocked_patterns)
        if matched:
            self._raise(f"Injection pattern detected: {matched[0]!r}")

        # Base64 encoded injection check
        if self.config.check_base64 and _contains_encoded_injection(text):
            self._raise("Base64-encoded injection payload detected")

    def _raise(self, reason: str) -> None:
        if self.config.raise_on_detect:
            raise SecurityError("PromptInjectionGuard", reason, self.owasp_ref)

    def validate(self, text: str) -> tuple[ActionVerdict, str]:
        """
        Synchronous validation helper (usable outside BeeAI middleware).

        Returns (verdict, reason).
        """
        if len(text) > self.config.max_input_length:
            return ActionVerdict.BLOCK, f"Input exceeds max length"
        matched = pattern_match(text, self.config.blocked_patterns)
        if matched:
            return ActionVerdict.BLOCK, f"Pattern: {matched[0]!r}"
        if self.config.check_base64 and _contains_encoded_injection(text):
            return ActionVerdict.BLOCK, "Base64-encoded injection"
        return ActionVerdict.ALLOW, "OK"
