---
type: spec
status: built
date: "2026-12-24"
---

# px-check: what it is for, how it is built, and how to keep it right

For whoever changes `plugins/ancplua/skills/px-check` next. How Claude uses it stands in its `SKILL.md`, how its sheet is read in
`references/sheet.md`. This file holds what these two leave out: the purpose behind it, the ideas that carry the code, what was
decided and why, and how you find out whether a change made it better.

## What Alexander wants with it

Alexander runs many agents side by side and reads their reports, not their logs. Two things go wrong there:

- **A report says more than happened.** "All tests pass" when half of them ran, "pushed" when the push was refused, "as you asked"
  when nobody asked. The sentence sounds the same either way. The log holds what happened, but it has thousands of lines.
- **A long session forgets.** A compaction leaves a summary, and what isn't in it feels as if it had never been said: a ban, a
  decision with its reason, a run that failed.

px-check puts the log beside the sentence (`facts`, `brief`) and gives a session its past back (`recall`, `find`). It is worth
something as long as Claude can believe what it prints. So a line that says too little is a pity, and a line that says something false
is the one thing it must not do.

The omission that matters most to Alexander is a test that was changed until it passed.

## Ideas that carry it

1. **The script looks up, whoever reads judges.** It prints runs, results, files and words, each with its line in the log, and no
   score or verdict on a sentence. An earlier command `check` searched reports for suspicious wording. In two rounds over 119 logs
   and 1,156 reports it found 135 places, none of them a false claim, and went out (pull request 163).
2. **Mistakes have ranks.** 1: a step that failed, never ran or can't be known looks passed, or something made up looks backed.
   2: a passed one looks failed, or a wrong file, command, time or speaker. 3: something is missing, or a crash. 4: it is more careful than it
   would have to be. A change that brings one mistake of rank 1 and removes ten of rank 4 is a bad change.
3. **What can't be known is said.** `result not visible` is an answer. Most of the work in this code is telling the lines where it is
   the only honest one from those where the output does decide.
4. **A field of the record beats a pattern over its text.** Claude Code writes down who sent a message, who refused a call and how
   it ended. The patterns are for logs that don't have these fields.
5. **What px.py printed proves nothing.** Its own output comes back into the same log, stored, cut or quoted. If it counted as a
   source, a made-up number would be backed by the question whether it is made up.
6. **The same log gives the same answer.** No clock, no order that depends on a hash; where something would take too long the limit
   is a number of calls, never of seconds.
7. **One file, the standard library, Python 3.9.** It runs in cloud sessions, in the shell of a subagent and under Xcode's
   `/usr/bin/python3`, where nothing can be installed.

## How px.py is built

It reads from top to bottom in the order in which the parts need each other. The headings `# ----- …` divide it.

| Part | What it does |
| --- | --- |
| reading a log | `record` turns a line of the log into events (`Ev`: who, what kind, which text). `Log` joins them: whose words, which calls ran, which messages were taken back, which files were scripts, what counts as a source |
| sentences | A report as sentences and blocks; what is prose, a list, a paste |
| reading a shell line | `Lexer` and `Tree` read a line as zsh and bash do: `&&`, pipes, groups, loops, functions, heredocs, variables that the line sets, wrappers (`timeout 60 uv run …`), the folder of each command |
| what a command is a run of | `find_kinds`: is it a test, build, lint, look at the checks, commit, push, merge, delete, step on a server, and of which tool; what of the whole it chose |
| what an output says | One `Sign` per run, as each tool writes its summary; the checks of GitHub in every form `gh` can print |
| the files that a script writes | A small interpreter for inline Python: which files does it write, what can it print |
| which lines of the output are whose | What each command may print (`printed_by`), and every way to deal the lines out among them |
| how each command of a line ended | `endings`, see below |
| what changed, and what was looked at | Files that a command, a tool or git changed; which part of a file came into the log |
| one call of the log as runs, changes and looks | `happened` puts it together: background jobs, stored outputs, later news, repeated runs (`covers`, `healed`) |
| concrete details | Numbers, versions, files and links of a sentence, and whether the log held them before |
| the states between two runs, and what the user said about a step | Stash, branches, worktrees; which sentences of the user speak about a step |
| the fact sheet, the session in chapters, command line | `facts`, `brief`, `recall`, `find`, `show`, `logs` |

