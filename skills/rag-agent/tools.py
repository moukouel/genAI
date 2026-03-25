"""
Custom tools for rag-agent skill.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def search_knowledge_base(query: str, top_k: int = 5, filter_source: str = "") -> StringToolOutput:
    """Search a knowledge base for relevant passages."""
    filter_note = f" (filtered to: {filter_source})" if filter_source else ""
    return StringToolOutput(
        result=(
            f"Search knowledge base for: '{query}'{filter_note}\n"
            f"Return top {top_k} results with: source, page/section, "
            "relevance score, and the passage text."
        )
    )


@tool
def summarize_document(document_text: str, detail_level: str = "executive", focus: str = "") -> StringToolOutput:
    """Summarize a document at the specified detail level."""
    focus_note = f" Focus on: {focus}." if focus else ""
    return StringToolOutput(
        result=(
            f"Summarize this document ({detail_level} level):{focus_note}\n\n"
            f"{document_text[:6000]}\n\n"
            "Executive: 1-2 paragraphs. Detailed: section-by-section. "
            "Bullet: key points only. Always cite sections."
        )
    )


@tool
def extract_structured(text: str, schema: str, format: str = "json") -> StringToolOutput:
    """Extract structured data from unstructured text."""
    return StringToolOutput(
        result=(
            f"Extract structured data from this text as {format}.\n"
            f"Schema/fields: {schema}\n\n"
            f"Text:\n{text[:5000]}\n\n"
            "Return clean structured data. Use null for missing fields."
        )
    )


@tool
def compare_documents(document_a: str, document_b: str, focus: str = "") -> StringToolOutput:
    """Compare two documents for differences and contradictions."""
    focus_note = f" Focus on: {focus}." if focus else ""
    return StringToolOutput(
        result=(
            f"Compare these two documents:{focus_note}\n\n"
            f"DOCUMENT A:\n{document_a[:3000]}\n\n"
            f"DOCUMENT B:\n{document_b[:3000]}\n\n"
            "Return: 1) Key differences, 2) New additions in B, "
            "3) Removals from A, 4) Contradictions, 5) Alignment %."
        )
    )
