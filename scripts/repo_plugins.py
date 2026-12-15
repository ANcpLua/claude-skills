"""The plugins in plugins/ and their skills, for the scripts that go through every plugin of this repository.

Since 2026-12-15 the marketplace has two plugins, `ancplua` and `crew` (docs/specs/crew.md, Distribution).
On the Mac every skill of every plugin is linked side by side into ~/.claude/skills, so a skill's name is
unique across plugins; check_skills.py checks that.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def plugins(root: Path = ROOT) -> list[str]:
    """Every folder in plugins/ that holds a .claude-plugin/plugin.json, by name."""
    return sorted(manifest.parents[1].name for manifest in (root / "plugins").glob("*/.claude-plugin/plugin.json"))


def skill_folders(root: Path = ROOT) -> list[Path]:
    """Every skill folder (one with a SKILL.md) of every plugin, plugin by plugin."""
    return [folder for plugin in plugins(root)
            for folder in sorted((root / "plugins" / plugin / "skills").glob("*"))
            if (folder / "SKILL.md").is_file()]


def skills(root: Path = ROOT) -> dict[str, Path]:
    """Every skill's folder by the skill's name."""
    return {folder.name: folder for folder in skill_folders(root)}
