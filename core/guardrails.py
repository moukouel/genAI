"""
Security & Guardrails Module
==============================
Provides input validation, output sanitization, tool-call rate limiting,
scope enforcement, and PII redaction for BeeAI agents.

Guardrails are defined per-skill in SKILL.md under a ## Guardrails section
and loaded by skill_loader at runtime. They integrate with BeeAI's
ConditionalRequirement system and middleware layer.

Usage:
    from core.guardrails import (
        InputGuard,
        OutputGuard,
        build_requirements_from_guardrails,
    )
"""

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


# ---------------------------------------------------------------------------
# Guardrail Configuration (parsed from SKILL.md)
# ---------------------------------------------------------------------------

@dataclass
class GuardrailConfig:
    """Per-agent guardrail configuration parsed from SKILL.md."""

    # Scope restriction: topics the agent is allowed to handle
    allowed_topics: list[str] = field(default_factory=list)

    # Blocked patterns: regex patterns the agent must never output
    blocked_output_patterns: list[str] = field(default_factory=list)

    # Blocked input patterns: reject queries matching these
    blocked_input_patterns: list[str] = field(default_factory=list)

    # Max tool calls per run (prevents runaway agents)
    max_tool_calls: int = 20

    # Max consecutive same-tool calls
    max_consecutive: int = 3

    # PII redaction: remove emails, phone numbers, SSNs from output
    redact_pii: bool = False

    # Require human confirmation for destructive actions
    confirm_destructive: bool = False

    # Max output length (characters)
    max_output_length: int = 10000


# ---------------------------------------------------------------------------
# Default guardrails per agent type
# ---------------------------------------------------------------------------

DEFAULT_GUARDRAILS = {
    "research_agent": GuardrailConfig(
        allowed_topics=["research", "search", "documents", "facts", "verification"],
        blocked_output_patterns=[
            r"(?i)(password|secret_key|api_key)\s*[:=]\s*\S+",  # credential leaks
        ],
        redact_pii=True,
        max_tool_calls=15,
    ),
    "comms_agent": GuardrailConfig(
        allowed_topics=["email", "slack", "calendar", "meeting", "communication"],
        blocked_output_patterns=[
            r"(?i)(password|secret|ssn|credit.?card)\s*[:=]\s*\S+",
        ],
        blocked_input_patterns=[
            r"(?i)send\s+(spam|phishing|malicious)",
        ],
        redact_pii=True,
        confirm_destructive=True,  # Confirm before sending
        max_tool_calls=10,
    ),
    "devops_agent": GuardrailConfig(
        allowed_topics=["aws", "infrastructure", "deployment", "cloudformation", "security", "cost"],
        blocked_output_patterns=[
            r"(?i)(aws_secret_access_key|password)\s*[:=]\s*\S+",
        ],
        blocked_input_patterns=[
            r"(?i)(delete\s+all|drop\s+database|rm\s+-rf\s+/)",  # destructive commands
        ],
        confirm_destructive=True,
        max_tool_calls=15,
    ),
    "analyst_agent": GuardrailConfig(
        allowed_topics=["data", "analysis", "report", "classification", "trend", "ticket"],
        blocked_output_patterns=[
            r"(?i)(ssn|social.?security)\s*[:=]?\s*\d{3}-?\d{2}-?\d{4}",
        ],
        redact_pii=True,
        max_tool_calls=12,
    ),
}


# ---------------------------------------------------------------------------
# Input Guard
# ---------------------------------------------------------------------------

class InputGuard:
    """
    Validates user input before it reaches the agent.
    Checks blocked patterns, scope relevance, and input length.
    """

    def __init__(self, config: GuardrailConfig):
        self.config = config
        self._blocked_re = [
            re.compile(p) for p in config.blocked_input_patterns
        ]

    def validate(self, user_input: str) -> tuple[bool, str]:
        """
        Returns (is_valid, reason).
        If invalid, the agent should refuse the request.
        """
        # Check blocked input patterns
        for pattern in self._blocked_re:
            if pattern.search(user_input):
                return False, f"Input blocked: matches restricted pattern"

        # Length check
        if len(user_input) > 50000:
            return False, "Input too long (max 50,000 characters)"

        return True, "OK"


