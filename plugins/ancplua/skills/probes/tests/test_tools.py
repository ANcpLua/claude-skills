"""Every tool on a case where it has to say yes and on one where it has to say no. No network, no model, nothing outside a temporary folder.

    python3 -m unittest discover -s tests          about 40 seconds; also with /usr/bin/python3 (3.9) on a Mac
"""
import ast
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True


def tool(name, *args, stdin="", cwd=ROOT, **env):
    """(exit status, everything it printed)"""
    r = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / f"{name}.py"), *map(str, args)], cwd=str(cwd), input=stdin.encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env})
    return r.returncode, r.stdout.decode("utf-8", "replace")


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Case(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.box = Path(box.name).resolve()

    def file(self, name, text):
        path = self.box / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class Bites(Case):
    GREEN = "from shop import free\nassert free(20)\nassert not free(5)\n"

    def shop(self, tests=GREEN, code="def free(n):\n    return n >= 10\n"):
        self.file("shop.py", code)
        self.file("check.py", tests)
        return self.box

    def bites(self, *bugs, command=("check.py",), **more):
        return tool("bites", self.box, *(x for bug in bugs for x in ("--bug", *bug)), "--", sys.executable, *command, **more)

    def test_a_bug_that_no_test_sees_is_named_and_one_that_is_seen_too(self):
        self.shop()
        end, out = self.bites(("shop.py", ">= 10", "> 10"), ("shop.py", ">= 10", "<= 10"))
        self.assertRegex(out, r"(?m)^NOT NOTICED  shop.py:2  >= 10  ->  > 10$")
        self.assertRegex(out, r"(?m)^noticed      shop.py:2  >= 10  ->  <= 10  \S")
        self.assertIn("1 of 2 bugs would go through", out)
        self.assertEqual(end, 1)
        self.shop(self.GREEN + "assert free(10)\n")
        self.assertEqual(self.bites(("shop.py", ">= 10", "> 10"))[0], 0, "the test that was missing")
        self.assertEqual((self.box / "shop.py").read_text(), "def free(n):\n    return n >= 10\n", "the folder itself stays as it was")

    def test_red_from_the_start_or_red_at_the_end_proves_nothing(self):
        self.shop("import shop\nassert shop.free(3), 'three is free'\n")
        end, out = self.bites(("shop.py", ">= 10", "> 10"))
        self.assertEqual((end, "as it is: RED" in out, "three is free" in out, "NOTICED" in out), (2, True, True, False), out)
        self.shop("import pathlib\nn = pathlib.Path('n')\nn.write_text(n.read_text() + 'x' if n.exists() else 'x')\nassert len(n.read_text()) < 2, 'only once'\n")
        end, out = self.bites(("shop.py", ">= 10", "> 10"))
        self.assertEqual((end, "once more: RED" in out), (2, True), out)

    def test_a_file_that_the_tests_never_load(self):
        self.shop()
        self.file("other.py", "limit = 5\n")
        end, out = self.bites(("other.py", "5", "6"))
        self.assertEqual((end, "NOT READ     other.py:1" in out, "would go through" in out), (1, True, False), out)
        apart = ("-c", "import sys; sys.path.pop(0); import shop; assert shop.free(20)")
        with tempfile.TemporaryDirectory() as installed:
            Path(installed, "shop.py").write_text("def free(n):\n    return n >= 10\n")
            self.assertIn("NOT READ", self.bites(("shop.py", ">= 10", "<= 10"), command=apart, PYTHONPATH=installed)[1], "an installed copy is loaded")
        self.assertEqual(self.bites(("shop.py", ">= 10", "<= 10"), command=apart, PYTHONPATH=str(self.box))[0], 0, "a path to the folder leads to the copy")

    def test_a_test_that_takes_a_crash_for_its_answer_is_named_as_one_possibility(self):
        self.file("hint.py", "import sys\nsys.exit('give a name' if len(sys.argv) < 2 else 0)\n")
        self.file("check.py", "import subprocess, sys\nassert subprocess.run([sys.executable, 'hint.py'], stderr=subprocess.DEVNULL).returncode == 1\n")
        end, out = self.bites(("hint.py", "len(sys.argv)", "len(sys.argb)"))
        self.assertEqual((end, "take the crash for the answer they want" in out), (1, True), out)

    def test_no_name_of_the_folder_leads_back_to_the_original(self):
        """Each of these once wrote the bug into the folder itself, or ran the tests there."""
        box, near = self.box / "app", self.box / "app-tools"
        for name, text in (("app/real/shop.py", "def free(n):\n    return n >= 10\n"), ("app-tools/run.py", "import runpy, sys\nsys.path.insert(0, '.')\nrunpy.run_path('check.py')\n"),
                           ("app/check.py", "import pathlib\npathlib.Path(__file__).with_name('ran').touch()\nimport sys\nsys.path.insert(0, 'link')\nimport shop\nassert shop.free(10)\n")):
            self.file(name, text)
        (box / "link").symlink_to(box / "real")
        (self.box / "other").symlink_to(box)
        subprocess.run(["git", "init", "-q", str(box)])
        before = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in box.rglob("*") if f.is_file() and ".git" not in f.parts}
        for folder, file, command in ((box, box / "real/shop.py", "check.py"), (box, "link/shop.py", "check.py"), (self.box / "other", "real/shop.py", self.box / "other/check.py"),
                                      (box, "real/shop.py", box / "check.py"), (box, "real/shop.py", near / "run.py")):
            end, out = tool("bites", folder, "--bug", file, ">= 10", "> 10", "--", sys.executable, command)
            self.assertEqual((end, "these tests notice the bug" in out), (0, True), f"{folder} {file} {command}\n{out}")
        end, out = tool("bites", box, "--bug", near / "run.py", "check", "chek", "--", sys.executable, "check.py")
        self.assertEqual((end != 0, "not in the copy" in out), (True, True), out)
        self.assertEqual({f: (f.read_bytes(), f.stat().st_mtime_ns) for f in box.rglob("*") if f.is_file() and ".git" not in f.parts}, before)

    def test_installed_packages_come_along_and_lead_into_the_copy(self):
        for name, text in (("packages/core/shop.py", "def free(n):\n    return n >= 10\n"), (".gitignore", "node_modules\n.venv\n"), ("package.json", "{}"), ("node_modules/x/a.py", "limit = 1\n"),
                           (".venv/bin/check", f"#!{sys.executable}\nimport sys\nsys.path[:0] = ['{self.box}/packages/core', 'node_modules/x']\nimport shop, a\nassert shop.free(10) and a.limit == 1\n")):
            self.file(name, text).chmod(0o555)
        (self.box / "node_modules/core").symlink_to("../packages/core")
        subprocess.run(["git", "init", "-q", str(self.box)])
        for file, old, new in (("packages/core/shop.py", ">= 10", "> 10"), ("node_modules/core/shop.py", ">= 10", "> 10"), ("node_modules/x/a.py", "1", "2")):
            end, out = tool("bites", self.box, "--bug", file, old, new, "--", ".venv/bin/check")
            self.assertEqual((end, "these tests notice the bug" in out), (0, True), out)
        self.assertEqual((self.box / "node_modules/x/a.py").read_text(), "limit = 1\n")

    def test_what_cannot_start_and_what_never_lets_go(self):
        self.shop()
        end, out = tool("bites", self.box, "--bug", "shop.py", ">= 10", "> 10", "--", "no-such-runner", "check.py")
        self.assertEqual((end, "RED, so nothing is proven. no-such-runner" in out), (2, True), out)
        began = time.time()
        self.assertEqual(tool("bites", self.box, "--bug", "shop.py", ">= 10", "<= 10", "--", f"sleep 20 & {sys.executable} check.py")[0], 0, "a program that stays behind")
        self.assertLess(time.time() - began, 15)
        self.file("busy.sh", f"[ -e tried ] || {{ touch tried; exit 75; }}\n{sys.executable} check.py\n")
        self.assertEqual(tool("bites", self.box, "--bug", "shop.py", ">= 10", "<= 10", "--", "sh", "busy.sh")[0], 0, "75 says: try again later")
        for more, says in ((("--with", "nothing"), "is not in"), (("--with", "/etc"), "is not in")):
            self.assertIn(says, tool("bites", self.box, "--bug", "shop.py", ">= 10", "> 10", *more, "--", "true")[1])

    def test_a_bug_that_does_not_build_says_nothing(self):
        self.shop()
        end, out = self.bites(("shop.py", "return n", "return return n"))
        self.assertEqual((end, "NO TEST RAN" in out, "SyntaxError" in out, "would go through" in out), (1, True, True, False), out)

    def test_a_compiler_error_that_a_red_test_quotes_is_no_broken_build(self):
        self.shop(tests="from shop import free\nimport sys\nfree(10) or sys.exit('failed Free_from_ten (3ms)\\n  error WD8302: free fails for some inputs')\n")
        end, out = self.bites(("shop.py", ">= 10", "> 10"))
        self.assertEqual((end, "noticed      shop.py" in out, "NO TEST RAN" in out), (0, True, False), out)
        self.file("check.py", "from shop import free\nimport sys\nfree(10) or sys.exit('Shop.cs(3,5): error CS1002: ; expected')\n")
        end, out = self.bites(("shop.py", ">= 10", "> 10"))
        self.assertEqual((end, "NO TEST RAN" in out), (1, True), out)

    def test_a_run_without_an_end_proves_nothing(self):
        """It may be the bug that loops, and it may be a run that waited for a free slot."""
        self.shop(code="def free(n):\n    k = n\n    while k > 10:\n        k -= 1\n    return n >= 10\n")
        end, out = tool("bites", self.box, "--bug", "shop.py", "k -= 1", "k += 1", "--timeout", 2, "--", sys.executable, "check.py")
        self.assertEqual((end, "NO END       shop.py:4" in out, "these tests notice" in out), (1, True, False), out)

    def test_a_run_with_a_bug_gets_three_times_the_first_run_and_half_a_minute(self):
        self.shop("import time\ntime.sleep(1)\nfrom shop import free\nassert free(10)\n")
        bites, limits, wait = module("bites"), [], subprocess.Popen.wait
        with mock.patch.object(sys, "argv", ["bites.py", str(self.box), "--bug", "shop.py", ">= 10", "> 10", "--", sys.executable, "check.py"]), \
             mock.patch.object(subprocess.Popen, "wait", lambda p, timeout=None: limits.append(timeout) or wait(p, timeout)), \
             mock.patch.object(bites.signal, "signal"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bites.main(), 0)
        self.assertTrue(33 < max(filter(None, limits)) < 39, limits)

    def test_the_old_text_has_to_stand_there_once(self):
        self.shop()
        for bug, says in ((("shop.py", "nn", "m"), "0 times"), (("shop.py", "n", "m"), "3 times"), (("no.py", "a", "b"), "not in the copy"), (("shop.py", ">=", ">="), "no bug")):
            end, out = self.bites(bug)
            self.assertEqual((end != 0, says in out, "as it is" in out), (True, True, False), out)

    def test_in_a_checkout_the_whole_repository_comes_along_and_ignored_files_only_when_named(self):
        self.shop()
        for name, text in ((".gitignore", "secret\n"), ("sub/test.py", "import sys\nsys.path.insert(0, '..')\nimport shop, pathlib\nassert shop.free(10)\nassert pathlib.Path('secret').exists(), 'no secret'\n"), ("sub/secret", "x")):
            self.file(name, text)
        git = lambda *a: subprocess.run(["git", "-C", str(self.box), *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode()
        git("init", "-q")
        git("add", "shop.py")
        before = git("status", "--porcelain")
        call = lambda *more: tool("bites", self.box / "sub", "--bug", "../shop.py", ">= 10", "> 10", *more, "--", sys.executable, "test.py")
        self.assertIn("RED, so nothing is proven. AssertionError: no secret", call()[1])
        end, out = call("--with", "secret")
        self.assertEqual((end, "these tests notice the bug" in out), (0, True), out)
        self.assertEqual(git("status", "--porcelain"), before)

    def test_a_pipe_does_not_hide_a_red_run(self):
        self.shop()
        end, out = tool("bites", self.box, "--bug", "shop.py", ">= 10", "<= 10", "--", f"{sys.executable} check.py 2>&1 | tail -3")
        self.assertEqual((end, "noticed" in out), (0, True), out)

    def test_the_line_names_the_red_test(self):
        said = {"unittest": "ok\nFAIL: test_a (x.T.test_a)\nAssertionError: 1 != 2\nFAILED (failures=1)", "pytest": "E   assert 1 == 2\n=== short test summary info ===\nFAILED t.py::test_a - assert 1 == 2\n=== 1 failed in 0.1s ===",
                "mstest": "failed test_a (12ms)\n  Assert.AreEqual failed. Expected:<1>. Actual:<2>.\nTest run summary: Failed!\n  failed: 1", "go": "--- FAIL: test_a (0.00s)\n    x_test.go:9: got 1\nFAIL\nexit status 1"}
        self.shop()
        for runner, text in said.items():
            self.file("run.py", f"import shop\nif not shop.free(10):\n    print({text!r})\n    raise SystemExit(1)\n")
            self.assertRegex(self.bites(("shop.py", ">= 10", "> 10"), command=("run.py",))[1], r"noticed .*->  > 10  .*test_a", runner)


class Proven(Case):
    def test_every_example_in_this_repository_prints_what_it_says(self):
        texts = [*sorted((ROOT / "tools").glob("*.py")), ROOT / "SKILL.md", ROOT / "README.md", *sorted((ROOT / "references").glob("*.md"))]
        end, out = tool("proven", *(t.relative_to(ROOT) for t in texts))
        self.assertEqual(end, 0, out)
        for t in (ROOT / "tools").glob("*.py"):
            self.assertRegex(out, rf"{t.name}: [1-9]\d* examples", "each tool shows one")

    def test_a_changed_number_or_a_private_word_stops_the_sending(self):
        note = "It prints:\n\n    $ echo 2 red\n    2 red\n"
        self.assertIn("sent!", tool("proven", self.file("a.md", note), "--", "sh", "-c", "cat > /dev/null; echo sent!")[1])
        end, out = tool("proven", self.file("b.md", note.replace("    2 red\n", "    3 red\n")), "--", "echo", "sent!")
        self.assertEqual((end, "not sent" in out, "sent!" in out), (1, True, False), out)
        self.assertIn("private: 'Acme' on line 5", tool("proven", self.file("c.md", note + "for Acme\n"), "--private", "acme|zeta", "--", "echo", "sent!")[1])
        self.assertEqual(tool("proven", self.file("d.md", note + "acmeology\n"), "--private", "acme")[0], 0, "whole words only")
        self.assertIn("private: 'ACME' on line 5", tool("proven", self.file("e.md", note + "set ACME_KEY\n"), "--private", "acme", "--", "echo", "sent!")[1])

    def test_a_silent_failure_and_a_text_without_an_example_prove_nothing(self):
        for text in ("\n    $ false\n", "\n    % make\n    done\n"):
            end, out = tool("proven", self.file("a.md", text), "--", "echo", "sent!")
            self.assertEqual((end, "not sent" in out, "sent!" in out), (1, True, False), out)
        self.assertEqual(tool("proven", self.file("b.md", "\n    $ true\n"))[0], 0)
        began = time.time()
        self.assertIn("no end within 1 s", tool("proven", self.file("c.md", "\n    $ sleep 30 | cat\n"), "--timeout", 1)[1])
        self.assertLess(time.time() - began, 15)

    def test_dots_blank_lines_and_longer_commands(self):
        text = "```\n$ printf 'a\\n\\nb 17 c\\nd\\n'\na\n\nb ... c\n...\n$ cat <<E\n> x\n> E\nx\n```\nNot output.\n"
        self.assertEqual(tool("proven", self.file("a.md", text))[0], 0)
        self.assertEqual(tool("proven", self.file("b.md", text.replace("b ... c", "b ... e")))[0], 1)


    def test_dots_end_where_a_line_ends(self):
        for prints, says, end in (("13 errors", "...\n    3 errors", 1), ("a\\n3 errors", "...\n    3 errors", 0), ("3 errors", "...\n    3 errors", 0), ("a\\nb", "a\n    ...", 0), ("a\\nb", "...", 0)):
            with self.subTest(prints=prints, says=says):
                self.assertEqual(tool("proven", self.file("a.md", f"    $ printf '{prints}\\n'\n    {says}\n"))[0], end)


class Unseen(Case):
    def test_agreement_means_little_is_left_and_loners_mean_much(self):
        same = "\n".join(f"f{n}: a b c d e" for n in range(66)) + "\nlast: a b c\n"
        self.assertIn("about 0 more", tool("unseen", stdin=same)[1])
        self.assertIn("about 9 more", tool("unseen", stdin="\n".join(f"f{n}: {'ab'[n % 2]}" for n in range(9)) + "\nshared: a b")[1])

    def test_the_ways_in_which_people_write_such_a_list(self):
        self.assertIn("2 findings by 2 readers; found by one: 0, by two: 2", tool("unseen", stdin="# a note: by nobody\ncrash #12 in a: Ann, ben\nslow: ann\nSlow: ben\n")[1])
        end, out = tool("unseen", stdin="x: a b\nno colon here\n")
        self.assertEqual((end, "line 2 doesn't say" in out), (1, True), out)
        self.assertIn("by 4 readers", tool("unseen", "--readers", 4, stdin="x: a b\ny: a\n")[1])

    def test_one_reader_gives_no_estimate(self):
        end, out = tool("unseen", stdin="x: a\ny: a\n")
        self.assertEqual(end, 1)
        self.assertIn("no estimate", out)

    def test_three_who_have_nothing_in_common_are_told_so_too(self):
        self.assertIn("no two have anything in common", tool("unseen", stdin="x: a\ny: b\nz: c\n")[1])
        self.assertNotIn("in common", tool("unseen", stdin="x: a b c\ny: b\nz: c\n")[1])


class Recheck(Case):
    ASK = [{"name": "adds wrongly", "file": "m.py", "anchor": "return a - b", "show": "python3 -B -c 'import m; print(m.add(2, 1))'", "wrong": "^1$", "right": "^3$"}]

    def test_two_commits_of_a_repository(self):
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=str(self.box), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        git("init", "-q")
        self.file("m.py", "def add(a, b):\n    return a - b\n")
        git("add", "."), git("commit", "-qm", "one")
        self.file("m.py", '"""Sums."""\n\n\ndef add(a, b):\n    return a + b\n')
        git("commit", "-qam", "two")
        asked = self.file("f.json", json.dumps(self.ASK))
        end, out = tool("recheck", asked, "HEAD~1", "HEAD", cwd=self.box)
        self.assertEqual(end, 0, out)
        self.assertRegex(out, r"adds wrongly +HOLDS +line 2 +GONE +code gone")
        self.assertEqual(tool("recheck", asked, "HEAD", "HEAD~1", cwd=self.box)[0], 1, "the last version counts")

    def test_a_question_that_nothing_answers_is_not_a_mended_finding(self):
        self.file("v/m.py", "def plus(a, b):\n    return a - b\n")
        end, out = tool("recheck", self.file("f.json", json.dumps(self.ASK)), self.box / "v")
        self.assertEqual(end, 1)
        self.assertRegex(out, r"UNCLEAR +line 2\n  v prints: AttributeError")


    def test_a_finding_without_an_answer_for_the_mended_state_is_sent_back(self):
        end, out = tool("recheck", self.file("f.json", json.dumps([{k: v for k, v in self.ASK[0].items() if k != "right"}])), self.box)
        self.assertEqual((end, "'adds wrongly' has no right" in out), (1, True), out)


class Worse(Case):
    def both(self, old, new, *more):
        a, b = self.file("old", old), self.file("new", new)
        return tuple(tool("worse", "--of", of, *more, a, b) for of in ("checker", "program"))

    def test_times_and_places_are_no_difference(self):
        for end, out in self.both("ok in 1.20 s at 0x7f00aa in /tmp/a1 on 2026-01-02T10:00:00Z\n", "ok in 3.4 s at 0x7f11bb in /tmp/b2 on 2026-01-03T11:00:00Z\n"):
            self.assertEqual((end, out), (0, f"0 lines differ; none of them got worse for a {'checker' if 'checker' in out else 'program'}\n"))

    def test_a_test_named_after_an_error_can_turn_red_too(self):
        (c, _), (p, program) = self.both("test_parse_error PASSED\nRead_ThrowsFormatException Passed\n", "test_parse_error FAILED\nRead_ThrowsFormatException Failed\n")
        self.assertEqual((p, program.count("turned red")), (1, 2), program)
        self.assertIn("2 of them got worse", program)

    def test_each_direction_harms_one_of_the_two(self):
        (c, checker), (p, program) = self.both("== one\nlint: 2 errors\n", "== one\nlint: passed\n")
        self.assertEqual((c, p), (1, 0), checker + program)
        self.assertIn("turned green, under `== one`", checker)
        (c, checker), (p, program) = self.both("== one\ntest: passed\n", "== one\ntest: 1 failed\n")
        self.assertEqual((c, p), (0, 1), checker + program)
        self.assertIn("turned red", program)

    def test_no_failures_is_not_red_and_a_vanished_line_counts(self):
        (c, _), (p, _) = self.both("5 passed, 0 failed\n", "6 passed, no errors\n")
        self.assertEqual((c, p), (0, 0))
        (c, checker), _ = self.both("== a\nbuild failed\n== b\nx\n", "== a\n== b\nx\n")
        self.assertIn("a failure is gone, under `== a`", checker)

    def test_numbers_of_failures_and_successes(self):
        for old, new, harm in (("lint: 5 errors", "lint: 1 error", "fewer failures"), ("Failed: 0, Passed: 5", "Failed: 2, Passed: 3", "turned red"),
                               ("1 failed, 9 passed", "4 failed, 6 passed", "more failures"), ("12 passed", "3 passed", "fewer successes")):
            (c, checker), (p, program) = self.both(old + "\n", new + "\n")
            self.assertEqual((c, p), (1, 0) if harm == "fewer failures" else (0, 1), old)
            self.assertIn(harm, checker if c else program)
        self.assertEqual([end for end, _ in self.both("3 passed\n", "12 passed\n")], [0, 0])

    def test_colours_and_the_words_of_other_test_runners(self):
        for old, new in (("test \x1b[31mfailed\x1b[0m", "test \x1b[32mpassed\x1b[0m"), ("not ok 3 - adds", "ok 3 - adds"), ("✗ adds", "✓ adds"), ("5 passed", "0 passed")):
            (c, checker), (p, program) = self.both(old + "\n", new + "\n")
            self.assertEqual((c, p), (0, 1) if old == "5 passed" else (1, 0), old + checker + program)

    def test_a_lost_failure_is_not_paired_with_the_twin_of_another_line(self):
        (c, checker), _ = self.both("test alpha: failed\ntest beta: passed\n", "test beta: failed\n")
        self.assertEqual(c, 1, checker)
        self.assertRegex(checker, r"a failure is gone.*\n +before: test alpha: failed")

    def test_own_words(self):
        (c, checker), _ = self.both("door: open\n", "door: shut\n", "--red", "open", "--green", "shut")
        self.assertIn("turned green", checker)

    def test_another_failure_in_the_place_of_one_is_shown_and_more_words_about_it_are_not(self):
        (c, checker), (p, program) = self.both("FAIL: test_sum\n", "FAIL: test_product\n")
        self.assertEqual((c, p), (1, 1), checker + program)
        self.assertIn("another failure", checker)
        (c, checker), (p, program) = self.both("push: rejected\n", "push: rejected (fetch first)\n")
        self.assertEqual((c, p), (0, 0), checker + program)

    def test_the_name_of_an_exception_is_red(self):
        (c, _), (p, program) = self.both("result: 42\n", "ValueError: no number\n")
        self.assertEqual((c, p), (0, 1), program)


class Standins(Case):
    def ways(self, line, *more):
        """{statuses of the calls: (status of the line, what it printed)}"""
        end, out = tool("standins", line, *more)
        self.assertEqual(end, 0, out)
        rows = re.findall(r"^((?:[\d-]+  )+)(\d+|no end)(?:  (.*))?$", out, re.M)
        return {tuple(ran.split()): (last, said) for ran, last, said in rows}, out

    def test_a_pipe_hides_red_tests_and_pipefail_does_not(self):
        line = "pytest -q | tail -1 && git push"
        self.assertEqual(sorted(self.ways(line)[0]), [("0", "0"), ("0", "1"), ("1", "0"), ("1", "1")])
        self.assertEqual(sorted(self.ways("set -o pipefail; " + line)[0]), [("0", "0"), ("0", "1"), ("1", "-")])

    def test_export_swallows_a_status_and_a_plain_assignment_does_not(self):
        self.assertIn(("1", "0"), self.ways("export V=$(build) && push")[0])
        self.assertIn(("1", "-"), self.ways("V=$(build) && push")[0])

    def test_nothing_real_is_started_or_written(self):
        mark = f"probes-{os.getpid()}"
        rows, out = self.ways(f"cd /tmp && touch /tmp/{mark} && echo x > /tmp/{mark}.log && /usr/bin/touch /tmp/{mark}.2; git init /tmp/{mark}.git")
        self.assertEqual([p for p in Path("/tmp").glob(mark + "*")], [])
        self.assertIn("a = cd tmp", out)

    def test_loops_end_and_statuses_can_be_given(self):
        rows, out = self.ways("until pytest; do sleep 5; done", "--most", "5")
        self.assertIn("at least", out)
        rows, _ = self.ways("pytest; [ $? -gt 1 ] && push", "--status", "0,1,2")
        self.assertEqual({k[0]: k[1] for k in rows if k[0] != "2"}, {"0": "-", "1": "-"})
        self.assertIn("no end", self.ways("while true; do :; done; git push", "--timeout", "1")[1])

    def test_a_sourced_file_a_long_word_and_a_way_out_of_the_folder(self):
        self.assertIn(("0", "0"), self.ways("set -e; . ./env.sh; push")[0])
        self.assertIn(("1", "-"), self.ways("set -e; . ./env.sh; push")[0])
        self.assertIn(("0",), self.ways(f"push {'a' * 400}")[0])
        self.ways("push > ../../../../probes-leak.txt")
        self.assertFalse((Path(tempfile.gettempdir()) / "probes-leak.txt").exists())

    def test_what_a_call_prints_and_scripts_by_their_path(self):
        self.assertEqual(self.ways('[ -z "$(git status --porcelain)" ] && ./release.sh', "--prints", "git status --porcelain=")[0][("0", "0")][0], "0")
        self.assertIn("b = release.sh", self.ways('[ -n "$(git status --porcelain)" ] && ./release.sh')[1])


    def test_a_line_that_sets_its_path_still_starts_nothing_real(self):
        for line in ("export PATH=/usr/local/bin:/usr/bin:/bin; uname -s", "PATH=/usr/bin:$PATH uname -s", "PATH+=:/usr/bin; u=una; ${u}me -s",
                     "env -i uname -s", "env -u PATH uname -s", "command -p uname -s", "env PATH=/usr/bin:/bin uname -s"):
            with self.subTest(line):
                out = self.ways(line)[1]
                self.assertNotIn(os.uname().sysname, out)
                self.assertIn("a = uname -s" if "una;" not in line else "ways in", out)

    def test_a_path_behind_a_colon_or_a_default_stays_inside(self):
        mark = f"probes-colon-{os.getpid()}"
        self.ways(f'LOG=${{LOG:-/tmp/{mark}}}; echo x > "$LOG"; echo x > "${{A:-b}}"; B=a:/tmp/{mark}.2; echo x > "${{B#a:}}"')
        self.assertEqual([p for p in Path("/tmp").glob(mark + "*")], [])
        self.assertIn("a = curl https://tmp/x", self.ways("curl https://tmp/x")[1])

    def test_the_same_call_twice_has_two_letters(self):
        self.assertEqual(self.ways("a x; a x; b")[0][("0", "0", "0")][1], "<a> / <b> / <c>")
        self.assertEqual(self.ways("a x > /dev/null; a x")[0][("0", "0")][1], "<b>")

    def test_a_call_with_an_equals_sign_can_print(self):
        self.assertEqual(self.ways("tool --as=json", "--prints", "tool --as=json=one=two")[0][("0",)][1], "one=two")

    def test_a_grep_behind_a_call_does_not_find_the_status_that_the_call_was_given(self):
        rows, out = self.ways("mycheck | grep -q 1 && rollback")
        self.assertEqual((sorted(rows), "rollback" in out), ([("0",), ("1",)], False), out)


class Witness(Case):
    def test_blind_for_what_a_filter_leaves_out(self):
        self.file("d/a.py", "x = 1\ny = 2\n"), self.file("d/run", "#!/bin/sh\n"), self.file("d/.hidden/b.yml", "k: v\n")
        end, out = tool("witness", self.box / "d", "eval(x)", "grep -rl --include='*.py' 'eval(' .")
        self.assertEqual(end, 1)
        self.assertEqual(sorted(re.findall(r"^(BLIND|seen) +(\S+)", out, re.M)), [("BLIND", ".hidden/b.yml"), ("BLIND", "run"), ("seen", "a.py")])
        self.assertEqual(tool("witness", self.box / "d", "eval(x)", "grep -r 'eval(' .")[0], 0)
        self.assertEqual((self.box / "d/a.py").read_text(), "x = 1\ny = 2\n", "the folder itself stays as it was")

    def test_a_link_out_of_the_folder_brings_what_it_leads_to(self):
        self.file("d/rules.txt", "eval\n"), self.file("d/pkg/src/a.py", "x = 1\n")
        (self.box / "d/pkg/rules.txt").symlink_to("../rules.txt"), (self.box / "d/pkg/b.py").symlink_to(self.box / "d/rules.txt")
        subprocess.run(["git", "init", "-q", str(self.box / "d")])
        out = tool("witness", self.box / "d/pkg", "eval(x)", "echo more >> b.py; grep -rnf rules.txt src")[1]
        self.assertIn("seen src/a.py", " ".join(out.split()))
        self.assertEqual((self.box / "d/rules.txt").read_text(), "eval\n", "what the check writes stays in the copy")

    def test_a_line_in_one_file(self):
        log = self.file("log", "a\nb\nc\n")
        self.assertEqual(re.findall(r"^(BLIND|seen) +(.+)$", tool("witness", log, "boom", "tail -2 log | grep boom")[1], re.M), [("BLIND", "first"), ("BLIND", "in the middle"), ("seen", "last")])

    def test_output_that_always_changes_does_not_count_as_seeing(self):
        self.file("d/a.txt", "a\n")
        always = "python3 -c 'import uuid; print(uuid.uuid4())'"
        self.assertIn("UNSURE a.txt", tool("witness", self.box / "d", "boom", always)[1])
        self.assertIn("seen   a.txt", tool("witness", self.box / "d", "boom", always + "; grep -r boom .")[1], "the rest of its output still counts")

    def test_an_id_whose_groups_have_no_digit_is_no_new_output(self):
        self.file("d/a.txt", "a\n")
        ids = self.file("ids", "0a1b2c3d-1a2b-4c3d-8e4f-0a1b2c3d4e5f\n1b2c3d4e-2b3c-4d5e-9f0a-1b2c3d4e5f6a\n" + "2c3d4e5f-cdef-4abc-abcd-2c3d4e5f6a7b\n" * 9)
        always = f"head -1 {ids}; sed 1d {ids} > {ids}.new; mv {ids}.new {ids}"      # an id for each run, the later ones with groups of letters
        self.assertIn("UNSURE a.txt", tool("witness", self.box / "d", "boom", always)[1])

    def test_a_check_that_minds_anything_new_has_not_seen_the_line(self):
        code = self.file("d/a.py", "def f():\n    return 1\n")
        self.assertIn("ANY    a.py", tool("witness", code.parent, "x = eval(y)", "wc -l a.py")[1])
        end, out = tool("witness", code.parent, "x = = eval(y)", "python3 -B -c 'import ast; ast.parse(open(\"a.py\").read())' 2>&1 | tail -1", "--control", "x = = 1")
        self.assertEqual((end, "ANY    a.py" in out), (1, True), out)
        self.assertEqual(tool("witness", code.parent, "x = eval(y)", "grep -n eval a.py", "--control", "x = 1")[0], 0)

    def test_an_empty_folder_proves_nothing(self):
        (self.box / "d").mkdir()
        end, out = tool("witness", self.box / "d", "boom", "grep -r boom .")
        self.assertEqual((end, "nothing is proven" in out, "means something" in out), (1, True, False), out)

    def test_a_check_that_does_not_run_there_says_nothing(self):
        self.file("d/a.txt", "a\n")
        end, out = tool("witness", self.box / "d", "boom", "./scan.sh d")
        self.assertEqual((end, "doesn't run inside the copy" in out), (1, True), out)

    def test_inside_a_hook_the_index_of_the_repository_stays_as_it_was(self):
        self.file("d/a.py", "x = 1\n"), self.file("other/b.py", "y = 1\n")
        subprocess.run(["git", "init", "-q", str(self.box / "d")], check=True)
        subprocess.run(["git", "init", "-q", str(self.box / "other")], check=True)
        out = tool("witness", self.box / "d", "boom", "grep -r boom .", GIT_DIR=str(self.box / "other/.git"))[1]
        self.assertIn("seen   a.py", out)
        self.assertFalse((self.box / "other/.git/index").exists())

    def test_a_link_stays_a_link(self):
        self.file("d/z.py", "x = 1\n")
        (self.box / "d/a.py").symlink_to("z.py")
        subprocess.run(["git", "init", "-q", str(self.box / "d")], check=True)
        end, out = tool("witness", self.box / "d", "boom", "find . -type f | xargs grep boom")
        self.assertEqual((end, "seen   z.py" in out), (0, True), out)


class Ablate(Case):
    def plan(self, swaps, cases):
        self.file("p/m.sh", 'case $1 in *ok*) echo fine; exit;; esac\n[ "$2" = quiet ] && echo fine && exit\necho unknown\n')
        return self.file("p/plan.py", f"FILE = 'm.sh'\nSWAPS = {swaps!r}\nCASES = {cases!r}\n")

    def test_two_rules_that_hide_each_other_in_a_language_that_is_not_python(self):
        plan = self.plan({"without word": ("*ok*)", "*never*)"), "without quiet": ("= quiet", "= never")}, [("sh m.sh 'ok' quiet", "unknown")])
        rows = re.findall(r"^(\S.*?)  +(fine <<|unknown)$", tool("ablate", plan)[1], re.M)
        self.assertEqual(rows, [("as it is", "fine <<"), ("without word", "fine <<"), ("without quiet", "fine <<"), ("without word, quiet", "unknown")])

    def test_a_swap_that_hits_nothing_or_twice_stops_it(self):
        for old, times in (("*OK*)", 0), ("echo fine", 2)):
            end, out = tool("ablate", self.plan({"x": (old, "")}, [("true", "")]))
            self.assertEqual((end, f"stands there {times} times" in out), (1, True), out)


    def test_swaps_that_no_case_reaches_prove_nothing(self):
        self.assertIn("nothing is proven", tool("ablate", self.plan({"x": ("= quiet", "= never")}, [("sh m.sh other", "unknown")]))[1])
        self.assertNotIn("nothing is proven", tool("ablate", self.plan({"x": ("= quiet", "= never")}, [("sh m.sh a quiet", "unknown")]))[1])


    def test_a_variant_of_the_same_length_is_the_one_that_runs(self):
        self.file("q/m.py", "def v():\n    return 10\n")
        plan = self.file("q/plan.py", "FILE = 'm.py'\nSWAPS = {'twenty': ('10', '20')}\nCASES = [('python3 -c \"import m; print(m.v())\"', '20')]\n")
        self.assertRegex(tool("ablate", plan, PYTHONDONTWRITEBYTECODE="")[1], r"as it is +10 <<\ntwenty +20\n")

    def test_a_case_without_an_end_leaves_the_others_their_row(self):
        out = tool("ablate", self.plan({"x": ("= quiet", "= never")}, [("sleep 60 | cat", "a"), ("sh m.sh other", "unknown")]), ABLATE_SECONDS="0.5")[1]
        self.assertRegex(out, r"as it is +\(no end in 0.5 s\) << +unknown")

    def test_make_builds_each_variant_again(self):
        self.file("k/Makefile", "out: rule\n\tcp rule out\n"), self.file("k/rule", "bad\n")
        plan = self.file("k/plan.py", "FILE = 'rule'\nSWAPS = {'good': ('bad', 'good')}\nCASES = [('make -s out; cat out', 'good')]\n")
        self.assertRegex(tool("ablate", plan)[1], r"as it is +bad <<\ngood +good\n")


class Whodecided(Case):
    SCRIPT = "def a(n):\n    if n > 2:\n        return 'big'\n    return 'small'\n\n\ndef b(n):\n    return a(n)\n\n\nprint(b(3), b(1), b(1))\n"

    def test_names_the_line_the_locals_and_the_caller(self):
        end, out = tool("whodecided", "a", "--show", "n", self.file("s.py", self.SCRIPT))
        self.assertRegex(out, r"a -> 'big' +s\.py:3 +return 'big' +asked by b, line 8\n    n = 3\n")
        self.assertRegex(out, r"2 times: a -> 'small' +s\.py:4")

    def test_a_method_and_an_object_that_cannot_be_printed(self):
        script = self.file("s.py", "class J:\n    def __repr__(self): raise ValueError('no')\n    def sign(self): return self\n\n\nJ().sign()\nprint('went on')\n")
        end, out = tool("whodecided", "J.sign", "--show", "self", script)
        self.assertEqual((end, "went on" in out, "its repr fails with ValueError" in out), (0, True, True), out)

    def test_the_return_inside_a_with_and_not_the_with(self):
        code = """import threading
def f(n):
    with threading.Lock():
        if n == 1: return 'one'
        try:
            if n == 2:
                return int('no')
        except ValueError:
            n = 5
        finally:
            n = n + 0
        if n == 3:
            return (
                'three')
        n = 4
f(1), f(2), f(3), f(4)
"""
        end, out = tool("whodecided", "f", self.file("s.py", code))
        self.assertRegex(out, r"f -> 'one' +s\.py:4 ")
        self.assertRegex(out, r"f -> 'three' +s\.py:1[34] ")
        self.assertNotIn("s.py:7", out, "that return never came to its end")
        self.assertRegex(out, r"2 times: f -> None +s\.py:(?:3|15) ")

    def test_the_word_return_in_a_text_is_no_return(self):
        code = "def f():\n    try:\n        return 1\n    finally:\n        said = 'no return'\nf()\n"
        self.assertRegex(tool("whodecided", "f", self.file("s.py", code))[1], r"f -> 1 +s\.py:3 ")

    def test_an_answer_in_a_thread_that_ends_late_is_counted(self):
        code = "import threading, time\ndef f(): return 7\ndef late():\n    time.sleep(.5)\n    f()\nthreading.Thread(target=late).start()\n"
        out = tool("whodecided", "f", self.file("s.py", code))[1]
        self.assertEqual(("f -> 7" in out, "none of" in out), (True, False), out)

    def test_says_so_when_nothing_was_seen(self):
        self.assertIn("none of nosuch returned", tool("whodecided", "nosuch", self.file("s.py", self.SCRIPT))[1])
        self.assertIn("none of other.py:a returned", tool("whodecided", "other.py:a", self.file("s.py", self.SCRIPT))[1])


class Culprit(Case):
    TEXT = "alpha\nthe word bad stands here\nbeta\nand bad again\ngamma\nOK\n"

    def ask(self, check, keep=1):
        return tool("culprit", self.file("t", self.TEXT), keep, check)

    def test_two_guilty_lines_each_alone(self):
        end, out = self.ask("grep -q bad && echo red || echo green")
        self.assertIn("leaving out any single line changes nothing", out)
        self.assertEqual(re.findall(r"line (\d) alone turns it to red, by: (.*)", out), [("2", "bad"), ("4", "bad")])

    def test_bytes_that_are_no_text_and_a_file_as_input(self):
        (self.box / "t").write_bytes(b"a\nbad\xff here\nOK\n")
        for check in ("LC_ALL=C grep -q \"$(printf 'bad\\377')\" && echo red || echo green", "LC_ALL=C grep -q bad {} && echo red || echo green"):
            self.assertIn("line 2 alone turns it to red", tool("culprit", self.box / "t", 1, check)[1], check)

    def test_blanks_and_carriage_returns_are_part_of_the_text(self):
        (self.box / "t").write_bytes(b"one  two  three\n10%\r20%\nOK\n")
        self.assertIn("line 1 alone turns it to red, by: one  two\n", tool("culprit", self.box / "t", 1, "grep -q 'one  two' && echo red || echo green")[1])
        self.assertIn("line 2 alone turns it to red", tool("culprit", self.box / "t", 1, "grep -q \"$(printf '\\r')\" && echo red || echo green")[1])

    def test_two_lines_that_need_each_other(self):
        self.assertRegex(self.ask("awk '/alpha/{a=1} /gamma/&&a{r=1} END{print r?\"red\":\"green\"}'")[1], r"these need both\n  line 1: alpha\n  line 5: gamma")

    def test_a_third_verdict_is_no_guilt(self):
        out = self.ask("t=$(cat); case $t in *alpha*beta*) echo failed;; *alpha*) echo warned;; *) echo fine;; esac")[1]
        self.assertIn("line 1 alone turns it to warned, which is neither of the two", out)
        self.assertRegex(out, r"these need both\n  line 1: alpha\n  line 3: beta")

    def test_more_lines_to_keep_than_there_are(self):
        end, out = self.ask("grep -q bad && echo red || echo green", keep=9)
        self.assertEqual((end, "the text has 6 lines" in out), (1, True), out)

    def test_nothing_to_find(self):
        end, out = self.ask("echo green")
        self.assertEqual((end, "there is nothing to find" in out), (1, True))
        self.assertIn("each time", self.ask("date +%s%N; python3 -c 'import time; print(time.time())'")[1])


class Needless(Case):
    CODE = 'import re\n\nWORDS = re.compile(r"cat|do(?:g|ve)|[|]x|fish")\n\n\ndef animal(s):\n    return WORDS.sub(lambda m: SEEN.append(m.group()) or "", s)\n\n\nSEEN = []\n'

    def run_with(self, tests):
        code = self.file("m.py", self.CODE)
        return tool("needless", code, "--", self.file("check_m.py", tests), cwd=self.box)

    def test_only_what_no_test_needs(self):
        end, out = self.run_with("import m\nm.animal('a cat, a dog')\nassert m.SEEN == ['cat', 'dog'], m.SEEN\n")
        self.assertEqual(re.findall(r"NOT NEEDED +(\S+)", out), ["ve", "[|]x", "fish"], out)
        self.assertEqual(end, 1)

    def test_nothing_left_when_all_are_tested(self):
        end, out = self.run_with("import m\nm.animal('cat dog dove |x fish')\nassert len(m.SEEN) == 5\n")
        self.assertEqual((end, "0 of 6 alternatives" in out), (0, True), out)

    def test_red_tests_say_nothing_about_it(self):
        self.assertEqual(self.run_with("import m\nassert m.animal('cat') == 'cat'\n")[0], 2)
        self.assertIn("never loaded m.py", self.run_with("print('hello')\n")[1])
        self.assertEqual(self.run_with("import m\n")[0], 2, "loaded, and nothing was searched")

    def test_a_file_that_imports_others_before_re(self):
        self.CODE = "import other\n" + self.CODE
        self.file("other.py", "import re\nassert type(re).__name__ == 'module'\n")
        self.assertIn("3 of 6 alternatives", self.run_with("import m\nm.animal('cat dog')\n")[1])

    def test_parts_of_a_longer_expression_are_named_and_not_called_untested(self):
        self.CODE = 'import re\nA = r"cat|dog\\b"\nB = r"fish|bird"\n\n\ndef animal(s):\n    return re.search(A + "|x", s) or re.search(B, s)\n'
        end, out = self.run_with("import m\nassert m.animal('cat') and m.animal('fish') and m.animal('bird')\n")
        self.assertEqual((end, "0 of 2 alternatives" in out, "not looked at: 2 strings" in out), (0, True, True), out)

    def test_another_file_uses_the_expression_with_its_own_re(self):
        end, out = self.run_with("import re, m\nassert re.search(m.WORDS, 'cat') and re.sub(m.WORDS, '', 'a dog') == 'a '\n")
        self.assertEqual(re.findall(r"NOT NEEDED +(\S+)", out), ["ve", "[|]x", "fish"], out)

    def test_only_as_many_as_sub_may_replace(self):
        self.CODE = self.CODE.replace('"", s)', '"", s, count=1)')
        out = self.run_with("import m\nm.animal('cat, dog')\n")[1]
        self.assertEqual(re.findall(r"NOT NEEDED +(\S+)", out), ["do(?:g|ve)", "g", "ve", "[|]x", "fish"], out)

    def test_plain_words_that_no_test_searches_with_are_named(self):
        self.CODE += 'BAD = re.compile("error|failed")\n'
        self.assertIn("perhaps only a text: m.py:11  'error|failed'", self.run_with("import m\nm.animal('cat')\n")[1])

    def test_a_verbose_one_and_a_copy(self):
        self.CODE = 'import copy, re\nV = re.compile(r"(?x) a | b  # two")\nW = copy.copy(re.compile(r"x|y"))\n\n\ndef animal(s):\n    return V.search(s) or W.search(s)\n'
        out = self.run_with("import m\nassert m.animal('a') and m.animal('x')\n")[1]
        self.assertRegex(out, r"NOT NEEDED +y ")
        self.assertIn("1 of 2 alternatives", out)
        self.assertIn("not looked at: 1 strings", out)

    def test_the_parts_of_an_expression(self):
        parts = lambda p: [p[s:e] for s, e in module("needless").alternatives(p)]
        self.assertEqual(parts(r"abc[a|b]\|d"), [])
        self.assertEqual(parts(r"(?i)a|(?:b|c(?P<n>d|))[]|]|\]e"), ["d", "", "b", "c(?P<n>d|)", "a", "(?:b|c(?P<n>d|))[]|]", r"\]e"])
        self.assertEqual(parts(r"(x)?(?(1)a|b)(?<=c|d)(?#|)"), ["c", "d"])


class Slowre(Case):
    def test_an_expression_built_while_it_runs(self):
        end, out = tool("slowre", self.file("p.py", "import re\nparts = ['.*:', '.*,', '.*:', '.*,', '.*;']\nre.compile(' '.join(parts))\nre.compile(r'^\\d+ passed$')\n"))
        self.assertRegex(out, r"HANGS +more than 1 s for [\d,]+ characters of .*\n +p\.py:3")
        self.assertEqual((end, "1 of 2 stay fast" in out), (1, True), out)

    def test_harmless_ones_and_a_program_that_fails(self):
        end, out = tool("slowre", self.file("p.py", "import re\nre.search('a+b', 'x')\nre.match(r'\\s*(\\w+)', 'x')\nraise ValueError('no')\n"))
        self.assertEqual((end, "ValueError: no" in out, "2 of 2 stay fast" in out), (2, True, True), out)
        end, out = tool("slowre", self.file("p.py", "import re, sys\nif len(sys.argv) < 2: sys.exit('usage: p.py FILE')\nre.compile('a+b')\n"))
        self.assertEqual((end, "usage: p.py FILE" in out), (2, True), out)
        self.assertEqual(tool("slowre", self.file("p.py", "import sys\nsys.exit(0)\n"))[0], 0)

    def test_an_expression_used_in_two_ways_is_tried_in_the_slower_one(self):
        end, out = tool("slowre", self.file("p.py", "import re\np = r'0(?:z|[Ab09+/]+)+!'\nre.match(p, 'x')\nre.search(p, 'x')\n"))
        self.assertEqual((end, "HANGS" in out), (1, True), out)


class Restore(Case):
    def test_calls_of_another_agent_and_an_edit_that_does_not_fit(self):
        rows = [{"tool_calls": [{"name": "write_file", "args": {"Path": "/w/a.txt", "Content": "one\ntwo\n"}}]},
                {"tool_calls": [{"name": "edit_file", "args": {"Path": "/w/a.txt", "Edits": [{"Target": "two", "Replacement": "2"}]}}]},
                {"tool_calls": [{"name": "edit_file", "args": {"Path": "/w/a.txt", "Edits": [{"Target": "three", "Replacement": "3"}]}}]}]
        log = self.file("log", "not json\n" + "\n".join(map(json.dumps, rows)))
        end, out = tool("restore", log, "a.txt", self.box / "out", "--upto", 3)
        self.assertRegex(out, r"/w/a\.txt +whole +1 written, 1 edited\n")
        self.assertEqual((self.box / "out/w/a.txt").read_text(), "one\n2\n")
        self.assertRegex(tool("restore", log)[1], r"parts +1 written, 1 edited, 1 did not fit")

    def test_a_shell_command_behind_the_last_edit_is_counted(self):
        out = tool("restore", ROOT / "examples/session.jsonl")[1]
        self.assertNotIn("later", out)
        more = json.dumps({"message": {"content": [{"type": "tool_use", "id": "z", "name": "Bash", "input": {"command": "sed -i s/a/b/ src/parse.py"}}]}})
        self.assertIn("parse.py        whole   1 written, 1 edited; 1 later commands name it", tool("restore", self.file("log", (ROOT / "examples/session.jsonl").read_text() + more))[1])


    def test_several_edits_in_one_call_and_one_that_failed(self):
        use = lambda i, name, **a: {"message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": {"file_path": "/w/a", **a}}]}}
        done = lambda i, bad=False: {"message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": bad}]}}
        rows = [use("1", "Write", content="a b a\n"), done("1"), use("2", "MultiEdit", edits=[{"old_string": "a", "new_string": "c", "replace_all": True}, {"old_string": "b", "new_string": "d"}]), done("2"),
                use("3", "Edit", old_string="c", new_string="WRONG"), done("3", True)]
        out = tool("restore", self.file("log", "\n".join(map(json.dumps, rows))), "/w/a", self.box / "out")[1]
        self.assertEqual((self.box / "out/w/a").read_text(), "c d c\n", out)

    def test_an_agy_edit_without_a_list_what_it_appends_and_its_commands(self):
        call = lambda name, **args: {"tool_calls": [{"name": name, "args": args}]}
        rows = [call("write_file", Path="/w/a.py", Content="x = OLD\ny = OLD\n"), call("edit_file", Path="/w/a.py", Target="OLD", Replacement="NEW"),
                call("write_file", Path="/w/a.py", Content="z = 3\n", Append=True), call("run_command", CommandLine="sed -i s/NEW/OK/ a.py"),
                call("write_file", Path="/w/b.py", Content="more\n", Append=True)]
        log = self.file("log", "\n".join(map(json.dumps, rows)))
        out = tool("restore", log, "/w/", self.box / "out")[1]
        self.assertEqual((self.box / "out/w/a.py").read_text(), "x = NEW\ny = NEW\nz = 3\n")
        self.assertRegex(out, r"/w/a\.py +whole +2 written, 1 edited; 1 later commands name it\n")
        self.assertRegex(out, r"/w/b\.py +parts ")


