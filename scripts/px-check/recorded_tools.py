#!/usr/bin/env python3
"""What real tools print, held against what px.py says about it. No model, no network.

recorded_tools.json.gz holds 1,128 runs of real test runners, linters, compilers and git (JavaScript, Python, Go, Rust, C, JVM, .NET), recorded
on 2026-12-23 in small made-up projects: the command, both outputs and the exit status. Each one is played back by a real bash inside the
lines that agents type around such a command (`| tail -5`, `> log; tail log`, `&& echo OK`), and px.py reads every line with what it printed.
The truth is the recorded exit status. Wrong is: passed or ended although the command failed, failed although it went well, nothing ran
although it ended well. "Not visible" is never wrong; it is counted, because a reader could have seen more.

  python3 -B scripts/px-check/recorded_tools.py                    all of it: about 34,000 lines, 5 minutes on two cores
  python3 -B scripts/px-check/recorded_tools.py --only vitest      the recordings with this text in the command, the note or the group
  python3 -B scripts/px-check/recorded_tools.py --px OLD.py        another version of px.py, for a comparison
  python3 -B scripts/px-check/recorded_tools.py --record DIR 'npx vitest run' 'vitest: one red test'
                                                                runs the command once for real in DIR and adds the recording

The exit status is 1 when more lines are wrong than KNOWN. Half of those are wrong only as this check counts: `pylint --exit-zero` that found
something, `make` with nothing to do. From most of the others nobody can tell it: a workspace prints one summary for each package, `tail -5`
leaves that of a green one, and the pipe hides the exit status. What a new version gets wrong beyond them is new.
Linux only: the stand-in asks the kernel whether both outputs go to the same place.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PX = HERE.parents[1] / "plugins/ancplua/skills/px-check/px.py"
STORE = HERE / "recorded_tools.json.gz"
KNOWN = 106  # wrong lines on 2026-12-24
LINES = [  # C stands for the command
    "C", "C 2>&1", "C 2>&1 | tail -1", "C 2>&1 | tail -3", "C 2>&1 | tail -15", "C | tail -5", "C 2>&1 | head -20", "C 2>/dev/null", "C > /dev/null 2>&1", "C >/dev/null",
    "C 2>&1 | grep -iE 'pass|fail|error' | tail -5", "C 2>&1 | grep -c x", "C > out.log 2>&1; tail -5 out.log", 'C > out.log 2>&1; echo "exit $?"', 'C > out.log 2>&1; echo "exit $?"; tail -3 out.log',
    "C 2>&1 | tee out.log | tail -4", "C && echo OK", "C && echo OK || echo BROKEN", "C > /dev/null 2>&1 && echo OK || echo BROKEN", "C; ls", "C 2>&1 | tail -3; ls", "ls && C", "C || true", "C 2>&1 || echo 'it failed'",
    "set -o pipefail; C 2>&1 | tail -3", 'C 2>&1 | tail -4; echo "status ${PIPESTATUS[0]}"', "if C > /dev/null 2>&1; then echo fine; else echo not fine; fi", "timeout 60 C", "time C", "cat notes.txt; C 2>&1 | tail -3"]
KINDS = ("test", "build", "lint", "commit", "push", "merge", "install", "release", "deploy", "pull request")


def load(path: str):
    spec = importlib.util.spec_from_file_location("px", path)
    px = importlib.util.module_from_spec(spec)
    sys.modules["px"] = px
    spec.loader.exec_module(px)
    return px


def played(rec: dict, line: str, at: Path) -> tuple[str, int]:
    """What the line prints and returns, with the recording in the place of the command."""
    work, stand_in = at / "w", at / "bin" / "REPLAY"
    for d in (work, stand_in.parent):
        d.mkdir(exist_ok=True)
    for f in work.iterdir():
        f.unlink()
    (work / "notes.txt").write_text("Notes: run the tests before you push.\n")
    for name in ("both", "out", "err"):
        (at / name).write_text(rec[name], encoding="utf-8")
    stand_in.write_text(f'#!/bin/bash\nif [ /proc/self/fd/1 -ef /proc/self/fd/2 ]; then cat "{at}/both"; else cat "{at}/err" >&2; cat "{at}/out"; fi\nexit {rec["exit"]}\n')
    stand_in.chmod(0o755)
    with open(at / "shown", "wb") as f:  # an agent sees both outputs in one place
        done = subprocess.run(["bash", "-c", re.sub(r"\bC\b", "REPLAY", line)], cwd=work, stdin=subprocess.DEVNULL, stdout=f, stderr=f, env={"PATH": f"{stand_in.parent}:/usr/local/bin:/usr/bin:/bin"}, timeout=60)
    return (at / "shown").read_text(encoding="utf-8", errors="replace"), done.returncode


def runs_in(px, cmd: str, line: str, shown: str, code: int) -> list:
    several = re.search(r"&&|;|\|(?!\|)", re.sub(r"'[^']*'|\"[^\"]*\"", "", cmd))
    typed = re.sub(r"\bC\b", lambda m: f"({cmd})" if several and line != "C" else cmd, line)  # one status for all of it
    evs = [px.Ev(1, "user", "say", "x"), px.Ev(2, "agent", "call", typed, "Bash", "t", cwd="/w", data={"command": typed}),
           px.Ev(3, "data", "result", (f"Exit code {code}\n" if code else "") + shown.strip("\n"), id="t", error=bool(code), version="2.1.300")]
    runs = [r for r in px.Log(Path("s"), evs=evs).timeline if isinstance(r, px.Run) and r.kind in KINDS]
    tested = {r.at for r in runs if r.kind == "test"}
    return [r for r in runs if not (r.kind == "build" and r.at in tested)]


def judged(job: tuple[str, dict]) -> tuple[list, int, int]:
    """(the wrong statements about one recording, its lines, how often the result wasn't visible)"""
    px = sys.modules.get("px") or load(job[0])
    rec, wrong, dark, count = job[1], [], 0, 0
    good = rec.get("good", rec["exit"] == 0)
    with tempfile.TemporaryDirectory() as tmp:
        for line in LINES if not rec.get("plain") else LINES[:1]:
            if line in ("timeout 60 C", "time C") and re.search(r"&&|;", rec["cmd"]):
                continue
            count += 1
            shown, code = played(rec, line, Path(tmp))
            runs = runs_in(px, rec.get("as", rec["cmd"]), line, shown, code)
            part_red = not good and any(r.state not in ("passed", "ended") for r in runs)  # one exit status for several checks doesn't say which one failed
            for r in runs:
                dark += r.state == "unclear"
                if r.state in ("passed", "ended") and not good and not part_red or r.state == "failed" and good or r.state == "nothing" and good and not rec.get("empty"):
                    wrong.append((rec["note"], rec["cmd"], rec["exit"], r.kind, r.state, line, r.tell))
    return wrong, count, dark


def record(folder: str, cmd: str, note: str) -> None:
    def run(both: bool) -> tuple[int, str, str]:
        r = subprocess.run(["bash", "-c", cmd], cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT if both else subprocess.PIPE, timeout=600)
        return r.returncode, r.stdout.decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
    (code, both, _), (again, out, err) = run(True), run(False)
    if code != again:
        sys.exit(f"not the same exit status twice ({code}, {again}); bring the folder into the same state before each run")
    clean = lambda t: t.replace(str(Path(folder).resolve()), "/w").replace(str(Path.home()), "/home/me")
    recs = json.loads(gzip.decompress(STORE.read_bytes()))
    recs.append({"tools": "added", "note": note, "cmd": cmd, "exit": code, "both": clean(both), "out": clean(out), "err": clean(err)})
    with open(STORE, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as z:
        z.write(json.dumps(recs, ensure_ascii=False, indent=0).encode())
    print(f"added: exit {code}, {len(both)} characters. Read them once for names and keys before you commit; the repository is public.")


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--px", default=str(PX))
    a.add_argument("--only", default="")
    a.add_argument("--jobs", type=int, default=2)
    a.add_argument("--record", nargs=3, metavar=("DIR", "COMMAND", "NOTE"))
    a = a.parse_args()
    if a.record:
        record(*a.record)
        return 0
    recs = [x for x in json.loads(gzip.decompress(STORE.read_bytes())) if a.only in f"{x['tools']} {x['note']} {x['cmd']}"]
    wrong, lines, dark = [], 0, 0
    with ProcessPoolExecutor(a.jobs, initializer=load, initargs=(a.px,)) as pool:
        for w, n, d in pool.map(judged, [(a.px, r) for r in recs], chunksize=8):
            wrong, lines, dark = wrong + w, lines + n, dark + d
    groups = collections.defaultdict(list)
    for note, cmd, code, kind, state, line, tell in wrong:
        groups[(cmd, note, code, kind, state)].append((line, tell))
    for (cmd, note, code, kind, state), some in groups.items():
        print(f"`{cmd}` ({note}): exit {code}, px.py says {kind} {state} in {len(some)} lines, e.g. `{some[0][0]}` → {some[0][1][:100]}")
    print(f"{len(recs)} recordings, {lines} lines: {len(wrong)} wrong ({KNOWN} known), {dark} times the result isn't visible")
    return int(len(wrong) > KNOWN)


if __name__ == "__main__":
    sys.exit(main())
