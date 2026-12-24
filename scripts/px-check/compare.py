#!/usr/bin/env python3
"""Two versions of px.py on the logs of this machine: which lines of the sheets differ. This is the check that finds what nobody thought of.

  python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py [--logs 60] [--jobs 3] [--keep FOLDER]
  … --root ~/px-public     on the public sessions that public.py gets, where this machine has none of its own

Prints numbers, crashes and times. The differences themselves go to FOLDER, one file for each log and command, because the logs are private
sessions and this repository is public: read them on the machine, and turn what is wrong into a made-up case before it goes anywhere.
The same logs are taken each time, in an order that new logs don't change; logs of today are left out, because they still grow.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import os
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
    for what in ASKED:
        differ = gone = come = 0
        for k, log in enumerate(some):
            old, new = (got[k, what, v].result()[0] for v in ("old", "new"))
            crashed += "\nCRASHED: " in new or new.startswith("TOOK MORE")
            if old != new:
                lines = [x for x in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0) if x[:1] in "+-" and x[:3] not in ("+++", "---")]
                differ, gone, come = differ + 1, gone + sum(x[0] == "-" for x in lines), come + sum(x[0] == "+" for x in lines)
                (keep / f"{k:03}.{what}.diff").write_text(f"{log}\n" + "\n".join(lines) + "\n", encoding="utf-8")
        times = {v: [got[k, what, v].result()[1] for k in range(len(some))] for v in ("old", "new")}
        print(f"{what:7} {differ} of {len(some)} logs differ, {gone} lines gone, {come} new; processor seconds old {sum(times['old']):.0f}, new {sum(times['new']):.0f}, the slowest {max(times['old'], default=0):.0f} and {max(times['new'], default=0):.0f}")
    print(f"crashed or too slow with the new one: {crashed}\nthe differences: {keep}")
    return int(crashed > 0)


if __name__ == "__main__":
    sys.exit(main())
