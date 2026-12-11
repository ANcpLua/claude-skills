#!/usr/bin/env python3
"""tgc: clear what agents leave behind on Alexander's Mac, after mining old transcripts for what is still worth keeping.

  caches                                   size of each download and IDE cache, and the command that clears it
  transcripts [--days N] [--keep TEXT ...] Claude Code sessions untouched for N days (default 15), with their gist
  prepare RUN --report-to @ADDR [--days N] [--keep TEXT ...] [--session ID ...]
                                           one review prompt per selected session in ~/.local/state/tgc/RUN/
  start RUN                                one Gemini 4 Neon chat (agy, xhigh, bypass) per prompt, in tmux session RUN
  peek RUN [NAME] [--lines N] [--brief]    the end of each chat's screen
  reports RUN [NAME]                       each report's first line and finding headings, or one whole report
  trash RUN [NAME ...] --yes               move the reviewed transcripts to the Trash, once Alexander said so
  finish RUN --yes                         end the chats and move RUN's folder to the Trash

Paths follow HOME, so verify.py runs all of it in a temporary home. Standard library only, Python 3.11 or later.
Pure functions build every command and read every file format; run() and the cmd_* functions hold the effects.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shlex
import fcntl
import shutil
import sqlite3
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

HOME = Path.home()
PROJECTS = HOME / ".claude" / "projects"
LIVE_SESSIONS = HOME / ".claude" / "sessions"
# What Claude Code keeps per session besides the transcript, useless once it is gone (2.1.345, 2026-12-11):
# file-history holds the file backups for /rewind, session-env the session's environment.
SESSION_TRACES = (HOME / ".claude" / "file-history", HOME / ".claude" / "session-env")
STATE = HOME / ".local" / "state" / "tgc"
TRASH = HOME / ".Trash"
AGY_HOME = HOME / ".gemini" / "antigravity-cli"
AGY_SETTINGS = AGY_HOME / "settings.json"
CHECKOUTS = HOME / "RiderProjects"
SOCKET = os.environ.get("TGC_TMUX_SOCKET", "tgc")
MODEL, EFFORT = "gemini-4-neon", "xhigh"
DROPPED_PREFIXES = ("CLAUDE", "ANTIGRAVITY")
DROPPED_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "TMUX", "TMUX_PANE")
NAME = re.compile(r"[A-Za-z0-9_-]+")
SESSION_ID = re.compile(r"[0-9A-Fa-f-]{8,64}")  # hex and dashes only, so an id can't walk out of a folder
RECENT = 3600  # a session touched within the last hour may still be running; prepare leaves it out

# Known caches: label, path (glob allowed), the owner's command, the tool that must be installed for it.
# "Trash" means no tool owns it any more, or the owner (Rider) must be closed first.
CACHES: tuple[tuple[str, str, str, str | None], ...] = (
    ("NuGet packages (refill is slow)", ".nuget/packages", "dotnet nuget locals global-packages --clear", "dotnet"),
    ("NuGet HTTP cache", ".local/share/NuGet/http-cache", "dotnet nuget locals http-cache --clear", "dotnet"),
    ("bun install cache", ".bun/install/cache", "bun pm cache rm", "bun"),
    ("uv cache", ".cache/uv", "uv cache prune", "uv"),
    ("pip cache", "Library/Caches/pip", "pip3 cache purge", "pip3"),
    ("Homebrew downloads", "Library/Caches/Homebrew", "brew cleanup", "brew"),
    ("mise downloads", "Library/Caches/mise", "mise cache prune", "mise"),
    ("npm cache", ".npm/_cacache", "npm cache clean --force", "npm"),
    ("pnpm cache", "Library/Caches/pnpm", "pnpm store prune", "pnpm"),
    ("pnpm store", "Library/pnpm/store", "pnpm store prune", "pnpm"),
    ("Yarn cache", "Library/Caches/Yarn", "yarn cache clean", "yarn"),
    ("Rider caches", "Library/Caches/JetBrains/Rider*/caches", "Trash, with Rider closed", None),
    ("Rider index", "Library/Caches/JetBrains/Rider*/index", "Trash, with Rider closed", None),
    ("Rider ReSharper host", "Library/Caches/JetBrains/Rider*/resharper-host", "Trash, with Rider closed", None),
)

PROMPT = """\
tgc run {run}, chat {name}: you are one of {count} Gemini 4 Neon reviewers working side by side. Alexander wants to delete old Claude Code \
session transcripts. Before they go, each reviewer mines one transcript for what is still worth keeping.

