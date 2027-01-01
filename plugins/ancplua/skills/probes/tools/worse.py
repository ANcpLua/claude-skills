#!/usr/bin/env python3
"""worse.py: two versions print something else in hundreds of lines; which of them got worse?

    $ python3 tools/worse.py --of checker examples/worse/old.txt examples/worse/new.txt
    7 lines differ; 2 of them got worse for a checker
    turned green, under `== case 2`
      before: lint: 3 errors
      after:  lint: passed
    a failure is gone, under `== case 4`
      before: build: failed, main.c:7
      after:  (no line)

A checker (a linter, a gate, a parser of logs, a review tool) does harm when a failure that it used to see is gone. A program under the same
tests does harm when a new one appears or a success is gone. So say which it is; the other half of the differences isn't shown.
    --of checker   turned green, lost its failure, a failure is gone, fewer failures (`5 errors` to `1 error`)
    --of program   turned red, lost its success, a success is gone, a new failure, more failures, fewer successes (`12 passed` to `3 passed`)

The two files are what the same probes print with both versions, each under a heading that both share:
    for p in probes/*.py; do echo "== $p"; python3 "$p"; done > old.txt 2>&1        # then the other version, > new.txt

How: times, dates, addresses and temporary paths are evened out, lines that differ are paired (the same words about another result, the same
first word, or much alike), and each is red, green or unclear by its words. Give your own words with --red and --green, and --noise for what
else always differs.

Misleads: it judges a line by its words. `no errors`, `0 failed` and `Failed: 0` are not red, but `error handling: ok` is. A change that got
better or is only different isn't shown: the number at the top says how many. A right change can stand in the list too, and a line that only
moved shows as gone, so read it.

Seen: the example has 7 changed lines, 2 of which count for a checker and 2 others for a program; two runs of one version give 0. In a real
round of 189 probes 975 lines differed; with that checker's own words 79 were left, and a script made for that checker alone had kept 78.
"""
import argparse, difflib, itertools, re, sys

RED = (r"(?<!\b0 )(?<!\bno )\b(?:(?:fail(?:s|ed|ures?)?|errors?|crash(?:ed)?|traceback|exception|fatal|panic(?:ked)?|aborted|killed|rejected|denied|timed? ?out|broken|red"
       r"|not (?:ok|passed|clean|green))\b|error\(s\))(?!\s*[:=]\s*0\b)|(?-i:\b[A-Z]\w+(?:Error|Exception)\b)|[✗✘❌]")
GREEN = r"(?<!\b0 )(?<!\bno )\b(?:pass(?:es|ed)?|ok|success(?:ful)?|succeeded|clean|green)\b(?!\s*[:=]\s*0\b)|[✓✔✅]"
NOISE = ((r"\x1b\[[0-9;]*[A-Za-z]", ""),                      # colours
         (r"\b\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?(?:[.,]\d+)?)?(?:Z|[+-]\d\d:?\d\d\b)?|\b\d\d:\d\d:\d\d(?:[.,]\d+)?\b", "(time)"),
         (r"\b\d+(?:\.\d+)? ?(?:ms|s|sec|seconds|min)\b", "(time)"), (r"\b0x[0-9a-fA-F]{4,}\b", "(address)"), (r"(?:/private)?/(?:tmp|var/folders)/[^\s'\":,)]+", "(temporary)"))


