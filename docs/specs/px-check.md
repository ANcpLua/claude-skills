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
| `python3 -B scripts/px-check/recorded_tools.py` (Linux) | the output of a real tool misread, behind `\| tail -3`, `> log; tail log` and 28 more | 4 minutes | 1,128 recorded runs in 33,128 lines: 113 wrong, all of them known |
| `python3 -B scripts/px-check/neighbours.py` | a verdict that changes with what stands beside the command | 40 seconds | 17,406 changes: 39 greener, 11 redder, each looked at |
| `python3 -B scripts/px-check/real_bash.py --seed N` | a way of a line that was ruled out too early | 20 seconds | more than 100,000 random lines in a real bash, none wrong |
| `python3 -B scripts/px-check/public.py get`, then `score`, `run`, `bans` | what it misses in sessions that aren't Alexander's; crashes; what the user forbade and recall lost | 5 minutes | 21 sessions, 202 runs: «» right, «» as a script, «» not visible, «» missing, none wrong; 1,312 sessions without a crash; «» of 223 sentences that rule something out kept |
| `python3 -B scripts/px-check/handnotes.py score` (Alexander's Mac only) | what a person reads in 41 real logs and px.py doesn't | 3 minutes | 764 runs: «» right, 0 wrong green, 0 wrong red |
| `python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py` (a machine with logs) | what nobody thought of, crashes, time | «» | «» |
| fresh reviewers, then a second agent that rebuilds each finding | whole kinds of mistakes | hours | «» |

The tests say that nothing old came back. Whether px.py is right about sessions that nobody has looked at, only the lower half of the
table says. It was built with the logs in the hand notes, and each new set of sessions gave it less than the known ones:

| Sessions | Runs noted by hand | Right | Listed as a script, with its last line | Not visible | Missing | Wrong green or red |
| --- | --- | --- | --- | --- | --- | --- |
| Alexander's, px.py was built with them | 764 | 85 % | 9 % | 5 % | 1 % | 0 |
| 5 others, new on 2026-12-23 | 66 | 65 % | | | | 0 |
| 12 public ones, new on 2026-12-24 | 72 | 54 % | 15 % | 7 % | 22 % | 0 |
| 9 public ones, new on 2026-12-24, research with check scripts of its own | 130 | 26 % | 32 % | 22 % | 18 % | 1, mended |

Each row is the first look at these sessions, before anything was mended with them. So believe the lowest one, and take new sessions
before you say that it got better.

**Fresh notes.** `scripts/px-check/taking-notes.md` is the order for the agents that write them, one agent for three sessions. New sessions:
`handnotes.py pick` on the Mac, or a public set that nobody used yet (huggingface.co marks them `format:agent-traces`). The notes are frozen
before anybody sees what px.py says. Then mend what is false and what will come again in Alexander's work; a mend for each missing run of
somebody else's scripts makes the file longer and nobody's report safer. `public.py note` adds the notes, without any text of the sessions.

**Where new mistakes come from.** Claude Code and the programs around it change what they write. Three of the four mistakes of the last set
were new forms: a session started by another one (`turnOrigin: host_synthetic`), a refusal by Claude Code itself that was marked as the user's
words, and `[… earlier output omitted …]` in front of an output (all of version 2.1.34x). When a speaker is wrong, look at the fields of the
record first: `origin`, `turnOrigin`, `promptSource`, `toolDenialKind`, `holdsPersonsWords`, `toolCallEnded`.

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
| How a line ended is worked out from all the ways that it could have gone | The versions before went by a pattern for each case. Two rounds of readers found 1,162 and 830 mistakes in them. The first version that played the lines said nothing wrong about 12,000 random ones in a real bash |
| `ended` stands beside `passed` | A quiet command that ended well has not said that anything was tested. The sheet says so instead of calling it green |
| A later run takes the place of an earlier one only when it covers it: the same command, or a whole run of the same tool in the same folder | Otherwise a red run that nobody repeated disappears behind any green one |
| The user's sentence stands beside the step, and nothing is said about whether the step was allowed | To tell a ban, its object and a later yes apart takes a reader. The word lists that tried were wrong too often |
| No score for how far a report can be trusted | Nobody measured one. A number would look as if somebody had |
| A number without a source is listed and not called invented | It can be a sum or a count of the agent's own |
| In `recall` the user's words come before the agent's, and what rules something out before a wish | It is what a session breaks after a compaction. Of 71 such sentences in 60 public sessions the usual size kept 51 before and 65 since |
| Nothing in the texts or tests names a smaller model | Alexander doesn't use one |

## What it can't do, and why it stays so

- **A check of the project's own that prints neither a sum nor a verdict** stands under `other scripts` with its last line. Whether
  `clean` or `re-answer prompt: ok` is good news knows the reader and not a pattern.
- **A check typed into the line** (`python3 - <<E`) is told when its words stand in the code itself. Others are missing.
- **Several quiet commands under one exit status**, a filter between a tool and the log, an output that was cut: `result not visible`.
- **A service whose output nobody taught it** (`hf upload` prints `url=…/commit/…`) is told by the exit status alone.
- **A number counts as backed as soon as it stands anywhere in the log**, so "13 screenshots" is backed by any 13.
- **What a report leaves out** takes a reader of the raw log. That is what `brief` is for.
- **Logs in which somebody blacked out names** can hold broken commands (`e<NAME> "done"` was an echo), and then the files on the sheet are wrong.
- A line of 2,500 commands is slow; the longest in 120 real logs has 123.
- After `git stash && git status -s` that shows nothing a sheet can still say that a new file may be there. It says "may".
- The names of the fields in Artifact's tools are partly guessed.

## Where things are

| What | Where |
| --- | --- |
| The skill, its tests | `plugins/ancplua/skills/px-check`, copied as it is to claude.ai; on Alexander's Mac read from the clone |
| The tools above, with 154 recorded runs for the pairs and 1,128 for `recorded_tools.py` | `scripts/px-check` |
| Hand notes and the logs they are about | `~/px-gold` on Alexander's Mac. They quote private sessions, so they stay there |
| Public logs to measure on | `scripts/px-check/public.py` names the sets, with licence and revision; the logs lie in `~/px-public` and not here |
| How the skill came about | pull requests 163, 164 and «» of this repository, and their commit messages, which say what was wrong before each change |
| After a merge | "After a merge" in `docs/mac/skills.md` of the dotfiles |