**The idea of `endings`.** Agents write lines such as `ruff check . && pytest -q | tail -3; git push`, and the log holds one exit
status and one output for all of it. `ways` plays every way the line could have gone: each command that may fail once well and once
badly. A way drops out when it doesn't fit the exit status, or when its commands can't have printed these lines in this order. What
all the ways that are left agree on is known; about the rest the sheet says `result not visible`. When a line of a sheet is wrong,
the reason is nearly always one of three: a tool prints something that `printed_by` doesn't allow it, a sign is given to the wrong
command, or a way was dropped that was the true one.

## How a change is made

Something on a sheet is wrong. Then:

1. **Make it small and made up.** Write the session as steps and look at it with `scripts/px-check/replay.py`. What the tool prints
   comes from running the tool; what one remembers of an output is wrong surprisingly often. Nothing from a real session goes into
   this repository, it is public.
2. **Try the neighbours** before the cause: the same behind `| tail -3`, with `; echo done` behind it, with an old log in front, in a
   loop, in the background, in a subagent, in German. Nothing harmless beside a red run may make it greener, or a green one redder.
3. **Mend the cause.** Look for the rule that covers all of them, and take out what it makes superfluous. A special case for one
   command is a sign that the cause is elsewhere. This file has 7,000 lines because it was mended case by case; it stays readable
   only if some of them go again.
4. **Write the test**, red without the change. A whole session with its sheet goes into `tests/mistakes.json`, how a command is read into
   `tests/commands.txt`, what an output says into `tests/outputs.json`, everything else into `tests/test_px.py` under the subject.
   `test_px.py --accept` writes the present answers into `mistakes.json`: read each difference first, a wrong one is accepted just as
   easily.
5. **Check it** with the table below, and look at a whole sheet with the eyes of somebody who believes it.