Your transcript: {transcript} ({size}, {first} to {last}).{sidecar}
It ran in: {cwd}
Title: {title}
Alexander asked first: {asks}
The session ended with: {end}

First run `agent-mail join` once with run_command, so this chat is registered for mail.

Task: find the most useful thing in this session that, as of {today}, does not yet exist in an equal or better form. \
A thing can be an idea, a measurement, a rule, a technique, a script, a fix, an analysis or a lesson learned the hard \
way. There may be several; then list them ranked, most useful first.

Begin each finding with a line of its own, `## Finding N: <title>`, and give:
1. What it is, and where in the transcript (timestamp and a short quote).
2. What exists today instead (file path and commit, skill, doc, package version), or that nothing does, and why the \
finding is better or missing. Check today's state yourself: the repositories under ~/RiderProjects (origin/main of \
each was fetched when this fleet started; read it, and do not fetch, pull, check out or switch branches, because \
other agents and the other reviewers use these checkouts), the skills in \
~/RiderProjects/claude-skills/plugins/ancplua/skills and ~/RiderProjects/RefTrace/plugins, the dotfiles in \
~/.local/share/chezmoi (docs/mac/ and src/skills/), ~/.claude/CLAUDE.md, ~/.gemini/GEMINI.md, and nuget.org for \
package versions.
3. A small practical example that shows why it is better: a command, a short code snippet, a before and after, or a \
measured number. If you run something, do it only in your own folder {work}/ and leave it there so the judge can \
run it again. Heavy steps such as dotnet build or test go through \
`lockf -k -t 200 ~/.local/state/heavy-build.lock <command>`; exit 75 means try again.
4. Where it would belong (the repository and file that own the topic) and a rough size of the change.

"Nothing found" is a valid result, but argue it: name what you checked and where the better version lives today.

Rules:
- No time limit. Thoroughness beats speed.
- Read-only everywhere outside {work}/: change, commit, push, release, install or delete nothing, and implement \
nothing, however small. Do not move or delete the transcript. Alexander decides after all reports are in.
- Subscription only: you run on Alexander's Google AI Ultra sign-in. Use no API key: no NEON_VIA=key, no --settings \
with modelProvider, no claude-opus, no `vitals keys`, nothing from ~/.config/vitals. A helper run, if you need one, \
is `neon -p` with its defaults.
- Mail nobody but {report_to}. If you are stuck or need help, ask: agent-mail send --request-reply '{report_to}' \
'<question>'. Send every mail through a quoted heredoc, `agent-mail send '{report_to}' <<'EOF'` ... `EOF`: inside \
double quotes the shell runs backticks as commands, and a mail of 2026-12-11 lost every word in backticks that way.
- Report: write the full report to {report_file}, its first line `tgc {name}: N findings` or \
`tgc {name}: nothing found`, then the findings as above. Then send one direct agent-mail to {report_to}: the same \
first line, one line per finding with its title, and the report file's path. The file has no length limit; a mail \
stops at 16,000 bytes. Then stop and wait. Expect no answer to the report; you may hear from {report_to} later.

