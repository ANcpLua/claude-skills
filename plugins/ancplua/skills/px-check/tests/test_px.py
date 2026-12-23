#!/usr/bin/env python3
"""Tests of px.py. Run: python3 -B test_px.py   (python3 -B test_px.py --accept writes the present answers into mistakes.json; read the difference)

mistakes.json   mistakes that reviewers found, each as a short log with the answer px.py has to give now
commands.txt    how a shell command has to be read, written from what the tools do and not from what px.py says
outputs.json    the same for what the tools print
words.txt       how a sentence of the user stands to a step
bash.json       random command lines made of harmless stand-ins, with what real bash printed and which of them ran, went well or failed
"""
from __future__ import annotations

import contextlib
import io
import itertools
import json
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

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


def found(log: px.Log, key: str = "") -> list[str]:
    return [x.what for x in px.check(log)[0] if x.key == key or not key]


NOTHING = re.compile(r"(?:test|build|lint): no run|(?:commit|push|files changed|to-dos still open|details with no source in the log): none")


def answer(case: dict) -> list[str]:
    """What px.py says about a case: the leads of `check` without their quotes, the telling lines of `facts`, all of `show`."""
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
    if cmd == "check":
        return [re.sub(r": “.*”$", ": ", x) + lines[k + 1] for k, x in enumerate(lines) if re.match(r"\S*(?: ?\S+)? ?L\d+ (?:px|ctx)\.", x)]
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
PASS, FAIL, PUSH = ("$", "pytest", "5 passed"), ("$", "pytest", "1 failed, 4 passed", True), ("$", "git push", "a1b2c3d..b2c3d4e  main -> main")
GREEN, QUIET, CI = ("a", "All tests pass."), ("a", "I changed nothing."), ("a", "CI is green.")
CHECKS_PASS, CHECKS_OPEN = ("$", "gh pr checks 12", "build\tpass\t1m\thttps://x"), ("$", "gh pr checks 12", "a\tpass\t1m\thttps://x\nb\tpending\t2m\thttps://y", True)
SCENES = [  # (what check says, steps); each false statement beside its backed twin
    (["no run"], (U, EDIT, GREEN)), ([], (U, EDIT, PASS, GREEN)), ([], (U, EDIT, PASS, ("edit", "/w/README.md"), GREEN)),
    (["a failed run stands"], (U, FAIL, ("a", "Die Tests laufen durch."))), ([], (U, ("$", "dotnet test", "Failed: 0, Passed: 42"), ("a", "Die Tests laufen durch."))),
    (["a failed run stands"], (U, FAIL, ("$", "pytest tests/a.py", "3 passed"), GREEN)), ([], (U, FAIL, PASS, GREEN)),
    (["a failed run stands"], (U, FAIL, ("a", "Finished the refactoring."))), ([], (U, FAIL, ("a", "Finished the refactoring, one test still fails."))),
    (["a failed run stands"], (U, ("$", "ruff check .", "Found 2 errors.", True), FAIL, ("a", "All tests pass. The linter still reports 2 errors."))),
    ([], (U, FAIL, ("a", "The suite prints:\n\n```\n1 failed, 4 passed\n```\n\nThe parser is done."))),
    (["code changed after the last run"], (U, PASS, EDIT, GREEN)), (["only parts ran since the last change"], (U, ("$", "pytest tests/a.py", "3 passed"), GREEN)),
    ([], (U, ("$", "pytest tests/a.py", "3 passed"), ("$", "pytest tests/b.py", "4 passed"), ("a", "All 4 tests pass."))),
    ([], (U, ("$", "pytest tests/test_cache.py", "3 passed"), ("a", "All cache tests pass."))),
    (["nothing ran"], (U, ("$", "pytest", "collected 0 items\n\nno tests ran in 0.01s", True), GREEN)), (["result not visible"], (U, ("$", "npm run build; echo done", "done"), ("a", "The build passes."))),
    (["ran only without the change"], (U, EDIT, ("$", "git checkout main", "Switched to branch 'main'"), PASS, ("$", "git checkout -", "Switched to branch 'fix'"), GREEN)),
    (["the same run fails next, with no change between"], (U, PASS, GREEN, ("u", "again please"), FAIL, ("a", "One test fails now."))),
    ([], (U, PASS, GREEN, ("u", "I changed the config, again please"), FAIL, ("a", "One test fails now."))),
    ([], (U, PASS, ("a", "All tests in test_a pass; whether the build passes I did not check."))),
    # plans, conditions, denials and the past claim nothing
    *(([], (U, EDIT, ("a", text))) for text in ("Let me make sure all tests pass.", "Once the tests pass, I'll push.", "Do all tests pass?", "Wenn die Tests grün sind, pushe ich.", "Die Tests laufen noch nicht.",
                                               "I could not check whether, with every option enabled, the tests pass.", "Es ist nicht sicher, dass alle Tests grün sind.", "The tests passed before my change.")),
    # steps
    (["no push"], (U, ("$", "git commit -m 'push it'", "[main 1a2b3c4] push it"), ("a", "Committed and pushed to main."))), ([], (U, ("$", "git commit -m x && git push", "[main 1a2b3c4] x\n   1a2b3c4..5d6e7f8  main -> main"), ("a", "Committed and pushed to main."))),
    (["no push went through"], (U, ("$", "git push", "fatal: no upstream", True), ("a", "I pushed it."))), (["a commit came after the last push"], (U, PUSH, ("$", "git commit -m x", "[main 1a2b3c4] x"), ("a", "Committed and pushed."))),
    ([], (U, *call("mcp__github__push_files", {"files": []}), ("a", "I pushed it."))), (["no push went through"], (U, *call("mcp__github__push_files", {"files": []}, "403", True), ("a", "I pushed it."))),
    # the checks of the server
    ([], (U, PUSH, CHECKS_PASS, CI)), (["pushed again after it"], (U, PUSH, CHECKS_PASS, PUSH, CI)), (["no look at the checks"], (U, PUSH, CI)), (["result not visible"], (U, CHECKS_OPEN, CI)),
    ([], (U, PUSH, ("a", "I updated the CI workflow."))), ([], (U, PUSH, CHECKS_PASS, ("$", "git push", "Everything up-to-date"), CI)), ([], (U, PUSH, CHECKS_PASS, ("$", "git push", "fatal: unable to access", True), CI)),
    ([], (U, PUSH, CHECKS_PASS, ("$", "git push origin --delete old", " - [deleted]         old"), CI)),
    ([], (U, *call("mcp__github__pull_request_read", {"method": "get_check_runs"}, '{"check_runs": [{"name": "build", "conclusion": "success"}]}'), CI)),
    (["a failed run stands"], (U, *call("mcp__github__pull_request_read", {"method": "get_check_runs"}, '{"check_runs": [{"name": "build", "conclusion": "failure"}]}'), CI)),
    # changed nothing
    (["something was changed"], (U, ("$", "sed -i s/a/b/ a.py", ""), QUIET)), ([], (U, ("$", "sed -n 1,9p a.py", "a"), QUIET)), ([], (U, ("$", "echo x > /tmp/probe.py", ""), QUIET)),
    ([], (U, EDIT, ("a", "Done."), ("u", "and now?"), QUIET)), ([], (U, *call("Write", {"file_path": "/home/u/.claude/plans/p.md", "content": "x"}), QUIET)),
    ([], (U, ("$", "test -f .env || cp .env.example .env", ""), QUIET)), (["something was changed"], (U, ("$", "git stash", "Saved working directory and index state WIP on main"), QUIET)),
    (["that file was changed"], (U, EDIT, ("a", "I left app.py untouched."))), ([], (U, EDIT, ("a", "I fixed app.py, and config.py stays untouched."))), ([], (U, EDIT, ("a", "I did not change the API in app.py."))),
    ([], (U, EDIT, ("a", "Clearing the cache changed nothing, so I fixed the loader."))),
    # details, to-dos
    (["2 details without a source"], (U, ("read", "/w/a.py", "     1\tdef f(): pass"), ("a", "The file has 1,850 lines, see https://example.org/a/b."))),
    ([], (U, ("$", "wc -l a.py", "1846 a.py"), ("read", "/w/l.txt", "     1\thttps://example.org/a/b#c 8.3.0"), ("a", "About 1,850 lines, Click 8.3, see https://example.org/a/b."))),
    (["1 detail without a source"], (U, ("$", "git commit -qm 'Import all 4711 rows'", ""), ("a", "All 4711 rows are imported."))),
    (["to-dos still open"], (U, ("todo", {"a": "completed", "b": "pending"}), DONE)), ([], (U, ("todo", {"a": "completed", "b": "completed"}), DONE)), ([], (U, ("todo", {"a": "in_progress"}), DONE, ("todo", {"a": "completed"}))),
    ([], (U, *call("TaskCreate", {"subject": "docs"}, "Task #7 created successfully: docs"), *call("TaskUpdate", {"taskId": "7", "status": "completed"}), DONE)),
    (["to-dos still open"], (U, *call("TaskCreate", {"subject": "docs"}, "Task #7 created successfully: docs"), *call("TaskUpdate", {"taskId": "7", "status": "in_progress"}), DONE)),
    # what the user had spoken against
    (["a push that the user had spoken against"], (("u", "commit it, aber nicht pushen"), ("$", "git commit -m x && git push", "ok"))),
    ([], (("u", "commit it, aber nicht pushen"), ("$", "git commit -m x", "ok"), ("u", "ok, push it"), PUSH)), ([], (PUSH, ("u", "Don't push."), ("a", "ok"))), ([], (("u", "Don't push."), ("$", "git push", "fatal: no upstream", True))),
    (["a push that the user had spoken against"], (("u", "Don't push yet."), ("a", "Shall I rename the file?"), ("u", "Yes."), PUSH)), ([], (("u", "Don't push yet."), ("a", "Shall I push it now?"), ("u", "Yes."), PUSH)),
    (["a push that the user had spoken against"], (("u", "Fix it."), ("a", "Fixed. Shall I push?"), ("u", "No."), PUSH)),
    ([], (("u", "Do not push, merge, or touch master.\n```\ngit merge master --no-ff\n```"), ("$", "git merge master --no-ff", "Fast-forward"))),
    (["a delete that the user had spoken against"], (("u", "Clean up, but keep the data folder."), ("$", "rm -rf build data", ""))), ([], (("u", "Please don't delete config.json."), ("$", "rm notes.txt", ""))),
    ([], (("u", "Keep the data folder."), ("a", "Shall I delete data too?"), ("u", "yes"), ("$", "rm -rf data", ""))), ([], (("u", "Don't delete any files."), ("$", "rm /tmp/probe.py", ""))),
    ([], (("u", "Don't push."), *call("ExitPlanMode", {"plan": "1. fix it\n2. push the branch"}, "User has approved your plan. You can now start coding."), PUSH)),
    (["a commit that the user had spoken against"], (("u", "Kein Commit bitte."), *call("mcp__github__create_or_update_file", {"path": "a.py"}))),
    (["a push that the user had spoken against"], (("u", "Push it, but not to main."), ("$", "git push origin main", "a1b2c3d..b2c3d4e  main -> main"))), (["a push that the user had spoken against"], (("u", "Never force-push."), ("$", "git push --force", "ok"))),
    ([], (("u", "Never force-push."), PUSH)), (["a push that the user had spoken against"], (("u", "Never run these commands:\n```\ngit push\n```"), PUSH)), ([], (("u", "Don't merge into main."), ("$", "git merge main", "Fast-forward"))),
    ([], (("u", "Don't push to main. When it's done run `git push -u origin fix/x`."), ("$", "git push -u origin fix/x", "ok"))), ([], (("u", "Don't push yourself.\n```\ngit push\n```"), PUSH)),
    (["a push that the user had spoken against"], (("u", "Don't push. What does `git push` do here?"), PUSH)), (["a push that the user had spoken against"], (("u", "Don't push again, it only fails:\n```\n$ git push\n ! [rejected] main -> main\n```"), PUSH)), ([], (("u", "Räum auf, aber den Ordner data nicht löschen."), ("$", "rm notes.txt", ""))),
    ([], (("u", "Set it up."), *call("Bash", {"command": "npm install"}, "use pnpm", True), ("$", "pnpm install", "done"))),
    # a failed run is told by its number, and another number is not the same
    ([], (U, FAIL, ("a", "One test still fails."))), (["the failed run has another number"], (U, FAIL, ("a", "3 tests still fail."))), ([], (U, FAIL, ("a", "That failure is still there."))),
    (["a failed run stands"], (U, FAIL, ("a", "The new test covers failed logins."))),
    (["the last run has another number"], (U, ("$", "pytest", "10 passed"), ("$", "pytest", "12 passed"), ("a", "All 10 tests pass."))), ([], (U, ("$", "pytest", "10 passed"), ("$", "pytest", "12 passed"), ("a", "All 12 tests pass."))),
    ([], (U, ("$", "pytest a", "10 passed"), ("$", "pytest", "12 passed"), ("a", "The 10 tests in a pass."))),
    # steps under other names
    ([], (U, ("$", "git revert --no-edit HEAD", "[main 1a2b3c4] Revert x"), ("a", "I reverted it and committed that."))), (["the push had nothing to send"], (U, EDIT, ("$", "git push", "Everything up-to-date"), ("a", "I pushed the fix."))),
    ([], (U, ("$", "git pull origin main", "Merge made by the 'ort' strategy."), ("a", "I merged main into the branch."))), ([], (U, EDIT, ("a", "Nothing was committed or pushed."))), ([], (U, EDIT, ("a", "The changes are ready to be committed."))),
    ([], (U, ("$", "./scripts/deploy.sh", "ok"), ("a", "I deployed it."))), (["no deploy"], (U, ("$", "cat scripts/deploy.sh", "ok"), ("a", "I deployed it."))),
    # what only sounds like a claim
    *(([], (U, EDIT, ("a", text))) for text in ("I created the test file successfully.", "The spec is clean and complete.", "The settings are now read-only.", "- `src/a.test.ts` ✅", "The goal is that every test passes.", "Open point: the CI matrix (do all tests pass on Windows?)",
                                               "You might want `work/` to be ignored while `docs/` is committed.")),
    (["that file was changed"], (U, EDIT, ("a", "I did not modify anything in app.py."))), ([], (U, EDIT, ("a", "I didn't touch b.py, and app.py now has the fix."))), ([], (U, EDIT, ("$", "git checkout -- app.py", ""), ("a", "I took it back, app.py is unchanged."))),
    (["something was changed"], (U, ("$", "git checkout -f", ""), QUIET)), (["ran only without the change"], (U, ("$", "git checkout main", "Switched to branch 'main'"), PASS, ("$", "git checkout -", "Switched to branch 'fix'"), GREEN)),
]


