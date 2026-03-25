"""
Custom tools for research-agent skill.
Loaded dynamically by core/skill_loader.py at runtime.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def summarize_search_results(query: str, results: str) -> StringToolOutput:
    """Summarize and cite web search results for a given query.
    Takes raw search results and produces a concise summary with sources."""
    return StringToolOutput(
        result=(
            f'Analyze these search results for the query "{query}" and produce:\n'
            "1. A concise summary (3-5 sentences)\n"
            "2. Key facts with source attribution\n"
            "3. Confidence level (high/medium/low)\n\n"
            f"Results:\n{results}"
        )
    )


@tool
def extract_document_facts(document_text: str, focus_area: str) -> StringToolOutput:
    """Extract key facts from a document, focused on a specific area.
    Useful for RAG-style analysis of uploaded or fetched documents."""
    return StringToolOutput(
        result=(
            f'Extract key facts from this document related to "{focus_area}":\n\n'
            f"Document:\n{document_text[:5000]}\n\n"
            "Return as a structured list of facts with relevance scores."
        )
    )


@tool
def verify_claim(claim: str, evidence: str) -> StringToolOutput:
    """Cross-reference a claim against provided evidence.
    Returns a verification assessment with supporting/contradicting evidence."""
    return StringToolOutput(
        result=(
            f"Claim: {claim}\n"
            f"Evidence: {evidence}\n\n"
            "Assess: Is the claim supported, contradicted, or inconclusive?"
        )
    )
