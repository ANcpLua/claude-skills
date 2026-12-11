#!/usr/bin/env python3
"""Prove fleet.py in a throwaway home: pure functions first, then a real tmux server on a private socket with a fake
agy that records its arguments, prompt and environment. Spends no Gemini usage and touches nothing of the real HOME.

Run from anywhere: python3 -B verify.py   (needs tmux and zsh; exits 1 on the first failed check)
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAILURES: list[str] = []


def check(cond: bool, what: str) -> None:
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        FAILURES.append(what)


def load_fleet(home: Path):
    os.environ["HOME"] = str(home)  # fleet.py reads its paths from HOME at import
    spec = importlib.util.spec_from_file_location("fleet", HERE / "fleet.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["fleet"] = module  # dataclasses look their module up while the class is built
    spec.loader.exec_module(module)
    return module


FAKE_AGY = r"""#!/bin/zsh
case "$1" in
  usage) print -r -- $'Gemini Models\tWeekly Limit Remaining\t61%\tx'; print -r -- $'Gemini Models\tFive Hour Limit Remaining\t88%\tx'; exit 0 ;;
  --version) print -r -- "agy 0.0.0-fake"; exit 0 ;;
  conversations) print -rl -- "$@" > "$HOME/agy-clean"; exit 0 ;;
