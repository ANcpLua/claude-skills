#!/usr/bin/env python3
"""Pick the skills a merge changed for Gemini Web, and summarize an export for the job summary.

Gemini Web has no marketplace sync (2026-12-06): a changed skill reaches it only through
Skills > the skill > More > Replace skill, one upload per skill. The workflow
.github/workflows/gemini-web-export.yml uses this script to export only the skills a push changed,
with scripts/export_gemini_web.py, and to say which ones to replace.

  pick:    python3 scripts/gemini_web_changed.py pick --before SHA [--after SHA] | --all
  summary: python3 scripts/gemini_web_changed.py summary PICK_JSON [MANIFEST_JSON]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_gemini_web as exporter  # noqa: E402

SKILL_PATH = re.compile(r"^plugins/[^/]+/skills/([^/]+)/")  # a skill folder of any plugin
# A change to the export itself changes every exported skill.
EXPORT_ALL_PATHS = {
    "scripts/export_gemini_web.py",
    "scripts/gemini_web_changed.py",
    ".github/workflows/gemini-web-export.yml",
}


def changed_paths(before: str, after: str, root: Path = ROOT) -> list[str] | None:
    """Paths changed between two commits, or None when `before` is not a usable commit (first push, force push)."""
    if not before or set(before) == {"0"}:
        return None
    probe = subprocess.run(["git", "cat-file", "-e", f"{before}^{{commit}}"], cwd=root, capture_output=True)
    if probe.returncode != 0:
        return None
    out = subprocess.run(["git", "diff", "--name-only", before, after], cwd=root, check=True,
                         capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line]


def pick(paths: list[str] | None, present: Iterable[str] = exporter.SKILLS) -> dict:
    """Which skills to export, which changed skills stay out of Gemini Web, and why. `present` names the skills
    the tree holds after the change."""
    if paths is None or any(p in EXPORT_ALL_PATHS for p in paths):
        changed = set(exporter.DEFAULT_SKILLS)
        reason = "all" if paths is None else "export changed"
    else:
        changed = {match.group(1) for p in paths if (match := SKILL_PATH.match(p))}
        reason = "changed skills"
    changed &= set(present)  # a deleted skill has nothing to export
    return {
        "reason": reason,
        "export": sorted(changed & set(exporter.DEFAULT_SKILLS)),
        "excluded": {name: exporter.EXCLUDED_SKILLS[name] for name in sorted(changed & set(exporter.EXCLUDED_SKILLS))},
        "unlisted": sorted(changed - set(exporter.DEFAULT_SKILLS) - set(exporter.EXCLUDED_SKILLS)),
    }


def summary(picked: dict, manifest: dict | None) -> str:
    lines = ["## Skills for Gemini Web", ""]
    if not picked["export"]:
        lines.append("No Gemini Web skill changed, so nothing needs replacing in Gemini.")
    else:
        lines += [
            "On Alexander's Mac, a Claude Code session with Claude in Chrome syncs these via the Mac skill",
            "`gemini-web-skill-sync` (it hashes Gemini Web's installed copies, replaces only stale ones, and",
            "verifies; `agy` mails a Claude Code session with `Report to:`).",
            "",
            "Manual fallback: download the `gemini-web-skills` artifact of this run. In Gemini Web, open Skills,",
            "then for each skill below: the skill > More > Replace skill, upload its `.zip`, then the skill >",
            "More > Install, because Replace takes it out of Installed. Reload after about 10 seconds to see the change.",
            "",
            "| Skill | Files exported | Wrapped examples | Dangling links |",
            "| --- | ---: | ---: | ---: |",
        ]
        by_name = {s["skill"]: s for s in (manifest or {}).get("skills", [])}
        for name in picked["export"]:
            info = by_name.get(name)
            if info is None:
                lines.append(f"| `{name}` | export missing | | |")
            else:
                lines.append(f"| `{name}` | {info['exportedFiles']} of {info['sourceFiles']} | {len(info['wrapped'])} "
                             f"| {len(info['danglingLinks'])} |")
    if picked["excluded"]:
        lines += ["", "Changed, but not for Gemini Web:", ""]
        lines += [f"- `{name}`: {why}" for name, why in picked["excluded"].items()]
    if picked["unlisted"]:
        lines += ["", "Changed, but in neither list of `scripts/export_gemini_web.py` (add each to DEFAULT_SKILLS "
                  "or EXCLUDED_SKILLS):", ""]
        lines += [f"- `{name}`" for name in picked["unlisted"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pick")
    p.add_argument("--before", default="")
    p.add_argument("--after", default="HEAD")
    p.add_argument("--all", action="store_true")
    s = sub.add_parser("summary")
    s.add_argument("pick_json", type=Path)
    s.add_argument("manifest_json", type=Path, nargs="?")
    args = parser.parse_args(argv)
    if args.command == "pick":
        print(json.dumps(pick(None if args.all else changed_paths(args.before, args.after)), indent=2))
    else:
        manifest = None
        if args.manifest_json and args.manifest_json.is_file():
            manifest = json.loads(args.manifest_json.read_text(encoding="utf-8"))
        sys.stdout.write(summary(json.loads(args.pick_json.read_text(encoding="utf-8")), manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
