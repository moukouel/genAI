"""LangGraph StateGraph wiring — orchestrator → fraud_checker → account_lookup."""
from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, StateGraph

from demo import agents


class DemoState(TypedDict):
    raw: bytes             # Serialized AgentMessage passed between nodes
    result: str            # Final decision set by account_lookup_node
    error: str             # Security violation message, if any
    _user_id: str          # Preserved user_id from identity (set by account_lookup_node)
    _visited: list         # Visited agent list from chain_meta
    _delegation_chain: list  # Full delegation chain


def build_graph(ctx) -> object:  # noqa: ANN001
    """Wire the LangGraph graph and return a compiled app.

    Call after setup.build() so ctx is available to the nodes.
    """
    agents.set_context(ctx)

    graph = StateGraph(DemoState)
    graph.add_node("orchestrator", agents.orchestrator_node)
    graph.add_node("fraud_checker", agents.fraud_checker_node)
    graph.add_node("account_lookup", agents.account_lookup_node)

    graph.set_entry_point("orchestrator")
    graph.add_edge("orchestrator", "fraud_checker")
    graph.add_edge("fraud_checker", "account_lookup")
    graph.add_edge("account_lookup", END)

    return graph.compile()
