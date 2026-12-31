"""Unit tests for scripts/export_gemini_web.py."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import export_gemini_web as exporter  # noqa: E402


class ExportGeminiWebTests(unittest.TestCase):
    def test_default_export_matches_2026_12_04_counts_and_hashes(self) -> None:
        expected_counts = {
            "csharp-15": (5, 6),
            "mstest-assertions": (5, 9),
            "mstest": (20, 32),
            "csharp-union-types": (7, 56),
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            manifest_path = Path(tmp) / "manifest.json"
            rc = exporter.main(["--output", str(out), "--manifest", str(manifest_path)])
            self.assertEqual(rc, 0)

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            by_name = {entry["skill"]: entry for entry in manifest["skills"]}
            self.assertEqual(set(by_name), set(exporter.DEFAULT_SKILLS))
            self.assertNotIn("agent-outbox", by_name)

            for skill, (want_exported, want_source) in expected_counts.items():
                entry = by_name[skill]
                self.assertEqual(
                    (entry["exportedFiles"], entry["sourceFiles"]),
                    (want_exported, want_source),
                    msg=skill,
                )
                for rel, digest in entry["kept"].items():
                    src_bytes = (exporter.SKILLS[skill] / rel).read_bytes()
                    dst_bytes = (out / skill / rel).read_bytes()
                    self.assertEqual(src_bytes, dst_bytes, msg=f"{skill}/{rel}")
                    self.assertEqual(hashlib.sha256(dst_bytes).hexdigest(), digest)

            for exported in out.rglob("*"):
                if not exported.is_file():
                    continue
                rel = exported.relative_to(out)
                self.assertFalse(any(p.startswith(".") for p in rel.parts), msg=str(rel))
                self.assertIn(exported.suffix.lower(), {".md", ".json"}, msg=str(rel))

    def test_drop_harnesses_excludes_runner_evidence_global_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            info = exporter.export_skill(
                exporter.SKILLS["mstest"], out, drop_harnesses=True
            )
            self.assertNotIn("assets/runner-evidence/global.json", info["kept"])
            self.assertFalse((out / "mstest" / "assets" / "runner-evidence" / "global.json").exists())

    def test_wrap_examples_wraps_linked_cs_and_rewrites_links_without_mutating_source(self) -> None:
        union_skill_md = exporter.SKILLS["csharp-union-types"] / "SKILL.md"
        src_before = union_skill_md.read_bytes()

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            union_info = exporter.export_skill(
                exporter.SKILLS["csharp-union-types"], out, wrap_examples=True
            )
            assertions_info = exporter.export_skill(
                exporter.SKILLS["mstest-assertions"], out, wrap_examples=True
            )

            self.assertEqual(union_skill_md.read_bytes(), src_before)
            self.assertEqual(union_info["danglingLinks"], [])
            self.assertEqual(assertions_info["danglingLinks"], [])
            self.assertIn("examples/work-estimates.cs.md", union_info["wrapped"])
            self.assertIn("examples/EqualityExamples.cs.md", assertions_info["wrapped"])

            wrapped_text = (out / "csharp-union-types" / "examples" / "work-estimates.cs.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("```csharp\n", wrapped_text)
            exported_skill_md = (out / "csharp-union-types" / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("(examples/work-estimates.cs.md)", exported_skill_md)

    def test_hidden_files_and_leftovers_stay_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "demo"
            for name in ("SKILL.md", ".notes/private.md", "references/.draft.md", "__pycache__/old.md", "references/kept.md"):
                (skill / name).parent.mkdir(parents=True, exist_ok=True)
                (skill / name).write_text("text\n", encoding="utf-8")

            info = exporter.export_skill(skill, Path(tmp) / "out")

            self.assertEqual(sorted(info["kept"]), ["SKILL.md", "references/kept.md"])
            exported = (Path(tmp) / "out").rglob("*.md")
            self.assertEqual(sorted(f.name for f in exported), ["SKILL.md", "kept.md"])

    def test_zip_writes_valid_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            rc = exporter.main(["--output", str(out), "--skills", "csharp-15", "--zip"])
            self.assertEqual(rc, 0)
            archive = out / "csharp-15.zip"
            self.assertTrue(archive.is_file())
            with zipfile.ZipFile(archive) as zf:
                self.assertEqual(
                    zf.namelist(),
                    ["csharp-15/SKILL.md", *(f"csharp-15/references/{page}.md" for page in ("extended-layout", "memory-safety", "roslyn", "runtime-async"))],
                )

    def test_a_link_whose_text_is_code_is_a_link_and_code_that_looks_like_one_is_not(self) -> None:
        text = "See [`A.cs`](A.cs), `[b](B.cs)`, ``[`c`](C.cs)`` and [d `x`](D.cs#y).\n```\n[e](E.cs)\n```\n"
        seen: list[str] = []
        out = exporter.rewrite_markdown_links(text, lambda m: seen.append(m.group(2)) or f"{m.group(1)}!{m.group(3)}")
        self.assertEqual(seen, ["A.cs", "D.cs#y"])
        self.assertEqual(out, text.replace("(A.cs)", "(!)").replace("(D.cs#y)", "(!)"))

    def test_wrap_examples_handles_backtick_fences_and_skips_code_spans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "sample-skill"
            (skill / "examples").mkdir(parents=True)
            (skill / "examples" / "demo.cs").write_text(
                "// ```example```\nclass Demo {}\n", encoding="utf-8"
            )
            (skill / "SKILL.md").write_text(
                "---\nname: sample-skill\ndescription: sample\n---\n\n"
                "Real link: [demo](examples/demo.cs).\n"
                "Inline: `[demo](examples/demo.cs)` and ``[demo](examples/demo.cs)``.\n\n"
                "```markdown\n[demo](examples/demo.cs)\n```\n\n"
                "~~~\n[demo](examples/demo.cs)\n~~~\n",
                encoding="utf-8",
            )
            out = root / "out"
            info = exporter.export_skill(skill, out, wrap_examples=True)
            self.assertEqual(info["danglingLinks"], [])
            wrapped = (out / "sample-skill" / "examples" / "demo.cs.md").read_text(encoding="utf-8")
            self.assertIn("````csharp\n// ```example```\nclass Demo {}\n````\n", wrapped)

            exported_md = (out / "sample-skill" / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("Real link: [demo](examples/demo.cs.md).", exported_md)
            self.assertIn("Inline: `[demo](examples/demo.cs)`", exported_md)
            self.assertIn("``[demo](examples/demo.cs)``", exported_md)
            self.assertIn("```markdown\n[demo](examples/demo.cs)\n```", exported_md)
            self.assertIn("~~~\n[demo](examples/demo.cs)\n~~~", exported_md)

    def test_every_skill_of_every_plugin_is_exported_or_excluded(self) -> None:
        folders = {p.parent.name for p in exporter.PLUGINS_ROOT.glob("*/skills/*/SKILL.md")}
        listed = set(exporter.DEFAULT_SKILLS) | set(exporter.EXCLUDED_SKILLS)
        self.assertEqual(folders, listed, "add a new skill to DEFAULT_SKILLS or EXCLUDED_SKILLS")
        self.assertFalse(set(exporter.DEFAULT_SKILLS) & set(exporter.EXCLUDED_SKILLS))

    def test_crew_needs_the_mac_and_stays_out(self) -> None:
        self.assertEqual(exporter.SKILLS["crew"], exporter.PLUGINS_ROOT / "crew" / "skills" / "crew")
        self.assertIn("crew", exporter.EXCLUDED_SKILLS)
        self.assertNotIn("crew", exporter.DEFAULT_SKILLS)

    def test_a_skills_root_exports_from_that_folder_alone(self) -> None:
        # gemini-web-skill-sync passes RefTrace's skills this way.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo" / "plugins" / "other" / "skills"
            (root / "only-here").mkdir(parents=True)
            (root / "only-here" / "SKILL.md").write_text("---\nname: only-here\ndescription: x\n---\nbody\n")
            out = Path(tmp) / "out"
            self.assertEqual(exporter.main(["--output", str(out), "--skills-root", str(root), "--skills", "only-here"]), 0)
            self.assertTrue((out / "only-here" / "SKILL.md").is_file())
            self.assertEqual(exporter.main(["--output", str(out), "--skills-root", str(root), "--skills", "mstest"]), 2)
            self.assertEqual(exporter.main(["--output", str(root / "_exported"), "--skills-root", str(root),
                                            "--skills", "only-here"]), 2)

    def test_refuses_output_inside_plugins_and_unknown_skill(self) -> None:
        for plugin in ("ancplua", "crew"):
            with self.subTest(plugin=plugin):
                rc_inside = exporter.main(["--output", str(exporter.PLUGINS_ROOT / plugin / "_exported")])
                self.assertEqual(rc_inside, 2)
        with tempfile.TemporaryDirectory() as tmp:
            rc_missing = exporter.main(["--output", tmp, "--skills", "does-not-exist"])
            self.assertEqual(rc_missing, 2)

    def test_every_skill_is_in_exactly_one_list(self) -> None:
        on_disk = set(exporter.SKILLS)
        listed = set(exporter.DEFAULT_SKILLS) | set(exporter.EXCLUDED_SKILLS)
        self.assertEqual(on_disk - listed, set(), "add each skill to DEFAULT_SKILLS or EXCLUDED_SKILLS")
        self.assertEqual(set(exporter.DEFAULT_SKILLS) & set(exporter.EXCLUDED_SKILLS), set())


if __name__ == "__main__":
    unittest.main()
