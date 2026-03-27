from __future__ import annotations

import json
import time
from dataclasses import asdict

from aaip_sdk.crypto import (
    EXPECTED_ALG,
    MAX_CHAIN_DEPTH,
    JTI_TTL_BUFFER,
    SUPPORTED_VERSIONS,
    check_body_bleed,
    sanitize_payload,
    sign_hop,
    sign_identity,
    verify_signature,
)
from aaip_sdk.models import (
    AgentMessage,
    ChainDepthExceededError,
    CircularDelegationError,
    ContractViolationError,
    ReplayDetectedError,
    TenantMismatchError,
    TokenExpiredError,
)
from aaip_sdk.registry import KeyRegistry


# ---------------------------------------------------------------------------
# Transport protocol
# ---------------------------------------------------------------------------

class Transport:
    """Minimal interface — any object with send(bytes) satisfies this."""

    def send(self, data: bytes) -> None:  # pragma: no cover
        raise NotImplementedError


class InMemoryTransport(Transport):
    """Testing transport — stores the last serialised message in .last."""

    def __init__(self) -> None:
        self.last: bytes | None = None
        self.sent: list[bytes] = []

    def send(self, data: bytes) -> None:
        self.last = data
        self.sent.append(data)


# ---------------------------------------------------------------------------
# AgentContractLayer
# ---------------------------------------------------------------------------