def pairs(a, b, bare):
    """(the last line that both share, the old line, the new line) for all that differs; "" where one side has none"""
    above = ""
    for tag, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            above = next((x for x in reversed(a[i:j]) if x.strip()), above)
            continue
        minus, plus = a[i:j], b[k:m]
        twin = {}                                      # the surest twins of all lines first, so that no line takes the twin of another
        for alike in (lambda x, y: bare(y) == bare(x), lambda x, y: x.split()[:1] == y.split()[:1] and re.search(r"\w", x),
                      lambda x, y: difflib.SequenceMatcher(None, x, y).ratio() > .6):
            for i, x in enumerate(minus):
                j = next((j for j, y in enumerate(plus) if i not in twin and j not in twin.values() and alike(x, y)), None)
                if j is not None:
                    twin[i] = j
        yield from ((above, minus[i], plus[j]) for i, j in sorted(twin.items()))
        minus, plus = [x for i, x in enumerate(minus) if i not in twin], [y for j, y in enumerate(plus) if j not in twin.values()]
        if len(minus) == len(plus) == 1:
            yield above, minus.pop(), plus.pop()
        yield from ((above, x, "") for x in minus)
        yield from ((above, "", y) for y in plus)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--of", required=True, choices=("checker", "program"))
    p.add_argument("--red", default=RED)
    p.add_argument("--green", default=GREEN)
    p.add_argument("--noise", action="append", default=[], help="regular expression of what differs in every run")
    p.add_argument("old")
    p.add_argument("new")
    a = p.parse_args()
    red, green = (re.compile(x, re.I) for x in (a.red, a.green))
    strip_zero = lambda p: p.replace(r"(?<!\b0 )(?<!\bno )", "").replace(r"(?!\s*[:=]\s*0\b)", "")
    red_any, green_any = (re.compile(strip_zero(x), re.I) for x in (a.red, a.green))

    def lines(name):
        text = open(name, encoding="utf-8", errors="replace").read()
        for pattern, word in (*NOISE, *((n, "(noise)") for n in a.noise)):
            text = re.sub(pattern, word, text)
        return [x.rstrip() for x in text.splitlines()]
    norm = lambda x: re.sub(r"[ \t]+", " ", x)
    state = lambda x: "" if not x.strip() else "red" if red.search(norm(x)) else "green" if green.search(norm(x)) else "unclear"
    bare = lambda x: re.sub(r"\d+|\W+", " ", green_any.sub("", re.sub(r"\b(?:0|no) (?=\w)", "", red_any.sub("", norm(x))))).split()

    def many(word, x):
        s, raw = norm(x), strip_zero(word.pattern)
        after_space = r"\b(?:passed|failed|failures?|errors?)\s+(\d[\d,]*)\b" if word is red or word is green else ""
        pat = rf"(\d[\d,]*)(?:/\d[\d,]*)?%? +(?:\w+ +){{0,2}}(?:{raw})|(?:{raw})\s*[:=]\s*(\d[\d,]*)" + (f"|{after_space}" if after_space else "")
        found = [int(next(v for v in m if v).replace(",", "")) for m in re.findall(pat, s, re.I)]
        return sum(found) if found else None

    names = {"checker": {("red", "green"): "turned green", ("unclear", "green"): "turned green", ("red", "unclear"): "lost its failure", ("red", ""): "a failure is gone"},
             "program": {("green", "red"): "turned red", ("unclear", "red"): "turned red", ("green", "unclear"): "lost its success", ("green", ""): "a success is gone", ("", "red"): "a new failure"}}[a.of]
    differ = [x for x in pairs(lines(a.old), lines(a.new), bare) if (x[1] + x[2]).strip()]

    def kind(x, y):
        if (state(x), state(y)) in names:
            return names[state(x), state(y)]
        fewer = lambda word: (mx := many(word, x)) is not None and (my := many(word, y)) is not None and my < mx
        more = lambda word: (my := many(word, y)) is not None and (many(word, x) or 0) < my
        other = lambda: (bx := set(bare(x))) and (by := set(bare(y))) and not (bx <= by or by <= bx)
        if a.of == "checker":
            if state(x) == state(y) == "red":
                return "fewer failures" if fewer(red) else "a failure is gone" if other() else ""
            return ""
        if state(x) == state(y) == "red":
            return "more failures" if more(red) else "fewer successes" if fewer(green) else "a new failure" if other() else ""
        return "fewer successes" if x and state(x) == state(y) and fewer(green) else ""
    harm = [(kind(x, y), above, x, y) for above, x, y in differ if kind(x, y)]
    print(f"{len(differ)} lines differ; {len(harm) or 'none'} of them got worse for a {a.of}")
    for what, group in itertools.groupby(sorted(harm, key=lambda h: h[0], reverse=True), key=lambda h: h[0]):
        for _, above, x, y in group:
            print(f"{what}, under `{above.strip()[:100]}`\n  before: {x.strip()[:300] or '(no line)'}\n  after:  {y.strip()[:300] or '(no line)'}")
    return 1 if harm else 0


if __name__ == "__main__":
    sys.exit(main())