Report to: {report_to}
"""


# ---------------------------------------------------------------- pure core


@dataclass(frozen=True)
class Session:
    id: str
    project: str
    transcript: str
    sidecar: str | None
    cwd: str
    first: str
    last: str
    mtime_ns: int
    size: int
    title: str
    asks: tuple[str, ...]
    end: str


def one_line(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def summarize(lines: Iterable[str]) -> dict:
    """The gist of one transcript: where it ran, when, its title, the first two asks and the last answer."""
    cwd = first = last = ai_title = custom_title = None
    asks: list[str] = []
    end = ""
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        stamp = rec.get("timestamp")
        if stamp:
            first, last = first or stamp, stamp
        cwd = cwd or rec.get("cwd")
        kind = rec.get("type")
        if kind == "ai-title":
            ai_title = rec.get("aiTitle") or ai_title
        elif kind == "custom-title":
            custom_title = rec.get("customTitle") or custom_title
        elif kind == "user" and not rec.get("isMeta"):
            said = text_of((rec.get("message") or {}).get("content")).strip()
            if said and not said.startswith(("<", "[Request interrupted")) and len(asks) < 2:
                asks.append(one_line(said, 300))
        elif kind == "assistant":
            said = text_of((rec.get("message") or {}).get("content")).strip()
            if said:
                end = said
    return {"cwd": cwd or "", "first": (first or "")[:16], "last": (last or "")[:16],
            "title": custom_title or ai_title or "(none)", "asks": tuple(asks), "end": one_line(end, 600)}


def kept(project: str, cwd: str, keep: Sequence[str]) -> bool:
    haystack = (project + " " + cwd).casefold()
    return any(k.casefold() in haystack for k in keep)


def live_ids(records: Iterable[Mapping], alive: Callable[[int], bool]) -> frozenset[str]:
    return frozenset(r["sessionId"] for r in records if r.get("sessionId") and isinstance(r.get("pid"), int)
                     and alive(r["pid"]))


def slug(text: str, limit: int = 24) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.casefold())).strip("-")[:limit].strip("-") or "session"


def window_name(session: Session) -> str:
    base = Path(session.cwd).name if session.cwd else session.project
    return f"{slug(base)}-{session.id[:8]}"


def workspace(cwd: str, trusted: Iterable[str], home: str) -> str:
    """The folder a chat starts in: the session's own folder or its nearest parent that agy trusts, else home.

    agy 1.5.28 stops a new chat at a trust question in a folder outside trustedWorkspaces, also with
    --dangerously-skip-permissions (2026-12-11), and it compares paths exactly: an eval run of 2026-12-11 had its
    vitals chat stop at that question because the list held .../riderprojects/vitals while the chat ran in
    .../RiderProjects/vitals. So only an exact entry counts, and a differently cased one climbs on to a parent."""
    known = {t.rstrip("/") for t in trusted}
    path = Path(cwd) if cwd else None
    while path is not None and str(path) not in ("/", ""):
        if str(path) in known:
            return str(path)
        path = path.parent if path.parent != path else None
    return home


def human(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def prompt_text(session: Session, *, run: str, name: str, count: int, work: str, report_to: str, today: str,
                report_file: str) -> str:
    sidecar = (f" Its folder {session.sidecar}/ holds the transcripts of its subagents and saved tool outputs; read "
               "them too.") if session.sidecar else ""
    return PROMPT.format(count=count, transcript=session.transcript, size=human(session.size), first=session.first,
                         last=session.last, sidecar=sidecar, cwd=session.cwd or "(unknown)", title=session.title,
                         asks=" / ".join(session.asks) or "(nothing)", end=session.end or "(nothing)", today=today,
                         work=work, report_to=report_to, name=name, run=run, report_file=report_file)


def clean_env(env: Mapping[str, str]) -> dict[str, str]:
    """The caller's environment without its chat identity and API keys: a fleet chat can neither act on the calling
    chat's messaging channel nor pass for it, and agy stays on the sign-in."""
    return {k: v for k, v in env.items() if not k.startswith(DROPPED_PREFIXES) and k not in DROPPED_NAMES}


