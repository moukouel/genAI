"""
Custom tools for analyst-agent skill.
Loaded dynamically by core/skill_loader.py at runtime.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def classify_ticket(ticket_text: str, categories: str = "") -> StringToolOutput:
    """Classify a support ticket into predefined categories.
    Returns JSON with category, priority, sentiment, and suggested routing."""
    default_categories = (
        "billing, technical-issue, feature-request, account-access, "
        "bug-report, documentation, security, general-inquiry"
    )
    cats = categories or default_categories
    return StringToolOutput(
        result=(
            f"Classify this support ticket:\n\n{ticket_text}\n\n"
            f"Categories: {cats}\n\n"
            'Return JSON: {{"category", "sub_category", "priority" (P1-P4), '
            '"sentiment" (positive/neutral/negative), "suggested_team", '
            '"key_entities", "summary"}}'
        )
    )


@tool
def transform_data(
    data_description: str,
    source_format: str,
    target_format: str,
    transformations: str = "",
) -> StringToolOutput:
    """Generate a data transformation pipeline as Python/pandas code."""
    return StringToolOutput(
        result=(
            f"Generate Python code to transform data:\n"
            f"Source: {source_format}\nTarget: {target_format}\n"
            f"Description: {data_description}\n"
            f"Transformations: {transformations or 'infer from context'}\n\n"
            "Use pandas. Include: validation, error handling, logging, "
            "and sample output preview."
        )
    )


@tool
def generate_report(
    title: str,
    data_summary: str,
    report_type: str = "executive",
    output_format: str = "markdown",
) -> StringToolOutput:
    """Generate a formatted report from data analysis results.
    Types: executive, detailed, dashboard, weekly-update."""
    return StringToolOutput(
        result=(
            f"Generate a {report_type} report titled '{title}' in {output_format}.\n"
            f"Data: {data_summary}\n\n"
            "Include: executive summary, key metrics with trends, "
            "visualizations (describe chart types), insights, and recommendations."
        )
    )


@tool
def analyze_trends(
    metric_name: str,
    data_points: str,
    period: str = "weekly",
) -> StringToolOutput:
    """Analyze trends in time-series data.
    Returns trend direction, seasonality, anomalies, and forecast."""
    return StringToolOutput(
        result=(
            f"Analyze trends for '{metric_name}' ({period}):\n{data_points}\n\n"
            "Return: 1) Trend direction & strength, 2) Seasonality patterns, "
            "3) Anomalies with dates, 4) 4-period forecast, "
            "5) Actionable recommendations."
        )
    )