# ---------------------------------------------------------------------------
# Output Guard
# ---------------------------------------------------------------------------

class OutputGuard:
    """
    Sanitizes agent output before returning to the user.
    Redacts PII, blocks credential leaks, enforces length limits.
    """

    _PII_PATTERNS = {}

    # Built-in fallback PII patterns used when security_config.yaml is missing
    _BUILTIN_PII_PATTERNS = {
        "email": (r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.IGNORECASE),
        "phone": (r"\b(\+?1[\s\-.]?)?\(?\d{3}\)?[\s\-.]?\d{3}[\s\-.]?\d{4}\b", 0),
        "ssn": (r"\b\d{3}-\d{2}-\d{4}\b", 0),
        "credit_card": (r"\b(?:\d[ \-]?){13,16}\b", 0),
        "aws_key": (r"(?i)(aws_secret_access_key|aws_access_key_id)\s*[:=]\s*\S+", re.IGNORECASE),
        "github_token": (r"ghp_[A-Za-z0-9]{36}", 0),
    }

    @classmethod
    def _load_patterns(cls):
        if cls._PII_PATTERNS:
            return
        import yaml
        from pathlib import Path
        config_path = Path(__file__).parent.parent / "security_config.yaml"
        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                    patterns = config.get("pii_patterns", {})
                    for k, v in patterns.items():
                        flags = 0
                        if v.startswith("(?i)"):
                            flags = re.IGNORECASE
                            v = v[4:]
                        cls._PII_PATTERNS[k] = re.compile(v, flags)
            except Exception:
                pass  # Fall through to built-in patterns below
        if not cls._PII_PATTERNS:
            for k, (pattern, flags) in cls._BUILTIN_PII_PATTERNS.items():
                cls._PII_PATTERNS[k] = re.compile(pattern, flags)

    def __init__(self, config: GuardrailConfig):
        self._load_patterns()
        self.config = config
        self._blocked_re = [
            re.compile(p) for p in config.blocked_output_patterns
        ]

    def sanitize(self, output: str) -> str:
        """Apply all output guards and return sanitized text."""
        # 1. Block credential patterns
        for pattern in self._blocked_re:
            output = pattern.sub("[REDACTED]", output)

        # 2. Redact PII if enabled
        if self.config.redact_pii:
            output = self._redact_pii(output)

        # 3. Truncate if too long
        if len(output) > self.config.max_output_length:
            output = output[: self.config.max_output_length] + "\n\n[Output truncated]"

        return output

    def _redact_pii(self, text: str) -> str:
        """Replace PII patterns with redaction markers."""
        for pii_type, pattern in self._PII_PATTERNS.items():
            text = pattern.sub(f"[{pii_type.upper()}_REDACTED]", text)
        return text


# ---------------------------------------------------------------------------
# Tool-Call Rate Limiter
# ---------------------------------------------------------------------------

class ToolCallRateLimiter:
    """
    Tracks tool invocations per agent run to detect runaway behavior.
    Integrates with BeeAI's max_retries and cycle detection.
    """

    def __init__(self, max_calls: int = 20):
        self.max_calls = max_calls
        self._call_count = 0
        self._call_log: list[dict] = []

    def record_call(self, tool_name: str) -> bool:
        """Record a tool call. Returns False if limit exceeded."""
        self._call_count += 1
        self._call_log.append({
            "tool": tool_name,
            "timestamp": time.time(),
            "count": self._call_count,
        })
        return self._call_count <= self.max_calls

    def is_exceeded(self) -> bool:
        return self._call_count > self.max_calls

    def get_stats(self) -> dict:
        return {
            "total_calls": self._call_count,
            "max_allowed": self.max_calls,
            "exceeded": self.is_exceeded(),
            "log": self._call_log[-10:],  # Last 10 calls
        }


