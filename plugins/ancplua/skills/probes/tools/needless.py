#!/usr/bin/env python3
"""needless.py: which alternative of a regular expression does no test need?

    $ python3 tools/needless.py examples/needless/red.py -- examples/needless/check_red.py
    the tests are green
    red.py:4    NOT NEEDED   AssertionError    tried 4 times, never made a difference
    red.py:5    NOT TRIED    warning           the tests never search with this expression
    red.py:5    NOT TRIED    deprecated        the tests never search with this expression
    3 of 6 alternatives have no test that needs them

Line coverage says 100 %: the line with `a|b|c` ran. It can't say that `c` never mattered. This does, in one run of the tests and not in one
run for each alternative.
    python3 tools/needless.py src/parser.py -- -m unittest discover -s tests

How: while the tests run, the file gets a stand-in for `re`. It answers each search as always, and beside that asks again with one
alternative switched off: `(?!)`, which never matches, is put in front of it, so groups keep their numbers. An alternative is needed as soon as
one answer differs without it.

Misleads: "not needed" means that no test shows the need, not that it can go: write the test, or take it out and know why. The other way
round it is generous: a match at another place counts as a difference, also where the program only asks whether there is one. Only expressions
that stand in the file as one string are looked at, not those put together while it runs (it says how many), nor verbose ones (re.X), and a
text with a `|` that is no expression can stand among NOT TRIED. Two alternatives that cover for each other are both not needed, so take one
out and ask again. The tests have to run in this process: what they start as a command of its own isn't seen.

Seen: with a test for `AssertionError` added that line goes; with red tests it says so and ends with 2, because then the rest means nothing.
On a real program of 7,600 lines it took 2 minutes in place of 9 seconds and named 3,191 of 5,191 as not needed. Ten of them, drawn by lot
and switched off one at a time, left its tests green; all of them switched off together did not.
"""
import ast, importlib.machinery, os, re, runpy, sys, warnings
from pathlib import Path

OPEN = re.compile(r"\((?:\?(?:P<\w+>|<[=!]|[=!:>]|[aiLmsux]*(?:-[imsx]+)?:))?")
KNOWN, TRIED, READY = {}, {}, {}                       # expression: line; (expression, start): how often tried; compiled ones
NEEDED, JOINED = set(), set()                          # (expression, start) that made a difference; expressions that are part of a longer one


def alternatives(p):
    """The start and end of each alternative of each `a|b` in the expression, inner ones too."""
    flags = re.match(r"\(\?[aiLmsux]+\)", p)
    i, found = flags.end() if flags else 0, []
    open_ = [[i]]                                      # for each open group where its alternatives begin
    while i < len(p):
        if p[i] == "\\":
            i += 2
        elif p[i] == "[":
            i += 1 + p.startswith("^", i + 1)
            i += p.startswith("]", i)                  # the first character may be a bracket itself
            while p[i] != "]":
                i += 2 if p[i] == "\\" else 1
            i += 1
        elif p.startswith(("(?#", "(?P=", "(?("), i):
            choice = p.startswith("(?(", i)
            i = p.index(")", i) + 1
            if choice:
                open_.append(None)                     # (?(1)yes|no) is no alternation
        elif p[i] == "(":
            m = OPEN.match(p, i)
            if re.match(r"\(\?[aiLmsu]*x[aiLmsux]*(?:-[imsx]+)?:", m.group(0)):
                return None                            # scoped inline verbose group (?x:...)
            i = m.end()
            open_.append([i])
        else:
            if p[i] == "|" and open_[-1]:
                open_[-1].append(i + 1)
            elif p[i] == ")":
                found.append((open_.pop(), i))
            i += 1
    found.append((open_.pop(), len(p)))
    return [(s, e) for starts, end in found if starts and len(starts) > 1 for s, e in zip(starts, [n - 1 for n in starts[1:]] + [end])]


class Pattern:
    """Stands in for a compiled expression."""

    def __init__(self, p, flags):
        self.real, self.less = re.compile(p, flags), []
        if p in KNOWN and self.real.flags & re.X:
            JOINED.add(p)
        elif p in KNOWN:
            parts = alternatives(p)
            if parts is None:
                JOINED.add(p)
            else:
                self.less = [((p, s), re.compile(p[:s] + "(?!)" + p[s:], flags)) for s, _ in parts]
        else:
            JOINED.update(k for k in KNOWN if k in p)

    def __getattr__(self, name):
        if name in ("real", "less"):                   # asked while a copy is being made
            raise AttributeError(name)
        real = getattr(self.real, name)
        if name not in ("search", "match", "fullmatch", "finditer", "findall", "split", "sub", "subn"):
            return real

        def asked(*args, **more):
            def shape(pattern):
                if name in ("sub", "subn"):            # by its matches, so that a function given to `sub` is called once
                    most = args[2] if len(args) > 2 else more.get("count", 0)
                    return [m.regs for m in pattern.finditer(args[1] if len(args) > 1 else more["string"])][:most or None]
                x = getattr(pattern, name)(*args, **more)
                return x.regs if isinstance(x, re.Match) else [m.regs for m in x] if name == "finditer" else x
            open_ = [(key, less) for key, less in self.less if key not in NEEDED]
            answer = shape(self.real) if open_ else None
            for key, less in open_:
                TRIED[key] = TRIED.get(key, 0) + 1
                if shape(less) != answer:
                    NEEDED.add(key)
            return real(*args, **more)
        return asked