def tmux(*args: str) -> list[str]:
    # A socket of its own and no config file: Alexander's tmux server and any ~/.tmux.conf stay out of it.
    return ["tmux", "-L", SOCKET, "-f", "/dev/null", *args]


def window_command(prompt: Path) -> list[str]:
    # Stripped again inside the window, because a tmux server started earlier by someone else keeps its own
    # environment. zsh reads ~/.zshenv first, so agy comes from Alexander's PATH.
    # TMUX goes too: it points at the fleet's server, through which one chat could type into another.
    script = ("unset -m 'CLAUDE*' 'ANTIGRAVITY*'; unset GEMINI_API_KEY GOOGLE_API_KEY ANTHROPIC_API_KEY TMUX TMUX_PANE; "
              f"exec agy --dangerously-skip-permissions --model {MODEL} --effort {EFFORT} "
              f"-i \"$(<{shlex.quote(str(prompt))})\"")
    return ["/bin/zsh", "-c", script]


def open_window(run: str, name: str, folder: str, prompt: Path, session_exists: bool) -> list[str]:
    # remain-on-exit goes into the same tmux call: set by a second call, a chat that exits at once takes its window
    # (and a new session) with it before its last screen can be read (tmux 3.8a, 2026-12-11).
    if session_exists:
        return tmux("new-window", "-d", "-t", f"={run}:", "-n", name, "-c", folder, *window_command(prompt),
                    ";", "set-option", "-w", "-t", f"={run}:={name}", "remain-on-exit", "on")
    return tmux("new-session", "-d", "-s", run, "-n", name, "-c", folder, "-x", "200", "-y", "50",
                *window_command(prompt), ";", "set-option", "-w", "remain-on-exit", "on",
                ";", "set-option", "mouse", "on")


def restart_window(run: str, name: str, folder: str, prompt: Path) -> list[str]:
    return tmux("respawn-pane", "-k", "-t", f"={run}:={name}", "-c", folder, *window_command(prompt))


def fold(screen: str) -> list[str]:
    """Screen lines with each run of blank lines folded into one and none at either end."""
    out: list[str] = []
    gap = False
    for line in screen.splitlines():
        if not line.strip():
            gap = bool(out)
            continue
        if gap:
            out.append("")
        gap = False
        out.append(line.rstrip())
    return out


CHROME = re.compile(r"^[\s─│╭╮╰╯]*$|Auto mode|shift\+tab|Gemini 4 Neon \(|Tip: ")


def activity(lines: Sequence[str]) -> str:
    """One line for what a chat is doing: its latest spinner line, else the last line that isn't frame or footer.
    From the bottom: an echoed ask higher up can contain the same words."""
    for line in reversed(lines):
        if re.search(r"(Generating|Thinking|Running|Reading|Searching|Writing|Editing)\b", line):
            return one_line(line, 100)
    rest = [line for line in lines if line.strip() and not CHROME.search(line)]
    return one_line(rest[-1], 100) if rest else ""


def usage_left(text: str) -> dict[str, int]:
    return {m.group(1).strip(): int(m.group(2)) for m in
            re.finditer(r"Gemini Models\s+(Weekly Limit|Five Hour Limit) Remaining\s+(\d+)%", text)}


# ---------------------------------------------------------------- effects


def run(argv: Sequence[str], *, check: bool = True, env: Mapping[str, str] | None = None,
        cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), capture_output=True, text=True, check=check, env=dict(env) if env else None,
                          cwd=cwd)


def tree_size(path: Path) -> int:
    if path.is_file() or path.is_symlink():
        return path.lstat().st_size
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_live() -> frozenset[str]:
    records = []
    for f in LIVE_SESSIONS.glob("*.json"):
        try:
            records.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            continue
    return live_ids(records, alive)


