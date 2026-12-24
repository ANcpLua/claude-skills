#!/usr/bin/env python3
"""proven.py: a text that quotes commands leaves only while each of them still prints what the text says.

    $ python3 tools/proven.py examples/note.md
    examples/note.md: 3 examples, 3 print what it says
    $ python3 tools/proven.py examples/note.md --private 'acme|build-7' -- cat
    examples/note.md: 3 examples, 3 print what it says
    private: 'build-7' on line 1
    not sent

    python3 tools/proven.py NOTE.md --private 'acme|jane' -- gh issue comment 12 --body-file -

For a bug report, a mail, a README, a docstring: whatever claims "this prints that". The command behind `--` gets the text on stdin,
and it is started only when all is well.

How: bash runs every `$ command`, and what it prints is held against the lines below it, up to a blank line, the next `$`, less indentation or
the end of a fenced block (in one, blank lines count). `...` alone on a line stands for any lines, inside a line for any text. A line `> more` goes on with the command. A private
word counts as a whole word only: `box` is not found in `boxes`.

Misleads: it proves the examples and not the sentences between them. An example with nothing below it is held against "prints nothing".
It runs what the text says, so give it only texts that you wrote yourself.

Seen: with the number in the note changed from 0 to 1 it says `line 6 prints something else` and sends nothing. The tests of this folder run it over all its tools.
"""
import argparse, re, subprocess, sys
from pathlib import Path


def examples(text):
    """(line number, command, what the text says it prints)"""
    found, now, fenced = [], None, False
    for n, line in enumerate(text.splitlines(), 1):
        fence = line.lstrip().startswith("```")
        fenced ^= fence
        start = re.match(r"(\s*)\$ (.+)", line)
        if start:
            now = [n, start.group(2), [], len(start.group(1))]
            found.append(now)
        elif now and (fence or not fenced and (not line.strip() or line[:now[3]].strip())):
            now = None
        elif now and not now[2] and line.strip().startswith("> "):
            now[1] += "\n" + line.strip()[2:]
        elif now:
            now[2].append(line[now[3]:].rstrip())
    return [(n, command, "\n".join(lines).rstrip()) for n, command, lines, _ in found]


def fits(says, prints):
    pattern = re.escape(says).replace(re.escape("..."), "...")
    pattern = re.sub(r"(?m)^\.\.\.(?:\\?\n|\Z)", lambda m: "(?:.*\n)*?(?:.*)", pattern).replace("...", ".*")
    return re.fullmatch(pattern, prints) is not None


def main():
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("text", nargs="+", help="files whose `$ command` lines are run")
    p.add_argument("--private", help="regular expression of words that must not stand in the text")
    p.add_argument("--timeout", type=float, default=60)
    a, send = p.parse_args(argv[:cut]), argv[cut + 1:]
    well = True
    for name in a.text:
        text = Path(name).read_text(encoding="utf-8")
        wrong, all_ = [], examples(text)
        for n, command, says in all_:
            try:
                r = subprocess.run(["bash", "-c", command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=a.timeout)
                prints = "\n".join(x.rstrip() for x in r.stdout.decode("utf-8", "replace").splitlines()).rstrip()
            except subprocess.TimeoutExpired:
                prints = f"(nothing within {a.timeout:g} s)"
            if not fits(says, prints):
                wrong.append((n, command, says, prints))
        print(f"{name}: {len(all_)} examples, {len(all_) - len(wrong)} print what it says")
        for n, command, says, prints in wrong:
            print(f"line {n} prints something else: $ {command}\n  says:   " + says.replace("\n", "\n          ") + "\n  prints: " + prints.replace("\n", "\n          "))
        leaks = sorted({(n, m.group()) for n, line in enumerate(text.splitlines(), 1) for m in re.finditer(rf"(?i)(?<!\w)(?:{a.private})(?!\w)", line)}) if a.private else []
        for n, word in leaks:
            print(f"private: {word!r} on line {n}")
        well &= not wrong and not leaks
    if send and not well:
        print("not sent")
    elif send:
        body = "\n".join(Path(name).read_text(encoding="utf-8") for name in a.text)
        return subprocess.run(send, input=body.encode()).returncode
    return 0 if well else 1


if __name__ == "__main__":
    sys.exit(main())
