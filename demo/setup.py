"""Key generation, Vault seeding, and AgentContractLayer wiring.

Call build() once at demo startup. Returns a DemoContext with everything
the agent nodes and scenario scripts need.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aaip_sdk.contract import AgentContractLayer, InMemoryTransport
from aaip_sdk.crypto import sign_identity
from aaip_sdk.models import AgentMessage

from demo import infra


@dataclass
class DemoContext:
    """All keying material and contract layers for the demo."""

    # Private keys (kept in memory only — never leave this process)
    priv_edge: Ed25519PrivateKey
    priv_orchestrator: Ed25519PrivateKey
    priv_fraud_checker: Ed25519PrivateKey
    priv_account_lookup: Ed25519PrivateKey

    # Contract layers (one per non-edge agent)
    orchestrator_layer: AgentContractLayer
    fraud_checker_layer: AgentContractLayer
    account_lookup_layer: AgentContractLayer

    # Transport handles (expose .last for inspection in tests/scenarios)
    transport_orchestrator: InMemoryTransport = field(default_factory=InMemoryTransport)
    transport_fraud_checker: InMemoryTransport = field(default_factory=InMemoryTransport)
    transport_account_lookup: InMemoryTransport = field(default_factory=InMemoryTransport)


def build() -> DemoContext:
    """Generate keys, seed Vault, wire all layers. Call once per demo run."""

    # 1. Health checks — abort early if Docker services aren't running
    infra.check_redis()
    infra.check_vault()

    # 2. Generate Ed25519 keypairs
    priv_edge = Ed25519PrivateKey.generate()
    priv_orchestrator = Ed25519PrivateKey.generate()
    priv_fraud_checker = Ed25519PrivateKey.generate()
    priv_account_lookup = Ed25519PrivateKey.generate()

    pub_keys = {
        "edge":            priv_edge.public_key(),
        "orchestrator":    priv_orchestrator.public_key(),
        "fraud_checker":   priv_fraud_checker.public_key(),
        "account_lookup":  priv_account_lookup.public_key(),
    }

    # 3. Seed all public keys into Vault
    infra.seed_vault_keys(pub_keys)

    # 4. Shared Redis client (JTI replay cache)
    redis_client = infra.make_redis()

    # 5. Transport instances
    transport_orchestrator = InMemoryTransport()
    transport_fraud_checker = InMemoryTransport()
    transport_account_lookup = InMemoryTransport()

    # 6. Build AgentContractLayer for each non-edge agent
    #    Each agent gets its own VaultKeyRegistry instance (separate key cache)
    orchestrator_layer = AgentContractLayer(
        agent_id="orchestrator",
        private_key=priv_orchestrator,
        key_registry=infra.make_vault_registry(),
        redis_client=redis_client,
        transport=transport_orchestrator,
        tenant_id=infra.TENANT_ID,
        scan_level="full",
    )

    fraud_checker_layer = AgentContractLayer(
        agent_id="fraud_checker",
        private_key=priv_fraud_checker,
        key_registry=infra.make_vault_registry(),
        redis_client=redis_client,
        transport=transport_fraud_checker,
        tenant_id=infra.TENANT_ID,
        scan_level="full",
    )

    account_lookup_layer = AgentContractLayer(
        agent_id="account_lookup",
        private_key=priv_account_lookup,
        key_registry=infra.make_vault_registry(),
        redis_client=redis_client,
        transport=transport_account_lookup,
        tenant_id=infra.TENANT_ID,
        scan_level="full",
    )

    return DemoContext(
        priv_edge=priv_edge,
        priv_orchestrator=priv_orchestrator,
        priv_fraud_checker=priv_fraud_checker,
        priv_account_lookup=priv_account_lookup,
        orchestrator_layer=orchestrator_layer,
        fraud_checker_layer=fraud_checker_layer,
        account_lookup_layer=account_lookup_layer,
        transport_orchestrator=transport_orchestrator,
        transport_fraud_checker=transport_fraud_checker,
        transport_account_lookup=transport_account_lookup,
    )


def mint_edge_message(
    ctx: DemoContext,
    user_id: str,
    transaction: dict,
) -> bytes:
    """Mint and sign a fresh AgentMessage at the edge (API gateway).

    Returns serialized bytes ready to feed into orchestrator_node.
    """
    now = int(time.time())
    msg = AgentMessage(
        identity={
            "user_id":     user_id,
            "tenant_id":   infra.TENANT_ID,
            "roles":       ["customer"],
            "scopes":      ["read:account", "initiate:payment"],
            "jti":         str(uuid.uuid4()),
            "issued_at":   now,
            "expires_at":  now + 3600,
        },
        payload=transaction,
    )
    sign_identity(msg, ctx.priv_edge)

    import json
    from dataclasses import asdict
    return json.dumps(asdict(msg)).encode("utf-8")
