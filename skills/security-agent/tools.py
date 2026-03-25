"""
Custom tools for security-agent skill.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def audit_config(config: str, config_type: str = "", framework: str = "") -> StringToolOutput:
    """Audit a configuration against security best practices."""
    type_note = f" (type: {config_type})" if config_type else ""
    fw_note = f" against {framework.upper()}" if framework else ""
    return StringToolOutput(
        result=(
            f"Security audit of this config{type_note}{fw_note}:\n\n"
            f"{config[:4000]}\n\n"
            "Check: 1) Secrets exposure, 2) Excessive permissions, "
            "3) Missing encryption, 4) Default credentials, "
            "5) Network exposure, 6) Logging gaps.\n"
            "For each finding: severity (CRITICAL/HIGH/MEDIUM/LOW), "
            "CIS or OWASP reference, remediation steps."
        )
    )


@tool
def check_compliance(system_description: str, framework: str) -> StringToolOutput:
    """Check system against a compliance framework."""
    return StringToolOutput(
        result=(
            f"Check this system against {framework.upper()}:\n\n"
            f"{system_description[:4000]}\n\n"
            "For each applicable control: PASS / FAIL / PARTIAL status, "
            "evidence required, gap description, remediation priority."
        )
    )


@tool
def threat_model(system_description: str, data_flows: str = "", methodology: str = "stride") -> StringToolOutput:
    """Build a threat model using STRIDE, PASTA, or DREAD methodology."""
    df = f"\nData flows:\n{data_flows}" if data_flows else ""
    return StringToolOutput(
        result=(
            f"Build a {methodology.upper()} threat model for:\n\n"
            f"{system_description[:3000]}{df}\n\n"
            "Return: 1) Assets identified, 2) Threat actors, "
            "3) Threats per category, 4) Risk rating (likelihood × impact), "
            "5) Mitigations, 6) Residual risk."
        )
    )


@tool
def incident_response(incident_type: str, affected_systems: str, severity: str = "high") -> StringToolOutput:
    """Generate an incident response plan."""
    return StringToolOutput(
        result=(
            f"Incident response plan for {severity.upper()} {incident_type}.\n"
            f"Affected systems: {affected_systems}\n\n"
            "Phases: 1) Detection & analysis, 2) Containment (short-term + long-term), "
            "3) Eradication, 4) Recovery, 5) Post-incident review.\n"
            "Include: timeline, responsible teams, communication plan, "
            "evidence preservation, regulatory notification requirements."
        )
    )
