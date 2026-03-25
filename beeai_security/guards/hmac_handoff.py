"""
HmacHandoffGuard — OWASP ASI02
================================
Signs outbound HandoffTool payloads with HMAC-SHA256 and verifies inbound
signatures, including timestamp-windowed replay prevention.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from beeai_security._types import SecurityError


class HmacHandoffConfig(BaseModel):
    secret_key: str = Field(default="")
    """Shared HMAC secret.  Falls back to env HANDOFF_HMAC_SECRET if empty."""

    window_seconds: int = 30
    """Max age (seconds) of a valid timestamp in the signed payload."""

    nonce_store_size: int = 1_000
    """How many recent nonces to remember for replay detection."""

    handoff_tool_names: set[str] = Field(
        default_factory=lambda: {"handoff", "HandoffTool", "hand_off"}
    )

    sign_outbound: bool = True
    """Attach HMAC signature to outbound payloads."""

    verify_inbound: bool = True
    """Verify HMAC signature on inbound payloads (when _hmac_sig is present)."""


class HmacHandoffGuard:
    """
    BeeAI middleware guard — HMAC-signed HandoffTool payloads + replay prevention.

    Outbound (start event, before execution):
      - Injects ``_hmac_ts`` (unix timestamp) and ``_hmac_sig`` (hex HMAC) into payload.

    Inbound verification:
      - When a payload already carries ``_hmac_sig``, verifies it.
      - Rejects expired timestamps (outside ``window_seconds``).
      - Rejects replayed nonces (``_hmac_ts:target`` pairs).

    OWASP: ASI02 (Trust Exploitation in Multi-Agent Systems)
    """

    owasp_ref = "ASI02"

    def __init__(self, config: HmacHandoffConfig | None = None) -> None:
        self.config = config or HmacHandoffConfig()
        self._secret = (
            self.config.secret_key
            or os.getenv("HANDOFF_HMAC_SECRET", "")
        ).encode()
        self._nonces: deque[str] = deque(maxlen=self.config.nonce_store_size)

    @classmethod
    def from_env(cls) -> "HmacHandoffGuard":
        """Construct from HANDOFF_HMAC_SECRET environment variable."""
        return cls(HmacHandoffConfig(secret_key=os.getenv("HANDOFF_HMAC_SECRET", "")))

    def bind(self, ctx: Any) -> None:
        from beeai_framework.emitter.types import EmitterOptions  # type: ignore[import]
        ctx.emitter.on("start", self._process, EmitterOptions(is_blocking=True, priority=8))

    async def _process(self, data: Any, meta: Any) -> None:
        tool_name = self._resolve_tool_name(data)
        if tool_name is None:
            return
        if not any(hn.lower() in tool_name.lower() for hn in self.config.handoff_tool_names):
            return

        payload = self._get_payload(data)
        if payload is None:
            return

        if isinstance(payload, dict) and "_hmac_sig" in payload:
            # Inbound — verify
            if self.config.verify_inbound:
                self._verify(payload)
        else:
            # Outbound — sign
            if self.config.sign_outbound and self._secret:
                signed = self._sign(payload)
                self._set_payload(data, signed)

    # ------------------------------------------------------------------
    # Signing
    # ------------------------------------------------------------------

    def _sign(self, payload: Any) -> dict:
        """Return *payload* (as dict) augmented with HMAC timestamp + sig."""
        if not isinstance(payload, dict):
            payload = {"data": str(payload)}
        ts = int(time.time())
        body = json.dumps({k: v for k, v in payload.items()
                           if not k.startswith("_hmac")}, sort_keys=True)
        sig = hmac.new(self._secret, f"{ts}:{body}".encode(), hashlib.sha256).hexdigest()
        return {**payload, "_hmac_ts": ts, "_hmac_sig": sig}

    def sign(self, payload: dict) -> dict:
        """Public signing helper (sync, for testing)."""
        return self._sign(payload)

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------

    def _verify(self, payload: dict) -> None:
        sig = payload.get("_hmac_sig")
        ts = payload.get("_hmac_ts")

        if not sig or ts is None:
            raise SecurityError(
                "HmacHandoffGuard",
                "Handoff payload missing HMAC fields (_hmac_ts / _hmac_sig)",
                self.owasp_ref,
            )

        # Timestamp window
        age = abs(time.time() - int(ts))
        if age > self.config.window_seconds:
            raise SecurityError(
                "HmacHandoffGuard",
                f"Handoff payload timestamp expired (age={age:.1f}s, window={self.config.window_seconds}s)",
                self.owasp_ref,
            )

        # Replay check
        nonce_key = f"{ts}:{sig[:16]}"
        if nonce_key in self._nonces:
            raise SecurityError(
                "HmacHandoffGuard",
                "Handoff payload replay detected (nonce already seen)",
                self.owasp_ref,
            )

        # Signature verification
        body = json.dumps(
            {k: v for k, v in payload.items() if not k.startswith("_hmac")},
            sort_keys=True,
        )
        expected = hmac.new(self._secret, f"{ts}:{body}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise SecurityError(
                "HmacHandoffGuard",
                "Handoff HMAC signature mismatch",
                self.owasp_ref,
            )

        self._nonces.append(nonce_key)

    def verify(self, payload: dict) -> None:
        """Public verification helper (sync, for testing)."""
        self._verify(payload)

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
    def _get_payload(data: Any) -> Any:
        return getattr(data, "input", None) or getattr(data, "tool_input", None)

    @staticmethod
    def _set_payload(data: Any, payload: Any) -> None:
        if hasattr(data, "input"):
            data.input = payload
        elif hasattr(data, "tool_input"):
            data.tool_input = payload
