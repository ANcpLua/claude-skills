#!/usr/bin/env python3
"""Pairs of recorded runs in one line, and what px.py says about each of the two beside what really happened.

  python3 -B scripts/px-check/pairs.py                      the px.py of this checkout
  python3 -B scripts/px-check/pairs.py --px OTHER/px.py     another one
  options: --show 20 (that many wrong claims, whole)  --only 'cargo test' (the lines with this command)  --most 60 (exit 1 when more claims are wrong)

recordings.json holds what pytest, unittest, cargo, dotnet, bun, make, ruff, mypy, git, gh and others printed in small made-up projects on
2026-12-23 and 24, with their exit status. Two of them joined by `&&`, `;` or `||` print what bash would have let them print, so it is known
which one ran and how it ended. One exit status stands for the whole line: that is what makes these lines hard, and most agents write them.

A claim is right, open (px.py says that it can't be known), or wrong. Of the wrong ones `looks passed` is the one that does harm.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PX = HERE.parents[1] / "plugins/ancplua/skills/px-check/px.py"
RECORDED = json.loads((HERE / "recordings.json").read_text(encoding="utf-8"))
# a command, how it ended, one recording of that; of commands that speak alike only one is paired
RUNS = [(n, state, k) for n, c in enumerate(RECORDED) if not c["alike"] for state, some in c["states"].items() for k in range(len(some))]
WELL = {"passed", "ended"}


def fits(kind: str, state: str, started: bool) -> set[str]:
    """What px.py may say about a run whose truth is this, besides `unclear`."""
    if not started:
        return {"not started"}
    if state in ("ok", "same"):  # same: a push or a merge with nothing to do
        return WELL | ({"nothing"} if state == "same" else set())
    if state in ("later", "pending"):
        return set()
    if state == "none":  # no checks yet
        return {"nothing"}
    if state == "zero":  # cargo test found no test with that name, and calls it ok
        return {"nothing", "failed", "ended"} if kind == "test" else WELL
    if state == "nothing":  # no test ran, and the runner says so
        return {"nothing", "failed"} if kind == "test" else WELL | {"failed"}
    return {"failed", "nothing"} if state == "broken" else {"failed"}  # broken: it doesn't compile


def pairs(only: str) -> list[tuple]:
    out = []
    for a in RUNS:
        for b in RUNS:
            one, two = RECORDED[a[0]]["typed"], RECORDED[b[0]]["typed"]
            if a[0] == b[0] or one.startswith(two) or two.startswith(one) or only and only not in (one, two):
                continue  # the two couldn't be told apart in the answer
            out += [(a, op, b) for op in ("&&", ";", "||") if op != "||" or zlib.crc32(repr((a, b)).encode()) % 4 == 0]  # || is rarer
    return out


px = None


def load(path: str) -> None:
    global px
    spec = importlib.util.spec_from_file_location("px_paired", path)
    px = importlib.util.module_from_spec(spec)
    sys.modules["px_paired"], sys.dont_write_bytecode = px, True
    spec.loader.exec_module(px)


def logged(output: str, code: int) -> tuple[str, bool]:
    """The result as Claude Code writes it since version 2."""
    return (f"Exit code {code}\n{output}".rstrip("\n"), True) if code else (output.rstrip("\n"), False)


def judge(pair: tuple) -> list[tuple]:
    """(the line, its command, kind of run, what it was, right | open | looks passed | …, what px.py says) for each run of a pair."""
    a, op, b = pair
    first, second = (RECORDED[n]["states"][state][k] for n, state, k in (a, b))
    went = first["exit"] == 0
    both = op == ";" or op == "&&" and went or op == "||" and not went
    line = f"{RECORDED[a[0]]['typed']}{';' if op == ';' else ' ' + op} {RECORDED[b[0]]['typed']}"
    text, error = logged(first["output"] + (second["output"] if both else ""), (second if both else first)["exit"])
    log = px.Log(Path("s"), evs=[px.Ev(1, "user", "say", "x"), px.Ev(2, "agent", "call", line, "Bash", "t", cwd="/w", data={"command": line}, version="2.1.90"),
                                 px.Ev(3, "data", "result", text, id="t", error=error, cwd="/w", version="2.1.90")])
    said, out = [r for r in log.timeline if isinstance(r, px.Run)], []
    for (n, state, _), started in ((a, True), (b, both)):
        typed, kinds = RECORDED[n]["typed"], RECORDED[n]["kinds"]
        for kind in kinds:
            truth = "ok" if kind == "build" and "test" in kinds and state in ("red", "zero", "nothing") else state  # its tests failed, so it was built
            r = next((r for r in said if r.kind == kind and typed in r.text), None)
            fine = r is not None and r.state in fits(kind, truth, started)
            if r is not None and " || " in r.text and " || " not in typed and r.state in WELL and not (started and state == "ok"):
                verdict = "hides a red one"  # `a || b` told as one run that passed
            else:
                verdict = "right" if fine else "missing" if r is None else "open" if r.state == "unclear" else "looks passed" if r.state in WELL else \
                    "looks failed" if r.state in ("failed", "nothing") else "said not to have started"
            out.append((line, typed, kind, truth if started else "never ran", verdict, f"{r.state}: {r.tell[:100]}" if r else ""))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--px", default=str(PX))
    p.add_argument("--only", default="")
    p.add_argument("--show", type=int, default=0)
    p.add_argument("--most", type=int)
    p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = p.parse_args()
    todo = pairs(a.only)
    with ProcessPoolExecutor(a.jobs, initializer=load, initargs=(str(Path(a.px).resolve()),)) as pool:
        got = [x for some in pool.map(judge, todo, chunksize=100) for x in some]
    count = Counter(x[4] for x in got)
    wrong = [x for x in got if x[4] not in ("right", "open", "missing")]
    print(f"{len(todo)} lines, {len(got)} claims: " + ", ".join(f"{count[k]} {k}" for k in sorted(count, key=lambda k: -count[k])))
    print(f"wrong: {len(wrong)}, of these towards passed: {sum(x[4] in ('looks passed', 'hides a red one') for x in wrong)}")
    for line, typed, kind, truth, verdict, told in sorted(wrong, key=lambda x: (x[4] not in ("looks passed", "hides a red one"), x[1]))[: a.show]:
        print(f"\n{line}\n   {typed} ({kind}) was {truth}, but {verdict}: {told}")
    return int(a.most is not None and len(wrong) > a.most)


if __name__ == "__main__":
    sys.exit(main())