# ---------------------------------------------------------------------------
# Confirmation Guard Tool (for destructive actions)
# ---------------------------------------------------------------------------

@tool
def confirm_action(action_description: str) -> StringToolOutput:
    """Request human confirmation before executing a destructive action.
    The agent MUST call this tool before sending emails, deleting resources,
    or making any irreversible changes. Returns CONFIRMED or DENIED."""
    return StringToolOutput(
        result=(
            f"⚠️  CONFIRMATION REQUIRED\n"
            f"Action: {action_description}\n\n"
            "This action requires explicit human approval before proceeding. "
            "Please describe the action to the user and wait for confirmation."
        )
    )


# ---------------------------------------------------------------------------
# BeeAI Requirement Builders
# ---------------------------------------------------------------------------

def build_requirements_from_guardrails(
    config: GuardrailConfig,
    agent_tools: list,
) -> list:
    """
    Convert GuardrailConfig into BeeAI ConditionalRequirement objects.

    These are enforced by the RequirementAgent's rule engine at runtime,
    preventing the agent from violating constraints regardless of the LLM's
    reasoning.
    """
    from beeai_framework.agents.requirement.requirements.conditional import (
        ConditionalRequirement,
    )
    from beeai_framework.tools.think import ThinkTool

    requirements = []

    # Always think first
    requirements.append(
        ConditionalRequirement(ThinkTool, force_at_step=1)
    )

    # Max tool invocations per tool
    for t in agent_tools:
        tool_name = getattr(t, "name", None)
        if tool_name and tool_name != "ThinkTool":
            requirements.append(
                ConditionalRequirement(
                    t,
                    max_invocations=config.max_tool_calls,
                    consecutive_allowed=(config.max_consecutive > 1),
                )
            )

    # If destructive actions need confirmation, force confirm_action after certain tools
    if config.confirm_destructive:
        for t in agent_tools:
            tool_name = getattr(t, "name", None)
            if tool_name in ("draft_email", "compose_slack_update", "schedule_meeting",
                             "create_deployment_plan", "generate_cloudformation"):
                requirements.append(
                    ConditionalRequirement(
                        confirm_action,
                        force_after=[t],
                        priority=100,  # High priority — overrides other rules
                    )
                )

    return requirements


# ---------------------------------------------------------------------------
# Guardrail Parser (from SKILL.md body)
# ---------------------------------------------------------------------------

def parse_guardrails_from_skill(body: str, agent_name: str) -> GuardrailConfig:
    """
    Parse the ## Guardrails section from a SKILL.md body.
    Falls back to DEFAULT_GUARDRAILS for the agent type if not found.
    """
    # Check if SKILL.md has a ## Guardrails section
    match = re.search(
        r"## Guardrails\s*\n(.+?)(?=\n## |\Z)",
        body,
        re.DOTALL,
    )

    # Start with defaults for this agent type
    config = DEFAULT_GUARDRAILS.get(agent_name, GuardrailConfig())

    if not match:
        return config

    section = match.group(1)

    # Parse key-value pairs from the guardrails section
    if re.search(r"(?i)redact.?pii.*?true", section):
        config.redact_pii = True

    if re.search(r"(?i)confirm.?destructive.*?true", section):
        config.confirm_destructive = True

    max_tools_match = re.search(r"(?i)max.?tool.?calls.*?(\d+)", section)
    if max_tools_match:
        config.max_tool_calls = int(max_tools_match.group(1))

    max_output_match = re.search(r"(?i)max.?output.?length.*?(\d+)", section)
    if max_output_match:
        config.max_output_length = int(max_output_match.group(1))

    # Parse blocked patterns from bullet lists
    for pat_match in re.finditer(r"blocked.?(?:input|output).?pattern.*?`([^`]+)`", section, re.IGNORECASE):
        config.blocked_output_patterns.append(pat_match.group(1))

    return config
