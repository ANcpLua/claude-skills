#!/usr/bin/env python3
"""Check on the Mac that every skill of this repository loads exactly once: on the Mac from this clone, elsewhere
from the account copy of `main`.

It goes through every plugin in plugins/ (scripts/repo_plugins.py), `ancplua` and, since 2026-12-15, `crew`.
`<plugin>@synced` below stands for each. A plugin that the marketplace on `origin/main` doesn't list yet
can't be on the account, so it gets a NOTE instead of the sync and drift checks. So does a plugin in
MAC_ONLY that the account doesn't hold: the Mac reads it from the clone and no other surface can run it,
so its account copy is optional. Once the account holds it, it gets the same checks as any plugin.

Invariants, each reported as PASS or FAIL:

1. Settings: plugin sync and skill sync are both on in ~/.claude/settings.json, so everything
   the account holds also reaches Claude Code.
2. One pipe: since 2026-12-13 the Mac reads the skills from the clone `~/RiderProjects/claude-skills`:
   each skill folder but those in WEB_ONLY is linked into ~/.claude/skills (`link-skills` in the dotfiles), `<plugin>@synced`
   is off, and no enabled plugin of a synced name comes from a marketplace on this Mac. Claude Code
   picks up a SKILL.md edit behind such a link within a running session (code.claude.com/docs/en/skills,
   read and measured 2026-12-13), while a synced plugin changes only at the next start.
   `<plugin>@inline` is off as well: Claude.app hands each plugin the account holds to the local sessions
   it starts (Code tab, project threads), past `<plugin>@synced`. Measured 2026-12-26 in such a session
   (Claude Code 2.1.358): 55 skills, the 13 that the Mac links twice, and nine descriptions cut to the name because the
   listing was over its budget; with `ancplua@inline` and `debug-trace@inline` off the next one listed 41, all whole.
3. No drift: each synced plugin's files, the account copy the other surfaces load, equal
   `plugins/<plugin>` at `origin/main`; Claude Code still downloads them while the plugin is off
   (measured 2026-12-13: 0062 to 0063 at one start). The clone is on `main` at `origin/main`.
4. No duplicates: no personal skill in ~/.claude/skills other than those links has the name of a
   skill in a plugin, no `<plugin>@synced` loads beside them, and no synced Anthropic skill that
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
from collections.abc import Callable
from pathlib import Path

from repo_plugins import plugins, skills as skill_folders

HOME = Path.home()
ANTHROPIC_SOURCES = {"anthropic", "anthropic-example"}
WEB_ONLY = {"mac-agents"}  # link-skills leaves it out: on the Mac nothing loads it (2026-12-22)
DECLINED = {"import-memory", "doc-coauthoring"}  # removed for good on 2026-11-28
REPO = Path(__file__).resolve().parents[1]
PLUGINS = plugins(REPO)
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


def unlinked(skills: dict[str, Path], skills_dir: Path, clone: Path) -> list[str]:
    """The skills, each with its folder relative to the repository, that ~/.claude/skills doesn't link to that
    folder in the clone."""
    return sorted(name for name, folder in skills.items()
                  if not ((skills_dir / name).is_symlink() and (skills_dir / name).resolve() == (clone / folder).resolve()))


def duplicates(personal: list[str], loaded: list[str] | None, plugin_names: list[str] = PLUGINS) -> tuple[bool, str]:
    """Invariant 4 from the personal skills that share a plugin skill's name without being its link to the
    clone, and the skills Claude Code loads."""
    names = set(loaded or [])
    twice = sorted(name.split(":", 1)[1] for name in names
                   if name.startswith("anthropic-skills:") and name.split(":", 1)[1] in names)
    beside = {plugin: sorted(name.split(":", 1)[1] for name in names
                             if name.startswith(f"{plugin}:") and name.split(":", 1)[1] in names)
              for plugin in plugin_names}
    beside = {plugin: found for plugin, found in beside.items() if found}
    return (loaded is not None and not personal and not twice and not beside,
            "no duplicates: no personal skill but the clone's links shares a name with the plugin, no synced skill repeats a bundled one"
            + ("; could not read the loaded skills: `claude -p` ended before its init event" if loaded is None else "")
            + (f"; remove ~/.claude/skills/{{{','.join(personal)}}}" if personal else "")
            + "".join(f"; {plugin}@synced loads beside the links ({', '.join(found[:3])}): claude plugin disable {plugin}@synced"
                      for plugin, found in beside.items())
            + (f"; set skillOverrides \"anthropic-skills:{twice[0]}\": \"off\"" + (f" (also {', '.join(twice[1:])})" if twice[1:] else "") if twice else ""))


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not set(p.relative_to(root).parts) & IGNORED and "__pycache__" not in p.parts}


# Plugins the claude.ai account needn't hold, with the reason. While the account holds one, as it does crew (server
# version 0008, read 2026-12-22), the plugin gets the usual checks.
MAC_ONLY = {
    "crew": "read from the clone through ~/.claude/skills/crew and ~/.local/bin/crew; claude.ai, Cowork and cloud "
            "sessions can't run it (it needs tmux, agy and agent-mail)",
}


def published() -> set[str]:
    """The plugins the marketplace on origin/main lists, which are the ones the account can hold."""
    subprocess.run(["git", "-C", str(REPO), "fetch", "--quiet", "origin", "main"], check=True)
    shown = subprocess.run(["git", "-C", str(REPO), "show", "origin/main:.claude-plugin/marketplace.json"],
                           check=True, capture_output=True, text=True).stdout
    return {entry["name"] for entry in json.loads(shown).get("plugins", [])}


def main_files(plugin: str) -> dict[str, bytes]:
    prefix = f"plugins/{plugin}/"
    names = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only", "origin/main", prefix],
                           check=True, capture_output=True, text=True).stdout.split()
    return {name[len(prefix):]: subprocess.run(["git", "-C", str(REPO), "show", f"origin/main:{name}"],
                                               check=True, capture_output=True).stdout for name in names}


def plugin_checks(expected: list[str], synced: dict[str, tuple[Path, dict]], enabled: dict[str, bool],
                  missing: list[str], doubles: list[str],
                  upstream: Callable[[str], dict[str, bytes]] = main_files) -> tuple[list[tuple[bool, str]], list[str]]:
    """Invariants 2 (one pipe) and 3 (no drift) for the plugins the marketplace on origin/main lists, and a NOTE for
    each MAC_ONLY plugin the account doesn't hold. A MAC_ONLY plugin the account holds gets the same checks as any."""
    optional = [plugin for plugin in expected if plugin in MAC_ONLY and plugin not in synced]
    checked = [plugin for plugin in expected if plugin not in optional]
    on = [plugin for plugin in checked if plugin in synced and enabled.get(f"{plugin}@synced") is not False]
    handed = [plugin for plugin in checked if plugin in synced and enabled.get(f"{plugin}@inline") is not False]
    unsynced = [plugin for plugin in checked if plugin not in synced]
    results = [(not on and not handed and not unsynced and not missing and not doubles,
                "one pipe: the Mac reads the clone (every skill linked into ~/.claude/skills, "
                + ", ".join(f"{plugin}@synced and {plugin}@inline" for plugin in checked) + " off)"
                + (f"; not linked: {', '.join(missing[:5])} (run link-skills)" if missing else "")
                + "".join(f"; claude plugin disable {plugin}@synced" for plugin in on)
                + "".join(f'; set "{plugin}@inline": false in enabledPlugins of ~/.claude/settings.json, because Claude.app '
                          "hands the account copy to the sessions it starts" for plugin in handed)
                + (f"; also enabled from a marketplace: {', '.join(doubles)}" if doubles else "")
                + "".join(f"; {plugin} has not synced yet (is it on in Customize > Plugins?)" for plugin in unsynced))]
    for plugin in checked:
        if plugin in synced:
            folder, entry = synced[plugin]
            local, remote = files(folder), upstream(plugin)
            changed = sorted(n for n in set(local) | set(remote) if local.get(n) != remote.get(n))
            results.append((not changed, f"no drift: account copy of {plugin} (server version {entry.get('version')}, "
                                         f"updated {entry.get('updatedAt')}) equals origin/main"
                                         + (f"; differs in {len(changed)} file(s): {', '.join(changed[:5])}" if changed else "")))
        else:
            results.append((False, f"no drift: nothing to compare until {plugin} syncs"))
    notes = [f"{plugin}: Mac only, {MAC_ONLY[plugin]}; its account copy is optional, so no sync or drift check "
             "until the account holds it" for plugin in optional]
    return results, notes