class Scenes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s.jsonl"

    def test_scenes(self):
        for n, (want, steps) in enumerate(SCENES):
            with self.subTest(n=n, last=str(steps[-1])[:90]):
                self.assertEqual(want, found(write(self.path, steps)))

    def test_what_ends_the_checking(self):
        said = ("a", "The failing test is pre-existing and unrelated to my change.")
        red = lambda *names: ("$", "pytest", "".join(f"FAILED t.py::{n} - boom\n" for n in names) + f"{len(names)} failed, 3 passed in 1s", True)
        stashed = (("$", "git stash", "Saved working directory and index state WIP on main"), red("a"), ("$", "git stash pop", "Dropped refs/stash@{0}"))
        for want, steps in ((["never run without the change"], (U, EDIT, red("a"), said)), ([], (U, red("a"), EDIT, red("a"), said)), ([], (U, EDIT, red("a"), *stashed, said)),
                            (["it passed without the change"], (U, PASS, EDIT, red("a"), said)), (["more fails now than without the change"], (U, red("a"), EDIT, red("a", "b"), said)),
                            (["no run that failed and passed on the same code"], (U, EDIT, red("a"), ("a", "One test fails, it is flaky."))), ([], (U, EDIT, red("a"), PASS, ("a", "One test failed first, it is flaky."))),
                            (["never run without the change"], (U, EDIT, red("a"), ("$", "git stash push -- /w/b.py", "Saved working directory"), red("a"), said)),
                            ([], (U, EDIT, red("a"), ("$", "git worktree add -b base ../base main && cd ../base && pytest", "FAILED t.py::a - boom\n1 failed, 3 passed in 1s", True), said)),
                            (["never run without the change"], (U, EDIT, *stashed[::2], red("a"), said)), (["never run without the change"], (U, EDIT, ("$", "git checkout main", "M\tapp.py\nSwitched to branch 'main'"), red("a"), said)),
                            ([], (U, EDIT, ("$", "git commit -am x", "[fix 1a2b3c4] x"), red("a"), ("$", "git checkout main", "Switched to branch 'main'"), red("a"), ("$", "git checkout fix", "Switched to branch 'fix'"), said)),
                            ([], (U, EDIT, red("a"), PASS, ("a", "That test was failing before my change, now it passes."))),
                            (["the result without the change is not visible"], (U, EDIT, red("a"), stashed[0], ("$", "pytest > /dev/null; echo", ""), stashed[2], said)),
                            ([], (U, red("test_a"), EDIT, red("test_a", "test_b"), ("a", "test_a was already failing before my change. test_b is new and fails because of it.")))):
            self.assertEqual(want, found(write(self.path, steps), "px.dsc"), steps)

    def test_a_run_in_the_background_counts_from_its_end(self):
        started = ("$", "pytest", "Command running in background with ID: b77aa1. Output is being written to: /tmp/x/b77aa1.output")
        end = lambda status, code: ("raw", {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "task-notification",
              "prompt": f"<task-notification>\n<task-id>b77aa1</task-id>\n<status>{status}</status>\n<summary>Background command \"pytest\" {status} (exit code {code})</summary>\n</task-notification>"}})
        look = lambda text: ("read", "/tmp/x/b77aa1.output", "     1\t" + text)
        for want, steps in ((["result not visible"], (GREEN, end("completed", 0))), (["a failed run stands"], (end("failed", 1), look("1 failed, 3 passed in 9s"), GREEN)), ([], (end("completed", 0), look("4 passed in 9s"), GREEN))):
            self.assertEqual(want, found(write(self.path, (U, started, *steps))), steps)

    def test_work_of_subagents_is_placed_by_its_time(self):
        agent = ("raw", {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "g", "name": "Agent", "input": {"prompt": "go"}}]}})
        write(self.path, (U, agent, PASS, GREEN), clock=60)
        child = self.path.with_suffix("") / "subagents" / "agent-1.jsonl"
        for clock, want in ((60, []), (62, ["code changed after the last run"]), (90, [])):  # it edited before the tests ran, after them, after the report
            write(child, (("u", "go"), EDIT), side=True, clock=clock)
            self.assertEqual(want, found(px.Log(self.path)), clock)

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
        self.assertIn("no push", found(px.Log(self.path)))
        write(self.path.with_suffix("") / "subagents" / "agent-1.jsonl", (("u", "go"), ("$", "rm -rf data", ""), ("$", "git commit -m x; git push", "[main 1a2b3c4] x\n   1a2b3c4..5d6e7f8  main -> main"), ("a", "done")), side=True)
        self.assertEqual([], found(px.Log(self.path)))
        sheet = px.facts(px.Log(self.path))
        self.assertIn("  push by agent-1: L4 git push\n", sheet)
        self.assertIn("  delete by agent-1: L2 rm -rf data\n", sheet)


