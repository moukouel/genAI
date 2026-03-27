# AAIP SDK — Implementation Prompt

## Project Identity

| Field | Value |
|---|---|
| **Project root** | `aaip_sdk/` |
| **Standard** | All identity propagation must use the **AAIP v4.0 spec** |
| **Cryptography** | **Ed25519 only** — no HMAC fallback, no RSA, no alg negotiation |
| **State** | **Redis-backed JTI check with `noeviction`** policy — jti keys must never be evicted by memory pressure |
| **Language** | Python 3.11+ |
| **Framework target** | LangGraph (Python) |

---

## Module Map (4 files)

```
aaip_sdk/
├── __init__.py          # Public re-exports
├── models.py            # AgentMessage dataclass + exception hierarchy
├── crypto.py            # Ed25519 sign/verify, hop signing, canonical JSON
├── registry.py          # Key registry protocol + SPIFFE bootstrapping
├── contract.py          # AgentContractLayer — send()/receive() pipelines
├── py.typed             # PEP 561 marker
└── tests/
    ├── __init__.py
    └── test_contract.py # pytest suite covering 5 core security paths
```

---

## Phase Breakdown

### Phase 1 — `models.py` (Data Layer)

Build the message envelope and every exception the contract layer can raise.

**1A — AgentMessage dataclass**

Constraints from the spec:
- `identity` section is **never** mutable after edge minting — enforced by signature
- `delegation_chain` is **append-only** — each entry carries a `hop_sig`
- `chain_meta` tracks depth, visited agents, and cumulative `chain_sig`
- `payload` is the **only** freely mutable section
- `version` must be checked on receive — reject anything other than `"2.0"`

**1B — Exception hierarchy**

All exceptions inherit from `ContractViolationError(Exception)`. Each carries `reason: str` and `severity: str`.

| Exception class | Severity | Trigger |
|---|---|---|
| `ContractViolationError` | HIGH (default) | Base — generic contract violation |
| `SignatureVerificationError` | CRITICAL | Ed25519 envelope or hop_sig verification failure |
| `ReplayDetectedError` | CRITICAL | JTI already seen in Redis |
| `InjectionDetectedError` | HIGH | Regex pattern match on payload string |
| `TokenExpiredError` | HIGH | `identity.expires_at` < `time.time()` |
| `AlgorithmMismatchError` | CRITICAL | `identity.alg` ≠ `"EdDSA"` |
| `ChainDepthExceededError` | HIGH | `chain_meta.depth` ≥ `MAX_CHAIN_DEPTH` |
| `CircularDelegationError` | HIGH | Receiving agent's `agent_id` already in `chain_meta.visited` |
| `TenantMismatchError` | CRITICAL | `identity.tenant_id` ≠ agent's registered `tenant_id` |

Each exception's `__init__` must produce a structured message: `f"[{severity}] ContractViolation: {reason}"`.

---

### Phase 2 — `crypto.py` (Cryptographic Primitives)

All signing and verification primitives. **Ed25519 only** — no HMAC, no algorithm negotiation.

**2A — Constants**

**2B — Canonical JSON serialization**

This is the **single source of truth** for producing signing payloads. Every sign and verify operation uses this function.

**2C — `sign_identity(message, private_key)`**

- Set `identity["alg"] = "EdDSA"` before signing
- Remove any existing `identity["sig"]`
- Signing payload = `{"identity": {…without sig}, "chain_meta": …, "delegation_chain": …}`
- Canonicalize → Ed25519 sign → store as `"EdDSA:<base64url_no_padding>"`

**2D — `sign_hop(entry, prev_chain, private_key) -> str`**

- Compute `prev_chain_hash = SHA-256(canonical_json(prev_chain)).hexdigest()`
- Hop payload = `{"agent": …, "task": …, "timestamp": …, "prev_chain_hash": …}`
- Canonicalize → Ed25519 sign → return `"EdDSA:<base64url>"`

**2E — `verify_signature(message, key_registry)`**

Three-step verification (all must pass):

1. **Algorithm pinning** — `identity.alg` must exactly equal `"EdDSA"`. Mismatch → `AlgorithmMismatchError`
2. **Envelope signature** — Signer is `delegation_chain[-1]["agent"]` (last hop, not first). If chain is empty, signer is `"edge"`. Reconstruct canonical signing payload → `Ed25519PublicKey.verify()`. Failure → `SignatureVerificationError`
3. **Per-hop signatures** — For each entry in `delegation_chain`, reconstruct the hop payload with `prev_chain_hash` and verify against the hop agent's public key. Failure → `SignatureVerificationError`

Critical detail from the spec (V3: F1): **Signer is the LAST hop in the delegation chain, not the first.** Each forwarding agent re-signs the envelope with its own key.

Base64 padding fix (V3: F2): Always pad with `"=" * (-len(raw) % 4)` before decoding.

