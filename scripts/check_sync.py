#!/usr/bin/env python3
"""Check on the Mac that every skill of this repository loads exactly once: on the Mac from this clone, elsewhere
from the account copy of `main`.

Invariants, each reported as PASS or FAIL:

1. Settings: plugin sync and skill sync are both on in ~/.claude/settings.json, so everything
   the account holds also reaches Claude Code.
2. One pipe: since 2026-12-13 the Mac reads the skills from the clone `~/RiderProjects/claude-skills`:
   each skill folder is linked into ~/.claude/skills (`link-skills` in the dotfiles), `ancplua@synced`
   is off, and no enabled plugin of a synced name comes from a marketplace on this Mac. Claude Code
   picks up a SKILL.md edit behind such a link within a running session (code.claude.com/docs/en/skills,
   read and measured 2026-12-13), while a synced plugin changes only at the next start.
3. No drift: the synced `ancplua` files, the account copy the other surfaces load, equal
   `plugins/ancplua` at `origin/main`; Claude Code still downloads them while the plugin is off
   (measured 2026-12-13: 0062 to 0063 at one start). The clone is on `main` at `origin/main`.
4. No duplicates: no personal skill in ~/.claude/skills other than those links has the name of a
   skill in the plugin, `ancplua@synced` doesn't load beside them, and no synced Anthropic skill that
   Claude Code loads has the name of one it ships itself (deep-research).
5. No account-only skills: every skill on the account is either Anthropic's or comes from this
   repository. A skill created and saved on claude.ai is adopted with scripts/adopt_account_skill.py
   and then removed from Customize > Skills.
6. No dead settings: every `skillOverrides` entry for a synced skill and every `enabledPlugins`
   entry names something that exists, so removing an item on claude.ai leaves no stale switch.
   Declined skills are exempt: their `"off"` entry stays as a guard in case they come back.
7. No memory: auto memory is off, no memory file exists for any project or subagent, and no
   declined skill (import-memory, doc-coauthoring) is on the account. Since 2026-11-28 Claude
   keeps no memory and imports none; the lessons live in the instructions and code.

It also lists synced plugins that bring hooks, MCP or LSP servers or executables, because Claude
Code runs those on this Mac with full trust while claude.ai chat ignores them.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
ANTHROPIC_SOURCES = {"anthropic", "anthropic-example"}
DECLINED = {"import-memory", "doc-coauthoring"}  # removed for good on 2026-11-28
REPO = Path(__file__).resolve().parents[1]
PLUGIN = "ancplua"
SYNCED = HOME / ".claude/plugins/synced"
CLONE = Path(os.environ.get("CHECK_SYNC_CLONE") or HOME / "RiderProjects/claude-skills")
SKILLS_DIR = HOME / ".claude/skills"
IGNORED = {".in_use", ".DS_Store"}
EXECUTABLE_PARTS = ["hooks", ".mcp.json", ".lsp.json", "bin", "monitors"]


def synced_plugins() -> dict[str, tuple[Path, dict]]:
    """Map each synced plugin's name to the folder Claude Code loads and its entry in the bucket manifest.

    The folder comes from `claude plugin list --json`. An update can land in a folder such as
    ancplua~g2 while sessions still use the old copy, and a later update can return to the plain
    name (both observed 2026-11-28), so the folder name alone doesn't say which copy is current.
    """
    listed = json.loads(subprocess.run(["claude", "plugin", "list", "--json"], check=True,
                                       capture_output=True, text=True).stdout)
    entries = {entry["name"]: entry for manifest in SYNCED.glob("*/manifest.json")
               for entry in json.loads(manifest.read_text()).get("plugins", [])}
    found: dict[str, tuple[Path, dict]] = {}
    for plugin in listed:
        if not plugin["id"].endswith("@synced"):
            continue
        folder = Path(plugin["installPath"])
        base = folder.name.split("~g", 1)[0]
        found[plugin["id"][:-len("@synced")]] = (folder, entries.get(base, {}))
    return found


def loaded_skill_names() -> list[str] | None:
    """The skill names a fresh Claude Code session reports in its init event, read before any model call. None when
    the session ended before that event (an error, a prompt), so nothing was read."""
    command = ["claude", "-p", "--max-turns", "1", "--output-format", "stream-json", "--verbose",
               "--settings", '{"disableAllHooks":true}', "ok"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                          cwd=os.environ.get("TMPDIR", "/tmp")) as process:
        try:
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "system" and event.get("subtype") == "init":
                    return [s if isinstance(s, str) else s.get("name", "") for s in event.get("skills", [])]
        finally:
            process.kill()
    return None


def unlinked(skills: set[str], skills_dir: Path, clone: Path) -> list[str]:
    """The plugin skills that ~/.claude/skills doesn't link to their folder in the clone."""
    folder = (clone / f"plugins/{PLUGIN}/skills").resolve()
    return sorted(name for name in skills
                  if not ((skills_dir / name).is_symlink() and (skills_dir / name).resolve() == folder / name))


