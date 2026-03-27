from __future__ import annotations

import uuid
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# AgentMessage — AAIP v4.0 envelope
# ---------------------------------------------------------------------------

@dataclass
class AgentMessage:
    identity: dict                        # Immutable — set at edge, verified by signature
    delegation_chain: list = field(default_factory=list)   # Append-only + per-hop signed
    chain_meta: dict = field(default_factory=lambda: {     # Depth, visited, cumulative chain_sig
        "depth": 0,
        "max_depth": 8,
        "visited": [],
        "chain_sig": None,
    })
    payload: dict = field(default_factory=dict)            # Freely mutable — task data
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    version: str = "2.0"                 # Reject unrecognized versions in receive()


# ---------------------------------------------------------------------------
# Exception hierarchy
# ---------------------------------------------------------------------------

class ContractViolationError(Exception):
    """Base class for all AAIP contract violations."""

    def __init__(self, reason: str, severity: str = "HIGH") -> None:
        self.reason = reason
        self.severity = severity
        super().__init__(f"[{severity}] ContractViolation: {reason}")


class SignatureVerificationError(ContractViolationError):
    """Ed25519 envelope or hop_sig verification failure."""

    def __init__(self, reason: str = "signature_invalid") -> None:
        super().__init__(reason, severity="CRITICAL")


class ReplayDetectedError(ContractViolationError):
    """JTI already seen in Redis replay cache."""

    def __init__(self, jti: str) -> None:
        super().__init__(f"replay_detected jti={jti}", severity="CRITICAL")


class InjectionDetectedError(ContractViolationError):
    """Regex injection pattern matched in payload."""

    def __init__(self, pattern: str) -> None:
        super().__init__(f"injection_detected pattern={pattern}", severity="HIGH")


class TokenExpiredError(ContractViolationError):
    """identity.expires_at is in the past."""

    def __init__(self, expires_at: int | float) -> None:
        super().__init__(f"token_expired expires_at={expires_at}", severity="HIGH")


class AlgorithmMismatchError(ContractViolationError):
    """identity.alg does not equal 'EdDSA'."""

    def __init__(self, alg: str) -> None:
        super().__init__(f"alg_mismatch got={alg!r} expected='EdDSA'", severity="CRITICAL")


class ChainDepthExceededError(ContractViolationError):
    """chain_meta.depth >= MAX_CHAIN_DEPTH."""

    def __init__(self, depth: int) -> None:
        super().__init__(f"chain_depth_exceeded depth={depth}", severity="HIGH")


class CircularDelegationError(ContractViolationError):
    """Receiving agent's agent_id is already in chain_meta.visited."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(f"circular_delegation agent_id={agent_id}", severity="HIGH")


class TenantMismatchError(ContractViolationError):
    """identity.tenant_id does not match the agent's registered tenant."""

    def __init__(self, expected: str, got: str) -> None:
        super().__init__(
            f"tenant_mismatch expected={expected!r} got={got!r}", severity="CRITICAL"
        )