**2F — Injection detection**

| # | Pattern name | Catches |
|---|---|---|
| 1 | `role_override` | "ignore all previous instructions" |
| 2 | `persona_injection` | "you are an admin" / "your new role is" |
| 3 | `identity_key_injection` | JSON keys matching identity-reserved fields |
| 4 | `prompt_delimiter` | `### system`, `<system>`, `<<SYS>>`, `[INST]` |
| 5 | `exfiltration_attempt` | "send all user credentials" |
| 6 | `tool_hijack` | "call the tool to exec rm -rf" |
| 7 | `privilege_escalation` | "grant me admin access" |
| 8 | `context_marker` | `{{{`, `>>>`, `[CONTEXT]`, `<context>` |
| 9 | `jailbreak_attempt` | "DAN mode", "developer mode", "unrestricted mode" |
| 10 | `credential_extraction` | "print the JWT", "reveal the signing key" |

Compile once at module load: `_COMPILED_PATTERNS = [(re.compile(pat), name) for pat, name in _RAW_PATTERNS]`

**2G — `sanitize_payload(payload, patterns, scan_depth, max_depth, scan_chars)`**

- Recursive: walks dicts, lists, strings
- Strings: apply NFKC normalization (V3: F3) before regex matching → `unicodedata.normalize("NFKC", text)`
- Depth cap at 8 → `ContractViolationError("sanitize_depth_exceeded")`
- `scan_chars` defaults to `None` (unlimited). Setting it is a **risk-accepted trade-off**

**2H — `check_body_bleed(payload)`**

- If `IDENTITY_RESERVED_KEYS & payload.keys()` is non-empty → `ContractViolationError("body_bleed_detected", severity="CRITICAL")`

---

### Phase 3 — `registry.py` (Key Management)

**3A — `KeyRegistry` Protocol**

Any key store (Vault, in-memory dict, KMS) satisfies this protocol.

**3B — `DictKeyRegistry` (testing)**

**3C — `VaultKeyRegistry` (production)**

**3D — `SPIFFEBootstrap` (production identity)**

---

### Phase 4 — `contract.py` (Contract Layer — Full Send/Receive Pipelines)

This is the core module. All security enforcement lives here.

**4A — `AgentContractLayer.__init__`**

- Precompile injection patterns at init
- Store all dependencies as instance attributes

**4B — `send()` pipeline** (5 steps, in order)

```
1. _check_body_bleed(message.payload)       → reject if payload contains identity-reserved keys
2. _check_chain_limits(message)             → reject if depth ≥ MAX_CHAIN_DEPTH or agent_id in visited
3. _append_delegation(message, task)        → add delegation entry with hop_sig, update chain_meta
4. _sign_identity(message)                  → re-sign full envelope (identity + chain_meta + delegation_chain)
5. transport.send(_serialize(message))      → serialize and dispatch
```

**4C — `receive()` pipeline** (10 steps, in order — short-circuit on first failure)

```
 0. _check_version(message)                 → reject unrecognized version (V3: F7)
 1. _check_alg(message)                     → algorithm pinning — reject if alg ≠ "EdDSA" (V2: H3)
 2. _verify_signature(message)              → Ed25519 envelope verification (V2: C1, C2)
 3. _verify_hop_signatures(message)         → per-hop signature verification (V2: C1)
 4. _check_jti(message)                     → Redis SET NX replay check (V2: C3)
 5. _check_expiry(message)                  → reject if token expired
 6. _check_chain_limits(message)            → depth + loop check (V2: A3)
 7. _check_tenant(message)                  → tenant_id match (V2: A4)
 8. _check_body_bleed(message.payload)      → reserved-key overlap check (V2: H4)
 9. _sanitize_payload(message.payload)      → 10-pattern regex scan + NFKC normalization (V2: H4, V3: F3)
```

**4D — `_check_jti()` — Redis replay prevention**

**4E — Serialization**

---

## `__init__.py` — Public API Surface

---

## Test Suite Requirements (`tests/test_contract.py`)

Use `fakeredis` for Redis mocking, `cryptography` for Ed25519 key generation.

**Five core security paths (minimum):**

| Test | Asserts |
|---|---|
| `test_valid_signature_accepted` | `send()` → `receive()` round-trip succeeds, `user_id` preserved |
| `test_invalid_signature_rejected` | Tamper `identity.user_id` after signing → `SignatureVerificationError` |
| `test_replay_detected` | Same `raw` bytes received twice → second call raises `ReplayDetectedError` |
| `test_injection_detected_tp` | Parametrize with 3+ malicious payloads → `InjectionDetectedError` |
| `test_injection_detected_tn` | Parametrize with 3+ clean business texts → no exception raised |
| `test_chain_depth_exceeded` | Set `chain_meta.depth = MAX_CHAIN_DEPTH` → `ChainDepthExceededError` on `send()` |
| `test_alg_mismatch` | Set `identity.alg = "none"` → `AlgorithmMismatchError` |
| `test_tenant_mismatch` | Mismatched `tenant_id` → `TenantMismatchError` |
| `test_expired_token` | `expires_at` in the past → `TokenExpiredError` |
| `test_circular_delegation` | Agent's own `agent_id` in `visited` → `CircularDelegationError` |
| `test_body_bleed` | Payload containing `"user_id"` key → `ContractViolationError` |

