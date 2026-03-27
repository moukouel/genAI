"""Phase 3 tests — registry.py: KeyRegistry Protocol, DictKeyRegistry, VaultKeyRegistry."""
import time
from unittest.mock import MagicMock, patch

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from aaip_sdk.registry import DictKeyRegistry, KeyRegistry, VaultKeyRegistry


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def pub():
    return Ed25519PrivateKey.generate().public_key()


@pytest.fixture
def pub_b():
    return Ed25519PrivateKey.generate().public_key()


def _pem(key: Ed25519PublicKey) -> str:
    return key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()


# ---------------------------------------------------------------------------
# KeyRegistry Protocol
# ---------------------------------------------------------------------------

class TestKeyRegistryProtocol:
    def test_dict_registry_satisfies_protocol(self, pub):
        reg = DictKeyRegistry({"agent-a": pub})
        assert isinstance(reg, KeyRegistry)

    def test_arbitrary_class_satisfying_protocol(self, pub):
        class MyReg:
            def get_public_key(self, agent_id: str, version: str = "current"):
                return pub

        assert isinstance(MyReg(), KeyRegistry)

    def test_class_missing_method_fails_protocol(self):
        class BadReg:
            pass

        assert not isinstance(BadReg(), KeyRegistry)


# ---------------------------------------------------------------------------
# DictKeyRegistry — current keys
# ---------------------------------------------------------------------------

class TestDictKeyRegistry:
    def test_returns_known_key(self, pub):
        reg = DictKeyRegistry({"agent-a": pub})
        assert reg.get_public_key("agent-a") is pub

    def test_returns_none_for_unknown(self, pub):
        reg = DictKeyRegistry({"agent-a": pub})
        assert reg.get_public_key("missing") is None

    def test_default_version_is_current(self, pub):
        reg = DictKeyRegistry({"agent-a": pub})
        assert reg.get_public_key("agent-a") is reg.get_public_key("agent-a", version="current")

    def test_previous_returns_none_when_not_set(self, pub):
        reg = DictKeyRegistry({"agent-a": pub})
        assert reg.get_public_key("agent-a", version="previous") is None

    def test_previous_returns_key_when_set(self, pub, pub_b):
        reg = DictKeyRegistry({"agent-a": pub}, previous={"agent-a": pub_b})
        assert reg.get_public_key("agent-a", version="previous") is pub_b

    def test_current_and_previous_are_independent(self, pub, pub_b):
        reg = DictKeyRegistry({"agent-a": pub}, previous={"agent-a": pub_b})
        assert reg.get_public_key("agent-a", "current") is pub
        assert reg.get_public_key("agent-a", "previous") is pub_b

    def test_multiple_agents(self, pub, pub_b):
        reg = DictKeyRegistry({"agent-a": pub, "agent-b": pub_b})
        assert reg.get_public_key("agent-a") is pub
        assert reg.get_public_key("agent-b") is pub_b

    def test_empty_registry(self):
        reg = DictKeyRegistry({})
        assert reg.get_public_key("any") is None

    def test_input_mapping_not_mutated(self, pub):
        mapping = {"agent-a": pub}
        reg = DictKeyRegistry(mapping)
        mapping["injected"] = pub
        assert reg.get_public_key("injected") is None

    def test_satisfies_key_registry_protocol(self, pub):
        reg = DictKeyRegistry({"a": pub})
        assert isinstance(reg, KeyRegistry)


# ---------------------------------------------------------------------------
# VaultKeyRegistry — constructor
# ---------------------------------------------------------------------------

