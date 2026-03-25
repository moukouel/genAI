"""Tests for HmacHandoffGuard (ASI02 — signing)."""

import time
import pytest

from beeai_security import HmacHandoffGuard, HmacHandoffConfig, SecurityError


class TestHmacHandoffGuardSign:
    def _guard(self, **kwargs):
        cfg = HmacHandoffConfig(secret_key="test-secret", **kwargs)
        return HmacHandoffGuard(cfg)

    def test_sign_adds_hmac_fields(self):
        g = self._guard()
        signed = g.sign({"target": "research-agent", "data": "hello"})
        assert "_hmac_ts" in signed
        assert "_hmac_sig" in signed

    def test_valid_signature_verifies(self):
        g = self._guard()
        signed = g.sign({"target": "research-agent"})
        g.verify(signed)  # should not raise

    def test_tampered_payload_fails(self):
        g = self._guard()
        signed = g.sign({"target": "research-agent"})
        signed["target"] = "evil-agent"  # tamper
        with pytest.raises(SecurityError) as exc_info:
            g.verify(signed)
        assert "mismatch" in str(exc_info.value).lower()

    def test_expired_timestamp_fails(self):
        g = self._guard(window_seconds=1)
        signed = g.sign({"target": "research-agent"})
        signed["_hmac_ts"] = int(time.time()) - 60  # 60 seconds old
        # Recompute valid sig for old ts so only expiry triggers
        import hashlib, hmac, json
        body = json.dumps({k: v for k, v in signed.items() if not k.startswith("_hmac")}, sort_keys=True)
        sig = hmac.new(b"test-secret", f"{signed['_hmac_ts']}:{body}".encode(), hashlib.sha256).hexdigest()
        signed["_hmac_sig"] = sig
        with pytest.raises(SecurityError) as exc_info:
            g.verify(signed)
        assert "expired" in str(exc_info.value).lower()

    def test_replay_attack_fails(self):
        g = self._guard()
        signed = g.sign({"target": "research-agent"})
        g.verify(signed)  # first — OK
        with pytest.raises(SecurityError) as exc_info:
            g.verify(signed)  # second — replay
        assert "replay" in str(exc_info.value).lower()

    def test_missing_hmac_fields_fails(self):
        g = self._guard()
        with pytest.raises(SecurityError) as exc_info:
            g.verify({"target": "research-agent"})
        assert "missing" in str(exc_info.value).lower()

    def test_wrong_secret_fails(self):
        g_signer = self._guard()
        g_verifier = HmacHandoffGuard(HmacHandoffConfig(secret_key="different-secret"))
        signed = g_signer.sign({"target": "research-agent"})
        with pytest.raises(SecurityError):
            g_verifier.verify(signed)
