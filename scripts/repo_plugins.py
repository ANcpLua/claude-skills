"""The plugins in plugins/ and their skills, for the scripts that go through every plugin of this repository.

Two plugins since 2026-12-15, `ancplua` and `crew`. The marketplace lists the ones claude.ai can run, which leaves
out those in MAC_ONLY since 2026-12-31 (docs/specs/crew.md, Distribution).
On the Mac every skill of every plugin is linked side by side into ~/.claude/skills, so a skill's name is
unique across plugins; check_skills.py checks both.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Plugins only the Mac can run, with the reason. The marketplace doesn't list them.
MAC_ONLY = {
    "crew": "read from the clone through ~/.claude/skills/crew and ~/.local/bin/crew; claude.ai, Cowork and cloud "
            "sessions can't run it (it needs tmux, agy and agent-mail)",
}


def plugins(root: Path = ROOT) -> list[str]:
    """Every folder in plugins/, by name. Claude Code loads a plugin folder without a .claude-plugin/plugin.json
    (`claude plugin validate` passed one, CLI 2.1.347, 2026-12-15), so a folder counts without it and
    check_skills.py asks for the manifest instead of skipping the folder."""
    folder = root / "plugins"
    return sorted(path.name for path in folder.iterdir() if path.is_dir() and not path.name.startswith(".")) if folder.is_dir() else []


def skill_folders(root: Path = ROOT) -> list[Path]:
    """Every skill folder (one with a SKILL.md) of every plugin, plugin by plugin."""
    return [folder for plugin in plugins(root)
            for folder in sorted((root / "plugins" / plugin / "skills").glob("*"))
            if (folder / "SKILL.md").is_file()]


def skills(root: Path = ROOT) -> dict[str, Path]:
    """Every skill's folder by the skill's name."""
    return {folder.name: folder for folder in skill_folders(root)}
