#!/usr/bin/env python3
"""
BeeAI Multi-Agent System Template
===================================
4 specialized agents, dynamically loaded from skills/ directory.
Each agent is defined as a Claude Skill (SKILL.md + tools.py) and built at runtime.

Features:
  - Dynamic skill loading from SKILL.md
  - Lazy MCP tool connections (deferred to first use)
  - Per-agent LLM model overrides
  - OpenTelemetry observability (opt-in via OTEL_ENABLED=true)
  - GlobalTrajectoryMiddleware for agent execution tracing

Usage:
    python main.py                      # Interactive mode
    python main.py "your query here"    # Single query mode

    # With observability:
    OTEL_ENABLED=true python main.py
"""

import asyncio
import sys

from dotenv import load_dotenv

load_dotenv()

# -----------------------------------------------------------------------
# Observability MUST be initialized before importing BeeAI components.
# The BeeAI instrumentor patches framework internals at import time.
# -----------------------------------------------------------------------
from core.observability import setup_observability, is_otel_enabled, shutdown_observability

if is_otel_enabled():
    setup_observability()

# Now safe to import BeeAI
from beeai_framework.agents.requirement import RequirementAgent
from beeai_framework.agents.requirement.requirements.conditional import (
    ConditionalRequirement,
)
from beeai_framework.backend import ChatModel
from beeai_framework.errors import FrameworkError
from beeai_framework.memory import TokenMemory
from beeai_framework.middleware.trajectory import GlobalTrajectoryMiddleware
from beeai_framework.tools import Tool
from beeai_framework.tools.handoff import HandoffTool
from beeai_framework.tools.think import ThinkTool

from core.skill_loader import discover_skills, load_skill
from core.config import get_llm_model
from beeai_security import (
    PromptInjectionGuard,
    HandoffTrustGuard,
    HmacHandoffGuard,
    ExcessiveAgencyGuard,
    ToolTimeoutGuard,
    TokenBudgetGuard,
    SystemPromptLeakageGuard,
)


async def build_orchestrator() -> RequirementAgent:
    """
    Discover all skills in skills/ directory, load each as a RequirementAgent,
    and wire them into the orchestrator via HandoffTool.

    Steps:
      1. discover_skills() scans skills/ for SKILL.md files
      2. load_skill() parses each SKILL.md + tools.py + lazy MCP proxies
      3. Each agent is wrapped in a HandoffTool
      4. Orchestrator gets ThinkTool + all HandoffTools
    """
    llm = ChatModel.from_name(get_llm_model())
    skill_dirs = discover_skills("skills")

    print(f"\n🐝 Discovering skills in skills/ ...\n")

    agents = []
    for skill_dir in skill_dirs:
        try:
            agent = await load_skill(skill_dir)
            agents.append(agent)
            print(f"  ✅ {agent.meta.name} ({agent.meta.role})")
        except Exception as e:
            print(f"  ⚠️  Failed to load {skill_dir}: {e}")

    if not agents:
        print("\n❌ No agents loaded. Check skills/ directory.")
        sys.exit(1)

    # Build routing instructions dynamically
    routing = "\n".join(
        f"{i+1}. {a.meta.name} — {a.meta.description[:80]}"
        for i, a in enumerate(agents)
    )

    # Attach trajectory middleware to orchestrator for execution tracing
    middlewares = []
    if is_otel_enabled():
        middlewares.append(
            GlobalTrajectoryMiddleware(included=[Tool, ChatModel])
        )

    orchestrator = RequirementAgent(
        llm=llm,
        tools=[ThinkTool()] + [HandoffTool(target=a) for a in agents],
        requirements=[ConditionalRequirement(ThinkTool, force_at_step=1)],
        memory=TokenMemory(max_tokens=32 * 1024),
        role="Orchestrator",
        name="orchestrator",
        middlewares=middlewares,
        instructions=(
            "You are an orchestrator that routes user requests to the right specialist agent.\n"
            "Available specialists:\n"
            f"{routing}\n\n"
            "Always THINK first about which agent is best suited for the request, then "
            "hand off to them using the appropriate handoff tool. If a request spans "
            "multiple domains, break it into parts and delegate to multiple agents sequentially."
        ),
    )

    print(f"\n🐝 Orchestrator ready with {len(agents)} agent(s)  [beeai_security v1.0.0 active]")
    if is_otel_enabled():
        print("  📡 Tracing active — spans exported to OTLP collector")
    print()
    return orchestrator


