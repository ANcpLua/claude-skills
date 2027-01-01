#!/usr/bin/env python3
"""whodecided.py: which return statement gave this answer, what did the function know then, and who asked?

    $ python3 tools/whodecided.py sign,could_fail --show lines examples/judge.py 'make -j2 2>&1 | tail -3' 'line 3 of b'
    could_fail -> False       judge.py:12  return False        asked by sign, line 20
        lines = ['line 3 of b']
    sign -> 'passed'          judge.py:21  return "passed"     asked by judge, line 24
    passed

A failed `make` is called passed, and the answer comes from line 12, a rule about the last line, and not from the place that prints it. Name
the functions, nested ones and methods too (`sign`, without the class), or FILE.py:NAME when several files have one. Then the script with
its arguments, or -m MODULE. In .NET the command `ref` answers such questions.

How: Python tells a profile function about every return, with the frame that is about to go; its line, its locals and its caller are all
there. Leaving a `with` or a `finally`, it stands on another line than its `return`, so the lines with a `return` are followed too. Nothing in the
program is changed, so nothing has to be taken out again. Who gets the right answer and does nothing with it is seen the same way: the
answer is handed over, and `asked by` names the place behind which it is lost.

Misleads: a function that ends with an exception shows as -> None on a line without a return. What runs in another process isn't seen. A
generator tells every yield. The same line with the same answer is printed once and counted at the end.

Seen: on the example it names line 12; with an output that ends in `make: *** [a] Error 1` line 19 decides, and the answer is right.
"""
import argparse, collections, io, linecache, os, runpy, sys, threading, tokenize


def has_return(line, stmt_only=False):
    prev = None
    try:
        for tok in tokenize.generate_tokens(io.StringIO(line).readline):
            if tok.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE, tokenize.NL, tokenize.COMMENT, tokenize.ENDMARKER):
                continue
            if tok.type == tokenize.NAME and tok.string == "return" and (not stmt_only or prev in (None, ":", ";")):
                return True
            prev = tok.string
    except (tokenize.TokenError, IndentationError):
        return False
    return False


def main():
    sys.dont_write_bytecode = True
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("functions", help="names with commas between them")
    p.add_argument("--show", default="", help="locals to print, with commas")
    p.add_argument("-m", dest="module", action="store_true", help="what follows is a module and not a file")
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args()
    wanted, show, seen = a.functions.split(","), [x for x in a.show.split(",") if x], collections.Counter()
    wanted = [w.rsplit(".", 1)[-1] if ":" not in w else w for w in wanted]
    names = {w.rsplit(":", 1)[-1] for w in wanted}

    def shown(x, most):
        try:
            return repr(x)[:most]
        except Exception as e:                         # an object that can't be printed must not stop the program
            return f"<{type(x).__name__}, its repr fails with {type(e).__name__}>"

    returns = {}                                       # frame: the last line with a `return` that it came to, and whether it is only that

    def steps(frame, event, _):
        text = linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip()
        if event == "exception":
            returns.pop(frame, None)                   # that return never came to its end
        elif event == "line" and has_return(text, stmt_only=True):
            returns[frame] = frame.f_lineno, text.startswith("return")
        return steps

    def enter(frame, event, _):
        return steps if frame.f_code.co_name in names else None

    def decided(frame, answer):
        """Leaving a `with` or a `finally`, Python stands on another line than the return that it carries out."""
        number, only = returns.pop(frame, (frame.f_lineno, True))
        here = linecache.getline(frame.f_code.co_filename, frame.f_lineno)
        return frame.f_lineno if has_return(here) or not only and answer is None else number

    def spy(frame, event, answer):
        code = frame.f_code
        if event != "return" or code.co_name not in names:
            return
        file = os.path.basename(code.co_filename)
        if code.co_name not in wanted and f"{file}:{code.co_name}" not in wanted:
            return
        sys.setprofile(None), sys.settrace(None)
        asked, number = frame.f_back, decided(frame, answer)
        line = linecache.getline(code.co_filename, number).strip()
        text = f"{code.co_name} -> {shown(answer, 60)}".ljust(25) + f" {file}:{number}  {line[:90]}".ljust(33) + (f" asked by {asked.f_code.co_name}, line {asked.f_lineno}" if asked else "")
        for name in show:
            if name in frame.f_locals:
                text += f"\n    {name} = {shown(frame.f_locals[name], 300)}"
        seen[text] += 1
        if seen[text] == 1:
            print(text, file=sys.stderr, flush=True)
        sys.settrace(enter), sys.setprofile(spy)

    sys.argv = [a.script, *a.args]
    sys.path.insert(0, os.getcwd() if a.module else os.path.dirname(os.path.abspath(a.script)))
    threading.settrace(enter), threading.setprofile(spy)
    sys.settrace(enter), sys.setprofile(spy)
    try:
        runpy.run_module(a.script, run_name="__main__", alter_sys=True) if a.module else runpy.run_path(a.script, run_name="__main__")
    finally:
        sys.settrace(None), sys.setprofile(None)
        for t in threading.enumerate():                # Python waits for these at its end, and their answers count too
            if t is not threading.current_thread() and not t.daemon:
                t.join()
        for text, n in seen.items():
            if n > 1:
                print(f"{n} times: {text.splitlines()[0]}", file=sys.stderr)
        if not seen:
            print(f"none of {a.functions} returned: a wrong name, another process, or the program never came there", file=sys.stderr)


if __name__ == "__main__":
    main()
