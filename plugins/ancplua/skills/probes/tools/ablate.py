#!/usr/bin/env python3
"""ablate.py: which rule causes the wrong answer? Each suspect is switched off, alone and together with the others.

    $ python3 tools/ablate.py examples/ablate/plan.py
    1  python3 verdict.py 'lint ok' piped             should be: not visible
    2  python3 verdict.py '5 passed, ok' alone        should be: passed
                                    1            2
    as it is                        passed <<    passed
    without loose word              passed <<    not visible <<
    without quiet pipe              passed <<    passed
    without loose word, quiet pipe  not visible  not visible <<

Two rules, and each is enough alone to give the wrong answer. Whoever switches off one sees no change and acquits it. And case 2, which was
right, shows what a removal would break. The same table compares mends, or gives one variant a print that says what it sees.

PLAN.py sets FILE, SWAPS and CASES, see examples/ablate/plan.py:
    FILE = "verdict.py"                                   beside the plan, any language
    SWAPS = {"without the cache": ("if key in cache", "if False")}    old text, which has to stand there exactly once, and new text
    CASES = [("python3 verdict.py x", "what it should print last")]

How: the folder of FILE is copied once; every variant is written into the copy, and every case runs there as a command. Your files stay as
they are. Up to four swaps are tried in all combinations, more of them one by one and in pairs. A case that doesn't end is stopped after 300
seconds (or as many as the variable ABLATE_SECONDS says) and its place in the table says so.

Misleads: a case that no variant changes may not reach the rules at all, so put one in that has to change (here case 2). A swap that hits
nothing or two places stops the tool, because a variant that is no variant looks like an acquittal.

Seen: both of that in the example; with the first rule's text misspelled it stops with `stands there 0 times`.
"""
import itertools, os, runpy, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

MOST = float(os.environ.get("ABLATE_SECONDS", 300))    # for one case


def last_line(command, folder):
    # Python takes a stale .pyc for the file when a variant has the same length and is written in the same second
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.Popen(["bash", "-c", command], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        said = p.communicate(timeout=MOST)[0].decode("utf-8", "replace").strip().splitlines()
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return f"(no end in {MOST:g} s)"
    return (said or [f"(nothing, ended with {p.returncode})"])[-1]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    plan = runpy.run_path(sys.argv[1])
    source = (Path(sys.argv[1]).parent / plan["FILE"]).resolve()
    text, swaps, cases = source.read_text(encoding="utf-8"), plan["SWAPS"], plan["CASES"]
    for name, (old, _) in swaps.items():
        if text.count(old) != 1:
            sys.exit(f"{name}: the old text stands there {text.count(old)} times and not once: {old[:80]!r}")
    sizes = range(len(swaps) + 1) if len(swaps) <= 4 else range(3)
    variants = [some for n in sizes for some in itertools.combinations(swaps, n)]
    label = lambda some: "without " + ", ".join(x[8:] if x.startswith("without ") else x for x in some) if some and all(x.startswith("without ") for x in some) else " + ".join(some) or "as it is"
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy"
        shutil.copytree(source.parent, copy, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        for some in variants:
            new, clash = text, ""
            for name in some:
                old, to = swaps[name]
                clash = clash or ("(they overlap)" if new.count(old) != 1 else "")
                new = new.replace(old, to)
            time.sleep(1.01 - time.time() % 1)         # the make of a Mac counts whole seconds and takes what it built in this one for fresh
            (copy / source.name).write_text(new, encoding="utf-8")
            row = []
            for command, should in cases:
                if clash:
                    row.append(clash)
                    continue
                last = last_line(command, copy)
                row.append(last[:40] + " <<" * (last != should))
            rows.append((label(some), row))
    for n, (command, should) in enumerate(cases, 1):
        print(f"{n}  {command:<45}  should be: {should}")
    first = max(len(name) for name, _ in rows) + 2
    wide = [max([len(row[k]) for _, row in rows] + [2]) + 2 for k in range(len(cases))]
    print((" " * first + "".join(f"{n:<{w}}" for n, w in enumerate(wide, 1))).rstrip())
    for name, row in rows:
        print((f"{name:<{first}}" + "".join(f"{x:<{w}}" for x, w in zip(row, wide))).rstrip())
    if all(row == rows[0][1] for _, row in rows):
        print("no swap changes any case, so nothing is proven: do the cases reach these lines at all?")


if __name__ == "__main__":
    main()