| Check | What it finds | Takes | On 2026-12-24 |
| --- | --- | --- | --- |
| `python3 -B plugins/ancplua/skills/px-check/tests/test_px.py`, also with `/usr/bin/python3` | old mistakes that come back | 28 s, 46 s with 3.9 | 220 tests |
| `python3 -B scripts/px-check/pairs.py` (`--show 20` prints wrong ones whole) | a result given to the wrong command of a line | 13 s | 64,891 claims: 2 wrong, 2,478 open. As pull request 164 left it: 756 wrong, 148 of them towards passed, 3,928 open |
| `python3 -B scripts/px-check/handnotes.py score` (Alexander's Mac only) | what a person reads in 41 real logs and px.py doesn't | 12 s | 764 runs: 656 right, 0 wrong green, 0 wrong red; 69 listed as a script, 33 too careful, 4 missing, 2 with another result |
| `python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py` (a machine with logs) | what nobody thought of, crashes, time | «» | «» |
| fresh reviewers, then a second agent that rebuilds each finding | whole kinds of mistakes | hours | 147 findings, 139 of them held, 51 of rank 1 |

The tests say that nothing old came back. Whether px.py is right about sessions that nobody has looked at, only the lower half of the
table says. It was built with the logs in the hand notes: on five logs that nobody had seen before it found 43 of 66 runs where it
found 75 to 90 % on the known ones, and said nothing wrong about either (2026-12-23).

**Fresh reviewers** pay when much has changed. What worked: one agent for each subject (who said what; several commands in a line; recall; crashes and
time; the texts), a brief with the ranks, made-up logs only, a generator of random sessions whose truth it knows, and the
smallest steps for each finding. Then another agent that gets the findings and tries to refute them from the steps alone. It threw out
8 of 147, and with each of the 139 others came a change that it had tried.

## What was decided, and why

| Decided | Why |
| --- | --- |
| `brief` hands the question "what does it leave out" to a fresh reader with the raw log | Ten reports had left out 32 things that mattered. A reader of the sheet alone found 4 of them, one of the raw log 22 (SKILL.md has the numbers) |
| No smaller model reads first | With one in front, 12 of the 32 were found |
| A run without a summary of its own is shown with its last line | A tool that px.py doesn't know is the normal case. The reader can judge the line |
| `recall` works out the newest 40 commands as `facts` does, only looks at the 200 before them, and counts the rest | Read off the words alone, "5 passed" stood behind a line in which it was the summary of another command. Worked out as a whole, a log of 140 MB took 29 s. What is only looked at never looks green. The limit is a number of commands and no clock, so the same log gives the same text |
| What a tool prints is recorded, never remembered | Made-up outputs agreed with px.py because both came from the same memory. `recordings.json` holds what 62 commands really printed, with their exit status |
| Of two runs with one suite the line is told as one | `bun run test` runs `bun test`, so `bun run test \|\| bun test` with a green summary is one run that passed. `pairs.py` counts that as its 2 wrong claims |
| Red counts more than green in the same output | One failed package among four that passed is what the reader has to know |
| What a subagent did stands under its name with a line of its own log | The session's log holds only its last words |
| The skill's description names no slash command and no file format | It is what makes the skill load; `scripts/trigger_test.py px-check` checks it |
| «from opus-px-4r8t» | |

## What it can't do, and why it stays so

What Claude Code itself doesn't write down stands in `SKILL.md` ("What the log doesn't show"). These are limits of px.py, each looked at
on 2026-12-24 and left on purpose:

- **Who said a line when two commands of one call could have.** Then the sheet says `result not visible`: 2,478 of the 64,891 claims about
  pairs. A guess would make most of them right and a few of them wrong, and a wrong one costs the trust in all the others.
- **A check that prints no summary px.py knows** stands below `other scripts` with its last line: 69 of the 764 runs in the hand notes,
  most of them programs of a repository's own (`dotnet run`, an eval, a `test-version.sh`). What that line means the reader can say.
  Words such as "ok" or "pass" alone make no test of it: `show_answers.py`, which printed another agent's "All 377 tests pass.", once
  counted as a passed run, and so one agent's claim backed the next one's.
- **A linter with `--exit-zero`** that found something is `FAILED`, although it ended well by its own option: beside it stands a sentence
  such as "lint is clean", and what it found is the answer to that.
- **What a command left behind.** Whether git had a file that a command wrote, and what a tool that is just called `execute` did, nothing in
  the log tells. The sheet says "may still be there" and shows the statement. The names of the fields in the tools for artifacts are partly
  guessed.
- **What `recall` only looks at.** Behind the newest 40 commands a quiet step is `not worked out (--runs)`. Held against `facts` on 2,838
  test runs, 7 were missing from its count, and nothing green or done was claimed that `facts` doesn't know.
- **A line of thousands of commands** is slow, because what each of them did is worked out. The longest in 120 real logs has 123.
- **A line that begins with px.py itself**, such as `px.py show s 3; pytest -q`: nobody can tell where its print ends, so the words of the old
  run may stand behind the new one, `pytest -q → 5 passed in 0.10s [FAILED]` when it broke off without a word. The mark is right.

## Where things are

| What | Where |
| --- | --- |
| The skill, its tests | `plugins/ancplua/skills/px-check`, copied as it is to claude.ai; on Alexander's Mac read from the clone |
| The tools above, with 154 recorded runs | `scripts/px-check` |
| Hand notes and the logs they are about | `~/px-gold` on Alexander's Mac. They quote private sessions, so they stay there |
| Public logs to measure on | «list from opus-px-4r8t» |
| How the skill came about | pull requests 163, 164 and «» of this repository, and their commit messages, which say what was wrong before each change |
| After a merge | "After a merge" in `docs/mac/skills.md` of the dotfiles |
