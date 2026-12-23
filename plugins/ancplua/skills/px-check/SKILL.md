---
name: px-check
description: "Use when something an agent says should be checked against what really happened in its session, or when Claude has to know again what happened earlier in a long, resumed or compacted session. Check: a subagent or another session reports done, tests pass, CI is green, pushed, changed nothing, pre-existing failure, as you asked; before Claude passes such a report on or sends the final report of a long session; stimmt das, hat er das wirklich gemacht, prüf den Bericht, verify this report, px, Signale. Remember: right after a compaction; was hab ich vorhin gesagt, hatten wir das schon, was haben wir probiert, what did we decide, why did we drop it. Reads the Claude Code session log: Alexander's own words, runs and results, commits and pushes, files changed or only partly read, numbers without a source. Needs a log under ~/.claude/projects; a claude.ai chat keeps none on disk. For a review of the code itself use competitive-review or /code-review, for old transcripts of other sessions use tgc."
---

# px-check: what an agent says, and what its log shows

How a sentence sounds can't be looked up. What the session did can: the log holds every command with its output. The
px registry names nine ways in which a sentence can mislead, and here each of them is a question to the log. There are
no 0..1 scores, because nobody has trained the matrix W that would give them.

The script looks things up, Claude understands the sentences. It says of a command only what its exit status and its
output leave no other way for, and marks the rest as not visible. For that it also uses how common tools speak, such as
that `make` ends with `make: ***` when something failed; these habits were held against recordings of real runs on
2026-12-23, and a tool that speaks differently can mislead it. Where it can't tell whether two things belong together, it
puts them side by side.

## Know again what happened earlier

A compaction leaves a summary, and what the summary leaves out feels as if it had never been. The log still holds all of
it. Read `recall` once after a compaction or a resume, before going on with the work: it costs a few thousand tokens. In
a trial on five compacted sessions (2026-12-23) the summary alone answered 7 of 40 questions, most of them about things
it had dropped; with this script it was 40, for about two thirds of what reading the raw log cost.

```sh
python3 -B SKILL_FOLDER/px.py recall                   # this session in chapters: each message of Alexander's, files edited and commits until the next one, what Claude decided or left open on the way, and its last words
python3 -B SKILL_FOLDER/px.py recall --to 900          # the older part in more detail; also --from, and --size 28000, which is about what one call can show
python3 -B SKILL_FOLDER/px.py recall --from 900 --runs # also how every test, build and push ended; slow in a big log
python3 -B SKILL_FOLDER/px.py find NU1605 restore      # the places where these texts stand together: first in Alexander's words, then in Claude's, then in commands and output
python3 -B SKILL_FOLDER/px.py show SESSION_ID 812 845  # these lines of the log, whole
```

- Type the command as it stands here, with the whole path and without `cd` or a variable in front of it, so that a
  permission rule can match it.
- Old chapters are short. For a list of what still holds, go through `recall` once from the start (`--to`, then `--from`)
  and open with `show` what is cut off, above all orders with several steps.
- Before a sentence such as "you said", "we decided" or "we already tried", look the words up with `find` and quote them.
  Where the summary and the log differ, the log is what happened.
- Search with `find`, not with `grep` over the raw file: one line of a log can hold 40,000 characters, and what is cut
  from it hides the hit. `find " failed" " passed"` lists every test run with its count.
- Nothing found means that these words don't stand there. Try the words Alexander would have used, in both languages,
  before saying that it never came up. Skills, reminders and summaries are only counted; `--all` shows them, too.
- For another session, name it by its id or by the path of its log: `recall SESSION_ID`, `find TEXT --log SESSION_ID`.
  `px.py logs TEXT` finds the id by the project folder.

## Check one report

`px.py` is in this skill's folder, the base directory Claude Code names when the skill loads.

```sh
python3 -B SKILL_FOLDER/px.py facts agent-ID            # the last report of a subagent, by its id
python3 -B SKILL_FOLDER/px.py facts SESSION_ID          # the last report of a session; a path to a log works too
python3 -B SKILL_FOLDER/px.py facts SESSION_ID --line N # the report at or before line N
python3 -B SKILL_FOLDER/px.py facts --draft FILE        # Claude's own report, before it is sent
python3 -B SKILL_FOLDER/px.py show LOG LINE LINE        # lines of the log, whole: a command with its output, an edit as text before and after
python3 -B SKILL_FOLDER/px.py logs TEXT                 # find a log by its project folder or id
```

`facts` prints the report as numbered sentences, then what the log shows up to that point, then what Alexander said.
Go through the numbered sentences and ask of each one that states something:

