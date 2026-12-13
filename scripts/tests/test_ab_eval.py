"""Unit tests for scripts/ab_eval.py: the parts that need neither a model nor dotnet."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ab_eval  # noqa: E402


def stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events)


class ExtractCodeTests(unittest.TestCase):
    def test_takes_the_largest_csharp_block(self) -> None:
        answer = "Intro\n```csharp\nint a;\n```\ntext\n```cs\npublic union U(A, B);\npublic record A;\n```\n"
        self.assertEqual(ab_eval.extract_code(answer), "public union U(A, B);\npublic record A;")

    def test_no_block_gives_empty_text(self) -> None:
        self.assertEqual(ab_eval.extract_code("```python\nprint(1)\n```"), "")


class ParseEventsTests(unittest.TestCase):
    def test_reads_init_skill_use_and_result(self) -> None:
        output = stream(
            {"type": "system", "subtype": "init", "plugins": [{"name": "ancplua"}], "skills": ["ancplua:csharp-union-types"]},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "ancplua:csharp-union-types"}}]}},
            {"type": "result", "result": "done", "total_cost_usd": 0.0123, "is_error": False},
        ) + "\nnot json\n"
        events = ab_eval.parse_events(output)
        self.assertEqual(events["plugins"], ["ancplua"])
        self.assertEqual(events["used"], ["ancplua:csharp-union-types"])
        self.assertEqual((events["answer"], events["cost"], events["is_error"]), ("done", 0.0123, False))


class IsolationTests(unittest.TestCase):
    def test_arm_a_must_not_see_the_plugin(self) -> None:
        leaked = {"plugins": ["ancplua"], "skills": []}
        self.assertIn("arm A saw", ab_eval.isolation_error("A", leaked, "csharp-union-types"))
        synced_skill = {"plugins": [], "skills": ["ancplua:mstest"]}
        self.assertIn("arm A saw", ab_eval.isolation_error("A", synced_skill, "csharp-union-types"))

    def test_arm_b_must_see_the_skill(self) -> None:
        missing = {"plugins": ["ancplua"], "skills": ["ancplua:mstest"]}
        self.assertIn("did not see", ab_eval.isolation_error("B", missing, "csharp-union-types"))
        present = {"plugins": ["ancplua"], "skills": ["ancplua:csharp-union-types"]}
        self.assertEqual(ab_eval.isolation_error("B", present, "csharp-union-types"), "")


class PatternCheckTests(unittest.TestCase):
    def test_present_and_absent(self) -> None:
        case = {"checks": [
            {"kind": "present", "pattern": r"\bunion\s+U\s*\("},
            {"kind": "absent", "pattern": r"(?<![\w.])_\s*=>"},
            {"kind": "run"},
        ]}
        results = ab_eval.check_patterns("public union U(A, B);\nstring S(U u) => u switch { A => \"a\", _ => \"x\" };", case)
        self.assertEqual([r["ok"] for r in results], [True, False])

    def test_lambda_discard_parameter_is_not_an_arm(self) -> None:
        case = {"checks": [{"kind": "absent", "pattern": r"(?<![\w.])_\s*=>"}]}
        self.assertTrue(ab_eval.check_patterns("var f = items.Select(x => x._ );", case)[0]["ok"])


class CaseFileTests(unittest.TestCase):
    def test_every_case_file_is_complete(self) -> None:
        for path in sorted((SCRIPTS_DIR.parent / "evals").glob("*.json")):
            data = json.loads(path.read_text())
            self.assertEqual(data["skill"], path.stem)
            self.assertTrue((SCRIPTS_DIR.parent / "plugins" / "ancplua" / "skills" / path.stem / "SKILL.md").exists(), path)
            ids = [case["id"] for case in data["cases"]]
            self.assertEqual(len(ids), len(set(ids)), path)
            for case in data["cases"]:
                self.assertIn("no top-level statements", case["prompt"], case["id"])
                if "run" in case:
                    self.assertIn("class Harness", case["run"]["harness"], case["id"])
                    self.assertTrue(case["run"]["expect"], case["id"])



class NoWorkRunTests(unittest.TestCase):
    """A run that ended without its result event did no work: it is no failed answer, and a report with such runs
    is no complete measurement."""

    def test_a_run_without_a_result_is_an_error_and_not_graded(self) -> None:
        done = subprocess.CompletedProcess(["claude"], 0, stdout=stream({"type": "system", "subtype": "init",
                                                                         "plugins": [], "skills": []}), stderr="")
        with mock.patch.object(ab_eval.subprocess, "run", return_value=done), mock.patch.object(ab_eval, "trash_sessions"):
            run = ab_eval.run_arm("csharp-union-types", {"id": "c", "prompt": "p", "checks": []}, "A", 1, None, None)
        self.assertIn("no result", run.error)
        self.assertEqual(run.checks, [])

    def test_errored_runs_stay_out_of_the_totals_and_fail_the_report(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="ab-eval-test-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "s.json").write_text(json.dumps({"skill": "s", "cases": [{"id": "c", "prompt": "p"}]}))
        ok = [{"check": "x", "why": "", "ok": True}]
        def fake(skill, case, arm, repetition, model, keep):
            if repetition == 2:
                return ab_eval.Run(case=case["id"], arm=arm, repetition=repetition,
                                   error="the run ended with an error: API Error: 400 usage limits")
            return ab_eval.Run(case=case["id"], arm=arm, repetition=repetition, checks=ok, skill_loaded=arm == "B")
        out = io.StringIO()
        with mock.patch.object(ab_eval, "EVALS", folder), mock.patch.object(ab_eval, "run_arm", side_effect=fake), \
                contextlib.redirect_stdout(out):
            code = ab_eval.main(["s", "--runs", "2", "--output", str(folder / "out")])
        self.assertEqual(code, 1)
        self.assertRegex(out.getvalue(), r"c\s+1/1\s+1/1\s+1/1")
        self.assertIn("2 run(s) not measured", out.getvalue())


if __name__ == "__main__":
    unittest.main()
