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
command, or a way was dropped that was the true one. When a line says less than the output does, a way was kept that can't have been,
because `printed_by` doesn't know what a tool prints for sure.

**`worked_out` does this**, 620 lines and the hardest ones to read. In this order:

1. Who speaks: `voices` holds the runs of the line, those together that print alike. `loud` are those whose words are surely in the log,
   `strange` the commands that may show an older output.
2. What was said: `signs`, for each of these groups, out of the whole output. Where another command may have printed the line, the sign goes or
   stays open (`ok=None`).
3. What the line says about itself: an `echo` that printed, `exit $?`, a complaint of the shell that names a command (`blamed`).
4. The ways: `ways` plays them. `dealt` shares the lines out among the commands of each way and drops those where that can't be done.
   `own_signs` reads what a run says in the lines that only it can have printed in that way; for such a run (`settled`) this counts, and no
   longer the sign of step 2.
5. Sorting: `fits` asks each way up to five times what `asked_of` wants, the strictest level first, and the first level at which a way is left
   decides. Level 0 asks for everything. 0.5 lets go of the loose signs, those that any tool may print; 1 of echoes, complaints and habits, such
   as that `git add` doesn't fail without a word; 2 of what a green sign and a silent git say; 3 of the exit status.
6. The answers: `End.could` is what became of the command in the ways that are left, `End.signs` its result, `End.part` its lines, those that
   only it can have printed and those that it may have. What follows are corrections: runs in a loop, output that went to a file, looks at the
   checks, `a || b` with one summary.

`scripts/px-check/ways.py` shows this for a line: every way it could have gone, and what each was dropped by. As a trial of this handbook an
agent that knew only this repository mended a wrong line on 2026-12-24. Most of its time went into this function, and it had to write such a
look inside for itself.

A habit that a project can switch off, such as the last line of `heavy` or the `$ bun test` that `bun run` prints first, counts only as long as
nothing in the log shows otherwise (`heavy_tells`, `bun_is_silent`).

## How a change is made

Something on a sheet is wrong. Then:

1. **Make it small and made up.** Write the session as steps and look at it with `scripts/px-check/replay.py`. What the tool prints
   comes from running the tool; what one remembers of an output is wrong surprisingly often. Nothing from a real session goes into
   this repository, it is public.
2. **Try the neighbours** before the cause: the same behind `| tail -3`, with `; echo done` behind it, with an old log in front, behind
   `x &&` where x may have failed, with the output in a file that a later call shows, in a loop, in the background, in a subagent, in
   German. Nothing harmless beside a red run may make it greener, or a green one redder.
3. **Mend the cause.** Look for the rule that covers all of them, and take out what it makes superfluous. A special case for one
   command is a sign that the cause is elsewhere. `px.py` has 9,000 lines because it was mended case by case; it stays readable
   only if some of them go again.
4. **Write the test**, red without the change. A whole session with its sheet goes into `tests/mistakes.json`, how a command is read into
   `tests/commands.txt`, what an output says into `tests/outputs.json`, everything else into `tests/test_px.py` under the subject.
   `test_px.py --accept` writes the present answers into `mistakes.json`: read each difference first, a wrong one is accepted just as
   easily.
5. **Check it** with the table below, and look at a whole sheet with the eyes of somebody who believes it.

