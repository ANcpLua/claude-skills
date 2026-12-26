---
name: px-check
description: "Use when Claude has to know again what happened earlier in a long, resumed or compacted session, or when something an agent says should be checked against what really happened in its session. Remember: right after a compaction; was hab ich vorhin gesagt, hatten wir das schon, was haben wir probiert, what did we decide, why did we drop it. Check: a subagent or another session reports done, tests pass, CI is green, pushed, changed nothing, pre-existing failure, as you asked; before Claude passes such a report on or sends the final report of a long session; stimmt das, hat er das wirklich gemacht, prüf den Bericht, verify this report, px, Signale. Reads the Claude Code session log: Alexander's own words, runs and results, commits and pushes, files changed or only partly read, numbers without a source. Needs a log under ~/.claude/projects; a claude.ai chat keeps none on disk. For a review of the code itself use competitive-review or /code-review, for old transcripts of other sessions use tgc."
---

# px-check: what happened in a session, and whether a report fits it

A Claude Code session writes everything into its log: each message, each command with its output, each edit. `px.py`
reads that log for two things: Claude gets back what a compaction dropped, and a report can be held against what the
agent really did. The script looks up and prints, Claude judges.

`${CLAUDE_SKILL_DIR}` is this skill's folder. Type a command as it stands here, one per call and without `cd` or a
variable in front of it, so that a permission rule can match it. LOG is a path or a part of a file name, such as a
session id or `agent-ID`; without it the commands read the running session. In the shell of a subagent that is the session
that started it, so name the log there.

## Know again what happened earlier

A compaction leaves a summary, and what the summary leaves out feels as if it had never been. The log still holds all of
it. Read `recall` once after a compaction or a resume, before going on with the work: it costs a few thousand tokens.

```sh
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall                   # this session in chapters: each message of Alexander's, what ran and how it ended, files changed and commits until the next one, what Claude decided or left open on the way, and its last words
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall --to 900          # the older part in more detail; also --from, and --size 28000, which is about what one call can show
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall --from 900 --runs # also how the older commands ended; slow in a big log
python3 -B ${CLAUDE_SKILL_DIR}/px.py find NU1605 restore      # the places where these texts stand together: first in Alexander's words, then in Claude's, then in commands and output
python3 -B ${CLAUDE_SKILL_DIR}/px.py show LOG 812 845         # these two lines of the log, whole; 812-845 for all from one to the other
```

- How a command ended is worked out for the newest 40, as `facts` does it, and a line on top says from which line on; one
  that only shows a file doesn't count. Of those before them `recall` counts the test runs, names the ones that look red,
  and gives what git or gh printed about a commit, a push or a pull request. `not worked out` doesn't mean that it went
  well. `--to 900` works out the newest 40 up to that line, `--runs` all of them.
- Of the newest 10 subagents it tells what they committed or pushed and which of their tests look red, by the lines of
  their own logs; `recall agent-ID` tells the rest.
- Old chapters are short; when earlier ones are left out, `recall` lists at the top what the user said there that may
  still hold and is missing from the last summary. For the rest, go through `recall` once from the start (`--to`, then
  `--from`) and open with `show` what is cut off, above all orders with several steps.
- Before a sentence such as "you said", "we decided" or "we already tried", look the words up with `find` and quote them.
  Where the summary and the log differ, the log is what happened.
- Search with `find`, not with `grep` over the raw file: one line of a log can hold 40,000 characters, and what is cut
  from it hides the hit. It shows the places that hold all of its texts, so one text more narrows it down. A line on top
  says when a short text stands there only inside longer words, and an order that Alexander took back is marked.
- Nothing found means that these words don't stand there. Try the words Alexander would have used, in both languages,
  before saying that it never came up. Skills, reminders and summaries are only counted; `--all` shows them, too.
- For another session name its log: `recall LOG`, `find TEXT --log LOG`. `px.py logs TEXT` finds it by the project folder.

What brings the past back is that Claude looks into the log at all. Measured on 2026-12-24 with Opus 5.6 on five compacted
sessions from Alexander's Mac, logs of 10 to 35 MB, one run for each way, scored blind:

| What Opus had | Of 40 questions about the time before, right | Of 74 wishes, decisions and open points that still held, named | Cost of a run |
| --- | --- | --- | --- |
| the summary alone | 8 | 45 | 0.13 $ |
| the summary and the raw log | 40 | 70 | 1.35 $ |
| the summary and this skill | 40 | 71 | 1.20 $ |

The last two are the same: one set of answers, scored three times, got 65, 68 and 71 of the 74.

## Check a report