def duplicates(personal: list[str], loaded: list[str] | None) -> tuple[bool, str]:
    """Invariant 4 from the personal skills that share a plugin skill's name without being its link to the
    clone, and the skills Claude Code loads."""
    names = set(loaded or [])
    twice = sorted(name.split(":", 1)[1] for name in names
                   if name.startswith("anthropic-skills:") and name.split(":", 1)[1] in names)
    beside = sorted(name.split(":", 1)[1] for name in names
                    if name.startswith(f"{PLUGIN}:") and name.split(":", 1)[1] in names)
    return (loaded is not None and not personal and not twice and not beside,
            "no duplicates: no personal skill but the clone's links shares a name with the plugin, no synced skill repeats a bundled one"
            + ("; could not read the loaded skills: `claude -p` ended before its init event" if loaded is None else "")
            + (f"; remove ~/.claude/skills/{{{','.join(personal)}}}" if personal else "")
            + (f"; {PLUGIN}@synced loads beside the links ({', '.join(beside[:3])}): claude plugin disable {PLUGIN}@synced" if beside else "")
            + (f"; set skillOverrides \"anthropic-skills:{twice[0]}\": \"off\"" + (f" (also {', '.join(twice[1:])})" if twice[1:] else "") if twice else ""))


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not set(p.relative_to(root).parts) & IGNORED and "__pycache__" not in p.parts}


def main_files() -> dict[str, bytes]:
    subprocess.run(["git", "-C", str(REPO), "fetch", "--quiet", "origin", "main"], check=True)
    prefix = f"plugins/{PLUGIN}/"
    names = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only", "origin/main", prefix],
                           check=True, capture_output=True, text=True).stdout.split()
    return {name[len(prefix):]: subprocess.run(["git", "-C", str(REPO), "show", f"origin/main:{name}"],
                                               check=True, capture_output=True).stdout for name in names}


