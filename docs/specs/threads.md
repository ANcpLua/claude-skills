---
type: spec
status: draft
date: "2026-12-14"
---

# threads: the plugin an orchestrator uses to run its threads

## Goal

An orchestrator on Alexander's Mac starts threads (Claude Code or Neon sessions that build), hands each a
work order, gets every report back by mail, and disposes of each thread so that nothing is left behind. The
parts for this exist today in five places, and each orchestrator so far rebuilt its own launcher in a
scratch folder (`launch.zsh` and `launch-arm.sh` on 2026-12-11, `worker` on 2026-12-14). `threads` puts them
in one plugin that the next orchestrator loads instead of rebuilding.

Decided with Alexander on 2026-12-14 in the session `orchestrator1` (Opus 5.5). This file is also the
onboarding for the orchestrator that builds it: read "Before you start" first.

## Before you start

You orchestrate; threads build. Alexander starts every orchestrator themself (four to six a day); no agent
starts one. Your hands touch the report path and this design; everything settled goes to threads as a work
order.

How Alexander works with an orchestrator, as they said it on 2026-12-14:

- A message from them in chat asks for an answer, not for work. "What does your tool do and how do you keep
  it for the next orchestrator?" checks whether you left a rushed one-off behind.
- There is no deadline. Slow down, answer briefly, and wait when they say they are reading.
- Persist before you build: a tool is done when it is committed, tested, deployed and named where the next
  orchestrator reads. A script in a scratch or state folder is lost work.
- Evidence beats agreement. When they push back, check whether they are right; do not rewrite until
  they are pleased, and do not keep a claim you have not measured.
- A design stays a mind map until it is settled (the doc linked under Sources). Do not polish it.
- Keep a 1:1 log of what you change, with the command that reverts it, when they ask for one.

Traps this design comes out of, each seen on 2026-12-14:

- Polling `agent-mail wait` for announced mail holds your turn open; end the turn, and the Stop hook's
  waiter wakes you.
- A question to Alexander needs its tag (`Wall:`, `Rule:`, `Asked:`) or agent-aspects stops it once.
- A number is measured before it is reported (a byte budget was claimed to fit and was 16 bytes over).
- An author is no reviewer of its own text: dotfiles `07baa2b` put an unasked rule into CLAUDE.md that
  stood 166 hours, because the orchestrator that wrote it was also its second reader.
- This repository is public: a transcript fixture is redacted before it lands (a Mac user name was).
- Rarely read is not useless: `doc-reads` counts reads on this Mac only.

## Two kinds of agents

The plugin defines two kinds of agents, and the difference decides how each one reports.

