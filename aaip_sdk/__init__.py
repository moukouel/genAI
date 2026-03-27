"""AAIP SDK — Agent-to-Agent Identity Propagation v4.0."""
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
from aaip_sdk.contract import AgentContractLayer
from aaip_sdk.registry import KeyRegistry, DictKeyRegistry
from aaip_sdk.crypto import (
    EXPECTED_ALG,
    IDENTITY_RESERVED_KEYS,
    MAX_CHAIN_DEPTH,
    SUPPORTED_VERSIONS,
)

__all__ = [
    # Core
    "AgentMessage",
    "AgentContractLayer",
    # Registry
    "KeyRegistry",
    "DictKeyRegistry",
    # Exceptions
    "ContractViolationError",
    "SignatureVerificationError",
    "ReplayDetectedError",
    "InjectionDetectedError",
    "TokenExpiredError",
    "AlgorithmMismatchError",
    "ChainDepthExceededError",
    "CircularDelegationError",
    "TenantMismatchError",
    # Constants
    "EXPECTED_ALG",
    "MAX_CHAIN_DEPTH",
    "IDENTITY_RESERVED_KEYS",
    "SUPPORTED_VERSIONS",
]
