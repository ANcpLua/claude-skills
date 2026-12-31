#!/usr/bin/env python3
"""bites.py: the tests are green. Do they notice the bug they are there for?

    $ python3 tools/bites.py examples/bites --bug price.py '>= 100' '> 100' --bug price.py 0.9 0.8 -- python3 check_price.py
    as it is: green
    NOT NOTICED  price.py:4  >= 100  ->  > 100
    noticed      price.py:4  0.9  ->  0.8  AssertionError: 200 should cost 180 and costs 160.0
    as it is, once more: green
    1 of 2 bugs would go through these tests

Nobody orders for exactly 100 there. Give the folder, each bug as `--bug FILE OLD NEW` (OLD stands in the file exactly once), and behind `--` the
command that runs the tests, or only those that the bug is for:
    python3 tools/bites.py . --bug src/Limit.cs '<= max' '< max' -- dotnet test --filter 'FullyQualifiedName~LimitTests'

How: it works in a copy of the whole repository, with your changes that aren't committed and without what git ignores. `node_modules` and `.venv` are
linked, any other ignored file that the tests need comes along with `--with local.properties`. There the tests have to be green first. Then each bug
goes in on its own, and the tests have to turn red. When they stay green, the file is broken altogether: if they don't see even that, they never read
it, and the line says NOT READ. At the end the code as it was has to be green again.

Misleads: a red run counts whatever made it red, so read what stands behind the bug: is it the test you meant? NO BUILD goes by what common compilers
print; another one's error passes for `noticed`, and a test that quotes such an error passes for NO BUILD. What the tests reach outside the copy (a
database, a port, a home folder) is the real one. `noticed` says that this bug is seen, and not that no other would go through.

Seen: with `assert total([60, 40]) == 90` added both bugs are noticed. With the path of the original folder in PYTHONPATH the tests never saw the copy,
and it said NOT READ.
"""
import argparse, os, re, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

BUILD = re.compile(r"SyntaxError|IndentationError|\berror (?:CS|TS|FS|BC)\d|error\[E\d|could not compile|\[build failed\]|:\d+: (?:fatal )?error: |^e: file:")
NAMES = re.compile(r"(?:FAILED|failed|FAIL:|ERROR:|--- FAIL:|\(fail\)|not ok|\[FAIL\]|[✗✘×●]) \S")      # what runners put before the name of a red test
TELLS = re.compile(r"(?i)assert|error|expected|panic|\bfail")
LINKED = ("node_modules", ".venv", "venv")
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}                                    # inside a hook git names its own folder there