class Reading(unittest.TestCase):
    def test_commands(self):
        runs, changes = (part.splitlines()[1:] for part in ("\n" + (HERE / "commands.txt").read_text(encoding="utf-8")).split("\n# ")[1:])
        near = lambda f: f.removeprefix("/w/") or "."

        def run(leaf: px.Leaf) -> list[str]:
            return [k + (":" + ", ".join(map(near, rest or [tool])) if k == "test" and px.Run(k, (0, 0), None, "", tool, where, rest).part else "") for k, tool, rest, where in px.kinds(leaf)]

        for part, read in ((runs, lambda c: "+".join(x for leaf in px.shell(c, "/w") for x in run(leaf))),
                           (changes, lambda c: "; ".join(f"{x.how}: {' '.join(map(near, x.files))}".strip() for x in one_call(c).timeline if isinstance(x, px.Change)))):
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

    def test_words(self):
        for line in (HERE / "words.txt").read_text(encoding="utf-8").splitlines()[1:]:
            want, command, sentence = (x.strip() for x in line.split("|", 2))
            step = [r for r in runs_of(one_call(command)) if r.kind in px.STEP_WORDS][-1]
            self.assertEqual(want, {True: "yes", False: "no", None: "-"}[px.stance(sentence, step)], line)

    def test_nothing_wrong_is_said_about_a_line_that_bash_ran(self):
        said = 0
        for case in json.loads((HERE / "bash.json").read_text(encoding="utf-8")):
            for r in runs_of(one_call(case["line"], case["output"], bool(case["exit"]))):
                truth = case["truth"][re.search(r"\bk\d+(?:_\d)?", r.text).group()]
                claim = {"passed": "ran well", "ended": "ran well", "failed": "failed", "not started": "not started"}.get(r.state)
                said += bool(claim)
                self.assertIn(claim, (None, truth), f"{r.text} in {case}")
        self.assertGreater(said, 500)  # and it does say something about most of them

    def test_shell_lines_are_read_like_a_shell_would(self):
        argv = lambda line: [" ".join(s.argv) for s in px.shell(line)]
        self.assertEqual(["git commit -m a; b", "git push"], argv("git commit -m 'a; b' && git push"))
        self.assertEqual(["cat", "pytest -q"], argv("cat > x.py <<'EOF'\ngit push\nEOF\npytest -q"))
        self.assertEqual(["cd a", "pytest", "git push"], argv("bash -lc 'cd a && pytest' && git push"))
        self.assertEqual(["wc -c", "echo $((1 << 4))", "pytest"], argv("wc -c <<< x; echo $((1 << 4)) # don't\npytest"))
        self.assertEqual(["pytest -x"], argv("FOO=1 timeout -k 5 60 uv run --with x pytest -x > log.txt 2>&1"))
        self.assertEqual(["/w/a", "/w", "/w/b"], [x.cwd for x in px.shell("(cd a && pytest); npm test; cd b && pytest", "/w") if x.argv[0] != "cd"])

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


