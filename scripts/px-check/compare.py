#!/usr/bin/env python3
"""Two versions of px.py on the logs of this machine: which lines of the sheets differ. This is the check that finds what nobody thought of.

  python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py [--logs 60] [--jobs 3] [--keep FOLDER]
  … --root ~/px-public     on the public sessions that public.py gets, where this machine has none of its own

Prints numbers, crashes, self-contradictions and times. The differences and contradictions themselves go to FOLDER, one file for each log
and command, because the logs are private sessions and this repository is public: read them on the machine, and turn what is wrong into a
made-up case before it goes anywhere.
The same logs are taken each time, in an order that new logs don't change; logs of today are left out, because they still grow.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"
ASKED = {"facts": ("facts",), "recall": ("recall",), "runs": ("recall", "--runs")}
# Processor time and not the clock: beside other work the same call took ten times as long on 2026-12-24.
RUN = "import atexit, runpy, sys, time; atexit.register(lambda: sys.stderr.write(f'\\nCPU {time.process_time()}')); del sys.argv[0]; runpy.run_path(sys.argv[0], run_name='__main__')"
RUN_KINDS = ("test", "build", "lint", "ci", "commit", "push", "merge", "pull request", "install", "deploy", "release", "delete")
RUN_KIND_ALT = "|".join(re.escape(k) for k in RUN_KINDS)
HANDBACK_TOOLS = {"SubagentHandback", "StructuredOutput"}
NON_SHELL_TOOLS = {"Read", "Edit", "Write", "MultiEdit", "Glob", "Grep", "NotebookEdit", "TodoWrite", "LS"}
LIST_KEYS = ("did not start", "turned down or blocked, never ran", "other scripts", "checks typed into the line, by what they printed")
NONE_RE = re.compile(rf"^  ({RUN_KIND_ALT}): (no run|no look at the checks|none)$")
OWN_NONE_RE = re.compile(rf"^  ({RUN_KIND_ALT}): no run of its own;")
RUN_LINE_RE = re.compile(rf"^  ({RUN_KIND_ALT})(?: by ([^:]+))?: (L\d+(?:, L\d+)*)\b")
BASE_LINE_RE = re.compile(r"^  (?:before the first change|with the uncommitted changes stashed|on main)[^:]*: (L\d+)\b")
LIST_LINE_RE = re.compile(rf"^  ({'|'.join(re.escape(k) for k in LIST_KEYS)}): (.+)$")
FILES_CHANGED_RE = re.compile(r"^  files changed: (.+)$")
FILE_CHANGED_NOTE_RE = re.compile(r"^    (\S+): changed L(\d+)\b")
FILE_NO_CALL_RE = re.compile(r"^    (\S+): no call names it\b")
BOUND_RE = re.compile(r"^WHAT THE LOG SHOWS UP TO L(\d+)\b")
END_SECTION_RE = re.compile(r"^WHAT (?:THE USER SAID|CAME NEXT)\b")
TRAILING_MORE_RE = re.compile(r"\s+\(and \d+ earlier[^)]*\)$")
BASH_INPUT_RE = re.compile(r"<bash-input>.*</bash-input>", re.S)


def call_records(log_path: Path) -> tuple[dict[int, set[str]], set[int]]:
    """Map 1-indexed log lines that hold a call record to their tool names, plus lines with unreadable JSON."""
    calls: dict[int, set[str]] = {}
    torn: set[int] = set()
    with log_path.open(encoding="utf-8-sig", errors="replace") as f:
        for line_no, raw in enumerate(f, 1):
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except ValueError:
                torn.add(line_no)
                continue
            if not isinstance(rec, dict):
                continue
            kind, msg = rec.get("type"), rec.get("message")
            content = msg.get("content") if isinstance(msg, dict) else msg
            if kind == "assistant" and isinstance(content, list):
                tools = {
                    str(b.get("name"))
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "tool_use" and str(b.get("name")) not in HANDBACK_TOOLS
                }
                if tools:
                    calls.setdefault(line_no, set()).update(tools)
            elif kind == "user":
                text = content if isinstance(content, str) else "\n".join(
                    b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
                ) if isinstance(content, list) else ""
                if BASH_INPUT_RE.search(text):
                    calls.setdefault(line_no, set()).add("Bash")
            elif kind == "attachment" and isinstance(rec.get("attachment"), dict):
                got = rec["attachment"]
                if isinstance(got.get("command"), str) and str(got.get("type")).startswith("hook_") and ("stdout" in got or "exitCode" in got):
                    calls.setdefault(line_no, set()).add("Bash")
    return calls, torn


def _listed_files(rhs: str) -> list[str]:
    """Extract normalized changed file paths from a main-agent `files changed:` line."""
    if rhs.startswith(("none", "see ")):
        return []
    body = re.sub(r"\s+and \d+ (?:more|in temporary folders).*$", "", rhs)
    out = []
    for part in body.split(", "):
        name = re.sub(r"\s+\((?:\d+x|perhaps)\)$", "", part).strip()
        if name:
            out.append(name)
    return out


def _same_file(changed: str, named: str) -> bool:
    return changed == named or changed.endswith("/" + named.lstrip("./"))


def self_contradictions(sheet: str, log_path: Path | None = None) -> list[str]:
    """Flag contradictions within one `px.py facts` sheet, and against `log_path`'s call records when given."""
    lines = sheet.splitlines()
    start = next((idx + 1 for idx, line in enumerate(lines) if BOUND_RE.match(line)), 0)
    bound_match = BOUND_RE.match(lines[start - 1]) if start else None
    bound = int(bound_match.group(1)) if bound_match else None
    body = []
    for line in lines[start:]:
        if END_SECTION_RE.match(line):
            break
        body.append(line)

    issues: list[str] = []
    none_claims: dict[str, str] = {}
    listed_runs: dict[str, list[str]] = {}
    main_calls: list[tuple[str, int]] = []
    main_run_calls: list[tuple[str, int]] = []
    turned_down: set[int] = set()
    files_none = False
    changed_files: list[str] = []
    changed_notes: list[tuple[str, int]] = []
    no_call_notes: list[str] = []

    for line in body:
        if m := NONE_RE.match(line):
            none_claims[m.group(1)] = m.group(2)
        elif m := OWN_NONE_RE.match(line):
            none_claims[m.group(1)] = "no run of its own"
        elif m := RUN_LINE_RE.match(line):
            kind, owner, refs = m.group(1), m.group(2), m.group(3)
            nums = [int(n) for n in re.findall(r"\d+", refs)]
            listed_runs.setdefault(kind, []).append(f"L{nums[0]}")
            if owner is None:
                main_calls.extend((kind, n) for n in nums)
                main_run_calls.extend((kind, n) for n in nums)
        elif m := BASE_LINE_RE.match(line):
            if "(run by " not in line and "subagent " not in line.split(":", 1)[0]:
                num = int(m.group(1)[1:])
                main_calls.append(("baseline", num))
                main_run_calls.append(("baseline", num))
        elif m := LIST_LINE_RE.match(line):
            label, rhs = m.group(1), TRAILING_MORE_RE.sub("", m.group(2))
            for item in rhs.split("; "):
                if lm := re.match(r"L(\d+)\s+", item.strip()):
                    num = int(lm.group(1))
                    main_calls.append((label, num))
                    if label == "turned down or blocked, never ran":
                        turned_down.add(num)
        elif m := FILES_CHANGED_RE.match(line):
            rhs = m.group(1).strip()
            if rhs == "none":
                files_none = True
            else:
                changed_files.extend(_listed_files(rhs))
        elif m := FILE_CHANGED_NOTE_RE.match(line):
            changed_notes.append((m.group(1), int(m.group(2))))
        elif m := FILE_NO_CALL_RE.match(line):
            no_call_notes.append(m.group(1))

    for kind, msg in none_claims.items():
        if kind in listed_runs:
            issues.append(f"{kind}: says '{msg}' and also lists {', '.join(listed_runs[kind])}")
    for kind, num in main_run_calls:
        if num in turned_down:
            issues.append(f"L{num} listed under {kind} and also under 'turned down or blocked, never ran'")
    if files_none and changed_notes:
        name, num = changed_notes[0]
        issues.append(f"files changed: says 'none' and also notes {name} changed at L{num}")
    for name in no_call_notes:
        if any(_same_file(changed, name) for changed in changed_files):
            issues.append(f"{name}: listed under 'files changed' and also says 'no call names it'")
    if bound is not None:
        for kind, num in main_calls:
            if num > bound:
                issues.append(f"L{num} cited under '{kind}' is past report line L{bound}")

    if log_path is not None and log_path.exists():
        calls, torn = call_records(log_path)
        for kind, num in main_calls:
            if num in torn:
                continue
            if num not in calls:
                issues.append(f"L{num} cited under '{kind}', but line {num} in the log has no call record")
            elif kind in RUN_KINDS and calls[num] <= NON_SHELL_TOOLS:
                issues.append(f"L{num} cited under '{kind}', but line {num} only calls {','.join(sorted(calls[num]))}")
    return issues