def main() -> int:
    results: list[tuple[bool, str]] = []
    settings = json.loads((HOME / ".claude/settings.json").read_text())
    enabled = settings.get("enabledPlugins", {})
    results.append((settings.get("syncClaudeAiPlugins") is True and settings.get("syncClaudeAiSkills") is True,
                    "settings: syncClaudeAiPlugins and syncClaudeAiSkills true"))

    synced = synced_plugins()
    doubles = sorted(key for key, on in enabled.items()
                     if on and "@" in key and not key.endswith("@synced") and key.split("@")[0] in synced)
    skills = {p.parent.name for p in (REPO / f"plugins/{PLUGIN}/skills").glob("*/SKILL.md")}
    missing = unlinked(skills, SKILLS_DIR, CLONE)
    off = enabled.get(f"{PLUGIN}@synced") is False
    results.append((PLUGIN in synced and off and not missing and not doubles,
                    f"one pipe: the Mac reads the clone (every skill linked into ~/.claude/skills, {PLUGIN}@synced off)"
                    + (f"; not linked: {', '.join(missing[:5])} (run link-skills)" if missing else "")
                    + ("" if off else f"; claude plugin disable {PLUGIN}@synced")
                    + (f"; also enabled from a marketplace: {', '.join(doubles)}" if doubles else "")
                    + ("" if PLUGIN in synced else f"; {PLUGIN} has not synced yet (is it on in Customize > Plugins?)")))

    if PLUGIN in synced:
        folder, entry = synced[PLUGIN]
        local, upstream = files(folder), main_files()
        changed = sorted(n for n in set(local) | set(upstream) if local.get(n) != upstream.get(n))
        results.append((not changed, f"no drift: account copy (server version {entry.get('version')}, "
                                     f"updated {entry.get('updatedAt')}) equals origin/main"
                                     + (f"; differs in {len(changed)} file(s): {', '.join(changed[:5])}" if changed else "")))
    else:
        results.append((False, "no drift: nothing to compare until the plugin syncs"))
    head = subprocess.run(["git", "-C", str(CLONE), "rev-parse", "HEAD", "origin/main"], capture_output=True, text=True).stdout.split()
    branch = subprocess.run(["git", "-C", str(CLONE), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(CLONE), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True).stdout.strip()
    current = len(head) == 2 and head[0] == head[1] and branch == "main" and not dirty
    results.append((current, f"clone current: {CLONE} on main at origin/main, no changes"
                             + ("" if current else "; git pull --ff-only there, on a clean main")))

    personal = sorted(name for name in skills if os.path.lexists(SKILLS_DIR / name) and unlinked({name}, SKILLS_DIR, CLONE))
    results.append(duplicates(personal, loaded_skill_names()))

    account = [entry for manifest in (HOME / ".claude/skills/synced").glob("*/manifest.json")
               for entry in json.loads(manifest.read_text()).get("skills", [])]
    own = sorted(entry["name"] for entry in account if entry.get("source") not in ANTHROPIC_SOURCES)
    adopted = [name for name in own if name in skills]
    pending = [name for name in own if name not in skills]
    results.append((not own, "no account-only skills"
                    + (f"; remove from Customize > Skills (already in the plugin): {', '.join(adopted)}" if adopted else "")
                    + (f"; adopt with scripts/adopt_account_skill.py: {', '.join(pending)}" if pending else "")))

    account_skills = {entry["name"] for entry in account}
    installed = json.loads((HOME / ".claude/plugins/installed_plugins.json").read_text()).get("plugins", {})
    known = set(json.loads((HOME / ".claude/plugins/known_marketplaces.json").read_text()))
    known |= {key.split("@", 1)[1] for key in installed} | {"builtin", "inline", "skills-dir"}
    dead = [f"skillOverrides {key}" for key in settings.get("skillOverrides", {})
            if key.startswith("anthropic-skills:") and key.split(":", 1)[1] not in account_skills | DECLINED]
    dead += [f"enabledPlugins {key}" for key in enabled
             if (key.endswith("@synced") and key[:-len("@synced")] not in synced)
             or (not key.endswith("@synced") and key.split("@", 1)[1] not in known)]
    results.append((not dead, "no dead settings" + (f"; remove {', '.join(dead)}" if dead else "")))

    memory_files = sorted(str(p.relative_to(HOME)) for root in [*(HOME / ".claude/projects").glob("*/memory"),
                                                                HOME / ".claude/agent-memory"]
                          for p in (root.rglob("*") if root.is_dir() else []) if p.is_file())
    declined_on_account = sorted(DECLINED & account_skills)
    guards = [name for name in DECLINED if settings.get("skillOverrides", {}).get(f"anthropic-skills:{name}") != "off"]
    results.append((settings.get("autoMemoryEnabled") is False and not memory_files and not declined_on_account and not guards,
                    "no memory: autoMemoryEnabled false, no memory files, no declined skill on the account"
                    + ("" if settings.get("autoMemoryEnabled") is False else "; set autoMemoryEnabled to false")
                    + (f"; memory files: {', '.join(memory_files[:5])}" if memory_files else "")
                    + (f"; switch off in Customize > Skills: {', '.join(declined_on_account)}" if declined_on_account else "")
                    + (f"; add skillOverrides \"anthropic-skills:{guards[0]}\": \"off\"" if guards else "")))

    for ok, line in results:
        print(f"{'PASS' if ok else 'FAIL'}  {line}")
    for name, (folder, _) in sorted(synced.items()):
        active = enabled.get(f"{name}@synced", True)
        parts = [part for part in EXECUTABLE_PARTS if (folder / part).exists()]
        if parts and active:
            print(f"NOTE  {name}@synced runs on this Mac with: {', '.join(parts)}")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
