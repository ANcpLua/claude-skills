"""Unit tests for scripts/check_skills.py and scripts/repo_plugins.py: every plugin folder is checked."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_skills  # noqa: E402
import repo_plugins  # noqa: E402


def skill(root: Path, plugin: str, name: str, description: str = "Use when testing.") -> None:
    folder = root / "plugins" / plugin / "skills" / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\nbody\n", encoding="utf-8")


class EveryPluginFolderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.root / ".claude-plugin").mkdir()
        (self.root / ".claude-plugin/marketplace.json").write_text(json.dumps(
            {"name": "m", "plugins": [{"name": "one", "source": "./plugins/one"}]}), encoding="utf-8")
        skill(self.root, "one", "first")
        (self.root / "plugins/one/.claude-plugin").mkdir()
        (self.root / "plugins/one/.claude-plugin/plugin.json").write_text('{"name": "one"}', encoding="utf-8")

    def check(self) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(check_skills, "ROOT", self.root), contextlib.redirect_stdout(out):
            code = check_skills.main()
        return code, out.getvalue()

    def test_a_listed_plugin_with_a_manifest_passes(self) -> None:
        self.assertEqual(self.check(), (0, "1 skills in 1 plugins checked, 0 problem(s)\n"))

    def test_a_folder_without_a_manifest_is_still_a_plugin_and_checked(self) -> None:
        # The first version of repo_plugins skipped it, so its skills went unchecked (review of PR 107).
        skill(self.root, "two", "bad", "Use <when> testing.")
        (self.root / "plugins/two/skills/bad/SKILL.md").write_text(
            "---\nname: wrong-name\ndescription: Use <when> testing.\n---\n", encoding="utf-8")
        self.assertEqual(repo_plugins.plugins(self.root), ["one", "two"])
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plugins/two/.claude-plugin/plugin.json", out)
        self.assertIn("plugins/two: not in .claude-plugin/marketplace.json", out)
        self.assertIn("name 'wrong-name' must match the folder", out)
        self.assertIn("contains < or >", out)

    def test_a_skill_name_two_plugins_share_fails(self) -> None:
        skill(self.root, "two", "first")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("skill name 'first' is in 2 plugins", out)

    def write(self, path: str, content: dict) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(json.dumps(content), encoding="utf-8")

    def test_a_plugin_only_the_mac_can_run_stays_out_of_the_marketplace(self) -> None:
        # Until 2026-12-31 claude.ai offered crew with an Add button, though it needs tmux and agy on the Mac.
        skill(self.root, "crew", "crew")
        self.write("plugins/crew/.claude-plugin/plugin.json", {"name": "crew"})
        self.assertEqual(self.check(), (0, "2 skills in 2 plugins checked, 0 problem(s)\n"))
        self.write(".claude-plugin/marketplace.json",
                   {"name": "m", "plugins": [{"name": "one", "source": "./plugins/one"},
                                             {"name": "crew", "source": "./plugins/crew"}]})
        self.assertEqual(self.check(), (1, "plugins/crew: in .claude-plugin/marketplace.json, though only the Mac can "
                                           "run it (MAC_ONLY)\n2 skills in 2 plugins checked, 1 problem(s)\n"))

    def test_a_version_in_a_plugins_manifest_fails(self) -> None:
        # ancplua stood at 1.10.12 through 87 commits: `claude plugin update` compares that number alone.
        self.write("plugins/one/.claude-plugin/plugin.json", {"name": "one", "version": "1.10.12"})
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plugins/one/.claude-plugin/plugin.json: names a version", out)

    def test_a_version_in_the_marketplace_entry_fails(self) -> None:
        self.write(".claude-plugin/marketplace.json",
                   {"name": "m", "plugins": [{"name": "one", "source": "./plugins/one", "version": "1.0.0"}]})
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn(".claude-plugin/marketplace.json: names a version", out)


class CopiesTests(unittest.TestCase):
    """A file two skill folders share stays one file: COPIES lists every copy, and they are equal byte for byte."""

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.copies = {"core.py": ("plugins/a/skills/x/scripts/core.py", "plugins/b/skills/y/core.py")}
        for path in self.copies["core.py"]:
            (self.root / path).parent.mkdir(parents=True)
            (self.root / path).write_bytes(b"one core\n")

    def problems(self) -> list[str]:
        with mock.patch.object(check_skills, "COPIES", self.copies):
            return check_skills.copy_problems(self.root)

    def test_equal_copies_pass(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_a_copy_that_drifted_fails(self) -> None:
        (self.root / "plugins/b/skills/y/core.py").write_bytes(b"one core\n# edited here only\n")
        (problem,) = self.problems()
        self.assertIn("core.py differs between plugins/a/skills/x/scripts/core.py and plugins/b/skills/y/core.py",
                      problem)

    def test_a_missing_copy_fails(self) -> None:
        (self.root / "plugins/b/skills/y/core.py").unlink()
        self.assertEqual(self.problems(), ["plugins/b/skills/y/core.py: missing; core.py is kept as a copy in 2 "
                                           "skill folders (COPIES)"])

    def test_an_unlisted_copy_fails(self) -> None:
        (self.root / "plugins/b/skills/z").mkdir(parents=True)
        (self.root / "plugins/b/skills/z/core.py").write_bytes(b"one core\n")
        self.assertEqual(self.problems(), ["plugins/b/skills/z/core.py: a copy of core.py that COPIES doesn't list, "
                                           "so nothing keeps it in step"])

    def test_a_copy_that_is_a_link_fails(self) -> None:
        link = self.root / "plugins/b/skills/y/core.py"
        link.unlink()
        link.symlink_to(self.root / "plugins/a/skills/x/scripts/core.py")
        self.assertEqual(self.problems(), ["plugins/b/skills/y/core.py: a link; core.py is kept as a plain copy, so "
                                           "its folder works copied alone"])

    def test_copies_moved_out_of_their_folders_still_count(self) -> None:
        # Both moved to a shared folder and then drifted: the listed copies are missing and the moved ones unlisted.
        for path in self.copies["core.py"]:
            (self.root / path).unlink()
        (self.root / "lib").mkdir()
        (self.root / "lib/core.py").write_bytes(b"one core\n")
        problems = self.problems()
        self.assertEqual(len(problems), 3, problems)
        self.assertIn("lib/core.py: a copy of core.py that COPIES doesn't list, so nothing keeps it in step", problems)

    def test_the_repositorys_copies_are_one_file(self) -> None:
        self.assertEqual(check_skills.copy_problems(check_skills.ROOT), [])
        for path in check_skills.COPIES["tmux_core.py"]:
            self.assertTrue((check_skills.ROOT / path).is_file(), path)


if __name__ == "__main__":
    unittest.main()
