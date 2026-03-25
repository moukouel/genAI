"""
Dynamic Skill Loader
=====================
Parses SKILL.md files (Claude Skill format) at runtime and constructs
BeeAI RequirementAgent instances from them.

Features:
  - YAML frontmatter parsing (name, description, llm_model)
  - Per-agent LLM override via llm_model frontmatter or env var
  - Lazy MCP tool loading (connection deferred until first agent invocation)
  - Dynamic tools.py import via importlib
  - Eval discovery for test harness

Usage:
    from core.skill_loader import discover_skills, load_skill

    skill_dirs = discover_skills("skills")
    agent = await load_skill("skills/research-agent")
"""

import importlib.util
import json
import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

from beeai_framework.agents.requirement import RequirementAgent
from beeai_framework.agents.requirement.requirements.conditional import (
    ConditionalRequirement,
)
from beeai_framework.backend import ChatModel
from beeai_framework.memory import TokenMemory
from beeai_framework.tools.think import ThinkTool

from beeai_framework.tools import Tool as BeeAITool

from core.config import get_llm_model
from core.lazy_mcp import create_lazy_mcp_tools


def discover_skills(skills_dir: str = "skills") -> list[str]:
    """
    Scan a directory for skill folders containing SKILL.md.
    Skips scaffold-generator (meta-skill, not a runtime agent).
    """
    skills_path = Path(skills_dir)
    if not skills_path.exists():
        return []

    skip = {"scaffold-generator"}
    found = []
    for entry in sorted(skills_path.iterdir()):
        if entry.is_dir() and entry.name not in skip and (entry / "SKILL.md").exists():
            found.append(str(entry))
    return found


def parse_skill_md(skill_dir: str) -> dict:
    """
    Parse a SKILL.md file into a structured dict.

    Extracts from YAML frontmatter:
      - name, description (required)
      - llm_model (optional per-agent LLM override)

    Extracts from markdown body:
      - role, agent_name, instructions, mcp_env_vars
    """
    skill_md_path = Path(skill_dir) / "SKILL.md"
    if not skill_md_path.exists():
        raise FileNotFoundError(f"SKILL.md not found in {skill_dir}")

    content = skill_md_path.read_text(encoding="utf-8")

    # --- Parse YAML frontmatter ---
    frontmatter = {}
    body = content
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            fm_text = parts[1].strip()
            current_key = None
            current_value_lines = []
            for line in fm_text.split("\n"):
                stripped = line.strip()
                if ":" in stripped and not stripped.startswith("-") and not stripped.startswith("#"):
                    if current_key:
                        frontmatter[current_key] = " ".join(current_value_lines).strip()
                    key, _, value = stripped.partition(":")
                    current_key = key.strip()
                    value = value.strip().strip("\"'")
                    if value in (">-", ">", "|"):
                        current_value_lines = []
                    else:
                        current_value_lines = [value]
                elif current_key:
                    current_value_lines.append(stripped)

            if current_key:
                frontmatter[current_key] = " ".join(current_value_lines).strip()

            body = parts[2].strip()

    # --- Extract role ---
    role = frontmatter.get("name", "Agent").replace("-", " ").title()
    role_match = re.search(r"\*\*Role\*\*:\s*(.+)", body)
    if role_match:
        role = role_match.group(1).strip()

    # --- Extract agent name ---
    agent_name = frontmatter.get("name", Path(skill_dir).name).replace("-", "_")
    name_match = re.search(r"\*\*Name\*\*:\s*`([^`]+)`", body)
    if name_match:
        agent_name = name_match.group(1)

    # --- Extract instructions ---
    instructions = ""
    inst_match = re.search(
        r"## Instructions for the Agent\s*\n(.+?)(?=\n## |\Z)",
        body,
        re.DOTALL,
    )
    if inst_match:
        instructions = inst_match.group(1).strip()

    # --- Extract MCP env vars from table ---
    mcp_env_vars = []
    for match in re.finditer(r"`([A-Z_]+(?:_KEY|_URL|_TOKEN|_ID|_SECRET))`", body):
        mcp_env_vars.append(match.group(1))

    return {
        "name": agent_name,
        "display_name": frontmatter.get("name", "agent"),
        "description": frontmatter.get("description", ""),
        "role": role,
        "instructions": instructions or f"You are a {role}. Follow your skill instructions.",
        "mcp_env_vars": mcp_env_vars,
        "llm_model": frontmatter.get("llm_model", ""),
        "body": body,
        "skill_dir": skill_dir,
    }


