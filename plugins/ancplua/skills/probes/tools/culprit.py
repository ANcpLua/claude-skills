#!/usr/bin/env python3
"""culprit.py: a long real output gets the wrong verdict, its last lines alone the right one. Which words turn it?

    $ python3 tools/culprit.py examples/culprit.txt 2 "grep -qE 'broken|down' && echo alarm || echo fine"
    the last 2 lines alone: fine; the whole text: alarm
    leaving out any single line changes nothing
    line 2 alone turns it to alarm, by: broken
    line 4 alone turns it to alarm, by: down

Give the text, how many of its last lines have to stay (the part that is judged; 0 when nothing has to), and the check: a command that
reads the text on standard input, or from the file that you write as {}, and prints its verdict: 'python3 parser.py {}'. Only its last
printed line and its exit status are compared.

How: the usual way is to leave out one line after the other. It finds nothing as soon as two lines are guilty, because one of them is
always still there. So each line also stands alone in front of the kept part, and a guilty one is cut down word by word from both ends.
When no line does it alone, lines are taken out for as long as the verdict stays wrong: what is left does it only together.

Misleads: it takes the verdict on the kept part for the right one, so look at the first line it prints: when the last lines alone say
nothing, keep more of them, or read what leaving out one line turns the verdict to. It starts the check about twice for each line: 500 lines
and a check of 0.1 s are two minutes.

A failing case with two halves, a long command and a long output, is halved first: the real command with a short output, a short command
with the real output. The half that keeps failing holds the cause.

Seen: two guilty lines in the example, where leaving out finds none; `need both` when the check asks for two words at once; nothing to find
when both verdicts are the same.
"""
import re, shlex, subprocess, sys, tempfile


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    text, keep, check = open(sys.argv[1], encoding="utf-8", errors="surrogateescape", newline="").read().split("\n"), int(sys.argv[2]), sys.argv[3]
    text = text[:-1] if text[-1] == "" else text
    if not 0 <= keep <= len(text):
        sys.exit(f"the text has {len(text)} lines, so {keep} of them can't stay")
    head, tail = text[: len(text) - keep], text[len(text) - keep:]

    def verdict(lines):
        body = "\n".join([*lines, *tail]).encode("utf-8", "surrogateescape") + b"\n"
        with tempfile.NamedTemporaryFile(suffix=".txt") as file:
            file.write(body), file.flush()
            r = subprocess.run(["bash", "-c", check.replace("{}", shlex.quote(file.name))], input=body, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        said = r.stdout.decode("utf-8", "replace").strip().splitlines()
        return (said[-1] if said else "") + f" (ended with {r.returncode})" * bool(r.returncode)
    right, wrong = verdict([]), verdict(head)
    if wrong != verdict(head):
        sys.exit("the check says something else about the same text each time, so no line can be held to account")
    print(f"the last {keep} lines alone: {right or '(nothing)'}; the whole text: {wrong or '(nothing)'}")
    if right == wrong:
        print("both are the same, so there is nothing to find. Does the check read the text (standard input, or {} for a file)?")
        return 1
    turns = [(n + 1, v) for n in range(len(head)) for v in [verdict(head[:n] + head[n + 1:])] if v != wrong]
    print("\n".join(f"leaving out line {n} turns it to {v or '(nothing)'}" for n, v in turns[:8]) or "leaving out any single line changes nothing")
    guilty = 0                                         # a line that gives a third verdict is named, but it doesn't explain the wrong one
    for n, line in enumerate(head, 1):
        turned = verdict([line])
        if turned == right:
            continue
        guilty += turned == wrong
        words, k = re.findall(r"\S+\s*", line), 0    # each with the blanks behind it, which the check may ask for
        while k < 2:                                    # from the front, then from the end, while the verdict stays turned
            less = words[1:] if k == 0 else words[:-1]
            if less and verdict(["".join(less)]) == turned:
                words = less
            else:
                k += 1
        print(f"line {n} alone turns it to {turned}{', which is neither of the two' * (turned != wrong)}, by: {''.join(words).rstrip()[:200]}".encode("utf-8", "replace").decode())
    if not guilty:
        left = list(enumerate(head, 1))
        for pair in list(left):
            less = [x for x in left if x is not pair]
            if verdict([x for _, x in less]) == wrong:
                left = less
        print("no line does it alone; these need both" if len(left) == 2 else f"no line does it alone; these {len(left)} do it together")
        print("\n".join(f"  line {n}: {line.strip()[:200]}" for n, line in left).encode("utf-8", "replace").decode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
