import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import typespec_watch as watch  # noqa: E402


class DecideTests(unittest.TestCase):
    def test_nami_moved_takes_priority_over_a_newer_npm_release(self) -> None:
        self.assertEqual(watch.decide("1.19.0", "1.20.0", "1.21.0"), ("sync", "1.20.0"))

    def test_a_newer_npm_release_is_a_preview_while_nami_stays(self) -> None:
        self.assertEqual(watch.decide("1.19.0", "1.19.0", "1.20.0"), ("preview", "1.20.0"))

    def test_equal_versions_are_idle(self) -> None:
        self.assertEqual(watch.decide("1.19.0", "1.19.0", "1.19.0"), ("idle", "1.19.0"))

    def test_an_older_npm_latest_is_no_preview(self) -> None:
        # nami and the skill can sit on a prerelease that npm's `latest` has not reached.
        self.assertEqual(watch.decide("1.20.0-dev.3", "1.20.0-dev.3", "1.19.0"), ("idle", "1.20.0-dev.3"))

    def test_release_is_newer_than_its_prerelease(self) -> None:
        self.assertTrue(watch.newer("1.20.0", "1.20.0-dev.3"))
        self.assertTrue(watch.newer("1.20.0-dev.0", "1.19.0"))
        self.assertFalse(watch.newer("1.19.0", "1.19.0"))
        self.assertTrue(watch.newer("1.100.0", "1.20.0"))


class TextTests(unittest.TestCase):
    def test_failures_are_the_lines_the_verifier_marks(self) -> None:
        output = "TypeSpec 1.20.0: 51 probes from 6 files\nPASS  a\nFAIL  x.md probe b: expected ok\nFAIL  x.md probe c: expected ok\n"
        self.assertEqual(len(watch.failures(output)), 2)
        text = watch.probes_text(False, output)
        self.assertIn("2 problem(s) among 51 probes", text)
        self.assertIn("probe b", text)
        self.assertEqual(watch.probes_text(True, output), "All 51 probes pass.")

    def test_a_run_that_printed_no_failure_shows_its_output(self) -> None:
        self.assertIn("bun install failed", watch.probes_text(False, "bun install failed: no such version"))

    def test_issue_ticks_follow_the_versions(self) -> None:
        preview = watch.issue_body("1.20.0", "1.19.0", "1.19.0", "1.20.0", "All 51 probes pass.", "waits for step 1")
        self.assertIn("- [ ] 1. nami pins `1.20.0`", preview)
        self.assertIn("- [ ] 2. the skill is checked with `1.20.0`: waits for step 1", preview)
        moved = watch.issue_body("1.20.0", "1.19.0", "1.20.0", "1.20.0", "All 51 probes pass.", "open the pull request")
        self.assertIn("- [x] 1. nami pins `1.20.0`", moved)
        self.assertIn("- [ ] 2.", moved)
        merged = watch.issue_body("1.20.0", "1.20.0", "1.20.0", "1.20.0", "merged", "done")
        self.assertIn("- [x] 2. the skill is checked with `1.20.0`: done", merged)
        self.assertIn("- [ ] 3. the copy in Gemini Web", merged)

    def test_the_same_state_gives_the_same_text(self) -> None:
        once = watch.issue_body("1.20.0", "1.19.0", "1.19.0", "1.20.0", "All 51 probes pass.", "waits")
        self.assertEqual(once, watch.issue_body("1.20.0", "1.19.0", "1.19.0", "1.20.0", "All 51 probes pass.", "waits"))


NOTES = """## @typespec/compiler


### Features

- [#12647](https://github.com/microsoft/typespec/pull/12647) Add `DocData.sourceTarget` to report diagnostics. The field is available through `getDocData`.

  ```ts
  const target = getDocData(program, type)?.sourceTarget ?? type;
  ```
- [#12640](https://github.com/microsoft/typespec/pull/12640) Make the deprecated `tsp vs install` command check for a newer editor.

### Bug Fixes

- [#12060](https://github.com/microsoft/typespec/pull/12060) Serialize numeric `default` values as strings when the scalar uses `@encode(string)`.

## @typespec/json-schema

- [#12619](https://github.com/microsoft/typespec/pull/12619) Support a `file-name` template for schema filenames.

## typespec-vscode

- [#1](https://github.com/microsoft/typespec/pull/1) Something for the editor extension with `getDocData`.
"""
CORPUS = 'const data = getDocData(program, scalar);\n@encode(string)\nscalar DurationNs extends uint64;\n    file-name: "{name}.schema.{ext}"\n  default: 5\n'


