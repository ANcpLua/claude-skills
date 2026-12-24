#!/usr/bin/env python3
"""unseen.py: about how much did nobody find? The overlap of people who looked on their own tells it.

    $ python3 tools/unseen.py examples/found.txt
    9 findings by 3 readers; found by one: 6, by two: 2, by three: 1
    about 3 more that nobody found: seen so far 73 %
    alone with a finding: ann 3 of 6, ben 2 of 4, cleo 1 of 3

One line for each different finding, `what it is: who found it`. Many findings that only one reader has mean that much is left; when all
find the same, nothing much is. So a review without an answer key can say whether another round pays, and who should do it.

How: Chao's estimate, with which biologists count species that no trap caught: (m-1)/m * f1*(f1-1) / (2*(f2+1)) for m readers, f1 findings
of one reader alone and f2 of exactly two.

Misleads: it holds when the readers looked at the same thing for the same things, and nobody saw another's list first.
- Readers with different orders (one for security, one for style) make the number too high.
- Readers who think alike make it far too low. Two runs of one model on ten long logs, 2026-12-24: the estimate was 0.4, and 58 of 131
  known points were missing in both. So take readers of different kinds, or plant some mistakes and count how many come back.
- Whether two findings are one is your judgement; sort them by cause and not by line.

Seen: five readers who agree on 66 of 67 entries give 0; the example above gives 3.
"""
import sys
from collections import Counter

NUMBER = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def main():
    lines = (open(sys.argv[1], encoding="utf-8") if sys.argv[1:] else sys.stdin).read().splitlines()
    found = [set(x.split("#")[0].rsplit(":", 1)[1].split()) for x in lines if ":" in x.split("#")[0]]
    found = [who for who in found if who]
    readers = sorted(set().union(*found)) if found else []
    m, by = len(readers), Counter(map(len, found))
    if m < 2:
        sys.exit("two readers at least: with one there is no overlap, and so no estimate")
    left = (m - 1) / m * max(0, by[1] * (by[1] - 1)) / (2 * (by[2] + 1))
    print(f"{len(found)} findings by {m} readers; found by " + ", by ".join(f"{NUMBER.get(k, k)}: {by[k]}" for k in range(1, m + 1)))
    print(f"about {left:.0f} more that nobody found: seen so far {100 * len(found) / (len(found) + left):.0f} %")
    print("alone with a finding: " + ", ".join(f"{r} {sum(who == {r} for who in found)} of {sum(r in who for who in found)}" for r in readers))
    if not by[2] and m == 2 and by[1]:
        print("the two have nothing in common: either they looked for different things, or nearly all is still open")


if __name__ == "__main__":
    main()