esac
out="$HOME/agy-calls/${RANDOM}${RANDOM}"
mkdir -p "$out"
pwd > "$out/cwd"
print -rl -- "$@" > "$out/args"
print -rn -- "${@[-1]}" > "$out/prompt"
env | grep -E '^(CLAUDE|ANTIGRAVITY|GEMINI_API_KEY|GOOGLE_API_KEY|ANTHROPIC_API_KEY)' | cut -d= -f1 > "$out/leaked"
print -r -- "$TMUX" > "$out/tmux"
print -r -- "fake agy ran in $(pwd)"
exit 7
"""


def transcript(path: Path, cwd: str, title: str, ask: str, answer: str, age_days: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records = [
        {"type": "user", "cwd": cwd, "timestamp": "2026-11-20T10:00:00.000Z", "message": {"content": ask}},
        {"type": "user", "timestamp": "2026-11-20T10:00:05.000Z", "isMeta": True, "message": {"content": "meta"}},
        {"type": "user", "timestamp": "2026-11-20T10:00:06.000Z", "message": {"content": "<task-notification>x"}},
        {"type": "assistant", "timestamp": "2026-11-20T10:01:00.000Z",
         "message": {"content": [{"type": "text", "text": answer}, {"type": "tool_use", "name": "Bash"}]}},
        {"type": "ai-title", "aiTitle": title},
    ]
    path.write_text("\n".join(json.dumps(r) for r in records) + "\nnot json\n")
    stamp = time.time() - age_days * 86400
    os.utime(path, (stamp, stamp))


def pure(fleet) -> None:
    check(fleet.slug("ANcpLua.NET.Sdk") == "ancplua-net-sdk", "slug folds dots and case")
    check(fleet.fold("\n\na\n\n\nb\n\n") == ["a", "", "b"], "fold keeps one blank between blocks, none at the ends")
    trusted = ["/Users/x/riderprojects", "/Users/x"]
    check(fleet.workspace("/Users/x/RiderProjects/csharp15", trusted, "/Users/x") == "/Users/x/RiderProjects",
          "workspace climbs to the nearest trusted parent, case-insensitively")
    check(fleet.workspace("/private/tmp/y", trusted, "/Users/x") == "/Users/x", "workspace falls back to home")
    env = fleet.clean_env({"CLAUDE_CODE_SESSION": "1", "ANTIGRAVITY_X": "1", "GEMINI_API_KEY": "k",
                           "ANTHROPIC_API_KEY": "k", "TMUX": "s", "PATH": "/bin"})
    check(env == {"PATH": "/bin"}, "clean_env drops chat identity, API keys and TMUX")
    check(fleet.live_ids([{"sessionId": "a", "pid": 1}, {"sessionId": "b", "pid": 2}, {"pid": 3}],
                         lambda pid: pid == 1) == {"a"}, "live_ids keeps sessions whose process runs")
    gist = fleet.summarize(['{"type":"user","cwd":"/w","timestamp":"2026-01-01T00:00:00Z","message":{"content":"hi"}}',
                            '{"type":"custom-title","customTitle":"mine"}', '{"type":"ai-title","aiTitle":"ai"}'])
    check(gist["title"] == "mine" and gist["cwd"] == "/w" and gist["asks"] == ("hi",), "summarize prefers a custom title")
    check(fleet.usage_left("Gemini Models\tFive Hour Limit Remaining\t83%\tx") == {"Five Hour Limit": 83},
          "usage_left reads agy usage")
    check(fleet.activity(["╭──╮", "❆ Running command... 3s", "> Auto mode"]).startswith("❆ Running"),
          "activity picks the spinner line")


def wait_for(cond, seconds: float = 10.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return cond()


def integration(fleet, home: Path) -> None:
    script = [sys.executable, "-B", str(HERE / "fleet.py")]
    env = dict(os.environ, HOME=str(home), TMUX_TMPDIR=str(home / "tmux"), TGC_TMUX_SOCKET="verify",
               PATH=f"{home / 'bin'}:{os.environ['PATH']}", CLAUDE_CODE_SESSION="leak", ANTIGRAVITY_TOKEN="leak",
               GEMINI_API_KEY="leak", GOOGLE_API_KEY="leak", ANTHROPIC_API_KEY="leak",
               TMUX="/caller/default,1,0", TMUX_PANE="%9")

    def tgc(*args: str, ok: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run([*script, *args], capture_output=True, text=True, env=env, timeout=60)
        if ok and done.returncode != 0:
            print(done.stdout, done.stderr)
        return done

    projects = home / ".claude" / "projects"
    work = home / "RiderProjects" / "alpha"
    work.mkdir(parents=True)
    transcript(projects / "-w-alpha" / "11111111-aaaa.jsonl", str(work), "Alpha title", "first ask", "the end", 20)
    (projects / "-w-alpha" / "11111111-aaaa" / "subagents").mkdir(parents=True)
    for traces in ("file-history", "session-env"):
        (home / ".claude" / traces / "11111111-aaaa").mkdir(parents=True)
    transcript(projects / "-w-beta" / "22222222-bbbb.jsonl", "/nowhere/beta", "Beta", "ask b", "end b", 20)
    transcript(projects / "-w-keep" / "33333333-cccc.jsonl", "/w/vitals", "Kept", "k", "k", 20)
    transcript(projects / "-w-new" / "44444444-dddd.jsonl", "/w/new", "New", "n", "n", 1)
    transcript(projects / "-w-live" / "55555555-eeee.jsonl", "/w/live", "Live", "l", "l", 20)
    (home / ".claude" / "sessions").mkdir(parents=True)
    (home / ".claude" / "sessions" / "1.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "55555555-eeee"}))
    settings = home / ".gemini" / "antigravity-cli" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"trustedWorkspaces": [str(home).lower(), str(work)]}))

    listed = json.loads(tgc("transcripts", "--keep", "vitals", "--json").stdout)
    ids = sorted(s["id"] for s in listed)
    check(ids == ["11111111-aaaa", "22222222-bbbb"], f"transcripts skips kept, recent and live sessions ({ids})")
    alpha = next(s for s in listed if s["id"].startswith("1"))
    check(alpha["title"] == "Alpha title" and alpha["asks"] == ["first ask"] and alpha["end"] == "the end",
          "transcripts reads title, asks and the last answer, skipping meta and notifications")

    tgc("prepare", "run1", "--report-to", "@orchestrator", "--keep", "vitals")
    metas = sorted((home / ".local/state/tgc/run1").glob("*/meta.json"))
    check(len(metas) == 2, "prepare writes one folder per session")
    m = {json.loads(p.read_text())["id"][:1]: json.loads(p.read_text()) for p in metas}
    check(m["1"]["workspace"] == str(work), "a trusted session folder is its chat's workspace")
    check(m["2"]["workspace"].lower() == str(home).lower(), "an untrusted folder falls back to a trusted home")
    prompt = (home / ".local/state/tgc/run1" / m["1"]["name"] / "prompt.md").read_text()
    check(prompt.rstrip().endswith("Report to: @orchestrator") and "subagents" in prompt and "first ask" in prompt,
          "the prompt ends with Report to and names the sidecar folder and the asks")

    (home / "bin").mkdir()
    (home / "bin" / "agy").write_text(FAKE_AGY)
    (home / "bin" / "agy").chmod(0o755)
    (home / ".zshenv").write_text(f'export PATH="{home / "bin"}:$PATH"\n')
    started = tgc("start", "run1")
    check("Five Hour Limit" in started.stdout and "started" in started.stdout, "start reports usage and starts chats")
    calls = home / "agy-calls"
    check(wait_for(lambda: calls.is_dir() and len(list(calls.iterdir())) == 2), "both chats ran agy")
    for call in sorted(calls.iterdir()) if calls.is_dir() else []:
        args = (call / "args").read_text().splitlines()
        check(args[:6] == ["--dangerously-skip-permissions", "--model", "gemini-4-neon", "--effort", "xhigh", "-i"],
              f"agy got bypass, Neon and xhigh ({call.name})")
        cwd = (call / "cwd").read_text().strip()
        sent = (call / "prompt").read_text()
        own = next(p for p in (home / ".local/state/tgc/run1").glob("*/prompt.md") if p.read_text().rstrip("\n") == sent)
        check(bool(own), "the prompt reached agy byte for byte")
        check((call / "leaked").read_text().split() == [], f"no CLAUDE, ANTIGRAVITY or API key variable leaked ({cwd})")
        pane_tmux = (call / "tmux").read_text().strip()
        check("/verify," in pane_tmux and "/caller" not in pane_tmux,
              f"the chat sees its own tmux server, not the caller's ({pane_tmux.split(',')[0][-30:]})")
    again = tgc("start", "run1")
    check(again.stdout.count("already running") == 2, "a second start leaves running chats alone")
    peek = tgc("peek", "run1")
    check(peek.stdout.count("exited 7") == 2 and "fake agy ran in" in peek.stdout,
          "peek shows each window's last screen after agy exited, first line included")
    check("exited 7" in tgc("peek", "run1", "--brief").stdout, "peek --brief gives one line per chat")

    refused = tgc("trash", "run1", ok=False)
    check(refused.returncode != 0 and (projects / "-w-alpha" / "11111111-aaaa.jsonl").exists(), "trash needs --yes")
    beta = projects / "-w-beta" / "22222222-bbbb.jsonl"
    beta.write_text(beta.read_text() + "{}\n")  # someone resumed beta after prepare
    trashed = tgc("trash", "run1", "--yes")
    check(not (projects / "-w-alpha" / "11111111-aaaa.jsonl").exists()
          and not (projects / "-w-alpha" / "11111111-aaaa").exists(), "trash moves transcript and sidecar")
    check(beta.exists() and "changed since prepare" in trashed.stdout, "trash keeps a transcript changed since prepare")
    check(not any((home / ".claude" / d / "11111111-aaaa").exists() for d in ("file-history", "session-env")),
          "trash takes the session's file-history and session-env along")
    check(len(list((home / ".Trash").glob("tgc-run1-*"))) == 4,
          "the Trash holds transcript, sidecar, file-history and session-env")

    summaries = home / ".gemini" / "antigravity-cli" / "conversation_summaries.db"
    with sqlite3.connect(summaries) as con:
        con.execute("create table conversation_summaries (conversation_id text, preview text)")
        con.executemany("insert into conversation_summaries values (?, ?)", [
            ("c-run1", prompt[:90]), ("c-titled", "Mine Claude Code Transcript"), ("c-other-run", "tgc run run10, chat x"),
            ("c-mine", "Stop iCloud")])
        con.execute("create virtual table conversations_fts using fts5(conversation_id unindexed, body)")
        con.executemany("insert into conversations_fts values (?, ?)", [
            ("c-titled", prompt.replace(m["1"]["name"], m["2"]["name"])), ("c-titled", "a later step"),
            ("c-other-run", "tgc run run10, chat x: you are"), ("c-mine", "about tgc and run1 in passing")])
    (home / ".gemini" / "antigravity-cli" / "brain" / "c-run1").mkdir(parents=True)
    check(prompt.startswith(f"tgc run run1, chat {m['1']['name']}: "), "the prompt opens with the run's marker")
    check(tgc("finish", "run1", ok=False).returncode != 0, "finish needs --yes")
    tgc("finish", "run1", "--yes")
    check(not (home / ".local/state/tgc/run1").exists(), "finish moves the run folder to the Trash")
    cleaned = (home / "agy-clean").read_text().split() if (home / "agy-clean").exists() else []
    check(cleaned == ["conversations", "clean", "--yes", "c-run1", "c-titled"],
          f"finish deletes exactly the run's agy conversations ({cleaned})")
    check(not (home / ".gemini/antigravity-cli/brain/c-run1").exists(), "finish moves their brain folders to the Trash")
    check(subprocess.run(["tmux", "-L", "verify", "has-session", "-t", "=run1"], env=env, capture_output=True)
          .returncode != 0, "finish ends the tmux session")
    caches = json.loads(tgc("caches", "--json").stdout)
    check(isinstance(caches, list), "caches answers in an empty home")
    subprocess.run(["tmux", "-L", "verify", "kill-server"], env=env, capture_output=True)


def main() -> int:
    for tool in ("tmux", "zsh"):
        if not shutil.which(tool):
            print(f"SKIP: {tool} is not installed")
            return 0
    with tempfile.TemporaryDirectory(prefix="tgc-verify-") as tmp:
        home = Path(tmp).resolve()
        (home / "tmux").mkdir()
        fleet = load_fleet(home)
        pure(fleet)
        integration(fleet, home)
    print(f"{len(FAILURES)} failed" if FAILURES else "all checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