def copy(target, top, more):
    """(the folder that was copied, the target's place in the copy)"""
    git = lambda *a: subprocess.run(["git", "-C", *map(str, a)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=ENV).stdout.decode("utf-8", "surrogateescape")
    source = Path(git(target, "rev-parse", "--show-toplevel").rstrip("\n") or target).resolve()
    names = [n for n in git(source, "ls-files", "-zco", "--exclude-standard").split("\0") if n]
    way = target.relative_to(source)
    if not any((source / n).exists() for n in names if way == Path() or way in Path(n).parents):
        shutil.copytree(target, top, symlinks=True)
        return target, top
    for file in (source / n for n in names):
        if file.is_symlink() or file.is_file():
            (top / file.relative_to(source)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, top / file.relative_to(source), follow_symlinks=False)
    subprocess.run("git init -q . && git add -A", shell=True, cwd=str(top), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    for folder in {source, target, *((source / n).parent for n in names if Path(n).name in ("package.json", "pyproject.toml", "requirements.txt"))}:
        for link in (folder / n for n in LINKED):
            if link.is_dir() and not (top / link.relative_to(source)).exists():
                (top / link.relative_to(source)).symlink_to(link)
    for file in ((target / n) for n in more):
        there = top / file.relative_to(source)
        there.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(file, there, symlinks=True) if file.is_dir() else shutil.copy2(file, there)
    return source, top / way


def short(text):
    line = " ".join(text.split())
    return line if len(line) <= 40 else line[:37] + "..."


def main():
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], usage="bites.py FOLDER --bug FILE OLD NEW [--bug ...] -- TEST COMMAND")
    p.add_argument("folder")
    p.add_argument("--bug", nargs=3, action="append", required=True, metavar=("FILE", "OLD", "NEW"))
    p.add_argument("--with", dest="more", action="append", default=[], metavar="PATH", help="an ignored file or folder that the tests need")
    p.add_argument("--timeout", type=float, help="seconds for a run with a bug; without it ten times the first run and ten more")
    a, command = p.parse_args(argv[:cut]), argv[cut + 1:]
    if not command:
        p.error("behind -- stands the command that runs the tests")
    target = Path(a.folder).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp).resolve() / "copy"                  # resolved: .NET builds a path through a link twice, and all is red
        source, here = copy(target, top, a.more)
        words = [w.replace(str(source), str(top)) for w in command]
        words = ["bash", "-o", "pipefail", "-c", words[0]] if len(words) == 1 else words
        clock, green = time.time(), set()

        def write(file, text):
            nonlocal clock
            clock = max(time.time(), clock + 2)             # what goes by date and size (a build, Python's own cache) has to see every change
            file.write_bytes(text)
            os.utime(file, (clock, clock))

        def run(limit=None):
            """(green, what it says about a red run, whether that is a build that failed)"""
            r = subprocess.Popen(words, cwd=str(here), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                                 env={**ENV, "PWD": str(here), "PYTHONDONTWRITEBYTECODE": "1"})
            try:
                out = r.communicate(timeout=limit)[0].decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                os.killpg(r.pid, signal.SIGKILL)
                r.communicate()
                return False, f"no end within {limit:.0f} s", False
            lines = [x.strip() for x in re.sub(r"\x1b\[[0-9;]*m", "", out).replace(f"{top}/", "").splitlines() if x.strip()]
            if r.returncode == 0:
                green.update(lines)
                return True, "", False
            new = [x for x in lines if x not in green] or [f"it ended with {r.returncode} and said nothing"]
            build = [x for x in new if BUILD.search(x)]
            return False, (build or [x for x in new if NAMES.match(x)] or [x for x in new if TELLS.search(x)][-1:] or new[-1:])[0][:140], bool(build)

        bugs = []
        for name, old, new in a.bug:
            file, times = here / name, 0
            if not file.is_file():
                sys.exit(f"{name} is not in the copy. Is that its way from {a.folder}? A file that git ignores comes along with --with")
            text = file.read_bytes()
            times = text.count(old.encode())
            if times != 1 or old == new:
                sys.exit(f"{old!r} stands in {name} {times} times, and once is needed: take more of the line" if times != 1 else f"{old!r} for itself is no bug")
            bugs.append((file, text, text.replace(old.encode(), new.encode()), f"{name}:{text[:text.index(old.encode())].count(10) + 1}  {short(old)}  ->  {short(new)}"))
        began = time.time()
        fine, says, _ = run()
        if not fine:
            print(f"as it is: RED, so nothing is proven. {says}")
            return 2
        print("as it is: green", flush=True)
        limit = a.timeout or (time.time() - began) * 10 + 10
        verdicts, read = [], {}
        for file, text, broken, what in bugs:
            write(file, broken)
            fine, says, build = run(limit)
            if fine and file not in read:
                write(file, b"}{ )( bites.py broke this file ][")
                read[file] = not run(limit)[0]
            write(file, text)
            verdicts.append("NO BUILD" if build else "noticed" if not fine else "NOT NOTICED" if read[file] else "NOT READ")
            print(f"{verdicts[-1]:<11}  {what}  {says}".rstrip(), flush=True)
        if "noticed" in verdicts:
            fine, says, _ = run()
            print("as it is, once more: " + ("green" if fine else f"RED, so the bugs may not have been the reason. {says}"))
            if not fine:
                return 2
        through = verdicts.count("NOT NOTICED")
        if "NO BUILD" in verdicts:
            print("NO BUILD: no test ran, so that says nothing about them. Take a bug that still builds")
        if "NOT READ" in verdicts:
            print("NOT READ: with the whole file broken they are green, too. They don't load it, or load it from another place, such as an installed package")
        if through:
            print(f"{through} of {len(bugs)} bugs would go through these tests")
        elif set(verdicts) == {"noticed"}:
            print(f"these tests notice {'the bug' if len(bugs) == 1 else f'all {len(bugs)} bugs'}")
        return 0 if set(verdicts) == {"noticed"} else 1


if __name__ == "__main__":
    sys.exit(main())
