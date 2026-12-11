"""Unit tests for scripts/eval_sessions.py: moving an eval's Claude Code sessions to the Trash."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import eval_sessions  # noqa: E402

SID = "0b082f23-a971-4cbe-8d3d-fcab88abe15a"


class TrashSessionsTests(unittest.TestCase):
    def test_moves_the_transcripts_folder_and_the_session_folders_only(self) -> None:
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd, \
                mock.patch.dict(os.environ, {"HOME": home}):
            claude = Path(home) / ".claude"
            mine = claude / "projects" / eval_sessions.slug(str(Path(cwd).resolve()))
            other = claude / "projects" / "-Users-someone-RiderProjects-vitals"
            for folder in (mine, other, claude / "file-history" / SID, claude / "session-env" / SID,
                           claude / "file-history" / "11111111-1111-1111-1111-111111111111"):
                folder.mkdir(parents=True)
            eval_sessions.trash_sessions(cwd, [SID, None, "../../etc"], "test")
            self.assertFalse(mine.exists())
            self.assertFalse((claude / "file-history" / SID).exists())
            self.assertFalse((claude / "session-env" / SID).exists())
            self.assertTrue(other.exists(), "another project's transcripts stay")
            self.assertTrue((claude / "file-history" / "11111111-1111-1111-1111-111111111111").exists())
            self.assertEqual(len(list((Path(home) / ".Trash").iterdir())), 3)

    def test_reads_session_ids_from_start_events(self) -> None:
        stream = "\n".join(json.dumps(e) for e in (
            {"type": "system", "subtype": "init", "session_id": SID},
            {"type": "assistant", "message": {"content": []}}, "not json"))
        self.assertEqual(eval_sessions.session_ids(stream + "\n{"), [SID])

    def test_slug_matches_claude_codes_folder_names(self) -> None:
        self.assertEqual(eval_sessions.slug("/private/var/folders/dv/5d_zs/T/ab-eval-cwd-x"),
                         "-private-var-folders-dv-5d-zs-T-ab-eval-cwd-x")


if __name__ == "__main__":
    unittest.main()
