"""
Custom tools for database-agent skill.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def generate_sql(description: str, dialect: str = "postgresql", schema_context: str = "") -> StringToolOutput:
    """Generate a SQL query from natural language with comments and EXPLAIN plan."""
    ctx = f"\nSchema context:\n{schema_context}" if schema_context else ""
    return StringToolOutput(
        result=(
            f"Generate a {dialect} SQL query for:\n{description}{ctx}\n\n"
            "Return: 1) Commented SQL query, 2) EXPLAIN plan analysis, "
            "3) Index recommendations, 4) Safety warnings for large tables."
        )
    )


@tool
def analyze_schema(schema_ddl: str, focus: str = "") -> StringToolOutput:
    """Analyze a database schema for normalization, indexes, and optimization."""
    focus_note = f" Focus on: {focus}." if focus else ""
    return StringToolOutput(
        result=(
            f"Analyze this database schema:{focus_note}\n\n{schema_ddl[:4000]}\n\n"
            "Check: 1) Normalization (1NF-3NF), 2) Missing indexes, "
            "3) Foreign key integrity, 4) Data type optimization, "
            "5) Naming conventions. Rate each issue by severity."
        )
    )


@tool
def plan_migration(current_schema: str, target_schema: str, strategy: str = "safe") -> StringToolOutput:
    """Generate a migration plan with rollback scripts."""
    return StringToolOutput(
        result=(
            f"Plan a {strategy} database migration:\n\n"
            f"FROM:\n{current_schema[:2000]}\n\n"
            f"TO:\n{target_schema[:2000]}\n\n"
            "Return: 1) Pre-migration checks, 2) Step-by-step ALTER statements, "
            "3) Data backfill scripts, 4) Rollback scripts, 5) Verification queries."
        )
    )