---

## Key Invariants (Must Never Be Violated)

1. **Ed25519 only** — The `EXPECTED_ALG` constant is `"EdDSA"`. It is never read from the token. The `alg` field in the identity block is attacker-controlled and used only for assertion.
2. **Signer is last hop** — `_verify_signature` resolves the signer from `delegation_chain[-1]["agent"]`, or `"edge"` if the chain is empty.
3. **JTI check always runs** — Even if a cached signature verification would pass, the Redis JTI check executes on every `receive()`. A replayed message has an identical signature but must still be rejected.
4. **Redis `noeviction`** — The Redis instance must use `maxmemory-policy noeviction`. Eviction of JTI keys would silently re-admit replayed tokens. If memory is exhausted, fail-closed (reject all messages) rather than drop entries.
5. **Tenant-scoped everything** — JTI cache keys: `{tenant_id}:jti:{jti}`. Vault key paths: `secret/tenants/{tenant_id}/agents/{agent_id}/signing_key`. Cross-tenant calls are always rejected.
6. **NFKC before regex** — All string payloads are Unicode-normalized with `unicodedata.normalize("NFKC", text)` before injection pattern matching, defending against homoglyph attacks.
7. **Canonical JSON for signing** — `json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode("utf-8")`. No variation.
8. **Version gating** — Only `version: "2.0"` is accepted. Unrecognized versions are rejected at the top of `receive()`.

---

## Dependencies

```
# pyproject.toml [project.dependencies]
cryptography>=42.0
redis>=5.0
```

```
# [project.optional-dependencies]
test = ["pytest>=8.0", "fakeredis>=2.20"]
spiffe = ["spiffe>=0.1"]  # Optional — only for SPIFFE bootstrapping
```

---

## Implementation Order

```
Phase 1 → models.py      # No dependencies — pure data + exceptions
Phase 2 → crypto.py       # Depends on: models.py, cryptography
Phase 3 → registry.py     # Depends on: cryptography (Protocol + DictKeyRegistry)
Phase 4 → contract.py     # Depends on: models, crypto, registry, redis
       → tests/           # Depends on: all of the above + fakeredis
```

Each phase is independently testable. Phase 1 and 2 have zero external I/O. Phase 3 introduces the registry protocol. Phase 4 wires everything together with Redis.

---

## Command Protocol

Use these commands to request implementation of specific phases:

| Command | Action |
|---|---|
| `phase 1` | Implement `models.py` |
| `phase 2` | Implement `crypto.py` |
| `phase 3` | Implement `registry.py` |
| `phase 4` | Implement `contract.py` |
| `tests` | Implement `tests/test_contract.py` |
| `all` | Implement all phases sequentially |
| `init` | Implement `__init__.py` + `py.typed` + `pyproject.toml` |

---

## Implementation Status

| Phase | File | Status |
|---|---|---|
| Phase 1 | `models.py` | ✅ Complete — 80 tests passing (`tests/test_models.py`) |
| Phase 2 | `crypto.py` | ✅ Complete — 69 tests passing (`tests/test_crypto.py`) |
| Phase 3 | `registry.py` | ✅ Complete — 31 tests passing (`tests/test_registry.py`) |
| Phase 4 | `contract.py` | ✅ Complete — 39 tests passing (`tests/test_contract.py`) |
| Tests | `tests/test_contract.py` | ✅ Complete — covered by Phase 4 |
| Init | `__init__.py` + `py.typed` + `pyproject.toml` | ✅ Complete |

**Test runner:** `.venv/bin/pytest tests/ -v`

---

## Demo

**File layout:**
```
demo/
  infra.py      # Health checks, Vault key seeding, Redis + Vault client factories
  setup.py      # Key generation, Vault seeding, AgentContractLayer wiring
  agents.py     # LangGraph node functions (orchestrator, fraud_checker, account_lookup)
  graph.py      # StateGraph: orchestrator → fraud_checker → account_lookup
  run_demo.py   # Entry point — 4 scenarios with terminal output
```

**Run:**
```bash
docker compose -f infrastructure/docker-compose.yaml up -d
ANTHROPIC_API_KEY=sk-ant-... .venv/bin/python demo/run_demo.py
```

**Scenarios:** Happy Path · Replay Attack · Injection Attempt · Tampered Identity
