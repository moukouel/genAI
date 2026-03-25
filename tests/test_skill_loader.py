"""Tests for core/skill_loader.py"""

import json
import os
from pathlib import Path

import pytest
from core.skill_loader import (
    discover_skills,
    parse_skill_md,
    resolve_llm_model,
    load_tools_from_skill,
    discover_evals,
)


class TestDiscoverSkills:
    def test_finds_skill_with_skill_md(self, skills_dir):
        found = discover_skills(skills_dir)
        assert len(found) >= 1
        assert any("test-agent" in s for s in found)

    def test_skips_scaffold_generator(self, tmp_path):
        # Create a scaffold-generator directory
        sg = tmp_path / "scaffold-generator"
        sg.mkdir()
        (sg / "SKILL.md").write_text("---\nname: scaffold-generator\n---\n")

        found = discover_skills(str(tmp_path))
        assert not any("scaffold-generator" in s for s in found)

    def test_skips_dirs_without_skill_md(self, tmp_path):
        (tmp_path / "no-skill").mkdir()
        found = discover_skills(str(tmp_path))
        assert len(found) == 0

    def test_returns_empty_for_missing_dir(self):
        found = discover_skills("/nonexistent/path")
        assert found == []

    def test_returns_sorted(self, tmp_path):
        for name in ["charlie", "alpha", "bravo"]:
            d = tmp_path / name
            d.mkdir()
            (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n")

        found = discover_skills(str(tmp_path))
        names = [Path(f).name for f in found]
        assert names == sorted(names)


class TestParseSkillMd:
    def test_parses_frontmatter(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert meta["display_name"] == "test-agent"
        assert "test agent" in meta["description"].lower() or "test" in meta["description"].lower()

    def test_extracts_role(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert meta["role"] == "Test Specialist"

    def test_extracts_agent_name(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert meta["name"] == "test_agent"

    def test_extracts_instructions(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert "test agent" in meta["instructions"].lower()

    def test_extracts_llm_model(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert meta["llm_model"] == "ollama:granite3.3:8b"

    def test_extracts_mcp_env_vars(self, skill_dir):
        meta = parse_skill_md(skill_dir)
        assert "BRAVE_API_KEY" in meta["mcp_env_vars"]

    def test_raises_for_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            parse_skill_md(str(tmp_path / "nonexistent"))

    def test_handles_no_frontmatter(self, tmp_path):
        d = tmp_path / "bare"
        d.mkdir()
        (d / "SKILL.md").write_text("# Just a heading\n\nSome content.")
        meta = parse_skill_md(str(d))
        assert meta["name"] == "bare"

    def test_multiline_description(self, tmp_path):
        d = tmp_path / "multi"
        d.mkdir()
        (d / "SKILL.md").write_text(
            "---\n"
            "name: multi\n"
            "description: >-\n"
            "  This is a long\n"
            "  multi-line description.\n"
            "---\n"
            "\n# Multi\n"
        )
        meta = parse_skill_md(str(d))
        assert "long" in meta["description"]
        assert "multi-line" in meta["description"]


class TestResolveLlmModel:
    def test_frontmatter_override(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL_TEST_AGENT", raising=False)
        meta = {"name": "test_agent", "llm_model": "anthropic:claude-4.6-sonnet"}
        assert resolve_llm_model(meta) == "anthropic:claude-4.6-sonnet"

    def test_env_var_override(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL_TEST_AGENT", "openai:gpt-4o")
        meta = {"name": "test_agent", "llm_model": ""}
        assert resolve_llm_model(meta) == "openai:gpt-4o"

    def test_falls_back_to_global(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL_TEST_AGENT", raising=False)
        monkeypatch.setenv("BEEAI_LLM_MODEL", "ollama:llama3.3")
        meta = {"name": "test_agent", "llm_model": ""}
        assert resolve_llm_model(meta) == "ollama:llama3.3"

    def test_priority_order(self, monkeypatch):
        # Frontmatter wins over env var
        monkeypatch.setenv("BEEAI_LLM_MODEL_TEST_AGENT", "openai:gpt-4o")
        meta = {"name": "test_agent", "llm_model": "anthropic:claude-4.6-sonnet"}
        assert resolve_llm_model(meta) == "anthropic:claude-4.6-sonnet"


class TestLoadToolsFromSkill:
    def test_loads_tools_from_tools_py(self, skill_dir):
        tools = load_tools_from_skill(skill_dir)
        assert len(tools) >= 1
        names = [t.name for t in tools]
        assert "test_tool" in names

    def test_returns_empty_for_missing_tools_py(self, tmp_path):
        d = tmp_path / "no-tools"
        d.mkdir()
        (d / "SKILL.md").write_text("---\nname: no-tools\n---\n")
        tools = load_tools_from_skill(str(d))
        assert tools == []


class TestDiscoverEvals:
    def test_finds_evals(self, skill_dir):
        evals = discover_evals(skill_dir)
        assert evals is not None
        assert evals["skill_name"] == "test-agent"
        assert len(evals["evals"]) == 1

    def test_returns_none_for_no_evals(self, tmp_path):
        d = tmp_path / "no-evals"
        d.mkdir()
        (d / "SKILL.md").write_text("---\nname: no-evals\n---\n")
        assert discover_evals(str(d)) is None
