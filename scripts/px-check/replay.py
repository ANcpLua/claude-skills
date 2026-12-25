#!/usr/bin/env python3
"""Made-up sessions, and what px.py prints about them: the way from "this line of the sheet is wrong" to a case for tests/test_px.py.

  python3 -B scripts/px-check/replay.py CASES.py [--full] [--old FOLDER]     --old: a folder with an older px.py, its answer beside the new one

CASES.py sets CASES = [(name, steps), (name, steps, ["recall", "--runs"]), ...]. The steps are those of tests/test_px.py:
  ("u", text) the user, ("a", text) the agent, ("$", command, output[, True when it ended with an error]), ("edit", file), ("read", file, text),
  ("todo", {item: status}), ("raw", record). A third part of the case is the command, ["facts"] without it. In place of the tuple a dict
  {"name", "steps", "run", "draft": text for --draft, "subagent": its steps, "clock": seconds} says more.
Print what a tool really prints: run it, don't recall it. Take no line from a real session, this repository is public.

For a failing case with both a long command and a long output, swap halves first (real command + short output, short command + real
output; if neither fails alone, check their interaction). On the Mac, shrink culprit output lines with the `probes` skill's
`tools/culprit.py` (`python3 -B ~/.claude/skills/probes/tools/culprit.py OUTPUT.txt KEEP CHECK`, wrapping `px.py` or `replay.py` as `CHECK`)
before tracing `worked_out` with `scripts/px-check/ways.py`.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import traceback
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "plugins/ancplua/skills/px-check"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name], sys.dont_write_bytecode = module, True
    spec.loader.exec_module(module)
    return module


def sheet(px, steps, run=("facts",), draft=None, subagent=None, clock=0, full=False) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        log, out, (cmd, *more) = Path(tmp) / "s.jsonl", io.StringIO(), run
        T.write(log, list(steps), clock=clock)
        if subagent:
            T.write(Path(tmp) / "s" / "subagents" / "agent-1.jsonl", list(subagent), side=True, clock=clock and clock + 1)
        if draft is not None:
            (Path(tmp) / "draft.txt").write_text(draft, encoding="utf-8")
            more += ["--draft", str(Path(tmp) / "draft.txt")]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                px.main([cmd, *more, "--log", str(log)] if cmd == "find" else [cmd, str(log), *more])
            except SystemExit as e:
                print("ended with", e)
            except Exception:  # noqa: BLE001 - a crash is an answer, too
                traceback.print_exc()
        lines = [x.rstrip().replace(tmp, "") for x in out.getvalue().splitlines() if x.strip()]
    return lines if full else [x for x in lines if not T.NOTHING.fullmatch(x.strip()) and not x.strip().startswith(("/s.jsonl", "WHAT ", "REPORT "))]


def main(argv: list[str]) -> None:
    files = [a for k, a in enumerate(argv) if a[:2] != "--" and argv[k - 1 : k] != ["--old"]]
    if len(files) != 1:
        sys.exit(__doc__)
    old = load("px_old", Path(argv[argv.index("--old") + 1]) / "px.py") if "--old" in argv else None
    scope: dict = {"call": T.call}
    exec(compile(Path(files[0]).read_text(encoding="utf-8"), files[0], "exec"), scope)
    for case in scope["CASES"]:
        name, steps, *run = (case["name"], case["steps"], *([case["run"]] if "run" in case else [])) if isinstance(case, dict) else case
        more = {k: case[k] for k in ("draft", "subagent", "clock") if k in case} if isinstance(case, dict) else {}
        print(f"### {name}   {' '.join(run[0]) if run else 'facts'}")
        for step in steps:
            print("   ", repr(step)[:700])
        for who, px in (("before", old), ("now", T.px)) if old else (("", T.px),):
            print(f"  -> {who}")
            print(*(f"   | {x}" for x in sheet(px, steps, *run, full="--full" in argv, **more)), sep="\n")
        print()


T = load("test_px", SKILL / "tests/test_px.py")  # it brings the writer of the logs and px itself

if __name__ == "__main__":
    main(sys.argv[1:])
