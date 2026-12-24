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
| `python3 -B plugins/ancplua/skills/px-check/tests/test_px.py`, also with `/usr/bin/python3` | old mistakes that come back | «» | «» tests |
| `python3 -B scripts/px-check/pairs.py` (`--every 1` for all) | a result given to the wrong command of a line | «» | «» |
| `python3 -B scripts/px-check/handnotes.py score` (Alexander's Mac only) | what a person reads in 41 real logs and px.py doesn't | 3 minutes | 764 runs: «» right, 0 wrong green, 0 wrong red |
| `python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py` (a machine with logs) | what nobody thought of, crashes, time | «» | «» |
| fresh reviewers, then a second agent that rebuilds each finding | whole kinds of mistakes | hours | «» |

The tests say that nothing old came back. Whether px.py is right about sessions that nobody has looked at, only the lower half of the
table says. It was built with the logs in the hand notes: on five logs that nobody had seen before it found 43 of 66 runs where it
found 75 to 90 % on the known ones, and said nothing wrong about either (2026-12-23).

**Fresh reviewers** pay when much has changed. What worked: one agent for each subject (who said what; several commands in a line; recall; crashes and
time; the texts), a brief with the ranks, made-up logs only, a generator of random sessions whose truth it knows, and the
smallest steps for each finding. Then another agent that gets the findings and tries to refute them from the steps alone. It threw out
«» of 147, and its tested change came with nearly every one that held.

## What was decided, and why

| Decided | Why |
| --- | --- |
| `brief` hands the question "what does it leave out" to a fresh reader with the raw log | Ten reports had left out 32 things that mattered. A reader of the sheet alone found 4 of them, one of the raw log 22 (SKILL.md has the numbers) |
| No smaller model reads first | With one in front, 12 of the 32 were found |
| A run without a summary of its own is shown with its last line | A tool that px.py doesn't know is the normal case. The reader can judge the line |
| `recall` works out the newest chapters as `facts` does and older ones only by looks | «» |
| Red counts more than green in the same output | One failed package among four that passed is what the reader has to know |
| What a subagent did stands under its name with a line of its own log | The session's log holds only its last words |
| The skill's description names no slash command and no file format | It is what makes the skill load; `scripts/trigger_test.py px-check` checks it |
| «from opus-px-4r8t» | |

## What it can't do, and why it stays so

«»

## Where things are

| What | Where |
| --- | --- |
| The skill, its tests | `plugins/ancplua/skills/px-check`, copied as it is to claude.ai; on Alexander's Mac read from the clone |
| The tools above, with 154 recorded runs | `scripts/px-check` |
| Hand notes and the logs they are about | `~/px-gold` on Alexander's Mac. They quote private sessions, so they stay there |
| Public logs to measure on | «list from opus-px-4r8t» |
| How the skill came about | pull requests 163, 164 and «» of this repository, and their commit messages, which say what was wrong before each change |
| After a merge | "After a merge" in `docs/mac/skills.md` of the dotfiles |
