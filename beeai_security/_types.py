"""
beeai_security._types
======================
Shared types, errors, and enumerations used across all security guards.
"""

from __future__ import annotations

from enum import Enum


class SecurityError(RuntimeError):
    """
    Raised by any security guard when a violation is detected.

    Attributes:
        guard:     Name of the guard that raised (e.g. "PromptInjectionGuard")
        reason:    Human-readable explanation of the violation
        owasp_ref: OWASP reference (e.g. "LLM01/ASI01")
    """

    def __init__(self, guard: str, reason: str, owasp_ref: str) -> None:
        self.guard = guard
        self.reason = reason
        self.owasp_ref = owasp_ref
        super().__init__(f"[{owasp_ref}] {guard}: {reason}")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"SecurityError(guard={self.guard!r}, "
            f"reason={self.reason!r}, "
            f"owasp_ref={self.owasp_ref!r})"
        )


class ActionVerdict(str, Enum):
    """Decision returned by guards that perform allow/deny checks."""
    ALLOW = "allow"
    BLOCK = "block"
    REDACT = "redact"
    SUSPEND = "suspend"
