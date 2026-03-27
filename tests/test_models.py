"""Phase 1 tests — models.py: AgentMessage dataclass + exception hierarchy."""
import uuid

import pytest

from aaip_sdk.models import (
    AgentMessage,
    AlgorithmMismatchError,
    ChainDepthExceededError,
    CircularDelegationError,
    ContractViolationError,
    InjectionDetectedError,
    ReplayDetectedError,
    SignatureVerificationError,
    TenantMismatchError,
    TokenExpiredError,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def minimal_identity():
    return {"user_id": "u_abc123", "tenant_id": "acme-corp"}


@pytest.fixture
def message(minimal_identity):
    return AgentMessage(identity=minimal_identity)


# ---------------------------------------------------------------------------
# AgentMessage — field defaults
# ---------------------------------------------------------------------------

class TestAgentMessageDefaults:
    def test_version_is_2_0(self, message):
        assert message.version == "2.0"

    def test_delegation_chain_default_empty(self, message):
        assert message.delegation_chain == []

    def test_payload_default_empty(self, message):
        assert message.payload == {}

    def test_chain_meta_default_structure(self, message):
        assert message.chain_meta == {
            "depth": 0,
            "max_depth": 8,
            "visited": [],
            "chain_sig": None,
        }

    def test_trace_id_is_valid_uuid(self, message):
        parsed = uuid.UUID(message.trace_id)
        assert str(parsed) == message.trace_id

    def test_request_id_is_valid_uuid(self, message):
        parsed = uuid.UUID(message.request_id)
        assert str(parsed) == message.request_id

    def test_trace_id_and_request_id_are_unique(self, message):
        assert message.trace_id != message.request_id

    def test_two_instances_have_different_trace_ids(self, minimal_identity):
        m1 = AgentMessage(identity=minimal_identity)
        m2 = AgentMessage(identity=minimal_identity)
        assert m1.trace_id != m2.trace_id

    def test_identity_is_stored(self, minimal_identity, message):
        assert message.identity == minimal_identity


class TestAgentMessageCustomValues:
    def test_custom_payload(self, minimal_identity):
        m = AgentMessage(identity=minimal_identity, payload={"amount": 100})
        assert m.payload["amount"] == 100

    def test_custom_delegation_chain(self, minimal_identity):
        chain = [{"agent": "orchestrator", "task": "fraud_check"}]
        m = AgentMessage(identity=minimal_identity, delegation_chain=chain)
        assert m.delegation_chain == chain

    def test_custom_chain_meta(self, minimal_identity):
        meta = {"depth": 2, "max_depth": 8, "visited": ["a", "b"], "chain_sig": "sig"}
        m = AgentMessage(identity=minimal_identity, chain_meta=meta)
        assert m.chain_meta["depth"] == 2

    def test_custom_version(self, minimal_identity):
        m = AgentMessage(identity=minimal_identity, version="3.0")
        assert m.version == "3.0"

    def test_custom_trace_and_request_ids(self, minimal_identity):
        tid, rid = str(uuid.uuid4()), str(uuid.uuid4())
        m = AgentMessage(identity=minimal_identity, trace_id=tid, request_id=rid)
        assert m.trace_id == tid
        assert m.request_id == rid

    def test_chain_meta_defaults_are_independent_across_instances(self, minimal_identity):
        """Mutable default must not be shared between instances."""
        m1 = AgentMessage(identity=minimal_identity)
        m2 = AgentMessage(identity=minimal_identity)
        m1.chain_meta["visited"].append("agent-a")
        assert m2.chain_meta["visited"] == []

    def test_delegation_chain_defaults_are_independent(self, minimal_identity):
        m1 = AgentMessage(identity=minimal_identity)
        m2 = AgentMessage(identity=minimal_identity)
        m1.delegation_chain.append({"agent": "x"})
        assert m2.delegation_chain == []


# ---------------------------------------------------------------------------
# ContractViolationError — base class
# ---------------------------------------------------------------------------

class TestContractViolationError:
    def test_is_exception(self):
        assert issubclass(ContractViolationError, Exception)

    def test_default_severity_is_high(self):
        e = ContractViolationError("something_went_wrong")
        assert e.severity == "HIGH"

    def test_custom_severity(self):
        e = ContractViolationError("bad_thing", severity="CRITICAL")
        assert e.severity == "CRITICAL"

    def test_reason_stored(self):
        e = ContractViolationError("bad_thing")
        assert e.reason == "bad_thing"

    def test_str_format(self):
        e = ContractViolationError("bad_thing", severity="HIGH")
        assert str(e) == "[HIGH] ContractViolation: bad_thing"

    def test_can_be_raised_and_caught(self):
        with pytest.raises(ContractViolationError):
            raise ContractViolationError("test")


# ---------------------------------------------------------------------------
# SignatureVerificationError
# ---------------------------------------------------------------------------

class TestSignatureVerificationError:
    def test_is_contract_violation(self):
        assert issubclass(SignatureVerificationError, ContractViolationError)

    def test_severity_is_critical(self):
        assert SignatureVerificationError().severity == "CRITICAL"

    def test_default_reason(self):
        e = SignatureVerificationError()
        assert "signature_invalid" in str(e)

    def test_custom_reason(self):
        e = SignatureVerificationError("hop_sig_mismatch")
        assert "hop_sig_mismatch" in str(e)

    def test_str_contains_critical(self):
        assert "[CRITICAL]" in str(SignatureVerificationError())


# ---------------------------------------------------------------------------
# ReplayDetectedError
# ---------------------------------------------------------------------------

class TestReplayDetectedError:
    def test_is_contract_violation(self):
        assert issubclass(ReplayDetectedError, ContractViolationError)

    def test_severity_is_critical(self):
        assert ReplayDetectedError("jti-xyz").severity == "CRITICAL"

    def test_jti_in_message(self):
        e = ReplayDetectedError("550e8400-dead-beef")
        assert "550e8400-dead-beef" in str(e)

    def test_str_format(self):
        e = ReplayDetectedError("jti-1")
        assert "[CRITICAL]" in str(e)
        assert "replay_detected" in str(e)


# ---------------------------------------------------------------------------
# InjectionDetectedError
# ---------------------------------------------------------------------------

class TestInjectionDetectedError:
    def test_is_contract_violation(self):
        assert issubclass(InjectionDetectedError, ContractViolationError)

    def test_severity_is_high(self):
        assert InjectionDetectedError("role_override").severity == "HIGH"

    def test_pattern_in_message(self):
        e = InjectionDetectedError("persona_injection")
        assert "persona_injection" in str(e)

    def test_str_format(self):
        e = InjectionDetectedError("role_override")
        assert "[HIGH]" in str(e)
        assert "injection_detected" in str(e)


# ---------------------------------------------------------------------------
# TokenExpiredError
# ---------------------------------------------------------------------------

class TestTokenExpiredError:
    def test_is_contract_violation(self):
        assert issubclass(TokenExpiredError, ContractViolationError)

    def test_severity_is_high(self):
        assert TokenExpiredError(1234567890).severity == "HIGH"

    def test_expires_at_in_message(self):
        e = TokenExpiredError(1711400000)
        assert "1711400000" in str(e)

    def test_str_format(self):
        e = TokenExpiredError(0)
        assert "[HIGH]" in str(e)
        assert "token_expired" in str(e)


# ---------------------------------------------------------------------------
# AlgorithmMismatchError
# ---------------------------------------------------------------------------

class TestAlgorithmMismatchError:
    def test_is_contract_violation(self):
        assert issubclass(AlgorithmMismatchError, ContractViolationError)

    def test_severity_is_critical(self):
        assert AlgorithmMismatchError("none").severity == "CRITICAL"

    def test_bad_alg_in_message(self):
        e = AlgorithmMismatchError("HS256")
        assert "HS256" in str(e)

    def test_expected_alg_in_message(self):
        e = AlgorithmMismatchError("none")
        assert "EdDSA" in str(e)

    def test_str_format(self):
        e = AlgorithmMismatchError("none")
        assert "[CRITICAL]" in str(e)
        assert "alg_mismatch" in str(e)


# ---------------------------------------------------------------------------
# ChainDepthExceededError
# ---------------------------------------------------------------------------

class TestChainDepthExceededError:
    def test_is_contract_violation(self):
        assert issubclass(ChainDepthExceededError, ContractViolationError)

    def test_severity_is_high(self):
        assert ChainDepthExceededError(8).severity == "HIGH"

    def test_depth_in_message(self):
        e = ChainDepthExceededError(8)
        assert "8" in str(e)

    def test_str_format(self):
        e = ChainDepthExceededError(8)
        assert "[HIGH]" in str(e)
        assert "chain_depth_exceeded" in str(e)


# ---------------------------------------------------------------------------
# CircularDelegationError
# ---------------------------------------------------------------------------

class TestCircularDelegationError:
    def test_is_contract_violation(self):
        assert issubclass(CircularDelegationError, ContractViolationError)

    def test_severity_is_high(self):
        assert CircularDelegationError("orchestrator").severity == "HIGH"

    def test_agent_id_in_message(self):
        e = CircularDelegationError("fraud-checker")
        assert "fraud-checker" in str(e)

    def test_str_format(self):
        e = CircularDelegationError("agent-x")
        assert "[HIGH]" in str(e)
        assert "circular_delegation" in str(e)


# ---------------------------------------------------------------------------
# TenantMismatchError
# ---------------------------------------------------------------------------

class TestTenantMismatchError:
    def test_is_contract_violation(self):
        assert issubclass(TenantMismatchError, ContractViolationError)

    def test_severity_is_critical(self):
        assert TenantMismatchError("acme", "evil-corp").severity == "CRITICAL"

    def test_both_tenants_in_message(self):
        e = TenantMismatchError("acme", "evil-corp")
        assert "acme" in str(e)
        assert "evil-corp" in str(e)

    def test_str_format(self):
        e = TenantMismatchError("acme", "evil")
        assert "[CRITICAL]" in str(e)
        assert "tenant_mismatch" in str(e)


# ---------------------------------------------------------------------------
# Exception hierarchy — all subclass ContractViolationError
# ---------------------------------------------------------------------------

class TestExceptionHierarchy:
    @pytest.mark.parametrize("exc_cls,args", [
        (SignatureVerificationError, ()),
        (ReplayDetectedError, ("jti-1",)),
        (InjectionDetectedError, ("role_override",)),
        (TokenExpiredError, (0,)),
        (AlgorithmMismatchError, ("none",)),
        (ChainDepthExceededError, (8,)),
        (CircularDelegationError, ("agent-a",)),
        (TenantMismatchError, ("acme", "evil")),
    ])
    def test_all_inherit_contract_violation_error(self, exc_cls, args):
        e = exc_cls(*args)
        assert isinstance(e, ContractViolationError)

    @pytest.mark.parametrize("exc_cls,args", [
        (SignatureVerificationError, ()),
        (ReplayDetectedError, ("jti-1",)),
        (InjectionDetectedError, ("role_override",)),
        (TokenExpiredError, (0,)),
        (AlgorithmMismatchError, ("none",)),
        (ChainDepthExceededError, (8,)),
        (CircularDelegationError, ("agent-a",)),
        (TenantMismatchError, ("acme", "evil")),
    ])
    def test_all_catchable_as_exception(self, exc_cls, args):
        with pytest.raises(Exception):
            raise exc_cls(*args)

    @pytest.mark.parametrize("exc_cls,args,expected_severity", [
        (SignatureVerificationError, (), "CRITICAL"),
        (ReplayDetectedError, ("jti",), "CRITICAL"),
        (AlgorithmMismatchError, ("none",), "CRITICAL"),
        (TenantMismatchError, ("a", "b"), "CRITICAL"),
        (InjectionDetectedError, ("p",), "HIGH"),
        (TokenExpiredError, (0,), "HIGH"),
        (ChainDepthExceededError, (8,), "HIGH"),
        (CircularDelegationError, ("x",), "HIGH"),
    ])
    def test_severity_values(self, exc_cls, args, expected_severity):
        assert exc_cls(*args).severity == expected_severity
