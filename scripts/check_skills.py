#!/usr/bin/env python3
"""Check the manifests and every skill's frontmatter against the rules claude.ai enforces on skills.

claude.ai accepts only the Agent Skills spec keys, a `name` of lowercase letters, digits and
hyphens that matches the folder, and a `description` of at most 1,024 characters
(claude.com/docs/skills/how-to and code.claude.com/docs/en/skills, as of 2026-11-28).
A description also holds no angle brackets: the sync of 2026-11-30 (commit b9b9aa0) warned that
`ref api <PackageId>` in dotnet-package-api was an XML tag and stored the description on claude.ai
without the brackets, while Claude Code read the full text from the file.

It goes through every plugin in plugins/ (scripts/repo_plugins.py): each needs an entry in the marketplace,
or nothing loads it, and a skill's name is unique across plugins, because the Mac links all of them side by
side into ~/.claude/skills.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from repo_plugins import plugins, skill_folders

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}


def frontmatter(path: Path) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    if not match:
        raise ValueError("no frontmatter")
    fields: dict[str, str] = {}
    key = None
    for line in match.group(1).split("\n"):
        top = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if top:
            key = top.group(1)
            fields[key] = top.group(2)
        elif key and line.startswith(" "):
            fields[key] += " " + line.strip()
    return fields


def text(value: str) -> str:
    value = value.strip()
    if value.startswith('"'):
        return json.loads(value)
    if value[:1] in {">", "|"}:
        value = value[1:].lstrip("-+")
    return " ".join(value.split())


def main() -> int:
    problems = []
    marketplace = ROOT / ".claude-plugin/marketplace.json"
    names = plugins(ROOT)
    for manifest in [marketplace, *(ROOT / "plugins" / name / ".claude-plugin/plugin.json" for name in names)]:
        try:
            json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            problems.append(f"{manifest.relative_to(ROOT)}: {error}")
    try:
        listed = {entry.get("source") for entry in json.loads(marketplace.read_text(encoding="utf-8")).get("plugins", [])}
    except (OSError, json.JSONDecodeError):
        listed = set()
    problems += [f"plugins/{name}: not in .claude-plugin/marketplace.json, so nothing loads it"
                 for name in names if f"./plugins/{name}" not in listed]
    folders = skill_folders(ROOT)
    problems += [f"skill name {name!r} is in {count} plugins; ~/.claude/skills on the Mac holds one"
                 for name, count in sorted(Counter(folder.name for folder in folders).items()) if count > 1]
    skills = [folder / "SKILL.md" for folder in folders]
    for skill in skills:
        where = skill.relative_to(ROOT)
        try:
            fields = frontmatter(skill)
        except ValueError as error:
            problems.append(f"{where}: {error}")
            continue
        if extra := sorted(set(fields) - ALLOWED):
            problems.append(f"{where}: keys claude.ai rejects: {', '.join(extra)}")
        name = fields.get("name", "").strip()
        if not re.fullmatch(r"[a-z0-9-]{1,64}", name) or name != skill.parent.name:
            problems.append(f"{where}: name {name!r} must match the folder in lowercase letters, digits and hyphens")
        description = text(fields.get("description", ""))
        if not description or len(description) > 1024:
            problems.append(f"{where}: description has {len(description)} characters; 1 to 1,024 allowed")
        if "<" in description or ">" in description:
            problems.append(f"{where}: description contains < or >, which claude.ai removes as an XML tag")
    for problem in problems:
        print(problem)
    print(f"{len(skills)} skills in {len(names)} plugins checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