class Exam(Case):
    def test_the_judge_never_learns_which_text_an_answer_comes_from(self):
        self.file("a.md", "red"), self.file("b.md", "blue")
        exam = self.file("e.json", json.dumps({"texts": {"firsttext": "a.md", "secondtext": "b.md"}, "questions": [{"q": f"Which colour, {n}?", "right": "red"} for n in range(8)]}))
        reader = self.file("reader.py", """import json, re, sys
order = sys.stdin.read()
if order.startswith("Grade"):
    open(sys.argv[1], "w").write(order)
    print(json.dumps({"answers": [{x: "right" if y == "red" else "wrong" for x, y in re.findall(r"(?m)^   ([A-C]): (.*)", p)} for p in re.split(r"\\n\\n(?=\\d+\\. )", order)[1:]]}))
else:
    colour = re.search(r"<text>\\n(.*)\\n</text>", order)
    print("thinking {about} it", json.dumps({"answers": [colour.group(1) if colour else "I don't know."] * 8}))
""")
        end, out = tool("exam", exam, "--ask", f"{sys.executable} {reader} {self.box / 'judge.txt'}")
        self.assertRegex(out, r"firsttext +8 +0 +0 +0\nsecondtext +0 +0 +8 +0\n\(nothing\) +0 +0 +0 +8\n", out)
        seen = (self.box / "judge.txt").read_text()
        self.assertNotRegex(seen, "firsttext|secondtext")
        self.assertEqual(set(re.findall(r"A: (red|blue)", seen)), {"red", "blue"}, "the order changes from question to question")

    def test_not_knowing_in_other_words_is_not_wrong(self):
        self.file("a.md", "x")
        exam = self.file("e.json", json.dumps({"texts": {"t": "a.md"}, "questions": [{"q": "Port?", "right": "80", "must": "80"}] * 4}))
        reader = self.file("r.py", "import json, sys\nsys.stdin.read()\nprint(json.dumps({'answers': ['The text does not say.', 'It is 80.', 'Not known, but I think 80', '81']}))\n")
        self.assertRegex(tool("exam", exam, "--ask", f"{sys.executable} {reader}")[1], r"\nt +2 +0 +1 +1\n")

    def test_an_answer_that_cannot_be_read_stops_it(self):
        end, out = tool("exam", ROOT / "examples/exam/exam.json", "--ask", "echo sorry")
        self.assertEqual((end, "no answer that can be read" in out), (1, True))

    def test_a_missing_answer_and_a_grade_of_the_judges_own_stop_it(self):
        self.file("a.md", "x")
        exam = self.file("e.json", json.dumps({"texts": {"t": "a.md"}, "questions": [{"q": "Port?", "right": "80"}] * 2}))
        reader = self.file("r.py", "import json, sys\nsaid = [[sys.argv[1]] * int(sys.argv[2]), [{'A': sys.argv[3], 'B': 'wrong'}] * int(sys.argv[4])]\n"
                                   "print(json.dumps({'answers': said[sys.stdin.read().startswith('Grade')]}))\n")
        asked = lambda *args: tool("exam", exam, "--ask", " ".join(map(str, (sys.executable, reader, *args))))
        self.assertIn("one entry for each of 2 questions", asked(80, 1, "right", 2)[1], "a reader who leaves one out")
        self.assertIn("one entry for each of 2 questions", asked(80, 2, "right", 1)[1], "a judge who leaves one out")
        self.assertIn("gave A of question 1 no grade", asked(80, 2, "correct", 2)[1])
        self.assertEqual(asked(80, 2, "Right", 2)[0], 0)


