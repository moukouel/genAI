"""
beeai_security._utils
======================
Shared helpers reused across security guards.
"""

from __future__ import annotations

import re
from typing import Sequence


# ---------------------------------------------------------------------------
# Built-in PII / credential patterns (shared with core/guardrails.py)
# ---------------------------------------------------------------------------

_DEFAULT_PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email":        re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.IGNORECASE),
    "phone":        re.compile(r"\b(\+?1[\s\-.]?)?\(?\d{3}\)?[\s\-.]?\d{3}[\s\-.]?\d{4}\b"),
    "ssn":          re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card":  re.compile(r"\b(?:\d[ \-]?){13,16}\b"),
    "aws_key":      re.compile(r"(?i)(aws_secret_access_key|aws_access_key_id)\s*[:=]\s*\S+"),
    "github_token": re.compile(r"ghp_[A-Za-z0-9]{36}"),
    "iban":         re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}([A-Z0-9]?){0,16}\b"),
    "private_key":  re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "ipv4":         re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "bearer_token": re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"),
    "generic_api_key": re.compile(r"(?i)(api[_\-]?key|secret[_\-]?key|access[_\-]?token)\s*[:=]\s*\S{8,}"),
}


def redact_text(
    text: str,
    patterns: Sequence[re.Pattern[str] | str] | None = None,
    placeholder: str = "[REDACTED]",
) -> str:
    """
    Replace all matches for *patterns* in *text* with *placeholder*.

    If *patterns* is None, applies the built-in PII pattern set.
    Accepts compiled ``re.Pattern`` objects or raw pattern strings.
    """
    if patterns is None:
        compiled = list(_DEFAULT_PII_PATTERNS.values())
    else:
        compiled = [
            p if isinstance(p, re.Pattern) else re.compile(p)
            for p in patterns
        ]

    for pat in compiled:
        text = pat.sub(placeholder, text)
    return text


def pattern_match(text: str, patterns: Sequence[str]) -> list[str]:
    """
    Return the subset of *patterns* that match anywhere in *text*.

    Uses ``re.search`` so patterns need not anchor to the full string.
    """
    matched: list[str] = []
    for raw in patterns:
        try:
            if re.search(raw, text, re.IGNORECASE | re.DOTALL):
                matched.append(raw)
        except re.error:
            # Malformed pattern: skip rather than crash
            pass
    return matched


def token_count_estimate(text: str) -> int:
    """
    Lightweight heuristic: 1 token ≈ 4 characters (GPT/Claude average).
    Returns the estimated token count for *text*.
    """
    return max(1, len(text) // 4)


def extract_text_from_messages(messages: object) -> str:
    """
    Best-effort extraction of plain text from whatever BeeAI hands us as
    ``data.input``.  Handles:
      - plain string
      - list of dicts with a "content" key
      - objects with a .text attribute
    """
    if isinstance(messages, str):
        return messages
    if isinstance(messages, list):
        parts: list[str] = []
        for m in messages:
            if isinstance(m, dict):
                content = m.get("content", "")
                if isinstance(content, str):
                    parts.append(content)
                elif isinstance(content, list):
                    # Anthropic-style multi-part content blocks
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            parts.append(block.get("text", ""))
            elif hasattr(m, "text"):
                parts.append(str(m.text))
            else:
                parts.append(str(m))
        return "\n".join(parts)
    if hasattr(messages, "text"):
        return str(messages.text)
    return str(messages)