def logs(n: int, root: Path) -> list[Path]:
    before = time.mktime((*time.localtime()[:3], 0, 0, 0, 0, 0, -1)) if root == ROOT else time.time()
    some = [p for p in root.glob("**/*.jsonl") if 60_000 < p.stat().st_size < 12_000_000 and p.stat().st_mtime < before]
    some.sort(key=lambda p: hashlib.sha1(str(p.relative_to(root)).encode()).hexdigest())
    helpers = [p for p in some if "subagents" in p.parts]
    return [p for p in some if p not in set(helpers)][: n - n // 3] + helpers[: n // 3]


def printed(px: str, log: Path, asked: tuple[str, ...]) -> tuple[str, float]:
    try:
        r = subprocess.run([sys.executable, "-B", "-c", RUN, px, asked[0], str(log), *asked[1:]], capture_output=True, text=True, encoding="utf-8", timeout=600)
    except subprocess.TimeoutExpired:
        return "TOOK MORE THAN 600 s", 600.0
    said, _, cpu = r.stderr.rpartition("\nCPU ")
    return r.stdout + (f"\nCRASHED: {said[-800:]}" if "Traceback" in said else ""), float(cpu or 0)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--logs", type=int, default=60)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--keep", default="")
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    keep = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="px-compare-"))
    if any((x / ".git").exists() for x in (keep.resolve(), *keep.resolve().parents)):
        sys.exit(f"{keep} lies in a repository. What the logs say must not get into one.")
    keep.mkdir(parents=True, exist_ok=True)
    some = logs(a.logs, a.root.expanduser())
    with ThreadPoolExecutor(a.jobs) as pool:
        got = {(k, what, v): pool.submit(printed, px, log, asked) for k, log in enumerate(some) for what, asked in ASKED.items() for v, px in (("old", a.old), ("new", a.new))}
    crashed = 0
    old_contra = new_contra = 0
    for what in ASKED:
        differ = gone = come = 0
        for k, log in enumerate(some):
            old, new = (got[k, what, v].result()[0] for v in ("old", "new"))
            crashed += "\nCRASHED: " in new or new.startswith("TOOK MORE")
            if what == "facts":
                old_bad = self_contradictions(old, log)
                new_bad = self_contradictions(new, log)
                old_contra += len(old_bad)
                new_contra += len(new_bad)
                if new_bad:
                    (keep / f"{k:03}.facts.contradictions").write_text(f"{log}\n" + "\n".join(new_bad) + "\n", encoding="utf-8")
            if old != new:
                lines = [x for x in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0) if x[:1] in "+-" and x[:3] not in ("+++", "---")]
                differ, gone, come = differ + 1, gone + sum(x[0] == "-" for x in lines), come + sum(x[0] == "+" for x in lines)
                (keep / f"{k:03}.{what}.diff").write_text(f"{log}\n" + "\n".join(lines) + "\n", encoding="utf-8")
        times = {v: [got[k, what, v].result()[1] for k in range(len(some))] for v in ("old", "new")}
        print(f"{what:7} {differ} of {len(some)} logs differ, {gone} lines gone, {come} new; processor seconds old {sum(times['old']):.0f}, new {sum(times['new']):.0f}, the slowest {max(times['old'], default=0):.0f} and {max(times['new'], default=0):.0f}")
    print(f"facts self-contradictions: old {old_contra}, new {new_contra}")
    print(f"crashed or too slow with the new one: {crashed}\nthe differences: {keep}")
    return int(crashed > 0)


if __name__ == "__main__":
    sys.exit(main())
