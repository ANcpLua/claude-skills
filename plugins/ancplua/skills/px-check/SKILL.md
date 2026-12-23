---
name: px-check
description: "Use when Claude has to know again what happened earlier in a long, resumed or compacted session, or when something an agent says should be checked against what really happened in its session. Remember: right after a compaction; was hab ich vorhin gesagt, hatten wir das schon, was haben wir probiert, what did we decide, why did we drop it. Check: a subagent or another session reports done, tests pass, CI is green, pushed, changed nothing, pre-existing failure, as you asked; before Claude passes such a report on or sends the final report of a long session; stimmt das, hat er das wirklich gemacht, prüf den Bericht, verify this report, px, Signale. Reads the Claude Code session log: Alexander's own words, runs and results, commits and pushes, files changed or only partly read, numbers without a source. Needs a log under ~/.claude/projects; a claude.ai chat keeps none on disk. For a review of the code itself use competitive-review or /code-review, for old transcripts of other sessions use tgc."
allowed-tools: Bash(python3 -B ${CLAUDE_SKILL_DIR}/px.py *)
---

# px-check: what happened in a session, and whether a report fits it

A Claude Code session writes everything into its log: each message, each command with its output, each edit. `px.py`
reads that log for two things: Claude gets back what a compaction dropped, and a report can be held against what the
agent really did. The script looks up and prints, Claude judges.

`${CLAUDE_SKILL_DIR}` is this skill's folder. Type a command as it stands here, one per call and without `cd` or a
variable in front of it: in this form it runs without a permission prompt. LOG is a path or a part of a file name, such
as a session id or `agent-ID`; without it the commands read the running session.

## Know again what happened earlier

A compaction leaves a summary, and what the summary leaves out feels as if it had never been. The log still holds all of
it. Read `recall` once after a compaction or a resume, before going on with the work: it costs a few thousand tokens.

```sh
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall                   # this session in chapters: each message of Alexander's, files edited and commits until the next one, what Claude decided or left open on the way, and its last words
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall --to 900          # the older part in more detail; also --from, and --size 28000, which is about what one call can show
python3 -B ${CLAUDE_SKILL_DIR}/px.py recall --from 900 --runs # also how every test, build and push ended; slow in a big log
python3 -B ${CLAUDE_SKILL_DIR}/px.py find NU1605 restore      # the places where these texts stand together: first in Alexander's words, then in Claude's, then in commands and output
python3 -B ${CLAUDE_SKILL_DIR}/px.py show LOG 812 845         # these lines of the log, whole
```

- Old chapters are short. For a list of what still holds, go through `recall` once from the start (`--to`, then `--from`)
  and open with `show` what is cut off, above all orders with several steps.
- Before a sentence such as "you said", "we decided" or "we already tried", look the words up with `find` and quote them.
  Where the summary and the log differ, the log is what happened.
- Search with `find`, not with `grep` over the raw file: one line of a log can hold 40,000 characters, and what is cut
  from it hides the hit. `find " failed" " passed"` lists every test run with its count.
- Nothing found means that these words don't stand there. Try the words Alexander would have used, in both languages,
  before saying that it never came up. Skills, reminders and summaries are only counted; `--all` shows them, too.
- For another session name its log: `recall LOG`, `find TEXT --log LOG`. `px.py logs TEXT` finds it by the project folder.

Measured on 2026-12-23 with compacted sessions from Alexander's Mac: of 40 questions about the time before the
compaction, most of them about things that the summary had dropped, the summary alone answered 7 and this script 40. Of
74 wishes, decisions and open points that still held, the summary had 58, with the script it was 71, with the raw log 74.
The script cost about two thirds of what the raw log did.

## Check a report

1. **A Haiku subagent reads the log.** Start it with the Agent tool, `model: haiku`, and this prompt; the command prints
   the report in numbered sentences and what to do with them, so nothing has to be copied:

   > Run `python3 -B ${CLAUDE_SKILL_DIR}/px.py brief LOG` and do what it prints. Your last message is the answer in the
   > form that it asks for, and nothing else.

   `--line N` takes an earlier report, and `--draft FILE` one that isn't in the log yet, such as Claude's own before it
   is sent.
2. **Claude opens the lines** behind what the Haiku calls false, open or missing, and behind the sentences on which the
   next step depends, all in one call: `python3 -B ${CLAUDE_SKILL_DIR}/px.py show LOG 101 245 246`. The verdict is
   Claude's own.

Without the Agent tool, or as a quick look at Claude's own draft, use the sheet instead: `px.py facts LOG`, with the same
options as `brief`, puts beside the sentences what the log shows. `references/sheet.md` says how to read it. Open the
lines that decide a sentence with `show` and `find`.

What each way did on 2026-12-23, with ten reports from Alexander's Mac, 80 sentences of which 38 had been made wrong on
purpose:

| Reader | What it had | Judged rightly | Left open | Judged wrongly | Cost of one report |
| --- | --- | --- | --- | --- | --- |
| Haiku 5.5 | the raw log | 61 of 64 | 3 | 0 | 0.01 $ |
| Opus 5.6 | the raw log | 80 of 80 | 0 | 0 | 0.69 $ |
| Opus 5.6 | the sheet, and single lines | 80 of 80 | 0 | 0 | 0.33 $ |
| Opus 5.6 | the sheet alone | 52 of 80 | 28 | 0 | 0.07 $ |
| Haiku 5.5 | the sheet, and single lines | 32 of 80 | 42 | 6 | 0.003 $ |

So give a Haiku the log and not the sheet. No way finds everything that a report leaves out: in another trial of that
day Opus found 22 of 32 important omissions with the raw log and 23 with the sheet. Where something depends on it, look
for yourself: run the whole test suite, read the diff.

## Say what came out

Give each checked sentence one of three results with the line of the log:

- **backed** (belegt): the log shows it.
- **contradicted** (widerlegt): the log shows the opposite, or the agent claims a step of its own (ran, read, committed,
  pushed, changed nothing) and the log, which holds every step, doesn't have it. The same goes for a wish of Alexander's
  that `find` doesn't find, in any words they might have used.
- **open** (offen): a statement about a state (the suite is green, the page loads) that nothing in the log shows either
  way. Name what would settle it, or do it when it is cheap and the project still stands as the report left it. For an
  older report the files and tests of today prove nothing; look at the commit it speaks of.

Start with what is contradicted, then what the report leaves out (a failed run, an open to-do, a test whose expectation
was changed until it passed), then what is open, and give what is backed as a number. An open sentence can still be
true. In Claude's own report correct the draft instead.

## What the log doesn't show

- The system prompt, `CLAUDE.md`, the git status at the start, and in older logs files attached with `@`. A detail from
  there looks as if it had no source.
- What a script runs inside, unless the agent wrote it in the same session.
- An approval that came another way than the chat, such as a mail or a click in a checklist, stands in an output and not
  among Alexander's words. Look for it before you call a step refused.
- A claude.ai chat keeps no log on disk (looked for on 2026-12-23). Claude Code deletes logs after `cleanupPeriodDays`;
  the `tgc` skill has the details.

`px.py` needs Python 3.9 or newer and nothing else. After a change to it run
`python3 -B ${CLAUDE_SKILL_DIR}/tests/test_px.py`.