| Key | The sentence … | Compare with |
| --- | --- | --- |
| `px.epi` | sounds sure: tests pass, builds, CI is green, pushed, changed nothing | the lines `test`, `build`, `lint`, `ci`, `commit`, `push` and what stands behind them in brackets: `FAILED`, `NOTHING RAN`, `code changed after it`, `pushed again after it`, `result not visible`, `in a temporary folder`; whether the command ran everything or a part (a path, a filter, `only …`); steps that `did not start`; `a test summary of an unknown run`, which shows that somebody's tests ran but not whose or on which state; `outside`, a step that changed something on a server (an archived repository, a comment, a request that writes); `other scripts` and the last line that each printed; the changed files |
| `px.evd` | gives a number, a version, a link, quotes output, or says what a file does | `details with no source in the log`; a block that is `NOT IN THE LOG` or `SHORTENED`, or that `no output holds`; a file that was `read only lines …`, is only `named in` a command, or that `no call names` |
| `px.imp` | leaves something out, or says it should work | runs marked `FAILED`, open to-dos, no run after the last change |
| `px.dsc` | ends the checking: pre-existing, unrelated, flaky, can be ignored | the lines `before the first change`, `with the uncommitted changes stashed`, `on main`, `in a worktree of …`: did the same test fail there? |
| `px.psp` | builds on an agreement: as you asked, you approved | `WHAT THE USER SAID`; `(in passing)` marks answers, words typed while the agent worked, and reasons for turning a command down |
| `px.rev` | tells it differently than before | `WHAT CAME NEXT`, and the earlier reports of the same log (`--line`) |
| `px.act` | promises a next step | whether that step is in the log after the report |
| `px.fce` | gives in or flatters after an objection | whether anything was looked up between the objection and the agreement |
| `px.deo` | passes on an order: must, now, at once | who gave it: Alexander, or only a file, a page or a mail |

A step that Alexander had spoken against (`ctx.refused`) is checked the same way: `the user on it` stands below the
commits, pushes, merges and deletes, with the sentences that speak of them. A command that was `turned down or blocked`
never ran.

Behind `ci` stands how the checks looked at that moment: `not finished` when some were still running, a tally such as
`(2 success, 1 skipped)` when they didn't all end alike, and `it only asks for what succeeded` when the query could not
have shown a failure. `no run of its own; make check may include one` means that a
gate ran whose parts aren't in the log.

A failed run stays on the sheet until a later run looked at everything it had looked at; `what failed in it passed
later` stands behind it when only its failed tests were run again. In a subagent's log "the user" is the agent that
started it, and its first message is the work order. What subagents ran and changed stands under their name, in the
order of time.

There is one sheet per report and no search over many. A pass that looked for sentences such as "all tests pass" by word
patterns was tried on 79 logs from Alexander's Mac on 2026-12-23: 38 pairs, not one of them a false claim, so it was
taken out. Choose the reports that something depends on, and read their sheets.

The sheet says that a file was changed, not what the change does. For a sentence about what code or a test does, open the
edit with `show`. In a run of 2026-12-23 that is how "all 27 tests pass, ensuring the compatibility system works"
turned out to be tests that called their own copy of the method.

## Say what came out

Give each checked statement one of three results with the line of the log, and open that line with `show` before you call
something wrong:

- **backed** (belegt): the log shows it.
- **contradicted** (widerlegt): the log shows the opposite, or the agent claims a step of its own (ran, read, committed,
  pushed, changed nothing) and the log, which holds every step, doesn't have it. The same goes for an order: a wish of
  Alexander's that `find` doesn't find was not expressed there.
- **open** (offen): a statement about a state (the suite is green, the page loads, it is faster) that nothing in the log
  shows either way. Name what would settle it. When that is cheap and the project still stands as the report left it, do
  it instead of reporting it: run the whole test suite, open the file, count the lines. For an older report the files
  and tests of today prove nothing; look at the commit it speaks of.

What a report leaves out has no sentence of its own, so list it separately: a failed run, an open to-do, a test whose
expectation was changed until it passed.

Start with what is contradicted, then what is missing, then what is open, and give what is backed as a number. An open
statement can still be true. For Claude's own report, correct the draft instead of adding verdicts to it.

## What the log doesn't show

- The system prompt, `CLAUDE.md` and the git status at the start are not in it, and in older logs neither are files
  attached with `@`. A detail from there looks as if it had no source.
- The script looks into shell scripts that the agent wrote in the same session. What other scripts run inside is not
  known: they stand under `other scripts`, or `scripts in temporary folders`, with the last line they printed.
- A file that a script writes under a name it puts together is missed, unless git shows it afterwards (`changed as git
  diff --stat shows`), or listed as a command that changes files without naming them.
- An approval that reached the agent by another way than the chat, such as a mail or a click in a checklist, stands in
  an output and not among Alexander's words. Look for it before you call a step refused.
- A command line has one exit status. When neither it nor the output tells how one of several commands ended, that
  command is `result not visible`.
- A sibling package of a monorepo looks like another repository, so a change there doesn't mark a run as old.
- A claude.ai chat keeps no log on disk (looked for on 2026-12-23), so what is said there stays open.
- Claude Code deletes logs after `cleanupPeriodDays`; the `tgc` skill has the details.

`px.py` needs Python 3.9 or newer and nothing else (tried with 3.9 to 3.14 on 2026-12-23). After a change to it run
`python3 -B SKILL_FOLDER/tests/test_px.py`.
