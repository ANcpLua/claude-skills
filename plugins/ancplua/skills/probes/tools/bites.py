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

How: it works in a copy of the whole repository, with your changes that aren't committed and without what git ignores, except `node_modules` and
`.venv`. Another ignored file that the tests need comes along with `--with local.properties`. There the tests have to be green first. Then each bug
goes in on its own, and the tests have to turn red; a run that takes longer than three times the first run plus 30 seconds (or `--timeout`) is
stopped for time. When they stay green, the file is broken altogether: if they don't see even that, they never read
it, or a crash is all they ask for, and the line says NOT READ. At the end the code as it was has to be green again. A run that ends with 75 ("try
again later") is tried again.

Misleads: a red run counts whatever made it red, so read what stands behind the bug: is it the test you meant? A run stopped for time counts as
`noticed`, which holds when the bug hangs or loops, or can come from a slow machine and a tight limit. NO TEST RAN goes by what common
compilers and runners print; another one's error passes for `noticed`. What the tests reach outside the copy (a database, a port, a home folder) is the
real one, and a server that an earlier run left behind answers with the old code. `noticed` says that this bug is seen, and not that no other would
go through.

Seen: with `assert total([60, 40]) == 90` added both bugs are noticed. In three real C# repositories it tried five bugs, and the tests noticed all five
(2026-12-31). NOT READ came from tests that took an installed copy of the package, and from three that only asked for the exit status 1.
"""
import argparse, os, re, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

NONE = re.compile(r"SyntaxError(?!.*(?:JSON|regular expression))|IndentationError|error\[E\d|could not compile|\[build failed\]"
                  r"|:\d+: (?:fatal )?error: |^e: file:|^# Unhandled error between tests|(?i:\b(?:zero|no) tests? (?:ran|found|matched))")
QUOTED = re.compile(r"\berror [A-Za-z]+\d+: ")          # error CS1002: a broken build, or what a red test of an analyzer says it got
NAMES = re.compile(r"(?:FAILED|failed|FAIL:|ERROR:|--- FAIL:|\(fail\)|not ok|\[FAIL\]|[✗✘×●]) \S")      # what runners put before the name of a red test
TELLS = re.compile(r"(?i)assert|error|expected|panic|\bfail")
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}                                    # inside a hook git names its own folder there


def take(file, there):
    """A file or folder into the copy; a folder shares its blocks where the disk can do that (cp -c on a Mac)."""
    there.parent.mkdir(parents=True, exist_ok=True)
    if there.is_symlink():
        there.unlink()
    if not file.is_dir():
        shutil.copy2(file, there)
    elif there.exists() or subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-a", str(file.resolve()), str(there)], stderr=subprocess.DEVNULL).returncode:
        shutil.copytree(file, there, symlinks=True, dirs_exist_ok=True)


def copy(target, top, more):
    """(the folder that was copied, the target's place in it, a function that turns its path in a text into the copy's)"""
    git = lambda *a: subprocess.run(["git", "-C", *map(str, a)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=ENV).stdout.decode("utf-8", "surrogateescape").rstrip("\n")
    way = Path(git(target, "rev-parse", "--show-prefix"))
    source = Path(git(target, "rev-parse", "--show-toplevel") or target).resolve()
    names = [n for n in git(source, "ls-files", "-zco", "--exclude-standard").split("\0") if n]
    if not any(way == Path() or way in Path(n).parents for n in names):
        source, way, names = target.resolve(), Path(), []
    typed = [os.path.normpath(os.path.join(start, target)) for start in (os.getcwd(), os.environ.get("PWD", ""))]
    roots = {str(source), *(t[: -len(str(way)) - 1] if way != Path() else t for t in typed if os.path.isabs(t))}
    roots |= {re.sub(r"([^\w@%+=:,./-])", r"\\\1", r) for r in roots}                                      # as a shell writes a name with a space
    moved = lambda text: re.sub(rf"(?:{'|'.join(map(re.escape, sorted(roots, key=len, reverse=True)))})(?![\w.-])", lambda _: str(top), text)
    if not names:
        take(source, top)
    for file in (source / n for n in names):
        there = top / file.relative_to(source)
        if file.parent.resolve() != file.parent:                                                          # its folder is a link now
            continue
        if file.is_symlink():
            there.parent.mkdir(parents=True, exist_ok=True)
            there.symlink_to(moved(os.readlink(file)))
        elif file.is_file():
            take(file, there)
    if names:
        subprocess.run("git init -q . && git add -A", shell=True, cwd=str(top), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    packages = {source, source / way, *((source / n).parent for n in names if Path(n).name in ("package.json", "pyproject.toml", "requirements.txt"))}
    for file in (*(f / n for f in packages if names for n in ("node_modules", ".venv", "venv") if (f / n).is_dir()), *(source / way / moved(n).replace(str(top), str(source)) for n in more)):
        if source not in file.parents or not file.exists():
            sys.exit(f"--with {file}: that is not in {source}")
        there = top / file.relative_to(source)
        take(file, there)
        for text in (*there.glob("bin/*"), *there.glob("lib/python*/site-packages/*.pth"), *there.glob("lib/python*/site-packages/__editable__*.py")):
            old = text.read_bytes() if text.is_file() and not text.is_symlink() else b""                  # a virtual environment names its folder in there
            if old[:2] == b"#!" or text.suffix in (".pth", ".py"):
                text.chmod(text.stat().st_mode | 0o200)
                text.write_bytes(os.fsencode(moved(os.fsdecode(old))))
    return top / way, moved


def short(text):
    line = " ".join(text.encode("utf-8", "replace").decode().split())
    return line if len(line) <= 40 else line[:37] + "..."


def main():
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], usage="bites.py FOLDER --bug FILE OLD NEW [--bug ...] -- TEST COMMAND")
    p.add_argument("folder")
    p.add_argument("--bug", nargs=3, action="append", required=True, metavar=("FILE", "OLD", "NEW"))
    p.add_argument("--with", dest="more", action="append", default=[], metavar="PATH", help="an ignored file or folder that the tests need")
    p.add_argument("--timeout", type=float, help="seconds for a run with a bug; without it three times the first run and thirty more")
    a, command = p.parse_args(argv[:cut]), argv[cut + 1:]
    if not command:
        p.error("behind -- stands the command that runs the tests")
    if a.timeout is not None and a.timeout <= 0:
        p.error("--timeout must be greater than 0")
    if not Path(a.folder).is_dir():
        p.error(f"{a.folder} is no folder")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    tmp = Path(tempfile.mkdtemp()).resolve()                # resolved: .NET builds a path through a link twice, and all is red
    try:
        return judge(a, command, tmp / "copy")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def judge(a, command, top):
    here, moved = copy(Path(a.folder), top, a.more)
    words = [moved(w) for w in command]
    words = ["bash", "-o", "pipefail", "-c", words[0]] if len(words) == 1 else words
    env = {k: moved(v) if k in ("PATH", "PYTHONPATH", "NODE_PATH", "VIRTUAL_ENV") else v for k, v in ENV.items()}
    env.update(PWD=str(here), PYTHONDONTWRITEBYTECODE="1")
    clock, green, elapsed = time.time(), set(), 0.0

    def write(file, text):
        nonlocal clock
        clock = max(time.time(), clock + 2)                 # what goes by date and size (a build, Python's own cache) has to see every change
        file.write_bytes(text)
        os.utime(file, (clock, clock))

    def run(limit=None):
        """(green, the line that tells most about a red run, whether no test ran, whether stopped for time)"""
        nonlocal elapsed
        for again in range(60):
            with tempfile.TemporaryFile() as said:          # no pipe: what the tests leave running would hold it open
                started = time.monotonic()
                try:
                    r = subprocess.Popen(words, cwd=str(here), stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT, start_new_session=True, env=env)
                except OSError as e:
                    return False, f"{words[0]}: {e.strerror}. A whole line of shell goes into one pair of quotes", True, False
                try:
                    r.wait(limit)
                except BaseException as e:
                    os.killpg(r.pid, signal.SIGKILL)
                    r.wait()
                    if not isinstance(e, subprocess.TimeoutExpired):
                        raise
                    shown = f"{limit:.0f}" if limit >= 1 else f"{limit:g}"
                    return False, f"stopped for time after {shown} s", False, True
                elapsed = time.monotonic() - started
                said.seek(0)
                out = said.read().decode("utf-8", "replace")
            if r.returncode != 75:
                break
            time.sleep(3)
        lines = [x.strip() for x in re.sub(r"\x1b\[[0-9;]*m", "", out).replace(f"{top}/", "").splitlines() if x.strip()]
        if r.returncode == 0:
            green.update(lines)
            return True, "", False, False
        new = [x for x in lines if x not in green] or [f"it ended with {r.returncode} and said nothing"]
        names = [x for x in new if NAMES.match(x)]
        none = [x for x in new if NONE.search(x) or not names and QUOTED.search(x)]
        return False, (none or names or [x for x in new if TELLS.search(x)][-1:] or new[-1:])[0][:140], bool(none), False

    bugs = []
    for name, old, new in a.bug:
        file, before, after = here / moved(name), os.fsencode(old), os.fsencode(new)
        if top not in file.resolve().parents or not file.is_file():
            sys.exit(f"{name} is not in the copy. Is that its way from {a.folder}? What git ignores and what lies in a submodule comes along with --with")
        text = file.read_bytes()
        if text.count(before) != 1 or before == after:
            sys.exit(f"{old!r} for itself is no bug" if before == after else f"{old!r} stands in {name} {text.count(before)} times, and once is needed: take more of the line")
        file.chmod(file.stat().st_mode | 0o200)
        bugs.append((file, text, text.replace(before, after), f"{name}:{text[:text.index(before)].count(10) + 1}  {short(old)}  ->  {short(new)}"))
    fine, says, _, _ = run()
    if not fine:
        print(f"as it is: RED, so nothing is proven. {says}")
        return 2
    print("as it is: green", flush=True)
    limit = a.timeout if a.timeout is not None else elapsed * 3 + 30
    verdicts, read, timed = [], {}, False
    for file, text, broken, what in bugs:
        write(file, broken)
        fine, says, none, stopped = run(limit)
        if stopped:
            timed = True
        if fine and file not in read:
            write(file, b"}{ )( bites.py broke this file ][")
            read[file] = not run(limit)[0]
        write(file, text)
        verdicts.append("NO TEST RAN" if none else "noticed" if not fine else "NOT NOTICED" if read[file] else "NOT READ")
        print(f"{verdicts[-1]:<11}  {what}  {says}".rstrip(), flush=True)
    if "noticed" in verdicts:
        fine, says, _, _ = run()
        print("as it is, once more: " + ("green" if fine else f"RED, so the bugs may not have been the reason. {says}"))
        if not fine:
            return 2
    if timed:
        print("stopped for time: counted as noticed because the run did not finish; either the bug hung or looped, or the limit was too short (raise it with --timeout)")
    if "NO TEST RAN" in verdicts:
        print("NO TEST RAN: that says nothing about the tests. Take a bug that builds")
    if "NOT READ" in verdicts:
        print("NOT READ: with the whole file broken they are green, too. They don't load it, load it from another place such as an installed package, or take the crash for the answer they want")
    if "NOT NOTICED" in verdicts:
        print(f"{verdicts.count('NOT NOTICED')} of {len(bugs)} bugs would go through these tests")
    elif set(verdicts) == {"noticed"}:
        print(f"these tests notice {'the bug' if len(bugs) == 1 else f'all {len(bugs)} bugs'}")
    return 0 if set(verdicts) == {"noticed"} else 1


if __name__ == "__main__":
    sys.exit(main())