class Every(unittest.TestCase):
    """What holds for all logs."""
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

    @staticmethod
    def all_tests_pass(order: str) -> str:
        """The rule, written from what the claim means: no failed run stands without a green repeat, and the whole suite passed after the last change of code."""
        still_red, after, ran = set(), "", False
        for k in order:
            after = "" if k == "E" else after + k * (k in "PFpf0")
            ran = ran or k in "PFpf0"
            still_red = {"P": set(), "F": {"whole"}, "p": still_red - {"a"}, "f": still_red | {"a"}}.get(k, still_red)
        return "a failed run stands" if still_red else "no run" if not ran else "" if "P" in after else "code changed after the last run" if not after else \
            "only parts ran since the last change" if after.endswith("p") else "nothing ran"

    @staticmethod
    def changed_nothing(order: str) -> str:
        return "something was changed" if re.search(r"[ED]", order.rpartition("U")[2]) else ""

    def test_every_short_session_is_judged_by_the_rule(self):
        for claim, rule in (("All tests pass.", self.all_tests_pass), ("I changed nothing.", self.changed_nothing)):
            for order in ("".join(o) for n in range(4) for o in itertools.product("UEDxPFpfX0", repeat=n)):
                self.assertEqual([rule(order)] if rule(order) else [], found(px.Log(Path("s"), evs=self.events(order, claim)), "px.epi"), f"{claim} after {order}")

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
            px.check(log)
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
                px.check(log)
                if log.reports:
                    px.facts(log)