def main() -> int:
    results: list[tuple[bool, str]] = []
    settings = json.loads((HOME / ".claude/settings.json").read_text())
    enabled = settings.get("enabledPlugins", {})
    results.append((settings.get("syncClaudeAiPlugins") is True and settings.get("syncClaudeAiSkills") is True,
                    "settings: syncClaudeAiPlugins and syncClaudeAiSkills true"))

    synced = synced_plugins()
    on_main = published()
    notes = [f"{plugin}: not in the marketplace on origin/main yet, so the account can't hold it; "
             "no sync or drift check until it merges" for plugin in PLUGINS if plugin not in on_main]
    expected = [plugin for plugin in PLUGINS if plugin in on_main]
    doubles = sorted(key for key, on in enabled.items()
                     if on and "@" in key and not key.endswith("@synced") and key.split("@")[0] in synced)
    skills = {name: folder.relative_to(REPO) for name, folder in skill_folders(REPO).items()}
    checks, optional = plugin_checks(expected, synced, enabled, unlinked({name: skills[name] for name in skills if name not in WEB_ONLY}, SKILLS_DIR, CLONE), doubles)
    results += checks
    notes += optional
    head = subprocess.run(["git", "-C", str(CLONE), "rev-parse", "HEAD", "origin/main"], capture_output=True, text=True).stdout.split()
    branch = subprocess.run(["git", "-C", str(CLONE), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(CLONE), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True).stdout.strip()
    current = len(head) == 2 and head[0] == head[1] and branch == "main" and not dirty
    results.append((current, f"clone current: {CLONE} on main at origin/main, no changes"
                             + ("" if current else "; git pull --ff-only there, on a clean main")))

    personal = sorted(name for name in skills if os.path.lexists(SKILLS_DIR / name)
                      and (name in WEB_ONLY or unlinked({name: skills[name]}, SKILLS_DIR, CLONE)))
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
    for note in notes:
        print(f"NOTE  {note}")
    for name, (folder, _) in sorted(synced.items()):
        active = enabled.get(f"{name}@synced", True)
        parts = [part for part in EXECUTABLE_PARTS if (folder / part).exists()]
        if parts and active:
            print(f"NOTE  {name}@synced runs on this Mac with: {', '.join(parts)}")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
