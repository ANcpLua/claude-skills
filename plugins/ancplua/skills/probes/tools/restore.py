#!/usr/bin/env python3
"""restore.py: a file that an agent wrote is gone and was never committed. Its session log can write it again.

    $ python3 tools/restore.py examples/session.jsonl
    line 7   src/parse.py        whole   1 written, 1 edited
    line 11  src/config.toml     whole   0 written, 1 edited
    $ python3 tools/restore.py examples/session.jsonl src/parse.py out/ --upto 3 && cat out/src/parse.py && rm -r out
    line 3   src/parse.py        whole   1 written, 0 edited
    1 file written below out
    def parse(line):
        return line.split(",")

    grep -l 'src/parse.py' ~/.claude/projects/*/*.jsonl          # which session wrote it

LOG alone lists the files that can be had; with a part of the path and a folder they are written there, never over the real ones. `--upto`
gives them as they were at that line of the log, so a better version from yesterday comes back too.

How: every Write and Edit stands in the log with its text, and beside most results stands what the file held before. Played again in
order, without the calls that failed, they give the file. Logs of Claude Code (Write, Edit, MultiEdit, and what Read showed whole) and of
agy (write_file, edit_file).

Misleads: what changed the file in another way (sed, a script, a formatter, git, another session) isn't played. `later commands name it` counts
the shell commands behind the last change that hold the file's name: look at them. `parts` stands where an edit didn't fit, or the log says
that the file held something else in between.

Seen: in the example the second edit had failed and is left out, and the file that was only ever edited comes back whole. In 258 real logs
(2026-12-24) 18 files could be compared with the disk: 4 were the same, and the other 14 all had such later commands.
"""
import json, sys
from pathlib import Path


class File:
    def __init__(self):
        self.text, self.wrote, self.edited, self.misfit, self.later, self.line = None, 0, 0, 0, 0, 0


def change(f, line, new=None, edits=(), before=None, append=False):
    if isinstance(before, str) and f.text != before:
        f.misfit += f.text is not None
        f.text = before
    if new is not None:
        if append:
            f.misfit += f.text is None
            f.text, f.wrote = (f.text or "") + new, f.wrote + 1
        else:
            f.text, f.wrote = new, f.wrote + 1
    for old, to, every in edits:
        if f.text is None or old not in f.text:
            f.misfit += 1
            continue
        f.text, f.edited = f.text.replace(old, to, -1 if every else 1), f.edited + 1
    f.line, f.later = line, 0


def wanted(call):
    """What a call does to its file: (path, {new, edits}) or None"""
    name, a = call.get("name"), call.get("input") or call.get("args") or {}
    path = a.get("file_path") or a.get("Path")
    if not isinstance(path, str):
        return None
    if name in ("Write", "write_file"):
        return path, {"new": a.get("content", a.get("Content")), "append": bool(a.get("Append"))}
    if name == "Edit":
        return path, {"edits": [(a.get("old_string", ""), a.get("new_string", ""), a.get("replace_all"))]}
    if name == "MultiEdit":
        return path, {"edits": [(e["old_string"], e["new_string"], e.get("replace_all")) for e in a.get("edits", [])]}
    if name == "edit_file":
        edits = a.get("Edits") or ([{"Target": a["Target"], "Replacement": a.get("Replacement", "")}] if "Target" in a else [])
        return path, {"edits": [(e.get("Target", ""), e.get("Replacement", ""), True) for e in edits]}
    return None


def play(log, upto):
    files, open_ = {}, {}
    for n, raw in enumerate(open(log, encoding="utf-8", errors="replace"), 1):
        if n > upto:
            break
        try:
            r = json.loads(raw)
        except ValueError:
            continue
        for call in r.get("tool_calls") or []:                              # agy: the call alone
            if w := wanted(call):
                change(files.setdefault(w[0], File()), n, **w[1])
            else:
                command = str((call.get("args") or {}).get("CommandLine") or "")
                for path, f in files.items():
                    f.later += Path(path).name in command
        parts = (r.get("message") or {}).get("content") if isinstance(r.get("message"), dict) else None
        for part in parts if isinstance(parts, list) else []:
            if part.get("type") == "tool_use" and wanted(part):
                open_[part.get("id")] = wanted(part)
            elif part.get("type") == "tool_use":
                command = str((part.get("input") or {}).get("command") or "")
                for path, f in files.items():
                    f.later += Path(path).name in command
            if part.get("type") != "tool_result" or part.get("is_error"):
                continue
            beside = r.get("toolUseResult") if isinstance(r.get("toolUseResult"), dict) else {}
            if part.get("tool_use_id") in open_:
                path, what = open_.pop(part["tool_use_id"])
                change(files.setdefault(path, File()), n, before=beside.get("originalFile"), **what)
            shown = beside.get("file") if isinstance(beside.get("file"), dict) else {}
            if shown.get("filePath") in files and shown.get("startLine") == 1 and shown.get("numLines") == shown.get("totalLines"):
                f = files[shown["filePath"]]                                 # read whole: this is what it held
                f.later = 0
                f.misfit += f.text is not None and f.text.rstrip("\n") != shown.get("content", "").rstrip("\n")
                f.text = shown.get("content") if f.text is None or f.text.rstrip("\n") != shown.get("content", "").rstrip("\n") else f.text
    return files


def main():
    args = sys.argv[1:]
    upto = 10 ** 12
    if "--upto" in args:
        k = args.index("--upto")
        upto = int(args[k + 1])
        del args[k: k + 2]
    if len(args) not in (1, 3):
        sys.exit(__doc__)
    files = play(args[0], upto)
    some = {p: f for p, f in files.items() if len(args) == 1 or args[1] in p}
    for path, f in some.items():
        state = "whole" if f.text is not None and not f.misfit else "parts" if f.text is not None else "nothing"
        print(f"line {f.line:<4}{path:<20}{state:<8}{f.wrote} written, {f.edited} edited" + f", {f.misfit} did not fit" * bool(f.misfit) + f"; {f.later} later commands name it" * bool(f.later))
    if len(args) == 3:
        out, done = Path(args[2]), 0
        for path, f in some.items():
            to = out / path.lstrip("/")
            if f.text is not None and ".." not in Path(path).parts:
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_text(f.text, encoding="utf-8")
                done += 1
        print(f"{done} file{'s' * (done != 1)} written below {args[2].rstrip('/')}")
    return 0 if some else 1


if __name__ == "__main__":
    sys.exit(main())
