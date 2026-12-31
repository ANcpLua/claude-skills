"""Unit tests for scripts/check_sync.py: the parts that need no account copy and no model."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_sync  # noqa: E402


class FakeProcess:
    def __init__(self, lines: list[str]) -> None:
        self.stdout = iter(lines)

    def __enter__(self) -> "FakeProcess":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def kill(self) -> None:
        pass


class LoadedSkillsTests(unittest.TestCase):
    def loaded(self, *lines: str) -> list[str] | None:
        with mock.patch.object(check_sync.subprocess, "Popen", return_value=FakeProcess(list(lines))):
            return check_sync.loaded_skill_names()

    def test_reads_the_init_event(self) -> None:
        init = json.dumps({"type": "system", "subtype": "init", "skills": ["ancplua:tgc", {"name": "anthropic-skills:pdf"}]})
        self.assertEqual(self.loaded("not json\n", init + "\n"), ["ancplua:tgc", "anthropic-skills:pdf"])

    def test_no_init_event_is_no_empty_list(self) -> None:
        # claude stopped before its start event (an error, an update prompt): nothing was read, so nothing was checked.
        self.assertIsNone(self.loaded("Error: something went wrong\n"))

    def test_no_duplicates_fails_when_the_skills_could_not_be_read(self) -> None:
        ok, line = check_sync.duplicates([], None)
        self.assertFalse(ok)
        self.assertIn("could not", line)

    def test_no_duplicates_passes_and_fails_on_what_was_read(self) -> None:
        self.assertTrue(check_sync.duplicates([], ["ancplua:tgc", "deep-research"])[0])
        ok, line = check_sync.duplicates([], ["anthropic-skills:deep-research", "deep-research"])
        self.assertFalse(ok)
        self.assertIn('"anthropic-skills:deep-research": "off"', line)
        self.assertFalse(check_sync.duplicates(["tgc"], [])[0])



class MacReadsTheCloneTests(unittest.TestCase):
    """Since 2026-12-13 the Mac reads the skills from the clone through links in ~/.claude/skills,
    with ancplua@synced off: Claude Code picks up a SKILL.md edit there within a running session.
    Since 2026-12-15 the same holds for every plugin of the repository, crew included."""

    SKILLS = {"tgc": Path("plugins/ancplua/skills/tgc"), "mstest": Path("plugins/ancplua/skills/mstest"),
              "crew": Path("plugins/crew/skills/crew")}

    def setUp(self) -> None:
        import tempfile
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(__import__("shutil").rmtree, self.root)
        self.clone = self.root / "claude-skills"
        self.skills_dir = self.root / "skills"
        self.skills_dir.mkdir()
        for folder in self.SKILLS.values():
            (self.clone / folder).mkdir(parents=True)

    def test_every_skill_linked_to_the_clone_passes(self) -> None:
        for name, folder in self.SKILLS.items():
            (self.skills_dir / name).symlink_to(self.clone / folder)
        self.assertEqual(check_sync.unlinked(self.SKILLS, self.skills_dir, self.clone), [])

    def test_a_missing_link_or_a_copy_is_named(self) -> None:
        (self.skills_dir / "mstest").mkdir()
        self.assertEqual(check_sync.unlinked(self.SKILLS, self.skills_dir, self.clone), ["crew", "mstest", "tgc"])

    def test_a_link_into_another_plugins_folder_is_no_link_to_the_skill(self) -> None:
        (self.clone / "plugins/ancplua/skills/crew").mkdir(parents=True)
        (self.skills_dir / "crew").symlink_to(self.clone / "plugins/ancplua/skills/crew")
        self.assertEqual(check_sync.unlinked({"crew": self.SKILLS["crew"]}, self.skills_dir, self.clone), ["crew"])

    def test_every_plugin_of_the_repository_is_checked(self) -> None:
        self.assertIn("ancplua", check_sync.PLUGINS)
        self.assertIn("crew", check_sync.PLUGINS)

    def test_the_synced_plugin_loading_beside_the_links_is_a_duplicate(self) -> None:
        ok, line = check_sync.duplicates([], ["tgc", "ancplua:tgc"])
        self.assertFalse(ok)
        self.assertIn("claude plugin disable ancplua@synced", line)
        self.assertTrue(check_sync.duplicates([], ["tgc", "mstest"])[0])

    def test_a_second_plugin_loading_beside_its_link_is_a_duplicate(self) -> None:
        ok, line = check_sync.duplicates([], ["crew", "crew:crew", "tgc"], ["ancplua", "crew"])
        self.assertFalse(ok)
        self.assertIn("claude plugin disable crew@synced", line)
        self.assertNotIn("ancplua@synced", line)


class PluginChecksTests(unittest.TestCase):
    """The plugins the marketplace lists get the sync and drift checks, the others a note that says why not."""

    def setUp(self) -> None:
        import tempfile
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(__import__("shutil").rmtree, self.root)
        self.upstream = {"ancplua": {"skills/tgc/SKILL.md": b"tgc"}, "second": {"skills/new/SKILL.md": b"new"}}

    def account_copy(self, plugin: str, content: dict[str, bytes]) -> tuple[Path, dict]:
        folder = self.root / plugin
        for name, data in content.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
        return folder, {"version": "0063", "updatedAt": "2026-12-14T20:42:00Z"}

    def checks(self, expected: list[str], synced: dict[str, tuple[Path, dict]],
               enabled: dict[str, bool]) -> list[tuple[bool, str]]:
        return check_sync.plugin_checks(expected, synced, enabled, [], [], self.upstream.__getitem__)

    def test_a_plugin_the_marketplace_leaves_out_gets_a_note_with_its_reason(self) -> None:
        mac_only, new = check_sync.unlisted(["ancplua", "crew", "second"], {"ancplua"})
        self.assertTrue(mac_only.startswith("crew: Mac only, read from the clone"))
        self.assertTrue(new.startswith("second: not in the marketplace on origin/main yet"))
        self.assertEqual(check_sync.unlisted(["ancplua", "second"], {"ancplua", "second"}), [])

    def test_the_mac_reading_the_clone_and_an_equal_account_copy_pass(self) -> None:
        results = self.checks(["ancplua"], {"ancplua": self.account_copy("ancplua", self.upstream["ancplua"])},
                              {"ancplua@synced": False, "ancplua@inline": False})
        self.assertEqual([ok for ok, _ in results], [True, True])
        self.assertIn("ancplua@synced and ancplua@inline off", results[0][1])

    def test_an_account_copy_that_loads_and_differs_fails_both_checks(self) -> None:
        synced = {"ancplua": self.account_copy("ancplua", self.upstream["ancplua"]),
                  "second": self.account_copy("second", {"skills/new/SKILL.md": b"old"})}
        (pipe_ok, pipe), (first_ok, _), (drift_ok, drift) = self.checks(
            ["ancplua", "second"], synced, {"ancplua@synced": False, "ancplua@inline": False})
        self.assertFalse(pipe_ok)
        self.assertIn("claude plugin disable second@synced", pipe)
        self.assertIn('"second@inline": false', pipe)
        self.assertNotIn('"ancplua@inline": false', pipe)
        self.assertTrue(first_ok)
        self.assertFalse(drift_ok)
        self.assertIn("account copy of second", drift)
        self.assertIn("skills/new/SKILL.md", drift)

    def test_the_account_copy_that_claude_app_hands_to_its_sessions_is_a_second_pipe(self) -> None:
        # 2026-12-26: a session started by Claude.app listed every ancplua skill twice although ancplua@synced was off,
        # because the app passes the account's plugins itself, as <plugin>@inline.
        synced = {"ancplua": self.account_copy("ancplua", self.upstream["ancplua"])}
        (pipe_ok, pipe), (drift_ok, _) = self.checks(["ancplua"], synced, {"ancplua@synced": False})
        self.assertFalse(pipe_ok)
        self.assertIn('set "ancplua@inline": false in enabledPlugins', pipe)
        self.assertNotIn("claude plugin disable", pipe)
        self.assertTrue(drift_ok)
        (pipe_ok, _), _ = self.checks(["ancplua"], synced, {"ancplua@synced": False, "ancplua@inline": True})
        self.assertFalse(pipe_ok)

    def test_a_listed_plugin_the_account_lacks_fails(self) -> None:
        (pipe_ok, pipe), (drift_ok, drift) = self.checks(["ancplua"], {}, {})
        self.assertFalse(pipe_ok)
        self.assertIn("ancplua has not synced yet", pipe)
        self.assertNotIn("ancplua@inline\": false", pipe)
        self.assertFalse(drift_ok)
        self.assertEqual(drift, "no drift: nothing to compare until ancplua syncs")


if __name__ == "__main__":
    unittest.main()
