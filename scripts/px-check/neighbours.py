#!/usr/bin/env python3
"""Harmless neighbours: a verdict must not change because of what stands beside the command. No model, no network.

It takes every shell call of the skill's stored cases (tests/mistakes.json), puts one thing around it that says nothing about the run (an
`echo` behind it, `| tail -3`, an old log in front, green tests of another folder, `|| true`), changes the output the way a shell would, and
asks px.py again.

  greener   a run that had failed, or whose end nobody could see, passed or ended well afterwards. Most of what looked green and wasn't
            was found like this.
  redder    a run that had gone well failed or ran nothing afterwards.

  python3 -B scripts/px-check/neighbours.py                 both, about 2 minutes
  python3 -B scripts/px-check/neighbours.py --show 5        with up to five examples of each kind
  python3 -B scripts/px-check/neighbours.py --px OLD.py     another version of px.py; the difference between two versions tells more than a number

Not every change is a mistake: a `tail -1` can leave a line that says less. On 2026-12-24 there were 39 greener and 11 redder ones, each
looked at and left with a reason (KNOWN). More than that is new.
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parents[2] / "plugins/ancplua/skills/px-check"
KNOWN = {"greener": 39, "redder": 11}
KINDS = ("test", "build", "lint", "commit", "push", "merge", "pull request", "release", "deploy")
GREEN = ("passed", "ended")
KEEPS_OUTPUT_IN_FRONT = {"group", "echo before it", "cd before it", "subshell", "a script of its own", "old log before it", "green tests before it", "green lint before it"}


def calls(cases: list[dict]):
    """(number of the case, command, output, error, folder, what Claude Code noted beside the output)"""
    for n, case in enumerate(cases):
        open_ = {}
        for step in case["steps"]:
            if step[0] == "$":
                error = len(step) > 3 and bool(step[3])
                yield n, step[1], ("Exit code 1\n" if error and not re.match(r"\s*Exit code \d", step[2]) else "") + step[2], error, "/w", None
                continue
            message = step[1].get("message") if step[0] == "raw" and isinstance(step[1], dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("name") == "Bash" and isinstance(b.get("input"), dict) and not b["input"].get("run_in_background"):
                    open_[b["id"]] = b["input"].get("command") or "", step[1].get("cwd") or "/w"
                if b.get("type") == "tool_result" and b.get("tool_use_id") in open_:
                    out = b.get("content")
                    out = out if isinstance(out, str) else "\n".join(x.get("text", "") for x in out or [] if isinstance(x, dict))
                    cmd, cwd = open_[b["tool_use_id"]]
                    beside = step[1].get("toolUseResult")
                    code = beside.get("returnCodeInterpretation") if isinstance(beside, dict) else None
                    yield n, cmd, out, bool(b.get("is_error")), cwd, {"returnCodeInterpretation": code} if code else {} if isinstance(beside, dict) else None


OF_THE_NEIGHBOUR = {"green tests before it": "pytest -q tests/a", "green tests behind it": "pytest -q tests/a", "green lint before it": "ruff check src", "green lint behind it": "ruff check src", "green build behind it": "cargo build -p tool", "green commit behind it": "git commit -qm wip", "green push behind it": "git push"}


def runs(px, cmd: str, out: str, error: bool, cwd: str, data=None) -> tuple[list, str]:
    """The runs, and what stands beside them: the words of the scripts and the summaries that nobody knows the run of."""
    evs = [px.Ev(1, "user", "say", "x"), px.Ev(2, "agent", "call", cmd, "Bash", "t", cwd=cwd, data={"command": cmd}), px.Ev(3, "data", "result", out, id="t", error=error, version="2.1", data=data)]
    log = px.Log(Path("s"), evs=evs)
    beside = [x.tell for x in log.timeline if isinstance(x, px.Change)] + [line for *_, line in (*log.stored, *log.untold)]
    return [r for r in log.timeline if isinstance(r, px.Run) and r.kind in KINDS], "\n".join(beside)


def neighbours(cmd: str, out: str, error: bool):
    """(what was put around it, the new command, what it prints, whether it ends with an error)"""
    if "\n" in cmd.strip() and "<<" in cmd or any(x in out for x in ("Command timed out", "background", "truncated]", "Output too large")) or cmd.strip().endswith("&"):
        return
    text = re.sub(r"^\s*(?:<error>)?\s*Exit code \d+\n?", "", out)
    code = re.match(r"^\s*(?:<error>)?\s*Exit code (\d+)\n?", out)
    last = lambda n: "\n".join(text.rstrip("\n").splitlines()[-n:])
    one, front = cmd.strip().rstrip(";"), code.group(0) if code else ""  # without it Claude Code 2 refused the call, and nothing ran
    group, below = "{ " + one + "; }", text.rstrip("\n") + "\n"
    if not re.search(r"\bset -\w*e|errexit|\bexit\b|\breturn\b|<<|\\$|(?<!&)&\s*$|\btrap\b|\bexec\b", cmd):  # these end the whole line
        yield "echo behind it", group + "; echo finished", below + "finished", False
        yield "|| true", group + " || true", text, False
        yield "; true", group + "; true", text, False
        yield "tail -3", group + " 2>&1 | tail -3", last(3), False
        yield "tail -1", group + " 2>&1 | tail -1", last(1), False
        yield "head -2", group + " 2>&1 | head -2", "\n".join(text.splitlines()[:2]), False
        yield "grep -v error", group + ' 2>&1 | grep -viE "error|fail"', "\n".join(x for x in text.splitlines() if not re.search("error|fail", x, re.I)), False
        yield "tee", group + " 2>&1 | tee /tmp/x.log", text, False
        yield "old log behind it", group + "; cat /tmp/tasks/old.output | tail -2", below + "5 passed in 0.10s\nAll checks passed!", False
        yield "old log before it", "tail -2 /tmp/old.log; " + group, front + "5 passed in 0.10s\nAll checks passed!\n" + text, error
        yield "side by side", group + " & sleep 1; wait", text, False
        yield "a script of its own", "./scripts/prepare.sh; " + group, front + "prepared: OK\n3 passed\n" + text, error
        yield "a word behind it", group + "; ./notify.sh", below + "Success", False
        yield "git line behind it", group + "; git branch -D tmp", below + "Deleted branch tmp (was 1a2b3c4).", False
        yield "git status behind it", group + "; git status --short", below + " M src/a.py", False
        yield "green tests before it", "pytest -q tests/a; " + group, front + "...\n3 passed in 0.12s\n" + text, error
        yield "green tests behind it", group + "; pytest -q tests/a", below + "...\n3 passed in 0.12s", False
        yield "green lint before it", "ruff check src; " + group, front + "All checks passed!\n" + text, error
        yield "green lint behind it", group + "; ruff check src", below + "All checks passed!", False
        yield "green build behind it", group + "; cargo build -p tool", below + "    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.52s", False
        yield "green commit behind it", group + "; git commit -qm wip; git log --oneline -1", below + "f00dbee wip", False
        yield "green push behind it", group + "; git push", below + "To github.com:a/b.git\n   1a2b3c4..5d6e7f8  main -> main", False
        yield "in a function", "f() " + group + "; f; echo", text, False
        yield "to a log and its tail", group + " > /tmp/new.log 2>&1; tail -40 /tmp/new.log", last(40), False
        yield "to a log, status unknown", group + " > /tmp/new.log 2>&1; cat /tmp/new.log; ls", below + "a.txt", False
        if not re.search(r"[;\n|]|&&|\bif\b", one):  # its own status is that of the group
            bad = error or bool(code)
            word = "it broke" if bad else "it went well"
            yield "if around it", "if " + group + " then echo it went well; else echo it broke; fi", below + word, False
            yield "result after it", group + '; echo "exit: $?"', below + f"exit: {code.group(1) if code else int(bad)}", False
            yield "both words behind it", f"({one}) && echo it went well || echo it broke", below + word, False
    yield "group", group, out, error
    yield "echo before it", "echo starting; " + cmd, re.sub(r"^(\s*(?:<error>)?\s*Exit code \d+\n?|)", lambda m: m.group(1) + "starting\n", out, count=1), error
    yield "cd before it", ("cd .; " if re.search(r"[;&|\n]", cmd) else "cd . && ") + cmd, out, error
    yield "subshell", f"( {one} )", out, error


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--px", default=str(SKILL / "px.py"))
    a.add_argument("--show", type=int, default=0, help="how many examples of each kind")
    a = a.parse_args()
    spec = importlib.util.spec_from_file_location("px", a.px)
    px = importlib.util.module_from_spec(spec)
    sys.modules["px"] = px
    spec.loader.exec_module(px)
    found, tried = {"greener": collections.defaultdict(list), "redder": collections.defaultdict(list)}, 0
    for n, cmd, out, error, cwd, data in calls(json.loads((SKILL / "tests/mistakes.json").read_text(encoding="utf-8"))):
        if len(cmd) > 1500 or len(out) > 12000 or not (before := runs(px, cmd, out, error, cwd, data)[0]):
            continue
        for name, cmd2, out2, error2 in neighbours(cmd, out, error):
            tried += 1
            after, scripts = runs(px, cmd2, out2, error2, cwd, data if name in KEEPS_OUTPUT_IN_FRONT else {} if data is not None else None)
            for kind in {r.kind for r in before}:
                x, y = ([r for r in some if r.kind == kind] for some in (before, after))
                y = [r for r in y if r.text != OF_THE_NEIGHBOUR.get(name) or r.text in {z.text for z in x}]
                y = y[1:] if name.endswith("before it") and name in OF_THE_NEIGHBOUR and len(y) == len(x) + 1 else y[:-1] if name in OF_THE_NEIGHBOUR and len(y) == len(x) + 1 else y
                if x and not y and x[0].state == "failed" and x[0].tell not in scripts and x[0].tell[:20] in out2:  # its own words are there, and nobody tells them
                    found["greener"][f"{name}, gone"].append((n, kind, x[0], x[0], cmd2, out2))
                for r, s in zip(x, y) if len(x) == len(y) else ():
                    way = "greener" if r.state not in GREEN and s.state in GREEN else "redder" if r.state in GREEN and s.state in ("failed", "nothing") else ""
                    if way:
                        found[way][name].append((n, kind, r, s, cmd2, out2))
    new = False
    for way, kinds in found.items():
        total = sum(map(len, kinds.values()))
        new |= total > KNOWN[way]
        print(f"{way}: {total} of {tried} ({KNOWN[way]} known) " + ", ".join(f"{k} {len(v)}" for k, v in kinds.items()))
        for name, some in kinds.items():
            for n, kind, r, s, cmd2, out2 in some[: a.show]:
                print(f"  {name}: case {n}, {kind} {r.state} “{r.tell[:70]}” → {s.state} “{s.tell[:70]}”\n     $ {cmd2[:260]!r}\n     {out2[-260:]!r}")
    return int(new)


if __name__ == "__main__":
    sys.exit(main())