class AgentContractLayer:
    """Thin contract layer wrapping every send() and receive() operation.

    All security enforcement lives here; agents never communicate directly.
    """

    def __init__(
        self,
        agent_id: str,
        private_key: object,                 # Ed25519PrivateKey
        key_registry: KeyRegistry,
        redis_client: object,                # redis.Redis (or fakeredis)
        transport: Transport,
        scan_level: str = "full",            # "minimal" | "standard" | "full"
        tenant_id: str | None = None,
        scan_chars: int | None = None,       # None = unlimited
    ) -> None:
        self._agent_id = agent_id
        self._private_key = private_key
        self._registry = key_registry
        self._redis = redis_client
        self._transport = transport
        self._scan_level = scan_level
        self._tenant_id = tenant_id
        self._scan_chars = scan_chars

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send(self, message: AgentMessage, task: str) -> bytes:
        """5-step send pipeline — mutates message in-place, returns serialised bytes.

        1. check_body_bleed   — reject if payload contains identity-reserved keys
        2. check_chain_limits — reject if depth >= MAX_CHAIN_DEPTH or cycle
        3. append_delegation  — add hop entry with hop_sig, update chain_meta
        4. sign_identity      — re-sign full envelope
        5. serialize + send   — serialise and dispatch via transport
        """
        self._check_body_bleed(message)
        self._check_chain_limits_send(message)
        self._append_delegation(message, task)
        sign_identity(message, self._private_key)
        raw = self._serialize(message)
        self._transport.send(raw)
        return raw

    def receive(self, raw: bytes) -> AgentMessage:
        """10-step receive pipeline — short-circuits on first failure.

        0. check_version      — reject unrecognised schema versions
        1. check_alg          — algorithm pinning (EdDSA only)
        2. verify_signature   — Ed25519 envelope + per-hop signatures
        3. check_jti          — Redis SET NX replay prevention
        4. check_expiry       — reject expired tokens
        5. check_chain_limits — depth + loop detection
        6. check_tenant       — tenant_id must match agent's registered tenant
        7. check_body_bleed   — payload must not contain identity-reserved keys
        8. sanitize_payload   — injection scan (skipped when scan_level="minimal")
        """
        message = self._deserialize(raw)
        self._check_version(message)
        self._check_alg(message)
        verify_signature(message, self._registry)
        self._check_jti(message)
        self._check_expiry(message)
        self._check_chain_limits_receive(message)
        self._check_tenant(message)
        self._check_body_bleed(message)
        self._sanitize(message)
        return message

    # ------------------------------------------------------------------
    # SPIFFE bootstrap classmethod (wires from_spiffe → AgentContractLayer)
    # ------------------------------------------------------------------

    @classmethod
    def from_spiffe(
        cls,
        key_registry: KeyRegistry,
        redis_client: object,
        transport: Transport,
        *,
        socket_path: str | None = None,
        **kwargs,
    ) -> "AgentContractLayer":
        from aaip_sdk.registry import SPIFFEBootstrap
        agent_id, private_key = SPIFFEBootstrap.load(socket_path=socket_path)
        return cls(
            agent_id=agent_id,
            private_key=private_key,
            key_registry=key_registry,
            redis_client=redis_client,
            transport=transport,
            **kwargs,
        )

    # ------------------------------------------------------------------
    # Send-side helpers
    # ------------------------------------------------------------------

    def _check_body_bleed(self, message: AgentMessage) -> None:
        check_body_bleed(message.payload)

    def _check_chain_limits_send(self, message: AgentMessage) -> None:
        depth = message.chain_meta.get("depth", 0)
        if depth >= MAX_CHAIN_DEPTH:
            raise ChainDepthExceededError(depth)
        visited = message.chain_meta.get("visited", [])
        if self._agent_id in visited:
            raise CircularDelegationError(self._agent_id)

    def _append_delegation(self, message: AgentMessage, task: str) -> None:
        prev_chain = list(message.delegation_chain)
        entry: dict = {
            "agent": self._agent_id,
            "task": task,
            "timestamp": int(time.time()),
        }
        entry["hop_sig"] = sign_hop(entry, prev_chain, self._private_key)
        message.delegation_chain.append(entry)
        message.chain_meta["depth"] = message.chain_meta.get("depth", 0) + 1
        visited = list(message.chain_meta.get("visited", []))
        visited.append(self._agent_id)
        message.chain_meta["visited"] = visited

    # ------------------------------------------------------------------
    # Receive-side helpers
    # ------------------------------------------------------------------

    def _check_version(self, message: AgentMessage) -> None:
        if message.version not in SUPPORTED_VERSIONS:
            raise ContractViolationError(
                f"unsupported_version={message.version!r}", severity="HIGH"
            )

    def _check_alg(self, message: AgentMessage) -> None:
        from aaip_sdk.models import AlgorithmMismatchError
        alg = message.identity.get("alg")
        if alg != EXPECTED_ALG:
            raise AlgorithmMismatchError(str(alg))

    def _check_jti(self, message: AgentMessage) -> None:
        jti = message.identity.get("jti")
        if not jti:
            raise ContractViolationError("jti_missing", severity="CRITICAL")
        tenant_id = message.identity.get("tenant_id", "default")
        cache_key = f"{tenant_id}:jti:{jti}"
        expires_at = message.identity.get("expires_at", 0)
        ttl = max(int(expires_at - time.time()) + JTI_TTL_BUFFER, 60)
        is_new = self._redis.set(cache_key, "1", ex=ttl, nx=True)
        if not is_new:
            raise ReplayDetectedError(jti)

    def _check_expiry(self, message: AgentMessage) -> None:
        expires_at = message.identity.get("expires_at", 0)
        if time.time() > expires_at:
            raise TokenExpiredError(expires_at)

    def _check_chain_limits_receive(self, message: AgentMessage) -> None:
        depth = message.chain_meta.get("depth", 0)
        if depth >= MAX_CHAIN_DEPTH:
            raise ChainDepthExceededError(depth)
        visited = message.chain_meta.get("visited", [])
        if self._agent_id in visited:
            raise CircularDelegationError(self._agent_id)

    def _check_tenant(self, message: AgentMessage) -> None:
        if self._tenant_id is None:
            return
        msg_tenant = message.identity.get("tenant_id")
        if msg_tenant != self._tenant_id:
            raise TenantMismatchError(self._tenant_id, str(msg_tenant))

    def _sanitize(self, message: AgentMessage) -> None:
        if self._scan_level == "minimal":
            return
        sanitize_payload(
            message.payload,
            scan_chars=self._scan_chars,
        )

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def _serialize(self, message: AgentMessage) -> bytes:
        return json.dumps(asdict(message), sort_keys=False).encode("utf-8")

    def _deserialize(self, raw: bytes) -> AgentMessage:
        data = json.loads(raw.decode("utf-8"))
        return AgentMessage(**data)
