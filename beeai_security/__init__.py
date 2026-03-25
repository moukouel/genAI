"""
beeai_security
==============
Production-grade security middleware for BeeAI + Claude agent architectures.

Covers all 10 OWASP Agentic AI (ASI) Top 10 (2025) risks and applicable
OWASP LLM Top 10 (2025) risks via 12 composable guard classes.

OWASP Coverage
--------------
+----+---------------------------+----------------------------------+
| ID | Risk                      | Guard(s)                         |
+====+===========================+==================================+
| LLM01 / ASI01 | Prompt Injection          | PromptInjectionGuard    |
| ASI02         | Trust Exploitation        | HandoffTrustGuard        |
|               |                           | HmacHandoffGuard         |
| LLM06 / ASI03 | Excessive Agency          | ExcessiveAgencyGuard     |
| ASI04         | Inadequate Human Oversight| HumanApprovalGuard       |
| ASI05         | Agent Impact w/o Recovery | ToolTimeoutGuard         |
| ASI06         | Supply Chain Compromise   | SkillIntegrityGuard      |
| ASI07         | Memory Poisoning          | MemoryGuard              |
| ASI08         | Emergent Agent Behavior   | GoalDriftGuard           |
| ASI09         | Privilege Escalation      | AgentIdentityGuard       |
| LLM10 / ASI10 | Resource Exhaustion       | TokenBudgetGuard         |
| LLM07         | System Prompt Leakage     | SystemPromptLeakageGuard |
+---------------+---------------------------+---------------------------+

Quick start
-----------
::

    from beeai_security import (
        PromptInjectionGuard,
        HandoffTrustGuard,
        ExcessiveAgencyGuard,
        TokenBudgetGuard,
        SystemPromptLeakageGuard,
    )

    response = await agent.run(messages).middleware(
        PromptInjectionGuard(),
        HandoffTrustGuard(allowed_agents={"research-agent", "devops-agent"}),
        ExcessiveAgencyGuard(allowed_tools={"ThinkTool", "search", "analyze"}),
        TokenBudgetGuard(),
        SystemPromptLeakageGuard(),
    )
"""

from beeai_security._types import ActionVerdict, SecurityError
from beeai_security._utils import pattern_match, redact_text, token_count_estimate
from beeai_security.guards import (
    AgentIdentityGuard,
    AgentIdentityConfig,
    ExcessiveAgencyGuard,
    ExcessiveAgencyConfig,
    GoalDriftGuard,
    GoalDriftConfig,
    HandoffTrustGuard,
    HandoffTrustConfig,
    HmacHandoffGuard,
    HmacHandoffConfig,
    HumanApprovalGuard,
    HumanApprovalConfig,
    MemoryGuard,
    MemoryGuardConfig,
    PromptInjectionGuard,
    PromptInjectionConfig,
    SkillIntegrityGuard,
    SkillIntegrityConfig,
    SystemPromptLeakageGuard,
    SystemPromptLeakageConfig,
    TokenBudgetGuard,
    TokenBudgetConfig,
    ToolTimeoutGuard,
    ToolTimeoutConfig,
)

__version__ = "1.0.0"

__all__ = [
    # Core types
    "SecurityError",
    "ActionVerdict",
    # Utilities
    "pattern_match",
    "redact_text",
    "token_count_estimate",
    # Guards
    "AgentIdentityGuard",
    "ExcessiveAgencyGuard",
    "GoalDriftGuard",
    "HandoffTrustGuard",
    "HmacHandoffGuard",
    "HumanApprovalGuard",
    "MemoryGuard",
    "PromptInjectionGuard",
    "SkillIntegrityGuard",
    "SystemPromptLeakageGuard",
    "TokenBudgetGuard",
    "ToolTimeoutGuard",
    # Configs
    "AgentIdentityConfig",
    "ExcessiveAgencyConfig",
    "GoalDriftConfig",
    "HandoffTrustConfig",
    "HmacHandoffConfig",
    "HumanApprovalConfig",
    "MemoryGuardConfig",
    "PromptInjectionConfig",
    "SkillIntegrityConfig",
    "SystemPromptLeakageConfig",
    "TokenBudgetConfig",
    "ToolTimeoutConfig",
]