def inventory(days: float, keep: Sequence[str], only: Sequence[str] = ()) -> list[Session]:
    now, live, found = time.time(), read_live(), []
    for transcript in sorted(PROJECTS.glob("*/*.jsonl")):
        sid = transcript.stem
        stat = transcript.stat()
        if only and not any(sid.startswith(o) for o in only):
            continue
        if not only and now - stat.st_mtime <= days * 86400:
            continue
        if now - stat.st_mtime < RECENT:
            continue
        if sid in live:
            continue
        with transcript.open(errors="replace") as f:
            gist = summarize(f)
        project = transcript.parent.name
        if not only and kept(project, gist["cwd"], keep):
            continue
        sidecar = transcript.with_suffix("")
        size = stat.st_size + (tree_size(sidecar) if sidecar.is_dir() else 0)
        found.append(Session(sid, project, str(transcript), str(sidecar) if sidecar.is_dir() else None,
                             gist["cwd"], gist["first"], gist["last"], stat.st_mtime_ns, size, gist["title"],
                             gist["asks"], gist["end"]))
    return found


def trusted_folders() -> list[str]:
    try:
        return list(json.loads(AGY_SETTINGS.read_text()).get("trustedWorkspaces") or [])
    except (OSError, ValueError):
        return []


def run_dir(name: str) -> Path:
    if not NAME.fullmatch(name):
        sys.exit(f"tgc: RUN and NAME take letters, digits, - and _ only, not {name!r}")
    return STATE / name


def items(run_name: str) -> list[dict]:
    folder = run_dir(run_name)
    metas = sorted(folder.glob("*/meta.json"))
    if not metas:
        sys.exit(f"tgc: no prepared sessions in {folder}")
    return [json.loads(m.read_text()) for m in metas]


def session_exists(run_name: str) -> bool:
    return run(tmux("has-session", "-t", f"={run_name}"), check=False).returncode == 0


def windows(run_name: str) -> list[tuple[str, bool, str]]:
    out = run(tmux("list-windows", "-t", f"={run_name}", "-F", "#{window_name}\t#{pane_dead}\t#{pane_dead_status}"),
              check=False).stdout
    rows = [line.split("\t") for line in out.splitlines() if line]
    return [(r[0], r[1] == "1", r[2] if len(r) > 2 else "") for r in rows]


def screen(run_name: str, name: str, lines: int) -> list[str]:
    raw = run(tmux("capture-pane", "-p", "-J", "-S", f"-{lines}", "-t", f"={run_name}:={name}"), check=False).stdout
    return fold(raw)


def fetch_all() -> list[str]:
    """git fetch once in every checkout, so the reviewers don't fetch in parallel: fetches in one checkout collide on
    its lock files. Only remote-tracking refs move; no working tree changes."""
    repos = [p for p in CHECKOUTS.iterdir() if (p / ".git").exists()] if CHECKOUTS.is_dir() else []

    def one(repo: Path) -> str | None:
        done = run(["git", "-C", str(repo), "fetch", "--quiet"], check=False)
        return None if done.returncode == 0 else f"{repo.name}: {one_line(done.stderr, 120)}"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        return [e for e in pool.map(one, repos) if e]


def cmd_caches(args: argparse.Namespace) -> None:
    rows = []
    for label, pattern, command, tool in CACHES:
        for path in sorted(HOME.glob(pattern)) or []:
            size = tree_size(path)
            installed = tool is None or shutil.which(tool) is not None
            rows.append({"cache": label, "path": str(path), "bytes": size,
                         "clear": command if installed else f"Trash ({tool} is not installed)"})
    if args.json:
        print(json.dumps(rows, indent=1))
        return
    for r in sorted(rows, key=lambda r: -r["bytes"]):
        print(f"{human(r['bytes']):>9}  {r['cache']:<32} {r['clear']:<44} {r['path']}")


