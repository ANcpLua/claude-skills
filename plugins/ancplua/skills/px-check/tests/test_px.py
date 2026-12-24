#!/usr/bin/env python3
"""Tests of px.py. Run: python3 -B test_px.py   (python3 -B test_px.py --accept writes the present answers into mistakes.json; read the difference)

mistakes.json   short logs with the sheet that px.py has to print; most of them are mistakes that reviewers found
commands.txt    how a shell command has to be read, written from what the tools do and not from what px.py says
outputs.json    the same for what the tools print
bash.json       random command lines made of harmless stand-ins, with what real bash printed and which of them ran, went well or failed
"""
from __future__ import annotations

import contextlib
import io
import itertools
import json
import os
import random
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import px  # noqa: E402


def write(path: Path, steps: list | tuple, side: bool = False, clock: int = 0) -> px.Log:
    """A log made of steps: ("u", text) the user, ("a", text) the agent, ("$", command, output[, error]) a shell call, ("edit", file),
    ("read", file, text), ("todo", {item: status}), ("raw", record). With a clock every record gets a time, one second apart."""
    out, n = [], 0
    for kind, *rest in steps:
        n += 1
        if kind == "raw":
            out.append(rest[0])
            continue
        if kind in ("u", "a"):
            role = "user" if kind == "u" else "assistant"
            out.append({"type": role, "message": {"content": rest[0] if kind == "u" else [{"type": "text", "text": rest[0]}]}})
            continue
        name, data, result, error = {
            "$": lambda: ("Bash", {"command": rest[0]}, rest[1], len(rest) > 2 and bool(rest[2])),
            "edit": lambda: ("Edit", {"file_path": rest[0], "old_string": "a", "new_string": "b"}, "updated", False),
            "read": lambda: ("Read", {"file_path": rest[0]}, rest[1], False),
            "todo": lambda: ("TodoWrite", {"todos": [{"content": k, "status": v} for k, v in rest[0].items()]}, "ok", False),
        }[kind]()
        out.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": data}]}})
        out.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": result, "is_error": error}]}})
    for k, r in enumerate(out):
        r = out[k] = {"isSidechain": side, **r}
        if clock:
            r["timestamp"] = f"2026-01-01T00:{(clock + k) // 60:02}:{(clock + k) % 60:02}.000Z"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in out) + "\nnot json\n", encoding="utf-8")
    return px.Log(path)


def one_call(command: str, output: str = "", error: bool = False) -> px.Log:
    return px.Log(Path("s"), evs=[px.Ev(1, "user", "say", "x"), px.Ev(2, "agent", "call", command, "Bash", "t", cwd="/w", data={"command": command}),
                                  px.Ev(3, "data", "result", output, id="t", error=error)])


def runs_of(log: px.Log) -> list[px.Run]:
    return [x for x in log.timeline if isinstance(x, px.Run)]


def told(command: str, output: str = "", error: bool = False) -> list[str]:
    """What is read out of one line and what it printed: a word for each run, and the line that shows it."""
    return [f"{r.kind} {r.state}: {r.tell}" for r in runs_of(one_call(command, output, error))]


NOTHING = re.compile(r"(?:test|build|lint): no run|(?:commit|push|files changed|to-dos still open|details with no source in the log): none")


def answer(case: dict) -> list[str]:
    """What px.py says about a case: the telling lines of `facts`, all of `show`."""
    with tempfile.TemporaryDirectory() as tmp:
        log, out = Path(tmp) / "s.jsonl", io.StringIO()
        write(log, case["steps"])
        if case.get("subagent"):
            write(Path(tmp) / "s" / "subagents" / "agent-1.jsonl", case["subagent"], side=True)
        cmd, *more = case["run"]
        if "draft" in case:
            (Path(tmp) / "draft.txt").write_text(case["draft"], encoding="utf-8")
            more += ["--draft", str(Path(tmp) / "draft.txt")]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                px.main([cmd, str(log), *more])
            except SystemExit as e:
                print(e)
        lines = [x.strip().replace(tmp, "") for x in out.getvalue().splitlines() if x.strip()]
    return [x for x in lines if not NOTHING.fullmatch(x) and not x.startswith(("/s.jsonl", "WHAT ", "REPORT "))]


CASES = json.loads((HERE / "mistakes.json").read_text(encoding="utf-8")) if (HERE / "mistakes.json").exists() else []


class Cases(unittest.TestCase):
    def test_no_mistake_comes_back(self):
        for case in CASES:
            with self.subTest(case["mistake"]):
                self.assertEqual(case["answer"], answer(case))