| | Subagent | Thread |
| --- | --- | --- |
| Defined in | `agents/<role>.md` of the plugin (Claude Code's agent format) | a work order the `threads` script hands to a new session |
| Runs | inside the orchestrator's session (the Agent tool) | in its own session, a window in the tmux server `threads` |
| Harness | Claude only | Claude Code or agy (Neon) |
| Address | none; it shares its parent's mailbox | its own agent-mail address |
| Reports by | its final message, returned to the parent | mail to its `Report to:` chat, tracked in the roster (`reportTo`, `reported`) and reminded once by the Stop hook |
| Use for | short or narrow work whose result the orchestrator needs in context | building, long or parallel work, anything Neon does |

A thread runs in one of two modes: one-shot (`claude -p`, `agy -p`: one order, one report, then it exits)
or interactive (a named session that joins agent-mail and takes several orders). One-shot works today;
interactive is a later step.

A role (writer, reviewer, evaluator) is a prompt in `skills/threads/roles/<role>.md`. A subagent's
`agents/<role>.md` is a thin wrapper that points to that prompt, and a thread's work order quotes it, so one
role has one text for both kinds. A role names the work, not a rank (Delegation, point 3).

## Lifecycle of a thread

1. Start: name, harness (Claude or Neon), model and effort, folder, work order. The order gets a line
   `Worker: <name>`, which tools that read transcripts (doc-reads) use to skip the session, and a line
   `Report to: @<orchestrator>` when it has none. A line on the task's Vitals list says what runs and how to
   see that it finished.
2. Work: the thread runs in its tmux window with a clean environment (only `HOME`, `USER`, `LOGNAME`,
   `SHELL`, `TERM`, `LANG`, `PATH`, `TMPDIR`), so it runs on the sign-in under its own identity, not the
   orchestrator's. The window starts through zsh, which reads `~/.zshenv` again and so keeps
   `CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS=1`; without it a Claude thread stops at an `rm`
   over a variable or glob. Tested 2026-12-14: `env -i` with `zsh -c` keeps the variable, with `sh -c` it
   is gone. `threads` passes it explicitly to Claude threads, so the launch path doesn't matter.
3. Report: the report arrives in the orchestrator's inbox by agent-mail. `threads ls` shows which work
   orders still owe one.
4. Dispose: the thread is stopped gently first (an interrupt, a short wait) so `heavy` slots and child
   processes are released, then its tmux window ends, the Vitals line is ticked, and its scratch files and
   disposable agy chats are removed with `agy conversations clean --yes <id>` once the agy process has
   exited, as `fleet.py finish` does for tgc. A sweep finds threads whose
   orchestrator is gone and disposes of them the same way.

## What exists, and whether it moves

| Part | Where it is (2026-12-14) | Tests | Decision |
| --- | --- | --- | --- |
| agent-mail: mail, work orders, `Report to:`, Stop reminder, relay bridge | dotfiles `src/skills/agent-messaging/mail.py` | dotfiles gate | stays; `threads` calls the `agent-mail` CLI |
| A Neon's `Report to:` read from its prompt | dotfiles `dfc33b5` | 4 tests | done; Claude and Neon threads are tracked alike |
| Vitals checklists | vitals repository, `vitals checklist` CLI | vitals' own | stays; `threads` calls the CLI |
| Thread launcher draft (`start`, `ls`, `peek`, `stop`) | `~/Downloads/second-opinion/nomercy/worker-draft.py` | none, never run | moves in as `scripts/threads`, with tests |
| tmux fleet for tgc | this repository, `plugins/ancplua/skills/tgc/fleet.py` | `tgc/verify.py` | stays in tgc; later uses the `threads` core |
| Read coverage of instructions, `doc-reads` | dotfiles `home/dot_local/bin/executable_doc-reads` | 5 tests | moves in; skips sessions with a `Worker:` line |
| CLAUDE.md A/B harness | dotfiles `evals/claude_md_ab.py` | none (spends usage) | open |
| Pre-push review of CLAUDE.md edits | dotfiles `githooks/` | 6 tests | stays with the file it reviews |
| Eval runners (`ab_eval.py`, `trigger_test.py`, `tgc_eval.py`) | this repository, `scripts/` | `scripts/tests` | stay; learn the second plugin |

## Distribution

`threads` lives in this repository as `plugins/threads`, beside `ancplua`, and travels the same way: a merged
pull request, the claude.ai account copy within seconds, the clone on the Mac pulled at once, Gemini Web
replaced through `gemini-web-skill-sync` for the skills that belong there.

- Until the first slice works, `plugins/threads` is not listed in `.claude-plugin/marketplace.json` and
  `link-skills` does not link it, so nothing loads it.
- `check_skills.py`, `export_gemini_web.py`, `check_sync.py`, `trigger_test.py` and `link-skills` name
  `plugins/ancplua` today and have to learn `plugins/threads`.
- Alexander chose this repository on 2026-12-14, against a proposal to keep the Mac-only code in the
  dotfiles so that claude.ai stays clean: one repository keeps one review and sync path, and `ancplua`
  already carries Mac-only skills (tgc, competitive-review) that do nothing elsewhere.
- The "1 notice" claude.ai shows after a merge that changes scripts asks for nothing (dotfiles
  `docs/mac/skills.md`, seen 2026-12-09); `ancplua` already ships 17 scripts. It is no reason to keep
  `threads` out of this repository.
- Once `threads` ships agents or hooks, Claude Code loads it as a plugin; its skill is then not also
  linked into `~/.claude/skills`, because two copies of one skill break `check_sync.py`'s no-duplicates
  check. agy gets the skill through `~/.gemini/config/skills`.
- A merge that adds commands, agents or hooks is told to Alexander with a restart, because those load at
  start.
- Gemini Web gets only skills that work without the Mac. The thread skill needs tmux, agy and agent-mail, so
  it stays out of the export; agy reads the clone directly.

## Open decisions

- Mods: a hook module could count reads live instead of from transcripts and draw a status line. Check the
  Mods API on the installed Claude Code first (`claude --version`; 2.1.347 was installed on 2026-12-14, the
  session that wrote this ran 2.1.346). Logic stays in `scripts/`, because Neon cannot run a Mod.
- Interactive threads: a named session that joins agent-mail (`agent-mail join`), a `--wait` until it is
  reachable, and free names taken from both the tmux windows and the roster, so two threads started at once
  do not take the same name. Interactive agy hangs on the folder trust prompt unless the folder is an exact
  entry of `trustedWorkspaces` in `~/.gemini/antigravity-cli/settings.json` (reported for agy 1.5.30; check
  before relying on it). Name allocation runs under a lock (`lockf` on a file in
  `~/.local/state/threads/`) over the live tmux windows and the agent-mail addresses, not over Vitals
  lists, which keep finished work forever. Names only count up within a day: agent-mail keeps an ended
  chat's address for 24 hours (`references/addresses.md` of agent-messaging), so a reused name would make
  `agent-mail send` ambiguous. Threads stay detached by default; `threads attach` shows them.
- Where `doc-reads` and the A/B harness end up, and the cleanup that runs every 100 sessions (Sources).

## First slice

Done when an orchestrator can run this and nothing is left behind:

1. `plugins/threads` with `.claude-plugin/plugin.json`, `skills/threads/SKILL.md` and `scripts/threads`
   (from the draft), with unit tests for the parts that build commands and read the roster.
2. `threads start <name> [--neon]` with an order on stdin; `threads ls`; `threads peek <name>`;
   `threads dispose <name> | --all`.
3. The check: one Claude and one Neon one-shot thread get an order that does not ask for a report. Both
   reports reach the orchestrator through the Stop reminder, `threads ls` shows both as reported, and
   `threads dispose --all` leaves no tmux window, no scratch file and no test chat outside the Trash.
4. Then `marketplace.json` lists `threads`, `link-skills` links it, the checks above learn it, and Alexander
   hears about the restart.

## Sources

- The mind map of 2026-12-14 (private claude.ai doc): https://claude.ai/artifact/Tpk1jZNwsWe5JuXKw8y7mT
- The report path test of 2026-12-14: a Claude worker was tracked by its `Report to:` line, a Neon worker
  was not until dotfiles `dfc33b5`.
- How `07baa2b` got through: the orchestrator's and the writer's transcripts of 2026-12-05, traced on
  2026-12-14 (the orchestrator wrote the line into the writer's work order and read the commit itself).
