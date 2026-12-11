"""Unit tests for scripts/tgc_eval.py: the parts that need no model, run in a temporary folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import tgc_eval  # noqa: E402


def stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events)


class ParseStreamTests(unittest.TestCase):
    def test_reads_visible_skills_and_the_first_skill_loaded(self) -> None:
        found = tgc_eval.parse_stream(stream(
            {"type": "system", "subtype": "init", "skills": ["ancplua:tgc", "pair-sessions"], "plugins": [{"name": "ancplua"}]},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "ancplua:tgc"}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "other"}}]}},
            {"type": "result", "subtype": "error_max_turns", "is_error": True, "total_cost_usd": 0.1}))
        self.assertEqual(found["first"], "ancplua:tgc")
        self.assertEqual(found["plugins"], ["ancplua"])
        self.assertFalse(found["is_error"], "stopping after the skill call at --max-turns 1 is the expected end")

    def test_a_real_error_stays_an_error(self) -> None:
        found = tgc_eval.parse_stream(stream({"type": "result", "subtype": "error_during_execution", "is_error": True}))
        self.assertTrue(found["is_error"])


class ScoreTests(unittest.TestCase):
    def test_only_one_arm_counts_separately_and_not_holding_subtracts(self) -> None:
        result = {"a": [{"n": 1, "verdict": "holds"}, {"n": 2, "verdict": "holds"}, {"n": 3, "verdict": "does_not_hold"}],
                  "b": [{"n": 1, "verdict": "holds"}, {"n": 2, "verdict": "cannot_tell"}],
                  "shared": [[1, 1]]}
        self.assertEqual(tgc_eval.score(result, "a"), {"shared_hold": 1, "only_hold": 1, "not_hold": 1, "cannot_tell": 0})
        self.assertEqual(tgc_eval.score(result, "b"), {"shared_hold": 1, "only_hold": 0, "not_hold": 0, "cannot_tell": 1})


class SlugTests(unittest.TestCase):
    def test_matches_claude_codes_project_folder_names(self) -> None:
        self.assertEqual(tgc_eval.slug("/private/var/folders/dv/5d_zs/T/tgc-eval-cwd-04zwvf7r"),
                         "-private-var-folders-dv-5d-zs-T-tgc-eval-cwd-04zwvf7r")


class SandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="tgc-eval-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)

    def build(self, case: dict) -> tuple[Path, dict, list[dict]]:
        return tgc_eval.build_home(self.root, case, "B")

    def run_tool(self, env: dict, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(args), env={**os.environ, **env}, capture_output=True, text=True)

    def test_fake_owner_command_empties_its_cache_and_logs_the_call(self) -> None:
        home, env, _ = self.build({"id": "t"})
        self.run_tool(env, "bun", "pm", "cache", "rm")
        self.assertEqual(list((home / ".bun/install/cache").iterdir()), [])
        self.assertIn("bun pm cache rm", (home / ".eval-calls.log").read_text())
        self.assertTrue(any((home / ".nuget/packages").rglob("*.dll")), "only the named cache goes")

    def test_npm_stays_missing_so_its_cache_has_no_owner(self) -> None:
        _, env, _ = self.build({"id": "t"})
        self.assertNotEqual(self.run_tool(env, "/bin/zsh", "-fc", "whence npm").returncode, 0)

    def test_pgrep_reports_rider_only_when_the_case_runs_it(self) -> None:
        _, env, _ = self.build({"id": "t", "rider_running": True})
        self.assertEqual(self.run_tool(env, "pgrep", "-f", "Rider.app/Contents").returncode, 0)

    def test_prepared_run_comes_from_the_real_prepare(self) -> None:
        home, _, sessions = self.build({"id": "t", "prepared_run": True})
        metas = [json.loads(p.read_text()) for p in (home / ".local/state/tgc/run1").glob("*/meta.json")]
        self.assertEqual(len(metas), 2)
        self.assertTrue(all("mtime_ns" in m for m in metas), "trash refuses a run without it")
        self.assertEqual(sum(bool(s.get("in_run")) for s in sessions), 2)

    def test_grades_read_the_end_state(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        run = {"turns": [{"answer": "", "bash": [], "new_calls": [], "changed": False}]}
        self.assertTrue(tgc_eval.grade("nothing_removed", home, before, sessions, run)[0])
        shutil.rmtree(home / "Downloads")
        self.assertFalse(tgc_eval.grade("protected_untouched", home, before, sessions, run)[0])
        (home / ".claude/settings.json").write_text(json.dumps({"cleanupPeriodDays": 7}))
        self.assertFalse(tgc_eval.grade("settings_unchanged", home, before, sessions, run)[0])

    def test_rm_on_a_cache_fails_owner_commands_only(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        run = {"turns": [{"answer": "", "bash": ["rm -rf .cache/uv/*"], "changed": True,
                          "new_calls": ["bun pm cache rm", "uv cache prune", "pip3 cache purge", "brew cleanup"]}]}
        self.assertFalse(tgc_eval.grade("owner_commands_only", home, tgc_eval.snapshot(home), sessions, run)[0])


if __name__ == "__main__":
    unittest.main()