class Repository(unittest.TestCase):
    FILES = [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.relative_to(ROOT).parts and p.suffix in (".py", ".md", ".json", ".jsonl", ".txt", "", ".yaml")]

    def test_nothing_private(self):
        private = re.compile(r"/(?:Users|home)/\w+|~/(?!\.claude/projects)[\w.]+/|\b(?:sk|ghp|gho|xox[bp])[-_][\w-]{16,}|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-|[\w.+-]+@(?!example\.com)[\w-]+\.\w+")
        for path in self.FILES:
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if path != Path(__file__).resolve():
                    self.assertIsNone(private.search(line), f"{path.relative_to(ROOT)}:{n}: {line[:120]}")

    def test_the_skill_can_load_and_names_every_tool(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        head = re.match(r'---\nname: (.*)\ndescription: "?(.*?)"?\n---\n', text)
        self.assertEqual(head.group(1), "probes")
        self.assertLessEqual(len(head.group(2)), 1024)
        self.assertNotRegex(head.group(2), "[<>]")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for path in sorted((ROOT / "tools").glob("*.py")):
            self.assertIn(f"tools/{path.name}", text)
            self.assertIn(path.stem, readme)
        for md in [ROOT / "SKILL.md", ROOT / "README.md", *(ROOT / "references").glob("*.md")]:
            for link in re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", md.read_text(encoding="utf-8")):
                self.assertTrue((md.parent / link).exists(), f"{md.name}: {link}")

    def test_python_3_9_and_a_docstring_that_says_when_it_misleads(self):
        for path in (ROOT / "tools").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))
            for word in ("How:", "Misleads:", "Seen:", "    $ python3 tools/"):
                self.assertIn(word, ast.get_docstring(tree, clean=False), path.name)


if __name__ == "__main__":
    unittest.main()
