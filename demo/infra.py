"""Infrastructure wiring — health checks, Vault key seeding, client factories.

Connects to the services defined in infrastructure/docker-compose.yaml:
  Redis:  localhost:6379  (maxmemory-policy noeviction)
  Vault:  localhost:8200  (dev mode, root token = "root")
"""
from __future__ import annotations

import sys

import hvac
import redis as redis_lib
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from aaip_sdk.registry import VaultKeyRegistry

VAULT_URL = "http://localhost:8200"
VAULT_TOKEN = "root"
REDIS_HOST = "localhost"
REDIS_PORT = 6379
TENANT_ID = "acme-bank"


# ---------------------------------------------------------------------------
# Health checks
# ---------------------------------------------------------------------------

def check_redis() -> None:
    """Ping Redis — abort with a clear message if unreachable."""
    try:
        r = redis_lib.Redis(host=REDIS_HOST, port=REDIS_PORT)
        r.ping()
    except Exception as exc:
        print(
            f"\n  [ERROR] Cannot connect to Redis at {REDIS_HOST}:{REDIS_PORT}\n"
            f"  Start infrastructure first:\n\n"
            f"    docker compose -f infrastructure/docker-compose.yaml up -d\n\n"
            f"  Detail: {exc}\n"
        )
        sys.exit(1)


def check_vault() -> None:
    """Check Vault authentication — abort with a clear message if unreachable."""
    try:
        client = hvac.Client(url=VAULT_URL, token=VAULT_TOKEN)
        if not client.is_authenticated():
            raise RuntimeError("Vault returned unauthenticated")
        # Ensure the KV v2 secrets engine is enabled at "secret/"
        mounts = client.sys.list_mounted_secrets_engines()
        if "secret/" not in mounts:
            client.sys.enable_secrets_engine(backend_type="kv", path="secret", options={"version": "2"})
    except Exception as exc:
        print(
            f"\n  [ERROR] Cannot connect to Vault at {VAULT_URL}\n"
            f"  Start infrastructure first:\n\n"
            f"    docker compose -f infrastructure/docker-compose.yaml up -d\n\n"
            f"  Detail: {exc}\n"
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Vault key seeding
# ---------------------------------------------------------------------------

def seed_vault_keys(keys: dict[str, Ed25519PublicKey]) -> None:
    """Write each agent's public key into Vault KV v2.

    Path: secret/tenants/{TENANT_ID}/agents/{agent_id}/signing_key
    Data: {"public_key_current": "<PEM>", "public_key": "<PEM>"}
    """
    client = hvac.Client(url=VAULT_URL, token=VAULT_TOKEN)
    for agent_id, pub_key in keys.items():
        pem = pub_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
        path = f"tenants/{TENANT_ID}/agents/{agent_id}/signing_key"
        client.secrets.kv.v2.create_or_update_secret(
            path=path,
            secret={"public_key_current": pem, "public_key": pem},
        )


# ---------------------------------------------------------------------------
# Client factories
# ---------------------------------------------------------------------------

def make_redis() -> redis_lib.Redis:
    """Return a real Redis client connected to the Docker container."""
    return redis_lib.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=False)


def make_vault_registry() -> VaultKeyRegistry:
    """Return a VaultKeyRegistry backed by the Docker Vault container."""
    return VaultKeyRegistry(
        tenant_id=TENANT_ID,
        vault_url=VAULT_URL,
        vault_token=VAULT_TOKEN,
        cache_ttl_secs=60,
    )
