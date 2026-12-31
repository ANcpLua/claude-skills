#!/usr/bin/env python3
"""Check the manifests and every skill's frontmatter against the rules claude.ai enforces on skills.

claude.ai accepts only the Agent Skills spec keys, a `name` of lowercase letters, digits and
hyphens that matches the folder, and a `description` of at most 1,024 characters
(claude.com/docs/skills/how-to and code.claude.com/docs/en/skills, as of 2026-11-28).
A description also holds no angle brackets: the sync of 2026-11-30 (commit b9b9aa0) warned that
`ref api <PackageId>` in one description was an XML tag and stored the description on claude.ai
without the brackets, while Claude Code read the full text from the file.

It goes through every plugin in plugins/ (scripts/repo_plugins.py): each needs an entry in the marketplace,
or claude.ai can't load it, except those in MAC_ONLY, which have none, because claude.ai would offer what it
can't run. A skill's name is unique across plugins, because the Mac links all of them side by side into
~/.claude/skills.

No manifest names a `version`: nobody raises it, claude.ai counts its own, and Claude Code keeps a plugin
installed from GitHub on its first copy until the number changes. Without one the commit is the version
(code.claude.com/docs/en/plugins/loading.md, How Claude Code computes the version, read 2026-12-31).

A file two skill folders share is kept as a byte-identical copy in each (COPIES), so that every folder still
works as a plain directory copy; the check fails when the copies differ, one is missing, or a copy turns up
that COPIES doesn't list.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from repo_plugins import MAC_ONLY, plugins, skill_folders

ROOT = Path(__file__).resolve().parents[1]
MARKETPLACE = ".claude-plugin/marketplace.json"
ALLOWED = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
# File name -> every copy of it. The tmux core of crew's workers and tgc's fleet since 2026-12-15
# (docs/specs/crew.md, One tmux core).
COPIES = {
    "tmux_core.py": ("plugins/crew/skills/crew/scripts/tmux_core.py", "plugins/ancplua/skills/tgc/tmux_core.py"),
}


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


def copy_problems(root: Path) -> list[str]:
    """What keeps the copies in COPIES from being one file: a copy that differs, one that is a link (a plain copy of
    its folder would lose it), one that is missing, and one anywhere in the repository that COPIES doesn't list. A
    repository without any file of that name has nothing to keep in step."""
    problems = []
    for name, paths in COPIES.items():
        found = sorted(str(f.relative_to(root)) for f in root.rglob(name)
                       if ".git" not in f.relative_to(root).parts and (f.is_file() or f.is_symlink()))
        if not found:
            continue
        present = [path for path in paths if (root / path).is_file()]
        problems += [f"{path}: missing; {name} is kept as a copy in {len(paths)} skill folders (COPIES)"
                     for path in paths if path not in present]
        problems += [f"{path}: a link; {name} is kept as a plain copy, so its folder works copied alone"
                     for path in paths if (root / path).is_symlink()]
        problems += [f"{other}: a copy of {name} that COPIES doesn't list, so nothing keeps it in step"
                     for other in found if other not in paths]
        if len({(root / path).read_bytes() for path in present}) > 1:
            problems.append(f"{name} differs between {' and '.join(present)}; change one, copy it over the others "
                            f"and run the tests of each folder")
    return problems


def main() -> int:
    problems = []
    names = plugins(ROOT)
    manifests = {}
    for path in [MARKETPLACE, *(f"plugins/{name}/.claude-plugin/plugin.json" for name in names)]:
        try:
            manifests[path] = json.loads((ROOT / path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            problems.append(f"{path}: {error}")
    entries = manifests.get(MARKETPLACE, {}).get("plugins", [])
    listed = {entry.get("source") for entry in entries}
    problems += [f"plugins/{name}: not in {MARKETPLACE}, so claude.ai can't load it"
                 for name in names if name not in MAC_ONLY and f"./plugins/{name}" not in listed]
    problems += [f"plugins/{name}: in {MARKETPLACE}, though only the Mac can run it (MAC_ONLY)"
                 for name in names if name in MAC_ONLY and f"./plugins/{name}" in listed]
    problems += [f"{path}: names a version, which keeps an install from GitHub on its first copy; leave it out"
                 for path, manifest in manifests.items()
                 if any("version" in part for part in (entries if path == MARKETPLACE else [manifest]))]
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
    problems += copy_problems(ROOT)
    for problem in problems:
        print(problem)
    print(f"{len(skills)} skills in {len(names)} plugins checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
