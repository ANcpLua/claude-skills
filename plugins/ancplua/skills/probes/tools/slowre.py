#!/usr/bin/env python3
r"""slowre.py: which regular expression that a program builds can be made to hang, and by what kind of line?

    $ python3 tools/slowre.py examples/echo_lines.py
    2 expressions built outside the standard library
    HANGS   more than 1 s for 1,000 characters of a dict on one line
            echo_lines.py:9   .*:\s+.*\s+.*\s+done\s*
    1 of 2 stay fast up to 9,000 characters

    python3 tools/slowre.py -m unittest discover -s tests

Some expressions stand in no source file: they are put together from a config, a template or user input while the program runs, and a scan of
the code can't see them. So the program runs once, every expression that it compiles is caught, and each is timed on lines made to hurt.

How: the lines are plain words, one long token, a dict printed on one line, and the text that the expression itself describes, over and over
and without its end: `.*: .*, .*` is slowest on `a: a, a: a, `, and no list of nasty strings holds that for every expression. They grow from
30 to 9,000 characters until one takes more than a second (HANGS, exit status 1); SLOW needs more than 0.1 s for the longest.
When the program itself fails, the first line says so and the exit status without a HANGS is 2: it may not have built everything.

Misleads: "stays fast" is said about these four kinds of line and no other. An expression that hangs only matters where such a line can come
from: look at who feeds it. A compiled one is tried with `search`, which can be slow where the program's own `match` is not. A `bytes`
expression isn't tried, and what another process compiles isn't seen.

Seen: the hanging one in the example takes 0.04 s for 9,000 characters of prose; `(a+)+$` hangs at 30 characters.
"""
import json, os, re, runpy, signal, sys, sysconfig, time

try:
    from re import _parser as parser
except ImportError:                                    # Python 3.10 and older
    import sre_parse as parser

SIZES, LIMIT = (30, 300, 1000, 3000, 9000), 1.0


class Late(Exception):
    pass


def negated(items):
    for ch in "0a !-~":
        ok = True
        for kind, val in items:
            k = str(kind)
            if k == "LITERAL" and ord(ch) == val:
                ok = False
            elif k == "RANGE" and val[0] <= ord(ch) <= val[1]:
                ok = False
            elif k == "CATEGORY":
                c = str(val)
                if ((c == "CATEGORY_DIGIT" and ch.isdigit()) or (c == "CATEGORY_SPACE" and ch.isspace())
                        or (c == "CATEGORY_WORD" and (ch.isalnum() or ch == "_"))
                        or (c == "CATEGORY_NOT_WORD" and not (ch.isalnum() or ch == "_"))
                        or (c == "CATEGORY_NOT_SPACE" and not ch.isspace())
                        or (c == "CATEGORY_NOT_DIGIT" and not ch.isdigit())):
                    ok = False
        if ok:
            return ch
    return "a"


def described(tree):
    """A short text that the expression would match, roughly."""
    out = ""
    for op, what in tree:
        op = str(op)
        if op == "LITERAL":
            out += chr(what)
        elif op == "IN":
            if str(what[0][0]) == "NEGATE":
                out += negated(what[1:])
            else:
                first = what[0]
                cats = {"CATEGORY_SPACE": " ", "CATEGORY_DIGIT": "1", "CATEGORY_NOT_WORD": " ", "CATEGORY_NOT_SPACE": "a", "CATEGORY_NOT_DIGIT": "a"}
                out += cats.get(str(first[1]), "a") if str(first[0]) == "CATEGORY" else described([first]) or "a"
        elif op == "RANGE":
            out += chr(what[0])
        elif op in ("ANY", "NOT_LITERAL"):
            out += "a"
        elif op in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            out += described(what[2]) * max(1, min(what[0], 3))
        elif op == "SUBPATTERN":
            out += described(what[3])
        elif op == "ATOMIC_GROUP":
            out += described(what)
        elif op == "BRANCH":
            out += described(what[1][0])
    return out


def seconds(ask, line):
    signal.setitimer(signal.ITIMER_REAL, LIMIT)
    start = time.perf_counter()
    try:
        ask(line)
        return time.perf_counter() - start
    except Late:
        return LIMIT
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def worst(pattern, way):
    """(seconds, length, kind of line) of the line that hurts most"""
    own = described(parser.parse(pattern.pattern, pattern.flags & ~re.DEBUG))
    own_body = own[:-1] or own or "a"
    kinds = [("plain words", "word ", "\0"), ("one long token", "Ab09+/", "\0"), ("its own text, over and over", own_body, "\0")]
    for end_ch in ("a", "0"):
        if end_ch not in own_body:
            kinds.append(("its own text, over and over", own_body, end_ch))
    found = (0.0, 0, "")
    for n in SIZES:
        lines = [(name, (text * (n // len(text) + 1))[:n] + end_ch) for name, text, end_ch in kinds]
        lines.append(("a dict on one line", json.dumps({f"k{k}": {"name": "a b", "n": k} for k in range(n // 24)})[:n]))
        for name, line in lines:
            took = seconds(getattr(pattern, way), line)
            if took >= LIMIT:
                return took, n, name
            found = max(found, (took, n, name))
    return found


def main():
    sys.dont_write_bytecode = True
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    library, real, built = os.path.realpath(sysconfig.get_paths()["stdlib"]), re._compile, {}

    def caught(pattern, flags):
        p, f = real(pattern, flags), sys._getframe(1)
        way = f.f_code.co_name if f.f_code.co_name in ("match", "fullmatch") else "search"
        while f and (f.f_code.co_filename.startswith("<") or os.path.basename(os.path.dirname(f.f_code.co_filename)) == "re" or os.path.basename(f.f_code.co_filename) == "re.py"):
            f = f.f_back
        file = os.path.realpath(f.f_code.co_filename) if f else ""
        if isinstance(p.pattern, str) and file and (not file.startswith(library) or "site-packages" in file):
            rank = {"fullmatch": 0, "match": 1, "search": 2}
            key = (p.pattern, p.flags)
            old = built.get(key)
            if old is None or rank[way] > rank[old[1]]:
                built[key] = (p, way, f"{os.path.basename(file)}:{f.f_lineno}")
        return p
    re._compile = caught
    module = args[0] == "-m"
    sys.argv = args[1:] if module else args
    sys.path.insert(0, os.getcwd() if module else os.path.dirname(os.path.abspath(args[0])))
    failed = ""
    try:
        runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True) if module else runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as e:
        failed = f"{e.code!r}" if e.code else ""       # such as a message about its arguments, before anything was built
    except Exception as e:
        failed = f"{type(e).__name__}: {e}"
    if failed:
        print(f"the program ended with {failed}; what it had built until then:")
    re._compile = real

    def late(*_):
        raise Late
    signal.signal(signal.SIGALRM, late)
    print(f"{len(built)} expressions built outside the standard library")
    slow = hangs = 0
    for took, n, kind, where, text in sorted(((*worst(p, way), where, p.pattern) for p, way, where in built.values()), key=lambda x: (-x[0], x[1])):
        if took > .1:
            slow, hangs = slow + 1, hangs + (took >= LIMIT)
            print((f"HANGS   more than {LIMIT:g} s" if took >= LIMIT else f"SLOW    {took:.1f} s") + f" for {n:,} characters of {kind}\n        {where}   {text[:150]}")
    print(f"{len(built) - slow} of {len(built)} stay fast up to {SIZES[-1]:,} characters")
    return 1 if hangs else 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