def cmd_transcripts(args: argparse.Namespace) -> None:
    found = inventory(args.days, args.keep)
    if args.json:
        print(json.dumps([asdict(s) for s in found], indent=1, ensure_ascii=False))
        return
    total = 0
    for s in found:
        total += s.size
        print(f"{human(s.size):>9}  {s.first[:10]}..{s.last[:10]}  {s.id[:8]}  {s.cwd or s.project}")
        print(f"           {s.title}")
        for ask in s.asks:
            print(f"           asked: {one_line(ask, 140)}")
        print(f"           ended: {one_line(s.end, 140)}")
    print(f"{len(found)} sessions, {human(total)} (older than {args.days:g} days, kept: {', '.join(args.keep) or '-'})")


def cmd_prepare(args: argparse.Namespace) -> None:
    folder = run_dir(args.run)
    found = inventory(args.days, args.keep, args.session)
    if not found:
        sys.exit("tgc: no session matches")
    if args.session and len(found) < len(args.session):
        print(f"{len(args.session) - len(found)} named sessions left out: unknown, open, or touched within the last hour")
    trusted, today, used = trusted_folders(), time.strftime("%Y-%m-%d"), set()
    for s in found:
        name = window_name(s)
        if name in used:  # same folder name and the same first 8 characters of the id
            name = f"{name.rsplit('-', 1)[0]}-{s.id[:13]}"
        used.add(name)
        item = folder / name
        (item / "work").mkdir(parents=True, exist_ok=True)
        (item / "prompt.md").write_text(prompt_text(s, run=args.run, name=name, count=len(found), work=str(item / "work"),
                                                    report_to=args.report_to, today=today,
                                                    report_file=str(item / "work" / "report.md")))
        meta = asdict(s) | {"name": name, "workspace": workspace(s.cwd, trusted, str(HOME))}
        (item / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
        print(f"{name:<34} {human(s.size):>9}  starts in {meta['workspace']}")
    print(f"{len(found)} prompts in {folder}")


def cmd_start(args: argparse.Namespace) -> None:
    for tool in ("tmux", "agy"):
        if not shutil.which(tool):
            sys.exit(f"tgc: {tool} is not on PATH")
    todo = items(args.run)
    env = clean_env(os.environ)
    usage = usage_left(run(["agy", "usage"], check=False, env=env).stdout)
    print(f"tmux {run(['tmux', '-V'], check=False).stdout.strip()}, {run(['agy', '--version'], check=False, env=env).stdout.strip()}, "
          f"Gemini left: {usage or 'unknown'}")
    for err in fetch_all():
        print(f"fetch failed, reviewers read the older origin/main: {err}")
    lock = (run_dir(args.run) / ".start.lock").open("w")
    fcntl.flock(lock, fcntl.LOCK_EX)  # a second start at the same moment would open every window twice
    state = {w: dead for w, dead, _ in windows(args.run)} if session_exists(args.run) else {}
    for it in todo:
        prompt = run_dir(args.run) / it["name"] / "prompt.md"
        reported = report_path(args.run, it["name"]).exists()
        if it["name"] in state and not state[it["name"]]:
            print(f"{it['name']}: already running")
        elif it["name"] in state and reported:
            print(f"{it['name']}: done, its report is in")
        elif it["name"] in state:
            # The chat ended without a report (crash, sign-in loss, a closed agy): start it again on its prompt.
            run(restart_window(args.run, it["name"], it["workspace"], prompt), env=env)
            print(f"{it['name']}: restarted, it had ended without a report")
        else:
            run(open_window(args.run, it["name"], it["workspace"], prompt, session_exists(args.run)), env=env)
            print(f"{it['name']}: started in {it['workspace']}")
    print(f"watch: tmux -L {SOCKET} attach -t {args.run}   (Ctrl-b w lists the chats, Ctrl-b d leaves)")


def cmd_peek(args: argparse.Namespace) -> None:
    run_dir(args.run)
    if not session_exists(args.run):
        sys.exit(f"tgc: no tmux session {args.run} on socket {SOCKET}")
    for name, dead, status in windows(args.run):
        if args.name and name != args.name:
            continue
        lines = screen(args.run, name, args.lines)
        state = f"exited {status}" if dead else "running"
        if args.brief:
            print(f"{name:<34} {state:<10} {activity(lines)}")
        else:
            print(f"=== {name} ({state})")
            print("\n".join(lines[-args.lines:]))


def report_summary(text: str) -> list[str]:
    """A report's first line and its `## Finding N:` lines, which the prompt asks for; free text parses unreliably."""
    lines = text.splitlines()
    heads = [one_line(line, 140) for line in lines if re.match(r"^#{1,4}\s*Finding\s+\d+\s*:", line)]
    return lines[:1] + (heads or ["(no '## Finding N:' lines; read the whole report)"])


def report_path(run_name: str, name: str) -> Path:
    return run_dir(run_name) / name / "work" / "report.md"


def cmd_reports(args: argparse.Namespace) -> None:
    for it in items(args.run):
        if args.name and it["name"] != args.name:
            continue
        report = report_path(args.run, it["name"])
        if not report.exists():
            print(f"{it['name']}: no report yet")
        elif args.name:
            print(report.read_text())
        else:
            print("\n   ".join(report_summary(report.read_text())))


def owned_paths(it: Mapping) -> tuple[Path, Path, list[Path]] | None:
    """Transcript, sidecar and per-session folders, rebuilt from the session id and the project folder name.

    meta.json sits where the chats can write, and they run with bypass permissions on untrusted transcript text, so
    trash takes no path from it as written: an id or project that could leave ~/.claude gets nothing moved."""
    sid, project = str(it.get("id", "")), str(it.get("project", ""))
    if not SESSION_ID.fullmatch(sid) or not project or "/" in project or project in (".", ".."):
        return None
    transcript = PROJECTS / project / f"{sid}.jsonl"
    if transcript.resolve().parent.parent != PROJECTS.resolve():
        return None
    return transcript, transcript.with_suffix(""), [traces / sid for traces in SESSION_TRACES]


def cmd_trash(args: argparse.Namespace) -> None:
    if not args.yes:
        sys.exit("tgc: trash moves transcripts to the Trash; pass --yes once Alexander said so")
    live, moved = read_live(), 0
    for it in items(args.run):
        if args.names and it["name"] not in args.names:
            continue
        owned = owned_paths(it)
        if owned is None:
            print(f"{it['name']}: kept, its meta.json names no session under ~/.claude/projects")
            continue
        transcript, sidecar, traces = owned
        if not transcript.exists():
            print(f"{it['name']}: already gone")
            continue
        if it["id"] in live or transcript.stat().st_mtime_ns != it.get("mtime_ns"):
            print(f"{it['name']}: kept, the session is open or changed since prepare")
            continue
        TRASH.mkdir(exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        transcript.rename(TRASH / f"tgc-{args.run}-{it['name']}-{stamp}.jsonl")
        if sidecar.is_dir():
            sidecar.rename(TRASH / f"tgc-{args.run}-{it['name']}-{stamp}")
        for trace in traces:
            if trace.exists():
                trace.rename(TRASH / f"tgc-{args.run}-{it['name']}-{stamp}-{trace.parent.name}")
        moved += 1
        print(f"{it['name']}: in the Trash")
    print(f"{moved} transcripts moved")


def fleet_conversations(run_name: str, names: Iterable[str]) -> list[str]:
    """The run's agy conversations: those whose first user message opens with `tgc run RUN, chat NAME: ` exactly, for
    a NAME of this run.

    agy's full-text index (agy 1.5.28) ignores case, reads _ and - alike and also holds every later message, so it
    only proposes candidates; the start of the first message decides. The preview alone is not enough: it showed the
    title instead of the prompt for 4 of 9 chats on 2026-12-11."""
    db = AGY_HOME / "conversation_summaries.db"
    if not db.exists():
        return []
    markers = tuple(f"tgc run {run_name}, chat {name}: " for name in names)
    found: set[str] = set()
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        candidates = {cid for cid, preview in con.execute("select conversation_id, preview from conversation_summaries")
                      if (preview or "").startswith(markers)}
        try:
            candidates |= {cid for (cid,) in con.execute(
                "select distinct conversation_id from conversations_fts where conversations_fts match ?",
                ('"' + f"tgc run {run_name} chat" + '"',))}
            for cid in candidates:
                first = con.execute("select user_body from conversations_fts where conversation_id = ? "
                                    "order by chunk_index limit 1", (cid,)).fetchone()
                if first and (first[0] or "").lstrip().startswith(markers):
                    found.add(cid)
        except sqlite3.Error as error:
            print(f"agy's full-text index is unreadable ({error}); only previews were checked")
            found = {cid for cid, preview in con.execute("select conversation_id, preview from conversation_summaries")
                     if (preview or "").startswith(markers)}
    return sorted(found)


def cmd_finish(args: argparse.Namespace) -> None:
    if not args.yes:
        sys.exit("tgc: finish ends the chats, deletes their agy conversations and moves the run folder to the Trash; "
                 "pass --yes")
    folder = run_dir(args.run)
    names = [json.loads(m.read_text())["name"] for m in folder.glob("*/meta.json")] if folder.is_dir() else []
    if session_exists(args.run):
        run(tmux("kill-session", "-t", f"={args.run}"), check=False)
        print(f"tmux session {args.run} ended")
    # So /resume in agy lists Alexander's own conversations. agy 1.5.28 leaves the conversation's brain folder behind
    # (2026-12-11), so that goes to the Trash too.
    ids = fleet_conversations(args.run, names)
    if ids:
        try:
            done = subprocess.run(["agy", "conversations", "clean", "--yes", *ids], capture_output=True, text=True,
                                  env=clean_env(os.environ), timeout=120)
        except subprocess.TimeoutExpired:
            done = None
        if done is None or done.returncode != 0:
            print(f"agy conversations clean failed; {len(ids)} conversations and their brain folders stay: "
                  f"{(done.stderr or done.stdout).strip()[:200] if done else 'no answer in 120 s'}")
            ids = []
        for cid in ids:
            brain = AGY_HOME / "brain" / cid
            if brain.is_dir():
                TRASH.mkdir(exist_ok=True)
                brain.rename(TRASH / f"tgc-{args.run}-agy-brain-{cid}")
        print(f"{len(ids)} agy conversations deleted")
    if folder.is_dir():
        TRASH.mkdir(exist_ok=True)
        folder.rename(TRASH / f"tgc-{args.run}-{time.strftime('%Y%m%d-%H%M%S')}")
        print(f"{folder} in the Trash")


def main(argv: Sequence[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="fleet.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("caches")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_caches)
    for name, func in (("transcripts", cmd_transcripts), ("prepare", cmd_prepare)):
        s = sub.add_parser(name)
        if name == "prepare":
            s.add_argument("run")
            s.add_argument("--report-to", required=True)
            s.add_argument("--session", action="append", default=[], help="session id or its start; repeatable")
        s.add_argument("--days", type=float, default=15)
        s.add_argument("--keep", action="append", default=[], help="text in the project folder or cwd; repeatable")
        if name == "transcripts":
            s.add_argument("--json", action="store_true")
        s.set_defaults(func=func)
    s = sub.add_parser("start")
    s.add_argument("run")
    s.set_defaults(func=cmd_start)
    s = sub.add_parser("peek")
    s.add_argument("run")
    s.add_argument("name", nargs="?")
    s.add_argument("--lines", type=int, default=30)
    s.add_argument("--brief", action="store_true")
    s.set_defaults(func=cmd_peek)
    s = sub.add_parser("reports")
    s.add_argument("run")
    s.add_argument("name", nargs="?")
    s.set_defaults(func=cmd_reports)
    s = sub.add_parser("trash")
    s.add_argument("run")
    s.add_argument("names", nargs="*")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(func=cmd_trash)
    s = sub.add_parser("finish")
    s.add_argument("run")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(func=cmd_finish)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
