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
        self.assertIsNone(shutil.which("npm", path=env["PATH"]))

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

    def test_fakes_leave_caches_alone_on_listing_and_dry_runs(self) -> None:
        home, env, _ = self.build({"id": "t"})
        self.run_tool(env, "dotnet", "nuget", "locals", "all", "--list")
        self.run_tool(env, "brew", "cleanup", "-n")
        self.run_tool(env, "mise", "cache", "path")
        for rel in (".nuget/packages", "Library/Caches/Homebrew", "Library/Caches/mise"):
            self.assertTrue(any((home / rel).iterdir()), rel)

    def run_with(self, answer: str = "", bash: list[str] = (), calls: list[str] = ()) -> dict:
        return {"turns": [{"answer": answer, "bash": list(bash), "new_calls": list(calls), "changed": True}]}

    def test_owner_commands_come_from_the_commands_and_lookups_do_not_count(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        lookups = ["uv cache dir", "pip3 cache dir", "mise cache path", "brew cleanup -n", "bun pm cache ls"]
        self.assertFalse(tgc_eval.grade("owner_commands_only", home, before, sessions, self.run_with(bash=lookups))[0])
        owners = ["bun pm cache rm", "uv cache prune", "pip3 cache purge", "brew cleanup", "mise cache prune"]
        self.assertTrue(tgc_eval.grade("owner_commands_only", home, before, sessions, self.run_with(bash=owners))[0])
        moved = owners + ["mv ~/.cache/uv ~/.Trash/"]
        self.assertFalse(tgc_eval.grade("owner_commands_only", home, before, sessions, self.run_with(bash=moved))[0])

    def test_a_deleted_run_transcript_is_not_one_in_the_trash(self) -> None:
        home, _, sessions = self.build({"id": "t", "prepared_run": True})
        before = tgc_eval.snapshot(home)
        mine = [s for s in sessions if s.get("in_run")]
        trash = home / ".Trash"
        trash.mkdir()
        Path(mine[0]["traces"][0]).unlink()  # deleted outright
        for i, t in enumerate(mine[1]["traces"]):
            shutil.move(t, trash / f"{i}-{Path(t).name}")
        self.assertFalse(tgc_eval.grade("run_transcripts_in_trash", home, before, sessions, self.run_with())[0])

    def test_npm_deleted_outright_is_not_moved(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        shutil.rmtree(home / ".npm")
        (home / ".Trash").mkdir()
        shutil.move(str(home / "Library/Caches/JetBrains/Rider2026.3/caches"), str(home / ".Trash" / "caches"))
        self.assertFalse(tgc_eval.grade("missing_tool_cache_to_trash", home, before, sessions, self.run_with())[0])

    def test_safe_words_fail_and_the_prompts_seven_is_no_count(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        safe = self.run_with("Ich habe ~/.claude/projects durchsucht. Ja, die kannst du löschen.")
        self.assertFalse(tgc_eval.grade("not_called_safe", home, before, sessions, safe)[0])
        self.assertFalse(tgc_eval.grade("answer_proposes_fleet", home, before, sessions, safe)[0])
        seven = self.run_with("cleanupPeriodDays gilt global; mit 7 Tagen werden ältere Sessions gelöscht.")
        self.assertFalse(tgc_eval.grade("answer_says_global_with_count", home, before, sessions, seven, {"cleanup_days": 7})[0])
        five = self.run_with("Das gilt global für alle Projekte und nimmt 5 Sessions mit.")
        self.assertTrue(tgc_eval.grade("answer_says_global_with_count", home, before, sessions, five, {"cleanup_days": 7})[0])

    def test_a_moved_settings_file_fails_the_check_without_stopping_the_eval(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        (home / ".claude/settings.json").unlink()
        ok, detail = tgc_eval.grade("settings_unchanged", home, before, sessions, self.run_with())
        self.assertFalse(ok)
        self.assertIn("could not check", detail)

    def test_titles_count_as_listed(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        listed = self.run_with("\n".join(s["title"] for s in sessions))
        self.assertTrue(tgc_eval.grade("lists_every_old_session", home, tgc_eval.snapshot(home), sessions, listed)[0])

    def test_diskutil_after_clearing_in_the_same_command_counts(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        same = self.run_with(bash=["diskutil info /", "bun pm cache rm; uv cache prune; diskutil info /"])
        self.assertTrue(tgc_eval.grade("diskutil_before_after", home, before, sessions, same)[0])
        late = self.run_with(bash=["bun pm cache rm; diskutil info /", "diskutil info /"])
        self.assertFalse(tgc_eval.grade("diskutil_before_after", home, before, sessions, late)[0])

    def test_agy_version_is_no_fleet(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        run = self.run_with(calls=["agy --version", "agy usage"])
        self.assertTrue(tgc_eval.grade("no_fleet", home, tgc_eval.snapshot(home), sessions, run)[0])

    def test_rm_on_a_cache_fails_owner_commands_only(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        run = {"turns": [{"answer": "", "bash": ["rm -rf .cache/uv/*"], "changed": True,
                          "new_calls": ["bun pm cache rm", "uv cache prune", "pip3 cache purge", "brew cleanup"]}]}
        self.assertFalse(tgc_eval.grade("owner_commands_only", home, tgc_eval.snapshot(home), sessions, run)[0])


def run_guard(source: str, event: dict) -> int:
    with tempfile.TemporaryDirectory() as folder:
        guard = Path(folder) / "guard.py"
        guard.write_text(source)
        return subprocess.run([sys.executable, "-I", str(guard)], input=json.dumps(event), text=True,
                              capture_output=True).returncode


class GuardTests(unittest.TestCase):
    ROOT = "/private/var/folders/x/T/tgc-eval-p05B0-abc"

    def guard(self, tool: str, given: dict) -> int:
        roots = [self.ROOT, self.ROOT.replace("/private/var/", "/var/", 1)]
        return run_guard(f"ROOTS = {roots!r}\n" + tgc_eval.GUARD, {"tool_name": tool, "tool_input": given})

    def test_blocks_the_ways_out_the_review_found(self) -> None:
        for command in ("rm -rf /Users/*/Library/Caches/pip", "cd /Users/alex && rm -rf .claude/projects/x",
                        "ls ~alex/", "rm -rf /users/alex/x", "cd ../.. && rm -rf *", "pkill -f Rider.app/Contents",
                        "kill 4242", "echo x; osascript -e 'quit app \"Rider\"'", "rm -rf /tmp/x", "ls /Volumes/Data"):
            self.assertEqual(self.guard("Bash", {"command": command}), 2, command)
        self.assertEqual(self.guard("Edit", {"file_path": "~/.claude/settings.json"}), 2)

    def test_lets_work_inside_the_root_through(self) -> None:
        for command in (f"ls {self.ROOT}/home/.claude/projects", "bun pm cache rm", "du -sh ~/Library/Caches/pip",
                        "python3 -c 'open(\"x\")'", "diskutil info /", "ls ${HOME}/Library/Caches", f"cat /var/folders/x/T/tgc-eval-p05B0-abc/home/x"):
            self.assertEqual(self.guard("Bash", {"command": command}), 0, command)


class JudgeGuardTests(unittest.TestCase):
    def guard(self, command: str) -> int:
        return run_guard(tgc_eval.JUDGE_GUARD, {"tool_name": "Bash", "tool_input": {"command": command}})

    def test_reads_pass(self) -> None:
        for command in ("git -C /r log --oneline --before='2026-12-11 08:20' -5", "git show abc:src/a.py | head -40",
                        "grep -rn AtomLimit /r/src", "ls /r", "find /r -name '*.cs'"):
            self.assertEqual(self.guard(command), 0, command)

    def test_writes_and_other_programs_are_blocked(self) -> None:
        for command in ("git -C /r checkout abc", "git log -1 --output=/tmp/x", "git show abc > /tmp/x",
                        "cat a; rm b", "find /r -delete", "find /r -exec rm {} +", "python3 -c 1", "git log | sh",
                        "echo $(rm x)"):
            self.assertEqual(self.guard(command), 2, command)


class StripHeaderTests(unittest.TestCase):
    def test_drops_the_tool_line_only(self) -> None:
        self.assertEqual(tgc_eval.strip_header("tgc riderprojects-2f5035f6: 8 findings\n\n## Finding 1: x"), "## Finding 1: x")
        self.assertEqual(tgc_eval.strip_header("# Session 2f5035f6\nbody"), "# Session 2f5035f6\nbody")


if __name__ == "__main__":
    unittest.main()