def _build_security_middleware(agent_names: list[str], all_tool_names: set[str]) -> list:
    """
    Construct the ordered list of beeai_security guards for the orchestrator run.

    Guards are layered in the order defined by the security architecture:
      PromptInjectionGuard → HandoffTrustGuard → HmacHandoffGuard →
      ExcessiveAgencyGuard → ToolTimeoutGuard → TokenBudgetGuard →
      SystemPromptLeakageGuard
    """
    import os
    guards = [
        PromptInjectionGuard(),
        HandoffTrustGuard(allowed_agents=set(agent_names)),
        ExcessiveAgencyGuard(allowed_tools=all_tool_names | {"ThinkTool", "think"}),
        ToolTimeoutGuard(),
        TokenBudgetGuard(),
        SystemPromptLeakageGuard(),
    ]
    # HMAC guard only active when secret is configured
    hmac_secret = os.getenv("HANDOFF_HMAC_SECRET", "")
    if hmac_secret:
        guards.insert(2, HmacHandoffGuard.from_env())
    return guards


async def interactive_mode():
    """Interactive REPL for chatting with the orchestrator."""
    orchestrator = await build_orchestrator()
    # Collect agent names for HandoffTrustGuard allowlist
    _agent_names = [t.target.meta.name for t in orchestrator.tools if hasattr(t, "target")]
    _tool_names: set[str] = set()
    for agent in [t.target for t in orchestrator.tools if hasattr(t, "target")]:
        for t in getattr(agent, "tools", []):
            if hasattr(t, "name"):
                _tool_names.add(t.name)
    _security_guards = _build_security_middleware(_agent_names, _tool_names)

    model = get_llm_model()
    from core.config import get_llm_provider, is_anthropic_available
    provider = get_llm_provider()
    if is_anthropic_available():
        llm_status = f"☁️  {provider} ({model.split(':')[-1]})"
    else:
        llm_status = f"💻 {provider} (fallback — set ANTHROPIC_API_KEY for Claude)"
    otel_status = "📡 ON" if is_otel_enabled() else "OFF"
    print("╔══════════════════════════════════════════════════╗")
    print("║   masbeeaifrmwork — Multi-Agent System           ║")
    print(f"║   LLM: {llm_status:<41}║")
    print(f"║   OTel: {otel_status:<40} ║")
    print("║   Type 'quit' to exit, 'agents' to list agents  ║")
    print("╚══════════════════════════════════════════════════╝\n")

    while True:
        try:
            query = input("🐝 You: ").strip()
            if not query:
                continue
            if query.lower() in ("quit", "exit", "q"):
                print("👋 Goodbye!")
                break
            if query.lower() == "agents":
                skill_dirs = discover_skills("skills")
                for sd in skill_dirs:
                    print(f"  📂 {sd}")
                continue

            print("\n⏳ Routing to specialist...\n")

            # Run with security guards + optional OTel trajectory middleware
            run = orchestrator.run(
                messages=[{"role": "user", "content": query}],
            )

            all_middleware = list(_security_guards)
            if is_otel_enabled():
                all_middleware.append(GlobalTrajectoryMiddleware(included=[Tool, ChatModel]))

            response = await run.middleware(*all_middleware)

            print(f"🤖 {response.result.text}\n")

        except FrameworkError as e:
            print(f"\n❌ Agent error: {e}")
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break

    shutdown_observability()


async def single_query(query: str):
    """Run a single query and print the result."""
    orchestrator = await build_orchestrator()

    _agent_names = [t.target.meta.name for t in orchestrator.tools if hasattr(t, "target")]
    _tool_names: set[str] = set()
    for agent in [t.target for t in orchestrator.tools if hasattr(t, "target")]:
        for t in getattr(agent, "tools", []):
            if hasattr(t, "name"):
                _tool_names.add(t.name)
    security_guards = _build_security_middleware(_agent_names, _tool_names)

    run = orchestrator.run(
        messages=[{"role": "user", "content": query}],
    )

    all_middleware = list(security_guards)
    if is_otel_enabled():
        all_middleware.append(GlobalTrajectoryMiddleware(included=[Tool, ChatModel]))

    response = await run.middleware(*all_middleware)
    print(response.result.text)
    shutdown_observability()


def main():
    if len(sys.argv) > 1:
        asyncio.run(single_query(" ".join(sys.argv[1:])))
    else:
        asyncio.run(interactive_mode())


if __name__ == "__main__":
    main()