class RelevanceTests(unittest.TestCase):
    def test_only_the_packages_nami_installs_are_quoted_and_entries_that_name_its_code_are_marked(self) -> None:
        text = watch.notes_for_nami(NOTES, {"@typespec/compiler", "@typespec/json-schema"}, CORPUS)
        self.assertIn("**@typespec/compiler**", text)
        self.assertIn("- ● (pull request 12647) Add `DocData.sourceTarget`", text)
        self.assertIn("*nami names `getDocData`*", text)  # the corpus has getDocData and no sourceTarget
        self.assertIn("- (pull request 12640) Make the deprecated", text)  # names nothing nami has: listed, not marked
        self.assertIn("- ● (pull request 12060)", text)
        self.assertIn("- ● (pull request 12619)", text)
        self.assertIn("Left out, because nami does not install them: `typespec-vscode`.", text)
        self.assertNotIn("editor extension", text)

    def test_no_link_and_no_issue_reference_to_the_other_repository_is_written(self) -> None:
        # A link or `owner/repo#N` in a public issue shows up on the pull request it names.
        text = watch.notes_for_nami(NOTES, {"@typespec/compiler"}, CORPUS)
        self.assertNotIn("github.com/microsoft", text)
        self.assertNotIn("#12647", text)

    def test_plain_words_are_not_names(self) -> None:
        self.assertEqual(watch.distinctive_names("Emit `default` and `examples` as `string` when `@encode(string)` is used with `file-name`."),
                         ["@encode", "file-name"])
        self.assertFalse(watch.named_in("getReturnsDocData", CORPUS))
        self.assertTrue(watch.named_in("DocData.sourceTarget", "x.sourceTarget = 1"))

    def test_a_failing_probe_names_its_place_in_nami(self) -> None:
        reference = (watch.SKILL / "references" / "compiler-and-emitters.md").read_text(encoding="utf-8")
        self.assertEqual(watch.nami_places(reference, "doc-source-target"),
                         ["contracts/emitters/nami-lint/src/rules/confusable-identity-documented.ts"])
        self.assertEqual(watch.nami_places(reference, "no-such-probe"), [])
        output = "TypeSpec 1.20.0: 51 probes from 6 files\nFAIL  compiler-and-emitters.md probe doc-source-target: check.mjs exited 1\n"
        self.assertIn("in nami: contracts/emitters/nami-lint/src/rules/confusable-identity-documented.ts", watch.probes_text(False, output))

    def test_the_notes_section_appears_only_when_there_are_notes(self) -> None:
        without = watch.issue_body("1.20.0", "1.19.0", "1.19.0", "1.20.0", "All 51 probes pass.", "waits")
        self.assertNotIn("### Release notes", without)
        with_notes = watch.issue_body("1.20.0", "1.19.0", "1.19.0", "1.20.0", "All 51 probes pass.", "waits", "**@typespec/compiler**")
        self.assertIn("### Release notes, for the packages nami installs", with_notes)
        self.assertIn("a pointer for reading, not a", with_notes)


class BumpTests(unittest.TestCase):
    def test_bump_moves_the_pins_that_share_the_compiler_version_and_the_version_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp)
            (skill / "scripts").mkdir()
            (skill / "scripts" / "package.json").write_text(json.dumps({"dependencies": {
                "@typespec/compiler": "1.19.0", "@typespec/json-schema": "1.19.0", "@typespec/versioning": "0.89.0"}}), encoding="utf-8")
            (skill / "SKILL.md").write_text("This skill was last checked with TypeSpec `1.19.0`. Compare.\n", encoding="utf-8")
            watch.bump(skill, "1.19.0", "1.20.0", install=False)
            pins = json.loads((skill / "scripts" / "package.json").read_text(encoding="utf-8"))["dependencies"]
            self.assertEqual(pins, {"@typespec/compiler": "1.20.0", "@typespec/json-schema": "1.20.0", "@typespec/versioning": "0.89.0"})
            self.assertIn("checked with TypeSpec `1.20.0`", (skill / "SKILL.md").read_text(encoding="utf-8"))

    def test_the_real_skill_has_exactly_one_version_line_that_equals_its_pin(self) -> None:
        text = (watch.SKILL / "SKILL.md").read_text(encoding="utf-8")
        found = watch.VERSION_LINE.findall(text)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1], watch.skill_pin())


if __name__ == "__main__":
    unittest.main()
