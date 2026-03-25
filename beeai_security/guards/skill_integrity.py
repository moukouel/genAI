"""
SkillIntegrityGuard — OWASP ASI06
===================================
Startup guard that verifies SHA-256 checksums of SKILL.md (and tools.py)
against a trusted manifest file, detecting supply-chain tampering before
any agent is loaded.

This is NOT a runtime BeeAI middleware — it is called synchronously by
``core/skill_loader.py`` inside ``load_skill()`` before the agent is built.
"""

from __future__ import annotations

import hashlib
import json
import logging
import warnings
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from beeai_security._types import SecurityError

logger = logging.getLogger(__name__)

# Files to checksum within each skill directory
_GUARDED_FILES = ("SKILL.md", "tools.py")

# Default manifest location (relative to project root)
_DEFAULT_MANIFEST = Path("skills/.integrity/checksums.json")


class SkillIntegrityConfig(BaseModel):
    manifest_path: Path = _DEFAULT_MANIFEST
    algorithm: str = "sha256"
    strict: bool = True
    """
    When True (default) a checksum mismatch raises SecurityError.
    When False it emits a warning so development can proceed.
    """
    guarded_files: list[str] = list(_GUARDED_FILES)


class SkillIntegrityGuard:
    """
    Startup guard — verifies skill file checksums before agent construction.

    OWASP: ASI06 (Supply Chain Compromise)

    Typical usage in ``skill_loader.py``::

        guard = SkillIntegrityGuard()
        guard.verify(skill_dir)   # raises SecurityError on tamper

    To initialise a new manifest::

        SkillIntegrityGuard.generate_manifest("skills")
    """

    owasp_ref = "ASI06"

    def __init__(self, config: SkillIntegrityConfig | None = None, **kwargs: Any) -> None:
        if config is None:
            manifest_path = kwargs.get("manifest_path", _DEFAULT_MANIFEST)
            config = SkillIntegrityConfig(manifest_path=Path(manifest_path))
        self.config = config
        self._manifest: dict[str, dict[str, str]] | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def verify(self, skill_dir: str | Path) -> bool:
        """
        Verify all guarded files in *skill_dir* against the stored manifest.

        Returns True if all checksums match.
        Raises SecurityError (strict=True) or logs a warning (strict=False).
        """
        skill_dir = Path(skill_dir)
        skill_name = skill_dir.name
        manifest = self._load_manifest()

        if skill_name not in manifest:
            msg = (
                f"Skill '{skill_name}' not found in integrity manifest "
                f"({self.config.manifest_path}). Run generate_manifest() first."
            )
            if self.config.strict:
                raise SecurityError("SkillIntegrityGuard", msg, self.owasp_ref)
            warnings.warn(f"[ASI06] {msg}", stacklevel=2)
            return False

        expected = manifest[skill_name]
        for filename in self.config.guarded_files:
            file_path = skill_dir / filename
            if not file_path.exists():
                if filename in expected:
                    msg = f"Guarded file '{skill_name}/{filename}' is missing"
                    self._handle_violation(msg)
                continue
            actual = self._checksum(file_path)
            if filename in expected and actual != expected[filename]:
                msg = (
                    f"Checksum mismatch: {skill_name}/{filename} "
                    f"(expected {expected[filename][:12]}…, got {actual[:12]}…)"
                )
                self._handle_violation(msg)

        return True

    def register(self, skill_dir: str | Path) -> None:
        """
        Compute and store checksums for a single skill directory.
        Creates or updates the manifest file.
        """
        skill_dir = Path(skill_dir)
        skill_name = skill_dir.name
        manifest = self._load_manifest()

        entry: dict[str, str] = {}
        for filename in self.config.guarded_files:
            fp = skill_dir / filename
            if fp.exists():
                entry[filename] = self._checksum(fp)

        manifest[skill_name] = entry
        self._save_manifest(manifest)
        logger.info("[ASI06] Registered checksums for skill '%s'", skill_name)

    @classmethod
    def generate_manifest(cls, skills_dir: str | Path, config: SkillIntegrityConfig | None = None) -> None:
        """
        Walk *skills_dir* and generate a fresh checksums.json manifest.
        Overwrites any existing manifest.
        """
        guard = cls(config)
        skills_path = Path(skills_dir)
        skip = {"scaffold-generator"}
        manifest: dict[str, dict[str, str]] = {}

        for entry in sorted(skills_path.iterdir()):
            if entry.is_dir() and entry.name not in skip and (entry / "SKILL.md").exists():
                entry_data: dict[str, str] = {}
                for filename in guard.config.guarded_files:
                    fp = entry / filename
                    if fp.exists():
                        entry_data[filename] = guard._checksum(fp)
                manifest[entry.name] = entry_data
                logger.info("[ASI06] Checksummed '%s'", entry.name)

        guard._save_manifest(manifest)
        print(f"[SkillIntegrityGuard] Manifest written to {guard.config.manifest_path}")

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load_manifest(self) -> dict[str, dict[str, str]]:
        if self._manifest is not None:
            return self._manifest
        mp = self.config.manifest_path
        if not mp.exists():
            self._manifest = {}
            return self._manifest
        self._manifest = json.loads(mp.read_text(encoding="utf-8"))
        return self._manifest

    def _save_manifest(self, manifest: dict) -> None:
        mp = self.config.manifest_path
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        self._manifest = manifest

    def _checksum(self, file_path: Path) -> str:
        h = hashlib.new(self.config.algorithm)
        h.update(file_path.read_bytes())
        return h.hexdigest()

    def _handle_violation(self, msg: str) -> None:
        if self.config.strict:
            raise SecurityError("SkillIntegrityGuard", msg, self.owasp_ref)
        warnings.warn(f"[ASI06] {msg}", stacklevel=3)
