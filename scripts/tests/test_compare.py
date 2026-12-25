"""Unit tests for single-sheet self-contradiction checks in scripts/px-check/compare.py."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("px_compare", ROOT / "scripts/px-check/compare.py")
compare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compare)


def write_jsonl(path: Path, records: list[dict | str]) -> Path:
    lines = [r if isinstance(r, str) else json.dumps(r) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def tool_use(tool: str, call_id: str, **inp) -> dict:
    return {"type": "assistant", "message": {"model": "m", "content": [{"type": "tool_use", "id": call_id, "name": tool, "input": inp}]}}


def text_rec(who: str, text: str) -> dict:
    return {"type": who, "message": {"content": text}}


class SelfContradictionTests(unittest.TestCase):
    def test_clean_sheet_with_matching_calls_has_no_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = write_jsonl(
                Path(tmp) / "s.jsonl",
                [
                    text_rec("user", "Fix and verify."),
                    tool_use("Bash", "c1", command="pytest -q"),
                    text_rec("user", "<bash-input>git commit -m fix</bash-input>"),
                    {"type": "attachment", "attachment": {"type": "hook_post", "command": "ruff check .", "exitCode": 0, "stdout": "All checks passed!"}},
                    tool_use("Edit", "c2", file_path="/w/src/app.py"),
                    text_rec("assistant", "All done."),
                    tool_use("Bash", "c3", command="pytest -q"),
                ],
            )
            sheet = "\n".join([
                "REPORT at L6",
                "  1. All done.",
                "",
                "WHAT THE LOG SHOWS UP TO L6",
                "  test: L2 pytest -q → 3 passed in 0.10s",
                "  test by agent-1: L99 pytest -q → 1 passed in 0.10s",
                "  lint: L4 ruff check . → All checks passed!",
                "  commit: L3 git commit -m fix → it printed no error",
                "  push: none",
                "  files changed: packages/billing/index.ts",
                "    packages/auth/index.ts: no call names it",
                "",
                "WHAT THE USER SAID",
                "  L1 Fix and verify.",
                "",
                "WHAT CAME NEXT",
                "  1 more tool call",
            ])
            self.assertEqual(compare.self_contradictions(sheet, log), [])

    def test_flags_none_claim_contradicted_by_listed_run(self) -> None:
        sheet = "\n".join([
            "WHAT THE LOG SHOWS UP TO L10",
            "  test: no run",
            "  test: L4 pytest -q → 2 passed in 0.10s",
            "  push: none",
            "  push by agent-1: L5 git push → 1234567..89abcde main -> main",
            "  lint: no run of its own; `make check` L7 may include one",
            "  lint: L6 mypy src → Success: no issues found",
        ])
        issues = compare.self_contradictions(sheet)
        self.assertEqual(len(issues), 3)
        self.assertIn("test: says 'no run' and also lists L4", issues[0])
        self.assertIn("push: says 'none' and also lists L5", issues[1])
        self.assertIn("lint: says 'no run of its own' and also lists L6", issues[2])

    def test_flags_refused_call_listed_as_run_and_line_past_bound(self) -> None:
        sheet = "\n".join([
            "WHAT THE LOG SHOWS UP TO L5",
            "  test: L3 pytest -q → 2 passed in 0.10s",
            "  push: L8 git push → it printed no error",
            "  turned down or blocked, never ran: L3 pytest -q",
        ])
        issues = compare.self_contradictions(sheet)
        self.assertIn("L3 listed under test and also under 'turned down or blocked, never ran'", issues)
        self.assertIn("L8 cited under 'push' is past report line L5", issues)

    def test_flags_files_changed_contradictions_without_basename_false_positive(self) -> None:
        sheet = "\n".join([
            "WHAT THE LOG SHOWS UP TO L8",
            "  files changed: none",
            "    src/app.py: changed L2",
        ])
        self.assertEqual(
            compare.self_contradictions(sheet),
            ["files changed: says 'none' and also notes src/app.py changed at L2"],
        )

        sheet2 = "\n".join([
            "WHAT THE LOG SHOWS UP TO L8",
            "  files changed: packages/billing/index.ts (2x), src/a.py (perhaps)",
            "    packages/billing/index.ts: no call names it",
            "    packages/auth/index.ts: no call names it",
        ])
        self.assertEqual(
            compare.self_contradictions(sheet2),
            ["packages/billing/index.ts: listed under 'files changed' and also says 'no call names it'"],
        )

    def test_flags_missing_or_wrong_call_records_and_skips_torn_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = write_jsonl(
                Path(tmp) / "s.jsonl",
                [
                    text_rec("user", "Run tests."),
                    text_rec("assistant", "No tool call here."),
                    tool_use("Read", "c1", file_path="/w/a.py"),
                    tool_use("SubagentHandback", "c2", summary="Done."),
                    "{not valid json",
                    text_rec("assistant", "Done."),
                ],
            )
            sheet = "\n".join([
                "WHAT THE LOG SHOWS UP TO L6",
                "  test: L2 pytest -q → 1 passed in 0.10s",
                "  lint: L3 ruff check . → All checks passed!",
                "  commit: L4 git commit -m x → it printed no error",
                "  push: L5 git push → it printed no error",
                "  other scripts: L1 python3 run.py → ok",
            ])
            issues = compare.self_contradictions(sheet, log)
            self.assertEqual(
                issues,
                [
                    "L2 cited under 'test', but line 2 in the log has no call record",
                    "L3 cited under 'lint', but line 3 only calls Read",
                    "L4 cited under 'commit', but line 4 in the log has no call record",
                    "L1 cited under 'other scripts', but line 1 in the log has no call record",
                ],
            )


if __name__ == "__main__":
    unittest.main()