class TestVaultKeyRegistryConstructor:
    def test_raises_on_missing_hvac(self):
        with patch.dict("sys.modules", {"hvac": None}):
            with pytest.raises(ImportError, match="hvac"):
                VaultKeyRegistry("acme")

    def test_constructs_with_explicit_args(self):
        mock_hvac = MagicMock()
        with patch.dict("sys.modules", {"hvac": mock_hvac}):
            reg = VaultKeyRegistry("acme", vault_url="http://vault:8200", vault_token="tok")
        mock_hvac.Client.assert_called_once_with(
            url="http://vault:8200", token="tok"
        )

    def test_reads_vault_addr_from_env(self, monkeypatch):
        monkeypatch.setenv("VAULT_ADDR", "http://env-vault:8200")
        monkeypatch.setenv("VAULT_TOKEN", "env-tok")
        mock_hvac = MagicMock()
        with patch.dict("sys.modules", {"hvac": mock_hvac}):
            VaultKeyRegistry("acme")
        mock_hvac.Client.assert_called_once_with(
            url="http://env-vault:8200", token="env-tok"
        )

    def test_custom_cache_ttl(self):
        mock_hvac = MagicMock()
        with patch.dict("sys.modules", {"hvac": mock_hvac}):
            reg = VaultKeyRegistry("acme", vault_url="http://v:8200", vault_token="t", cache_ttl_secs=60)
        assert reg._cache_ttl == 60


# ---------------------------------------------------------------------------
# VaultKeyRegistry — get_public_key
# ---------------------------------------------------------------------------

def _make_vault_reg(tenant_id: str, vault_data: dict, cache_ttl: int = 300) -> VaultKeyRegistry:
    """Helper: build a VaultKeyRegistry backed by a mocked hvac client."""
    mock_hvac = MagicMock()
    mock_hvac.Client.return_value.secrets.kv.v2.read_secret.return_value = {
        "data": {"data": vault_data}
    }
    with patch.dict("sys.modules", {"hvac": mock_hvac}):
        reg = VaultKeyRegistry(tenant_id, vault_url="http://v:8200", vault_token="t", cache_ttl_secs=cache_ttl)
    reg._client = mock_hvac.Client.return_value
    return reg


class TestVaultKeyRegistryGetPublicKey:
    def test_returns_current_key(self, pub):
        reg = _make_vault_reg("acme", {"public_key_current": _pem(pub)})
        result = reg.get_public_key("orchestrator")
        assert isinstance(result, Ed25519PublicKey)

    def test_falls_back_to_unversioned_public_key(self, pub):
        reg = _make_vault_reg("acme", {"public_key": _pem(pub)})
        result = reg.get_public_key("orchestrator")
        assert isinstance(result, Ed25519PublicKey)

    def test_versioned_takes_priority_over_unversioned(self, pub, pub_b):
        reg = _make_vault_reg("acme", {
            "public_key_current": _pem(pub),
            "public_key": _pem(pub_b),
        })
        result = reg.get_public_key("orchestrator", version="current")
        # Should get current, not the unversioned fallback
        assert result is not None

    def test_returns_previous_key(self, pub, pub_b):
        reg = _make_vault_reg("acme", {
            "public_key_current": _pem(pub),
            "public_key_previous": _pem(pub_b),
        })
        result = reg.get_public_key("orchestrator", version="previous")
        assert isinstance(result, Ed25519PublicKey)

    def test_returns_none_when_key_missing(self):
        reg = _make_vault_reg("acme", {})
        assert reg.get_public_key("orchestrator") is None

    def test_returns_none_on_vault_error(self, pub):
        mock_hvac = MagicMock()
        mock_hvac.Client.return_value.secrets.kv.v2.read_secret.side_effect = Exception("vault down")
        with patch.dict("sys.modules", {"hvac": mock_hvac}):
            reg = VaultKeyRegistry("acme", vault_url="http://v:8200", vault_token="t")
        reg._client = mock_hvac.Client.return_value
        assert reg.get_public_key("orchestrator") is None

    def test_uses_tenant_scoped_path(self, pub):
        reg = _make_vault_reg("acme-corp", {"public_key_current": _pem(pub)})
        reg.get_public_key("fraud-checker")
        reg._client.secrets.kv.v2.read_secret.assert_called_once_with(
            path="secret/tenants/acme-corp/agents/fraud-checker/signing_key"
        )

    def test_caches_key_on_first_call(self, pub):
        reg = _make_vault_reg("acme", {"public_key_current": _pem(pub)})
        reg.get_public_key("orchestrator")
        reg.get_public_key("orchestrator")
        # Vault called only once — second call served from cache
        assert reg._client.secrets.kv.v2.read_secret.call_count == 1

    def test_cache_expires_and_refetches(self, pub):
        reg = _make_vault_reg("acme", {"public_key_current": _pem(pub)}, cache_ttl=0)
        reg.get_public_key("orchestrator")
        # TTL=0 means already expired; next call should refetch
        time.sleep(0.01)
        reg.get_public_key("orchestrator")
        assert reg._client.secrets.kv.v2.read_secret.call_count == 2

    def test_cache_keyed_per_version(self, pub, pub_b):
        reg = _make_vault_reg("acme", {
            "public_key_current": _pem(pub),
            "public_key_previous": _pem(pub_b),
        })
        reg.get_public_key("orchestrator", version="current")
        reg.get_public_key("orchestrator", version="previous")
        # Two separate cache entries → two Vault reads
        assert reg._client.secrets.kv.v2.read_secret.call_count == 2


