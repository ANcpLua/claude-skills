#!/usr/bin/env python3
"""Prove fleet.py in a throwaway home: pure functions first, then a real tmux server on a private socket with a fake
agy that records its folder, arguments, prompt and environment and leaves a process running in the background, as a
chat may. Spends no Gemini usage and touches nothing of the real HOME: the fleet's PATH holds only the fake agy, the
system and tmux, so Alexander's agy in ~/.local/bin can't start (it did once on 2026-12-11, when a check ran before
the fake was in place). The first tmux server runs on a socket named after this process in tmux's default folder, as
the fleet's does on the Mac; the second in the throwaway home through TMUX_TMPDIR, as scripts/tgc_eval.py runs it.

Run from anywhere: python3 -B verify.py   (needs tmux and zsh; exits 1 if a check fails)
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAILURES: list[str] = []
SOCKET = f"tgc-verify-{os.getpid()}"
FRESH = "fresh"  # a server the fleet starts itself, in the throwaway home (a socket path has room for 104 bytes)
TMUX_DIR = Path("/tmp") / f"tmux-{os.getuid()}"
# The background processes the fake agy left, with their start times, ended at the end if a check failed before.
CHILDREN: dict[int, str] = {}

FAKE_AGY = r"""#!/bin/zsh
case "$1" in
  usage) print -r -- $'Gemini Models\tWeekly Limit Remaining\t61%\tx'; print -r -- $'Gemini Models\tFive Hour Limit Remaining\t88%\tx'; exit 0 ;;
  --version) print -r -- "agy 0.0.0-fake"; exit 0 ;;
  conversations) [[ -e "$HOME/agy-locked" ]] && exit 1; print -rl -- "$@" > "$HOME/agy-clean"; exit 0 ;;
