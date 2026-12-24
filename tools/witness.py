#!/usr/bin/env python3
"""witness.py: a check says 0. Can it see anything at all, and in which files?

    $ python3 tools/witness.py examples/site 'API_KEY = "abc"' "grep -rl --include='*.py' API_KEY ."
    without a planted line the check ends with 1 and prints nothing
    BLIND  Makefile              (1 file: Makefile)
    seen   app.py                (2 files: *.py)
    BLIND  deploy/release        (1 file: deploy/ without ending)
    BLIND  deploy/values.yaml    (1 file: deploy/*.yaml)
    3 of 4 kinds of file are not looked at: the 0 says nothing about them

Give the folder (or one file), a line that the check has to find, and the check, a command that runs inside the folder. For a file the line
is planted first, in the middle and last, where it ends without a line break.

How: everything happens in a copy (of a git checkout only what git doesn't ignore). The line goes into one file of each kind (its folder on the first level and its ending), one after the
other, and the check runs again. When it then says something else than before, it has seen the line there.

Misleads: seen means that the check looks into that kind of file and knows this form of the mistake; another form can still pass, so plant a
second one. A check that prints times or random names always seems to see: when two runs without a plant differ, only the exit status counts.

Seen: `grep -r API_KEY .` in the place of the check above sees all four kinds. In a real repository a plain `rg WORD` was blind for `.github/` and
other hidden files, and a review tool's "0 hits" about 1,000 new lines came from one filter on `.py`.
"""
import argparse, collections, shutil, subprocess, sys, tempfile
from pathlib import Path


def plant(file, line, where):
    text = file.read_bytes()
    lines, new = text.splitlines(True), line.encode()
    k = {"first": 0, "in the middle": len(lines) // 2, "last": len(lines)}[where]
    if k and not lines[k - 1].endswith(b"\n"):
        lines[k - 1] += b"\n"
    file.write_bytes(b"".join([*lines[:k], new + b"\n" * (k < len(lines)), *lines[k:]]))
    return text


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("target", help="a folder or one file")
    p.add_argument("line", help="what the check has to find")
    p.add_argument("check", help="a command, run inside a copy of the folder")
    p.add_argument("--most", type=int, default=40, help="that many kinds of file, the commonest first")
    a = p.parse_args()
    target = Path(a.target)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "copy"
        tracked = subprocess.run(["git", "-C", str(target), "ls-files", "-zco", "--exclude-standard"], capture_output=True) if target.is_dir() else None
        if tracked and tracked.returncode == 0 and tracked.stdout:
            for name in filter(None, tracked.stdout.decode().split("\0")):
                if (target / name).is_file():
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(target / name, root / name)
            subprocess.run("git init -q . && git add -A", shell=True, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif target.is_dir():
            shutil.copytree(target, root, symlinks=True)
        else:
            root.mkdir(), shutil.copy(target, root)

        def check():
            r = subprocess.run(["bash", "-c", a.check], cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return r.returncode, r.stdout.decode("utf-8", "replace").strip()
        before, again = check(), check()
        steady = before == again
        says = (before[1].splitlines() or ["nothing"])[-1][:90]
        print(f"without a planted line the check ends with {before[0]} and prints {says}" + "" if steady else "the check prints something else each time, so only its exit status counts")
        places = []
        if target.is_dir():
            kinds = collections.defaultdict(list)
            for f in sorted(root.rglob("*")):
                way = f.relative_to(root)
                if f.is_file() and not f.is_symlink() and ".git" not in way.parts:
                    folder = way.parts[0] + "/" if len(way.parts) > 1 else ""
                    kinds[folder + "*" + f.suffix if f.suffix else folder + "without ending" if folder else way.name].append(f)
            for kind, files in sorted(sorted(kinds.items(), key=lambda k: -len(k[1]))[: a.most], key=lambda k: str(k[1][0])):
                places.append((files[0], "in the middle", str(files[0].relative_to(root)), f"({len(files)} file{'s' * (len(files) > 1)}: {kind.replace('/without', '/ without')})"))
            left = len(kinds) - len(places)
        else:
            places, left = [(root / target.name, where, where, "") for where in ("first", "in the middle", "last")], 0
        blind = 0
        for file, where, name, more in places:
            text = plant(file, a.line, where)
            now = check()
            file.write_bytes(text)
            seen = now != before if steady else now[0] != before[0]
            blind += not seen
            print(f"{'seen ' if seen else 'BLIND'}  {name:<20}  {more}".rstrip())
    what = "kinds of file" if target.is_dir() else "places"
    print(f"{blind} of {len(places)} {what} are not looked at: the 0 says nothing about them" if blind else f"the check sees the line in all {len(places)} {what}: its 0 means something")
    if left:
        print(f"{left} rarer kinds of file not tried, see --most")
    return 1 if blind else 0


if __name__ == "__main__":
    sys.exit(main())