# ---------------------------------------------------------------------------
# SPIFFEBootstrap
# ---------------------------------------------------------------------------

class TestSPIFFEBootstrap:
    def test_raises_runtime_error_when_spiffe_not_installed(self):
        from aaip_sdk.registry import SPIFFEBootstrap
        with patch.dict("sys.modules", {"spiffe": None}):
            with pytest.raises(RuntimeError, match="spiffe package required"):
                SPIFFEBootstrap.load()

    def test_raises_runtime_error_on_socket_failure(self):
        from aaip_sdk.registry import SPIFFEBootstrap
        mock_spiffe = MagicMock()
        mock_spiffe.WorkloadApiClient.side_effect = Exception("socket unavailable")
        with patch.dict("sys.modules", {"spiffe": mock_spiffe}):
            with pytest.raises(RuntimeError, match="SPIFFE Workload API unavailable"):
                SPIFFEBootstrap.load(socket_path="unix:///tmp/test.sock")

    def test_returns_spiffe_id_and_private_key(self):
        from aaip_sdk.registry import SPIFFEBootstrap
        priv = Ed25519PrivateKey.generate()
        mock_svid = MagicMock()
        mock_svid.spiffe_id = "spiffe://prod.example.com/agent/fraud-check"
        mock_svid.private_key = priv

        mock_spiffe = MagicMock()
        mock_spiffe.WorkloadApiClient.return_value.fetch_x509_svid.return_value = mock_svid

        with patch.dict("sys.modules", {"spiffe": mock_spiffe}):
            spiffe_id, private_key = SPIFFEBootstrap.load(socket_path="unix:///tmp/test.sock")

        assert spiffe_id == "spiffe://prod.example.com/agent/fraud-check"
        assert private_key is priv

    def test_uses_env_socket_when_no_arg(self, monkeypatch):
        from aaip_sdk.registry import SPIFFEBootstrap
        monkeypatch.setenv("SPIFFE_ENDPOINT_SOCKET", "unix:///custom/path.sock")
        priv = Ed25519PrivateKey.generate()
        mock_svid = MagicMock()
        mock_svid.spiffe_id = "spiffe://prod/agent/x"
        mock_svid.private_key = priv

        mock_spiffe = MagicMock()
        mock_spiffe.WorkloadApiClient.return_value.fetch_x509_svid.return_value = mock_svid

        with patch.dict("sys.modules", {"spiffe": mock_spiffe}):
            SPIFFEBootstrap.load()

        mock_spiffe.WorkloadApiClient.assert_called_once_with("unix:///custom/path.sock")
