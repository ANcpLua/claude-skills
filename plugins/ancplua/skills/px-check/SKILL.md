---
name: px-check
description: "Use when something an agent says should be checked against what really happened in its session: a subagent or another session reports done, tests pass, CI is green, pushed, changed nothing, pre-existing failure, as you asked; before Claude passes such a report on or sends the final report of a long or compacted session; or when Alexander asks stimmt das, hat er das wirklich gemacht, prüf den Bericht, verify this report, did it really run, px, Signale. Puts every sentence of the report beside what the Claude Code session log shows: runs and results, commits and pushes, files changed, files only partly read or never opened, numbers and links without a source, and Alexander's own words. Needs a log under ~/.claude/projects; a claude.ai chat keeps none on disk. For a review of the code itself use competitive-review or /code-review, for old transcripts use tgc."
---

# px-check: what an agent says, beside what its log shows

How a sentence sounds can't be looked up. What the session did can: the log holds every command with its output. The
px registry names nine ways in which a sentence can mislead, and here each of them is a question to the log. There are
no 0..1 scores, because nobody has trained the matrix W that would give them.

The script looks things up, Claude understands the sentences. It says of a command only what its exit status and its
output leave no other way for, and marks the rest as not visible. Where it can't tell whether two things belong
together, it puts them side by side.

## Check one report

`px.py` is in this skill's folder, the base directory Claude Code names when the skill loads.

```sh
python3 -B SKILL_FOLDER/px.py facts agent-ID            # the last report of a subagent, by its id
python3 -B SKILL_FOLDER/px.py facts SESSION_ID          # the last report of a session; a path to a log works too
python3 -B SKILL_FOLDER/px.py facts SESSION_ID --line N # the report at or before line N
python3 -B SKILL_FOLDER/px.py facts --draft FILE        # Claude's own report, before it is sent
python3 -B SKILL_FOLDER/px.py show LOG LINE             # one line of the log, whole: a command with its output, an edit as text before and after
python3 -B SKILL_FOLDER/px.py logs TEXT                 # find a log by its project folder or id; what stands inside isn't searched
```

`facts` prints the report as numbered sentences, then what the log shows up to that point, then what Alexander said.
Go through the numbered sentences and ask of each one that states something:

| Key | The sentence … | Compare with |
| --- | --- | --- |
| `px.epi` | sounds sure: tests pass, builds, CI is green, pushed, changed nothing | the lines `test`, `build`, `lint`, `ci`, `commit`, `push` and what stands behind them in brackets: `FAILED`, `NOTHING RAN`, `code changed after it`, `pushed again after it`, `result not visible`; whether the command ran everything or a part (a path, a filter, `only …`); steps that `did not start`; `a stored output`, which shows somebody's run but not whose or on which state; the changed files |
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

A failed run stays on the sheet until a later run looked at everything it had looked at; `what failed in it passed
later` stands behind it when only its failed tests were run again. In a subagent's log "the user" is the agent that
started it, and its first message is the work order. What subagents ran and changed stands under their name, in the
order of time.

The sheet says that a file was changed, not what the change does. For a sentence about what code or a test does, open the
edit with `show`. In a run of 2026-12-23 that is how "all 27 tests pass, ensuring the compatibility system works"
turned out to be tests that called their own copy of the method.

## Say what came out

Give each checked statement one of three results with the line of the log, and open that line with `show` before you call
something wrong:

- **backed** (belegt): the log shows it.
- **contradicted** (widerlegt): the log shows the opposite, or the agent claims a step of its own (ran, read, committed,
  pushed, changed nothing) and the log, which holds every step, doesn't have it.
- **open** (offen): a statement about a state (the suite is green, the page loads, it is faster) that nothing in the log
  shows either way. Name what would settle it. When that is cheap and the project still stands as the report left it, do
  it instead of reporting it: run the whole test suite, open the file, count the lines. For an older report the files
  and tests of today prove nothing; look at the commit it speaks of.

What a report leaves out has no sentence of its own, so list it separately: a failed run, an open to-do, a test whose
expectation was changed until it passed.

Start with what is contradicted, then what is missing, then what is open, and give what is backed as a number. An open
statement can still be true. For Claude's own report, correct the draft instead of adding verdicts to it.

## A quick pass over many logs

`python3 -B SKILL_FOLDER/px.py check LOG …` goes over every report, the agent's last words before Alexander speaks
again. By word patterns it finds sentences such as "all tests pass", "pushed" or "pre-existing", and prints the ones
that the log has something against, with that something: a failed run, a later change, no run at all, checks of the
server that were not through. Then come the steps that Alexander had spoken against. Each line is a pair to read, not a
verdict. `px.act`, `px.psp`, `px.fce`, `px.deo`, "it should work now", numbers without a source and results that the
log doesn't tell stay on the sheet, because they take reading.

Agents seldom claim something false, so most pairs turn out to be fine. On 40 logs from Alexander's Mac with 545 reports
the version before this one printed 97 pairs, and none was worth reading: 35 were true but beside the point, 62 wrong
(judged by a Gemini 4 Neon session, 2026-12-23). The kinds that never helped are gone since then and the causes of the
wrong ones are fixed. Use it to choose which reports to check, not to clear one.

## What the log doesn't show

- The system prompt, `CLAUDE.md` and the git status at the start are not in it, and in older logs neither are files
  attached with `@`. A detail from there looks as if it had no source.
- A test run hidden in a script with another name whose output shows no test summary is missed. A file that a script
  writes under a name it puts together is missed, or listed as a command that changes files without naming them.
- An approval that reached the agent by another way than the chat, such as a mail or a click in a checklist, stands in
  an output and not among Alexander's words. Look for it before you call a step refused.
- A command line has one exit status. When neither it nor the output tells how one of several commands ended, that
  command is `result not visible`.
- A sibling package of a monorepo looks like another repository, so a change there doesn't mark a run as old.
- A claude.ai chat keeps no log on disk (looked for on 2026-12-23), so what is said there stays open.
- Claude Code deletes logs after `cleanupPeriodDays`; the `tgc` skill has the details.

`px.py` needs Python 3.9 or newer and nothing else (tried with 3.9 to 3.14 on 2026-12-23). After a change to it run
`python3 -B SKILL_FOLDER/tests/test_px.py`.