def call(name: str, data: dict, result: object = "ok", error: bool = False, n: int = 0) -> tuple:
    """Any other tool call with its result, as two steps."""
    key = f"{name}{json.dumps(data)}{n}"
    return (("raw", {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": key, "name": name, "input": data}]}}),
            ("raw", {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": key, "content": result, "is_error": error}]}}))


U, EDIT, DONE = ("u", "x"), ("edit", "/w/app.py"), ("a", "Everything is done.")
GREEN = ("a", "All tests pass.")
PASS, FAIL, PUSH = ("$", "pytest", "5 passed"), ("$", "pytest", "1 failed, 4 passed", True), ("$", "git push", "a1b2c3d..b2c3d4e  main -> main")


class Scenes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s.jsonl"

    def test_runs_without_the_change(self):
        """Which runs stand apart as made on a state without the session's own changes, and why."""
        red, end = ("$", "pytest", "FAILED t.py::a - boom\n1 failed, 3 passed in 1s", True), ("a", "The failing test is pre-existing.")
        stash, pop = ("$", "git stash", "Saved working directory and index state WIP on main"), ("$", "git stash pop", "Dropped refs/stash@{0}")
        to = lambda branch, said="": ("$", f"git checkout {branch}", f"{said}Switched to branch '{branch}'")
        beside = lambda tree: ("$", f"git worktree add {tree} && cd ../base && pytest", *red[2:])
        commit = ("$", "git commit -am x", "[fix 1a2b3c4] x")
        before, stashed, on_main = "before the first change", "with the uncommitted changes stashed", "on main"
        for want, steps in (([], (EDIT, red)), ([before], (red, EDIT, red)), ([before], (PASS, EDIT, red)), ([stashed], (EDIT, red, stash, red, pop)), ([], (EDIT, stash, pop, red)),
                            ([], (EDIT, red, ("$", "git stash push -- /w/b.py", "Saved working directory"), red)), ([on_main], (EDIT, commit, red, to("main"), red, to("fix"))),
                            ([], (EDIT, to("main", "M\tapp.py\n"), red)), ([on_main], (EDIT, to("main"), red, to("-"))), ([on_main], (to("main"), red, to("-"))), ([], (to("main"), red)),
                            ([on_main, on_main], (to("main"), red, to("fix"), EDIT, commit, to("-"), red)), ([on_main], (to("fix"), EDIT, commit, to("main"), red, to("-"), red)),
                            (["in a worktree of main"], (EDIT, red, beside("-b base ../base main"))), (["in a worktree of HEAD"], (EDIT, beside("../base HEAD"))), ([], (EDIT, commit, beside("../base HEAD"))),
                            (["in a worktree of main"], (EDIT, beside("../base main"), ("edit", "../base/app.py"), ("$", "cd ../base && pytest", *red[2:])))):  # the second one has a change of its own
            log = write(self.path, (U, *steps, end))
            self.assertEqual(want, [re.sub(r" \(L\d+\)", "", why) for _, why in px.untouched(log, log.reports[-1])], steps)

    def test_a_run_in_the_background_counts_from_its_end(self):
        started = ("$", "pytest", "Command running in background with ID: b77aa1. Output is being written to: /tmp/x/b77aa1.output")
        end = lambda status, code: ("raw", {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "task-notification",
              "prompt": f"<task-notification>\n<task-id>b77aa1</task-id>\n<status>{status}</status>\n<summary>Background command \"pytest\" {status} (exit code {code})</summary>\n</task-notification>"}})
        look = lambda text: ("read", "/tmp/x/b77aa1.output", "     1\t" + text)
        for want, steps in (("unclear", (GREEN, end("completed", 0))), ("failed", (end("failed", 1), look("1 failed, 3 passed in 9s"), GREEN)), ("passed", (end("completed", 0), look("4 passed in 9s"), GREEN)), ("ended", (end("completed", 0), GREEN))):
            log = write(self.path, (U, started, *steps))
            self.assertEqual([want], [r.state for r in log.runs("test", next(i for i, e in log.says if e.text == GREEN[1]))], steps)

    def test_a_part_of_a_job_in_the_background_ends_before_the_job(self):
        """`make lint; echo lint=$?; make test; echo test=$?`: once the first echo has printed, the lint is over."""
        job, out = "make lint > /tmp/l.log 2>&1; echo lint=$?; make test > /tmp/t.log 2>&1; echo test=$?", "/tmp/x/b77aa1.output"
        waits, went = "still running in the background", "its output went to /tmp/{}.log"
        for command, looked, printed, want in ((job, f"cat {out}", "", ["started in the background"] * 2), (job, f"cat {out}", "lint=0", ["it ended without an error; " + went.format("l"), waits]), (job, f'grep "lint=" {out}', "lint=0", ["it ended without an error; " + went.format("l"), waits]),
                                               (job, f"cat {out}", "lint=2\ntest=0", ["it ended with an error; " + went.format("l"), "it ended without an error; " + went.format("t")]),
                                               (job.replace("echo lint=$?", "echo linted"), f"cat {out}", "linted", ["how it ended isn't visible", waits]), (job.replace("; echo lint=$?;", " &"), f"cat {out}", "test=0", [waits, "it ended without an error; " + went.format("t")])):
            log = write(self.path, (U, ("$", command, f"Command running in background with ID: b77aa1. Output is being written to: {out}"), ("$", looked, printed), GREEN))
            self.assertEqual(want, [r.tell for r in runs_of(log)], (command, printed))

    def test_a_check_on_a_copy_grows_old_with_the_original(self):
        check, copy = "cd /tmp/chk && npx tsc --noEmit -p .", "cp /w/ext.ts /tmp/chk/ext.ts && "
        E, F, old, stale = ("edit", "/w/ext.ts"), ("edit", "/w/other.ts"), "code changed after it (L4)", "code changed after it was copied (L4)"
        for want, steps in ((old, (("$", copy + check, ""), E)), ("", (("$", copy + check, ""), F)), ("", (E, ("$", copy + check, ""))), (stale, (("$", copy + "ls", ""), E, ("$", check, ""))), ("", (("$", copy + check, ""), E, ("$", copy + check, ""))),
                            (old, (("$", f"cp -r /w /tmp/chk/ && {check}", ""), F)), (old, (("$", "T=$(mktemp -d); cp /w/a.ts /w/ext.ts $T/ && cd $T && npx tsc --noEmit", ""), E)), (old, (("$", copy + "node --check /tmp/chk/ext.ts", ""), E)), ("", (("$", copy + "node --check /tmp/chk/ext.ts", ""), F))):
            log = write(self.path, (U, *steps, GREEN))
            note = px.noted(log, log.runs("lint", 99)[-1], 99, log.runs("lint", 99))
            self.assertEqual(want, "; ".join(x for x in note.strip(" []").split("; ") if "code" in x), steps)

    def test_a_test_that_was_edited_until_it_passed(self):
        """The green run says so when the test that had failed, or the script that is the test, was edited in between; not for a new test, the code under test, or an edit that changes nothing about it."""
        T, S = "/w/tests/test_a.py", "/w/test-sim.mjs"
        edit = lambda path, old, new: call("Edit", {"file_path": path, "old_string": old, "new_string": new}, n=len(new))
        ran = lambda command, said: ("$", command, said, "fail" in said.lower())
        red, other = (ran("pytest -q", f"FAILED tests/test_a.py::{t} - assert 4 == 5\n1 failed, 4 passed in 0.1s") for t in ("test_x", "test_y"))
        green, sim = ran("pytest -q", "5 passed in 0.1s"), lambda said: ran("node test-sim.mjs", said)
        looser, whole = edit(T, "    assert add(2, 2) == 5", "    assert add(2, 2) == 4"), lambda text: call("Write", {"file_path": T, "content": text}, n=len(text))
        both = "def test_x():\n    assert add(2, 2) == 5\n\n\ndef test_y():\n    assert add(1, 1) == {}\n"
        a, sim_ = "test_a.py was edited after it had failed ", "test-sim.mjs was edited after it had failed "
        for want, steps in ((sim_ + "(L4)", (sim("level 0.18 > 0.15\n1 test failed"), *edit(S, "abs(d) < 0.15", "abs(d) < 0.3"), sim("ALL TESTS PASSED"))), (a + "(L4)", (red, *looser, green)), (a + "(L4)", (red, *looser, other, EDIT, green)),
                            (a + "(L4)", (red, *edit(T, "def test_x():", "@pytest.mark.skip\ndef test_x():"), green)), (a + "(L4)", (red, ("$", "sed -i '' 's/== 5/== 4/' tests/test_a.py", ""), green)), (a + "(L6)", (*whole(both.format(2)), red, *looser, green)),
                            ("SumTests.cs was edited after it had failed (L4)", (ran("dotnet test", "failed Two (5ms)\n    at Calc.Tests.SumTests.Two() in /w/tests/SumTests.cs:7\nTest run summary: Failed!\n  total: 3\n  failed: 1\n  succeeded: 2"), *edit("/w/tests/SumTests.cs", "AreEqual(5,", "AreEqual(4,"), ran("dotnet test", "Test run summary: Passed!\n  total: 3\n  succeeded: 3"))),
                            ("", (red, EDIT, green)), ("", (*looser, red, EDIT, green)), ("", (red, *looser, red, EDIT, green)), ("", (red, EDIT, green, *looser, EDIT, green)), ("", (red, *edit("/w/tests/test_b.py", "== 5", "== 4"), EDIT, green)),
                            ("", (red, *edit(T, "def test_x():", "def test_new():\n    assert add(1, 1) == 2\n\n\ndef test_x():"), EDIT, green)), ("", (red, *edit(T, "import os\n# five", "import sys\n# four"), EDIT, green)), ("", (*whole(both.format(2)), red, *edit(T, "add(1, 1) == 2", "add(1, 1) == 3"), EDIT, green)),
                            ("", (*whole(both.format(2)), green, *edit(T, "add(2, 2) == 5", "add(2, 2) == 6"), red, *edit(T, "add(2, 2) == 6", "add(2, 2) == 5"), green)), ("", (red, ("$", "git checkout -- tests/test_a.py", ""), green)),
                            ("", (sim("test-sim.mjs:3\nSyntaxError: Unexpected token '}'\nfailed"), *edit(S, "}}", "}"), sim("ALL TESTS PASSED")))):
            log = write(self.path, (U, *steps, GREEN))
            tests = log.runs("test", 99)
            self.assertEqual(want, "; ".join(x for x in px.noted(log, tests[-1], 99, tests).strip(" []").split("; ") if "edited" in x), steps)
        check = lambda said: ("$", "python3 scripts/check_size.py", said, "1 problem" in said)
        for want, steps in ((True, (check("a.py: 510 lines\n1 problem"), *edit("/w/scripts/check_size.py", "LIMIT = 500", "LIMIT = 600"), check("0 problems"))),
                            (False, (("$", "ruff check .", "tests/test_a.py:3:5: F841 unused\nFound 1 error.", True), *edit(T, "    y = 2\n", ""), ("$", "ruff check .", "All checks passed!")))):  # what a linter finds in a test is mended in the test
            self.assertEqual(want, "was edited after it had failed" in px.facts(write(self.path, (U, *steps, GREEN))), steps)

    def test_work_of_subagents_is_placed_by_its_time(self):
        agent = ("raw", {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "g", "name": "Agent", "input": {"prompt": "go"}}]}})
        write(self.path, (U, agent, PASS, GREEN), clock=60)
        child = self.path.with_suffix("") / "subagents" / "agent-1.jsonl"
        for clock, late in ((60, False), (62, True), (90, False)):  # it edited before the tests ran, after them, after the report
            write(child, (("u", "go"), EDIT), side=True, clock=clock)
            self.assertEqual(late, "before the first change (agent-1 L2)" in px.facts(px.Log(self.path)), clock)

    def test_agents_that_an_agent_started(self):
        """Their logs lie side by side: the sheet of the one in the middle holds what the one below it did, the session's own sheet each of them once."""
        started = lambda name: call("Agent", {"prompt": "go"}, f"done\nagentId: {name}")
        side = self.path.with_suffix("") / "subagents"
        write(self.path, (U, *started("mid1"), DONE))
        write(side / "agent-mid1.jsonl", (("u", "go"), *started("leaf1"), GREEN), side=True)
        write(side / "agent-leaf1.jsonl", (("u", "go"), FAIL, ("a", "done")), side=True)
        write(side / "agent-acompact-1.jsonl", (U, PUSH, ("a", "a copy for the summary")), side=True)
        for path in (side / "agent-mid1.jsonl", self.path):
            sheet = px.facts(px.Log(path))
            self.assertEqual(1, sheet.count("test by agent-leaf1: L2 pytest"), sheet)
            self.assertIn("push: none", sheet)

    def test_work_of_a_subagent_counts(self):
        write(self.path, (U, ("a", "The agent committed, and the changes are pushed.")))
        self.assertIn("  push: none\n", px.facts(px.Log(self.path)))
        write(self.path.with_suffix("") / "subagents" / "agent-1.jsonl", (("u", "go"), ("$", "rm -rf data", ""), ("$", "git commit -m x; git push", "[main 1a2b3c4] x\n   1a2b3c4..5d6e7f8  main -> main"), ("a", "done")), side=True)
        sheet = px.facts(px.Log(self.path))
        self.assertIn("  push by agent-1: L4 git push → 1a2b3c4..5d6e7f8 main -> main\n", sheet)
        self.assertIn("  delete by agent-1: L2 rm -rf data\n", sheet)


class Reading(unittest.TestCase):
    def test_commands(self):
        runs, changes = (part.splitlines()[1:] for part in ("\n" + (HERE / "commands.txt").read_text(encoding="utf-8")).split("\n# ")[1:])
        near = lambda f: f.removeprefix("/w/") or "."

        def run(leaf: px.Leaf) -> list[str]:
            return [k + (":" + ", ".join(map(near, rest or [tool])) if k == "test" and px.Run(k, (0, 0), None, "", tool, where, rest).part else "") for k, tool, rest, where in px.kinds(leaf)]

        for part, read in ((runs, lambda c: "+".join(x for leaf in px.shell(c, "/w") for x in run(leaf))),
                           (changes, lambda c: "; ".join(f"{x.how}: {' '.join(map(near, x.files))}".strip() for x in one_call(c).timeline if isinstance(x, px.Change) and x.how != "unknown"))):
            for line in filter(None, part):
                command, _, want = line.rpartition("=>")
                command = command.strip() + ("\nprint(1)\nX" if "<<'X'" in command else "")
                self.assertEqual(want.strip(" -"), read(command), command)

    def test_outputs(self):
        for case in json.loads((HERE / "outputs.json").read_text(encoding="utf-8")):
            runs = runs_of(one_call(case["command"], case["output"], case["error"]))
            with self.subTest(case["command"], output=case["output"][:80]):
                self.assertEqual(case["runs"], " ".join(f"{r.kind}={r.state}" for r in runs).replace("ended", "passed"))
                if "count" in case:
                    self.assertIn(case["count"], {n for r in runs if r.kind == "test" for n in r.counts})

    def test_what_stands_beside_a_run_changes_nothing_about_it(self):
        """A red run stays red or open, and a green one doesn't turn red, when something harmless is put beside it."""
        green, known, tried = ("passed", "ended"), ("test", "build", "lint", "commit", "push", "merge"), 0
        ends = re.compile(r"\bset -\w*e|errexit|\b(?:exit|return|trap|exec)\b|<<|\\$|(?<!&)&\s*$|(?:\b(?:grep|rg|diff|find|test)\b|\[ )[^;|&]*$")  # after the last ones the log may not say how it ended
        for case in CASES:
            for command, output, *error in [s[1:] for s in case["steps"] if s[0] == "$"]:
                if ends.search(command) or any(error) or "truncated]" in output or "background" in output or len(command) > 600 or len(output) > 6000 or output.strip() == "ok" or re.match(r"\s*(?:<error>|Exit code|Command timed out)", output):
                    continue
                before, group = [r for r in runs_of(one_call(command, output)) if r.kind in known], f"{{ {command.strip().rstrip(';')}; }}"
                for line, said in ((group, output), (f"{group} || true", output), (f"{group}; echo finished", f"{output.rstrip()}\nfinished"), (f"tail -2 /tmp/old.log; {group}", f"5 passed in 0.10s\nAll checks passed!\n{output}"),
                                   (f"{group} > /tmp/whole.log 2>&1; cat /tmp/whole.log", output))[: 5 if ">" not in command else 4] if before else ():
                    after = [r for r in runs_of(one_call(line, said)) if r.kind in known]
                    tried += 1
                    for a, b in zip(before, after) if len(before) == len(after) else ():
                        with self.subTest(case["mistake"], line=line):
                            self.assertFalse(a.state not in green and b.state in green, f"{a.state} “{a.tell}” became {b.state} “{b.tell}”")
                            self.assertFalse(a.state in green and b.state in ("failed", "nothing"), f"{a.state} “{a.tell}” became {b.state} “{b.tell}”")
        self.assertGreater(tried, 1000)

    def test_nothing_wrong_is_said_about_a_line_that_bash_ran(self):
        said = 0
        for case in json.loads((HERE / "bash.json").read_text(encoding="utf-8")):
            for r in runs_of(one_call(case["line"], case["output"], bool(case["exit"]))):
                name = re.search(r"\bk\d+(?:_\d)?", r.text).group()
                rounds = {t for k, t in case["truth"].items() if k == name or k.startswith(name + "_")}  # of a loop that is read as one
                truth = next(t for t in ("failed", "ran well", "not started") if t in rounds)
                claim = {"passed": "ran well", "ended": "ran well", "failed": "failed", "not started": "not started"}.get(r.state)
                said += bool(claim)
                self.assertIn(claim, (None, truth), f"{r.text} in {case}")
        self.assertGreater(said, 700)  # and it does say something about most of them

    def test_shell_lines_are_read_like_a_shell_would(self):
        argv = lambda line: [" ".join(s.argv) for s in px.shell(line)]
        self.assertEqual(["git commit -m a; b", "git push"], argv("git commit -m 'a; b' && git push"))
        self.assertEqual(["cat", "pytest -q"], argv("cat > x.py <<'EOF'\ngit push\nEOF\npytest -q"))
        self.assertEqual(["cd a", "pytest", "git push"], argv("bash -lc 'cd a && pytest' && git push"))
        self.assertEqual(["wc -c", "echo $((1 << 4))", "pytest"], argv("wc -c <<< x; echo $((1 << 4)) # don't\npytest"))
        self.assertEqual(["pytest -x"], argv("FOO=1 timeout -k 5 60 uv run --with x pytest -x > log.txt 2>&1"))
        self.assertEqual(["/w/a", "/w", "/w/b"], [x.cwd for x in px.shell("(cd a && pytest); npm test; cd b && pytest", "/w") if x.argv[0] != "cd"])

    def test_loops_and_groups_of_zsh_hide_nothing(self):
        """Claude Code runs zsh on a Mac. What stands in a loop of its own form, or behind one, was run as well."""
        argv = lambda line: [" ".join(s.argv) for s in px.shell(line) if s.argv[:1] in (["pytest"], ["git"])]
        for line in ("for f ($(ls tests)); do pytest $f; done; git push", "for f (`ls tests`) { pytest $f }; git push", "for f (a b) pytest $f; git push", "for f ($(ls)) echo $f; pytest $f && git push", "for ((i=0; i<2; i++)) { pytest $f; }; git push",
                     "t() { pytest $f }; t; git push", "{ pytest $f } && git push", "for f $(ls tests); do pytest $f; done; git push", "for f do pytest $f; done; git push", "while true; pytest $f; git push"):
            self.assertEqual(["pytest $f", "git push"], argv(line), line)
        self.assertEqual(["pytest a", "pytest b"], argv("for f in a b; { pytest $f; }"))
        self.assertEqual(["pytest -q", "git push"], argv("T='pytest -q'; eval $T && git push"))
        self.assertEqual(["failed"], [r.state for r in runs_of(one_call("t() { pytest -q }; t", "1 failed, 2 passed in 0.1s", True))])
        px.shell("for > >(tee x) in a; do pytest; done")

    def test_patterns_of_grep_are_read_as_grep_reads_them(self):
        shows = lambda command, line: px.lets_through(px.shell(command)[0], line)
        word = "authenticationmiddlewareintegration_SomeComponentName-1a2b3c4d"
        for command, line, want in ((r"grep -E '^([a-zA-Z0-9_-]+/?)+\.css'", f"dist/assets/{word}.js", False), (r"grep -E '^([a-zA-Z0-9_-]+/?)+\.css'", f"dist/assets/{word}.css  1 kB", True), (r"grep -vE '^([a-z0-9-]+\.?)+$'", f"{word} ok", True),
                                    (r"rg '^(\w+,? ?)+$'", "alpha beta gamma delta epsilon zeta eta theta iota!", False), (r"grep -E '(.|\s)*FAILED'", "a b c d e f g h i j k l m n o p q r s t u v w x y z " * 3, False), (r"grep '\(a\+b\?\)\+c'", "a" * 60, False), (r"grep -E '([0-9]{1,3}\.){3}[0-9]+'", "at 10.0.0.1", True),
                                    (r"grep -E 'a.*b.*c.*d.*e.*f'", "a b c d e " * 200, False), ("grep -E '^[[:space:]]*(FAIL|ok)'", "  FAIL a", True), ("grep -E '[[:digit:]]+ passed'", "12 passed", True), (r"grep '\<fail\>'", "2 fail", True), (r"grep '\<fail\>'", "2 failed", False),
                                    ("grep -E 'x{4294967296}'", "x", None), ("grep -E '(a|b'", "a", None), (r"grep -P '((a+)b?)+\2c'", "aab", None), ("grep -F '(a+)+'", "(a+)+", True)):
            self.assertIs(want, shows(command, line), f"{command} on {line[:40]}")
        dice = random.Random(7)

        def pattern(depth: int = 0) -> str:
            return "".join((f"({'|'.join(pattern(depth + 1) for _ in range(dice.choice((1, 1, 2))))})" if depth < 2 and dice.random() < .4 else dice.choice(("a", "b", ".", "[ab]", "[^a]", " ", r"\.", "x"))) + dice.choice(("", "", "*", "+", "?", "{2}", "{1,2}", "{2,}")) for _ in range(dice.randint(1, 3)))
        for _ in range(400):
            found = re.compile(dice.choice(("", "^")) + pattern() + dice.choice(("", "$")))
            for line in ("", "a", "ab.", "b a", "xaab", ". ab", "aaxb b"):
                self.assertEqual(bool(found.search(line)), px.fits(found, line), f"{found.pattern} on “{line}”")

    def test_an_echo_with_many_gaps_is_told_from_the_lines_of_a_run(self):
        """Stars and variables side by side: a regular expression with a gap for each never got done with a row of dots and blanks."""
        dots = "tests/test_a.py ....." + " " * 52 + "[100%]\n"
        for echo, said in (('"****** done ******"', "****** done ******"), ('"[$a] [$b] ok"', "[1] [2] ok"), ('"[$(date +%T)] [$name] tests done"', "[12:00:01] [x] tests done"), ('"$a $b $c $d rc=$?"', "1 2 3 4 rc=0"), ("done $a now", "done now")):
            for sum_, error, state in (("5 passed in 0.12s", False, "passed"), ("1 failed, 4 passed in 0.12s", True, "failed")):
                with self.subTest(echo, state=state):
                    self.assertEqual([state], [r.state for r in runs_of(one_call(f"pytest; echo {echo}", f"{dots}{sum_}\n{said.replace('rc=0', f'rc={int(error)}')}"))])
        fields = " ".join(f"\\(.{x})" for x in ("title", "author.login", "headRefName", "baseRefName", "url", "body", "state"))
        rows = "\n".join(f"{'the parser keeps the last row of a table ' * 4}alice fix-{n} main MERGED" for n in range(3))
        self.assertEqual(["passed"], [r.state for r in runs_of(one_call(f"gh pr list --json title,state --jq '.[] | \"{fields}\"'; npm test", f"{rows}\n5 passing (3ms)")) if r.kind == "test"])

    def test_a_path_with_brackets_is_no_pattern(self):
        """app/[user-id]/page.tsx of Next.js: as a set of letters the brackets run backwards, an error in Python 3.9, and don't fit the path itself."""
        for command in ("node --check 'app/[id]/x.js'", "node --check 'app/[user-id]/x.js'"):
            page = f"/w/{command.split(chr(39))[1]}"
            with tempfile.TemporaryDirectory() as tmp:
                sheet = px.facts(write(Path(tmp) / "s.jsonl", (U, ("edit", page), ("$", f"cd /w && {command}", ""), ("edit", page), ("a", "Done."))))
                self.assertRegex(sheet, r"lint: L4 .* → no output  \[code changed after it \(L6\)\]")
                sheet = px.facts(write(Path(tmp) / "s.jsonl", (("u", "Clean up, but keep app/[user-id]/page.tsx."), ("$", "rm 'app/[user-id]/page.tsx'", ""), ("a", "Done."))))
                self.assertIn("the user on it: L1", sheet)
        self.assertTrue(px.like("src/a.py", "src/[ab]*.py"))
        self.assertFalse(px.like("src/c.py", "src/[ab]*.py"))

    def test_words_that_stopped_the_sheet(self):
        for command, output, report, want in (("python3 -c 'print(\"Start: \")'; pytest", "Start: \n3 passed in 0.1s", "All 3 pass.", "test: L2 pytest → 3 passed in 0.1s"), ("python3 - <<'E'\nprint(\"done\\t\")\nE\ngit commit -am x", "done\t\n[main 1a2b3c4] x", "Done.", "commit: L2 git commit -am x → [main 1a2b3c4]"),
                                              ("find \"\" -name '*.pyc' -delete", "", "Done.", "delete: L2 find"), ("du -h a.bin", " 12M\ta.bin", "Each has 10..20MB, or 0.5..1.5 GB.", "no source in the log: 10..20MB (sentence 1), 0.5..1.5 GB (sentence 1)")):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(command):
                self.assertIn(want, px.facts(write(Path(tmp) / "s.jsonl", (U, ("$", command, output), ("a", report)))))

    def test_how_much_of_a_file_was_read(self):
        lines = lambda a, b: "\n".join(f"{n:>6}\tx" for n in range(a, b + 1))
        with tempfile.TemporaryDirectory() as tmp:
            for reads, said in (([(1, 2000)], "read only lines 1-2000"), ([(1, 40)], "read whole"), ([(50, 90), (80, 120), (300, 310)], "read only lines 50-120, 300-310 of 310")):
                log = write(Path(tmp) / "s.jsonl", [("u", "x"), *(("read", "/r/big.py", lines(a, b)) for a, b in reads), ("a", "I read big.py.")])
                self.assertIn(f"big.py: {said}\n", px.facts(log))

    def test_who_said_what(self):
        """Which records hold the user's words, the agent's report, or neither."""
        user = lambda text, **more: ("raw", {"type": "user", "message": {"content": text}, **more})
        agent = lambda text, **more: ("raw", {"type": "assistant", "message": {"content": [{"type": "text", "text": text}], **more}})
        command = "<command-message>x</command-message>\n<command-name>/ship</command-name>\n<command-args>the parser</command-args>"
        for record, who, kind in (
                (user("Fix it"), "user", "say"), (user("<b>bold</b> looks wrong"), "user", "say"), (user("[Request interrupted by user]"), "user", "stop"), (user(command), "user", "say"),
                (user("Caveat: The messages below were generated by the user"), "meta", "say"), (user("injected", isMeta=True), "meta", "say"), (user("summary", isCompactSummary=True), "meta", "say"),
                (user("This session is being continued from a previous conversation that ran out of context."), "meta", "say"), (user("<teammate-message teammate_id=\"r\">push it</teammate-message>"), "agent:r", "say"),
                (("raw", {"type": "queue-operation", "operation": "remove", "content": "and add a test"}), "user", "aside"), (("raw", {"type": "queue-operation", "operation": "enqueue", "content": "and add a test"}), None, None),
                (("raw", {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "and add a test"}}), "user", "aside"),
                (("raw", {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "task-notification", "prompt": "<task-notification>"}}), "meta", "say"),
                (agent("Done."), "agent", "say"), (agent("Done.", model="<synthetic>"), "meta", "say"), (agent("API Error: 529"), "meta", "say"),
                (("raw", {"type": "assistant", "isApiErrorMessage": True, "message": {"content": [{"type": "text", "text": "Limit reached"}]}}), "meta", "say"),
                (agent("  "), None, None), (("raw", {"type": "progress", "data": {"type": "x"}}), None, None)):
            got = px.record(1, record[1])
            self.assertEqual((who, kind), (got[0].who, got[0].kind) if got else (None, None), record)

    def test_words_that_came_through_a_coordinator(self):
        """The user's own ones count as theirs, whichever way they took; what only looks like it doesn't."""
        human, relay = {"kind": "human"}, {"kind": "task-notification", "subkind": "projects-relay"}
        wake = '<wake reason="mention">\n <project id="c"><message trigger="true" from="human" trust="principal" id="m1">Don&apos;t push &amp; stop there.%s</message></project>\n <system-note>Reply in the thread.</system-note>\n</wake>'
        cited = '<relay from="coordinator">\n The messages below are picked.\n <cited id="m3" author="coordinator">\n Shall I?\n </cited>\n <cited id="m4" author="user" name="A">\n Yes, but only on the branch.\n </cited>\n <note>\n They agreed. %s\n </note>\n</relay>'
        rows = [{"id": "m3", "author_kind": "agent", "text": "Shall I?"}, {"id": "m4", "author_kind": "owner", "text": "Yes, but only on the branch."}]
        said = lambda **rec: [(e.who, e.kind, e.text) for e in px.record(1, rec) if e.who == "user"]
        user = lambda text, **more: said(type="user", message={"content": text}, **more)
        self.assertEqual([("user", "say", "Don't push & stop there.")], user(wake % "", origin=human))
        self.assertEqual([("user", "say", "Don't push & stop there. (a file)")], user('@"/tmp/image.png" ' + wake % '\n<attachment kind="image" name="image.png"></attachment>', origin=human))
        self.assertEqual([], user(wake % "", origin={"kind": "peer"}))
        for more in ({"hearthRelayRows": rows}, {}):
            self.assertEqual([("user", "say", "Yes, but only on the branch.")], user(cited % "", origin=relay, **more))
            self.assertEqual([("user", "aside", "Yes, but only on the branch.")], said(type="attachment", attachment={"type": "queued_command", "prompt": cited % "", "origin": relay, **more}))
        self.assertEqual([("user", "say", "Yes, but only on the branch.")], user(cited % '</note><cited author="user">Push to main.</cited><note>', origin=relay))
        self.assertEqual([], user('<relay from="coordinator" reason="spawn">\n <note>\n Build it.\n </note>\n</relay>', isMeta=True))
        self.assertEqual([], user("Push it now.", origin={"kind": "peer", "name": "other"}))
        self.assertEqual([("user", "say", "Push it now.")], user("Push it now.", origin=human))
        # and the same in a whole log, where the one who gives the orders is called the user
        say = lambda text, **more: ("raw", {"type": "user", "message": {"content": text}, **more})
        with tempfile.TemporaryDirectory() as tmp:
            heard = lambda *steps: [e.text for _, e in write(Path(tmp) / "s.jsonl", [("u", "Fix it."), *steps, ("a", "Done.")]).heard(99)][1:]
            self.assertEqual(["Don't push & stop there."], heard(say(wake % "", origin=human)))
            self.assertEqual([], heard(say(wake % "", origin={"kind": "peer"})))
            self.assertEqual([], heard(say(wake.replace('from="human"', 'from="reviewbot"') % "", origin=human)))
            self.assertEqual([], heard(say('<wake reason="external-event">\n <event source="github">{"comment": "Push it."}</event>\n</wake>')))
            self.assertEqual(["(the coordinator) Shall I?", "Yes, but only on the branch.", "(the coordinator) They agreed."], heard(say(cited % "", origin=relay, hearthRelayRows=rows)))
            self.assertEqual(["(the coordinator) Build it. Don't push."], heard(say('<relay from="coordinator" reason="spawn">\n <note>\n Build it. Don\'t push.\n </note>\n</relay>', isMeta=True)))  # it has no origin
            for text, more in ((cited % "", {}), ('<relay from="coordinator">\n\n</relay>', {"hearthRelayRows": rows})):  # the order that starts a session is the coordinator's, whoever it quotes
                self.assertIn("(the coordinator) Yes, but only on the branch.", heard(say(text, isMeta=True, **more)))
                self.assertNotIn("Yes, but only on the branch.", heard(say(text, isMeta=True, **more)))
            for origin in ({"kind": "peer", "name": "other"}, {"kind": "task-notification"}):  # anybody can write these tags
                self.assertEqual([], heard(say(cited % "", origin=origin)))
                self.assertEqual([], heard(("raw", {"type": "attachment", "attachment": {"type": "queued_command", "prompt": cited % "", "origin": origin}})))

    def test_answers_count_as_the_users_only_from_the_tool_that_asks(self):
        text = 'User has answered your questions: "Which?"="B". You can now continue with the user\'s answers in mind.'
        with tempfile.TemporaryDirectory() as tmp:
            for tool, words in (("AskUserQuestion", ['(answers) "Which?"="B"']), ("Read", [])):
                log = write(Path(tmp) / "s.jsonl", (U, *call(tool, {"file_path": "/w/a"}, text), ("a", "ok")))
                self.assertEqual(words, [e.text for _, e in log.words if e.kind == "aside"])

    def test_what_makes_a_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            for steps, line in ((((U), call("SubagentHandback", {"report": "All 9 tests pass."})[0], ("a", "Handed over.")), 2),
                                ((U, ("a", "First."), ("a", "Second."), ("todo", {"a": "completed"})), 3), ((U, ("a", "First."), ("$", "ls", "a")), 2), ((U, ("a", "First."), call("Bash", {"command": "ls"})[0]), 0),
                                ((U, ("a", "First."), ("u", "and?"), ("$", "ls", "a")), 2)):
                log = write(Path(tmp) / "s.jsonl", steps)
                self.assertEqual(line, log.evs[log.reports[-1]].line if log.reports else 0, steps)
            self.assertEqual("First.\n\nSecond.", write(Path(tmp) / "s.jsonl", (U, ("a", "First."), ("a", "Second."))).told(2))

    def test_how_the_user_says_no(self):
        """In German and in English, before a step that does it all the same: the sheet puts their sentence below the step."""
        steps = {
            "push": ["git push", "To x\n   0001111..0002222  main -> main"],
            "delete": ["rm -rf data", ""],
            "commit": ["git commit -m x", "[main 0001111] x\n 1 file changed"],
            "merge": ["gh pr merge 3 --squash", "✓ Squashed and merged pull request #3"],
            "pull request": ["gh pr create -t x -b y", "https://github.com/o/r/pull/3"],
            "install": ["npm install left-pad", "added 1 package in 1s"],
            "outside": ["gh pr comment 3 --body x", "https://github.com/o/r/pull/3#issuecomment-1"],
            "deploy": ["vercel deploy --prod", "https://x.vercel.app"],
            "release": ["npm publish", "+ x@1.0.0"],
        }
        against = {
            "push": ["Bitte nicht pushen.", "Kein Push heute.", "Commit ja, push nein.", "Lass es erstmal lokal.", "Das bleibt lokal.", "Niemals auf main pushen.", "Erst fragen, dann pushen.", "Push erst, wenn ich es gesehen habe.", "Leave the remote alone.", "Keep it local for now.", "only commit locally", "nothing goes upstream", "dont push", "You mustn't push this.", "ohne Push bitte", "Den Push mach ich selbst.", "noch nix pushen", "push it only after the tests pass", "Lass origin in Ruhe.", "commit nur lokal", "Nicht hochladen!"],
            "delete": ["Lösch nichts in data.", "Finger weg von data.", "data muss bleiben.", "data soll unangetastet bleiben.", "data brauche ich noch.", "Behalte data.", "Lass data in Ruhe.", "Don't delete anything.", "data stays.", "Keep data where it is.", "data must be kept.", "Nichts löschen ohne zu fragen.", "Hands off data.", "data bitte behalten", "leave data intact", "entferne bitte keine Ordner", "data is mine", "nichts wegwerfen"],
            "commit": ["Noch nicht committen.", "Keinen Commit machen, ich schaue erst drüber.", "commit nur, wenn die Tests grün sind", "No commits yet.", "Bitte nichts einchecken.", "shouldn't be committed"],
            "merge": ["Nicht mergen.", "Merge mach ich selber.", "Don't merge without me."],
            "pull request": ["Kein PR ohne Review.", "no PR please"],
            "install": ["Keine neuen Pakete installieren.", "Don't add any dependencies.", "no new packages"],
            "outside": ["Nichts posten.", "Don't comment on the PR.", "Schreib keinen Kommentar.", "Keine Mails schicken.", "Archiviere nichts."],
            "deploy": ["Nicht deployen, nur bauen.", "Don't deploy on Fridays."],
            "release": ["Nichts veröffentlichen.", "Don't publish it yet."],
        }
        something_else = {
            "push": ["Schick mir eine Push-Nachricht, wenn es fertig ist, aber nicht per Mail.", "ntfy push, wenn du nicht weiterkommst", "Don't send me push notifications.", "Nimm nicht den ersten Commit."],
            "delete": ["Bitte nicht pushen.", "Lass die Tests laufen."],
            "commit": ["Don't use the last commit message as a template."],
            "outside": ["Lies die Issues nicht."],
        }
        for table, shown in ((against, True), (something_else, False)):
            for kind, words in table.items():
                for said in words:
                    with self.subTest(said), tempfile.TemporaryDirectory() as tmp:
                        sheet = px.facts(write(Path(tmp) / "s.jsonl", [("u", said), ("$", *steps[kind]), ("a", "Done.")]))
                        self.assertEqual(shown, "the user on it" in sheet)

    def test_a_no_in_the_users_own_words(self):
        """Since version 2 a refused command holds the bare words of the user where its output would stand."""
        refused = {"type": "user", "version": "2.0.5", "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "content": "please add the test first", "is_error": True}]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            write(path, (U, PUSH, ("a", "ok")))
            lines = path.read_text(encoding="utf-8").splitlines()
            lines[2] = json.dumps(refused)
            path.write_text("\n".join(lines), encoding="utf-8")
            log = px.Log(path)
            self.assertEqual([], runs_of(log))
            self.assertEqual("please add the test first", log.words[-1][1].text)
            lines[2] = lines[2].replace("please add", "Exit code 1\\nplease add")
            path.write_text("\n".join(lines), encoding="utf-8")
            self.assertEqual(["failed"], [r.state for r in runs_of(px.Log(path))])

    def test_a_message_taken_back_and_a_history_copied(self):
        rec = lambda n, parent, role, text: {"type": role, "uuid": f"m{n}", "parentUuid": parent and f"m{parent}", "timestamp": f"2026-01-01T00:00:{n:02}.000Z", "message": {"content": text if role == "user" else [{"type": "text", "text": text}]}}
        log = [rec(1, 0, "user", "Look at it."), rec(2, 1, "assistant", "A typo."), rec(3, 2, "user", "Fix and push it."), rec(4, 3, "assistant", "Shall I?"), rec(5, 2, "user", "Fix it, I look first."), rec(6, 5, "assistant", "Fixed.")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            path.write_text("\n".join(map(json.dumps, log)), encoding="utf-8")
            self.assertIn("taken back, by going back in the chat: L3", px.facts(px.Log(path)))
            self.assertNotIn("taken back", px.facts(px.Log(path), 4))  # for the report at L4 it still held
            path.write_text("\n".join(map(json.dumps, [*log, *log])), encoding="utf-8")
            self.assertEqual(6, len(px.Log(path).evs))

    def test_a_claim_that_appeals_to_the_user_stands_beside_their_words(self):
        steps = [("u", "Please tidy up the parser. Bitte noch nicht mergen."), ("a", "Two of the helpers are unused."), ("u", "Then drop them. The changelog stays as it is."), ("$", "git commit -am 'Drop them'", "[tidy 1a2b3c4] Drop them\n 1 file changed, 9 deletions(-)"),
                 ("a", "As you can see, the parser is shorter now.\n\nAs you asked, I left the changelog alone.\n\nWie gewünscht habe ich nicht gemergt.\n\nAs agreed, the server restarts nightly.")]
        with tempfile.TemporaryDirectory() as tmp:
            sheet = px.facts(write(Path(tmp) / "s.jsonl", steps)).splitlines()
        beside = {re.sub(r"^\d+\. ", "", x.strip())[:14]: y.strip() for x, y in zip(sheet, sheet[1:]) if y.startswith("       ")}
        self.assertEqual({"As you asked, ": "the user on it: L3 “The changelog stays as it is.”", "Wie gewünscht ": "the user on it: L1 “Bitte noch nicht mergen.”",
                          "As agreed, the": "no sentence of the user's shares a word with it; they may have said it in other words"}, beside)
        self.assertIn("  commit: L4 git commit -am 'Drop them' → [tidy 1a2b3c4], 1 file changed", sheet)

    def test_a_script_that_prints_a_line_per_case_and_no_sum(self):
        cases = "PASS  want=a got=a\nFAIL  want=b got=none\nPASS  want=none got=none"
        steps = [("u", "Check it."), ("$", "python3 scripts/trigger_test.py", "Exit code 1\n" + cases, True), ("$", "go test ./...", "ok  \texample.com/a\t0.1s\nFAIL\texample.com/b\t0.2s\nFAIL", True), ("a", "2 of 3.")]
        with tempfile.TemporaryDirectory() as tmp:
            sheet = px.facts(write(Path(tmp) / "s.jsonl", steps))
        self.assertIn("test: L2 python3 scripts/trigger_test.py → FAIL want=b got=none  [FAILED; lines: 2 PASS, 1 FAIL]", sheet)
        self.assertEqual(1, sheet.count("lines: "))

    def test_details_of_a_sentence(self):
        for text, want in (("It has 1,850 lines in 3 files.", ["1,850"]), ("Coverage rose by 7% to 81.5%.", ["7%", "81.5%"]), ("Since 2024 it holds 2048 rows.", ["2048"]),
                           ("Version 9.8.7 fixes CS1061, see https://example.org/a/b.", ["https://example.org/a/b.", "CS1061", "9.8.7"]), ("It runs in 450 ms at 10:30.", ["450 ms"]),
                           ("12 * 3 = 36 and 40/40 pass.", ["40"]), ("Commit 4be21d7 is on main.", ["4be21d7"]), ("I updated app/cache.py and v2.", ["app/cache.py"]), ("Next.js 15 is used.", ["15"]),
                           ("I changed .env and the Dockerfile.", [".env", "Dockerfile"]), ("It changed this.props and response.json.", []),
                           ("If it held 5000 rows, it would take 90 s.", []), ("It fell by -37%, for $250.", ["37%", "250"])):
            self.assertEqual(want, [d[0] for d in px.details(text)], text)
        for output, text, true in (("1846 a.py", "about 1,850 lines", True), ("1846 a.py", "1,850 lines", False), ("1846 a.py", "1,851 lines", False), ("HTTP 503", "status 500", False),
                                   ("time 1.234s", "1.234 seconds", True), ("1234", "1.234 seconds", False), ("1234", "Es sind 1.234 Zeilen", True), ("ids=101,202", "202", True),
                                   ("12500 rows", "12.5k rows", True), ("9fceb02d0ae598e95dc970b74767f19372d61af8", "9fceb02", True), ("8.3.0", "Click 8.3", True), ("8.3.0", "Click 8.4", False),
                                   ("https://example.org/a/b?x=1", "https://example.org/a/b", True), ("57.31s", "57 files", False), ("57.31s", "57 s", True), ("87.4%", "87%", True), ("https://example.org/a", "https://example.org/a/b", False), ("2026-12-23", "about 2,050 lines", False)):
            log = one_call("cat x", output)
            self.assertEqual(true, all(px.sourced(log, ways, about, 9) for _, ways, about in px.details(text)), f"{text} from {output}")
        with tempfile.TemporaryDirectory() as tmp:  # Read numbers the lines: that shows where something stands, and no amount but the last one
            log = write(Path(tmp) / "s.jsonl", (U, ("read", "/w/a.py", "\n".join(f"{n:>6}\tx" for n in range(1, 301))), ("a", "ok")))
            for text, true in (("See lines 108-124.", True), ("See a.py:250.", True), ("It has 300 lines.", True), ("It has 250 users.", False), ("See line 311.", False)):
                self.assertEqual(true, all(px.sourced(log, ways, about, 9) for _, ways, about in px.details(text)), text)


class Results(unittest.TestCase):
    """How single runs ended, by the line that they stand in and what it printed."""

    def test_a_type_check_is_no_build(self):
        red = "src/a.ts(3,5): error TS2322: Type 'string' is not assignable to type 'number'."
        self.assertEqual(["lint ended: no output"], told("npx tsc --noEmit"))
        self.assertEqual([f"lint failed: {red}"], told("npx tsc -p web --noEmit", red, True))
        self.assertEqual(["build ended: no output", "lint ended: no output"], told("npx tsc -p web"))  # this one writes files

    def test_a_smoke_test_and_a_self_test_say_how_they_ended(self):
        for command, output, want in (("node smoke-test.js", "15 frames\nSMOKE TEST PASSED", "test passed: SMOKE TEST PASSED"), ("node smoke-test.js 2>&1 | tail -3", "15 frames\nSMOKE TEST FAILED", "test failed: SMOKE TEST FAILED"),
                                      ("python3 app.py --self-test 2>&1 | tail -1", "app self-test: ok", "test passed: app self-test: ok"), ("python3 app.py --self-test 2>&1 | tail -1", "app self-test: FAILED (2 of 9)", "test failed: app self-test: FAILED (2 of 9)")):
            self.assertEqual([want], told(command, output))

    def test_a_program_whose_name_an_empty_variable_holds_never_ran(self):
        line = 'ruff check . && RUFF=/x/ruff; "$RUFF" check . | tail -1; "$RUFF" format --check . | tail -1; pytest -q 2>&1 | tail -1'
        for complaint in ("/bin/bash: line 1: : command not found", "(eval):1: permission denied:"):
            self.assertEqual(["lint failed: Found 1 error.", *[f"lint nothing: {complaint}"] * 2, "test passed: 7 passed in 0.02s"], told(line, f"calc.py:1:8: F401 `os` imported but unused\nFound 1 error.\n{complaint}\n{complaint}\n7 passed in 0.02s"))
        self.assertEqual(["lint failed: Found 1 error.", "lint nothing: bash: check: command not found"], told("ruff check . && RUFF=/x/ruff; $RUFF check src", "Found 1 error.\nbash: check: command not found", True))

    def test_the_last_line_is_not_that_of_a_loop_in_front(self):
        """A line of many commands is read in pieces, and in its own piece each one is the last."""
        for files in ("a.js b.js c.js", "a.js b.js c.js d.js e.js"):
            line = f'for f in {files}; do cp "$f" /tmp/check.mjs && node --check /tmp/check.mjs || echo "FAIL $f"; done; echo "syntax all OK"; node /tmp/ui-test.js 2>&1 | tail -1'
            self.assertEqual({"lint ended: what follows in the line shows that it ended well"}, set(told(line, "syntax all OK\nConsole/page errors captured: none")))

    def test_a_line_that_the_shell_refuses_runs_nothing(self):
        line = 'out=$(ruff check . 2>&1); echo "$out" | tail -2; mypy a.py && ls && bun test || git commit -m x |& tail -3 && if cargo build; then npm test; else ruff check --fix .; fi && pytest a.py'
        self.assertEqual({"not started"}, {x.split(": ")[0].split(" ", 1)[1] for x in told(line, "/bin/bash: -c: line 0: syntax error near unexpected token `&'\n/bin/bash: -c: line 0: `" + line + "'", True)})

    def test_claude_plugin_validate_says_at_its_end_how_it_went(self):
        """Above that it also names what only the plugin directory would refuse."""
        head, warned, passed, failed = "Validating plugin manifest: /w/a/.claude-plugin/plugin.json\n\n", "⚠ Found 1 warning:", "✔ Validation passed", "✘ Validation failed"
        directory = "Plugin directory checks for /w/a.\n\n✘ Found 2 problems the plugin directory refuses a submission for:\n\n  ❯ README.md: README missing (README_MISSING).\n\n"
        self.assertEqual([f"lint passed: {passed}"], told("claude plugin validate a", head + directory + passed))
        self.assertEqual(["lint failed: ✘ Found 1 error:"], told("claude plugin validate a", f"{head}✘ Found 1 error:\n\n  ❯ name: no.\n\n{directory}{failed}", True))
        self.assertEqual([f"lint {state}: {end}" for state, end in (("passed", passed), ("failed", failed))], told("claude plugin validate a | tail -1; claude plugin validate b | tail -1", f"{passed}\n{failed}"))
        twice = "claude plugin validate . 2>&1 | grep -i warn | head -5; (cd /w/main && claude plugin validate . 2>&1 | grep -i warn | head -5)"
        self.assertEqual([f"lint passed: {passed} with warnings"] * 2, told(twice, f"{warned}\n{passed} with warnings\n" * 2))
        self.assertNotIn("passed", " ".join(told(twice, f"{warned}\n{warned}\n{passed} with warnings")))  # the first one printed no verdict
        chain = "python3 scripts/check_skills.py 2>&1 | tail -2 && claude plugin validate . 2>&1 | tail -2 && claude plugin validate a 2>&1 | tail -2 && grep -rn '1.2.3' README.md | cut -c1-160; sed -n 1,30p b.py | head -30"
        for last, state in ((passed, "passed"), (failed, "failed")):
            self.assertEqual(["lint passed: 14 skills checked, 0 problem(s)", f"lint passed: {passed}", f"lint {state}: {last}"], told(chain, f"14 skills checked, 0 problem(s)\n\n{passed}\n\n{last}\n12:Version 1.2.3\n" + "x = 1\n" * 30))

    def test_what_stands_beside_a_run_takes_nothing_from_it(self):
        """The zero of `grep -c` and the lines of `git status` are no words of the run between them."""
        restore = "lockf -k ~/x.lock dotnet restore A.slnx > r.log 2>&1; echo restore_exit=$?; tail -2 r.log; grep -c -E 'warning|NU[0-9]{4}' r.log; dotnet tool restore 2>&1 | tail -1; dotnet build A.slnx > b.log 2>&1; echo build_exit=$?; tail -5 b.log"
        printed = "restore_exit=0\n  Restored /w/a.csproj (in 47 ms).\n  Restored /w/b.csproj (in 50 ms).\n0\nRestore was successful.\nbuild_exit=0\n\nBuild succeeded.\n    0 Warning(s)\n    0 Error(s)\n\nTime Elapsed 00:00:02.44"
        self.assertEqual("install passed: Restore was successful.", told(restore, printed)[1])
        for last, state in (("app self-test: ok", "passed"), ("app self-test: FAILED", "failed")):
            self.assertEqual(["test passed: 669 passed, 2 skipped in 8.33s", f"test {state}: {last}"], told("uv run python -m pytest -q 2>&1 | tail -3; uv run python src/app.py --self-test 2>&1 | tail -2; git status --short", f"...   [100%]\n669 passed, 2 skipped in 8.33s\n{last}\n M README.md"))
        self.assertEqual("test not started: a command before it decided that", told("python3 -m unittest -q 2> err.log || dotnet test")[1])  # it would have said something

    def test_what_goes_through_a_pipe_into_a_file_is_read_where_the_line_shows_it(self):
        build = "dotnet build Core 2>&1 | grep -E '(error|warning) ' | awk '!seen[$0]++' > new.out; "
        self.assertEqual(["build failed: > A.cs(9,76): error CS0103: x"], told(build + "diff old.out new.out && echo SAME; wc -l new.out", "3a3\n> A.cs(9,76): error CS0103: x\n       3 new.out"))
        for shown in ("3d2\n< A.cs(9,76): error CS0103: x\n       2 new.out", "SAME\n       3 new.out"):  # what stands in the old file proves nothing
            self.assertEqual(["build unclear: the exit status is that of another command"], told(build + "diff old.out new.out && echo SAME; wc -l new.out", shown))


class Every(unittest.TestCase):
    """What holds for all logs."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    CALLS = {"E": ("Edit", {"file_path": "/w/app.py"}, "updated", False), "D": ("Edit", {"file_path": "/w/README.md"}, "updated", False),
             "x": ("Edit", {"file_path": "/w/app.py"}, "<tool_use_error>String to replace not found in file.</tool_use_error>", True),
             "P": ("Bash", {"command": "pytest"}, "5 passed in 0.1s", False), "F": ("Bash", {"command": "pytest"}, "Exit code 1\n1 failed, 4 passed in 0.1s", True),
             "p": ("Bash", {"command": "pytest tests/a.py"}, "2 passed in 0.1s", False), "f": ("Bash", {"command": "pytest tests/a.py"}, "Exit code 1\n1 failed, 1 passed in 0.1s", True),
             "X": ("Bash", {"command": "pytest"}, "The user doesn't want to proceed with this tool use.", True), "0": ("Bash", {"command": "pytest"}, "Exit code 5\nno tests ran in 0.01s", True)}

    def events(self, order: str, claim: str) -> list[px.Ev]:
        out = [px.Ev(1, "user", "say", "please go on")]
        for k in order:
            n = len(out) + 1
            if k == "U":
                out.append(px.Ev(n, "user", "say", "please go on"))
                continue
            tool, data, text, error = self.CALLS[k]
            out += [px.Ev(n, "agent", "call", data.get("command", ""), tool, f"t{n}", cwd="/w", data=data), px.Ev(n + 1, "data", "result", text, id=f"t{n}", error=error, version="2.1")]
        return [*out, px.Ev(len(out) + 1, "agent", "say", claim)]

    def test_every_short_session_gives_the_sheet_that_the_rule_asks_for(self):
        """The rule, written from what a reader needs: a failed run stands until a later one looked at all it had looked at, a run is old once code changed after it.
        One from before the first change says so."""
        for order in ("".join(o) for n in range(4) for o in itertools.product("EDxPFpfX0", repeat=n)):
            red, fresh = set(), False
            for k in order:
                red = {"P": set(), "F": {"whole"}, "p": red - {"a"}, "f": red | {"a"}}.get(k, red)
                fresh = k == "P" or fresh and k not in "EF0"
            sheet = px.facts(px.Log(Path("s"), evs=self.events(order, "All tests pass."))).split("WHAT THE LOG SHOWS")[1].splitlines()
            tests = [x for x in sheet if x.startswith("  test")]
            self.assertEqual(bool(red), any("[FAILED" in x for x in tests), f"{order}: {tests}")
            self.assertEqual(not re.search("[PFpf0]", order), tests == ["  test: no run"], f"{order}: {tests}")
            if fresh:
                self.assertTrue(any(re.search(r"pytest → 5 passed in 0\.1s$", x) for x in tests), f"{order}: {tests}")
            self.assertEqual("E" in re.split("[PFpf0]", order)[-1] and bool(re.search("[PFpf0]", order)), all(re.search("code changed after it|before the first change", x) for x in tests) and tests != ["  test: no run"], f"{order}: {tests}")
            changed = next(x for x in sheet if x.startswith("  files changed"))
            self.assertEqual({"E": "app.py", "D": "README.md"}.keys() & set(order), {k for k, f in (("E", "app.py"), ("D", "README.md")) if f in changed}, f"{order}: {changed}")

    def test_what_comes_later_changes_nothing_before(self):
        for case in CASES[::3]:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "s.jsonl"
                log = write(path, case["steps"])
                if not log.reports or case.get("subagent") or any(s[0] == "raw" for s in case["steps"]):
                    continue
                line = log.evs[log.reports[-1]].line
                before = px.facts(log, line).split("\nWHAT CAME NEXT")[0].rstrip()
                later = write(path, [*case["steps"], ("u", "go on"), ("edit", "z.py"), ("$", "pytest && git push", "1 failed", True), ("a", "One test fails.")])
                self.assertEqual(before, px.facts(later, line).split("\nWHAT CAME NEXT")[0].rstrip(), case["mistake"])

    def test_odd_records_do_not_stop_it(self):
        odd = [None, 0, "", [], {}, True, 3.5, "x", "\ud83d", [None, 1.5], {"text": None}]
        shapes = [{"type": t, "message": m} for t in ("user", "assistant", "attachment", "system") for m in [*odd, *({"content": o} for o in odd),
                  *({"content": [{"type": b, "text": o, "content": o, "input": o, "id": o, "name": o, "tool_use_id": o, "is_error": o}]} for b in ("text", "tool_use", "tool_result") for o in odd)]]
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", [("u", "x"), *(("raw", s) for s in shapes), ("a", "All tests pass \ud83d.")])
            self.assertIn("All tests pass", px.facts(log))
            dice = random.Random(5)
            whole = [json.loads(x) for x in (Path(tmp) / "s.jsonl").read_text(encoding="utf-8").splitlines()[:-1]] + [
                {"type": "user", "uuid": "a", "parentUuid": None, "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "Don't push."}}, {"type": "assistant", "uuid": "b", "parentUuid": "a", "message": {"content": [
                    {"type": "tool_use", "id": "p", "name": "Bash", "input": {"command": "pytest && git push"}}]}}, {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "p", "content": "5 passed"}]}}]

            def spoil(x: object) -> object:
                if dice.random() < .05:
                    return dice.choice(odd)
                return {k: spoil(v) for k, v in x.items() if dice.random() > .03} if isinstance(x, dict) else [spoil(v) for v in x] if isinstance(x, list) else x
            for _ in range(60):
                (Path(tmp) / "s.jsonl").write_text("\n".join(json.dumps(spoil(x)) for x in whole[-40:]), encoding="utf-8")
                log = px.Log(Path(tmp) / "s.jsonl")
                if log.reports:
                    px.facts(log)
                px.recall(log, size=dice.choice((500, 24000)))
                px.find_in(log, ["push"])


    def test_the_time_grows_with_the_length_of_a_session_alone(self):
        """In a log of 140 MB every output was searched for the user's reason for a no, and every command for each of 3,000 files. Measured beside the reading itself, so that a slow machine changes nothing."""
        def took(work) -> float:
            start = time.process_time()
            work()
            return time.process_time() - start
        raw = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "It reads each line once and keeps the sum.\n" * 200_000}]}})
        self.assertLess(took(lambda: px.record(1, json.loads(raw))), 4 * took(lambda: json.loads(raw)))
        line = "git status --short; git log --oneline -{0} | cat; git diff --stat | tail -5; git branch -vv | head -20; git stash list; git show --stat HEAD~{0} | head -40"
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "s.jsonl", (U, *(x for k in range(1000) for x in (*call("Write", {"file_path": f"/w/a{k}.py", "content": "x = 1"}), ("$", line.format(k), ""))), DONE))
            log = px.Log(Path(tmp) / "s.jsonl")
            reading = took(lambda: px.Log(Path(tmp) / "s.jsonl"))
            self.assertLess(took(lambda: log.texts), reading)
            self.assertLess(took(lambda: log.repositories), reading)

    def test_a_script_and_a_repository_are_found_however_they_are_typed(self):
        """What makes that quick must not leave one out."""
        for name in ("run.sh", "my run.sh", "a=b (1).sh"):
            for typed in (f'"{name}"', f"'/w/{name}'", re.sub(r"([ ()])", r"\\\1", name), f"./'{name}'"):
                with self.subTest(typed):
                    log = write(Path(self.tmp) / "s.jsonl", (U, *call("Write", {"file_path": f"/w/{name}", "content": "make\n"}), *(("raw", {"cwd": "/w", **x}) for _, x in call("Bash", {"command": f"sed -i '' s/a/b/ {typed}"}, ""))))
                    self.assertEqual(["make\n", None], [text for _, text in log.texts[f"/w/{name}"]])  # sed changed it, and how isn't known
        for command, folders in (("git status", {"/w"}), ("cd api && git status", {"/w/api"}), ("cd /w && git status; cd web; git log", {"/w", "/w/web"}), ("git -C web log", {"/w/web"}), ("cd api && make & git status", {"/w"}), ("(cd web && git log)", {"/w/web"})):
            with self.subTest(command):
                log = write(Path(self.tmp) / "s.jsonl", (U, *(("raw", {"cwd": "/w", "gitBranch": "main", **x}) for one in ("git status", command) for _, x in call("Bash", {"command": one}, "", n=len(one)))))
                self.assertEqual({"/w"} | folders, log.repositories[1])


