"""LangGraph node functions — each implements the AAIP §4.5 LLM-driven pattern:

  1. contract.receive(raw)    — 10-step security enforcement
  2. extract msg.payload      — NEVER identity fields into the prompt
  3. call Claude              — task-scoped system prompt + payload only
  4. place LLM output in new AgentMessage payload
  5. contract.send(msg, task) — re-sign envelope and dispatch

Identity fields are strictly isolated from LLM context throughout.
"""
from __future__ import annotations

import json
import os

import anthropic

# Lazily imported to avoid circular imports — graph.py sets this after build()
_ctx = None  # DemoContext, set by graph.set_context()


def set_context(ctx) -> None:  # noqa: ANN001
    global _ctx
    _ctx = ctx


def _claude(system: str, user: str) -> str:
    """Call Claude Haiku with a single user turn. Returns the text response."""
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    msg = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=256,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return msg.content[0].text.strip()


# ---------------------------------------------------------------------------
# Node 1 — Orchestrator
# ---------------------------------------------------------------------------

def orchestrator_node(state: dict) -> dict:
    """Receive edge message, call Claude to triage, forward to fraud_checker."""
    msg = _ctx.orchestrator_layer.receive(state["raw"])

    # Identity NEVER enters the prompt — payload only
    analysis = _claude(
        system=(
            "You are a banking transaction orchestrator. "
            "Analyze the transaction details and summarize key risk indicators. "
            "Be concise (2-3 sentences max)."
        ),
        user=json.dumps(msg.payload),
    )

    # Build next message — carry forward the same identity envelope
    import copy
    import time
    import uuid
    from aaip_sdk.models import AgentMessage
    from aaip_sdk.crypto import sign_identity

    next_identity = copy.deepcopy(msg.identity)
    next_identity["jti"] = str(uuid.uuid4())
    next_identity["issued_at"] = int(time.time())
    next_identity["expires_at"] = next_identity["issued_at"] + 3600

    next_msg = AgentMessage(
        identity=next_identity,
        delegation_chain=copy.deepcopy(msg.delegation_chain),
        chain_meta=copy.deepcopy(msg.chain_meta),
        payload={"orchestrator_analysis": analysis},
        trace_id=msg.trace_id,
        request_id=msg.request_id,
    )
    sign_identity(next_msg, _ctx.priv_orchestrator)
    raw = _ctx.orchestrator_layer.send(next_msg, task="fraud_screening")

    return {"raw": raw, "result": "", "error": ""}


# ---------------------------------------------------------------------------
# Node 2 — Fraud Checker
# ---------------------------------------------------------------------------

def fraud_checker_node(state: dict) -> dict:
    """Receive from orchestrator, score fraud risk, forward to account_lookup."""
    msg = _ctx.fraud_checker_layer.receive(state["raw"])

    assessment = _claude(
        system=(
            "You are a fraud detection specialist. "
            "Given the orchestrator analysis, provide a fraud risk score (0.0–1.0) "
            "and a one-line justification. "
            "Format strictly as: SCORE: <float> | REASON: <text>"
        ),
        user=msg.payload.get("orchestrator_analysis", ""),
    )

    import copy
    import time
    import uuid
    from aaip_sdk.models import AgentMessage
    from aaip_sdk.crypto import sign_identity

    next_identity = copy.deepcopy(msg.identity)
    next_identity["jti"] = str(uuid.uuid4())
    next_identity["issued_at"] = int(time.time())
    next_identity["expires_at"] = next_identity["issued_at"] + 3600

    next_msg = AgentMessage(
        identity=next_identity,
        delegation_chain=copy.deepcopy(msg.delegation_chain),
        chain_meta=copy.deepcopy(msg.chain_meta),
        payload={"fraud_assessment": assessment},
        trace_id=msg.trace_id,
        request_id=msg.request_id,
    )
    sign_identity(next_msg, _ctx.priv_fraud_checker)
    raw = _ctx.fraud_checker_layer.send(next_msg, task="account_lookup")

    return {"raw": raw, "result": "", "error": ""}


# ---------------------------------------------------------------------------
# Node 3 — Account Lookup (terminal)
# ---------------------------------------------------------------------------

def account_lookup_node(state: dict) -> dict:
    """Receive from fraud_checker, make final decision. Does not forward."""
    msg = _ctx.account_lookup_layer.receive(state["raw"])

    decision = _claude(
        system=(
            "You are an account manager at a bank. "
            "Based on the fraud risk assessment, recommend one of: APPROVE, HOLD, or REJECT. "
            "Format strictly as: DECISION: <word> | RATIONALE: <text>"
        ),
        user=msg.payload.get("fraud_assessment", ""),
    )

    # Demonstrate identity preserved end-to-end
    preserved_user = msg.identity["user_id"]
    visited = msg.chain_meta.get("visited", [])

    return {
        "raw": state["raw"],
        "result": decision,
        "error": "",
        "_user_id": preserved_user,
        "_visited": visited,
        "_delegation_chain": msg.delegation_chain,
    }
