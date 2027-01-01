---
name: probes
description: "Use when something that others will build on has to be proven right, or a wrong answer explained: a check, search or scan says 0, clean or no findings; tests are green, and would they notice the bug (C#: mstest); a review has findings and the code has moved; two versions print something else in hundreds of lines; a line of shell, a hook or a CI step, and nobody knows what really ran; a wrong verdict with several suspected rules; a big function, and which return decided; a long log that is judged wrong; several reviewers, and is another round worth it; a regex with alternatives that no test needs, or one that hangs; a summary, handoff or CLAUDE.md, and what is lost with it; a message or README with examples about to go out; a file that an agent wrote, gone and never committed; two settings or prompts, and which is better (arena, A/B). Holds 14 small tools, found by the moment. For the review of a whole pull request use pr-stage; for an agent's report against its session log px-check; for .NET ref."
---

# Probes

Each of these proves whether a check, a review, a parser or a claim is right. Find your moment and run the command with this folder in front
of `tools/`. Python 3.9 or newer without packages, no model (except `exam.py`), and no file of yours is changed, unless a command that you give or that stands
in the text does it; `restore.py` and `exam.py --keep` write into the folder you name.
The head of each file has an example, the form of its input, how it works and **when it misleads**: read it before you type the arguments
(`head -45 tools/NAME.py`).

## A result that may be wrong

- **A check, a search or a count says 0**, clean, "nothing found".
  `python3 tools/witness.py FOLDER 'A LINE IT HAS TO FIND' '/WHOLE/PATH/scan.sh .'` plants the line into a copy, in one file of each kind, runs the check inside that copy (so the folder is `.`), and names the kinds for which it is blind.
- **The tests are green.** Would they notice the bug they are there for?
  `python3 tools/bites.py FOLDER --bug FILE OLD NEW -- TEST COMMAND` puts the bug into a copy of the repository and says whether the tests turn red, stay green, or never read that file. Give several `--bug` at once.
- **A line of shell, a hook or a CI step, and nobody knows what ran**, or what a failure in the middle does.
  `python3 tools/standins.py 'THE LINE' --shell 'bash -e'` lets that shell run it with harmless stand-ins for the tools and shows every way it can go. Name the shell that your CI or hook uses (`bash` without the option): `-e` and `pipefail` change the answer.
- **Several reviewers looked on their own.** Is another round worth it?
  `python3 tools/unseen.py found.txt`, with a line `what it is: ann ben` for each finding, estimates from their overlap how much nobody found.
- **A message, bug report or README that says "this prints that"** is about to go out.
  `python3 tools/proven.py NOTE.md --private 'WORDS' -- SEND COMMAND` runs every example in it and sends only when there is one, all of them hold and none of the WORDS stands in the text.
- **A summary, a handoff, notes or a CLAUDE.md.** What does somebody know who has only this text, and what is lost?
  `python3 tools/exam.py exam.json` puts questions with known answers to fresh readers (`claude -p`) who get one text and nothing else; several texts are compared, and a reader without any is the control.

## Something changed

- **A review has findings and the code moved** (a push, a rebase, a mend). Which still hold, and on which line?
  `python3 tools/recheck.py findings.json REVIEWED_COMMIT origin/THEIR_BRANCH` says HOLDS, GONE or UNCLEAR for each. A finding is data there: a piece of its code, the command that shows it, what this prints while it is wrong and once it is right. Bring comments written as prose into that form first.
- **Two versions print something else in 400 lines.** Which of them matter?
  `python3 tools/worse.py --of checker old.txt new.txt` keeps only what got worse. For a checker that is a failure that vanished; new failures, false alarms among them, come with `--of program`.
- **A file is gone, or was better yesterday**; an agent wrote it and nobody committed it.
  `python3 tools/restore.py SESSION.jsonl PART/OF/PATH out/` plays the edits in its session log again.

## An answer is wrong, and why?

- **A long output or file is judged wrong**, by a program in any language.
  `python3 tools/culprit.py OUTPUT.txt 3 'python3 parser.py {}'` names the words that turn the verdict. `{}` is the text as a file, without it the check reads standard input; 3 is how many last lines have to stay.
- **There is no long input, or `culprit` finds nothing**: which `return` decided, and what did the function know then?
  `python3 tools/whodecided.py FUNCTION,OTHER --show LOCAL script.py ARGS` (Python programs)
- **There are suspects already**, one rule or several, or two mends to compare.
  `python3 tools/ablate.py plan.py` switches each off, alone and together, on cases that must change and cases that must not (any language).

## A regular expression

- **It has many alternatives**, and coverage only says that the line ran.
  `python3 tools/needless.py FILE.py -- -m unittest discover -s tests` names those that no test needs.
- **A program hangs on some line**, or builds expressions from input or a config.
  `python3 tools/slowre.py script.py ARGS` catches every expression it builds and times each on lines made to hurt. For a function inside a server write a short script that calls it with usual input.

## Ways that need no tool

Each is a short section with an example in [references/ways.md](references/ways.md).

- How often does that really happen, in logs, histories or transcripts? Your own logs count your own work too.
- Everybody shall look at the same random files, also tomorrow.
- Nobody can say what the right answer is: let the answer contradict itself.
- A verdict hangs on what stands beside it: harmless neighbours.
- A detector is to be judged: plant lies, and count the false alarms on untouched ones too.
- "Why did it miss these?": ask for a table whose columns are the suspects.
- The data is private or on another machine: send a program, ask for the profile.
- Several agents shall hunt for mistakes: no limit, sealed answers, a second round with the list.
- You need a rare state of a service as test data.
- A speed test is red on a busy machine; a limit that doesn't limit.
- The profiler names a function that is called a thousand times: which input is it?
- Only a keystroke makes it happen: record it in a clean room.
- A private case has to become a public test.

Two settings, prompts, tools or habits, and which is better? Let them compete by [references/arena.md](references/arena.md): the rule for winning
stands before the first run, both sides get the same help, and somebody who was not there counts again.

## Three habits behind all of them

1. Plant one hit before you believe a zero, and keep one case that must not change before you believe a change.
2. Say what was not looked at, in the same sentence as the result.
3. Let the real thing be the judge (the shell, the parser, the tests), and not your memory of its rules.

## Kept elsewhere

- `pr-stage` (dotfiles) stages a pull request and holds the same probe against base, head and a mend, with hash seeds, both Pythons, arity,
  expressions in the diff, and which lines can carry a comment. What it could take from here: [references/for-pr-stage.md](references/for-pr-stage.md).
- For work on `px.py` itself, claude-skills has its own in `scripts/px-check/`, made for that program: `real_bash.py` (random shell lines),
  `neighbours.py`, `invariants.py`, `compare.py`, `handnotes.py`, `pairs.py`.
- Every small change to a whole C# class, tried by Stryker.NET, is in `mstest`. `bites.py` is for the few bugs you have in mind, in any language.

A new tool earns its place when it proves something that reading can't, and serves more than one repository. `python3 -m unittest discover -s tests`
runs every example in these files, so a changed output shows there.
