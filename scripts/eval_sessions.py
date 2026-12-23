"""Clean up after headless Claude Code runs of the repository's evals.

Every `claude -p` run writes its transcript under ~/.claude/projects/<working folder, slugged>/ and keeps per-session
folders in ~/.claude/file-history and ~/.claude/session-env. For an eval those are by-products: on 2026-12-11,
~/.claude/projects held 29 folders from trigger_test.py and more from ab_eval.py, and tgc, which mines old
transcripts before they expire, would list them as sessions worth reading. The scripts move them to the Trash
after each run; nothing is deleted outright.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Iterable

# The effort of every agent an eval tries ("Trying a change" in the editing-instructions skill); EVAL_EFFORT=xhigh overrides it.
# The blind judge of tgc_eval.py is no such agent and keeps its model's own effort.
EFFORT = os.environ.get("EVAL_EFFORT", "medium")

SESSION = re.compile(r"[0-9a-f-]{36}")


def slug(path: str) -> str:
    """The folder name Claude Code gives a working folder under ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9-]", "-", path)


def session_ids(stream: str) -> list[str]:
    """The session ids in a stream-json output (one per start event)."""
    found = []
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "system" and event.get("subtype") == "init" \
                and event.get("session_id"):
            found.append(event["session_id"])
    return found


def run_error(stream: str) -> str:
    """Why a `claude -p` run in stream-json did no work, or empty text when it ended with its answer.

    A run that hits a usage limit at once exits 0 and ends with a result event whose is_error is true while its
    subtype stays "success": the API error is its whole answer (the LaunchAgent run of 2026-12-10 logged "exited
    with 0"). A run that dies early leaves no result event. --max-turns ends a run with subtype error_max_turns
    after it worked, so that ending is no error here."""
    result = None
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            result = event
    if result is None:
        return "the run ended with no result event"
    if result.get("is_error") and result.get("subtype") != "error_max_turns":
        return f"the run ended with an error: {str(result.get('result') or result.get('subtype'))[:200]}"
    return ""


def trash_sessions(cwd: str | Path, sessions: Iterable[str | None], label: str) -> None:
    """Move the transcripts folder of `cwd` and each session's file-history and session-env to the Trash."""
    claude, trash = Path.home() / ".claude", Path.home() / ".Trash"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folders = [claude / "projects" / slug(str(Path(cwd).resolve()))]
    folders += [claude / kind / sid for sid in sessions if sid and SESSION.fullmatch(sid)
                for kind in ("file-history", "session-env")]
    for folder in folders:
        if folder.exists():
            trash.mkdir(exist_ok=True)
            shutil.move(str(folder), str(trash / f"{label}-{folder.parent.name}-{folder.name}-{stamp}-{uuid.uuid4().hex[:6]}"))
