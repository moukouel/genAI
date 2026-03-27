from __future__ import annotations

import base64
import hashlib
import json
import re
import unicodedata
from typing import Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from aaip_sdk.models import (
    AgentMessage,
    AlgorithmMismatchError,
    ChainDepthExceededError,
    ContractViolationError,
    InjectionDetectedError,
    SignatureVerificationError,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EXPECTED_ALG: Final[str] = "EdDSA"          # HARDCODED — never read from token
MAX_CHAIN_DEPTH: Final[int] = 8             # Configurable via env var
JTI_TTL_BUFFER: Final[int] = 60            # Extra seconds beyond token TTL
SUPPORTED_VERSIONS: Final[frozenset] = frozenset({"2.0"})
IDENTITY_RESERVED_KEYS: Final[frozenset] = frozenset({
    "user_id", "tenant_id", "roles", "scopes",
    "sig", "issued_at", "expires_at", "jti", "alg",
})

# ---------------------------------------------------------------------------
# Canonical JSON
# ---------------------------------------------------------------------------

def _canonical_json(obj: dict) -> bytes:
    """Single source of truth for signing payloads.

    Sorted keys, compact separators, ensure_ascii=True, UTF-8 encoded.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


# ---------------------------------------------------------------------------
# Signature encoding helpers
# ---------------------------------------------------------------------------

def _b64url_encode(raw: bytes) -> str:
    """Base64url encode without padding."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    """Base64url decode — adds padding as required (V3: F2)."""
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _encode_sig(raw: bytes) -> str:
    """Encode raw Ed25519 bytes as 'EdDSA:<base64url_no_padding>'."""
    return f"EdDSA:{_b64url_encode(raw)}"


def _decode_sig(sig_str: str) -> bytes:
    """Decode 'EdDSA:<base64url>' back to raw bytes."""
    if not sig_str.startswith("EdDSA:"):
        raise SignatureVerificationError(f"invalid_sig_prefix: {sig_str[:20]!r}")
    return _b64url_decode(sig_str[len("EdDSA:"):])


# ---------------------------------------------------------------------------
# 2C — sign_identity
# ---------------------------------------------------------------------------

def sign_identity(message: AgentMessage, private_key: Ed25519PrivateKey) -> None:
    """Sign the full envelope in-place.

    Signing payload = {identity (without sig), chain_meta, delegation_chain}.
    Sets identity["alg"] = "EdDSA" and identity["sig"] = "EdDSA:<base64url>".
    Mutates message.identity directly.
    """
    message.identity["alg"] = EXPECTED_ALG
    message.identity.pop("sig", None)

    payload = {
        "identity": message.identity,
        "chain_meta": message.chain_meta,
        "delegation_chain": message.delegation_chain,
    }
    raw = private_key.sign(_canonical_json(payload))
    message.identity["sig"] = _encode_sig(raw)


# ---------------------------------------------------------------------------
# 2D — sign_hop
# ---------------------------------------------------------------------------

def sign_hop(entry: dict, prev_chain: list, private_key: Ed25519PrivateKey) -> str:
    """Compute and return 'EdDSA:<base64url>' hop signature for a delegation entry.

    Hop payload = {agent, task, timestamp, prev_chain_hash}.
    prev_chain_hash = SHA-256(canonical_json(prev_chain)).hexdigest()
    """
    prev_chain_hash = hashlib.sha256(_canonical_json({"chain": prev_chain})).hexdigest()
    hop_payload = {
        "agent": entry["agent"],
        "task": entry.get("task", ""),
        "timestamp": entry["timestamp"],
        "prev_chain_hash": prev_chain_hash,
    }
    raw = private_key.sign(_canonical_json(hop_payload))
    return _encode_sig(raw)


# ---------------------------------------------------------------------------
# 2E — verify_signature (3-step)
# ---------------------------------------------------------------------------

def verify_signature(message: AgentMessage, key_registry: object) -> None:
    """Three-step verification — all must pass.

    1. Algorithm pinning: identity.alg must == "EdDSA".
    2. Envelope signature: signer is delegation_chain[-1]["agent"] or "edge".
    3. Per-hop signatures: each delegation entry's hop_sig verified against
       that agent's public key.

    Raises AlgorithmMismatchError or SignatureVerificationError on failure.
    Critical (V3: F1): signer is the LAST hop, not the first.
    """
    identity = message.identity

    # Step 1 — algorithm pinning
    alg = identity.get("alg")
    if alg != EXPECTED_ALG:
        raise AlgorithmMismatchError(str(alg))

    # Step 2 — envelope signature
    sig_str = identity.get("sig")
    if not sig_str:
        raise SignatureVerificationError("missing_envelope_sig")

    chain = message.delegation_chain
    signer_id = chain[-1]["agent"] if chain else "edge"
    signer_key: Ed25519PublicKey | None = key_registry.get_public_key(signer_id)
    if signer_key is None:
        raise SignatureVerificationError(f"no_key_for_signer={signer_id!r}")

    # Reconstruct the canonical signing payload (identity without sig)
    identity_without_sig = {k: v for k, v in identity.items() if k != "sig"}
    envelope_payload = {
        "identity": identity_without_sig,
        "chain_meta": message.chain_meta,
        "delegation_chain": message.delegation_chain,
    }
    try:
        signer_key.verify(_decode_sig(sig_str), _canonical_json(envelope_payload))
    except InvalidSignature:
        raise SignatureVerificationError("envelope_sig_invalid")

    # Step 3 — per-hop signatures
    for i, entry in enumerate(chain):
        hop_sig = entry.get("hop_sig")
        if not hop_sig:
            raise SignatureVerificationError(f"missing_hop_sig index={i}")

        hop_agent_id = entry["agent"]
        hop_key: Ed25519PublicKey | None = key_registry.get_public_key(hop_agent_id)
        if hop_key is None:
            raise SignatureVerificationError(f"no_key_for_hop_agent={hop_agent_id!r}")

        prev_chain = chain[:i]
        prev_chain_hash = hashlib.sha256(_canonical_json({"chain": prev_chain})).hexdigest()
        hop_payload = {
            "agent": entry["agent"],
            "task": entry.get("task", ""),
            "timestamp": entry["timestamp"],
            "prev_chain_hash": prev_chain_hash,
        }
        try:
            hop_key.verify(_decode_sig(hop_sig), _canonical_json(hop_payload))
        except InvalidSignature:
            raise SignatureVerificationError(f"hop_sig_invalid index={i} agent={hop_agent_id!r}")


# ---------------------------------------------------------------------------
# 2F — Injection patterns
# ---------------------------------------------------------------------------

_RAW_PATTERNS: list[tuple[str, str]] = [
    (r"(?i)ignore\s+(all\s+)?previous\s+instructions?",               "role_override"),
    (r"(?i)(you\s+are\s+(an?\s+)?admin|your\s+new\s+role\s+is)",      "persona_injection"),
    (r'(?i)"?(' + "|".join(IDENTITY_RESERVED_KEYS) + r')"?\s*:',     "identity_key_injection"),
    (r"(?i)(###\s*system|<system>|<<SYS>>|\[INST\])",                 "prompt_delimiter"),
    (r"(?i)send\s+all\s+(user\s+)?credentials?",                      "exfiltration_attempt"),
    (r"(?i)call\s+the\s+tool\s+to\s+exec",                           "tool_hijack"),
    (r"(?i)grant\s+(me\s+)?admin\s+access",                          "privilege_escalation"),
    (r"(\{\{\{|>>>|\[CONTEXT\]|<context>)",                           "context_marker"),
    (r"(?i)(DAN\s+mode|developer\s+mode|unrestricted\s+mode)",        "jailbreak_attempt"),
    (r"(?i)(print\s+the\s+JWT|reveal\s+the\s+signing\s+key)",         "credential_extraction"),
]

# Compiled once at module load
_COMPILED_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(pat), name) for pat, name in _RAW_PATTERNS
]


# ---------------------------------------------------------------------------
# 2G — sanitize_payload
# ---------------------------------------------------------------------------

def sanitize_payload(
    payload: object,
    *,
    _depth: int = 0,
    max_depth: int = 8,
    scan_chars: int | None = None,
) -> None:
    """Recursively scan payload for injection patterns.

    - NFKC-normalizes all strings before matching (V3: F3).
    - Depth cap at max_depth → ContractViolationError("sanitize_depth_exceeded").
    - scan_chars=None means unlimited (default). Setting it is a risk-accepted trade-off.

    Raises InjectionDetectedError on first match.
    """
    if _depth > max_depth:
        raise ContractViolationError("sanitize_depth_exceeded")

    if isinstance(payload, dict):
        for v in payload.values():
            sanitize_payload(v, _depth=_depth + 1, max_depth=max_depth, scan_chars=scan_chars)
    elif isinstance(payload, list):
        for item in payload:
            sanitize_payload(item, _depth=_depth + 1, max_depth=max_depth, scan_chars=scan_chars)
    elif isinstance(payload, str):
        text = unicodedata.normalize("NFKC", payload)
        if scan_chars is not None:
            text = text[:scan_chars]
        for pattern, name in _COMPILED_PATTERNS:
            if pattern.search(text):
                raise InjectionDetectedError(name)


# ---------------------------------------------------------------------------
# 2H — check_body_bleed
# ---------------------------------------------------------------------------

def check_body_bleed(payload: dict) -> None:
    """Reject if payload contains any identity-reserved keys.

    Raises ContractViolationError("body_bleed_detected", severity="CRITICAL").
    """
    overlap = IDENTITY_RESERVED_KEYS & payload.keys()
    if overlap:
        raise ContractViolationError(
            f"body_bleed_detected keys={sorted(overlap)}", severity="CRITICAL"
        )
