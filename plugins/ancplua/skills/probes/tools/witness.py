#!/usr/bin/env python3
"""witness.py: a check says 0. Can it see anything at all, and in which files?

    $ python3 tools/witness.py examples/site 'API_KEY = "abc"' "grep -rl --include='*.py' API_KEY ."
    without a planted line the check ends with 1 and prints nothing
    BLIND  Makefile              (1 file: Makefile)
    seen   app.py                (2 files: *.py)
    BLIND  deploy/release        (1 file: deploy/ without ending)
    BLIND  deploy/values.yaml    (1 file: deploy/*.yaml)
    in 3 of 4 kinds of file the check doesn't see the line: its 0 says nothing about them

Give the folder (or one file), a line that the check has to find, and the check: a command that runs inside a copy, so the folder is `.`
there, and a script of yours needs its whole path: '/where/it/is/scan.sh .'. For a file the line is planted first, in the middle and last,
where it ends without a line break.

How: the copy holds all files, of a git checkout only what git doesn't ignore. The line goes to the end of one file of each kind (its folder on
the first level and its ending), one after the other, and the check runs again. When it then says something else than before, it saw the line.

A check that answers to anything new, such as a count of lines, would seem to see. So where it saw the line it also gets an empty one in the same
place, and when that makes a difference too, the kind is marked ANY.

Misleads: BLIND has two reasons, a file that is not looked at and a line in a form that the check doesn't know; so plant one that it finds
somewhere, and then a second form. A linter that only chokes on the line seems to see it as well: plant one that is valid there, or give a
harmless twin of it with --control 'NAME = "abc"', which it must not mind. Lines that differ between two runs without a plant (times, random
names) are left out of the comparison; when nothing else changes either, it says UNSURE.

Seen: `grep -r API_KEY .` in the place of the check above sees all four kinds. In a real repository a plain `rg WORD` was blind for `.github/` and
other hidden files, and a review tool's "0 hits" about 1,000 new lines came from one filter on `.py`.
"""
import argparse, collections, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path


def plant(file, line, where):
    text = file.read_bytes()
    lines, new = text.splitlines(True), line.encode()
    k = {"first": 0, "in the middle": len(lines) // 2}.get(where, len(lines))
    if k and not lines[k - 1].endswith(b"\n"):
        lines[k - 1] += b"\n"
    file.write_bytes(b"".join([*lines[:k], new + b"\n" * (where != "last"), *lines[k:]]))
    return text


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("target", help="a folder or one file")
    p.add_argument("line", help="what the check has to find")
    p.add_argument("check", help="a command, run inside a copy of the folder")
    p.add_argument("--control", default="", help="a harmless line that the check must not mind")
    p.add_argument("--most", type=int, default=40, help="that many kinds of file, the commonest first")
    a = p.parse_args()
    for name in [n for n in os.environ if n.startswith("GIT_")]:       # inside a hook git names its own folder there, and `git add` would go into it
        del os.environ[name]
    target = Path(a.target)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "copy"
        tracked = subprocess.run(["git", "-C", str(target), "ls-files", "-zco", "--exclude-standard"], capture_output=True) if target.is_dir() else None
        if tracked and tracked.returncode == 0 and tracked.stdout:
            for name in filter(None, tracked.stdout.decode().split("\0")):
                if (target / name).is_file():
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    file = target / name           # a link stays one only where it leads to something that is in the copy as well
                    stays = file.is_symlink() and not os.path.isabs(os.readlink(file)) and target.resolve() in file.resolve().parents
                    shutil.copy(file, root / name, follow_symlinks=not stays)
            subprocess.run("git init -q . && git add -A", shell=True, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif target.is_dir():
            shutil.copytree(target, root, symlinks=True)
        else:
            root.mkdir(), shutil.copy(target, root)

        def check():
            r = subprocess.run(["bash", "-c", a.check.replace(str(target.resolve()), str(root))], cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return r.returncode, r.stdout.decode("utf-8", "replace").strip()
        places = []
        if target.is_dir():
            kinds = collections.defaultdict(list)
            for f in sorted(root.rglob("*")):
                way = f.relative_to(root)
                if f.is_file() and not f.is_symlink() and ".git" not in way.parts:
                    folder = way.parts[0] + "/" if len(way.parts) > 1 else ""
                    kinds[folder + "*" + f.suffix if f.suffix else folder + "without ending" if folder else way.name].append(f)
            for kind, files in sorted(sorted(kinds.items(), key=lambda k: -len(k[1]))[: a.most], key=lambda k: str(k[1][0])):
                places.append((files[0], "as a new last line", str(files[0].relative_to(root)), f"({len(files)} file{'s' * (len(files) > 1)}: {kind.replace('/without', '/ without')})"))
            left = len(kinds) - len(places)
        else:
            places, left = [(root / target.name, where, where, "") for where in ("first", "in the middle", "last")], 0
        if not places:
            sys.exit("there is no file in the folder to plant the line in, so nothing is proven about the check")
        before, again = check(), check()
        if before[0] in (126, 127):
            sys.exit(f"the check itself doesn't run inside the copy (it ended with {before[0]}): {before[1][-300:]}\nThe folder is `.` there, and a script needs its whole path.")
        # A UUID as a whole first: in 45 of 1,000 one of its groups has no digit and would pass for a word.
        shape = lambda x: re.sub(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b|[0-9a-fA-F]*\d[0-9a-fA-F]*", "#", x)
        moving = {shape(x) for x in set(before[1].splitlines()) ^ set(again[1].splitlines())}
        says = lambda r: (r[0], [x for x in r[1].splitlines() if shape(x) not in moving])
        print(f"without a planted line the check ends with {before[0]} and prints {(before[1].splitlines() or ['nothing'])[-1][:90]}")
        blind = anything = 0
        for file, where, name, more in places:
            text, minds = plant(file, a.line, where), False
            seen = says(check()) != says(before)
            file.write_bytes(text)
            if seen:
                plant(file, a.control, where)
                minds = says(check()) != says(before)
                file.write_bytes(text)
            blind, anything = blind + (not seen), anything + minds
            print(f"{'ANY   ' if minds else 'seen  ' if seen else 'UNSURE' if moving else 'BLIND '} {name:<20}  {more}".rstrip())
    what = f"of {len(places)} {'kinds of file' if target.is_dir() else 'places'}"
    if blind:
        print(f"in {blind} {what} the check doesn't see the line: its 0 says nothing about them")
    if anything:
        print(f"in {anything} {what} it answers to {'the harmless line' if a.control else 'an empty line'} too (ANY): that it saw this one isn't proven")
    if not blind and not anything:
        print(f"in {len(places)} {what} the check sees the line: its 0 means something")
    if blind == len(places):
        print("it sees it nowhere: does it look at the copy (the folder is `.`), and does it know a line of this form?")
    if blind and moving:
        print("UNSURE: some of its output is new in every run; take that out of the check, for example with `| grep -v`")
    if left:
        print(f"{left} rarer kinds of file not tried, see --most")
    return 1 if blind or anything else 0


if __name__ == "__main__":
    sys.exit(main())
