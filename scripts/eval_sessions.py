"""Clean up after headless Claude Code runs of the repository's evals.

Every `claude -p` run writes its transcript under ~/.claude/projects/<working folder, slugged>/ and keeps per-session
folders in ~/.claude/file-history and ~/.claude/session-env. For an eval those are by-products: on 2026-12-11,
~/.claude/projects held 29 folders from trigger_test.py and more from ab_eval.py, and tgc, which mines old
transcripts before they expire, would list them as sessions worth reading. The scripts move them to the Trash
after each run; nothing is deleted outright.
"""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Iterable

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
