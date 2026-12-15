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

    SKILLS = {"tgc": Path("plugins/ancplua/skills/tgc"), "grill-me": Path("plugins/ancplua/skills/grill-me"),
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
        (self.skills_dir / "grill-me").mkdir()
        self.assertEqual(check_sync.unlinked(self.SKILLS, self.skills_dir, self.clone), ["crew", "grill-me", "tgc"])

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
        self.assertTrue(check_sync.duplicates([], ["tgc", "grill-me"])[0])

    def test_a_second_plugin_loading_beside_its_link_is_a_duplicate(self) -> None:
        ok, line = check_sync.duplicates([], ["crew", "crew:crew", "tgc"], ["ancplua", "crew"])
        self.assertFalse(ok)
        self.assertIn("claude plugin disable crew@synced", line)
        self.assertNotIn("ancplua@synced", line)


if __name__ == "__main__":
    unittest.main()