def compiled(p, flags=0):
    if isinstance(p, Pattern) or not isinstance(p, str):
        return p if isinstance(p, Pattern) else re.compile(p, flags)
    if (p, flags) not in READY:
        READY[p, flags] = Pattern(p, flags)
    return READY[p, flags]


class StandIn:
    """Stands in for the module `re`."""

    def __getattr__(self, name):
        if name == "compile":
            return compiled
        if name in ("search", "match", "fullmatch", "finditer", "findall", "split", "sub", "subn"):
            def call(p, *args, flags=0, **more):
                own = {"sub": 3, "subn": 3, "split": 2}.get(name, 1)      # what the method takes; one more is the flags
                args, flags = (args[:own], args[own]) if len(args) > own else (args, flags)
                return getattr(compiled(p, flags), name)(*args, **more)
            return call
        return getattr(re, name)


def main():
    sys.dont_write_bytecode = True
    if "--" not in sys.argv or len(sys.argv) < 4:
        sys.exit(__doc__)
    file, tests = Path(sys.argv[1]).resolve(), sys.argv[3:]
    for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "|" in n.value:
            KNOWN.setdefault(n.value, n.lineno)
    load, stand_in, looked = importlib.machinery.SourceFileLoader.exec_module, StandIn(), []

    def loading(self, module):
        before = sys.modules["re"]                     # what this file imports, before its own `import re`, gets the real one
        ours = Path(getattr(module, "__file__", None) or "?").resolve() == file
        sys.modules["re"] = stand_in if ours else re
        looked.extend([module] * ours)
        try:
            load(self, module)
        finally:
            sys.modules["re"] = before
    importlib.machinery.SourceFileLoader.exec_module = loading
    real = re._compile                                 # another file may hand an expression of this one to its own `re`
    re._compile = lambda p, flags: p if isinstance(p, Pattern) else real(p, flags)
    module, sys.argv = tests[0] == "-m", tests[1:] if tests[0] == "-m" else tests
    sys.path.insert(0, os.getcwd() if module else str(Path(tests[0]).resolve().parent))
    red = ""
    try:
        runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True) if module else runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as end:
        red = end.code and f"the tests ended with {end.code}"
    except Exception as e:
        red = f"the tests ended with {type(e).__name__}: {e}"
    if red or not looked or KNOWN and not TRIED:
        print(red or f"the tests never {'searched with an expression of' if looked else 'loaded'} {file.name} in this process", "so this says nothing about them", sep=", ")
        return 2
    print("the tests are green")
    rows, plain, tried = [], [], {k[0] for k in TRIED}
    for p, line in KNOWN.items():
        if p in JOINED and p not in tried:
            continue
        try:
            parts = alternatives(p)
            if parts is None:
                JOINED.add(p)
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                re.compile(p)
        except (re.error, IndexError, ValueError, AttributeError):
            continue                                   # a string with a `|` that is no expression
        used = p in tried
        looks = used or re.search(r"[\\^$*+?()\[\]]", p)
        rows += [(line, p, s, e, used) for s, e in parts if looks]
        plain += [(line, p)] * (not looks)
    idle = [r for r in rows if (r[1], r[2]) not in NEEDED]
    for line, p, s, e, used in sorted(idle):
        why = f"tried {TRIED[p, s]} times, never made a difference" if used else "the tests never search with this expression"
        print(f"{file.name}:{line}".ljust(12) + ("NOT NEEDED" if used else "NOT TRIED").ljust(13) + p[s:e][:60].ljust(18) + why)
    print(f"{len(idle)} of {len(rows)} alternatives have no test that needs them")
    for line, p in plain:
        print(f"never searched with, and perhaps only a text: {file.name}:{line}  {p[:60]!r}")
    if JOINED - tried:
        print(f"not looked at: {len(JOINED - tried)} strings, verbose or put together to a longer expression while it runs")
    return 1 if idle else 0


if __name__ == "__main__":
    sys.exit(main())
