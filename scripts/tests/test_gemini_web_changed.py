"""Unit tests for scripts/gemini_web_changed.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import export_gemini_web as exporter  # noqa: E402
import gemini_web_changed as changed  # noqa: E402

SKILL = "plugins/ancplua/skills/{}/SKILL.md"


class PickTests(unittest.TestCase):
    def test_only_changed_default_skills_are_exported(self) -> None:
        result = changed.pick([SKILL.format("mstest"), "plugins/ancplua/skills/mstest/references/x.md",
                               SKILL.format("grill-me"), "README.md"])
        self.assertEqual(result["export"], ["grill-me", "mstest"])
        self.assertEqual(result["excluded"], {})
        self.assertEqual(result["reason"], "changed skills")

    def test_excluded_skills_are_reported_with_their_reason(self) -> None:
        result = changed.pick([SKILL.format("use-railway"), SKILL.format("csharp-15")])
        self.assertEqual(result["export"], ["csharp-15"])
        self.assertEqual(result["excluded"], {"use-railway": exporter.EXCLUDED_SKILLS["use-railway"]})

    def test_a_change_to_the_export_exports_every_default_skill(self) -> None:
        for path in sorted(changed.EXPORT_ALL_PATHS):
            with self.subTest(path=path):
                result = changed.pick([path])
                self.assertEqual(result["export"], sorted(exporter.DEFAULT_SKILLS))
                self.assertEqual(result["reason"], "export changed")

    def test_unknown_before_exports_every_default_skill(self) -> None:
        self.assertEqual(changed.pick(None)["export"], sorted(exporter.DEFAULT_SKILLS))

    def test_a_skill_in_neither_list_is_flagged(self) -> None:
        result = changed.pick([SKILL.format("new-skill"), SKILL.format("mstest")], present={"new-skill", "mstest"})
        self.assertEqual(result["export"], ["mstest"])
        self.assertEqual(result["unlisted"], ["new-skill"])

    def test_a_deleted_skill_is_not_exported(self) -> None:
        result = changed.pick([SKILL.format("mstest")], present=set())
        self.assertEqual(result["export"], [])

    def test_a_change_in_another_plugin_is_picked_and_crew_stays_out(self) -> None:
        result = changed.pick(["plugins/crew/skills/crew/scripts/crew", "plugins/crew/.claude-plugin/plugin.json",
                               "plugins/other/skills/grill-me/SKILL.md"])
        self.assertEqual(result["export"], ["grill-me"])
        self.assertEqual(result["excluded"], {"crew": exporter.EXCLUDED_SKILLS["crew"]})
        self.assertEqual(result["unlisted"], [])

    def test_every_skill_is_in_exactly_one_list(self) -> None:
        on_disk = set(exporter.SKILLS)
        listed = set(exporter.DEFAULT_SKILLS) | set(exporter.EXCLUDED_SKILLS)
        self.assertEqual(on_disk - listed, set(), "add each skill to DEFAULT_SKILLS or EXCLUDED_SKILLS")
        self.assertEqual(set(exporter.DEFAULT_SKILLS) & set(exporter.EXCLUDED_SKILLS), set())


class ChangedPathsTests(unittest.TestCase):
    def test_zero_sha_and_unknown_commit_mean_unknown(self) -> None:
        self.assertIsNone(changed.changed_paths("0" * 40, "HEAD"))
        self.assertIsNone(changed.changed_paths("", "HEAD"))
        self.assertIsNone(changed.changed_paths("f" * 40, "HEAD"))

    def test_real_range_lists_paths(self) -> None:
        root = changed.ROOT
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
        parent = subprocess.run(["git", "rev-parse", "HEAD~1"], cwd=root, capture_output=True, text=True).stdout.strip()
        if not parent:
            self.skipTest("no parent commit")
        expected = subprocess.run(["git", "diff", "--name-only", parent, head], cwd=root, capture_output=True,
                                  text=True).stdout.split()
        self.assertEqual(changed.changed_paths(parent, head), expected)


class SummaryTests(unittest.TestCase):
    def test_summary_names_each_skill_to_replace(self) -> None:
        picked = {"reason": "changed skills", "export": ["mstest"], "excluded": {"use-railway": "needs the CLI"},
                  "unlisted": ["new-skill"]}
        manifest = {"skills": [{"skill": "mstest", "exportedFiles": 20, "sourceFiles": 42, "wrapped": [1, 2],
                                "danglingLinks": []}]}
        text = changed.summary(picked, manifest)
        self.assertIn("| `mstest` | 20 of 42 | 2 | 0 |", text)
        self.assertIn("gemini-web-skill-sync", text)
        self.assertIn("Replace skill", text)
        self.assertIn("More > Install", text)
        self.assertIn("- `use-railway`: needs the CLI", text)
        self.assertIn("- `new-skill`", text)

    def test_summary_reads_the_real_exporter_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            manifest_path = out / "manifest.json"
            code = exporter.main(["--output", str(out), "--manifest", str(manifest_path), "--wrap-examples",
                                  "--drop-harnesses", "--zip", "--skills", "grill-me", "mstest-assertions"])
            self.assertEqual(code, 0)
            import json
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertTrue((out / "grill-me.zip").is_file())
        picked = {"reason": "changed skills", "export": ["grill-me", "mstest-assertions"], "excluded": {},
                  "unlisted": []}
        text = changed.summary(picked, manifest)
        self.assertNotIn("export missing", text)
        self.assertIn("| `grill-me` | 1 of 1 |", text)

    def test_summary_without_changes_says_so(self) -> None:
        text = changed.summary({"reason": "changed skills", "export": [], "excluded": {}, "unlisted": []}, None)
        self.assertIn("nothing needs replacing", text)


if __name__ == "__main__":
    unittest.main()
