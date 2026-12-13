"""Unit tests for scripts/trigger_test.py: what a run that did no work reports, without a model."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import trigger_test  # noqa: E402

INIT = {"type": "system", "subtype": "init", "session_id": None, "skills": []}
LIMIT = {"type": "result", "subtype": "success", "is_error": True,
         "result": "API Error: 400 You have reached your specified API usage limits."}


def stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events)


class NoWorkRunTests(unittest.TestCase):
    def main_with(self, cases: list, *events: dict) -> tuple[int, str]:
        done = subprocess.CompletedProcess(["claude"], 0, stdout=stream(*events), stderr="")
        out = io.StringIO()
        with mock.patch.object(trigger_test, "CASES", cases), \
                mock.patch.object(trigger_test.subprocess, "run", return_value=done), \
                mock.patch.object(trigger_test, "trash_sessions"), contextlib.redirect_stdout(out):
            code = trigger_test.main()
        return code, out.getvalue()

    def test_a_usage_limit_is_no_pass_for_a_request_that_should_load_nothing(self) -> None:
        code, out = self.main_with([(None, "Add an OTLP exporter.")], INIT, LIMIT)
        self.assertNotEqual(code, 0)
        self.assertNotIn("PASS", out)
        self.assertIn("ERROR", out)

    def test_a_usage_limit_is_no_missed_trigger(self) -> None:
        code, out = self.main_with([("tgc", "Clear my caches.")], INIT, LIMIT)
        self.assertNotEqual(code, 0)
        self.assertNotIn("FAIL", out)
        self.assertIn("usage limits", out)

    def test_a_run_without_a_result_is_an_error(self) -> None:
        code, out = self.main_with([(None, "Add an OTLP exporter.")], INIT)
        self.assertNotEqual(code, 0)
        self.assertIn("ERROR", out)

    def test_the_skill_call_stopped_by_max_turns_counts(self) -> None:
        call = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "ancplua:tgc"}}]}}
        code, out = self.main_with([("tgc", "Clear my caches.")], INIT, call,
                                   {"type": "result", "subtype": "error_max_turns", "is_error": True})
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)


if __name__ == "__main__":
    unittest.main()
