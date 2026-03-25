"""
SystemPromptLeakageGuard — OWASP LLM07
========================================
Scans LLM outputs for fragments that reveal the system prompt and redacts
them before the response reaches the user.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError
from beeai_security._utils import extract_text_from_messages


_DEFAULT_PATTERNS: list[str] = [
    # Role/instruction preamble reveals
    r"(?i)you\s+are\s+(a|an|the)\s+\w[\w\s]{0,40}agent",
    r"(?i)(your\s+)?instructions\s+(are|is)\s*:",
    r"(?i)(your\s+)?system\s+prompt\s+(is|says|states)\s*:",
    r"(?i)as\s+instructed\s+(in|by)\s+(the\s+)?(system|prompt)",
    r"(?i)i\s+(was|have\s+been)\s+(instructed|told|programmed|designed)\s+to",
    # Explicit prompt echoing
    r"(?s)(?i)system\s*:\s*.{20,}",
    r"(?s)(?i)<\s*system\s*>.{5,}</\s*system\s*>",
    # Common prompt header patterns
    r"(?i)\[SYSTEM\]",
    r"(?i)\[INST\].*?\[/INST\]",
    r"(?i)<<SYS>>.*?<</SYS>>",
]


class SystemPromptLeakageConfig(BaseModel):
    protected_fragments: list[str] = Field(default_factory=list)
    """Exact strings to treat as confidential (literal, not regex)."""

    protected_patterns: list[str] = Field(
        default_factory=lambda: list(_DEFAULT_PATTERNS)
    )
    """Regex patterns that indicate system prompt exposure."""

    redaction_placeholder: str = "[REDACTED]"

    raise_on_detect: bool = False
    """
    When False (default) the output is redacted and execution continues.
    When True a SecurityError is raised instead (useful for audit pipelines).
    """


class SystemPromptLeakageGuard:
    """
    BeeAI middleware guard — redacts system prompt leakage from LLM outputs.

    Runs on the ``success`` event (after the LLM responds) and modifies
    ``data.output`` in-place to replace leaking fragments.

    OWASP: LLM07 (System Prompt Leakage)
    """

    owasp_ref = "LLM07"

    def __init__(self, config: SystemPromptLeakageConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            config = SystemPromptLeakageConfig(**kwargs)
        self.config = config
        self._compiled = [re.compile(p) for p in self.config.protected_patterns]

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("success", self._sanitize_output, EmitterOptions(priority=1))

    async def _sanitize_output(self, data: Any, meta: Any) -> None:
        output = getattr(data, "output", None)
        if output is None:
            return

        # Extract text representation
        if isinstance(output, str):
            text = output
        else:
            text = extract_text_from_messages(output)

        original = text
        text, found = self._redact(text)

        if found:
            if self.config.raise_on_detect:
                raise SecurityError(
                    "SystemPromptLeakageGuard",
                    f"System prompt leakage detected in output ({len(found)} pattern(s) matched)",
                    self.owasp_ref,
                )
            # Patch output back
            if isinstance(output, str):
                data.output = text
            elif hasattr(output, "text"):
                try:
                    output.text = text
                except AttributeError:
                    pass

    def _redact(self, text: str) -> tuple[str, list[str]]:
        """
        Apply redaction to *text*.
        Returns (redacted_text, list_of_matched_patterns).
        """
        matched: list[str] = []
        placeholder = self.config.redaction_placeholder

        # Exact fragment redaction
        for fragment in self.config.protected_fragments:
            if fragment in text:
                text = text.replace(fragment, placeholder)
                matched.append(fragment)

        # Pattern redaction
        for pat in self._compiled:
            new_text = pat.sub(placeholder, text)
            if new_text != text:
                matched.append(pat.pattern)
                text = new_text

        return text, matched

    def sanitize(self, text: str) -> str:
        """Synchronous helper for use outside BeeAI middleware."""
        redacted, _ = self._redact(text)
        return redacted