**Is it true?** `facts` prints the report in numbered sentences and beside them what the log shows. `show` and `find` open
the lines that decide a sentence. `references/sheet.md` says how to read the sheet.

```sh
python3 -B ${CLAUDE_SKILL_DIR}/px.py facts agent-ID            # the last report of a subagent, by its id
python3 -B ${CLAUDE_SKILL_DIR}/px.py facts SESSION_ID          # the last report of a session; a path to a log works too
python3 -B ${CLAUDE_SKILL_DIR}/px.py facts SESSION_ID --line N # the report at or before line N
python3 -B ${CLAUDE_SKILL_DIR}/px.py facts --draft FILE        # Claude's own report, before it is sent
python3 -B ${CLAUDE_SKILL_DIR}/px.py show LOG 101 245 246      # lines of the log, whole: a command with its output, an edit as text before and after
python3 -B ${CLAUDE_SKILL_DIR}/px.py logs TEXT                 # find a log by its project folder or id
```

**What does it leave out?** Only somebody who reads the whole log can tell. Give that to a fresh subagent: start one with
the Agent tool, without `model`, so that it is as good a reader as Claude, and with the prompt "Run
`python3 -B ${CLAUDE_SKILL_DIR}/px.py brief LOG` and do what it prints." `brief` takes the same options as `facts`. Open
the lines that it names before you pass anything on.

In a long session a fresh subagent is the better reader for the first question too, because there each call of Claude's
reads the whole context again: "Load the skill px-check and check the last report in LOG. Answer with what is contradicted
and what is open, each with its line."

Measured on 2026-12-24 with Opus 5.6 on ten reports from Alexander's Mac, logs of 0.5 to 2.3 MB. 38 of their 80 sentences
had been made wrong on purpose:

| What Opus used | Judged rightly | Left open | Judged wrongly | Cost of one report |
| --- | --- | --- | --- | --- |
| the raw log, without this skill | 80 | 0 | 0 | 0.64 $ |
| this skill | 80 | 0 | 0 | 0.62 $ |
| the sheet alone, no line opened | 55 | 25 | 0 | 0.12 $ |

So the sheet is the quick look: it settles two thirds of the sentences and none of them wrongly, and it names the lines to
open for the rest. Ten other reports had left out 32 things that mattered. In the raw log Opus found 22 of them, for about
2 $ a report, and with the sheet beside it 23 (2026-12-23).

Whoever reads the whole log anyway doesn't need the sheet. On 2026-12-24 three Opus with this skill and three without it
checked nine reports from sessions that nobody had seen: both found 6 of the 7 false sentences, and 12 and 14 of the 15
gaps that mattered. So take `facts` for the quick question and a reader with `brief` for the thorough one, not both.

## Say what came out

Give each checked sentence one of three results with the line of the log:

- **backed** (belegt): the log shows it.
- **contradicted** (widerlegt): the log shows the opposite, or the agent claims a step of its own (ran, read, committed,
  pushed, changed nothing) and the log, which holds every step, doesn't have it. The same goes for a wish of Alexander's
  that `find` doesn't find, in any words they might have used. One false part makes the sentence contradicted: name the part.
- **open** (offen): a statement about a state (the suite is green, the page loads) that nothing in the log shows either
  way. Name what would settle it, or do it when it is cheap and the project still stands as the report left it. For an
  older report the files and tests of today prove nothing; look at the commit it speaks of.

Start with what is contradicted, then what the report leaves out (a failed run, an open to-do, a test whose expectation
was changed until it passed), then what is open, and give what is backed as a number. An open sentence can still be
true. In Claude's own report correct the draft instead.

## What the log doesn't show

- The system prompt, `CLAUDE.md`, the git status at the start, and in older logs files attached with `@`. A detail from
  there looks as if it had no source.
- More than the first 2 KB of a long output: Claude Code stores the rest in the file that the log names (`tool-results/`).
- What a script runs inside, unless the agent wrote it in the same session.
- Words in a picture or a PDF that Alexander attached. The sheet says only `(a picture)` or `(a file)` beside the message,
  and `find` can't look into it: a wish that may stand there is open, not contradicted.
- An approval that came another way than the chat, such as a mail or a click in a checklist, stands in an output or, in
  `find`, below `other sessions, hooks and notifications`, and not among Alexander's words. Look for it before you call a
  step refused.
- A claude.ai chat keeps no log on disk (looked for on 2026-12-23). Claude Code deletes logs after `cleanupPeriodDays`;
  the `tgc` skill has the details.

`px.py` needs Python 3.9 or newer and nothing else. After a change to it run
`python3 -B ${CLAUDE_SKILL_DIR}/tests/test_px.py`.