esac
id="${RANDOM}${RANDOM}"
out="$HOME/agy-staging/$id"
mkdir -p "$out" "$HOME/agy-calls"
pwd -P > "$out/cwd"
print -rl -- "$@" > "$out/args"
print -rn -- "${@[-1]}" > "$out/prompt"
print -rn -- "$TGC_CHAT" > "$out/mark"
env | grep -E '^(CLAUDE|ANTIGRAVITY|CREW_|GEMINI_API_KEY|GOOGLE_API_KEY|ANTHROPIC_API_KEY|TMUX=|TMUX_PANE=)' | cut -d= -f1 > "$out/leaked"
# A process the chat leaves running in a session of its own, as a daemon does: no hangup of its window reaches it,
# and only its mark tells finish that it is the chat's.
"@PYTHON@" -c 'import subprocess as s, sys; print(s.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True, stdin=s.DEVNULL, stdout=s.DEVNULL, stderr=s.DEVNULL).pid, end="")' > "$out/child"
# Written aside and moved in whole: on CI (2026-12-11) the checks read a call before its last file existed.
mv "$out" "$HOME/agy-calls/$id"
print -r -- "fake agy ran in $(pwd)"
exit 7
"""
# The caller's identity, keys and a crew worker's mark (a crew worker may run tgc), none of which may reach a chat.
LEAKS = {"CLAUDE_CODE_SESSION": "leak", "ANTIGRAVITY_TOKEN": "leak", "GEMINI_API_KEY": "leak",
         "GOOGLE_API_KEY": "leak", "ANTHROPIC_API_KEY": "leak", "CREW_WORKER": "worker9/a-crew-workers-mark"}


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
    age(path, age_days)


def age(path: Path, days: float) -> None:
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))


def start_time(pid: int) -> str:
    return " ".join(subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True).stdout.split())


def running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_for(cond, seconds: float = 10.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return cond()


def pure(fleet) -> None:
    check(fleet.slug("ANcpLua.NET.Sdk") == "ancplua-net-sdk", "slug folds dots and case")
    check(fleet.fold("\n\na\n\n\nb\n\n") == ["a", "", "b"], "fold keeps one blank between blocks, none at the ends")
    trusted = ["/Users/x/riderprojects/vitals", "/Users/x/RiderProjects", "/Users/x"]
    check(fleet.workspace("/Users/x/RiderProjects/csharp15", trusted, "/Users/x") == "/Users/x/RiderProjects",
          "workspace climbs to the nearest trusted parent")
    check(fleet.workspace("/Users/x/RiderProjects/vitals", trusted, "/Users/x") == "/Users/x/RiderProjects",
          "a differently cased entry doesn't count, as in agy: it climbs to the exact parent")
    check(fleet.workspace("/private/tmp/y", trusted, "/Users/x") == "/Users/x", "workspace falls back to home")
    check(Path(fleet.tmux_core.__file__).resolve() == HERE / "tmux_core.py",
          "fleet.py loads the tmux core of its own folder")
    caller = {"HOME": "/h", "PATH": "/bin", "CLAUDE_CODE_SESSION": "1", "ANTIGRAVITY_X": "1", "GEMINI_API_KEY": "k",
              "ANTHROPIC_API_KEY": "k", "TMUX": "s", "TMUX_PANE": "%1", "CREW_WORKER": "worker9/t", "TERM": "xterm"}
    mark = "TGC_CHAT=r/n/" + "a" * 32
    argv = fleet.window_argv("/w/C#x", Path("/s/prompt.md"), mark, caller)
    zsh = argv.index("/bin/zsh") if "/bin/zsh" in argv else len(argv)
    pairs = dict(p.split("=", 1) for p in argv[4:zsh])
    check(argv[:4] == ["/bin/sh", "-c", fleet.tmux_core.ENTER, "tgc-env"]
          and pairs == {"HOME": "/h", "PATH": "/bin", "TGC_CHAT": "r/n/" + "a" * 32},
          f"a chat's window takes the core's allowlist and its own mark, nothing else ({sorted(pairs)})")
    check(argv[zsh + 1:zsh + 5] == ["-c", fleet.RUN_AGY, "tgc-chat", "/w/C#x"]
          and argv[zsh + 5:] == ["/s/prompt.md", *fleet.agy_argv()],
          "the folder reaches the window as cd's argument, not tmux's -c, which expands #")
    check(fleet.with_token("r", {"name": "../../x"}) == {"name": "../../x"},
          "start writes no token for a name that is no folder of the run")
    check(fleet.chat_mark("r", {"name": "n", "token": "a" * 32}) == mark
          and fleet.chat_mark("r", {"name": "n", "token": "x;"}) is None and fleet.chat_mark("r", {"name": "n"}) is None,
          "a chat's mark carries prepare's token, and only one in its form")
    check(fleet.live_ids([{"sessionId": "a", "pid": 1}, {"sessionId": "b", "pid": 2}, {"pid": 3}],
                         lambda pid: pid == 1) == {"a"}, "live_ids keeps sessions whose process runs")
    gist = fleet.summarize(['{"type":"user","cwd":"/w","timestamp":"2026-01-01T00:00:00Z","message":{"content":"hi"}}',
                            '{"type":"custom-title","customTitle":"mine"}', '{"type":"ai-title","aiTitle":"ai"}'])
    check(gist["title"] == "mine" and gist["cwd"] == "/w" and gist["asks"] == ("hi",), "summarize prefers a custom title")
    check(fleet.usage_left("Gemini Models\tFive Hour Limit Remaining\t83%\tx") == {"Five Hour Limit": 83},
          "usage_left reads agy usage")
    check(fleet.activity(["Running the tests fails, why?", "❆ Thinking... 41s", "> Auto mode"]) == "❆ Thinking... 41s",
          "activity takes the latest spinner line, not an echoed ask above it")
    check(not fleet.NAME.fullmatch("run1\n") and fleet.NAME.fullmatch("run_1-a"), "a run name is checked as a whole")
    check({label: command for label, _, command, _ in fleet.CACHES}.get("mise downloads") == "mise cache clear",
          "mise's cache is cleared with `mise cache clear`, not prune (prune freed 0 files on 2026-12-11)")
    rendering(fleet)
    check(fleet.owned_paths({"id": "../../precious", "project": "-w"}) is None
          and fleet.owned_paths({"id": "abcd1234-ef", "project": "../x"}) is None
          and fleet.owned_paths({"id": "abcd1234-ef", "project": "-w"}) is not None,
          "owned_paths refuses an id or project that leaves ~/.claude")


def rendering(fleet) -> None:
    """The rendered transcript: [L<n>] is the JSONL line, every kind of record shows up, a long block is cut in the
    middle with a pointer to its line, a line that isn't JSON is kept, bookkeeping is left out."""
    long_text = "start-of-long " + "x" * 9000 + " end-of-long"
    lines = [
        json.dumps({"type": "user", "timestamp": "2026-11-20T10:00:00Z", "message": {"content": "mark-L1 hello"}}),
        "not json mark-L2",
        json.dumps({"type": "api-request", "body": "skipped-bookkeeping"}),
        json.dumps({"type": "assistant", "message": {"content": [
            {"type": "thinking", "thinking": "mark-L4 pondering"},
            {"type": "text", "text": "mark-L4 " + long_text},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls mark-L4", "description": "list"}}]}}),
        "",
        json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": [{"type": "text", "text": "mark-L6 result"}]}]}}),
        json.dumps({"type": "attachment", "attachment": {"type": "queued_command", "prompt": "mark-L7 queued"}}),
        json.dumps({"type": "system", "subtype": "informational", "content": "mark-L8 note"}),
    ]
    out = "".join(fleet.render(lines, "/p/s.jsonl"))
    blocks = {}
    for chunk in out.split("\n[L")[1:]:
        n = int(chunk.split("]", 1)[0])
        blocks.setdefault(n, []).append(chunk)
    marked = {n for n in (1, 2, 4, 6, 7, 8)}
    check(set(blocks) == marked and all(all(f"mark-L{n}" in c for c in cs) for n, cs in blocks.items()),
          f"[L<n>] in the rendering is the record's JSONL line ({sorted(blocks)})")
    check("not json mark-L2" in out and "skipped-bookkeeping" not in out,
          "a line that isn't JSON is kept, bookkeeping records are left out")
    check("TOOL Bash: ls mark-L4  # list" in out and "thinking" in out and "RESULT: mark-L6 result" in out,
          "tool calls, thinking and tool results are rendered")
    cut = next((c for c in blocks.get(4, []) if "start-of-long" in c), "")
    check("start-of-long" in cut and "end-of-long" in cut and "chars cut, full text at JSONL line 4]" in cut
          and len(cut) < fleet.CUT + 200, "a long block keeps start and end and names its cut and JSONL line")
    short = "".join(fleet.render([json.dumps({"type": "user", "message": {"content": "y" * 100}})], "/p"))
    check("chars cut" not in short, "a short block stays whole")


def recovery(fleet, home: Path) -> None:
    """The prompt's commands for reading a cut block print windows of its JSONL line that a chat's tool output holds:
    in the 40 newest transcripts of 2026-12-13, 235 lines ran over 46,080 characters, the longest to 1.95 million."""
    session = fleet.Session("abcd1234-ef", "-w", "/p/s.jsonl", None, "/w", "a", "b", 0, 1, "t", (), "")
    prompt = fleet.prompt_text(session, run="r", name="n", count=1, work="/w/work", report_to="@o", today="2026-12-13",
                               report_file="/w/work/report.md", rendered="/w/transcript.md", lines=1)
    jsonl = home / "long.jsonl"
    line = json.dumps({"type": "user", "message": {"content": "z" * 200_000}})
    jsonl.write_text("{}\n" + line + "\n")
    commands = re.findall(r"`(sed -n '<n>p' <file>[^`]*)`", prompt)
    shown = [subprocess.run(["/bin/sh", "-c", c.replace("<n>", "2").replace("<file>", shlex.quote(str(jsonl)))],
                            capture_output=True, text=True).stdout.rstrip("\n") for c in commands]
    check(len(shown) >= 2 and all(0 < len(s) <= 46_080 for s in shown) and line.startswith("".join(shown)),
          f"the prompt reads a cut block's JSONL line in windows that fit a tool output ({[len(s) for s in shown]})")


def integration(fleet, home: Path) -> None:
    bin_dir = home / "bin"
    bin_dir.mkdir()
    (bin_dir / "agy").write_text(FAKE_AGY.replace("@PYTHON@", sys.executable))
    (bin_dir / "agy").chmod(0o755)
    system_path = ":".join(dict.fromkeys([str(bin_dir), str(Path(shutil.which("tmux")).parent), "/usr/bin", "/bin"]))
    (home / ".zshenv").write_text(f'export PATH="{system_path}"\n')
    check(shutil.which("agy", path=system_path) == str(bin_dir / "agy"), "the fleet's PATH reaches only the fake agy")
    env = dict(os.environ, HOME=str(home), TGC_TMUX_SOCKET=SOCKET, PATH=system_path,
               TMUX="/caller/default,1,0", TMUX_PANE="%9", **LEAKS)
    env.pop("TMUX_TMPDIR", None)
    tmux_env = dict(env)
    tmux_env.pop("TMUX")

    def tgc(*args: str, ok: bool = True, socket_name: str = SOCKET, **extra: str) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, "-B", str(HERE / "fleet.py"), *args], capture_output=True, text=True,
                              env=dict(env, TGC_TMUX_SOCKET=socket_name, **extra), timeout=120)
        if ok and done.returncode != 0:
            print(done.stdout, done.stderr)
        return done

    # A tmux server already running with the caller's identity and keys in its environment: the windows the fleet
    # opens in it must still start clean.
    subprocess.run(["tmux", "-L", SOCKET, "-f", "/dev/null", "new-session", "-d", "-s", "dirty"], env=tmux_env, check=True)

    projects = home / ".claude" / "projects"
    work = home / "RiderProjects" / "alpha"
    work.mkdir(parents=True)
    transcript(projects / "-w-alpha" / "11111111-aaaa.jsonl", str(work), "Alpha title", "first ask", "the end", 20)
    sub = projects / "-w-alpha" / "11111111-aaaa" / "subagents" / "workflows" / "wf_1"
    sub.mkdir(parents=True)
    (sub / "agent-a1.jsonl").write_text("\n".join([
        json.dumps({"type": "user", "isSidechain": True, "message": {"content": "sub ask"}}),
        json.dumps({"type": "assistant", "isSidechain": True, "message": {"content": [
            {"type": "text", "text": "sub answer"}]}})]) + "\n")
    (sub / "agent-a1.meta.json").write_text(json.dumps({"agentType": "Explore", "description": "dig"}))
    (projects / "-w-alpha" / "11111111-aaaa" / "tool-results").mkdir()
    for traces in ("file-history", "session-env"):
        (home / ".claude" / traces / "11111111-aaaa").mkdir(parents=True)
    transcript(projects / "-w-beta" / "22222222-bbbb.jsonl", "/nowhere/beta", "Beta", "ask b", "end b", 20)
    transcript(projects / "-w-keep" / "33333333-cccc.jsonl", "/w/vitals", "Kept", "k", "k", 20)
    transcript(projects / "-w-new" / "44444444-dddd.jsonl", "/w/new", "New", "n", "n", 1)
    transcript(projects / "-w-live" / "55555555-eeee.jsonl", "/w/live", "Live", "l", "l", 20)
    transcript(projects / "-w-hot" / "66666666-ffff.jsonl", "/w/hot", "Hot", "h", "h", 0.001)
    sessions = home / ".claude" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "1.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "55555555-eeee"}))
    settings = home / ".gemini" / "antigravity-cli" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"trustedWorkspaces": [str(home).lower(), str(work)]}))

    listed = json.loads(tgc("transcripts", "--keep", "vitals", "--json").stdout)
    ids = sorted(s["id"] for s in listed)
    check(ids == ["11111111-aaaa", "22222222-bbbb"], f"transcripts skips kept, recent and live sessions ({ids})")
    alpha = next((s for s in listed if s["id"].startswith("1")), {})
    check(alpha.get("title") == "Alpha title" and alpha.get("asks") == ["first ask"] and alpha.get("end") == "the end",
          "transcripts reads title, asks and the last answer, skipping meta and notifications")
    named = tgc("prepare", "hotrun", "--report-to", "@o", "--session", "66666666").stdout
    check("left out" in named or not (home / ".local/state/tgc/hotrun").exists(),
          "prepare leaves out a named session touched within the last hour")
    named = tgc("prepare", "namedrun", "--report-to", "@o", "--session", "22222222", "--session", "99999999").stdout
    check("left out: 99999999;" in named, f"prepare names the session that it can't find ({named.strip()[-120:]})")
    check(tgc("prepare", "allrun", "--report-to", "@o", "--session", "", ok=False).returncode != 0,
          "prepare doesn't take an empty --session for every session")

    prepared = tgc("prepare", "run1", "--report-to", "@orchestrator", "--keep", "vitals")
    run_folder = home / ".local/state/tgc/run1"
    m = {json.loads(p.read_text())["id"][:1]: json.loads(p.read_text()) for p in sorted(run_folder.glob("*/meta.json"))}
    check(set(m) == {"1", "2"} and prepared.returncode == 0, "prepare writes one folder per session")
    check(all(fleet.TOKEN.fullmatch(str(v.get("token"))) for v in m.values()) and m["1"]["token"] != m["2"]["token"],
          "prepare gives each chat a token of its own for its mark")
    check(m.get("1", {}).get("workspace") == str(work), "a trusted session folder is its chat's workspace")
    check(m.get("2", {}).get("workspace", "").lower() == str(home).lower(), "an untrusted folder falls back to home")
    prompt = (run_folder / m["1"]["name"] / "prompt.md").read_text()
    check(prompt.startswith(f"tgc run run1, chat {m['1']['name']}: "), "the prompt opens with the run's marker")
    check(prompt.rstrip().endswith("Report to: @orchestrator") and "subagents" in prompt and "first ask" in prompt,
          "the prompt ends with Report to and names the sidecar folder and the asks")
    check("<<'EOF'" in prompt, "the prompt has the chats mail through a quoted heredoc")
    item = run_folder / m["1"]["name"]
    rendered = (item / "transcript.md").read_text() if (item / "transcript.md").exists() else ""
    check("[L1] 2026-11-20T10:00:00 USER: first ask" in rendered and "[L6] (not a JSON record) not json" in rendered,
          "prepare renders the transcript with its JSONL line numbers, non-JSON lines included")
    sub_md = item / "subagents" / "workflows" / "wf_1" / "agent-a1.md"
    check(sub_md.exists() and "[L2] ASSISTANT sidechain: sub answer" in sub_md.read_text()
          and "Subagent Explore: dig" in sub_md.read_text(), "prepare renders each subagent with its own [L<n>]")
    check(f"{item / 'transcript.md'} (" in prompt and str(sub_md) in prompt and "tool-results" in prompt,
          "the prompt names the rendered transcript, each rendered subagent and tool-results/")
    kinds = ("Scripts and code they built", "Measurements:", "Decisions:", "Open bugs:", "Rule friction:")
    check(all(k in prompt for k in kinds) and "## Checked and rejected" in prompt and "300 characters" in prompt
          and "first to its last line" in prompt and "practical example" in prompt,
          "the prompt asks for the five kinds, whole reading, quotes, rejected candidates and an example each")
    check("worth (high, medium or low)" in prompt and "Low worth is no reason to drop a candidate" in prompt
          and "path:line" in prompt and "is false" in prompt and "Ten findings" not in prompt,
          "the prompt rejects a candidate only as kept elsewhere (path:line) or false, and marks low worth instead")
    check("heavy <command>" in prompt and "lockf" not in prompt, "the prompt sends heavy steps through heavy")
    check("one of three reasons only" in prompt and "in other words counts as kept" in prompt
          and "It was decided or is gone" in prompt and "removed or archived" in prompt
          and "same proof as any other" in prompt and "still exists and was not decided" in prompt,
          "the prompt rejects what is kept in other words or decided or gone, and holds low worth to the same proof")
    check(str(run_folder / m["1"]["name"] / "work" / "report.md") in prompt and "## Finding N: <title>" in prompt,
          "the prompt puts the report inside the chat's work folder and fixes the finding headings")

    started = tgc("start", "run1")
    check("Five Hour Limit" in started.stdout and started.stdout.count("started in") == 2,
          "start reports usage and starts both chats")
    calls = home / "agy-calls"
    check(wait_for(lambda: calls.is_dir() and len(list(calls.iterdir())) == 2), "both chats ran the fake agy")
    prompts = {p.read_text().rstrip("\n"): json.loads((p.parent / "meta.json").read_text())
               for p in run_folder.glob("*/prompt.md")}
    for call in sorted(calls.iterdir()) if calls.is_dir() else []:
        args = (call / "args").read_text().splitlines()
        check(args[:6] == ["--dangerously-skip-permissions", "--model", "gemini-4-neon", "--effort", "xhigh", "-i"],
              f"agy got bypass, Neon and xhigh ({call.name})")
        meta = prompts.get((call / "prompt").read_text())
        check(meta is not None, "the prompt reached agy byte for byte")
        if meta:
            cwd = Path((call / "cwd").read_text().strip()).resolve()
            check(cwd == Path(meta["workspace"]).resolve(), f"the chat started in its workspace ({cwd.name})")
        leaked = (call / "leaked").read_text().split()
        check(leaked == [], f"no identity, key, crew mark or TMUX variable reached the chat from a dirty server ({leaked})")
        if meta:
            check((call / "mark").read_text() == f"run1/{meta['name']}/{meta['token']}", "the chat carries its mark")

    work_1 = run_folder / m["1"]["name"] / "work"
    check(f"{work_1}/notes.md" in prompt, "the prompt has the chat keep its notes in its work folder")
    (work_1 / "notes.md").write_text("candidates so far; last line read: L3\n")
    first_calls = set(calls.iterdir())
    again = tgc("start", "run1").stdout
    check(again.count("restarted") == 2, "a second start restarts chats that ended without a report")
    check(wait_for(lambda: len(list(calls.iterdir())) == 4), "the restarted chats ran agy again")
    restarted = {}
    for call in set(calls.iterdir()) - first_calls:
        text = (call / "prompt").read_text()
        restarted[next((k for k, v in m.items() if text.startswith(f"tgc run run1, chat {v['name']}: ")), "?")] = text
    check(set(restarted) == {"1", "2"} and all(p.rstrip().endswith("Report to: @orchestrator") and "is a restart" in p
                                               for p in restarted.values()),
          "a restarted chat keeps the marker first and Report to last, and is told that it is a restart")
    check(f"{work_1}/: notes.md" in restarted.get("1", "") and "left nothing" in restarted.get("2", ""),
          "a restarted chat is pointed at what its work folder already holds")
    report_file = run_folder / m["1"]["name"] / "work" / "report.md"
    report_file.write_text(f"tgc {m['1']['name']}: 2 findings\n\nChecked x.\n## Finding 1: first thing\n1. **What:** a\n"
                           "## Finding 2: second thing\n2. **Today:** b\n")
    listed_reports = tgc("reports", "run1").stdout
    check("2 findings" in listed_reports and "## Finding 2: second thing" in listed_reports and "What" not in listed_reports
          and "no report yet" in listed_reports, "reports lists first lines and finding headings, and who is still out")
    third = tgc("start", "run1").stdout
    check("done, the report is in" in third and third.count("restarted") == 1,
          "start leaves a chat with a report alone and restarts the other")
    time.sleep(1)
    wait_for(lambda: len(list(calls.iterdir())) == 5)
    children = [int((call / "child").read_text()) for call in calls.iterdir()]
    CHILDREN.update({pid: start_time(pid) for pid in children})
    check(len(children) == 5 and all(running(pid) for pid in children),
          f"the chats' background processes outlive their windows ({[running(pid) for pid in children]})")
    peek = tgc("peek", "run1")
    check(peek.stdout.count("exited 7") == 2 and "fake agy ran in" in peek.stdout,
          "peek shows each window's last screen after agy exited, first line included")
    check("exited 7" in tgc("peek", "run1", "--brief").stdout, "peek --brief gives one line per chat")

    # trash: refusals first
    alpha_t, beta_t = projects / "-w-alpha" / "11111111-aaaa.jsonl", projects / "-w-beta" / "22222222-bbbb.jsonl"
    refused = tgc("trash", "run1", ok=False)
    check(refused.returncode != 0 and alpha_t.exists(), "trash needs --yes")
    precious = home / "RiderProjects" / "precious"
    precious.mkdir()
    evil = run_folder / "evil-99999999"
    evil.mkdir()
    (evil / "meta.json").write_text(json.dumps({"name": "evil-99999999", "id": "../../RiderProjects/precious",
                                                "project": "-w-alpha", "sidecar": str(precious),
                                                "transcript": str(precious), "mtime_ns": 0}))
    beta_meta = run_folder / m["2"]["name"] / "meta.json"
    tampered = json.loads(beta_meta.read_text()) | {"sidecar": str(precious)}
    beta_meta.write_text(json.dumps(tampered))
    beta_t.write_text(beta_t.read_text() + "{}\n")  # someone resumed beta after prepare
    (sessions / "2.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "11111111-aaaa"}))
    first_try = tgc("trash", "run1", "--yes").stdout
    check(alpha_t.exists() and "open or changed" in first_try, "trash keeps the transcript of a session that is open")
    (sessions / "2.json").unlink()
    trashed = tgc("trash", "run1", "--yes").stdout
    check(precious.is_dir() and "names no session" in trashed, "a tampered meta.json gets nothing moved")
    check(beta_t.exists() and "changed since prepare" in trashed, "trash keeps a transcript changed since prepare")
    check(not alpha_t.exists() and not (projects / "-w-alpha" / "11111111-aaaa").exists(),
          "trash moves transcript and sidecar")
    check(not any((home / ".claude" / d / "11111111-aaaa").exists() for d in ("file-history", "session-env")),
          "trash takes the session's file-history and session-env along")
    check(len(list((home / ".Trash").glob("tgc-run1-*"))) == 4,
          "the Trash holds transcript, sidecar, file-history and session-env")

    # finish: only the run's own agy conversations go
    agy_home = home / ".gemini" / "antigravity-cli"
    beta_prompt = (run_folder / m["2"]["name"] / "prompt.md").read_text()
    with sqlite3.connect(agy_home / "conversation_summaries.db") as con:
        con.execute("create table conversation_summaries (conversation_id text, preview text)")
        con.executemany("insert into conversation_summaries values (?, ?)", [
            ("c-run1", prompt[:90]), ("c-titled", "Mine Claude Code Transcript"), ("c-quote", "Why did it stop?"),
            ("c-case", "TGC RUN RUN1, chat x"), ("c-under", "x"), ("c-mine", "Stop iCloud")])
        con.execute("create virtual table conversations_fts using fts5(conversation_id unindexed, chunk_index unindexed,"
                    " user_body, agent_body)")
        con.executemany("insert into conversations_fts values (?, ?, ?, ?)", [
            ("c-run1", 0, prompt, "working"),
            ("c-titled", 0, beta_prompt, "working"), ("c-titled", 1, "a later step", ""),
            ("c-quote", 0, f"Why did tgc run run1, chat {m['1']['name']}: stop?", prompt),
            ("c-case", 0, prompt.replace("tgc run run1", "tgc run RUN1"), ""),
            ("c-under", 0, prompt.replace("tgc run run1", "tgc run run_1"), ""),
            ("c-mine", 0, "about tgc and run1 in passing", "")])
    for cid in ("c-run1", "c-titled", "c-quote"):
        (agy_home / "brain" / cid).mkdir(parents=True)
    check(tgc("finish", "run1", ok=False).returncode != 0, "finish needs --yes")
    (home / "agy-locked").touch()
    check(tgc("finish", "run1", "--yes", ok=False).returncode != 0 and run_folder.exists(),
          "finish keeps the run folder when agy keeps the conversations")
    (home / "agy-locked").unlink()
    finished = tgc("finish", "run1", "--yes")
    check(finished.returncode == 0 and wait_for(lambda: not any(running(pid) for pid in children), 5),
          f"finish ends what the chats left running in the background, by their mark ({finished.stdout.strip()})")
    cleaned = (home / "agy-clean").read_text().split() if (home / "agy-clean").exists() else []
    check(cleaned == ["conversations", "clean", "--yes", "c-run1", "c-titled"],
          f"finish deletes exactly the run's agy conversations, not quotes, other cases or runs ({cleaned})")
    check(not (agy_home / "brain/c-run1").exists() and (agy_home / "brain/c-quote").exists(),
          "finish moves only their brain folders to the Trash")
    check(not run_folder.exists(), "finish moves the run folder to the Trash")
    has = lambda s: subprocess.run(["tmux", "-L", SOCKET, "has-session", "-t", f"={s}"], env=tmux_env,
                                   capture_output=True).returncode == 0
    check(not has("run1") and has("dirty"), "finish ends the run's tmux session and no other")
    check(isinstance(json.loads(tgc("caches", "--json").stdout), list), "caches answers in an empty home")
    scratch, old = home / "scratch", time.time() - 3 * 86_400
    for name, written in (("111", old), ("222", old), ("333", time.time())):
        (scratch / name / "scratchpad").mkdir(parents=True)
        (scratch / name / "scratchpad" / "a.dmp").write_bytes(b"x" * 1000)
        for path in (scratch / name / "scratchpad" / "a.dmp", scratch / name / "scratchpad", scratch / name):
            os.utime(path, (written, written))
    os.utime(scratch / "222", None)  # An old file in a folder that was touched today: somebody is there.
    rows = {r["cache"]: r for r in fleet.scratch_rows(scratch, time.time())}
    check(set(rows) == {"Idle scratch folders (1)", "Live scratch folders (2)"}
          and rows["Idle scratch folders (1)"]["folders"] == ["111"] and rows["Idle scratch folders (1)"]["bytes"] == 1000
          and fleet.scratch_rows(home / "nowhere", 0) == [], "caches tells scratch folders in use from those left behind")
    fresh_server(tgc, home, calls, beta_t)


def fresh_server(tgc, home: Path, calls: Path, beta: Path) -> None:
    """A run on a tmux server the fleet starts itself, in a folder TMUX_TMPDIR names, from a caller that carries a
    crew worker's mark: the server takes the core's clean environment, so it hands no mark to later sessions, and no
    chat's command line becomes the server's; finish removes the socket file the ended server leaves."""
    age(beta, 20)  # trash kept beta, changed since prepare; a new run takes it as an old session again
    folder = str(home / "tmux")
    tgc("prepare", "run2", "--report-to", "@o", "--session", "22222222", socket_name=FRESH, TMUX_TMPDIR=folder)
    before = set(calls.iterdir())
    opened = tgc("start", "run2", socket_name=FRESH, TMUX_TMPDIR=folder)
    socket_file = home / "tmux" / f"tmux-{os.getuid()}" / FRESH
    check(opened.returncode == 0 and wait_for(lambda: len(set(calls.iterdir()) - before) == 1)
          and socket_file.is_socket() and not (TMUX_DIR / FRESH).exists(),
          "start opens the chat on a server of its own, in the folder TMUX_TMPDIR names")
    plain = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "TMUX_TMPDIR": folder}
    tmux = lambda *a: subprocess.run(["tmux", "-L", FRESH, *a], capture_output=True, text=True, env=plain).stdout
    globals_ = tmux("show-environment", "-g").splitlines()
    check(globals_ and not [g for g in globals_ if g.startswith(("CREW_", "CLAUDE", "ANTIGRAVITY", "ANTHROPIC", "GEMINI"))],
          "a tmux server the fleet starts carries no crew mark, identity or key for its later sessions")
    pid = tmux("display-message", "-p", "#{pid}").strip()
    command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout
    check(bool(command.strip()) and "agy" not in command and "prompt.md" not in command,
          f"no chat's command line becomes the server's ({' '.join(command.split())[:90]})")
    check(tmux("list-windows", "-a", "-F", "#{window_name}").split() == [p.name for p in
                                                                        (home / ".local/state/tgc/run2").iterdir()
                                                                        if (p / "meta.json").exists()],
          "the start window is gone once the chat's window exists")
    CHILDREN.update({pid: start_time(pid) for c in set(calls.iterdir()) - before if (pid := int((c / "child").read_text()))})
    finished = tgc("finish", "run2", "--yes", socket_name=FRESH, TMUX_TMPDIR=folder)
    check(finished.returncode == 0 and not socket_file.exists() and "removed" in finished.stdout,
          f"finish removes the socket file its ended server leaves ({finished.stdout.strip()[-120:]})")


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
        recovery(fleet, home)
        try:
            integration(fleet, home)
        finally:
            plain = {k: v for k, v in os.environ.items() if k != "TMUX_TMPDIR"}
            subprocess.run(["tmux", "-L", SOCKET, "kill-server"], capture_output=True, env=plain)
            (TMUX_DIR / SOCKET).unlink(missing_ok=True)
            subprocess.run(["tmux", "-L", FRESH, "kill-server"], capture_output=True,
                           env=dict(plain, TMUX_TMPDIR=str(home / "tmux")))
            for pid, start in CHILDREN.items():  # the same start time: the fake's process, not a reused pid
                if running(pid) and start_time(pid) == start:
                    os.kill(pid, 9)
    print(f"{len(FAILURES)} failed" if FAILURES else "all checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
