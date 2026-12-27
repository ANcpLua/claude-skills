#!/usr/bin/env python3
"""recheck.py: do the findings of a review still hold in this version, and on which line are they now?

    $ python3 tools/recheck.py examples/recheck/findings.json examples/recheck/v1 examples/recheck/v2
                                    v1                        v2
    empty list crashes              HOLDS    line 4           GONE     line 8
    negative limit is taken         HOLDS    line 8           HOLDS    line 14
    None sorts in front             HOLDS    line 12          UNCLEAR  code gone
      v2 prints: AttributeError: module 'stats' has no attribute 'ordered'

    python3 tools/recheck.py findings.json HEAD~3 origin/main        # commits of the repository you stand in

A finding is data here and not prose that somebody has to read again after each push:
    {"name": "empty list crashes", "file": "stats.py", "anchor": "return sum(xs) / len(xs)",
     "show": "python3 -c 'import stats; print(stats.mean([]))'", "wrong": "ZeroDivisionError", "right": "^0$"}
`anchor` is a piece of its code that stands there once, instead of a line number. `show` is the smallest command that shows it, run in the
folder of the version. `wrong` and `right` are regular expressions for what it prints while the finding holds and once it is mended.

How: VERSION is a folder, or what `git archive` takes: HEAD, a tag, origin/main, HEAD:src. A commit is unpacked into a folder of its own,
so the checkout stays as it is. The exit status is 0 when nothing holds any more and nothing is unclear in the last version, so this waits
for the mend itself and not for a message: until python3 tools/recheck.py findings.json origin/main; do sleep 240; git fetch -q; done

Misleads: put into `wrong` what only this mistake prints: `Error` also fits a module that isn't there any more. And a question gets old.
When the program words its answer differently now, neither expression fits, and that is UNCLEAR and not GONE: read what it prints. `code
gone` with HOLDS means that the code moved or was rewritten and the mistake came along.

Seen: the example has all three answers. Without `right` a finding whose function was renamed would have counted as mended.
"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path


def folder_of(version, box):
    if Path(version).is_dir():
        return Path(version)
    to = Path(tempfile.mkdtemp(dir=box))
    packed = subprocess.run(["git", "archive", "--format=tar", version], stdout=subprocess.PIPE)
    if packed.returncode:
        sys.exit(f"{version} is neither a folder nor something that git can unpack here")
    subprocess.run(["tar", "-x", "-C", str(to)], input=packed.stdout, check=True)
    return to


def ask(finding, folder):
    """(HOLDS, GONE or UNCLEAR, where the code stands, what the command printed last)"""
    try:
        r = subprocess.run(["bash", "-c", finding["show"]], cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        said = r.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        said = "(no end within 120 s)"
    wrong, right = (re.search(finding[k], said, re.M) is not None for k in ("wrong", "right"))
    state = "UNCLEAR" if wrong == right else "HOLDS" if wrong else "GONE"
    file = folder / finding["file"]
    code = file.read_text(encoding="utf-8", errors="replace").splitlines() if file.is_file() else []
    at = [n for n, line in enumerate(code, 1) if finding["anchor"] in line]
    where = f"line {at[0]}" + f", {len(at)} times" * (len(at) > 1) if at else "code gone" if code else "file gone"
    return state, where, (said.splitlines() or ["(nothing)"])[-1][:150]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    findings, versions = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), sys.argv[2:]
    for f in findings:
        lacks = [k for k in ("name", "file", "anchor", "show", "wrong", "right") if not f.get(k)]
        if lacks:
            sys.exit(f"finding {f.get('name', '(without a name)')!r} has no {' and no '.join(lacks)}")
    wide = max(len(f["name"]) for f in findings) + 9
    names = [Path(v).name if Path(v).is_dir() else v for v in versions]
    left = 0
    with tempfile.TemporaryDirectory() as box:
        folders = [folder_of(v, box) for v in versions]
        room = [max(26, len(n) + 2) for n in names]
        print((" " * wide + "".join(f"{n:<{w}}" for n, w in zip(names, room))).rstrip())
        for f in findings:
            answers = [ask(f, folder) for folder in folders]
            print((f"{f['name']:<{wide}}" + "".join(f"{state:<9}{where:<{w - 9}}" for (state, where, _), w in zip(answers, room))).rstrip())
            for name, (state, _, said) in zip(names, answers):
                if state == "UNCLEAR":
                    print(f"  {name} prints: {said}")
            left += answers[-1][0] != "GONE"
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