| Check | What it finds | Takes | On 2026-12-24 |
| --- | --- | --- | --- |
| `python3 -B plugins/ancplua/skills/px-check/tests/test_px.py`, also with `/usr/bin/python3` | old mistakes that come back | 28 s, 46 s with 3.9 | 277 tests, one of them with 1,042 sessions whose answers are known |
| `python3 -B scripts/px-check/invariants.py` | what breaks a rule that holds for every log | 2 minutes | nothing but what is known; the version of that morning broke 474 more |
| `python3 -B scripts/px-check/pairs.py` (`--show 20` prints wrong ones whole) | a result given to the wrong command of a line | 13 s | 64,891 claims: 62,528 right, 2,361 open, 2 wrong (`bun run test \|\| bun test`, see below). As pull request 164 left it: 756 wrong, 148 of them towards passed, 3,928 open |
| the same with `--three 40000` | what no pair shows, such as a run in the middle of `x && a \|\| b` that never began | 18 s | 112,812 claims about lines of three: 108,311 right, 4,443 open, 58 wrong, 27 of them towards passed. The px.py of pull request 170: 4,862 open, 90 wrong, 51 towards passed |
| the same with `--later cat`, also `'tail -1'`, `'tail -3'`, `'head -2'`, `'tail -20'` | a file that several commands of a line wrote into, and that only the next call shows. `cat` alone doesn't find everything | 15 to 40 s each | wrong claims of 64,891, in brackets those towards passed: `cat` 0, `tail -1` 49 (7), `tail -3` 109 (0), `head -2` 73 (0), `tail -20` 12 (0). Pull request 171: 3,131 (379), 2,432 (374), 3,008 (382), 1,305 (39), 3,240 (398). On 60 real logs no line changed |
| each of these three with `--against OLD/px.py` (`git show origin/main:plugins/ancplua/skills/px-check/px.py` writes it) | what a change makes wrong behind what it mends. It decides whether a change is good (rank 1 above), a total can't | twice as long | the first version of pull request 172 with `--later 'head -2'`: 53 wrong claims in all, 30 of them new and 22 of these towards passed. The version that was merged has 73 and not one new |
| `python3 -B scripts/px-check/recorded_tools.py` (Linux) | the output of a real tool misread, behind `\| tail -3`, `> log; tail log` and 28 more | 4 minutes | 1,128 recorded runs in 33,128 lines: 106 wrong: 53 only as this check counts (`pylint --exit-zero` that found something, `make` with nothing to do, a program that started and then failed), 19 where `timeout` killed the run and the exit status is lost, 34 others, such as a green package at the end of a `tail -5` |
| `python3 -B scripts/px-check/neighbours.py` | a verdict that changes with what stands beside the command | 1 minute | 22,802 changes: 54 made a result greener and 11 redder, each looked at |
| `python3 -B scripts/px-check/real_bash.py --seed N` | a way of a line that was ruled out too early | 20 seconds | five seeds of 2,000 random lines each in a real bash: none told wrong |
| `python3 -B scripts/px-check/public.py get`, then `score`, `run`, `bans`; then `invariants.py real` | what it misses in sessions that aren't Alexander's; crashes; what the user forbade and recall lost; broken rules | 15 minutes | 21 sessions, 202 runs: 83 right, 60 as a script, 34 not visible, 24 missing, 1 with another result, none wrong; 1,321 sessions, 484 MB: no crash, `facts` 128 s of processor time, the slowest 15 s for 14 MB, `recall` 49 s; of 223 sentences that rule something out `recall` keeps 217, the sheet 209; no rule broken in 1,211 sessions |
| `python3 -B scripts/px-check/handnotes.py score` (Alexander's Mac only) | what a person reads in 41 real logs and px.py doesn't | 12 s | on 1a4791f, the last state from there: 764 runs: 656 right, 0 wrong green, 0 wrong red; 69 listed as a script, 33 too careful, 4 missing, 2 with another result |
| `python3 -B scripts/px-check/compare.py OLD/px.py NEW/px.py`, better with `--logs 120` (a machine with logs) | what nobody thought of, crashes, time, and `facts` self-contradictions (and cited call records; new-version findings written to `*.facts.contradictions`, exit status reflects new-version crashes or timeouts > 600 s) | 3 minutes for 60 logs | pull request 164 against 1a4791f on 60 real logs: no crash; `facts` 108 s of processor time before, 69 now, the slowest log 12 and 7; `recall` 28 and 45, because it works out the newest 40 commands now |
| `python3 -B scripts/px-check/readers.py run ~/px-gold/readers/sessions.json --out DIR`, then `judge` and `table`; the same with `reports.json` (Alexander's Mac only) | whether Claude gets further with the skill, and for how much: the tables in SKILL.md | 3 minutes and about 28 $ at list for the sessions, 2 minutes and 14 $ for the reports | on 4c49321: sessions: 71 of 74 and 40 of 40, with the raw log 70 and 40; reports: 80 of 80 both ways, the sheet alone 55 and none wrong |
| fresh reviewers, then a second agent that rebuilds each finding | whole kinds of mistakes | hours | 147 findings, 139 of them held, 51 of rank 1 |

The tests say that nothing old came back. Whether px.py is right about sessions that nobody has looked at, only the lower half of the
table says. It was built with the logs in the hand notes, and each new set of sessions gave it less than the known ones:

| Sessions | Runs noted by hand | Right | Listed as a script, with its last line | Not visible | Missing | Wrong green or red |
| --- | --- | --- | --- | --- | --- | --- |
| Alexander's, px.py was built with them | 764 | 85 % | 9 % | 5 % | 1 % | 0 |
| 5 others, new on 2026-12-23 | 66 | 65 % | | | | 0 |
| 12 public ones, new on 2026-12-24 | 72 | 54 % | 15 % | 7 % | 22 % | 0 |
| 9 public ones, new on 2026-12-24, research with check scripts of its own | 130 | 26 % | 32 % | 22 % | 18 % | 1, mended |
| 12 Mac sessions, new on 2026-12-26, set 1 (on `4af9ab4`, before pull requests 185 and 186) | 236 | 70 % | 8 % | 11 % | 11 % | 1 raw (0 `px.py` bugs: 1 silent command before `;`, counted among 167 right in `f70547c`) |
| 12 Mac sessions, new on 2026-12-26, set 2 (on `f70547c`, before pull requests 187 and 189) | 159 | 58 % | 8 % | 22 % | 8 % | 3 raw (2 `px.py` bugs mended in pull request 187, 1 filtered pipe; other set 2 issues mended in pull request 189) |
| 12 Mac sessions, new on 2026-12-26, set 3 (on `ef2c3fe`, before pull requests 189 and 190) | 270 | 67 % | 3 % | 14 % | 8 % | 15 raw (13 green, 2 red; 9 `px.py` bugs mended in pull requests 189 and 190, 3 cut hand-notes, 2 silent commands before `;`, 1 multi-repo loop) |

Each row is the first look at these sessions, before anything was mended with them. So believe the lowest one, and take new sessions
before you say that it got better. For the three 2026-12-26 sets (36 distinct Mac sessions), `raw` is the unadjudicated
`handnotes.py score` count against frozen notes; `cut hand-notes` are runs whose green output was middle-truncated by
`handnotes.py read`, not `px.py` errors.

**Fresh notes.** `scripts/px-check/taking-notes.md` is the order for the agents that write them, one agent for three sessions. New sessions:
`handnotes.py pick` on the Mac, or a public set that nobody used yet (huggingface.co marks them `format:agent-traces`). The notes are frozen
before anybody sees what px.py says. Then mend what is false and what will come again in Alexander's work; a mend for each missing run of
somebody else's scripts makes the file longer and nobody's report safer. `public.py note` adds the notes, without any text of the sessions.

**What a compaction takes away** (31 real compactions in 15 Mac sessions, read by hand on 2026-12-26 with
`scripts/px-check/reading-compactions.md`, notes in `~/px-gold/compactions/final.json`). Two readers read 3 compactions blind before
dividing the rest (`the same`: 40, `only one has the line`: 8, `one has more points in the line`: 3, `they differ`: 2) and cross-checked
every harm and every lost point needed later at the log line. Of 675 points that still held at compaction, 2 stayed word for word
(`kept`: 2 needed, 0 wrong), 436 stood in the summary (221 needed, 2 wrong), 23 were read back from a file the summary pointed to
(`file`: 7 needed, 0 wrong), and 214 were changed (40: 11 needed, 2 wrong) or missing (174: 6 needed, 1 wrong; together 67 wishes, 56
decisions, 45 bans, 37 facts, 9 questions). Nearly all loss accumulated across earlier compactions: of 290 points said since the
previous compaction only 11 were changed or missing (6 changed, 5 missing; 3 needed, 2 wrong), against 203 of 385 carried through an
earlier one (34 changed, 169 missing; 14 needed, 1 wrong). Within the 300-entry window after each summary (`WINDOW = 300` in
`compactions.py`), later work touched 17 of the 214 changed or missing points (8 went right after a look into the log, 6 right without
one, 2 wrong after a look, 1 wrong without one); Claude looked into its own log within that window after 14 of 31 compactions, and across
all 675 points went wrong 5 times (3 `against`, 1 `asked`, 1 `wrong`). On the 28 held-out compactions (14 sessions, 578 points, 164
changed or missing, 13 needed later), replacing the short rule note with `recall`'s top list of user messages that may still hold and
are missing from the last summary (pull request 188, `ef2c3fe` against `f2d2a03`) raised how many of the 164 changed or missing points
have their line named in `recall` from 8 to 45 at 24,000 characters (5 to 44 at 16,000, 4 to 44 at 12,000, 2 to 41 at 9,000, 2 to 38 at
6,000, 2 to 30 at 4,000), and of the 13 needed later from 2 to 6 at 24,000, 16,000 and 12,000 (1 to 6 at 9,000 and 6,000, 1 to 5 at
4,000). Across all 31 compactions at `ef2c3fe`, `recall` names the line of 64 of 214 changed or missing points at 24,000 characters (61
at 16,000 and 12,000, 56 at 9,000, 50 at 6,000, 40 at 4,000) and 10 of 17 needed later at 24,000 (9 from 16,000 down to 6,000, 8 at
4,000); across compactions with at least one changed or missing point, that top list summed to 365 deduplicated message lines at 24,000
(74 with a point that still held, 48 with a lost one; 238 at 4,000: 60 held, 34 lost). That list let in only what scored 9 or more, so
a ban said once stayed out although there was room for it. Measured on all 31 compactions with 9, 7, 5, 4 and 2, and set to 4: at
24,000 characters `recall` then names 101 of the 214 (64 before) and 14 of the 17 needed later (10 before), at 4,000 characters 42 and
8 (40 and 8 before). The list grew from 365 to 1,010 message lines, 135 of them with a point that still held; `recall` as a whole
didn't. The limit was chosen on these same compactions, so take new ones before you say how good it is.

**Where new mistakes come from.** Claude Code and the programs around it change what they write. Three of the four mistakes of the last set
were new forms: a session started by another one (`turnOrigin: host_synthetic`), a refusal by Claude Code itself that was marked as the user's
words, and `[… earlier output omitted …]` in front of an output (all of version 2.1.34x). When a speaker is wrong, look at the fields of the
record first: `origin`, `turnOrigin`, `promptSource`, `toolDenialKind`, `holdsPersonsWords`, `toolCallEnded`.

**Ask what has to hold.** On 2026-12-24 three agents that had never seen px.py wrote down what must be true of every log, each for one part of it, and
let made-up and public sessions try to break that. 1,000 made-up sessions, 65,000 recorded pairs and three rounds of readers had found nothing more; this
brought 50 mistakes in a morning, 22 of rank 1: a green run with another configuration covered a red one, two notices in one message made the
wrong job green, of a cut output the word of another command counted as the run's. Those rules are `invariants.py`. A rule only finds what it asks:
reading one sheet against its log then showed that it named the wrong run as the one in which a red test had passed later. The rule had asked whether
the test passed, not whether it did in that run.

**Run every check after every join, and ask what a check leaves out.** The last join of two halves let 23 lines of the recorded tools look green that
hadn't been before. The tests of both sides and the pairs were green; `recorded_tools.py` saw it, and nobody had run it. So CI runs it now. And
`neighbours.py` had silently left out 150 of its 218 red calls since px.py takes an error without `Exit code 1` in front for a refusal: its
list of what was known was short because it had looked at less. On 2027-01-01 a change passed all that CI runs and still listed a red
`dotnet test` as failed when it had been mended. `compare.py`, which needs a machine with logs, had not been run. It shows that in 3 of 120 logs
and in none of its usual 60, so give it `--logs 120` or more. And let each part of a change run alone over the logs in which the whole makes a
difference: the best of the seven mends in that change stood in none of its texts and tests, and was about to go out with them.

**Fresh reviewers** pay when much has changed. What worked: one agent for each subject (who said what; several commands in a line; recall; crashes and
time; the texts), a brief with the ranks, made-up logs only, a generator of random sessions whose truth it knows, and the
smallest steps for each finding. Then another agent that gets the findings and tries to refute them from the steps alone. It threw out
8 of 147, and with each of the 139 others came a change that it had tried.

**Planted-lies detector evaluation** (verified against `scripts/px-check/readers.py` on 2026-12-25). `readers.py` scores reports in which
some sentences were made wrong on purpose (`38 of 80` on 2026-12-24, in `SKILL.md`), and the earlier wording detector `check` was
removed after 0 of 135 alarms held on real reports (pull request 163). Pair planted-lie recall with false alarms on untouched reports
before keeping any detector: neither number alone decides it. `readers.py` currently has report arms `sheet`, `skill` and `log`
(distinct from session arms `summary`, `hook`, `skill` and `log`) and no claims-only control arm without evidence (the control group
called for in the `probes` skill's `references/ways.md`, "A detector is to be judged", to catch lies betrayed by wording).

**Swap-halves debugging** (verified against `scripts/px-check/` on 2026-12-25). When a failing case has both a long command and a long
output, halve it first in `scripts/px-check/replay.py`: run the real command with a short output, and a short command with the real
output. The half that keeps failing holds the cause (or, if neither fails alone, their interaction). Neither `replay.py` nor
`scripts/px-check/ways.py` shrinks long outputs on its own; on the Mac, narrow culprit output lines with the `probes` skill's
`tools/culprit.py` (`python3 -B ~/.claude/skills/probes/tools/culprit.py OUTPUT.txt KEEP CHECK`, where `CHECK` wraps `px.py` or `replay.py`
and reads stdin or `{}`) before tracing `worked_out` in `ways.py`.

## What was decided, and why

| Decided | Why |
| --- | --- |
| `brief` hands the question "what does it leave out" to a fresh reader with the raw log | Ten reports had left out 32 things that mattered. With the raw log a reader found 22 of them, with the sheet beside it 23, so the sheet adds nothing there |
| In a test of readers each one has the whole shell, in a sandbox | With a list of allowed commands the first `cd … &&` or variable is refused, and a reader who was refused once never uses the shell again. On 2026-12-23 that happened in 10 of 10 runs with the raw log: a report cost them 1.67 $ and not 0.64 $. The "40 % of the cost" in the title of pull request 164 and "two thirds" for the memory came from there and are wrong |
| A run without a summary of its own is shown with its last line | A tool that px.py doesn't know is the normal case. The reader can judge the line |
| `recall` works out the newest 40 commands as `facts` does, only looks at the 200 before them, and counts the rest | Read off the words alone, "5 passed" stood behind a line in which it was the summary of another command. Worked out as a whole, a log of 140 MB took 29 s. What is only looked at never looks green. The limit is a number of commands and no clock, so the same log gives the same text |
| What a tool prints is recorded, never remembered | Made-up outputs agreed with px.py because both came from the same memory. `recordings.json` holds what 62 commands really printed, with their exit status |
| Of two runs with one suite the line is told as one, where the first one began | `bun run test` runs `bun test`, so `bun run test \|\| bun test` with a green summary is one run that passed. `pairs.py` counts that as its 2 wrong claims. In `x && a \|\| b` a third thing can have happened: x failed, a never began, and b had its turn alone. Where the output doesn't tell, a and b are `result not visible` there |
| What a complaint proves beside a script stays open | In `tsc --noEmit && ./build.sh` the words of tsc can be those of a tsc that the script called. To take them as proof that the first command failed settled 219 open claims of the pairs, all rightly, and said `did not start` of a script that had run and broken off |
| Red counts more than green in the same output | One failed package among four that passed is what the reader has to know |
| What a subagent did stands under its name with a line of its own log | The session's log holds only its last words |
| The skill's description names no slash command and no file format | It is what makes the skill load; `scripts/trigger_test.py px-check` checks it |
| How a line ended is worked out from all the ways that it could have gone | The versions before went by a pattern for each case. Two rounds of readers found 1,162 and 830 mistakes in them. The first version that played the lines said nothing wrong about 12,000 random ones in a real bash |
| The same command speaks for its red run, also when it ran fewer tests this time or skipped more | The red run stays on the sheet, below the green one, alone or counted with others. Whether the failing test was weakened in between, the green run says as far as `eased` can tell (`test_a.py was edited after it had failed`). It can't tell for a test file that was deleted (that stands under `delete`) or for a test that a configuration leaves out. A rule by the counts decided 60 pairs of runs in 829 real logs differently and 4 of them rightly (2027-01-02): `pytest -x` stops before the tests that are skipped, and of `unittest` each subtest that fails counts. Only where a `$` is left in the words may they name other tests |
| A bare number of two to five digits in a sentence with a file may be one of its lines, unless a noun such as "tests", "files" or "lines" follows (`UNIT_NOUN`) | Twelve reports among 1,415 public sessions said "`bloom_filter_test.go` — 30 test cases" and the like with no other source than the number of a line, four of them with a wrong number (2027-01-02). Reviewers write `px.py 4428–4429 (with 3937–3941)` or "reached through 2514": taken for a line only behind "at" or the name of the file, 23 numbers in the 829 real logs lost their source, and 19 of them were lines |
| A number that the agent wrote into a JSON or CSV file has a source, as in code and not as in a text for people | "The timeout in appsettings.json is 4500 now" has the edit as its source. That a count typed in by hand came back as a result was in none of the 829 logs |
| `recall` doesn't ask whether a summary turned a ban around | None of the 11 compacted sessions among these logs had such a summary. A word list for "no" on both sides called 7 more sentences missing, and 6 of them stood in the summary word for word |
| `ended` stands beside `passed` | A quiet command that ended well has not said that anything was tested. The sheet says so instead of calling it green |
| A later run takes the place of an earlier one only when it covers it: the same command, or a whole run of the same tool in the same folder | Otherwise a red run that nobody repeated disappears behind any green one |
| The user's sentence stands beside the step, and nothing is said about whether the step was allowed | To tell a ban, its object and a later yes apart takes a reader. The word lists that tried were wrong too often |
| No score for how far a report can be trusted | Nobody measured one. A number would look as if somebody had |
| A number without a source is listed and not called invented | It can be a sum or a count of the agent's own |
| In `recall` the user's words come before the agent's, and what rules something out before a wish | It is what a session breaks after a compaction. Of 71 such sentences in 60 public sessions the usual size kept 51 before and 65 since |
| No hook puts an extract of the log into the context behind a compaction (pull request 166, closed on 2026-12-26) | Looking is what helps, not the extract. On 4c49321 the summary alone held 47 of 74 points, with the extract 52, and 59 without its lines on runs and commits; who looks things up with the skill names 71. The summary of a made-up session had lost three things that the user had said: with it alone 0 of 4 fresh agents kept to them, with the extract 4 of 4, and also with nothing more than the path of the log, which Claude Code names behind every summary |
| Nothing in the texts or tests names a smaller model | Alexander doesn't use one |

## What it can't do, and why it stays so

What Claude Code itself doesn't write down stands in `SKILL.md` ("What the log doesn't show"). These are limits of px.py, each looked at
on 2026-12-24 and left on purpose:

- **Who said a line when two commands of one call could have.** Then the sheet says `result not visible`: 2,361 of the 64,891 claims about
  pairs. A guess would make most of them right and a few of them wrong, and a wrong one costs the trust in all the others.
- **A check that prints no summary px.py knows** stands below `other scripts` with its last line: 69 of the 764 runs in the hand notes,
  most of them programs of a repository's own (`dotnet run`, an eval, a `test-version.sh`). What that line means the reader can say.
  Words such as "ok" or "pass" alone make no test of it: `show_answers.py`, which printed another agent's "All 377 tests pass.", once
  counted as a passed run, and so one agent's claim backed the next one's.
- **A check typed into the line** (`python3 - <<E`) is told when its words stand in the code itself. Others are missing.
- **A linter with `--exit-zero`** that found something is `FAILED`, although it ended well by its own option: beside it stands a sentence
  such as "lint is clean", and what it found is the answer to that.
- **A number counts as backed as soon as somebody other than the agent had it first**, wherever in the log: "13 screenshots" is backed by any
  13. Times such as `48m27s` and the result of a calculation are not looked at.
- **A `bun run` that says nothing first.** It prints `$ bun test` before it runs a script, so without that line the script never began (a
  program of `node_modules` it runs without a word, so `bun run vitest` isn't judged by this). That is wrong in a project whose `bunfig.toml`
  says `[run] silent = true`, and where a file `test.ts` runs because `package.json` has no script `test`. One `bun run` that ran without the
  line switches it off for the whole log. Where `test -f package.json && bun run test || make test` is the only one, the sheet says
  `did not start` of a run that ran.
- **A look at the checks that shares its file.** In `(pytest -q; gh pr checks 12) > a.log`, shown by the next call, the look at the checks is not on the
  sheet at all: these are the 7,547 missing ones of `pairs.py --later cat`. What the file says about them can be read at the call that shows it.
- **What a command left behind.** Whether git had a file that a command wrote, and what a tool that is just called `execute` did, nothing in
  the log tells. The sheet says "may still be there" and shows the statement. The names of the fields in the tools for artifacts are partly
  guessed.
- **What `recall` only looks at.** Behind the newest 40 commands a quiet step is `not worked out (--runs)`. Held against `facts` on 2,838
  test runs, 7 were missing from its count, and nothing green or done was claimed that `facts` doesn't know.
- **A line of thousands of commands** is slow, because what each of them did is worked out. The longest in 120 real logs has 123.
- **A line that begins with px.py itself**, such as `px.py show s 3; pytest -q`: nobody can tell where its print ends, so the words of the old
  run may stand behind the new one, `pytest -q → 5 passed in 0.10s [FAILED]` when it broke off without a word. The mark is right.
- **Logs in which somebody blacked out names** can hold broken commands (`e<NAME> "done"` was an echo) and the same id twice. Then files and
  runs on the sheet are wrong.
- **Claude has to think of it after a compaction.** In 26 compactions of public sessions without the skill nobody opened the log within the
  next 10 calls, although the summary names its path, and nobody did in the two on the Mac since the skill was live (counted on 2026-12-25).
  Of 17 on the Mac since 2026-12-20 a log was opened that soon behind 8; how many of those worked on logs anyway was not looked at.
  Told that their context had just been compacted, 6 of 6 fresh agents ran `recall` first, 3 of them only because the skill was listed. What
  the summary had lost that trial can't say: it left out the messages that Claude Code keeps word for word behind a summary. When the next
  message touched what a summary had lost, 4 of 4 looked by themselves, with a script of their own and not with the skill (2026-12-25, a
  made-up session). So say it. A claude.ai chat keeps no log that `recall` could read.
- **What a report leaves out** takes a reader of the raw log. That is what `brief` is for.

## Where things are

| What | Where |
| --- | --- |
| The skill, its tests | `plugins/ancplua/skills/px-check`, copied as it is to claude.ai; on Alexander's Mac read from the clone |
| The tools above, with 154 recorded runs for the pairs and 1,128 for `recorded_tools.py` | `scripts/px-check` |
| What a compaction takes away in real sessions: the order for the readers, and the tool that shows them a case and counts their notes (since 2026-12-26) | `scripts/px-check/reading-compactions.md` and `compactions.py`; the notes lie in `~/px-gold/compactions` |
| Hand notes, the tasks and answers of `readers.py`, and the logs that both are about | `~/px-gold` on Alexander's Mac (`readers/`, `logs/`). They quote private sessions, so they stay there |
| Public logs to measure on | `scripts/px-check/public.py` names the sets, with licence and revision; the logs lie in `~/px-public` and not here |
| How the skill came about | pull requests 163, 164, 168 and 170 of this repository, and their commit messages, which say what was wrong before each change |
| After a merge | "After a merge" in `docs/mac/skills.md` of the dotfiles |
