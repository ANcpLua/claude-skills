#!/usr/bin/env python3
"""Random command lines in a real bash, with stand-ins whose end is decided beforehand. No model, no network.

The lines mix `&&`, `||`, `;`, pipes, groups, if, loops, `$(…)`, `set -e` and `pipefail` around pytest, ruff, git, tsc and others. These are small
scripts that print what the real tool prints when it goes well or badly, and that note down that they ran. px.py sees only the line, its output
and its exit status, as in a session. Whatever it says about a command has to be true: passed, failed, never started. "Not visible" is allowed.

  python3 -B scripts/px-check/real_bash.py                      2,000 lines, about a minute
  python3 -B scripts/px-check/real_bash.py --seed 7 --lines 9000
  python3 -B scripts/px-check/real_bash.py --px OLD.py          another version of px.py

Nothing but these stand-ins and echo, cat, ls, cd is ever started, and all of it in a folder of its own. The exit status is 1 when a claim is
wrong; on 2026-12-24 none was, in more than 100,000 lines. A wrong one is nearly always the way of a line that `ways` ruled out too early.
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PX = Path(__file__).resolve().parents[2] / "plugins/ancplua/skills/px-check/px.py"
STAND_IN = r'''#!/bin/bash
name=$(basename "$0")
printf '%s\n' "$name:${@: -1}" >> "$TRACE"
good=1; case " $BAD " in *" ${@: -1} "*) good=0;; esac
case "$name" in
 pytest) if [ $good = 1 ]; then echo "3 passed in 0.01s"; else echo "1 failed, 2 passed in 0.02s"; fi;;
 ruff) if [ $good = 1 ]; then echo "All checks passed!"; else echo "Found 2 errors."; fi;;
 git) if [ "$1" = commit ]; then if [ $good = 1 ]; then echo "[main 1a2b3c4] msg"; else echo "hook id: x" >&2; fi
      elif [ $good = 1 ]; then echo "   1a2b3c4..5d6e7f8  main -> main" >&2; else echo " ! [rejected] main -> main (fetch first)" >&2; fi;;
 tsc) [ $good = 1 ] || echo "src/a.ts(3,5): error TS2322: Type 'string' is not assignable to type 'number'.";;
esac
[ $good = 1 ]
'''
CLAIMS = {"passed": "good", "ended": "good", "failed": "bad", "not started": "not started"}


def a_line(pick: random.Random) -> str:
    """One line; each command that can fail carries a word of its own (k1, k2, …) by which it is found again."""
    count = 0

    def command(loop: str = "") -> str:
        nonlocal count
        count += 1
        word = f"k{count}{loop}"
        return {"pytest": f"pytest {word}", "ruff": f"ruff check {word}", "git": f"git {pick.choice(['commit', 'push'])} {word}", "tsc": f"tsc {word}", "quiet": f"quiet {word}", "echo": f"echo said{count}",
                "cd": pick.choice(["cd .", "cd .", "cd nowhere"]), "cat": pick.choice(["cat here.txt", "cat missing.txt"]), "ls": pick.choice(["ls", "ls missing"])}.get(name := pick.choice("pytest pytest ruff git git tsc quiet echo true false cd cat ls".split()), name)

    def piece(depth: int = 0, loop: str = "") -> str:
        c, r = command(loop), pick.random()
        inner = lambda word=loop: piece(depth + 1, word)
        if depth < 3:
            if r < .05: c = f"({c}{pick.choice([' && ', ' || ', '; '])}{inner()})"
            elif r < .09: c = f"{{ {c}{pick.choice([' && ', ' || ', '; '])}{inner()}; }}"
            elif r < .13: c = f"if {c}; then {inner()}; else {inner()}; fi"
            elif r < .16: c = f"if {c}; then {inner()}; fi"
            elif r < .20 and not loop:
                c = f"for i in 1 2; do {inner('_$i')}" + pick.choice(["", *(f"{op}{inner('_$i')}" for op in (" && ", " || ", "; "))]) + "; done"
            elif r < .23: c = f"! {c}"
            elif r < .26: c = f"x=$({c})"
            elif r < .28: c = f'echo "$({c})"'
            elif r < .29: c += pick.choice([" && exit 1", " || exit 1", "; exit 0"])
            elif r < .30 and '"' not in c and "$" not in c: c = f'bash -c "{c}; {command()}"'
        q = pick.random()
        if q < .09: c += pick.choice([" | tail -1", " | cat", " 2>&1 | tail -1"])
        elif q < .13: c += pick.choice([" > /dev/null", " > /dev/null 2>&1", " 2>/dev/null", " &> /dev/null"])
        return c

    line = piece()
    for _ in range(pick.randrange(4)):
        line += pick.choice([" && ", " && ", " || ", "; ", "; ", "\n"]) + piece()
    if pick.random() < .15:
        line += pick.choice(['; echo "exit $?"', "; echo EXIT:$?", ' ; echo "status: ${PIPESTATUS[0]}"', "; echo $?"])
    for chance, head in ((.1, "set -e; "), (.05, "set -o pipefail; "), (.03, "set -euo pipefail\n")):
        line = head + line if pick.random() < chance else line
    return line


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--px", default=str(PX))
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--lines", type=int, default=2000)
    a.add_argument("--show", type=int, default=6, help="how many wrong claims, the shortest lines first")
    a = a.parse_args()
    spec = importlib.util.spec_from_file_location("px", a.px)
    px = importlib.util.module_from_spec(spec)
    sys.modules["px"] = px
    spec.loader.exec_module(px)
    pick, said, wrong, ran = random.Random(a.seed), collections.Counter(), [], 0
    with tempfile.TemporaryDirectory() as tmp:
        work, tools, trace = Path(tmp) / "w", Path(tmp) / "bin", Path(tmp) / "trace"
        work.mkdir(), tools.mkdir()
        (work / "here.txt").write_text("some text\n")
        for name in ("pytest", "ruff", "git", "tsc", "quiet"):
            (tools / name).write_text(STAND_IN)
            (tools / name).chmod(0o755)
        for _ in range(a.lines):
            line = a_line(pick)
            words = [w for found in re.findall(r"\bk\d+(?:_\$i)?", line) for w in ([found] if "_" not in found else [found[:-2] + "1", found[:-2] + "2"])]
            bad = [w for w in words if pick.random() < .35]
            if subprocess.run(["bash", "-n", "-c", line], capture_output=True).returncode:
                continue
            trace.write_text("")
            done = subprocess.run(["bash", "-c", line], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=work, env={"PATH": f"{tools}:/usr/bin:/bin", "TRACE": str(trace), "BAD": " ".join(bad)}, timeout=20)
            began, ran = trace.read_text().splitlines(), ran + 1
            evs = [px.Ev(1, "user", "say", "x"), px.Ev(2, "agent", "call", line, "Bash", "t", cwd="/w", data={"command": line}),
                   px.Ev(3, "data", "result", (f"Exit code {done.returncode}\n" if done.returncode else "") + done.stdout, id="t", error=bool(done.returncode), version="2.1")]
            for r in px.Log(Path("s"), evs=evs).timeline:
                truths = []  # `git push k2 || git push k3` is one entry when the log doesn't say which of them it was
                for m in re.finditer(r"\bk\d+(?:_(?:\$i|\{[^}]*\}|\d))?", r.text) if isinstance(r, px.Run) else ():
                    word, rounds_ = re.sub(r"\$i|\{.*?\}", "", m.group()), bool(re.search(r"[${]", m.group()))
                    rounds = [t.split(":")[1].split()[0] for t in began if re.search(rf":{word}\b", t) or rounds_ and re.search(rf":{word}\d", t)]
                    truths.append("not started" if not rounds else "bad" if any(x in bad for x in rounds) else "good")
                if not truths:
                    continue
                said[r.state] += 1
                if CLAIMS.get(r.state, truths[0]) not in (truths if " || " in r.text else truths[:1]):
                    wrong.append((line, bad, done.stdout, done.returncode, r.text, r.state, truths[0]))
    print(f"{ran} lines, px.py says {dict(said)}, wrong: {len(wrong)}")
    for line, bad, out, code, text, state, truth in sorted(wrong, key=lambda x: len(x[0]))[: a.show]:
        print(f"- {line!r}\n    went badly: {bad}, exit {code}, printed {out!r}\n    px.py about `{text}`: {state}, in truth {truth}")
    return int(bool(wrong))


if __name__ == "__main__":
    sys.exit(main())