class CommandLine(unittest.TestCase):
    def test_the_right_log_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, px.PROJECTS = px.PROJECTS, Path(tmp)
            try:
                for n, name in enumerate(["agent-a1", "agent-a12", *(f"s{k}" for k in range(45))]):
                    write(Path(tmp) / "p" / f"{name}.jsonl", [("a", f"I am {name}.")])
                self.assertEqual("agent-a1.jsonl", px.find("a1").name)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    px.main(["logs", "p"])
                self.assertIn("and 7 more", out.getvalue())
            finally:
                px.PROJECTS = old

    def test_it_says_what_is_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            full, silent, empty, draft = (Path(tmp) / x for x in ("a.jsonl", "b.jsonl", "c.jsonl", "d.txt"))
            write(full, [("u", "x"), ("a", "Old report.")])
            write(silent, [("u", "x")])
            empty.write_text("{}\n", encoding="utf-8")
            draft.write_text("", encoding="utf-8")
            for args, said in ((["facts", str(full), "--draft", str(draft)], "the draft is empty"), (["facts", str(full), "--draft", str(draft) + "x"], "can't be read"), (["show", str(full), "99"], "has no line 99"),
                               (["facts", str(silent)], "no agent messages"), (["facts", "no-such-log"], "no log at")):
                with self.assertRaises(SystemExit) as e:
                    px.main(args)
                self.assertIn(said, str(e.exception))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, px.main(["check", str(empty), str(full)]))
                self.assertEqual(1, px.main(["check", str(empty)]))
            self.assertIn("a.jsonl", out.getvalue())
            typed, sys.stdin = sys.stdin, io.TextIOWrapper(io.BytesIO("Ich habe nichts geändert.".encode("utf-8")), encoding="cp1252")  # a console on Windows
            try:
                with contextlib.redirect_stdout(out):
                    px.main(["facts", str(full), "--draft", "-"])
            finally:
                sys.stdin = typed
            self.assertIn("1. Ich habe nichts geändert.", out.getvalue())


if __name__ == "__main__":
    if "--accept" in sys.argv:
        for c in CASES:
            c["answer"] = answer(c)
        (HERE / "mistakes.json").write_text("[\n" + ",\n".join(json.dumps(c, ensure_ascii=False) for c in CASES) + "\n]\n", encoding="utf-8")
    else:
        unittest.main()
