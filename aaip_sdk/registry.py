from __future__ import annotations

import os
import time
from typing import Protocol, runtime_checkable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_public_key,
)


# ---------------------------------------------------------------------------
# 3A — KeyRegistry Protocol
# ---------------------------------------------------------------------------

@runtime_checkable
class KeyRegistry(Protocol):
    """Any key store (Vault, in-memory dict, KMS) must satisfy this protocol."""

    def get_public_key(
        self, agent_id: str, version: str = "current"
    ) -> Ed25519PublicKey | None: ...


# ---------------------------------------------------------------------------
# 3B — DictKeyRegistry (testing)
# ---------------------------------------------------------------------------

class DictKeyRegistry:
    """In-memory key registry for unit tests.

    Maps agent_id -> Ed25519PublicKey.  Supports an optional secondary mapping
    for the dual-key rotation window (version="previous").
    """

    def __init__(
        self,
        mapping: dict[str, Ed25519PublicKey],
        previous: dict[str, Ed25519PublicKey] | None = None,
    ) -> None:
        self._current = dict(mapping)
        self._previous = dict(previous) if previous else {}

    def get_public_key(
        self, agent_id: str, version: str = "current"
    ) -> Ed25519PublicKey | None:
        if version == "previous":
            return self._previous.get(agent_id)
        return self._current.get(agent_id)


# ---------------------------------------------------------------------------
# 3C — VaultKeyRegistry (production)
# ---------------------------------------------------------------------------

class VaultKeyRegistry:
    """Resolves agent_id → Ed25519PublicKey from HashiCorp Vault.

    Key path: secret/tenants/{tenant_id}/agents/{agent_id}/signing_key
    Caches public keys with configurable TTL (default 300 s).
    Supports dual-key verification window during key rotation:
      - version="current"  → reads public_key_current (falls back to public_key)
      - version="previous" → reads public_key_previous (for in-flight rotation)
    """

    def __init__(
        self,
        tenant_id: str,
        vault_url: str | None = None,
        vault_token: str | None = None,
        cache_ttl_secs: int = 300,
    ) -> None:
        try:
            import hvac  # optional production dependency
        except ImportError as exc:
            raise ImportError(
                "hvac is required for VaultKeyRegistry: pip install hvac"
            ) from exc

        self._tenant_id = tenant_id
        self._cache_ttl = cache_ttl_secs
        self._cache: dict[tuple[str, str], tuple[Ed25519PublicKey, float]] = {}
        self._client = hvac.Client(
            url=vault_url or os.environ.get("VAULT_ADDR", "http://127.0.0.1:8200"),
            token=vault_token or os.environ.get("VAULT_TOKEN"),
        )

    def get_public_key(
        self, agent_id: str, version: str = "current"
    ) -> Ed25519PublicKey | None:
        cache_key = (agent_id, version)
        now = time.time()

        # Serve from cache if still valid
        if cache_key in self._cache:
            key, expiry = self._cache[cache_key]
            if expiry > now:
                return key
            del self._cache[cache_key]

        try:
            path = f"tenants/{self._tenant_id}/agents/{agent_id}/signing_key"
            res = self._client.secrets.kv.v2.read_secret(path=path)
            data: dict = res["data"]["data"]

            # Dual-key window: prefer versioned field, fall back to unversioned
            pem_str: str | None = data.get(f"public_key_{version}") or data.get("public_key")
            if pem_str is None:
                return None

            key = load_pem_public_key(pem_str.encode())
            if not isinstance(key, Ed25519PublicKey):
                return None

            self._cache[cache_key] = (key, now + self._cache_ttl)
            return key
        except Exception:
            return None


# ---------------------------------------------------------------------------
# 3D — SPIFFEBootstrap
# ---------------------------------------------------------------------------

class SPIFFEBootstrap:
    """Utilities for bootstrapping AgentContractLayer from the SPIFFE Workload API.

    agent_id  = the SVID's spiffe_id URI
                (e.g. "spiffe://prod.example.com/agent/fraud-check")
    private_key = SVID's Ed25519 private key

    Usage (called from AgentContractLayer.from_spiffe):
        spiffe_id, private_key = SPIFFEBootstrap.load()
    """

    @staticmethod
    def load(
        socket_path: str | None = None,
    ) -> tuple[str, object]:
        """Load agent identity from the SPIFFE Workload API socket.

        Returns (spiffe_id: str, private_key: Ed25519PrivateKey).
        Raises RuntimeError if the spiffe package is not installed or the
        socket is unreachable.
        """
        try:
            from spiffe import SpiffeId, WorkloadApiClient  # type: ignore[import]
        except ImportError as exc:
            raise RuntimeError(
                "spiffe package required: pip install spiffe"
            ) from exc

        path = socket_path or os.environ.get(
            "SPIFFE_ENDPOINT_SOCKET", "unix:///tmp/agent.sock"
        )
        try:
            client = WorkloadApiClient(path)
            svid = client.fetch_x509_svid()
            spiffe_id: str = str(svid.spiffe_id)
            private_key = svid.private_key
            return spiffe_id, private_key
        except Exception as exc:
            raise RuntimeError(f"SPIFFE Workload API unavailable: {exc}") from exc
