"""
Shared test fixtures for the BeeAI MAS template test suite.
"""

import os
import sys
import tempfile
import json
from pathlib import Path

import pytest

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Set test-safe defaults before any core imports
os.environ.setdefault("BEEAI_LLM_MODEL", "ollama:granite3.3:8b")
os.environ.setdefault("OTEL_ENABLED", "false")


@pytest.fixture
def sample_skill_md():
    """Return a minimal valid SKILL.md content string."""
    return (
        "---\n"
        "name: test-agent\n"
        "description: A test agent for unit tests.\n"
        "llm_model: ollama:granite3.3:8b\n"
        "---\n"
        "\n"
        "# Test Agent Skill\n"
        "\n"
        "## Agent Identity\n"
        "\n"
        "- **Role**: Test Specialist\n"
        "- **Name**: `test_agent`\n"
        "\n"
        "## Instructions for the Agent\n"
        "\n"
        "You are a test agent. Think first, then respond.\n"
        "\n"
        "## Custom Tools\n"
        "\n"
        "No custom tools.\n"
        "\n"
        "## MCP Tools\n"
        "\n"
        "| MCP Server | Transport | Command / URL | Required Env Var |\n"
        "|------------|-----------|---------------|------------------|\n"
        "| Brave Search | stdio | `npx -y @anthropic-ai/brave-search-mcp-server` | `BRAVE_API_KEY` |\n"
        "\n"
        "## Guardrails\n"
        "\n"
        "- **redact_pii**: true\n"
        "- **max_tool_calls**: 8\n"
        "- **confirm_destructive**: false\n"
    )


@pytest.fixture
def sample_tools_py():
    """Return a minimal tools.py content string."""
    return (
        'from beeai_framework.tools import tool\n'
        'from beeai_framework.tools.types import StringToolOutput\n'
        '\n'
        '@tool\n'
        'def test_tool(input_text: str) -> StringToolOutput:\n'
        '    """A test tool."""\n'
        '    return StringToolOutput(result=f"Processed: {input_text}")\n'
    )


@pytest.fixture
def sample_evals_json():
    """Return a minimal evals.json content."""
    return {
        "skill_name": "test-agent",
        "evals": [
            {
                "id": 1,
                "prompt": "Test prompt",
                "expected_output": "Test output",
                "expectations": [
                    "Response is not empty",
                    "Response is relevant"
                ]
            }
        ]
    }


@pytest.fixture
def skill_dir(tmp_path, sample_skill_md, sample_tools_py, sample_evals_json):
    """Create a temporary skill directory with SKILL.md, tools.py, and evals."""
    skill_path = tmp_path / "test-agent"
    skill_path.mkdir()
    (skill_path / "SKILL.md").write_text(sample_skill_md)
    (skill_path / "tools.py").write_text(sample_tools_py)

    evals_dir = skill_path / "evals"
    evals_dir.mkdir()
    (evals_dir / "evals.json").write_text(json.dumps(sample_evals_json))

    return str(skill_path)


@pytest.fixture
def skills_dir(tmp_path, skill_dir):
    """Create a skills/ directory containing one skill (for discover_skills tests)."""
    # skill_dir is already inside tmp_path, but discover_skills expects a parent
    # Rearrange: create skills/ parent with the skill inside
    skills_root = tmp_path / "skills"
    skills_root.mkdir(exist_ok=True)

    import shutil
    dest = skills_root / "test-agent"
    if not dest.exists():
        shutil.copytree(skill_dir, str(dest))

    return str(skills_root)
