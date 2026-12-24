#!/usr/bin/env python3
"""Pairs of recorded runs in one line, and what px.py says about each of the two beside what really happened.

  python3 -B scripts/px-check/pairs.py                      the px.py of this checkout
  python3 -B scripts/px-check/pairs.py --px OTHER/px.py     another one
  python3 -B scripts/px-check/pairs.py --three 40000        lines of three in place of the pairs, about that many and always the same ones
  python3 -B scripts/px-check/pairs.py --later 'tail -1'    each line writes into a file, and only the next call shows it: with cat, tail -N or head -N
  python3 -B scripts/px-check/pairs.py --against OLD/px.py  beside another one, claim by claim, also with --three and --later. A total hides what a
                                                            change makes wrong behind what it mends. Exit 1 when a claim became wrong
  options: --show 20 (that many wrong claims, whole)  --only 'cargo test' (the lines with this command)  --most 60 (exit 1 when more claims are wrong)

recordings.json holds what pytest, unittest, cargo, dotnet, bun, make, ruff, mypy, git, gh and others printed in small made-up projects on
2026-12-23 and 24, with their exit status. Two of them joined by `&&`, `;` or `||` print what bash would have let them print, so it is known
which one ran and how it ended. One exit status stands for the whole line: that is what makes these lines hard, and most agents write them.
With three there is more to go wrong: in `x && a || b` a may never have begun, and no pair shows that.

A claim is right, open (px.py says that it can't be known), or wrong. Of the wrong ones `looks passed` is the one that does harm.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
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
JOINED = {  # how they stand in a line, and which of them run behind the first one, by how those before ended
    "{} && {}": lambda x: [x], "{}; {}": lambda x: [True], "{} || {}": lambda x: [not x],
    "{} && {} || {}": lambda x, a: [x, not (x and a)], "{} || {} && {}": lambda x, a: [not x, x or a], "{} && {} && {}": lambda x, a: [x, x and a], "{} || {} || {}": lambda x, a: [not x, not (x or a)],
    "{}; {} || {}": lambda x, a: [True, not a], "{} && {{ {} || {}; }}": lambda x, a: [x, x and not a], "if {}; then {}; else {}; fi": lambda x, a: [x, not x]}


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


def apart(only: str, *runs: tuple) -> bool:
    """Can they be told apart in the answer? only: and is this command one of them?"""
    typed = [RECORDED[n]["typed"] for n, *_ in runs]
    return not any(a is not b and a.startswith(b) for a in typed for b in typed) and len({n for n, *_ in runs}) == len(runs) and (not only or only in typed)


def pairs(only: str) -> list[tuple]:
    return [(line, a, b) for a in RUNS for b in RUNS if apart(only, a, b) for line in ("{} && {}", "{}; {}", "{} || {}") if line != "{} || {}" or zlib.crc32(repr((a, b)).encode()) % 4 == 0]  # || is rarer


def threes(only: str, n: int) -> list[tuple]:
    draw = random.Random(3)
    some = [(draw.choice(list(JOINED)[3:]), *(draw.choice(RUNS) for _ in range(3))) for _ in range(n)]
    return [x for x in some if apart(only, *x[1:])]


px, older, later = None, None, ""


def module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    made = importlib.util.module_from_spec(spec)
    sys.modules[name], sys.dont_write_bytecode = made, True
    spec.loader.exec_module(made)
    return made


def load(path: str, how: str, old: str) -> None:
    global px, older, later
    px, older, later = module("px_paired", path), module("px_older", old) if old else None, how


def logged(output: str, code: int) -> tuple[str, bool]:
    """The result as Claude Code writes it since version 2."""
    return (f"Exit code {code}\n{output}".rstrip("\n"), True) if code else (output.rstrip("\n"), False)


def judge(joined: tuple) -> list[tuple]:
    """(the line, its command, kind of run, what it was, right | open | looks passed | …, what px.py says) for each run of a line."""
    how, *runs = joined
    each = [RECORDED[n]["states"][state][k] for n, state, k in runs]
    began = [True, *JOINED[how](*(x["exit"] == 0 for x in each[:-1]))]
    ran = [x for x, yes in zip(each, began) if yes]
    line = how.format(*(RECORDED[n]["typed"] for n, *_ in runs))
    whole, code = "".join(x["output"] for x in ran), ran[-1]["exit"]
    calls = [(line, *logged(whole, code))]
    if later:
        seen, (by, n) = whole.splitlines(), (*later.split(" -"), "")[:2]
        calls = [(f"({line}) > /tmp/a.log 2>&1", *logged("", code)), (f"{later} /tmp/a.log", "\n".join(seen[-int(n):] if by == "tail" else seen[:int(n)] if by == "head" else seen), False)]
    log = px.Log(Path("s"), evs=[px.Ev(1, "user", "say", "x"), *(e for k, (typed, text, error) in enumerate(calls) for e in (
        px.Ev(2 * k + 2, "agent", "call", typed, "Bash", f"t{k}", cwd="/w", data={"command": typed}, version="2.1.90"), px.Ev(2 * k + 3, "data", "result", text, id=f"t{k}", error=error, cwd="/w", version="2.1.90")))])
    said, out = [r for r in log.timeline if isinstance(r, px.Run)], []
    for (n, state, _), started in zip(runs, began):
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


def beside(joined: tuple) -> list[tuple]:
    """The same with the verdict of the older px.py behind each claim, and what that one said."""
    global px
    now, new = judge(joined), px
    px = older
    before, px = judge(joined), new
    return [(*x, y[4], y[5]) for x, y in zip(now, before)]


def harm(verdict: str) -> int:
    return 2 if verdict in ("looks passed", "hides a red one") else int(verdict not in ("right", "open", "missing"))


def turned(got: list[tuple], most: int) -> int:
    """What the older px.py said otherwise. Worse is a claim that is wrong now and wasn't, or that looks passed now and didn't."""
    count = Counter((x[6], x[4]) for x in got if x[4] != x[6])
    print("turned: " + (", ".join(f"{n} from {a} to {b}" for (a, b), n in count.most_common()) or "nothing"))
    worse = sorted((x for x in got if harm(x[4]) > harm(x[6])), key=lambda x: -harm(x[4]))
    print(f"became wrong: {len(worse)}, of these towards passed: {sum(harm(x[4]) == 2 for x in worse)}")
    for line, typed, kind, truth, verdict, told, was, said in worse[: most or 10]:
        print(f"\n{line}\n   {typed} ({kind}) was {truth}, but {verdict}: {told}\n   before {was}: {said}")
    return int(bool(worse))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--px", default=str(PX))
    p.add_argument("--only", default="")
    p.add_argument("--show", type=int, default=0)
    p.add_argument("--three", type=int, default=0)
    p.add_argument("--later", default="")
    p.add_argument("--against", default="")
    p.add_argument("--most", type=int)
    p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = p.parse_args()
    todo = threes(a.only, a.three) if a.three else pairs(a.only)
    with ProcessPoolExecutor(a.jobs, initializer=load, initargs=(str(Path(a.px).resolve()), a.later, a.against and str(Path(a.against).resolve()))) as pool:
        got = [x for some in pool.map(beside if a.against else judge, todo, chunksize=100) for x in some]
    count = Counter(x[4] for x in got)
    wrong = [x for x in got if x[4] not in ("right", "open", "missing")]
    print(f"{len(todo)} lines, {len(got)} claims: " + ", ".join(f"{count[k]} {k}" for k in sorted(count, key=lambda k: -count[k])))
    print(f"wrong: {len(wrong)}, of these towards passed: {sum(harm(x[4]) == 2 for x in wrong)}")
    if a.against:
        return turned(got, a.show)
    for line, typed, kind, truth, verdict, told in sorted(wrong, key=lambda x: (harm(x[4]) != 2, x[1]))[: a.show]:
        print(f"\n{line}\n   {typed} ({kind}) was {truth}, but {verdict}: {told}")
    return int(a.most is not None and len(wrong) > a.most)


if __name__ == "__main__":
    sys.exit(main())