def resolve_llm_model(skill_meta: dict) -> str:
    """
    Resolve LLM model for an agent.

    Priority order:
      1. SKILL.md frontmatter `llm_model` field
      2. Env var BEEAI_LLM_MODEL_<AGENT_NAME> (e.g. BEEAI_LLM_MODEL_DEVOPS_AGENT)
      3. Global: Claude (if ANTHROPIC_API_KEY set) → Ollama fallback
    """
    # 1. Frontmatter override
    if skill_meta.get("llm_model"):
        return skill_meta["llm_model"]

    # 2. Per-agent env var
    agent_env_key = f"BEEAI_LLM_MODEL_{skill_meta['name'].upper()}"
    env_override = os.getenv(agent_env_key)
    if env_override:
        return env_override

    # 3. Global default (Claude primary → Ollama fallback)
    return get_llm_model()


def load_tools_from_skill(skill_dir: str) -> list:
    """
    Dynamically import tools.py and collect @tool-decorated functions.
    """
    tools_path = Path(skill_dir) / "tools.py"
    if not tools_path.exists():
        return []

    module_name = f"skill_tools_{Path(skill_dir).name.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, str(tools_path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    tools = []
    for attr_name in dir(module):
        if attr_name.startswith("_"):
            continue
        obj = getattr(module, attr_name)
        if isinstance(obj, BeeAITool):
            tools.append(obj)

    return tools


async def load_skill(skill_dir: str) -> RequirementAgent:
    """
    Load a skill directory into a configured RequirementAgent.

    Pipeline:
      1. Parse SKILL.md → metadata
      2. Resolve LLM (per-agent override or global)
      3. Load tools.py → custom @tool functions
      4. Create lazy MCP proxies → NO connection (deferred to first call)
      5. Parse guardrails → InputGuard, OutputGuard, ConditionalRequirements
      6. Build RequirementAgent with security constraints
    """
    meta = parse_skill_md(skill_dir)
    llm_model = resolve_llm_model(meta)

    logger.info("Loading skill: %s/SKILL.md", meta['display_name'])

    # Custom tools
    custom_tools = load_tools_from_skill(skill_dir)
    if custom_tools:
        logger.debug("  %d custom tool(s)", len(custom_tools))

    # Lazy MCP proxies — zero I/O at this point
    lazy_mcp = create_lazy_mcp_tools(meta)
    if lazy_mcp:
        names = ", ".join(p.name for p in lazy_mcp)
        logger.debug("  %d lazy MCP proxy: %s (deferred)", len(lazy_mcp), names)

    # LLM
    global_model = get_llm_model()
    if llm_model != global_model:
        logger.debug("  LLM: %s (override)", llm_model)
    else:
        logger.debug("  LLM: %s", llm_model)

    # Skill integrity check (ASI06) — verify SKILL.md hasn't been tampered with
    try:
        from beeai_security import SkillIntegrityGuard, SkillIntegrityConfig
        from pathlib import Path as _Path
        _manifest = _Path("skills/.integrity/checksums.json")
        if _manifest.exists():
            _integrity_guard = SkillIntegrityGuard(
                SkillIntegrityConfig(manifest_path=_manifest, strict=False)
            )
            _integrity_guard.verify(skill_dir)
    except ImportError:
        pass  # beeai_security not installed — skip integrity check

    # Guardrails
    from core.guardrails import (
        parse_guardrails_from_skill,
        build_requirements_from_guardrails,
        confirm_action,
    )

    guardrail_config = parse_guardrails_from_skill(meta["body"], meta["name"])

    all_tools = [ThinkTool()] + custom_tools + lazy_mcp

    # Add confirm_action tool if destructive confirmation required
    if guardrail_config.confirm_destructive:
        all_tools.append(confirm_action)
        logger.debug("  Guardrails: confirm_destructive=True, redact_pii=%s, max_tools=%d",
                     guardrail_config.redact_pii, guardrail_config.max_tool_calls)
    else:
        logger.debug("  Guardrails: redact_pii=%s, max_tools=%d",
                     guardrail_config.redact_pii, guardrail_config.max_tool_calls)

    # Build ConditionalRequirements from guardrail config
    requirements = build_requirements_from_guardrails(guardrail_config, all_tools)

    # Store guardrail config on the agent for use by the orchestrator
    agent = RequirementAgent(
        llm=ChatModel.from_name(llm_model),
        tools=all_tools,
        requirements=requirements,
        memory=TokenMemory(max_tokens=16 * 1024),
        role=meta["role"],
        name=meta["name"],
        description=meta["description"],
        instructions=meta["instructions"],
    )

    # Attach guardrail config as metadata for the orchestrator to use
    agent._guardrail_config = guardrail_config

    return agent


# ---------------------------------------------------------------------------
# Eval helpers
# ---------------------------------------------------------------------------

def discover_evals(skill_dir: str) -> dict | None:
    """Load evals/evals.json for a skill if it exists."""
    evals_path = Path(skill_dir) / "evals" / "evals.json"
    if not evals_path.exists():
        return None
    return json.loads(evals_path.read_text(encoding="utf-8"))
