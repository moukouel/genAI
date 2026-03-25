"""
Custom tools for code-agent skill.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def review_code(code: str, language: str = "python", focus: str = "") -> StringToolOutput:
    """Review code or diff for bugs, style, security, and best practices.
    Returns structured feedback with severity levels and fix suggestions."""
    focus_instruction = f" Focus specifically on: {focus}." if focus else ""
    return StringToolOutput(
        result=(
            f"Review this {language} code:{focus_instruction}\n\n"
            f"```{language}\n{code[:4000]}\n```\n\n"
            "Return structured review:\n"
            "- CRITICAL: Bugs, security vulnerabilities, data loss risks\n"
            "- WARNING: Performance issues, anti-patterns, maintainability\n"
            "- INFO: Style, naming, documentation improvements\n"
            "For each item: line reference, description, suggested fix."
        )
    )


@tool
def triage_issue(title: str, body: str, labels: str = "") -> StringToolOutput:
    """Classify and prioritize a GitHub issue.
    Returns JSON with labels, priority, component, effort, and assignee."""
    return StringToolOutput(
        result=(
            f"Triage this GitHub issue:\n"
            f"Title: {title}\n"
            f"Body: {body[:3000]}\n"
            f"Existing labels: {labels or 'none'}\n\n"
            'Return JSON: {{"suggested_labels": [], "priority": "P1-P4", '
            '"component": "", "estimated_effort": "small/medium/large", '
            '"recommended_team": "", "summary": ""}}'
        )
    )


@tool
def generate_code(spec: str, language: str = "python", style: str = "") -> StringToolOutput:
    """Generate code from a specification with docstrings and tests."""
    style_note = f" Follow style: {style}." if style else ""
    return StringToolOutput(
        result=(
            f"Generate {language} code for:{style_note}\n\n{spec}\n\n"
            "Include: docstrings, type hints, error handling, input validation, "
            "and stub unit tests. Follow clean code principles."
        )
    )