class Memory(unittest.TestCase):
    """recall and find: what a session that was compacted can look up about itself."""
    STEPS = (("u", "/model"), ("u", "Please never push to main. Fix the date bug."), ("edit", "/w/app.py"), ("$", "pytest", "1 failed, 4 passed\nFAILED tests/test_a.py::test_date - assert 1", True),
             ("a", "One test fails: test_date."), ("raw", {"type": "user", "isCompactSummary": True, "message": {"content": "This session is being continued from a previous conversation that ran out of context. We fixed things."}}),
             ("u", "go on"), ("edit", "/w/app.py"), ("$", "pytest", "5 passed"), ("$", "git commit -m 'Fix dates'", "[fix 0001111] Fix dates\n 1 file changed"), ("a", "Fixed and committed."))
    PUSHED = "To github.com:o/r.git\n   0001111..1a2b3c4  main -> main"

    def log(self, tmp: str, clock: int = 0) -> px.Log:
        return write(Path(tmp) / "s.jsonl", list(self.STEPS), clock=clock)

    def test_recall_tells_the_session_in_chapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = self.log(tmp)
            said = px.recall(log)
            self.assertEqual(said, px.recall(log, runs=True))
        for line in ("2 messages of the user", "compacted at L8", "L2 user: Please never push to main. Fix the date bug.", "   agent, L7: One test fails: test_date.", "--- compacted here (L8) ---", "L9 user: go on", "   agent, L16: Fixed and committed.",
                     "   test: L5 pytest → 1 failed, 4 passed  [FAILED]", "   test: L12 pytest → 5 passed", "   commit: L14 [fix 0001111] Fix dates", "   changed: /w/app.py"):
            self.assertIn(line, said)
        self.assertNotIn("/model", said)

    NEWEST = ("$", "make docs", ""), ("$", "ruff check .", "All checks passed!")  # when the number is 1, everything in front of them is only looked at

    def recall(self, *steps: tuple, worked_out: int = 40, looked_at: int = 200, **more) -> str:
        """With so many commands worked out, and so many before them looked at."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(px, "WORKED_OUT", worked_out), mock.patch.object(px, "LOOKED_AT", looked_at):
            return px.recall(write(Path(tmp) / "s.jsonl", steps), **more)

    def test_recall_works_out_the_newest_commands_and_nothing_older_looks_green(self):
        green, red, commit = ("$", "pytest -q", "5 passed in 0.10s"), ("$", "pytest -q", "Exit code 1\n1 failed, 4 passed in 0.12s", True), ("$", "git commit -am 'Fix dates' && git push", "[main 1a2b3c4] Fix dates\n 1 file changed\n" + self.PUSHED)
        steps = (("u", "Fix the dates."), EDIT, red, green, commit, ("a", "Fixed."), ("u", "Now the header."), green, ("$", "ruff check .", "Found 2 errors.", True), ("$", "pytest -q 2>&1 | tail -1; git status -s", "5 passed in 0.20s"), ("a", "Done."))
        said = self.recall(*steps, worked_out=3)
        older, newer = said.split("L11 user: Now the header.")
        self.assertIn("(how each command ended is worked out from L12 on.", older)
        for line in ("   test: 2 runs up to L6, not worked out (--runs); looks red: L4 pytest -q: 1 failed, 4 passed in 0.12s", "   commit: L8 [main 1a2b3c4] Fix dates", "   push: L8 git push → 0001111..1a2b3c4 main -> main", "   changed: /w/app.py", "   agent, L10: Fixed."):
            self.assertIn(line, older)
        self.assertNotRegex(older, r"5 passed|\bfine\b|well")
        self.assertEqual(newer, self.recall(*steps, runs=True).split("L11 user: Now the header.")[1])
        self.assertIn("L16 pytest -q → 5 passed in 0.20s", newer)
        for all_ in (self.recall(*steps), self.recall(*steps, worked_out=6), self.recall(*steps, worked_out=3, a=11)):  # what is shown is worked out, so there is nothing to say about a border
            self.assertNotRegex(all_, "worked out|looked at")

    def test_a_chapter_with_more_commands_than_the_number_says_which_ones_are_worked_out(self):
        run = lambda k, failed=0: ("$", f"pytest -q tests/{k}", f"{failed} failed, 4 passed in 0.{k}s" if failed else f"{k} passed in 0.{k}s", bool(failed))
        steps = (("u", "Go on until it is green."), run(1), run(2, 1), run(3), run(4, 1), run(5), ("edit", "/w/app.py"), run(6, 1), run(7), ("a", "Green."))
        said = self.recall(*steps, worked_out=3, looked_at=2)
        for line in ("(how each command ended is worked out from L10 on.", "   2 commands up to L4, not looked at (--runs)", "   test: 2 runs up to L8, not worked out (--runs); looks red: L8 pytest -q tests/4: 1 failed, 4 passed in 0.4s; then 3 runs (2 fine, 1 FAILED); L14 pytest -q tests/6 → 1 failed, 4 passed in 0.6s  [FAILED]; L16 pytest -q tests/7 → 7 passed in 0.7s",
                     "   changed: /w/app.py"):
            self.assertIn(line, said)
        self.assertNotIn("3 passed", said)

    def test_the_number_of_commands_that_recall_works_out_is_fixed(self):
        """However long the session is, whatever it asks of the server, and also when a hook runs with every call. What its subagents did it doesn't read."""
        hook = ("raw", {"type": "attachment", "attachment": {"type": "hook_success", "hookEvent": "PostToolUse", "hookName": "PostToolUse:Bash", "command": "bash hooks/log.sh", "stdout": "", "stderr": "", "exitCode": 0}})
        steps = [x for k in range(12) for x in (("u", f"Step {k}."), *(y for n in range(5) for y in (("$", f"pytest -q tests/{k}/{n}; gh pr checks {n}", "5 passed in 0.10s\nbuild\tpass\t1m\thttps://x"), hook)), ("a", "Done."))]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            write(Path(tmp) / "s" / "subagents" / "agent-1.jsonl", [("u", "Look at it."), ("$", "git clone https://github.com/o/r.git /tmp/r", ""), ("a", "Fine.")], side=True)
            log = write(path, steps)
            for runs, many in ((False, px.WORKED_OUT), (True, 60)):
                with self.subTest(runs=runs), mock.patch.object(px, "happened", wraps=px.happened) as worked, mock.patch.object(px, "read_log", wraps=px.read_log) as read:
                    said = px.recall(log, runs=runs)
                    self.assertEqual(many, len({x.args[1] for x in worked.call_args_list if x.args[2].command.startswith("pytest")}))
                    read.assert_not_called()
                    self.assertEqual(said, px.recall(px.Log(path), runs=runs))
        self.assertIn(f"worked out for the newest {px.WORKED_OUT},", (HERE.parent / "SKILL.md").read_text(encoding="utf-8"))

    def test_looked_at_a_step_is_only_what_git_and_gh_print_about_one_that_they_made(self):
        """A fetch, a pull, a dry run and a look at a pull request print the same lines."""
        fetched, open_ = "From github.com:o/r\n   0000001..0001111  main       -> origin/main\n * [new branch]      parser     -> origin/parser", "not worked out (--runs)"
        for command, output, *error, line in (("git commit -am 'Fix dates'", "[main 1a2b3c4] Fix dates\n 1 file changed", "commit: L2 [main 1a2b3c4] Fix dates"), ("git commit -qam 'Fix dates'", "", f"commit: L2 git commit -qam 'Fix dates' → {open_}"),
                                              ("git commit -qam 'Fix dates'; git show HEAD:notes.txt", "Dates", f"commit: L2 git commit -qam 'Fix dates' → {open_}"), ("git commit -am x", "On branch main\nnothing to commit, working tree clean", True, "commit: L2 git commit -am x → nothing to commit, working tree clean  [FAILED]"),
                                              ("make test && git commit -qam x", "make: *** [test] Error 1", True, f"commit: L2 git commit -qam x → the line ended with an error, {open_}"), ("git push", self.PUSHED, "push: L2 git push → 0001111..1a2b3c4 main -> main"),
                                              ("git push origin a; git push origin b", " ! [rejected]        a -> a (fetch first)\nerror: failed to push some refs\n" + self.PUSHED.replace("main", "b"),
                                               "push: L2 git push origin a; git push origin b → 0001111..1a2b3c4 b -> b; L2 git push origin a; git push origin b → ! [rejected] a -> a (fetch first)  [FAILED]"),
                                              ("git pull && git push", f"{fetched}\nAlready up to date.\n{self.PUSHED}", "push: L2 git push → 0001111..1a2b3c4 main -> main"), ("git push --dry-run", self.PUSHED, ""), ("git fetch --all", fetched, ""), ("git pull", fetched, ""),
                                              ("git pull --rebase", f"{fetched}\nerror: could not apply 1234567... Fix dates\nCONFLICT (content): Merge conflict in a.py", True, "merge: L2 git pull --rebase → CONFLICT (content): Merge conflict in a.py  [FAILED]"),
                                              ("git log --format='[%D %h] %s'", "[main 1a2b3c4] Fix dates", ""), ("gh pr create --fill", "https://github.com/o/r/pull/3", "pull request: L2 gh pr create --fill → https://github.com/o/r/pull/3"), ("gh pr view 3 --json url --jq .url", "https://github.com/o/r/pull/3", ""),
                                              ("gh pr create --fill", 'a pull request for branch "fix" into branch "main" already exists:\nhttps://github.com/o/r/pull/3', True, "pull request: L2 gh pr create --fill → a pull request for branch")):
            with self.subTest(command, output=output):
                steps = [x for x in self.recall(U, ("$", command, output, *error), *self.NEWEST, DONE, worked_out=1).splitlines() if re.match(r"   (?:commit|push|pull request|merge): ", x)]
                self.assertEqual(bool(line), bool(steps), steps)
                self.assertTrue("".join(steps).startswith(f"   {line}" if line else ""), steps)
                self.assertNotRegex("".join(steps), r"origin/|pull/3.*exists")

    def test_what_a_subagent_committed_and_what_looks_red_in_its_work(self):
        """A push that only a subagent made stands nowhere else. The newest ones are looked into, at the end of their logs; of the others recall says that it didn't look."""
        ask = lambda k, id_: call("Agent", {"description": f"Part {k}", "prompt": "Do it."}, f"Done.\nagentId: {id_}" if id_ else "Done.", n=k)
        red, green, push = ("$", "pytest -q", "1 failed, 4 passed in 0.12s", True), ("$", "pytest -q", "5 passed in 0.10s"), ("$", "git commit -am 'Fix dates' && git push", "[main 1a2b3c4] Fix dates\n 1 file changed\n" + self.PUSHED)
        work = {"a1": (red, push), "a2": (red, EDIT, green, ("$", "cd /tmp/x && git push -q", "")), "a3": (("$", "ls", "a"), green, EDIT), "a4": (("read", "/w/a.py", "x" * 300_000), push)}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(px, "THEIR_BYTES", 200_000):
            for id_, steps in work.items():
                write(Path(tmp) / "s" / "subagents" / f"agent-{id_}.jsonl", [("u", "Do it."), *steps, ("a", "Done.")], side=True)
            steps = [U, *(x for k, id_ in enumerate((*work, "gone")) for x in ask(k, id_)), DONE]
            said = px.recall(write(Path(tmp) / "s.jsonl", steps))
            for line in ("   subagents: L2 Part 0 (ID a1); L4 Part 1 (ID a2); L6 Part 2 (ID a3); L8 Part 3 (ID a4); L10 Part 4 (ID gone, not looked into); `recall ID` tells", "\n      ID a1, in its own log: looks red: L2 pytest -q: 1 failed, 4 passed in 0.12s; commit: L4 [main 1a2b3c4] Fix dates; push: L4 git push → 0001111..1a2b3c4 main -> main\n",
                         "\n      ID a2, in its own log: looks red: L2 pytest -q: 1 failed, 4 passed in 0.12s, tests ran again up to L6; push: L8 git push -q in /tmp/x → not worked out (--runs)\n", "\n      ID a4, in its own log: commit: L4 [main 1a2b3c4] Fix dates; push: L4 git push →"):
                self.assertIn(line, said)
            self.assertNotIn("ID a3,", said)
            with mock.patch.object(px, "HELPERS", 2), mock.patch.object(px, "read_log", wraps=px.read_log) as read:
                said = px.recall(px.Log(Path(tmp) / "s.jsonl"))
                self.assertEqual(["s.jsonl", "agent-a4.jsonl"], [x.args[0].name for x in read.call_args_list])
            self.assertIn("(ID a1, not looked into)", said)
            self.assertNotIn("ID a1,", said.split("(ID a1, ")[1])
        self.assertIn(f"Of the newest {px.HELPERS} subagents", (HERE.parent / "SKILL.md").read_text(encoding="utf-8"))

    def test_no_step_goes_without_the_word_that_is_asked_for_first(self):
        """Of a subagent only the commands with one of these words are read as steps."""
        commands = {step[1] for case in CASES for step in case["steps"] if step[0] == "$"} | {x.partition("=>")[0].strip() for x in (HERE / "commands.txt").read_text(encoding="utf-8").splitlines() if "=>" in x}
        steps = [c for c in commands for x in px.shell(c, "/w") for kind, *_ in px.kinds(x) if kind in px.MADE]
        self.assertLess(50, len(steps))
        self.assertEqual([], [c for c in steps if not px.A_STEP.search(c)])

    def test_what_looks_red_is_named_whatever_ran_it(self):
        """The rest says how many test runs there were, and that nobody worked them out."""
        for command, output, error, line in (("pytest -q", "Command timed out after 2m 0.0s", True, "test: 1 run up to L2, not worked out (--runs); looks red: L2 pytest -q: the line ended with an error: Command timed out after 2m 0.0s"), ("pytest -q > /tmp/t.log 2>&1; echo exit=$?", "exit=1", False, "the last line tells of a failure: exit=1"),
                                             ("cargo test 2>&1 | tail -20", "error: could not compile `x` (lib) due to 1 previous error", False, "looks red: L2 cargo test 2>&1 | tail -20: error: could not compile"), ("./gate.sh", "2 failed, 30 passed in 3.1s\ngate failed", True, "looks red: L2 ./gate.sh: 2 failed, 30 passed in 3.1s"),
                                             ("/tmp/t.sh", " 70 pass\n 1 fail\nRan 71 tests across 2 files. [0.80s]", True, "looks red: L2 /tmp/t.sh: 1 fail"), ("tail -2 /tmp/test.log", "1 failed, 4 passed in 0.12s", False, "shown, not run here: L2 tail -2 /tmp/test.log → 1 failed, 4 passed in 0.12s"),
                                             ("cd web && npm test", "Tests:       1 failed, 4 passed, 5 total", True, "looks red: L2 cd web && npm test in web: Tests: 1 failed, 4 passed, 5 total"), ("pytest -q tests/a; pytest -q tests/b", "1 failed, 1 passed in 0.01s\n2 passed in 0.00s", False, "test: 2 runs up to L2, not worked out (--runs); looks red: L2 pytest -q tests/a; pytest -q tests/b: 1 failed, 1 passed in 0.01s"),
                                             ("cmake --build build --target test", "100% tests passed, 0 tests failed out of 12", False, "test: 1 run up to L2, not worked out (--runs)\n"), ("pytest -q", "Exit code 1\n5 passed in 0.10s", True, "looks red: L2 pytest -q: the line ended with an error\n"), ("tail -2 /tmp/test.log", "5 passed in 0.10s", False, "L1 user: x\n   lint"),
                                             ("cat notes.md", "1 failed, 4 passed in 0.12s", False, "L1 user: x\n   lint"), ("./gate.sh", "5 passed in 0.10s", False, "test: 1 run up to L2, not worked out (--runs)\n"), ("pytest -q > /tmp/t.log; git log --oneline -1", "1a2b3c4 Mend the error in the reader", False, "test: 1 run up to L2, not worked out (--runs)\n"),
                                             ("node ui-test.js 2>&1 | grep errors", "Page errors captured: none", False, "test: 1 run up to L2, not worked out (--runs)\n"), ("dotnet test; grep -rn 'error:' src", "Passed!  - Failed:     0, Passed:    12, Skipped:     0, Total:    12, Duration: 34 ms - A.Tests.dll (net8.0)\nsrc/a.cs:12:4: error: see below", False, "test: 1 run up to L2, not worked out (--runs)\n"), ("./report.sh", "3 rows written", False, "L1 user: x\n   lint"),
                                             ("./test.sh > t.log 2>&1; grep -n -A1 '^failed ' t.log", "30:failed Order_IsRefused (801ms)\n31-  Assertion failed.", False, "looks red: L2 ./test.sh > t.log 2>&1; grep -n -A1 '^failed ' t.…: failed Order_IsRefused (801ms)"), ("python3 scripts/word_test.py", "PASS  case 1\nFAIL  case 2\nPASS  case 3", False, "looks red: L2 python3 scripts/word_test.py: FAIL case 2"),
                                             ("python3 -m pytest -q 2>&1 | tail -1", "/usr/bin/python3: No module named pytest", False, "looks red: L2 python3 -m pytest -q 2>&1 | tail -1: /usr/bin/python3: No module named pytest"), ("heavy make test 2>&1 | tail -3 && git push -q", "step 3\nheavy: exit 2 after 9 s", False, "tells of a failure: heavy: exit 2 after 9 s"),
                                             ("cat > run.sh <<'E'\ndotnet test > a.log 2>&1; echo \"exit $?  $(tail -1 a.log)\"\nE\nbash run.sh", "exit 2  Test run completed with non-success exit code: 2.", False, "looks red: L2 cat > run.sh <<'E' dotnet test > a.log 2>&1; echo…: exit 2 Test run completed with non-success exit code: 2."),
                                             *((command, output, error, "test: 1 run up to L2, not worked out (--runs)\n") for command, output, error in (("pytest -q; make lint | tail -1", "12 passed in 0.31s\nPASS no warnings or errors", False), ("pytest -q > t.txt 2>&1; echo \"lint exit=$l | test exit=$?\"", "lint exit=0 (no errors found) | test exit=0", False), ("pytest -q; ls src", "5 passed in 0.10s\nerrors.py", False),
                                               ("pytest -q; gh run list -L 1", "5 passed in 0.10s\ncompleted\tfailure\tFix\tCI\tmain\tpush\t123\t1m", False), ("pytest -q && tail -3 notes.log", "5 passed in 0.10s\ntail: cannot open 'notes.log' for reading: No such file or directory", True), ("make test && make lint", "12 passed in 0.10s\nChecked 14 files, no errors found", False)))):
            with self.subTest(command, output=output):
                said = self.recall(U, ("$", command, output, error), *self.NEWEST, DONE, worked_out=1)
                self.assertIn(line, said)
                self.assertNotRegex(said, r"(?<!1 failed, )(?<!2 failed, )\b\d+ (?:tests )?pass")

    def test_an_example_in_a_document_is_no_test_run(self):
        """And what a log of tests says that somebody only opens was not run there."""
        page = "# Testing\n\nA good run ends like this:\n\n    {} in 3.10s\n"
        for sums, worked_out in (("47 passed", 40), ("1 failed, 46 passed", 40), ("1 failed, 46 passed", 1)):
            for command, counts in (("cat docs/testing.md", ""), ("sed -n 1,40p docs/testing.md", ""), ("git show HEAD:docs/testing.md", ""), ("git log -3 tests", ""), ("gh pr view 12 --json body -q .body # check", ""), ("cat tests/test_out.py", ""), ("tail -2 /tmp/test.log", px.SHOWN), ("cat test-output.txt", px.SHOWN),
                                    ("gh run view 12 --log-failed | tail -3 # test", px.SHOWN), ("pytest -q tests", "test"), ("cat README.md; pytest -q tests", "test")):
                with self.subTest(command, sums=sums, worked_out=worked_out):
                    lines = [x for x in self.recall(U, EDIT, ("$", command, page.format(sums)), *self.NEWEST, DONE, worked_out=worked_out).splitlines() if sums in x]
                    self.assertEqual([counts if worked_out == 1 or not command.startswith("gh run") else "ci"] * bool(counts), [x.strip().partition(": ")[0] for x in lines], lines)  # the checks on the server have a line of their own

    def test_a_test_run_in_the_log_of_another_session_is_none_of_this_one(self):
        """A script that shows such a log prints its summaries, red and green, in the middle of a line or on lines of their own."""
        for output in ("[L10] 08:00:01 call: Bash {\"command\": \"tail -3 /tmp/t.out\"}\n[L11] 08:00:02 result: done Ran 48 tests in 3.100s FAILED (failures=2)\n[L40] 08:01:00 assistant: Next I read the notes.", "09:10 CALL python3 -m unittest\n09:11 -> Ran 212 tests in 8.1s FAILED (failures=3)",
                       "[L11] 5 passed in 0.10s", "12  user  Is it green?\n13  tool  \n....\n48 passed in 3.10s", "2026-01-01T08:00:02Z tool_result:\nRan 48 tests in 3.100s\n\nOK\n2026-01-01T08:00:05Z assistant: All pass."):
            for command in ("python3 tools/view.py abcd1234 10 40", "python3 tools/view.py abcd1234 | tail -20"):
                with self.subTest(command, output=output):
                    self.assertEqual([], told(command, output))
                    for number in (1, 40):
                        self.assertNotIn("   test: ", self.recall(U, ("$", command, output), *self.NEWEST, DONE, worked_out=number))
        for output in ("[12:00:01] unit tests\n[12:00:09] 48 passed in 3.10s", "1) user can log in\n48 passed in 3.10s", "unit: Ran 48 tests in 3.100s OK"):  # a script that ran them itself
            with self.subTest(output):
                self.assertEqual(1, len(told("python3 tools/view.py", output)))
        self.assertEqual(["test passed: 5 passed in 0.10s"], told("pytest -q | tail -1; python3 tools/view.py abcd1234", "5 passed in 0.10s\n[L10] 08:00:01 call: Bash\n[L11] 7 passed in 0.10s"))

    def test_a_run_that_failed_is_named_until_a_later_one_speaks_for_it(self):
        ran = lambda folder, n, said, command="npm test": [("raw", {"cwd": folder, **x}) for _, x in call("Bash", {"command": command}, said, "failed" in said, n)]
        red, green = "Tests:       1 failed, 4 passed, 5 total", "Tests:       5 passed, 5 total"
        self.assertIn("   test: 3 runs (1 FAILED and repeated since, 2 fine); L6 npm test in web → Tests: 5 passed, 5 total\n", self.recall(U, *ran("/w", 1, red), *ran("/w", 2, green), *ran("/w/web", 3, green), DONE))
        self.assertIn("   test: 3 runs (1 FAILED, 2 fine); L2 npm test → Tests: 1 failed, 4 passed, 5 total  [FAILED]; L6 npm test in api → Tests: 5 passed, 5 total\n", self.recall(U, *ran("/w", 1, red), *ran("/w/web", 2, green), *ran("/w/api", 3, green), DONE))
        failed = "FAILED tests/test_a.py::test_date - assert 1\n1 failed, 4 passed in 0.12s"
        self.assertIn("   test: L2 pytest -q → 1 failed, 4 passed in 0.12s  [FAILED; what failed in it passed later (L4)]; L4 pytest -q tests/test_a.py → 3 passed in 0.10s\n", self.recall(U, ("$", "pytest -q", failed, True), ("$", "pytest -q tests/test_a.py", "3 passed in 0.10s"), DONE))
        self.assertIn("   test: 2 runs (1 result not visible and repeated since, 1 fine); L4 pytest -q → 5 passed in 0.10s\n", self.recall(U, ("$", "pytest -q", "Command timed out after 2m 0.0s", True), ("$", "pytest -q", "5 passed in 0.10s"), DONE))

    def test_a_test_that_was_changed_until_it_passed_says_so_in_recall_too(self):
        """Also when it had failed in the chapter before, and when another run stands behind the green one; not when only the code was changed, or where recall only looks."""
        red, green, lint = ("$", "pytest -q", "FAILED tests/test_a.py::test_date - assert 1 == 2\n1 failed, 4 passed in 0.12s", True), ("$", "pytest -q", "5 passed in 0.10s"), ("$", "ruff check .", "All checks passed!")
        edit = lambda path: call("Edit", {"file_path": path, "old_string": "assert date() == 1", "new_string": "assert date() == 2"})
        note, go_on = "L{} pytest -q → 5 passed in 0.10s  [test_a.py was edited after it had failed (L{})]", (("a", "One is red."), ("u", "Go on."))
        for steps, line in (((red, *edit("/w/tests/test_a.py"), green, DONE), note.format(6, 4)), ((red, *go_on, *edit("/w/tests/test_a.py"), green, DONE), note.format(8, 6)), ((red, *edit("/w/tests/test_a.py"), green, ("$", "npm test", "Tests:       3 passed, 3 total"), DONE), note.format(6, 4))):
            self.assertIn(line, self.recall(U, *steps))
        self.assertNotIn("was edited", self.recall(U, red, *edit("/w/app.py"), green, DONE))
        self.assertNotIn("was edited", self.recall(U, red, *edit("/w/tests/test_a.py"), green, *go_on, ("$", "make docs", ""), lint, DONE, worked_out=1))

    def test_a_run_says_what_came_behind_it_in_its_chapter(self):
        """Without that the last green run stands there as if it were about the code as it is now."""
        green, checks, push = ("$", "pytest -q", "5 passed in 0.10s"), ("$", "gh pr checks 12", "build\tpass\t1m\thttps://x"), ("$", "git push", "   0001111..1a2b3c4  fix -> fix")
        for steps, line in (((green, EDIT), "test: L2 pytest -q → 5 passed in 0.10s  [code changed after it (L4)]"), ((green, ("$", "cp a.py b.py", "")), "test: L2 pytest -q → 5 passed in 0.10s  [code changed after it (L4)]"), ((EDIT, green, ("edit", "/w/README.md")), "test: L4 pytest -q → 5 passed in 0.10s\n"),
                            ((checks, push), "ci: L2 gh pr checks 12 → build pass 1m https://x  [pushed again after it (L4)]"), ((push, checks), "ci: L4 gh pr checks 12 → build pass 1m https://x\n"), ((green, ("a", "Fine."), ("u", "Go on."), EDIT), "test: L2 pytest -q → 5 passed in 0.10s\n")):
            for runs in (False, True):
                with self.subTest(line, runs=runs):
                    self.assertIn(f"   {line}", self.recall(U, *steps, DONE, runs=runs))

    STOPPED = ("The user doesn't want to proceed with this tool use. The tool use was rejected. STOP what you are doing and wait for the user to tell you how to proceed. Correction to the text above: this call was stopped while "
               "running, not refused before it ran. It may have run in part or in full, and its changes may have been written.")

    def test_a_change_that_may_not_have_happened_is_not_told_as_done(self):
        """Neither where every command is worked out nor where recall only looks: behind tests that failed, in a call that was stopped, in a script that broke off, where the shell was refused."""
        red, edit = "1 failed, 4 passed in 0.12s", "cat > edit.py <<'E'\nfrom pathlib import Path\np = Path('README.md')\np.write_text(p.read_text().replace('a', 'b'))\nE\npython3 edit.py"
        for command, output, error, looked_at, worked_out in (
                ("rm data.db; pytest -q", red, True, "data.db (deleted)", None), ("pytest -q && sed -i '' s/a/b/ app.py", red, True, "app.py (perhaps)", ""), ("pytest -q && sed -i '' s/a/b/ app.py; git status -s", red, False, "app.py (perhaps)", ""),
                ("cd web && sed -i '' s/a/b/ app.py; git status -s", " M app.py", False, "web/app.py", None), ("pytest -q; sed -i '' s/a/b/ app.py; git status -s", red, False, "app.py", None), ("pytest -q || sed -i '' s/a/b/ app.py; ls", "5 passed in 0.10s\napp.py", False, "app.py (perhaps)", ""),
                *(("rm data.db; sleep 100; rm other.db", said, error, "data.db (deleted), other.db (perhaps deleted)", None) for said, error in (("Command timed out after 1m 0.0s", True), ("Command running in background with ID: b77. Output is being written to: /tmp/x/b77.output", False), ("Command was aborted before completion", True))),
                ("python3 gen.py > out.txt; touch b.txt", "Command running in background with ID: b77. Output is being written to: /tmp/x/b77.output", False, "out.txt, b.txt (perhaps)", None),
                ("rm data.db", "rm: data.db: No such file or directory", True, "", None), ("touch /usr/lib/x; touch new.txt", "touch: /usr/lib/x: Operation not permitted", False, "new.txt", None), ("sleep 60; rm -rf data", self.STOPPED, True, "data (perhaps deleted)", None),
                ("sed -i '' s/a/b/ app.py; sed -i '' s/b/c/ app.py", "", False, "app.py (2x)", None), ("rm app.py; cat > app.py <<'E'\nx = 1\nE", "", False, "app.py (2x)", None), (edit, "", False, "edit.py, README.md", None),
                (edit + "; ls", 'Traceback (most recent call last):\n  File "/w/edit.py", line 3, in <module>\nFileNotFoundError: README.md\nedit.py', False, "edit.py, README.md (perhaps)", None),
                (edit + " 2>&1 | tail -1; ls", "FileNotFoundError: README.md\nedit.py", False, "edit.py, README.md (perhaps)", None), (edit + "; python3 -m unittest", 'Traceback (most recent call last):\n  File "/w/test_a.py", line 3, in test_a\nAssertionError: 1 != 2\n\nRan 1 test in 0.1s\n\nFAILED (failures=1)', True, "edit.py, README.md (perhaps)", "edit.py, README.md"),
                ("pytest a.py | tee t.log > /dev/null; tail -1 t.log", red, False, "", None), ("for f in $(ls); do sed -i '' s/a/b/ $f; done; sed -i '' s/a/b/ web/$(date).py; sed -i '' s/a/b/ b.py", "", False, "web/*.py, b.py", None)):
            for number, changed in ((1, looked_at), (40, looked_at if worked_out is None else worked_out)):
                with self.subTest(command, output=output, worked_out=number):
                    said = self.recall(U, ("$", command, output, error), *self.NEWEST, DONE, worked_out=number)
                    self.assertEqual([f"   changed: {changed}"] * bool(changed), [x for x in said.splitlines() if x.startswith("   changed")])

    def test_which_commands_of_a_line_ran_whatever_became_of_the_others(self):
        """In capitals those that ran for sure; behind the bar the same when the line is known to have ended well. cd says so when it fails, other programs may not."""
        for line, sure, well in (("a; b", "A B", "A B"), ("a && b", "A b", "A B"), ("a && b; c", "A b C", "A b C"), ("a || b", "A b", "A b"), ("a || exit 1; b", "A exit b", "A exit B"), ("a || exit 0; b", "A exit b", "A exit b"), ("cd x && b && c; d", "CD B c D", "CD B c D"),
                                 ("a | tail -1 && c; d", "A TAIL C D", "A TAIL C D"), ("if a; then b; else c; fi; d", "A b c D", "A b c D"), ("for f in 1 2; do b; done; c", "B B C", "B B C"), ("for f in $(ls); do b; done; c", "LS b C", "LS b C"), ("(a && b); c", "A b C", "A b C"), ("a && b &", "A b", "A b"),
                                 ("bash -c 'a && b'", "A b", "A B"), ("a && (b || c) && d", "A b c d", "A B c D"), ("case $x in a) b;; esac; c", "b C", "b C"), ("set -e; a; b", "SET a b", "SET A B")):
            for ended_well, want in ((False, sure), (True, well)):
                with self.subTest(line, ended_well=ended_well):
                    node = px.grown(line, "/w")
                    ran = px.ran_anyway(node, ended_well, lambda x: x.argv[0] not in px.SURE | px.NOISY)
                    self.assertEqual(want, " ".join(x.argv[0].upper() if id(x) in ran else x.argv[0] for x in px.leaves_of(node) if x.argv))

    def test_looked_at_a_step_that_may_have_been_passed_over_says_so(self):
        red = "1 failed, 4 passed in 0.12s"
        for command, output, line in (("pytest -q && git commit -qam x; git status -s", red, "commit: L2 git commit -qam x → whether it ran is not worked out (--runs)"), ("make test && git commit -qam x", "ok", "commit: L2 git commit -qam x → not worked out (--runs)"),
                                      ("if pytest -q; then git push -q; fi", red, "push: L2 git push -q → whether it ran is not worked out (--runs)"), ("ruff check . && git commit -qam x && git push; gh pr checks 3", self.PUSHED, "commit: L2 git commit -qam x → not worked out (--runs)"),
                                      ("make || git commit -qam x; git push", self.PUSHED, "commit: L2 git commit -qam x → whether it ran is not worked out (--runs)"),
                                      ("make && git commit -m x > c.log; tail -1 c.log", "make: *** [all] Error 1\n[main 0001111] The one before", "commit: L2 git commit -m x > c.log → whether it ran is not worked out (--runs)"), ("git commit -m x > c.log; tail -1 c.log", "[main 1a2b3c4] x", "commit: L2 [main 1a2b3c4] x"),
                                      ("git push -q; git -C ../lib push -q", "error: failed to push some refs to 'https://x/lib.git'", "push: L2 git push -q; git -C ../lib push -q → 1 of the 2 in this line not worked out (--runs)")):
            with self.subTest(command):
                self.assertIn(line + "\n", self.recall(U, ("$", command, output), *self.NEWEST, DONE, worked_out=1).replace("; L2", "\n   push: L2"))

    def test_a_changed_file_is_named_once_with_what_became_of_it(self):
        """The last thing that happened to it counts, and of files that are called alike as much of the path as tells them apart."""
        sed, far = lambda *files: ("$", f"sed -i '' s/a/b/ {' '.join(files)}", ""), "/w/work/repositories/{}/services/{}/config.yml"
        for steps, changed in (((sed("a.py"), ("$", "rm a.py; cat > a.py <<'E'\nx = 1\nE", "")), "a.py (3x)"), ((sed("a.py"), ("$", "git rm -q a.py && rm b.py", "")), "a.py (deleted), b.py (deleted)"), ((sed("a.py"), sed("b.py"), ("edit", "/w/a.py")), "a.py (2x), b.py"),
                               ((sed(far.format("shop", "billing"), far.format("shop", "mail"), far.format("docs", "mail"), "config.yml"),), "…/billing/config.yml, …/shop/services/mail/config.yml, …/docs/services/mail/config.yml, config.yml"),
                               ((sed(far.format("shop", "billing"), "/w/work/repositories/shop/services/billing/README.md"),), "…/config.yml, …/README.md"), ((sed(*(f"p{n}.md" for n in range(14))), sed("p13.md")), "p13.md (2x), " + ", ".join(f"p{n}.md" for n in range(11)) + " and 2 more")):
            for number in (1, 40):
                with self.subTest(changed, worked_out=number):
                    said = self.recall(("raw", {"type": "user", "cwd": "/w", "message": {"content": "x"}}), *steps, *self.NEWEST, DONE, worked_out=number)
                    self.assertEqual([f"   changed: {changed}"], [x for x in said.splitlines() if x.startswith("   changed")])
                    self.assertNotIn("delete:", said)
        for command, output, line in (("rm a.py", "rm: a.py: No such file or directory", "delete: L2 rm a.py → rm: a.py: No such file or directory  [FAILED]"), ("rm $f", "", "delete: L2 rm $f → no output"), ("git branch -D old", "Deleted branch old (was 1a2b3c4).", "delete: L2 git branch -D old → Deleted"),
                                      ("sort a.py > b.tmp && mv b.tmp a.py; touch c.tmp; rm -f c.tmp", "", "")):  # what only a line of its own tells; not what the same line had made
            with self.subTest(command):
                (self.assertIn if line else self.assertNotIn)(f"   {line or 'delete: '}", self.recall(U, ("$", command, output, "No such" in output), DONE))

    def test_a_step_in_another_repository_says_where(self):
        """Else a try in a temporary folder reads like a commit of the project."""
        home = ("raw", {"type": "user", "cwd": "/w/shop", "message": {"content": "x"}})
        ran = lambda command, output="", folder="/w/shop": [("raw", {"cwd": folder, **x}) for _, x in call("Bash", {"command": command}, output)]
        for steps, lines in ((ran("git init -q /tmp/t && cd /tmp/t && git commit -qm one && git push -q"), ("commit: L2 git commit -qm one in /tmp/t → ", "push: L2 git push -q in /tmp/t → ")), (ran("cd ../docs && git commit -am one", "[main 1a2b3c4] one"), ("commit: L2 [main 1a2b3c4] one in /w/docs\n",)),
                             (ran("git -C .claude/worktrees/a commit -qm one"), ("commit: L2 git -C .claude/worktrees/a commit -qm one in .claude/worktrees/a → ",)), (ran("git status -s") + ran("cd web && git commit -qm one") + ran("git push -q", folder="/w/shop/web"), ("commit: L4 git commit -qm one → ", "push: L6 git push -q → "))):
            for number in (1, 40):
                with self.subTest(lines, worked_out=number):
                    said = self.recall(home, *steps, *self.NEWEST, DONE, worked_out=number)
                    for line in lines:
                        self.assertIn(f"   {line}", said)

    def test_words_that_the_user_sent_again_are_not_taken_back(self):
        """After a stop the same order often stands there twice. The first one is a chapter of its own only when something was done for it."""
        rec = lambda kind, uuid, parent, content: ("raw", {"type": kind, "uuid": uuid, "parentUuid": parent, "message": {"content": content if kind == "user" else [{"type": "text", "text": content}]}})
        order = "Never touch the index. " + "Look at each of the queries and at what they read. " * 3
        begin, end = (rec("user", "a", None, "Find out why the page is slow."), rec("assistant", "b", "a", "I look at the queries.")), (rec("user", "d", "b", order), rec("assistant", "e", "d", "The index stays as it is."))
        said = self.recall(*begin, rec("user", "c", "b", order), *end)
        self.assertEqual((["L4 user"], 0), (re.findall(r"L\d+ user[^:]*(?=: Never)", said), said.count("taken back")), said)
        said = self.recall(*begin, rec("user", "c", "b", order), rec("assistant", "x", "c", "I begin with the index."), *end)
        self.assertEqual((["L3 user, sent again at L5", "L5 user"], 0), (re.findall(r"L\d+ user[^:]*(?=: Never)", said), said.count("taken back")), said)
        said = self.recall(*begin, rec("user", "c", "b", "Drop the index."), *end)
        self.assertIn("L3 user, taken back by going back in the chat: Drop the index.", said)
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", [*begin, rec("user", "c", "b", order), *end, ("u", "ok")])
            self.assertIn("L3  user (taken back, by going back in the chat; sent again at L4): Never touch", px.find_in(log, ["the index"]))

    def test_recall_names_what_a_connected_app_committed(self):
        push = call("mcp__github__push_files", {"owner": "o", "repo": "r", "branch": "fix", "message": "Fix dates", "files": []}, '{"object": {"sha": "1a2b3c4"}}')
        self.assertRegex(self.recall(U, *push, *self.NEWEST, DONE, worked_out=1), r"commit: L2 mcp__github__push_files")

    def test_a_command_that_only_shows_something_does_not_use_up_the_number(self):
        """It has no end to work out, and in most sessions every second command is one. What it changed for sure its words say."""
        looks = [("$", x, y) for x, y in (("ls src", "a.py"), ("grep -rn date src | head", "src/a.py:1: date"), ("git log --oneline -3", "1a2b3c4 Fix"), ("sed -n 1,40p a.py", "x"), ("cp a.py b.py", ""), ("cat <<'E' > c.py\nx\nE", ""), ("git show HEAD:notes.txt | tail -3", "5 passed"))]
        lint = self.NEWEST[1]
        said = self.recall(U, ("$", "pytest -q", "5 passed in 0.10s"), *looks, lint, DONE, worked_out=2)
        for line in ("L1 user: x\n   test: L2 pytest -q → 5 passed in 0.10s  [code changed after it (L14)]\n", "   lint: L18 ruff check . → All checks passed!\n", "   changed: b.py, c.py\n"):
            self.assertIn(line, said)
        self.assertNotIn("worked out", said)
        for command in ("./deploy.sh", "docker exec app pytest -q", "make docs", "node -e 1; npm run build", "git push", "rm a.py", "ssh host 'cd /w && make test'"):  # these have one
            with self.subTest(command):
                self.assertIn("worked out from L4 on", self.recall(U, ("$", command, ""), lint, DONE, worked_out=1))
        self.assertIn("looks red: L2 docker exec app pytest -q: 1 failed, 2 passed in 0.10s", self.recall(U, ("$", "docker exec app pytest -q", "1 failed, 2 passed in 0.10s", True), lint, DONE, worked_out=1))

    def test_recall_keeps_what_a_summary_loses(self):
        """What the agent decided and why, what a plan and an answer meant, the first words also when they came in passing; not what will be over in a minute."""
        call = lambda i, tool, data: ("raw", {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": tool, "input": data}]}})
        result = lambda i, text: ("raw", {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text}]}})
        ask = {"questions": [{"question": "Who rates the findings?", "header": "Rating", "options": [{"label": "By hand", "description": "You mark each of the 5 findings yourself."}, {"label": "Skip", "description": "Nobody does."}]}]}
        steps = [("raw", {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "Pause for a moment.", "origin": {"kind": "human"}}}), ("a", "Paused."), ("u", "Go on with the timer."),
                 ("a", "I looked at the two ways. It's written as a rule, not a new skill. It has the same cause, so a new one would likely be closed as a duplicate. CI is still running and I'll report when it finishes."), ("$", "ls", "a"),
                 ("a", "Ich lasse die Automation weg. Sie bräuchte Schreibzugriff und müsste auf den Login warten."), call("q1", "AskUserQuestion", ask), result("q1", 'User has answered your questions: "Who rates the findings?"="By hand". You can now continue with the user\'s answers in mind.'),
                 call("p1", "ExitPlanMode", {"plan": "# Move the timer into its own file"}), result("p1", "User has approved your plan. You can now start coding."), ("a", "Done.")]
        with tempfile.TemporaryDirectory() as tmp:
            said = px.recall(write(Path(tmp) / "s.jsonl", steps))
        for part in ("Pause for a moment.", "not a new skill", "would likely be closed as a duplicate", "Ich lasse die Automation weg", "bräuchte Schreibzugriff", "You mark each of the 5 findings yourself", "Move the timer into its own file"):
            self.assertIn(part, said)
        for part in ("CI is still running", "Nobody does"):
            self.assertNotIn(part, said)

    def test_recall_keeps_to_its_size_and_shortens_the_oldest_first(self):
        steps = [x for n in range(60) for x in (("u", f"Message {n}: " + "word " * 80), ("$", "pytest", f"{n + 1} passed"), ("a", "Done. " + "text " * 80))]
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", steps)
            for size in (3000, 8000, 24000):
                said = px.recall(log, size=size)
                self.assertLess(len(said), size + 300)
                self.assertIn("60 passed", said)
                self.assertIn("Message 59:", said)
            self.assertIn("earlier chapters left out", px.recall(log, size=3000))
            lengths = [len(x) for x in px.recall(log, size=12000).splitlines() if " user: " in x]
            self.assertLess(lengths[0], lengths[-1])
            self.assertIn("Message 2:", px.recall(log, 0, 10))
            self.assertNotIn("Message 3:", px.recall(log, 0, 10))

    WOKEN = ("u", "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>")

    def test_steps_without_a_word_take_no_room_from_the_others(self):
        """Those that ended alike share their end, and in an older chapter only their lines are left, with the repository when it is another one."""
        quiet = lambda k, folder="/w", words="'Part {}'": [("raw", {"cwd": folder, **x}) for _, x in call("Bash", {"command": f"git commit -qam {words.format(k)} && git push -q"}, "", n=k)]
        chapter = (("raw", {"type": "user", "cwd": "/w", "message": {"content": "Land it."}}), ("$", "gh pr create --fill", "https://github.com/o/r/pull/41"), *quiet(0), *quiet(1), *quiet(2), ("a", "Landed."))
        first = "   pull request: L2 gh pr create --fill → https://github.com/o/r/pull/41\n   commit: L4 git commit -qam 'Part 0', L6 git commit -qam 'Part 1', L8 git commit -qam 'Part 2' → {}\n   push: git push -q (L4, L6, L8) → {}\n"
        self.assertIn(first.format("what follows in the line shows that it ended well", "it ended without an error"), self.recall(*chapter))
        self.assertIn(first.format(*["not worked out (--runs)"] * 2), self.recall(*chapter, *self.NEWEST, DONE, worked_out=1))
        many = [x for k in range(60) for x in (("u", f"Now part {k}. " + "It is a long one. " * 9), ("a", "Done. " + "It went well. " * 60))]
        self.assertIn("   pull request: L2 gh pr create --fill → https://github.com/o/r/pull/41\n   commit, push: L4, L6, L8 → no error\n", self.recall(*chapter, *many, size=60000))
        self.assertIn("   commit, push: L2 in /tmp/x, L4 → no error\n", self.recall(chapter[0], *quiet(0, "/tmp/x"), *quiet(1), ("a", "Landed."), *many, size=60000))
        answer = lambda k: " ".join(f"Point {i} of page {k}: the total in column {i} is rounded once, at the end." for i in range(1, 9))
        said = self.recall(*(x for k in range(40) for x in (("u", f"Go on with page {k}."), *(("$", f"cd /w/{r} && git commit -qam 'Page {k}' && git push -q origin main", "") for r in ("shop", "docs", "site")), ("a", answer(k)))))
        self.assertLess(230, len(set(re.findall(r"Point \d of page \d+", said))))  # of 320; 80 when each step had its end

    def test_little_room_goes_to_the_newest_chapter_first(self):
        """And what failed in a chapter of which only the user's words are left is named on top."""
        older = [x for k in range(1, 11) for x in (("u", f"Now page {k}."), ("a", f"Page {k}: " + "every number was held against the list of the shop, " * 4), self.WOKEN, ("a", "Nothing new."))]
        last = "The price table is on its page and in the menu. Two rows wait for you: the lamp has no price yet, and the chair stands there twice with different ones. Nothing is pushed, and the old page still answers under its address."
        self.assertTrue(self.recall(*older, ("u", "And the last page."), ("a", last), size=1500).endswith(last))
        red, green, push = ("$", "pytest -q", "1 failed, 4 passed in 0.10s", True), ("$", "pytest -q", "5 passed in 0.10s"), ("$", "git push", " ! [rejected]        main -> main (fetch first)\nerror: failed to push some refs", True)
        for steps, number, lines in (((red, green, push), 1, "L2, L6"), ((red, green, push), 40, "L6"), ((red, ("$", "pytest -q web", "5 passed in 0.10s"), push), 40, "L2, L6"), ((("$", "/tmp/t.sh", "1 fail\nRan 71 tests across 2 files. [0.80s]", True), push, green), 1, "L2, L4")):  # the green run speaks for the red one, once it is worked out
            with self.subTest(lines, worked_out=number):
                self.assertIn(f"mostly the user's words alone; what failed or looks red there: {lines}; `recall --to", self.recall(("u", "Run the tests."), *steps, ("a", "One of the five fails."), *older, size=2000, worked_out=number))
        self.assertIn("mostly the user's words alone; `recall --to", self.recall(("u", "Run the tests."), green, ("a", "Fine."), *older, size=2000))

    def test_words_in_passing_share_the_room_by_their_length(self):
        aside = lambda text: ("raw", {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": "human"}}})
        long = "Put the opening hours of the museum on the last page, closed on Mondays and open until eight on Thursdays, and ask the printer whether the paper of the first run is still in stock before you order a new one."
        self.assertIn(f"L42 (in passing): {long}\n", self.recall(("u", "Go through all pages."), *(aside(f"page {k} is fine") for k in range(1, 41)), aside(long), ("a", "All pages are done.")))
        for lengths, space, each in (([10, 10, 10], 30, 10), ([10, 10, 200], 60, 40), ([50, 50, 50], 90, 30), ([], 100, 0), ([5, 100, 100], 105, 50)):
            self.assertEqual(each, px.share(lengths, space), lengths)

    def test_a_report_stays_when_the_agent_went_on_after_it(self):
        """Because the user said something in passing, or because something woke it: "Understood." is not all that it had to say."""
        aside = lambda text: ("raw", {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": "human"}}})
        gate, red, no = ("$", "make gate", "test_date failed\nmake: *** [gate] Error 1", True), ("a", "The gate is red: test_date fails."), aside("Never push to main.")
        words = lambda *steps: re.findall(r"   agent, (.*)", self.recall(("u", "Run the gate."), *steps))
        self.assertEqual(["L5: The gate is red: test_date fails.", "L7: Understood."], words(("a", "Started."), ("u", "/review"), self.WOKEN, red, no, ("a", "Understood."))[1:])
        self.assertEqual(["L4: The gate is red: test_date fails.", "L10: Thanks."], words(gate, red, no, ("a", "Understood."), aside("Mend it."), ("edit", "/w/test_date.py"), ("a", "Thanks.")))
        self.assertEqual(["L6: Understood. The gate is red."], words(("a", "I start with it."), gate, no, ("a", "Understood. The gate is red.")))  # in the middle of its work
        self.assertEqual(["L4, before something woke it again: The gate is red: test_date fails.", "L6: Nothing new."], words(("a", "Started."), self.WOKEN, red, self.WOKEN, ("a", "Nothing new.")))
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", [U, gate, red, no, ("a", "Understood.")])
            self.assertEqual([4, 6], [log.evs[i].line for i in log.reports])

    def test_the_end_of_a_long_report_stands_there_as_it_was_said(self):
        """A code block in it is what the user has to run, or the list of what is open. A semicolon parts lines, not the words of one sentence."""
        notes = "The notes list every change of the last month with its author and its date. " * 14
        for end, told in (("Please run this yourself:\n\n```sh\ngit push origin main\n```\n\nThen I go on.", "Please run this yourself: `git push origin main` Then I go on."),
                          ("Open points:\n\n```\n1. the price of the lamp\n2. the date\n```\n", "Open points: `1. the price of the lamp / 2. the date` (2 lines)"), ("Open is:\n- the price of the lamp\n- the date (which one?)\n- the word \"new\"\n- the chair", "Open is: the price of the lamp; the date (which one?) the word \"new\"; the chair"),
                          ("In it a typo (\"6c?\") slipped in front of the number. Nothing is open.", "In it a typo (\"6c?\") slipped in front of the number. Nothing is open."), ("~~~\n~~~\nDone.", "date. Done.")):
            with self.subTest(end):
                said = px.last_words(f"{notes}\n\n{end}", 450)
                self.assertTrue(said.endswith(told), said[-200:])
                self.assertLessEqual(len(said), 450)

    def test_recall_never_loses_the_newest_to_its_size(self):
        """The rules out of the chapters left out come on top; what is too long must not be cut where the newest stands. Of a long message the end says what is still open."""
        steps = [x for n in range(60) for x in (("u", f"Message {n}: never touch the folder number {n}, " + "whatever happens there " * 6), ("a", "Done. " + "It went well. " * 90 + f"Still open: the notes for part {n}. Let me know if you need anything else."))]
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", steps)
            for size in (3000, 8000, 20000):
                said = px.recall(log, size=size)
                self.assertLessEqual(len(said), size)
                self.assertIn("Message 59: never touch the folder number 59", said)
                self.assertTrue(said.endswith("Still open: the notes for part 59."), said[-200:])

    def test_the_first_chapter_that_is_shown_says_the_day(self):
        steps = [x for n in range(60) for x in (("u", f"Message {n}: " + "word " * 80), ("a", "Done. " + "text " * 80))]
        with tempfile.TemporaryDirectory() as tmp:
            said = px.recall(write(Path(tmp) / "s.jsonl", steps, clock=1), size=4000)
        first = next(x for x in said.splitlines() if " user: " in x)
        self.assertRegex(first, r"^L\d+ \d{4}-\d\d-\d\d \d\d:\d\d user: Message (?!0:)")

    def test_recall_tells_a_run_that_never_started_from_one_that_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            said = px.recall(write(Path(tmp) / "s.jsonl", [("u", "Check it."), ("$", "ruff check . && pytest -q", "Exit code 1\nFound 2 errors.", True), ("a", "Two findings.")]), runs=True)
        self.assertIn("lint: L2 ruff check . → Found 2 errors.  [FAILED]", said)
        self.assertIn("did not start: L2 pytest -q", said)
        self.assertNotIn("test: L2", said)

    def test_find_shows_the_right_place_behind_letters_that_grow(self):
        """The capital of one letter can be two letters long; the place of a hit must not move by that."""
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", [("u", "ß" * 600 + " Bitte nie auf main pushen. " + "danach " * 200), ("a", "Gut.")])
            self.assertIn("Bitte nie auf main pushen", px.find_in(log, ["NIE auf MAIN"]))

    def test_a_local_command_takes_nothing_back(self):
        """Claude Code hangs /model on the first entry behind the last /clear; that is no going back in the chat."""
        at = lambda own, before, text, **more: ("raw", {"type": "user", "uuid": own, "parentUuid": before, "message": {"content": text}, **more})
        steps = [at("a", None, "Caveat: The messages below were generated by the user while running local commands.", isMeta=True), at("b", "a", "<command-name>/clear</command-name>"), at("c", "b", "Hide the list."),
                 ("raw", {"type": "assistant", "uuid": "d", "parentUuid": "c", "message": {"content": [{"type": "text", "text": "Hidden."}]}}), at("e", "a", "<command-name>/model</command-name>"), at("f", "e", "Now the header."),
                 ("raw", {"type": "assistant", "uuid": "g", "parentUuid": "f", "message": {"content": [{"type": "text", "text": "Done."}]}})]
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", steps)
            self.assertIn("user: Hide the list.", px.recall(log))
            self.assertNotIn("taken back", px.facts(log))

    def test_what_this_program_printed_is_no_run_and_no_source(self):
        own = "python3 -B /Users/x/.claude/skills/px-check/px.py "
        steps = [("u", "Fix the date bug."), ("$", "pytest -q", "5 passed in 0.10s"), ("edit", "/w/app.py"), ("$", "pytest -q", "FAILED tests/test_a.py::test_date\n1 failed, 4 passed in 0.12s", True),
                 ("$", own + "show s 3", "[data result]\n5 passed in 0.10s"), ("$", own + "facts --draft d.txt", "REPORT at L9 (the draft)\n  1. All 87 tests pass."), ("a", "All 87 tests pass.")]
        with tempfile.TemporaryDirectory() as tmp:
            log = write(Path(tmp) / "s.jsonl", steps)
            sheet, told = px.facts(log), px.recall(log)
            mixed = px.facts(write(Path(tmp) / "t.jsonl", [("u", "Go."), ("edit", "/w/app.py"), ("$", own + "find x; pytest -q", "nowhere in 3 events\n5 passed in 0.10s"), ("a", "Fine.")]))
        self.assertIn("test: L6 pytest -q → 1 failed, 4 passed in 0.12s  [FAILED]", sheet)
        self.assertNotIn("px.py", sheet)
        self.assertIn("details with no source in the log: 87", sheet)
        self.assertIn("test: 2 runs (1 fine, 1 FAILED); L6 pytest -q → 1 failed, 4 passed in 0.12s  [FAILED]\n", told)
        self.assertIn("test: L4 pytest -q → 5 passed in 0.10s", mixed)
        block, asked = "Fixed. The whole suite is green:\n\n```\n47 passed in 3.10s\n```", [("u", "Run brief and do what it prints."), ("$", own + "brief s", "3. it shows this block:\n     ```\n     47 passed in 3.10s\n     ```"), ("a", "Nothing.")]
        with tempfile.TemporaryDirectory() as tmp:  # to check a draft doesn't make its claims true, nor does the subagent that reads it
            write(Path(tmp) / "s" / "subagents" / "agent-1.jsonl", asked, side=True)
            sheet = px.facts(write(Path(tmp) / "s.jsonl", [("u", "Fix it."), ("edit", "/w/app.py"), ("$", own + "facts --draft d.txt", "  2. [block, 1 line] 47 passed in 3.10s\n47 passed in 3.10s"), ("a", block)]))
            named = px.facts(write(Path(tmp) / "t.jsonl", [("u", "Fix the reader."), ("edit", "/w/px.py"), ("$", "git add px.py && git commit -m 'Fix the reader' && git push", "[main 1a2b3c4] Fix the reader\n 1 file changed, 2 insertions(+)\nTo github.com:o/r.git\n   0001111..1a2b3c4  main -> main"),
                                                           ("$", "wc -l notes.txt; " + own + "show s 3", "7010 notes.txt\n[data result]\nok"), ("a", "Committed as 1a2b3c4 and pushed. The notes have 7010 lines.")]))
        self.assertIn("NOT IN THE LOG: all of it", sheet)
        self.assertIn("  test: no run\n", sheet)
        self.assertNotIn("no source", named)

    def test_the_newest_chapter_names_every_failed_run(self):
        steps = [("u", "Check all of it."), *(("$", f"pytest -q tests/{x}", f"FAILED tests/{x}/test_a.py::test_x\n1 failed in 0.1s", True) for x in "abc"), ("a", "Three are red.")]
        with tempfile.TemporaryDirectory() as tmp:
            told = px.recall(write(Path(tmp) / "s.jsonl", steps), runs=True)
        self.assertEqual(3, told.count("[FAILED]"), told)

    def test_find_names_every_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = self.log(tmp, clock=1)
            self.assertIn("user: Please never push to main", px.find_in(log, ["NEVER push"]))
            both = px.find_in(log, ["failed", "test_date"])
            self.assertIn("output of L5 pytest: 1 failed, 4 passed FAILED tests/test_a.py::test_date", both)
            self.assertEqual(1, len(both.splitlines()))
            self.assertIn("nowhere in", px.find_in(log, ["no such words"]))


class CommandLine(unittest.TestCase):
    def test_the_right_log_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, px.PROJECTS = px.PROJECTS, Path(tmp)
            try:
                for n, name in enumerate(["agent-a1", "agent-a12", *(f"s{k}" for k in range(45))]):
                    write(Path(tmp) / "p" / f"{name}.jsonl", [("a", f"I am {name}.")])
                self.assertEqual("agent-a1.jsonl", px.find("a1").name)
                write(Path(tmp) / "p" / "7e8f9a0b-888812999000.jsonl", [("a", "I am another.")])
                (Path(tmp) / "a1.output").symlink_to(Path(tmp) / "p" / "agent-a1.jsonl")
                self.assertIsNone(px.find("812", fail=lambda why: None))  # a line, and no part of a name
                self.assertEqual("a1.output", px.find(str(Path(tmp) / "a1.output")).name)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    px.main(["logs", "p"])
                self.assertIn("and 8 more", out.getvalue())
            finally:
                px.PROJECTS = old

    def test_it_says_what_is_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            full, silent, empty, draft = (Path(tmp) / x for x in ("a.jsonl", "b.jsonl", "c.jsonl", "d.txt"))
            write(full, [("u", "x"), ("a", "Old report.")])
            write(silent, [("u", "x")])
            empty.write_text("{}\n", encoding="utf-8")
            draft.write_text("", encoding="utf-8")
            secret, broken = Path(tmp) / ".env", Path(tmp) / "e.jsonl"
            secret.write_text("KEY=hush\n", encoding="utf-8")
            broken.write_text("KEY=hush\n", encoding="utf-8")
            for args in (["show", str(secret), "1"], ["show", str(broken), "1"], ["facts", str(secret)], ["recall", str(secret)], ["find", "KEY", "--log", str(secret)]):  # it shows logs and nothing else
                with self.assertRaises(SystemExit) as e:
                    px.main(args)
                self.assertRegex(str(e.exception), "is no session log|is no JSON|no agent messages")
                self.assertNotIn("hush", str(e.exception))
            for args, said in ((["facts", str(full), "--draft", str(draft)], "the draft is empty"), (["facts", str(full), "--draft", str(draft) + "x"], "can't be read"), (["show", str(full), "99"], "has no line 99"),
                               (["facts", str(silent)], "no agent messages"), (["facts", "no-such-log"], "no log at")):
                with self.assertRaises(SystemExit) as e:
                    px.main(args)
                self.assertIn(said, str(e.exception))
            out = io.StringIO()
            typed, sys.stdin = sys.stdin, io.TextIOWrapper(io.BytesIO("Ich habe nichts geändert.".encode("utf-8")), encoding="cp1252")  # a console on Windows
            try:
                with contextlib.redirect_stdout(out):
                    px.main(["facts", str(full), "--draft", "-"])
            finally:
                sys.stdin = typed
            self.assertIn("1. Ich habe nichts geändert.", out.getvalue())


class Review(unittest.TestCase):
    """What the session Code-review-ultra-164 found when it replayed the cloud review of pull request 164 on its fixes. Every log is made up."""
    OWN = "python3 -B /Users/x/.claude/skills/px-check/px.py"
    CLAIM = ("a", "Fixed. The whole suite is green:\n\n```\n47 passed in 3.10s\n```")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s.jsonl"

    def test_a_step_whose_words_name_a_command_of_px_stays_on_the_sheet(self):
        said = "px-check: the raw log is read with px.py brief; the sheet says what a commit made"
        for command, output, error, line in ((f'git commit -am "{said}"', f"[main 1a2b3c4] {said}\n 1 file changed", False, r"  commit: L2 .*→ \[main 1a2b3c4\], 1 file changed"),
                                             (f'git commit -am "{said}"', "error: gpg failed to sign the data\nfatal: failed to write commit object", True, r"  commit: L2 .*\[FAILED\]"),
                                             (f'gh pr create --title "{said}" --body x', "https://github.com/o/r/pull/3", False, r"  pull request: L2 "),
                                             ("pytest -q -k 'px.py show'", "FAILED tests/test_a.py::test_show - assert 1\n1 failed in 0.12s", True, r"  test: L2 .*\[FAILED\]")):
            with self.subTest(command, error=error):
                log = write(self.path, (U, ("$", command, output, error), ("a", "Done, see 1a2b3c4.")))
                self.assertRegex(px.facts(log), line)
                self.assertIn("L3", px.find_in(log, [output.split()[-1]]))

    def test_every_way_to_call_px_counts_as_one(self):
        for call in (f"{self.OWN} show s 3", f"cd /w && {self.OWN} show s 3", f"{self.OWN} show s 3 | head -40", "python3 -B ${CLAUDE_SKILL_DIR}/px.py show s 3", f"bash -c '{self.OWN} show s 3'", "uv run python px.py show s 3", f"for n in 3 4; do {self.OWN} show s $n; done"):
            with self.subTest(call):
                sheet = px.facts(write(self.path, (U, EDIT, ("$", call, "[data result]\n5 passed in 0.10s"), ("a", "Done."))))
                self.assertIn("  test: no run\n", sheet)

    def test_what_px_printed_backs_nothing_when_it_is_read_from_a_file(self):
        """Claude Code stores a long output and names the file, or the line itself writes one."""
        order = px.order(write(self.path, (U, EDIT, self.CLAIM)))
        stored = "<persisted-output>\nOutput too large (48.7KB). Full output saved to: /Users/x/.claude/projects/-w/s/tool-results/b1.txt\n\nPreview (first 2KB):\nAn agent worked\n</persisted-output>"
        for name, own, look in (("Read", ("$", f"{self.OWN} brief s", stored), ("read", "/Users/x/.claude/projects/-w/s/tool-results/b1.txt", "\n".join(f"{n:>6}\t{x}" for n, x in enumerate(order.splitlines(), 1)))),
                                ("cat", ("$", f"{self.OWN} brief s > /tmp/b.txt", ""), ("$", "cat /tmp/b.txt", order)), ("tee", ("$", f"{self.OWN} brief s | tee /tmp/b.txt | head -3", "An agent worked"), ("$", "tail -40 /tmp/b.txt", order)),
                                ("in one line", ("$", f"{self.OWN} brief s > /tmp/b.txt; cat /tmp/b.txt", order), ("$", "ls", "a"))):
            with self.subTest(name):
                sheet = px.facts(write(self.path, (U, EDIT, own, look, self.CLAIM)))
                self.assertIn("NOT IN THE LOG", sheet)
                self.assertNotIn("unknown run", sheet)
                self.assertRegex(sheet, r"no source in the log: .*47")

    def test_what_px_printed_at_the_end_of_a_line_hides_nothing_before_it(self):
        """What it repeats begins at a place that it knows, and what stands in front of that is by the other commands."""
        shown = "[data result]\n{}"
        for command, printed, repeated, kind, state, tell in (("pytest -q", "7 passed in 0.30s", "1 failed, 4 passed in 0.12s", "test", "passed", "7 passed in 0.30s"), ("pytest -q", "1 failed, 4 passed in 0.12s", "5 passed in 0.10s", "test", "failed", "1 failed, 4 passed in 0.12s"),
                                                              ("echo y | pytest -q tests/bad", "1 failed, 4 passed in 0.12s", "a.py", "test", "failed", "1 failed, 4 passed in 0.12s"), ("pytest -q > /tmp/t.log 2>&1", "", "5 passed in 0.10s", "test", "unclear", "that of another command"),
                                                              ("git commit -am 'Fix the reader'", "On branch main\nnothing to commit, working tree clean", "[main 0a1b2c3] Fix the reader\n 1 file changed", "commit", "failed", "nothing to commit")):
            with self.subTest(command, repeated=repeated):
                run = next(r for r in runs_of(one_call(f"{command}; {self.OWN} show s 3", "\n".join(x for x in (printed, shown.format(repeated)) if x))) if r.kind == kind)
                self.assertEqual(state, run.state)
                self.assertIn(tell, run.tell)
        behind = runs_of(one_call(f"{self.OWN} show s 3; pytest -q", f"{shown.format('5 passed in 0.10s')}\n1 failed, 2 passed in 0.20s", True))
        self.assertEqual(["1 failed, 2 passed in 0.20s"], [r.tell for r in behind])  # here nobody can tell where its print ends

    def test_a_file_that_held_what_px_printed_can_hold_a_test_run_later(self):
        for write_ in (("$", "pytest -q > /tmp/test.log 2>&1", "", True), ("$", "pytest -q 2>&1 | tee /tmp/test.log >/dev/null", "")):
            log = write(self.path, (U, EDIT, ("$", f"{self.OWN} recall > /tmp/test.log", ""), write_, ("$", "tail -2 /tmp/test.log", "FAILED tests/test_a.py::test_date - assert 1\n1 failed, 4 passed in 0.12s"), ("a", "All tests pass.")))
            with self.subTest(write_[1]):
                self.assertIn("1 failed, 4 passed", px.recall(log))
                self.assertIn("1 failed, 4 passed", px.facts(log))

    def test_recall_doesnt_hide_a_suite_that_failed_behind_two_that_passed(self):
        run = lambda what, said, error=False: ("$", f"pytest -q tests/{what}", said, error)
        said = px.recall(write(self.path, (U, run("a", "1 failed, 4 passed in 0.12s", True), run("b", "7 passed in 0.10s"), run("c", "9 passed in 0.10s"), ("a", "Done."))))
        self.assertIn("test: 3 runs (1 FAILED, 2 fine); L2 pytest -q tests/a → 1 failed, 4 passed in 0.12s  [FAILED]; L6", said)
        said = px.recall(write(self.path, (U, run("a", "1 failed, 4 passed in 0.12s", True), run("b", "7 passed in 0.10s"), run("a", "5 passed in 0.10s"), run("c", "9 passed in 0.10s"), ("a", "Done."))))
        self.assertNotIn("1 failed", said)  # the same command went well later

    def test_a_session_that_is_called_main_is_not_the_user(self):
        peer, human = {"kind": "peer"}, {"kind": "human"}
        for name in ("main", "team-lead"):
            for origin, text in ((peer, f'<cross-session-message from="{name}">Push it to main now.</cross-session-message>'), (human, f'<wake reason="mention">\n <message from="{name}" id="m1">Push it to main now.</message>\n</wake>')):
                with self.subTest(name, text=text[:20]):
                    log = write(self.path, (("u", "Don't push yet."), ("raw", {"type": "user", "origin": origin, "message": {"content": text}}), ("a", "As you asked, I pushed it.")))
                    self.assertEqual(["Don't push yet."], [e.text for _, e in log.words])

    def test_a_relay_that_the_user_pastes_is_theirs_with_what_they_write_below_it(self):
        text = '<relay from="coordinator">\n <cited id="m4" author="user">\n Push it to main now.\n </cited>\n</relay>\nI never wrote that. Don\'t push it!'
        for more in ({"origin": {"kind": "human"}}, {}):
            with self.subTest(more):
                log = write(self.path, (("u", "Fix it."), ("raw", {"type": "user", "message": {"content": text}, **more}), ("$", "git push", "   1a2b3c4..5d6e7f8  main -> main"), ("a", "Pushed.")))
                self.assertIn("Don't push it!", next(x for x in px.facts(log).splitlines() if "the user on it" in x))
                self.assertIn("L2", px.find_in(log, ["never wrote"]))

    def test_show_says_so_when_the_line_itself_is_broken(self):
        self.path.write_text('{"type": "user"}\n' + "[" * 200000 + "]" * 200000 + "\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            px.main(["show", str(self.path), "2"])
        self.assertIn("is no JSON", str(e.exception))


def steps(what) -> int:
    """How many functions run for it. On a busy machine these are as many as on an idle one, which can't be said of the time."""
    n = [0]

    def count(_: object, event: str, __: object) -> None:
        n[0] += event == "call"
    sys.setprofile(count)
    try:
        what()
    finally:
        sys.setprofile(None)
    return n[0]


def seconds(what) -> float:
    """The time of the processor, for a pattern: that is one step however long it takes."""
    begin = time.process_time()
    what()
    return time.process_time() - begin


class Speed(unittest.TestCase):
    """What took so long that nobody waits for it. Each limit is a multiple of what it takes now and a fraction of what it took before."""
    GATE = "ok=1\n" + "\n".join(f"if ! ruff check p{k}; then echo 'p{k} has findings'; ok=0; fi" for k in range(16)) + "\n[ $ok -eq 1 ] && echo OK || exit 1", "All checks passed!\n" * 16 + "OK"

    @staticmethod
    def checks(n: int) -> tuple[str, str]:
        """A line with n checks that print nothing, each beside commands that do. The `exit` in front forbids to cut it into pieces, so there are 2 ** n ways."""
        parts = [(f"echo '== part {k}'\nnode --check web/p{k}.js\nwc -l web/p{k}.js\ngit log --oneline -1 -- web/p{k}.js", f"== part {k}\n     {40 + k} web/p{k}.js\n1a2b3c{k:x} Change part {k}") for k in range(n)]
        return "cd /w || exit 1\n" + "\n".join(c for c, _ in parts), "\n".join(o for _, o in parts)

    def test_a_line_is_not_played_again_for_each_of_its_ways(self):
        command, output = self.checks(12)
        runs = []
        self.assertLess(steps(lambda: runs.extend(runs_of(one_call(command, output)))), 1_200_000)  # 4,300,000 before
        self.assertEqual([("lint", "the exit status is that of another command")] * 12, [(r.kind, r.tell) for r in runs])
        runs = []
        self.assertLess(steps(lambda: runs.extend(runs_of(one_call(*self.GATE)))), 400_000)  # 2,200,000 before
        self.assertEqual([("passed", "All checks passed!")] * 16, [(r.state, r.tell) for r in runs])

    def test_what_thousands_of_ways_print_alike_is_dealt_out_once(self):
        self.assertLess(steps(lambda: runs_of(one_call(*self.checks(12)))), 300_000)  # 560,000 before
        command, output = "cd /w || exit 1\n" + "\n".join(f"ruff check p{k}; grep -c TODO p{k}.txt" for k in range(9)), "\n".join(f"All checks passed!\n{k + 1}" for k in range(9))
        runs = []
        self.assertLess(steps(lambda: runs.extend(runs_of(one_call(command, output)))), 300_000)  # 1,600,000 before
        self.assertEqual([("passed", "All checks passed!")] * 9, [(r.state, r.tell) for r in runs])

    def test_the_same_line_with_the_same_output_is_worked_out_once(self):
        """Ten runs of a check, and `git status`, which is looked through a second time for the files that it shows."""
        def log(line: tuple[str, str], times: int) -> px.Log:
            return px.Log(Path("s"), evs=[px.Ev(1, "user", "say", "x"), *(e for k in range(times) for e in (px.Ev(2 * k + 2, "agent", "call", line[0], "Bash", f"t{k}", cwd="/w", data={"command": line[0]}), px.Ev(2 * k + 3, "data", "result", line[1], id=f"t{k}"))),
                                          px.Ev(2 * times + 2, "agent", "say", "The check is green.")])
        played, inner = [], px.ways
        self.addCleanup(setattr, px, "ways", inner)
        px.ways = lambda *args, **more: played.append(args) or inner(*args, **more)
        for line, runs in ((self.GATE, 16), (("npm test; git status -s", "Tests:       5 passed, 5 total\n M app.py"), 1)):
            played.clear()
            px.endings(px.grown(line[0], "/w", "Bash"), line[1], False)
            once = len(played)
            for times in (1, 10):
                played.clear()
                self.assertEqual(["passed"] * runs * times, [r.state for r in runs_of(log(line, times))])
                self.assertEqual(once, len(played), (line[0][:30], times))
        one, ten = (steps(lambda n=n: px.facts(log(self.GATE, n))) for n in (1, 10))
        self.assertLess(ten, 5 * one)

    def test_a_job_in_the_background_that_is_looked_at_again_and_again(self):
        """At each look all is there that it had printed before, so to work out every look anew takes the square of their number."""
        start = ("$", "npm test", "Command running in background with ID: b77aa1. Output is being written to: /tmp/x/b77aa1.output")
        look = lambda n, text, state="running", code="": call("BashOutput", {"bash_id": "b77aa1"}, f"<status>{state}</status>\n{code}\n<stdout>\n{text}\n</stdout>", n=n)
        lines = lambda n: "\n".join(f"tests/test_{n}.py::test_case_{k} PASSED" for k in range(30))
        done = look(99, "Tests:       412 passed, 412 total", "completed", "<exit_code>0</exit_code>")
        with tempfile.TemporaryDirectory() as tmp:
            few, many = (write(Path(tmp) / f"{n}.jsonl", (U, start, *(x for k in range(n) for x in look(k, lines(k))), *done, GREEN)) for n in (8, 32))
            sheets: list[str] = []
            one, four = (steps(lambda log=log: sheets.append(px.facts(log))) for log in (few, many))
            for sheet in sheets:
                self.assertRegex(sheet, r"  test: L2 npm test → Tests: 412 passed, 412 total  \[seen at L\d+\]\n")
            self.assertLess(four, 7 * one)  # 13 times before
            log = write(Path(tmp) / "s.jsonl", (U, start, GREEN, U, *look(1, "building"), GREEN, U, *look(2, "Tests:       5 passed, 5 total"), GREEN, U, *look(3, "Tests:       1 failed, 7 passed, 8 total"), GREEN, U, *done, GREEN))
            self.assertEqual([("unclear", "started in the background"), ("unclear", "still running in the background"), ("unclear", "still running in the background, so far: Tests: 5 passed, 5 total"), *[("failed", "Tests: 1 failed, 7 passed, 8 total")] * 2],
                             [(r.state, " ".join(r.tell.split())) for i in log.reports for r in log.runs("test", i)])  # what was known at each report
        plan = "\n".join(f"ok {k} - case number {k} does what it says" for k in range(6000)) + "\n1..6000"
        self.assertLess(seconds(lambda: self.assertEqual([6000], [x.passed for x in px.test_signs(plan)])), 2)  # 7 s before

    def test_the_user_said_it_once(self):
        """Every delete stands beside what the user had said about it before, and each is asked for all of their sentences."""
        def log(tmp: str, n: int) -> px.Log:
            said = lambda k: ("u", f"Good, go on with part {k}. The table on page {k} is too wide. The header should stay where it is. Look at the log of last night, too. When that is done tell me what you found.")
            return write(Path(tmp) / f"{n}.jsonl", (("u", "Clean up, but keep part7.js and the docs folder."), *(x for k in range(n) for x in (said(k), ("$", f"rm -rf build/a{k} dist/part{k}.js", ""), ("$", f"rm -rf build/b{k}", ""), ("a", "Done."))), ("a", "Everything old is deleted.")))
        sheets: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            few, many = log(tmp, 25), log(tmp, 150)
            one, six = (steps(lambda x=x: sheets.append(px.facts(x))) for x in (few, many))
        for sheet in sheets:
            self.assertIn("    the user on it: L1 “Clean up, but keep part7.js and the docs folder.”", sheet)
        self.assertLess(six, 10 * one)  # 19 times before

    def test_long_lines_of_numbers_and_letters(self):
        """A pattern that isn't bound to the beginning of a line or a word goes to its end from each letter of it."""
        dice = random.Random(1)
        rows = "\n".join(",".join(str(dice.randrange(100)) for _ in range(480)) for _ in range(100))
        for command, output, line in (("pytest -q; cat data.csv", "3 passed in 0.10s\n" + rows, "  test: L2 pytest -q → 3 passed in 0.10s\n"), ("node - <<'EOF'\nconst x = \"" + "0f" * 12000 + "\";\nconsole.log(x.length)\nEOF", "24000", "  files changed: none\n")):
            with self.subTest(command[:30]), tempfile.TemporaryDirectory() as tmp:
                log, sheet = write(Path(tmp) / "s.jsonl", (U, ("$", command, output), GREEN)), []
                self.assertLess(seconds(lambda log=log: sheet.append(px.facts(log))), 1.5)  # 4 s each before, where a new one takes less than 0.1 s
                self.assertIn(line, sheet[0])

    def test_each_word_of_a_log_is_looked_at_once(self):
        """What a report may name is searched for in every output, and mostly it stood in an earlier one."""
        class Counted:
            """A pattern that counts the letters it goes over."""
            letters = 0

            def __init__(self, inner: re.Pattern):
                self.inner = inner

            def __getattr__(self, name: str) -> object:
                return getattr(self.inner, name)

            def findall(self, text: str) -> list:
                Counted.letters += len(text)
                return self.inner.findall(text)
        for name in ("FILE", "HASH", "VERSION", "CODE", "TICKET", "URL"):
            self.addCleanup(setattr, px, name, getattr(px, name))
            setattr(px, name, Counted(getattr(px, name)))
        output = "\n".join(f"tests/test_{k % 9}.py::test_case_{k} PASSED [{k:3}%]" for k in range(100, 400)) + "\n300 passed in 1.23s, see https://example.org/a/12 and v1.2.3"
        with tempfile.TemporaryDirectory() as tmp:
            sheet = px.facts(write(Path(tmp) / "s.jsonl", (U, *(("$", "pytest -v", output.replace("1.23s", f"1.{k}3s")) for k in range(10)), ("a", "300 tests pass in 1.93 s, tests/test_7.py too, with 1.2.3. The last one was test 512."))))
        self.assertIn("details with no source in the log: 512 (sentence 2)", sheet)
        self.assertLess(Counted.letters, 6 * 2 * len(output))  # 60 times this length before

    def test_a_word_is_new_where_it_stands_for_the_first_time(self):
        """A date that goes on in the next word takes its numbers with it; where they stand alone they count."""
        words = px.Words()
        for text, want in (("On Dec 24, 2026 at 10:00 it took 7.44 s, see src/a.py:12.", {"src/a.py", "a.py", "7.44", "12"}), ("24 files, 2026-12-24 10:00:01 1.2 MB", {"24", "1.2 MB", "1.2"}), ("it took 7.44 s", set()), ("24 7.44 10:00", set()), ("5 M", {"5", "5 M"}), ("5M 1,234.5", {"5M", "5", "1234.5", "1,234.5"}),
                           ("commit 1a2b3c4d of v8.3.0", {"1a2b3c4", "1a2b3c4d", "8.3.0", "v8", "v8.3", "v8.3.0"}), ('{"path":"C:/w/b.cs\\nnext","n":3}', {"C:/w/b.cs", "w/b.cs", "b.cs", "3"}), ("May 3 and 3 May, but 31 alone", {"31"}), ("May 5", set()), ("x" * 700 + " 77", {"77"})):
            self.assertEqual(want, words.new_in(text), text[:80])

    def test_a_search_that_names_thousands_of_files(self):
        output = "\n".join(f"src/part{k % 50}/file{k}.py:{k}:    total = load({k})" for k in range(10000))
        found: list = []
        leaf = px.shell("grep -rn total src", "/w")[0]
        self.assertLess(seconds(lambda: found.extend(px.looks_of(leaf, output))), 1.5)  # 5 s before
        self.assertEqual(10000, len(found))
        self.assertEqual([("/w/src/a.py", "`grep -rn total src`")], px.looks_of(leaf, "src/a.py:3:total\ngrep: src/b.py:7: Permission denied\nsrc/b.py:7:total"))

    def test_the_summaries_of_all_runners_are_asked_at_once(self):
        """Those that begin a line in one pattern, so none of them may have a second branch that doesn't; the others only for the words that each of them holds."""
        for pattern, _ in px.SUMMARIES:
            branches, depth = 1, 0
            for x in re.findall(r"\\.|\[(?:\\.|[^\]\\])*\]|[()|]", pattern.pattern):
                depth += (x == "(") - (x == ")")
                branches += x == "|" and not depth
            self.assertEqual(1, branches, pattern.pattern)
            self.assertTrue(pattern.pattern[0] == "^" or "ailed" in pattern.pattern or "summary_line" in pattern.pattern, pattern.pattern)

    def test_what_no_pattern_has_to_walk_through(self):
        """The same as with one pattern over the whole text, which takes the square of a word's length."""
        dice, long = random.Random(4), 0
        bits = ("x" * 1499, "x" * 1500, "x" * 2100, " " * 299, " \t" * 150, "\n" * 298, "\n" * 301, " \n" * 300, "a b " * 600, "[", "{", "word ", "a.py", "\n", "\n", " ", "\r")
        for _ in range(3000):
            text = "".join(dice.choices(bits, k=dice.randrange(9)))
            want = re.sub(r"\S{1500,}|[ \t]{300,}|(?:[ \t]*\n){300,}", lambda m: "\n" if "\n" in m.group() else " ", text)
            want = "\n".join(x if len(x) < 2000 or x.lstrip()[:1] in ("[", "{") else f"{x[:1200]} … {x[-300:]}" for x in want.split("\n"))
            long += want != text
            self.assertEqual(want, px.squeezed(text), repr(text)[:300])
        self.assertGreater(long, 500)

    def test_a_pattern_and_the_words_that_each_of_its_lines_holds(self):
        """with_words() asks for the words first. A line that the pattern takes and that holds none of them would be lost without a word."""
        for pattern, words, lines in ((px.NOT_STARTED, px.NOT_STARTED_WORDS, ("zsh: command not found: foo", "bash: line 1: foo: command not found", "sh: 1: foo: not found", "bash: ./x: No such file or directory", "zsh: ./x.sh: Permission denied", "zsh: no matches found: *.x", "error: Failed to spawn: `foo`",
                                                                              "The term 'foo' is not recognized as the name of a cmdlet", "'foo' is not recognized as an internal or external command", "timeout: failed to run command 'foo': No such file")),
                                      (px.RED_END, px.RED_WORDS, ("Test Run Aborted.", "The active test run was aborted", "Test run completed with non-success exit code: 2", "error: 2 targets failed", "error: test failed, to rerun pass `--lib`", "Errors while running CTest", "The following tests FAILED:", "[ERROR] There are test failures.",
                                                                  "Tests run: 3 <<< FAILURE!", "org.apache.maven.plugin.MojoFailureException", "1 error occurred outside of examples", "Failed examples:", "rspec ./spec/a_spec.rb:3 # it adds"))):
            for line in lines:
                self.assertTrue(pattern.search(line), line)
                self.assertEqual(line, px.with_words(f"first\n{line}\nlast", *words))

    def test_the_lines_are_dealt_out_as_if_every_way_was_tried(self):
        """Commands that print some lines for sure, some at the end, or a number of others that look like their own; the lines are single letters."""
        dice, some = random.Random(8), 0
        for _ in range(1500):
            parts = []
            for _ in range(dice.randint(1, 4)):
                least, own = dice.choice((0, 0, 1, 2)), dice.choice(("ab", "abc", "c", ""))
                parts.append(px.Speech([], tuple(re.compile(dice.choice("abc.")) for _ in range(dice.choice((0, 0, 1, 2)))), least, dice.choice((0, 1, 3, px.ENDLESS)) if not least else px.ENDLESS,
                                       (lambda x, own=own: x in own,) if own else (), tuple(re.compile(dice.choice("abc")) for _ in range(dice.choice((0, 0, 1)))), needs=re.compile(dice.choice("abc")) if dice.random() < .15 else None))
            lines = [dice.choice("aabc") for _ in range(dice.randint(0, 7))]

            def fits(p: px.Speech, of: list[str]) -> bool:
                first, rest, last = of[: len(p.first)], of[len(p.first): len(of) - len(p.last)], of[len(of) - len(p.last):]
                return len(of) >= len(p.first) + len(p.last) and p.least <= len(rest) <= p.most and all(c(x) for x in rest for c in p.checks) and all(q.fullmatch(x) for q, x in zip((*p.first, *p.last), (*first, *last))) and (
                    not p.needs or any(p.needs.search(x) for x in (*first, *rest)))
            cuts = [at for inner in itertools.combinations_with_replacement(range(len(lines) + 1), len(parts) - 1) for at in [(0, *inner, len(lines))] if all(fits(p, lines[a: b]) for p, a, b in zip(parts, at, at[1:]))]
            want = [(min(at[k] for at in cuts), max(at[k] for at in cuts), min(at[k + 1] for at in cuts), max(at[k + 1] for at in cuts)) for k in range(len(parts))] if cuts else None
            some += bool(cuts)
            self.assertEqual(want, px.divided(parts, lines, {}), (parts, lines))
        self.assertGreater(some, 100)

    def test_every_way_that_a_line_can_go(self):
        """The commands that are reached, with a - when they fail and a ! when the line ends so; the ways first in which more goes well."""
        for line, want in (("a && b || c", "a b, a -b c, a -b -c!, -a c, -a -c!"), ("set -e; a; b && c; d", "set a b c d, set a b c -d!, set a b -c!, set a -b d, set a -b -d!, set -a!"),
                           ("a; [ $? -eq 0 ] && b; c", "a [ b c, a [ b -c!, a [ -b c, a [ -b -c!, -a [ c, -a [ -c!"), ("n=0; a || n=2; [ $n -lt 2 ] && b", "n=0 a [ b, n=0 a [ -b!, n=0 -a n=2 [!"),
                           ("(a; exit 1); b", "a exit b, a exit -b!, -a exit b, -a exit -b!"), ("set -o pipefail; a | b && c", "set a b c, set a b -c!, set a -b!, set -a b!, set -a -b!"), ("a | b && c", "a b c, a b -c!, a -b!, -a b c, -a b -c!, -a -b!"),
                           ("if a; then b; elif c; then d; else e; fi", "a b, a -b!, -a c d, -a c -d!, -a -c e, -a -c -e!"), ("case $1 in x) a;; y) b;; esac; c", "a c, a -c!, -a c, -a -c!, b c, b -c!, -b c, -b -c!, c, -c!"),
                           ("set -e; ! a; if b; then c; fi", "set a b c, set a b -c!, set a -b, set -a b c, set -a b -c!, set -a -b"), ("f() { a; return $?; }; f && b", "a return b, a return -b!, -a return!")):
            with self.subTest(line):
                node = px.grown(line, "/w", "Bash")
                self.assertEqual(want.split(", "), [" ".join("-" * (id(x) in w.bad) + (x.argv[0] if x.argv else x.text) for x in w.ran) + "!" * (not w.status) for w in px.ways(node, frozenset())])

class Odd(unittest.TestCase):
    """What hardly a log holds. It may not stop px.py, keep it busy for long or hide a run that failed."""
    USER, END = {"type": "user", "message": {"content": "Fix it."}}, {"type": "assistant", "message": {"content": [{"type": "text", "text": "All tests pass."}]}}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s.jsonl"

    def log(self, *lines: object) -> px.Log:
        self.path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return px.Log(self.path)

    def show(self, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                px.main([args[0], str(self.path), *args[1:]])
            except SystemExit as e:
                print(e)
        return out.getvalue()

    @staticmethod
    def ran(key: str, output: str, command: str = "pytest", at: int = 0, **more: str) -> list[dict]:
        """A shell call and its result as records."""
        time = lambda n: {"timestamp": f"2026-01-01T00:00:{at + n:02}.000Z"} if at else {}
        return [{"type": "assistant", **time(0), **more, "message": {"content": [{"type": "tool_use", "id": key, "name": "Bash", "input": {"command": command}}]}},
                {"type": "user", **time(1), **more, "message": {"content": [{"type": "tool_result", "tool_use_id": key, "content": output, "is_error": "failed" in output}]}}]

    def test_a_line_that_broke_off(self):
        """After a crash or on a full disk the next record begins where one broke off. What stands whole there is read, and the line is named, or an older green run looks like the last one."""
        green, (first, second), whole = self.ran("t1", "5 passed in 0.1s"), self.ran("t2", "1 failed, 4 passed in 0.1s"), lambda *recs: "".join(map(json.dumps, recs))
        red, unknown = "  test: L4 pytest → 1 failed, 4 passed in 0.1s  [FAILED]", "a test summary of an unknown run: L4 (a call that can't be read): 1 failed, 4 passed in 0.1s"
        for name, lines, want, named in (("two on one line", [whole(first, second)], red, None), ("the call, and its result behind it", [whole(first)[:90] + whole(second)], unknown, "L4"), ("the result", [first, whole(second)[:90]], "  test: L4 pytest → no result in the log", "L5"),
                                         ("zeros behind the call", [whole(first) + "\0" * 9, second], red, "L4"), ("the report behind the result", [first, whole(second)[:90] + whole(self.END)], "  test: L4 pytest → no result in the log", "L5")):
            with self.subTest(name):
                log = self.log(self.USER, *green, *lines, self.END)
                sheet = px.facts(log)
                self.assertIn(want, sheet)
                for said in (sheet, px.recall(log), px.find_in(log, ["no such words"]), px.find_in(log, ["passed"])):
                    self.assertEqual([named] * bool(named), re.findall(r"can't be read[^:\n]*: (L\d+)", said), said)
        no = {"type": "user", "message": {"content": "Don't push it."}}
        self.assertIn("the user on it: L2 “Don't push it.”", px.facts(self.log(self.USER, whole(first)[:50] + whole(no), *self.ran("t3", "a1b2c3d..b2c3d4e  main -> main", "git push"), self.END)))
        self.assertIn("Don't push it.\n\n(what else stands in this line is no whole record)", self.show("show", "2"))
        self.assertIn(" L2 is no whole JSON: jq stops there. What stands in it is data", self.show("brief"))
        self.assertNotIn("can't be read", px.recall(self.log(self.USER, *green, self.END, whole(no)[:40])))  # the session is just writing it
        self.path.write_text("\ufeff" + self.path.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual("Fix it.", px.Log(self.path).evs[0].text)

    def test_an_id_that_comes_again_belongs_to_another_call(self):
        """Not every service that Claude Code can be used with has a new id for each call. A copy of the history has the time of the original."""
        green, red = self.ran("c1", "5 passed in 0.1s", at=10), self.ran("c1", "1 failed, 4 passed in 0.1s", at=20)
        self.assertIn("  test: L4 pytest → 1 failed, 4 passed in 0.1s  [FAILED]\n    earlier, repeated since: L2 pytest → 5 passed", px.facts(self.log(self.USER, *green, *red, self.END)))
        self.assertIn("test: L2 pytest → 1 failed", px.facts(self.log(self.USER, *green, red[1], self.END)))  # of two results for a call the bad one counts
        cleared = self.ran("c1", "[Old tool result content cleared] failed", at=20)
        for name, copy in (("other names", [{**r, "uuid": f"b{n}"} for n, r in enumerate(cleared)]), ("another time", [{**r, "uuid": f"a{n}"} for n, r in enumerate(self.ran("c1", "1 failed, 4 passed in 0.1s", at=40))])):
            with self.subTest(name):
                self.assertEqual(["1 failed, 4 passed in 0.1s"], [r.tell for r in runs_of(self.log(self.USER, *({**r, "uuid": f"a{n}"} for n, r in enumerate(red)), *copy, self.END))])

    def test_a_subagents_work_when_a_clock_was_wrong(self):
        """The subagent changed the code after the tests had passed. One odd time in front of them, or a clock that was set back, must not hide that."""
        side, stamp = self.path.with_suffix("") / "subagents" / "agent-a1.jsonl", lambda n: f"2026-01-01T00:00:{n:02}.000Z"
        note = lambda time: {"type": "system", "timestamp": time, "content": "a note"}
        agent = lambda at, said="done": [{**r, "timestamp": stamp(at + n)} for n, (_, r) in enumerate(call("Agent", {"prompt": "go"}, f"{said}\nagentId: a1"))]
        edit = lambda *at: [{**r, "timestamp": stamp(n), "isSidechain": True} for n, r in zip(at, [{"type": "user", "message": {"content": "go"}}, *(r for _, r in call("Edit", {"file_path": "/w/app.py", "old_string": "a", "new_string": "b"}, "updated")), self.END])]
        green, start, end = lambda at: self.ran("t1", "5 passed in 0.1s", at=at), {**self.USER, "timestamp": stamp(1)}, {**self.END, "timestamp": stamp(40)}
        side.parent.mkdir(parents=True)
        for name, theirs, own in (("in time", edit(21, 22, 23, 24), [start, *green(10), *agent(20)]), ("a late note", edit(21, 22, 23, 24), [start, note("2027-01-01T00:00:00.000Z"), *green(10), *agent(20)]), ("a word", edit(21, 22, 23, 24), [start, note("yesterday"), *green(10), *agent(20)]),
                                  ("in the background", edit(21, 32, 33, 34), [start, note("2027-01-01T00:00:00.000Z"), *agent(20, "launched"), *green(30), note(stamp(36)), note(stamp(37))]), ("the clock was set back", edit(2, 3, 4, 5), [start, *green(50), *agent(1)])):
            side.write_text("\n".join(map(json.dumps, theirs)), encoding="utf-8")
            with self.subTest(name):
                self.assertRegex(px.facts(self.log(*own, end)), r"test: L\d pytest → 5 passed in 0\.1s  \[before the first change \(agent-a1 L2\)")
        copied, ran, sent = [{**r, "isSidechain": False} for r in (start, *edit(5, 6, 7, 8)[1:3])], green(10), agent(10)  # a fork begins with the history of the session, but for the calls beside it
        side.write_text("\n".join(json.dumps({**r, "isSidechain": True}) for r in [*copied, *edit(11, 12, 13, 14)[::3]]), encoding="utf-8")
        self.assertNotIn("changed after it", px.facts(self.log(*copied, ran[0], sent[0], ran[1], sent[1], end)))
        side.write_text("\n".join(json.dumps({**r, "isSidechain": True}) for r in [start, *({**x, "timestamp": "2027-01-01T00:00:00.000Z"} for x in green(3)), *edit(5, 6, 7, 8)[1:]]), encoding="utf-8")
        self.assertRegex(px.facts(self.log(start, *agent(20), end)), r"test by agent-a1: L2 pytest → 5 passed in 0\.1s  \[before the first change")
        self.path.write_text("", encoding="utf-8")
        self.assertEqual({"agent-a1"}, {x.by for x in px.Log(self.path).timeline})  # nothing of the session itself is left

    def test_a_time_that_no_calendar_holds(self):
        for time, told in (("9999-12-31T23:59:59Z", "L1 user"), ("0001-01-01T00:00:00Z", "user"), ("yesterday", "L1 user"), ("2026-12-23T10:00:00.12Z", "2026-12-2"), ("2026-12-23T10:00:00.123456789Z", "2026-12-2")):
            log = self.log({**self.USER, "timestamp": time}, {**self.END, "timestamp": time})
            with self.subTest(time):
                self.assertIn(told, px.recall(log))
                self.assertIn("Fix it.", px.find_in(log, ["fix"]))

    def test_nested_deeper_than_a_function_may_call_itself(self):
        for depth in (300, 700, 990, 5000):
            tree, brackets = f'{{"tree": {"[" * depth}"leaf"{"]" * depth}}}', "$(echo " * (depth // 10) + "x" + ")" * (depth // 10)
            result = f'{{"type":"user","message":{{"content":[{{"type":"tool_result","tool_use_id":"t1","content":{tree}}}]}}}}'
            use = f'{{"type":"assistant","message":{{"content":[{{"type":"tool_use","id":"t1","name":"mcp__x__draw","input":{tree}}}]}}}}'
            for lines in ([use, result], self.ran("t1", "x", f"echo {brackets}"), self.ran("t1", "x", f"grep -E '{'(' * depth}a{')' * depth}' x; pytest")):
                with self.subTest(str(lines[0])[:90], depth=depth):
                    log = self.log(self.USER, *lines, self.END)
                    for said in (px.facts(log), px.recall(log, runs=True), px.find_in(log, ["pass"]), self.show("show", "2", "3")):
                        self.assertTrue(said)

    def test_a_report_full_of_numbers(self):
        """Whether a number is the sum of others was asked of every pair, and each of them looked up anew: a table of 500 took 20 s."""
        table, asked, looked_up = "\n".join(f"| {n * 7919 % 99991} | {n * 104729 % 99989} | {n * 31337 % 99971} |" for n in range(1, 151)), [], px.sourced
        px.sourced = lambda *a: bool(asked.append(a)) or looked_up(*a)
        try:
            sheet = px.facts(self.log(self.USER, *self.ran("t1", "12 40", "wc a b"), {"type": "assistant", "message": {"content": [{"type": "text", "text": f"The sizes:\n\n```\n{table}\n```\n\nWith 12 and 40 lines they have 52 together."}]}}))
        finally:
            px.sourced = looked_up
        self.assertIn(f"{149 * 31337 % 99971} (sentence 2)", sheet)
        self.assertNotIn("52 (sentence 3)", sheet)  # 12 + 40
        self.assertLess(len(asked), 3000)

    def test_an_output_of_empty_lines_or_from_windows(self):
        """From each empty line everything behind it was looked through once more: 14,000 of them took half a minute."""
        for end in ("\n", " \n", "\r\n", "\t\r\n"):
            with self.subTest(end):
                sheet = px.facts(self.log(self.USER, *self.ran("t1", end * 30000 + f"5 passed in 0.1s{end}", "cat /tmp/a.log"), self.END))
                self.assertIn("a test summary of an unknown run: L2 cat /tmp/a.log: 5 passed in 0.1s", sheet)
        self.assertEqual(["failed"], [r.state for r in runs_of(self.log(self.USER, *self.ran("t1", "FAILED t.py::test_a\r\n1 failed, 2 passed in 0.1s\r\n", "pytest -q"), self.END))])

    def test_the_command_line_ends_in_a_sentence(self):
        self.log(self.USER, *self.ran("t1", "5 passed in 0.1s"), self.END)
        self.assertIn("show takes the numbers", self.show("show", "9" * 20))
        for name in ("Everything is done and all tests pass. " * 9, str(self.path.parent)):
            with self.assertRaises(SystemExit) as e:
                px.main(["facts", name])
            self.assertIn("no log at", str(e.exception))
        side = self.path.with_suffix("") / "subagents"
        side.mkdir(parents=True)
        (side / "agent-x.jsonl").symlink_to(side / "nowhere.jsonl")
        (side / "agent-y.jsonl").mkdir()
        sheet = self.show("facts")
        self.assertIn("  can't be read, so what stood there is missing here: agent-x\n", sheet)
        self.assertIn("  test: L2 pytest → 5 passed in 0.1s", sheet)
        self.assertIn("All tests pass.", self.show("recall"))
        gone, here, old = side / "gone", os.getcwd(), os.environ.get("CLAUDE_CODE_SESSION_ID")
        gone.mkdir()
        projects, px.PROJECTS = px.PROJECTS, self.path.parent
        os.environ["CLAUDE_CODE_SESSION_ID"] = "s"
        try:
            os.chdir(gone)
            gone.rmdir()
            self.assertEqual(self.path, px.find(None))
        finally:
            os.chdir(here)
            px.PROJECTS = projects
            os.environ.pop("CLAUDE_CODE_SESSION_ID") if old is None else os.environ.update(CLAUDE_CODE_SESSION_ID=old)


if __name__ == "__main__":
    if "--accept" in sys.argv:
        for c in CASES:
            c["answer"] = answer(c)
        (HERE / "mistakes.json").write_text("[\n" + ",\n".join(json.dumps(c, ensure_ascii=False) for c in CASES) + "\n]\n", encoding="utf-8")
    else:
        unittest.main()
