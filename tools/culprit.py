#!/usr/bin/env python3
"""culprit.py: a long real output gets the wrong verdict, its last lines alone the right one. Which words turn it?

    $ python3 tools/culprit.py examples/culprit.txt 2 "grep -qE 'broken|down' && echo alarm || echo fine"
    the last 2 lines alone: fine; the whole text: alarm
    leaving out any single line doesn't help
    line 2 alone turns it to alarm, by: broken
    line 4 alone turns it to alarm, by: down

Give the text, how many of its last lines have to stay (the part that is judged; 0 when nothing has to), and the check: a command that
reads a text and prints its verdict. Only its last printed line and its exit status are compared.

How: the usual way is to leave out one line after the other. It finds nothing as soon as two lines are guilty, because one of them is
always still there. So each line also stands alone in front of the kept part, and a guilty one is cut down word by word from both ends.
When no line does it alone, lines are taken out for as long as the verdict stays wrong: what is left does it only together.

Misleads: it takes the verdict on the kept part for the right one, so look at the first line it prints. It starts the check about twice for
each line: 500 lines and a check of 0.1 s are two minutes.

A failing case with two halves, a long command and a long output, is halved first: the real command with a short output, a short command
with the real output. The half that keeps failing holds the cause.

Seen: two guilty lines in the example, where leaving out finds none; `need both` when the check asks for two words at once; nothing to find
when both verdicts are the same.
"""
import subprocess, sys


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    text, keep, check = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines(), int(sys.argv[2]), sys.argv[3]
    head, tail = text[: len(text) - keep], text[len(text) - keep:]

    def verdict(lines):
        r = subprocess.run(["bash", "-c", check], input="\n".join([*lines, *tail]).encode() + b"\n", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        said = r.stdout.decode("utf-8", "replace").strip().splitlines()
        return (said[-1] if said else "") + f" (ended with {r.returncode})" * bool(r.returncode)
    right, wrong = verdict([]), verdict(head)
    print(f"the last {keep} lines alone: {right or '(nothing)'}; the whole text: {wrong or '(nothing)'}")
    if right == wrong:
        print("both are the same, so no line in front turns the verdict")
        return 1
    mends = [n + 1 for n in range(len(head)) if verdict(head[:n] + head[n + 1:]) == right]
    print(f"leaving out line {' or '.join(map(str, mends))} mends it" if mends else "leaving out any single line doesn't help")
    guilty = 0
    for n, line in enumerate(head, 1):
        turned = verdict([line])
        if turned == right:
            continue
        guilty += 1
        words, k = line.split(), 0
        while k < 2:                                    # from the front, then from the end, while the verdict stays turned
            less = words[1:] if k == 0 else words[:-1]
            if less and verdict([" ".join(less)]) == turned:
                words = less
            else:
                k += 1
        print(f"line {n} alone turns it to {turned}, by: {' '.join(words)[:200]}")
    if not guilty:
        left = list(enumerate(head, 1))
        for pair in list(left):
            less = [x for x in left if x is not pair]
            if verdict([x for _, x in less]) == wrong:
                left = less
        print("no line does it alone; these need both" if len(left) == 2 else f"no line does it alone; these {len(left)} do it together")
        print("\n".join(f"  line {n}: {line.strip()[:200]}" for n, line in left))
    return 0


if __name__ == "__main__":
    sys.exit(main())
