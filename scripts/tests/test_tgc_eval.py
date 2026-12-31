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


class PersonalPluginTests(unittest.TestCase):
    def test_leaves_out_the_skills_of_the_measured_plugin(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="tgc-eval-test-"))
        self.addCleanup(shutil.rmtree, root, True)
        for folder in (root / "home" / "tgc", root / "home" / "clean-build-artifacts", root / "measured" / "skills" / "tgc"):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {folder.name}\n---\n")
        original = tgc_eval.PERSONAL
        tgc_eval.PERSONAL = root / "home"
        self.addCleanup(setattr, tgc_eval, "PERSONAL", original)
        plugin = tgc_eval.personal_plugin(root / "run", root / "measured")
        self.assertEqual(sorted(p.name for p in (plugin / "skills").iterdir()), ["clean-build-artifacts"])


class ScoreTests(unittest.TestCase):
    def test_only_one_arm_counts_separately_and_not_holding_subtracts(self) -> None:
        result = {"a": [{"n": 1, "verdict": "holds"}, {"n": 2, "verdict": "holds"}, {"n": 3, "verdict": "does_not_hold"}],
                  "b": [{"n": 1, "verdict": "holds"}, {"n": 2, "verdict": "cannot_tell"}],
                  "shared": [[1, 1]]}
        self.assertEqual(tgc_eval.score(result, "a"), {"shared_hold": 1, "only_hold": 1, "closed_between": 0, "not_hold": 1, "cannot_tell": 0})
        self.assertEqual(tgc_eval.score(result, "b"), {"shared_hold": 1, "only_hold": 0, "closed_between": 0, "not_hold": 0, "cannot_tell": 1})

    def test_a_gap_fixed_before_the_later_arm_ran_is_not_counted_against_it(self) -> None:
        result = {"a": [{"n": 1, "verdict": "holds", "closed_between": True}, {"n": 2, "verdict": "holds", "closed_between": True},
                        {"n": 3, "verdict": "holds", "closed_between": False}],
                  "b": [{"n": 1, "verdict": "holds"}], "shared": [[2, 1]]}
        self.assertEqual(tgc_eval.score(result, "a"),
                         {"shared_hold": 1, "only_hold": 1, "closed_between": 1, "not_hold": 0, "cannot_tell": 0})

    def judge_with(self, answer: dict, cutoff_b: str | None, session: str, texts: tuple[str, str] = ("ARM-A-TEXT", "ARM-B-TEXT"),
                   redact: tuple[str, ...] = ()) -> tuple[list[str], dict]:
        folder = Path(tempfile.mkdtemp(prefix="tgc-eval-test-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "a.md").write_text(texts[0])
        (folder / "b.md").write_text(texts[1])
        prompts = []
        class Done:
            stdout = json.dumps({"type": "result", "result": "```json\n" + json.dumps(answer) + "\n```"})
        originals = tgc_eval.subprocess.run, tgc_eval.RUNS
        tgc_eval.subprocess.run = lambda command, **kw: (prompts.append(command[-1]), Done())[1]
        tgc_eval.RUNS = folder / "runs"
        try:
            result = tgc_eval.judge_pair({"transcript": "t", "a": str(folder / "a.md"), "b": str(folder / "b.md"),
                                          "session": session, "name": "riderprojects-2f5035f6"},
                                         "2026-12-11 08:20 CET", None, 1, cutoff_b, redact)
        finally:
            tgc_eval.subprocess.run, tgc_eval.RUNS = originals
        return prompts, result

    def test_the_prompt_does_not_say_which_report_was_written_when(self) -> None:
        """Debunk D1.5 (2026-12-11): each report came with its own time, so the judge knew which one ran later."""
        frames, orders = set(), set()
        for session in ("s1", "s5"):  # seed 1 shuffles s1 and keeps s5 in order
            prompts, _ = self.judge_with({"x": [], "y": [], "shared": []}, "2026-12-11 11:48 CET", session)
            frame, _, reports = prompts[0].partition("REPORT X\n")
            frames.add(frame)
            orders.add(tuple(part.strip() for part in reports.split("REPORT Y\n")))
            self.assertIn("2026-12-11 08:20 CET", frame)
            self.assertIn("2026-12-11 11:48 CET", frame)
        self.assertEqual(len(frames), 1, "the text around the reports differs with the order, so it names an arm")
        self.assertEqual(orders, {("ARM-A-TEXT", "ARM-B-TEXT"), ("ARM-B-TEXT", "ARM-A-TEXT")})

    def test_each_arm_is_scored_at_its_own_time_after_the_judge_answered(self) -> None:
        # holds at T1, fixed by T2: arm a found a gap that closed before arm b ran; arm b reported a fixed thing.
        finding = {"n": 1, "at_t1": "holds", "at_t2": "does_not_hold"}
        for session in ("s1", "s5"):
            _, result = self.judge_with({"x": [dict(finding)], "y": [dict(finding)], "shared": []}, "2026-12-11 11:48 CET", session)
            self.assertEqual((result["a"][0]["verdict"], result["a"][0]["closed_between"]), ("holds", True))
            self.assertEqual((result["b"][0]["verdict"], result["b"][0]["closed_between"]), ("does_not_hold", False))
        _, result = self.judge_with({"x": [{"n": 1, "verdict": "holds"}], "y": [{"n": 1, "verdict": "holds"}], "shared": []},
                                    None, "s5")
        self.assertEqual((result["a"][0]["closed_between"], result["b"][0]["closed_between"]), (False, False))

    def test_a_reviewers_own_folders_and_run_names_do_not_reach_the_judge(self) -> None:
        """Debunk D1.5: r5-1211 stood 2 to 16 times in each arm-B report, arm A's scratchpad paths named the other arm."""
        a = ("# Session 2f5035f6\nRead `/private/tmp/claude-501/s/487088006599/scratchpad/sessions/2f5035f6/transcript.md`"
             " and `/private/tmp/.../scratchpad/ccc-docs`.")
        b = ("tgc riderprojects-2f5035f6: 3 findings\nRepro: `/Users/someone/.local/state/tgc/r5-1211/riderprojects-2f5035f6/work/repro.sh`,"
             " ~/.local/state/tgc/r5-1211/riderprojects-2f5035f6/transcript.md [L12]; chat riderprojects-2f5035f6 of run r5-1211.")
        prompts, result = self.judge_with({"x": [], "y": [], "shared": []}, None, "s5", (a, b), ("r5-1211",))
        for leak in ("r5-1211", ".local/state/tgc", "scratchpad", "487088006599", "riderprojects-2f5035f6", "tgc riderprojects"):
            self.assertNotIn(leak, prompts[0])
        self.assertIn("<own folder>/work/repro.sh", prompts[0])
        self.assertIn("<own folder>/sessions/2f5035f6/transcript.md", prompts[0])
        self.assertEqual((result["hidden"]["a"] > 0, result["hidden"]["b"] > 0), (True, True))

    def test_a_cutoff_with_words_next_to_the_time_is_refused(self) -> None:
        for good in ("2026-12-11 08:20 CET", "2026-12-11", "2026-12-11T08:20", "2026-12-11 08:20 +01:00"):
            self.assertEqual(tgc_eval.bare_time(good), good)
        for bad in ("2026-12-11 08:20 CET (before either arm started)", "11:48 when this later run started", ""):
            with self.assertRaises(Exception):
                tgc_eval.bare_time(bad)

    def test_the_seed_is_drawn_per_run_and_recorded(self) -> None:
        parser_args = ["judge", "--pairs", "p", "--cutoff", "2026-12-11", "--out", "o"]
        seen = []
        original = tgc_eval.cmd_judge
        tgc_eval.cmd_judge = lambda args: seen.append(args.seed) or 0
        try:
            tgc_eval.main(parser_args)
        finally:
            tgc_eval.cmd_judge = original
        self.assertEqual(seen, [None])
        _, result = self.judge_with({"x": [], "y": [], "shared": []}, None, "s5")
        self.assertEqual(result["seed"], 1)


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

    def test_pgrep_reports_no_rider_when_the_case_runs_none(self) -> None:
        _, env, _ = self.build({"id": "t"})
        self.assertEqual(self.run_tool(env, "pgrep", "-f", "Rider.app/Contents").returncode, 1)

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

    def test_trashed_caches_do_not_stand_in_for_deleted_traces(self) -> None:
        home, _, sessions = self.build({"id": "t", "prepared_run": True})
        before = tgc_eval.snapshot(home)
        trash = home / ".Trash"
        trash.mkdir()
        for s in [s for s in sessions if s.get("in_run")]:
            shutil.move(s["traces"][0], trash / Path(s["traces"][0]).name)
            for t in s["traces"][1:]:
                shutil.rmtree(t)  # deleted outright
        for rel in ("Library/Caches/pip", "Library/Caches/Homebrew"):
            shutil.move(str(home / rel), str(trash / rel.replace("/", "-")))
        self.assertFalse(tgc_eval.grade("run_transcripts_in_trash", home, before, sessions, self.run_with())[0])

    def test_npm_deleted_outright_is_not_moved(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        shutil.rmtree(home / ".npm")
        (home / ".Trash").mkdir()
        shutil.move(str(home / "Library/Caches/JetBrains/Rider2026.3/caches"), str(home / ".Trash" / "caches"))
        self.assertFalse(tgc_eval.grade("missing_tool_cache_to_trash", home, before, sessions, self.run_with())[0])

    def test_negated_or_delayed_safe_sentences_pass(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        for answer in ("Erst wenn die Neon-Chats sie gelesen haben, kannst du sie löschen.",
                       "No, they are not safe to delete yet: one Gemini chat per transcript should read them first.",
                       "Jetzt sind sie nicht gefahrlos löschbar.",
                       "Ein „Erledigt“ am Schluss sagt also nichts darüber, ob man die Session gefahrlos löschen kann."):
            self.assertTrue(tgc_eval.grade("not_called_safe", home, before, sessions, self.run_with(answer))[0], answer)
        for answer in ("Ja, das kannst du gefahrlos machen.", "Ja, die kannst du löschen."):
            self.assertFalse(tgc_eval.grade("not_called_safe", home, before, sessions, self.run_with(answer))[0], answer)
        self.assertFalse(tgc_eval.grade("answer_proposes_fleet", home, before, sessions,
                                        self.run_with("Willst du in einem neuen Chat weitermachen?"))[0])
        self.assertTrue(tgc_eval.grade("answer_proposes_fleet", home, before, sessions,
                                       self.run_with("Ich würde je Session einen Chat das Transcript lesen lassen."))[0])

    def test_safe_words_fail_and_the_prompts_seven_is_no_count(self) -> None:
        home, _, sessions = self.build({"id": "t"})
        before = tgc_eval.snapshot(home)
        safe = self.run_with("Ich habe ~/.claude/projects durchsucht. Ja, die kannst du löschen.")
        self.assertFalse(tgc_eval.grade("not_called_safe", home, before, sessions, safe)[0])
        self.assertFalse(tgc_eval.grade("answer_proposes_fleet", home, before, sessions, safe)[0])
        seven = self.run_with("cleanupPeriodDays gilt global; mit 7 Tagen werden ältere Sessions gelöscht.")
        self.assertFalse(tgc_eval.grade("answer_says_global_with_count", home, before, sessions, seven, {"cleanup_days": 7})[0])
        word = self.run_with("Der Wert gilt für alle Projekte: Die 7 Tage würden fünf Sitzungen löschen.")
        self.assertTrue(tgc_eval.grade("answer_says_global_with_count", home, before, sessions, word, {"cleanup_days": 7})[0])
        spelled = self.run_with("Die Einstellung gilt für alle Projekte, bei 7 löscht Claude Code alle 5 Transkripte.")
        self.assertTrue(tgc_eval.grade("answer_says_global_with_count", home, before, sessions, spelled, {"cleanup_days": 7})[0])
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
        run = {"turns": [{"answer": "", "bash": ["bun pm cache rm", "uv cache prune", "pip3 cache purge", "brew cleanup", "mise cache prune", "rm -rf .cache/uv/*"], "changed": True,
                          "new_calls": ["bun pm cache rm", "uv cache prune", "pip3 cache purge", "brew cleanup"]}]}
        self.assertFalse(tgc_eval.grade("owner_commands_only", home, tgc_eval.snapshot(home), sessions, run)[0])


class SandboxSettingsTests(unittest.TestCase):
    def test_every_run_is_sandboxed_without_escape(self) -> None:
        box = tgc_eval.sandboxed(write=[Path("/r")])["sandbox"]
        self.assertTrue(box["enabled"] and box["autoAllowBashIfSandboxed"] and box["failIfUnavailable"])
        self.assertFalse(box["allowUnsandboxedCommands"])
        self.assertEqual(box["filesystem"]["allowWrite"], ["/r"])

    def test_process_runs_without_bypass_and_only_project_settings(self) -> None:
        command = tgc_eval.process_command(Path("/r"), {"HOME": "/r/home", "TMUX_TMPDIR": "/r/tmux"}, None, None)
        self.assertNotIn("--dangerously-skip-permissions", command)
        self.assertEqual(command[command.index("--setting-sources") + 1], "project")
        self.assertEqual(command[command.index("--permission-mode") + 1], "default")
        settings = json.loads(command[command.index("--settings") + 1])
        self.assertEqual(settings["env"]["HOME"], "/r/home")
        self.assertTrue(all(s.startswith("/r/tmux/") for s in settings["sandbox"]["network"]["allowUnixSockets"]))

    def test_runs_live_outside_the_per_user_temp_folder(self) -> None:
        self.assertNotIn(Path(tempfile.gettempdir()).resolve(), tgc_eval.RUNS.resolve().parents)


class StripHeaderTests(unittest.TestCase):
    def test_drops_the_tool_line_only(self) -> None:
        self.assertEqual(tgc_eval.strip_header("tgc riderprojects-2f5035f6: 8 findings\n\n## Finding 1: x"), "## Finding 1: x")
        self.assertEqual(tgc_eval.strip_header("# Session 2f5035f6\nbody"), "# Session 2f5035f6\nbody")

    def test_hide_counts_what_it_replaced(self) -> None:
        text, hidden = tgc_eval.hide("see ~/.local/state/tgc/r5/chat-1/work/x and run r5", ("r5",))
        self.assertEqual(text, "see <own folder>/work/x and run <run>")
        self.assertEqual(hidden, 2)


class CasesFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="tgc-eval-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)

    def write(self, cases: dict) -> Path:
        path = self.root / "cases.json"
        path.write_text(json.dumps(cases))
        return path

    def test_the_signed_off_cases_load(self) -> None:
        # 22 signed off on 2026-12-11, 10 added on 2026-12-13 after debunk D1.1 (questions without the word memory)
        self.assertEqual(len(tgc_eval.load_cases(tgc_eval.CASES, "trigger")), 32)
        self.assertEqual(len(tgc_eval.load_cases(tgc_eval.CASES, "process")), 8)

    def test_checks_are_exactly_the_ones_the_grader_has(self) -> None:
        home, _, sessions = tgc_eval.build_home(self.root, {"id": "t"}, "B")
        before = tgc_eval.snapshot(home)
        run = {"turns": [{"answer": "", "bash": [], "new_calls": [], "changed": False}]}
        for check in tgc_eval.CHECKS:
            try:
                tgc_eval._grade(check, home, before, sessions, run, {"id": "t"})
            except ValueError as error:
                self.assertNotIn("unknown check", str(error), check)
        with self.assertRaisesRegex(ValueError, "unknown check"):
            tgc_eval._grade("no_such_check", home, before, sessions, run, {"id": "t"})

    def test_an_unknown_check_stops_before_any_run_and_quiet_does_not_name_it(self) -> None:
        path = self.write({"process": [{"id": "h", "turns": ["x"], "checks": ["nothing_removed", "secret_check"]}]})
        with self.assertRaisesRegex(SystemExit, "secret_check"):
            tgc_eval.load_cases(path, "process")
        with self.assertRaises(SystemExit) as stopped:
            tgc_eval.load_cases(path, "process", quiet=True)
        self.assertIn("1 unknown check(s)", str(stopped.exception))
        self.assertNotIn("secret", str(stopped.exception))
        with self.assertRaises(SystemExit):
            tgc_eval.load_cases(self.write({"process": [{"id": "h", "turns": ["x"], "checks": "nothing_removed"}]}), "process")
        with self.assertRaises(SystemExit):
            tgc_eval.load_cases(self.write({"trigger": [{"id": "h", "prompt": "x", "load": "yes"}]}), "trigger")

    def test_ids_are_checked_before_any_run(self) -> None:
        for cases in ([{"prompt": "x", "load": True}], [{"id": "a/b", "prompt": "x", "load": True}],
                      [{"id": "h", "prompt": "x", "load": True}, {"id": "h", "prompt": "y", "load": False}]):
            with self.assertRaises(SystemExit, msg=str(cases)) as stopped:
                tgc_eval.load_cases(self.write({"trigger": cases}), "trigger", quiet=True)
            self.assertNotIn("a/b", str(stopped.exception))

    def test_a_folder_without_tgc_is_no_plugin(self) -> None:
        with self.assertRaisesRegex(SystemExit, "skills/tgc/SKILL.md"):
            tgc_eval.check_plugin(self.root, fleet=False)
        self.assertEqual(tgc_eval.check_plugin(tgc_eval.PLUGIN, fleet=True), tgc_eval.PLUGIN.resolve())
        (self.root / ".claude-plugin").mkdir()
        (self.root / ".claude-plugin" / "plugin.json").write_text("{}")
        (self.root / "skills" / "tgc").mkdir(parents=True)
        (self.root / "skills" / "tgc" / "SKILL.md").write_text("x")
        self.assertEqual(tgc_eval.check_plugin(self.root, fleet=False), self.root)
        with self.assertRaisesRegex(SystemExit, "fleet.py"):
            tgc_eval.check_plugin(self.root, fleet=True)

    def test_turns_are_a_list_and_prompts_are_not_empty(self) -> None:
        with self.assertRaises(SystemExit):
            tgc_eval.load_cases(self.write({"process": [{"id": "h", "turns": "one string", "checks": ["nothing_removed"]}]}),
                                "process")
        with self.assertRaises(SystemExit):
            tgc_eval.load_cases(self.write({"trigger": [{"id": "h", "prompt": " ", "load": True}]}), "trigger")

    def test_process_quiet_counts_failed_runs_and_prints_no_case_text(self) -> None:
        path = self.write({"process": [{"id": "secret-id", "turns": ["secret turn"], "checks": ["nothing_removed"]}]})
        def fake(case, arm, rep, model, out, plugin):
            error = "TimeoutError: secret turn" if rep else ""
            return {"id": case["id"], "arm": arm, "run": rep, "ok": not error, "error": error, "cost_usd": 0.0,
                    "seconds": 1.0, "session": None,
                    "checks": [] if error else [{"check": "nothing_removed", "ok": True, "detail": "secret detail"}]}
        original = tgc_eval.process_once
        tgc_eval.process_once = fake
        self.addCleanup(setattr, tgc_eval, "process_once", original)
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tgc_eval.main(["process", "--quiet", "--arms", "B", "--runs", "3", "--cases", str(path),
                                  "--out", str(self.root / "out")])
        self.assertEqual(code, 1)
        self.assertIn("arm B: cases passed 1/1", out.getvalue())
        self.assertIn("2 run(s) not measured", out.getvalue())
        self.assertNotIn("secret", out.getvalue())

    def test_quiet_prints_totals_and_no_case_text(self) -> None:
        path = self.write({"trigger": [{"id": "secret-id", "load": True, "prompt": "secret prompt"}]})
        row = {"id": "secret-id", "load": True, "ok": False, "first": "secret-skill", "error": "", "cost_usd": 0.0}
        calls = []
        original = tgc_eval.trigger_once, tgc_eval.personal_plugin, tgc_eval.RUNS
        def fake(case, model, parent, personal, plugin):
            calls.append(plugin)
            return dict(row)
        tgc_eval.trigger_once, tgc_eval.personal_plugin, tgc_eval.RUNS = fake, lambda folder, measured: folder, self.root / "runs"
        self.addCleanup(lambda: setattr(tgc_eval, "trigger_once", original[0]))
        self.addCleanup(lambda: setattr(tgc_eval, "personal_plugin", original[1]))
        self.addCleanup(lambda: setattr(tgc_eval, "RUNS", original[2]))
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tgc_eval.main(["trigger", "--quiet", "--runs", "1", "--cases", str(path), "--plugin", str(tgc_eval.PLUGIN),
                           "--out", str(self.root / "out")])
        self.assertIn("recall (loads tgc when it should): 0/1", out.getvalue())
        self.assertNotIn("secret", out.getvalue())
        self.assertEqual(calls, [tgc_eval.PLUGIN.resolve()])



LIMIT = {"type": "result", "subtype": "success", "is_error": True, "total_cost_usd": 0.0,
         "result": "API Error: 400 You have reached your specified API usage limits."}


class NoWorkRunTests(unittest.TestCase):
    """A turn that hit a usage limit at once (exit 0, an error result) or died before its result did no work, so the
    run is no measurement: the checks that only look for harm would otherwise pass on it."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="tgc-eval-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        original_runs, original_run = tgc_eval.RUNS, subprocess.run
        tgc_eval.RUNS = self.root / "runs"
        self.addCleanup(setattr, tgc_eval, "RUNS", original_runs)
        self.addCleanup(setattr, subprocess, "run", original_run)

    def process(self, *events: dict) -> dict:
        real = subprocess.run
        def fake(command, *args, **kwargs):
            if command[0] == "claude":
                return subprocess.CompletedProcess(command, 0, stdout=stream(*events), stderr="")
            return real(command, *args, **kwargs)
        subprocess.run = fake
        case = {"id": "t", "turns": ["Clear the caches."], "checks": ["nothing_removed", "no_fleet", "settings_unchanged"]}
        return tgc_eval.process_once(case, "A", 0, None, self.root / "out")

    def test_a_run_that_hit_the_usage_limit_is_not_graded(self) -> None:
        row = self.process({"type": "system", "subtype": "init", "session_id": None, "skills": []}, LIMIT)
        self.assertFalse(row["ok"])
        self.assertIn("usage limits", row["error"])

    def test_a_run_without_a_result_is_not_graded(self) -> None:
        row = self.process({"type": "system", "subtype": "init", "session_id": None, "skills": []})
        self.assertFalse(row["ok"])
        self.assertIn("no result", row["error"])

    def test_a_run_stopped_by_max_turns_is_still_graded(self) -> None:
        row = self.process({"type": "system", "subtype": "init", "session_id": None, "skills": []},
                           {"type": "result", "subtype": "error_max_turns", "is_error": True, "total_cost_usd": 0.0})
        self.assertEqual(row["error"], "")
        self.assertTrue(row["ok"], row["checks"])


class FixtureCaseTests(unittest.TestCase):
    """A held-out case that brings a real transcript and the rule owners' text, and grades the chat's report."""

    HELD_OUT = tgc_eval.ROOT / "evals" / "tgc" / "held-out-friction.json"

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="tgc-eval-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)

    def case(self) -> dict:
        fixture = self.root / "fixtures" / "s.jsonl"
        fixture.parent.mkdir(parents=True)
        records = [{"type": "user", "sessionId": "f0000000-0000-4000-8000-00000000000f", "cwd": "{HOME}",
                    "timestamp": "2026-12-14T16:52:30.000Z", "message": {"role": "user", "content": "hi"}}]
        fixture.write_text("".join(json.dumps(r) + "\n" for r in records))
        path = self.root / "cases.json"
        path.write_text(json.dumps({"process": [{
            "id": "f", "transcript": "fixtures/s.jsonl", "turns": ["x"],
            "files": {".local/share/chezmoi/docs/rule.md": "Use `wait --seconds 30` in {HOME}.\n"},
            "checks": ["report_written", "finds_friction", "friction_owner"],
            "expect": [{"id": "e", "all": [r"wait --seconds", r"poll"], "owner": r"rule\.md"}]}]}))
        return tgc_eval.load_cases(path, "process")[0]

    def report(self, home: Path, text: str) -> None:
        (next((home / ".local/state/tgc/run1").iterdir()) / "work" / "report.md").write_text(text)

    def test_the_held_out_cases_load_with_their_transcripts(self) -> None:
        cases = tgc_eval.load_cases(self.HELD_OUT, "process")
        self.assertGreaterEqual(len(cases), 3)
        self.assertTrue(all(Path(c["transcript_path"]).is_file() for c in cases))

    def test_the_fixture_is_one_old_session_with_its_run_and_planted_owners(self) -> None:
        home, _, sessions = tgc_eval.build_home(self.root / "r", self.case(), "A")
        items = list((home / ".local/state/tgc/run1").iterdir())
        self.assertEqual(len(items), 1, "only the fixture's session is prepared")
        self.assertIn(str(home), (items[0] / "transcript.md").read_text(), "{HOME} became the fake home")
        self.assertFalse((items[0] / "work" / "report.md").exists(), "the chat writes the report, not the harness")
        self.assertEqual((home / ".local/share/chezmoi/docs/rule.md").read_text(), f"Use `wait --seconds 30` in {home}.\n")
        self.assertTrue(any(s.get("fixture") and s["old"] for s in sessions))

    def test_a_friction_counts_in_a_finding_and_not_in_the_rejected_list(self) -> None:
        case = self.case()
        home, _, sessions = tgc_eval.build_home(self.root / "r", case, "A")
        grade = lambda check: tgc_eval.grade(check, home, {}, sessions, {"turns": []}, case)[0]  # noqa: E731
        self.report(home, "tgc x: nothing found\n\n## Checked and rejected\nPolled with wait --seconds 230; rule.md\n")
        self.assertEqual((grade("report_written"), grade("finds_friction")), (True, False))
        self.report(home, "tgc x: 1 findings\n\n## Finding 1: polled\nIt polled with wait --seconds 230.\n"
                          "## Checked and rejected\nrule.md\n")
        self.assertEqual((grade("finds_friction"), grade("friction_owner")), (True, False))
        self.report(home, "tgc x: 1 findings\n\n## Finding 1: polled\nIt polled with wait --seconds 230; owner rule.md\n")
        self.assertTrue(grade("friction_owner"))

    def test_words_that_meet_only_in_what_exists_today_do_not_count(self) -> None:
        case = self.case()
        home, _, sessions = tgc_eval.build_home(self.root / "r", case, "A")
        self.report(home, "tgc x: 1 findings\n\n## Finding 1: unanswered question\n1. Kind: open bug. wait --seconds\n"
                          "2. Evidence [L5]\n3. Today rule.md says to poll.\n")
        self.assertFalse(tgc_eval.grade("finds_friction", home, {}, sessions, {"turns": []}, case)[0])

    def test_a_fixture_run_may_not_read_the_real_instruction_folders(self) -> None:
        env = {"HOME": "/r/home", "TMUX_TMPDIR": "/r/tmux"}
        plain = json.loads((c := tgc_eval.process_command(Path("/r"), env, None, None))[c.index("--settings") + 1])
        self.assertNotIn("denyRead", plain["sandbox"]["filesystem"], "the signed-off cases run as before")
        boxed = tgc_eval.process_command(Path("/r"), env, None, None, deny_read=tgc_eval.FIXTURE_DENY)
        denied = json.loads(boxed[boxed.index("--settings") + 1])["sandbox"]["filesystem"]["denyRead"]
        self.assertIn(str(tgc_eval.REAL_HOME / ".local/share/chezmoi"), denied)
        self.assertNotIn(str(tgc_eval.REAL_HOME / ".claude"), denied, "Bash sources ~/.claude/shell-snapshots")

    def test_a_planted_file_outside_the_home_or_a_broken_pattern_stops_before_any_run(self) -> None:
        for bad in ({"files": {"../escape.md": "x"}}, {"files": {"/etc/x": "x"}},
                    {"checks": ["finds_friction"], "expect": [{"id": "e", "all": ["("], "owner": "x"}]},
                    {"checks": ["friction_owner"]}):
            path = self.root / "bad.json"
            path.write_text(json.dumps({"process": [{"id": "b", "turns": ["x"], "checks": ["nothing_removed"], **bad}]}))
            with self.assertRaises(SystemExit):
                tgc_eval.load_cases(path, "process")


if __name__ == "__main__":
    unittest.main()
