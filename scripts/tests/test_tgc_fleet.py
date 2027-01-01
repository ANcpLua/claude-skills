"""Focused tests for tgc/fleet.py prepare and finish edge cases."""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("tgc_fleet", ROOT / "plugins/ancplua/skills/tgc/fleet.py")
fleet = importlib.util.module_from_spec(SPEC)
sys.modules["tgc_fleet"] = fleet
SPEC.loader.exec_module(fleet)


class FleetPrepareAndFinishTests(unittest.TestCase):
    def test_prepare_rejects_empty_session_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t1 = root / "1111aaaa.jsonl"
            t1.write_text('{"type":"user","message":{"content":"hi"}}\n')
            s1 = fleet.Session("1111aaaa", "p", str(t1), None, str(root), "2026-01-01", "2026-01-01", 1, 10, "t1", ("hi",), "ok")
            args = argparse.Namespace(run="r1", report_to="@o", session=[""], days=15.0, keep=[])
            with (mock.patch.object(fleet, "STATE", root / "state"),
                  mock.patch.object(fleet, "inventory", return_value=[s1]),
                  mock.patch.object(fleet, "trusted_folders", return_value=[str(root)]),
                  self.assertRaises(SystemExit)):
                fleet.cmd_prepare(args)

    def test_prepare_reports_unmatched_prefix_when_another_matches_multiple(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t1 = root / "1111aaaa.jsonl"
            t2 = root / "1122bbbb.jsonl"
            t1.write_text('{"type":"user","message":{"content":"hi"}}\n')
            t2.write_text('{"type":"user","message":{"content":"yo"}}\n')
            s1 = fleet.Session("1111aaaa", "p", str(t1), None, str(root), "2026-01-01", "2026-01-01", 1, 10, "t1", ("hi",), "ok")
            s2 = fleet.Session("1122bbbb", "p", str(t2), None, str(root), "2026-01-01", "2026-01-01", 1, 10, "t2", ("yo",), "ok")
            args = argparse.Namespace(run="r1", report_to="@o", session=["11", "missing"], days=15.0, keep=[])
            out = io.StringIO()
            with (mock.patch.object(fleet, "STATE", root / "state"),
                  mock.patch.object(fleet, "inventory", return_value=[s1, s2]),
                  mock.patch.object(fleet, "trusted_folders", return_value=[str(root)]),
                  contextlib.redirect_stdout(out)):
                fleet.cmd_prepare(args)
            self.assertIn("left out", out.getvalue())
            self.assertIn("missing", out.getvalue())

    def test_finish_keeps_run_folder_and_exits_nonzero_when_agy_clean_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_folder = root / "state" / "r1"
            chat_dir = run_folder / "alpha-11111111"
            chat_dir.mkdir(parents=True)
            (chat_dir / "meta.json").write_text(json.dumps({"name": "alpha-11111111", "id": "11111111-aaaa"}))
            fake_server = mock.MagicMock()
            fake_server.start = "__start__"
            fake_server.windows.return_value = {}
            fake_server.tmux.return_value = subprocess.CompletedProcess([], 0, stdout="", stderr="")
            fake_server.remove_dead_socket.return_value = False
            failed_clean = subprocess.CompletedProcess([], 1, stdout="", stderr="db locked")
            args = argparse.Namespace(run="r1", yes=True)
            with (mock.patch.object(fleet, "STATE", root / "state"),
                  mock.patch.object(fleet, "TRASH", root / "trash"),
                  mock.patch.object(fleet, "SERVER", fake_server),
                  mock.patch.object(fleet, "session_exists", return_value=False),
                  mock.patch.object(fleet, "fleet_conversations", return_value=["conv-1"]),
                  mock.patch.object(fleet.subprocess, "run", return_value=failed_clean),
                  self.assertRaisesRegex(SystemExit, "conv-1")):
                fleet.cmd_finish(args)
            self.assertTrue(run_folder.exists())


if __name__ == "__main__":
    unittest.main()
