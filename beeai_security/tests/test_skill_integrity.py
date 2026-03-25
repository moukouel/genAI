"""Tests for SkillIntegrityGuard (ASI06)."""

import json
import warnings
from pathlib import Path

import pytest

from beeai_security import SkillIntegrityGuard, SkillIntegrityConfig, SecurityError


@pytest.fixture
def tmp_skill(tmp_path):
    """Create a minimal skill directory with SKILL.md and tools.py."""
    skill_dir = tmp_path / "test-agent"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("---\nname: test-agent\n---\nTest skill.", encoding="utf-8")
    (skill_dir / "tools.py").write_text("# tools\n", encoding="utf-8")
    return skill_dir


@pytest.fixture
def manifest_path(tmp_path):
    return tmp_path / ".integrity" / "checksums.json"


class TestSkillIntegrityGuard:
    def _guard(self, manifest_path, strict=True):
        return SkillIntegrityGuard(SkillIntegrityConfig(
            manifest_path=manifest_path, strict=strict
        ))

    def test_verify_matching_checksums_passes(self, tmp_skill, manifest_path):
        g = self._guard(manifest_path)
        g.register(tmp_skill)
        assert g.verify(tmp_skill) is True

    def test_verify_tampered_skill_md_raises(self, tmp_skill, manifest_path):
        g = self._guard(manifest_path)
        g.register(tmp_skill)
        # Tamper
        (tmp_skill / "SKILL.md").write_text("TAMPERED CONTENT", encoding="utf-8")
        with pytest.raises(SecurityError) as exc_info:
            g.verify(tmp_skill)
        assert exc_info.value.owasp_ref == "ASI06"
        assert "mismatch" in str(exc_info.value).lower()

    def test_verify_missing_from_manifest_raises(self, tmp_skill, manifest_path):
        g = self._guard(manifest_path)
        # Don't register — manifest empty
        with pytest.raises(SecurityError) as exc_info:
            g.verify(tmp_skill)
        assert "not found" in str(exc_info.value).lower()

    def test_verify_strict_false_warns_instead(self, tmp_skill, manifest_path):
        g = self._guard(manifest_path, strict=False)
        # Tamper after register
        g.register(tmp_skill)
        (tmp_skill / "SKILL.md").write_text("TAMPERED", encoding="utf-8")
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            g.verify(tmp_skill)
        assert any("mismatch" in str(warning.message).lower() for warning in w)

    def test_generate_manifest_creates_file(self, tmp_path, manifest_path):
        skills_dir = tmp_path / "skills"
        skills_dir.mkdir()
        agent_dir = skills_dir / "my-agent"
        agent_dir.mkdir()
        (agent_dir / "SKILL.md").write_text("---\nname: my-agent\n---", encoding="utf-8")

        SkillIntegrityGuard.generate_manifest(
            skills_dir,
            SkillIntegrityConfig(manifest_path=manifest_path),
        )
        assert manifest_path.exists()
        data = json.loads(manifest_path.read_text())
        assert "my-agent" in data
        assert "SKILL.md" in data["my-agent"]

    def test_register_updates_manifest(self, tmp_skill, manifest_path):
        g = self._guard(manifest_path)
        g.register(tmp_skill)
        data = json.loads(manifest_path.read_text())
        assert "test-agent" in data
        assert "SKILL.md" in data["test-agent"]
        assert "tools.py" in data["test-agent"]
