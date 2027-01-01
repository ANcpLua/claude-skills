---
type: spec
status: draft
date: "2026-12-14"
---

# crew: the plugin a coordinator uses to run its workers

## Goal

A coordinator on Alexander's Mac starts workers (Claude Code, Neon or Helium sessions that build), runs
headless read-only Helium XHigh documentation reviews before merging doc changes, hands each worker a
work order, gets every report back by mail, and disposes of each worker so that nothing is left behind. The
parts for this exist today in five places, and each coordinator so far rebuilt its own launcher in a
scratch folder (`launch.zsh` and `launch-arm.sh` on 2026-12-11, `worker` on 2026-12-14). `crew` puts them
in one plugin that the next coordinator loads instead of rebuilding.

Decided with Alexander on 2026-12-14 in the session `orchestrator1` (Opus 5.5). This file is also the
onboarding for the coordinator that builds it: read "Before you start" first.

## Names

| What | Name | Why |
| --- | --- | --- |
| The plugin, its CLI, its tmux socket, its state folder | `crew` (`crew …`, `tmux -L crew`, `~/.local/state/crew/`) | a coordinator and its workers are a crew; the word is free on the Mac (PATH, `~/.claude/skills`, both harnesses' commands; checked 2026-12-14), where `team` reads as Claude Code's agent teams and agy's `/teamwork`, and `fleet` is tgc's |
| A coordinator | `coord1`, `coord2`, … | Cowork calls the role Coordinator; Alexander starts each one |
| A worker | `worker1`, `worker2`, … | "thread" is taken three times on the CLI: agent-mail's `thread` field, comment threads, OS threads |
| An open Neon | its own name, `px-tako` | it stays, Alexander looks for it in a list and mails it, so whoever opens it names it (Open Neons, 2026-12-27) |
| A worker's model | a column in `crew ls`, not part of the name | a name that carries the model invites comparisons and breaks when the model changes |

Numbers only count up within a day: agent-mail keeps an ended chat's address for 24 hours
(`references/addresses.md` of agent-messaging), so a reused name would make `agent-mail send` ambiguous.
A skill's `name` must not contain "claude" or "anthropic" (Anthropic's skill authoring guide), which ruled
out `claudeneon`.

## Before you start

You coordinate; workers build. Alexander starts every coordinator themself (four to six a day); no agent
starts one. Your hands touch the report path and this design; everything settled goes to workers as a work
order.

How Alexander works with a coordinator, as they said it on 2026-12-14:

- A message from them in chat asks for an answer, not for work. "What does your tool do and how do you keep
  it for the next coordinator?" checks whether you left a rushed one-off behind.
- There is no deadline. Slow down, answer briefly, and wait when they say they are reading.
- Persist before you build: a tool is done when it is committed, tested, deployed and named where the next
  coordinator reads. A script in a scratch or state folder is lost work.
- Evidence beats agreement. When they push back, check whether they are right; do not rewrite until
  they are pleased, and do not keep a claim you have not measured.
- A design stays a mind map until it is settled (the doc linked under Sources). Do not polish it.
- Keep a 1:1 log of what you change, with the command that reverts it, when they ask for one.

Traps this design comes out of, each seen on 2026-12-14:

- Polling `agent-mail wait` for announced mail holds your turn open; end the turn, and the Stop hook's
  waiter wakes you.
- A number is measured before it is reported (a byte budget was claimed to fit and was 16 bytes over).
- An author is no reviewer of its own text: dotfiles `07baa2b` put an unasked rule into CLAUDE.md that
  stood 166 hours, because the coordinator that wrote it was also its second reader.
- This repository is public: a transcript fixture is redacted before it lands (a Mac user name was).
- Rarely read is not useless: `doc-reads` counts reads on this Mac only.

## Two kinds of agents

The plugin defines two kinds of agents, and the difference decides how each one reports.

| | Subagent | Worker |
| --- | --- | --- |
| Defined in | `agents/<role>.md` of the plugin (Claude Code's agent format; planned) or `agy`'s built-in subagent types (`research`, `self`, `image-generator`) and runtime types registered with `define_subagent` | a work order `crew worker` hands to a new session |
| Runs | inside the coordinator's session (Claude Code's Agent tool or `agy`'s `invoke_subagent`) | in its own session, a window in the tmux server `crew` |
| Harness | the coordinator's own harness (Claude in Claude Code; any enabled Gemini model on Alexander's Ultra account, including Neon or Helium, in `agy` — measured on `agy 1.6.2`, 2026-12-22, `agy changelog` `1.6.2`) | Claude Code or `agy` (Neon, Helium) |
| Address | shares its parent's mailbox in Claude Code; addressed by its `agy` `conversationId` in `send_message` (no crew `@worker<n>` address) | its own agent-mail address, `@worker<n>` |
| Reports by | its final message (or `send_message` in `agy`), returned to the parent | mail to its `Report to:` chat, told by agent-mail's work-order note when the order arrives, tracked in the roster (`reportTo`, `reported`) and reminded once by the Stop hook as the fallback |
| Use for | short, read-only or scoped work whose result the coordinator needs in context | building in its own checkout or worktree, long or parallel work, or crossing harnesses (Neon/Helium from Claude Code, Claude from `agy`) |

A worker runs in one of two modes: one-shot (`claude -p`, `agy -p`: one order, one report, then it exits)
or interactive (a named session that joins agent-mail and takes several orders). One-shot is `crew worker`, and since
2027-01-01 `crew n` and `crew nh` (Neon builds, Helium checks, below); interactive is `crew open` since 2026-12-27, for Neon
and Helium (Open Neons below).

Planned, with no file yet as of 2026-12-22: a role (writer, reviewer, evaluator) is a prompt in `skills/crew/roles/<role>.md`. A subagent's
`agents/<role>.md` is a thin wrapper that points to that prompt, and a worker's work order quotes it, so one
role has one text for both kinds. A role names the work, not a rank (Delegation, point 3).

## Commands

- `crew nh "<task>"`, `crew n "<task>"`, `crew h ["<what>"]` and `crew` alone are the short list since 2027-01-01 (Neon builds,
  Helium checks). A long task for `nh` and `n` comes on stdin, `h` takes `--base REF`, and all three take `--foreign-ok`.
  `crew --help` shows them with `enter` and `stop`, and `crew help all` every command by its name; both come from `COMMANDS` in
  `scripts/crew`.
- `crew coord` (planned, not built as of 2026-12-22) starts a coordinator for Alexander and attaches to it when run from a terminal.
- `crew worker [--neon | --helium] [--model M] [--effort E] [--dir DIR] [--report-to @ADDR] [--shared] [--list ID] [--foreign-ok] < order`
  starts the next free `worker<n>`, detached, and prints its name. `--neon` and `--helium` are mutually exclusive.
  It refuses a git checkout a running worker works in unless `--shared`. `--list` puts the worker's line on that
  Vitals checklist.
- `crew open NAME [--helium] [--model M] [--effort E] [--dir DIR] [--report-to @ADDR] [--shared] [--list ID] [--foreign-ok] [< order]`
  opens a Neon that works without a window, stays after its order and can be entered; `crew enter NAME`, typed in a
  terminal, leads into it, and into any other `agy` chat that agent-mail knows by that name (Open Neons).
- `crew docs-review [--dir DIR] [--base REF] [--model M] [--effort E] [--round N] [--max-rounds N] [--timeout S] [--prior-findings FILE] [--json] [--foreign-ok] [PATH ...]`
  runs a headless, read-only Helium XHigh documentation review against a snapshot of the repository and exits `0`
  (approved or no doc changes), `1` (changes requested), `3` (escalated at `--max-rounds`), `4` (approved, but a
  reviewed document has changed since) or `2` (error, or the reviewer wrote).
- `crew ls [--json]` lists the workers: name, harness, model, folder, running or exited, and whether
  the work order still owes a report; then what is left behind, each with the command that removes it.
- `crew peek <name> [--lines N]` prints the end of a worker's screen; `crew attach` shows the tmux server.
- `crew stop <name> [--delete] | --all [--owner '@ADDR [ref]' | --any-owner] | --orphans [--forget] [--grace S]` disposes of
  workers (below); `--all` takes the workers of one coordinator, `--orphans` those whose coordinator is gone,
  and `stop` exits 1 when something stayed behind and keeps the worker's files for another stop, unless
  `--forget`.

## Lifecycle of a worker

1. Start: harness (Claude, Neon or Helium), model and effort, folder, work order. The order gets a line
   `Worker: worker<n>`, by which tools that read transcripts can tell the session (`doc-reads` doesn't yet), and a line
   `Report to: @<coordinator>` when it has none. A line on the task's Vitals list says what runs and how to
   see that it finished (`crew worker --list <checklist id>`, since 2026-12-15). An agy worker (Neon or Helium)
   starts with `--no-server` and gets its crew name in agent-mail as soon as agy names its conversation
   (`agent-mail join --name worker<n> @<neon|helium>-…`), so every harness's workers are `@worker<n>`.
2. Work: the worker runs in its tmux window with a clean environment, so it runs on the sign-in under its
   own identity, not the coordinator's: `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `PATH` and `TMPDIR`
   from the caller, `TERM` as tmux sets it for the pane (the caller's names the caller's terminal), and
   `CREW_WORKER=worker<n>/<random token>`, the mark `crew stop` finds the worker's processes by. The
   window starts through zsh, which reads `~/.zshenv` again and so keeps
   `CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS=1`; without it a Claude worker stops at an `rm`
   over a variable or glob. Tested 2026-12-14: `env -i` with `zsh -c` keeps the variable, with `sh -c` it
   is gone. `crew` passes it explicitly to Claude workers, so the launch path doesn't matter.
   A Claude worker also gets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS`, 3 hours (`claude_bg_wait_ms` in
   `DEFAULTS`). `claude -p` stops a worker's own background tasks 10 minutes after its last turn: `worker14`
   ended without its report on 2026-12-15 at 03:11 while its background reviewer still ran ("Background
   tasks still running 10m after the last turn ... stopping them. Set CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0
   to wait indefinitely.", Claude Code 2.1.347). 3 hours is above the hour a gate with its CI run can take,
   and finite, so a hung task doesn't hold a worker nobody stops forever.
3. Report: the report arrives in the coordinator's inbox by agent-mail. `crew ls` shows which work orders
   still owe one.
4. Dispose (`crew stop`): the worker is stopped gently first (an interrupt, a short wait) so `heavy` slots
   and child processes are released; its tmux window ends; it signs out of agent-mail at once, so it does
   not stay in the roster as live until its lease runs out (two such entries stood there for up to an hour
   on 2026-12-14); the Vitals line is ticked; its scratch files go to the Trash and a disposable agy chat is
   removed with `agy conversations clean --yes <id>` once the agy process has exited, as `fleet.py finish`
   does for tgc. A sweep finds workers whose coordinator is gone and disposes of them the same way:
   `crew stop --orphans` (since 2026-12-15), where gone means that no chat that owns the worker is in
   agent-mail's roster any more (Fifth review), or each one there signed out (Signed-out coordinators). A
   stop holds the lock `crew worker` takes, so no worker starts under the name of one that is going.
   Claude Code keeps a Claude worker's transcript like any session's: transcripts are how the steps of a
   coordinator and its workers are traced afterwards (Sources), and `doc-reads` is to skip them by their
   `Worker:` line (the table below).

## Built to last

`crew` stands on tools it doesn't own: tmux, agy, Claude Code, agent-mail, Vitals. Each assumption it makes
about them is written down here with its date and is to be checked by a test (the first point below says
which tests exist), so a change upstream shows up as a red check instead of a silent break.

- Since 2026-12-15 each assumption is a contract test in `tests/test_contracts.py`, which runs against the
  tools installed on this Mac, skips a test whose tool is missing and skips the module off macOS: tmux and
  its version; the agy version, and that `--settings '{"trustedWorkspaces":[…]}'` lets interactive agy skip
  the folder trust prompt (a throwaway folder on a private tmux socket); the Claude Code version for Mods;
  `agent-mail list --json` has the fields crew reads (`address`, `ref`, `session`, `live`, `reachable`,
  and `reportTo` with `reported` on a work order's chat); `agent-mail leave @name` (dotfiles `36c925c`,
  2026-12-14) and `agent-mail join --name NAME @name` (dotfiles `a4c3f69`) take an address;
  `agent-mail orchestrator` names its chat; `vitals checklist add` names the item it adds and `check`
  ticks it (in a throwaway store, `VITALS_CHECKLIST_DIR`); crew's `Report to:` pattern is agent-mail's.
  `mac-versions` runs the module in one row whenever it runs, the way its `skills()` row runs
  `check_sync.py` (dotfiles `6ce1121`, `home/dot_local/lib/mac_versions/checks.py`). The row passes
  `CREW_CONTRACT_SECONDS=240`, after which no test starts a tool call, and waits 60 s longer, so a hung
  tool fails its test and the cleanups, which still run (10 s per call, 120 s for `agy conversations
  clean`), end what the tests started; before, the row's 180 s were shorter than the agy waits (60 s,
  120 s), which could leave an interactive agy on a private tmux server. Since 2026-12-15 a watcher in a
  session of its own also ends such a server, and removes its socket file, once the test process is gone
  (`WATCH` in `tests/test_contracts.py`). The module's Harness tests check both, and run on CI too.
- What a contract run makes agy write and fetch (measured 2026-12-15 on agy 1.5.31, without the model-turn
  canary): two `log/cli-<time>.log` under `~/.gemini/antigravity-cli` (interactive agy and the `/rename`
  canary), two `implicit/<uuid>.pb`, `conversation_summaries.db`, `cache/*.json`, its builtin skills, the
  tool files of `mcp/local-agents`, `last_check.timestamp` and `updater/update_status.json`. Interactive
  agy starts its auto-updater, which checks the network for a new agy at most every 15 minutes and may
  install one ("Spawned background update process"; agy went from 1.5.30 to 1.5.31 that day). The `/rename`
  canary signs in and calls `daily-cloudcode-pa.googleapis.com` (`loadCodeAssist`,
  `fetchAvailableModels`) and refreshes quota and experiments, but spends no turn. The tests keep these
  writes: they are what agy does on every start, and avoiding them would need a second agy home that the
  contracts would no longer describe.
- `crew ls` lists the
  leftovers: dead tmux sockets, files of workers without a window, roster entries of crew's workers marked
  live with no process behind them; not `spawn.lock`, which stays on purpose.
- This replaces the `crew doctor` command planned before (decided 2026-12-15 on point 5 of `sunday3pm`'s
  read-only review of pull request 105, 2026-12-15): a test is the executable form of an assumption, so a
  command that repeats it would be a second copy. `mac-versions` reported the agy and Claude Code versions
  and whether tmux is installed (through `brew bundle check`), but none of the contracts above (read
  2026-12-15), so the row adds something.
- A harness quirk the plugin works around gets a canary test, like dotfiles
  `tests/test_upstream_canaries.py`: it switches the workaround off, expects the quirk, and turns red
  when upstream fixes it, so the workaround can go. A quirk with no workaround in crew gets no canary.
  Quirks known on 2026-12-14: agy 1.5.30 renames skills
  whose path contains `/plugins/`; `/rename` fails in `agy -p`; `env -i` with `sh -c` loses the skip
  variable; agy 1.5.30's `conversations clean` leaves the conversation's `brain/<id>` folder, which
  `crew stop` moves to the Trash; tmux 3.8a leaves an ended server's socket file, which `crew stop`
  removes. These two are the only files of other tools that `crew` touches.
- Canaries in `tests/test_contracts.py` since 2026-12-15: tmux leaves an ended server's socket file; agy's
  `conversations clean` leaves the brain folder (it spends a Neon turn to make a conversation, so it runs
  only with `CREW_CANARY_MODEL_TURN=1`; it passed once on agy 1.5.30 that day); `/rename` fails in `agy -p`,
  which crew answers with `agent-mail join --name` from outside; and five quirks the First slice and its
  reviews measured: tmux expands `#` in `new-window -c`, the tmux server keeps its first client's command
  line, `ps -E` shows no environment for Apple's programs, agy refuses to clean a conversation it doesn't
  have, and Claude Code takes an order that starts with `-` for an option. None for the agy rename of
  skills under `/plugins/` (its workaround is the dotfiles' `link-skills`, not crew), nor for `env -i`
  with `sh -c`: crew passes the skip variable so that its launch shell doesn't matter, and `sh` reads no
  zsh startup file by design, so no upstream fix exists for a canary to notice. Nor for the trust
  prompt, which crew doesn't work around until it starts interactive workers; the contract checks the
  `--settings` way they will use.
- `crew` reads other tools only through their command lines (`agent-mail`, `vitals checklist`, `tmux`,
  `agy`, `claude`), never through their databases or private files, so their internals can change.
- No model, effort, timeout or window size is fixed in behaviour: each is a default in `DEFAULTS` of
  `scripts/crew`, or since 2026-12-15 in `DEFAULTS` of `scripts/tmux_core.py` (the tool timeout, the waits after
  SIGTERM and SIGKILL, the window size), which the tmux core reads and crew's own doesn't repeat. Model, effort,
  `stop`'s grace, and `docs-review`'s `--max-rounds` and `--timeout` shape a run and have flags; the timeouts of
  the tools crew calls, the waits after SIGTERM and SIGKILL, the largest size of a `docs-review` snapshot, and the
  window size, which tmux takes once when its server starts, keep crew itself working and have none. Dates and versions live in the docs only; a comment in
  the code points here.
- The plugin measures itself: its references are in `doc-reads`' scope, its skill has cases in
  `scripts/trigger_test.py`, and its verifier runs in CI when its folder changes and every Monday.
- A lesson from a run goes into this spec or into a test, not into a memory file or a scratch script.

## The architecture is the documentation

Alexander, 2026-12-14: an agent with no memory of this design should learn crew from its code and tests,
not from prose about them. Every change to `scripts/crew` aims at this shape:

- A pure core and thin edges. What decides (a worker's name, the command that starts it, which
  processes a stop takes, whose worker it is) is a function without I/O. What touches tmux, `ps`,
  agent-mail, agy and files is a thin layer around it.
- Names that say what a thing is, so no comment has to.
- Tests as the executable spec: a fact crew relies on is a test, and a test's name states the behaviour.
- Few comments: one says why, where the code can't. Dates and versions live in this spec.

## What exists, and whether it moves

| Part | Where it is (2026-12-14) | Tests | Decision |
| --- | --- | --- | --- |
| agent-mail: mail, work orders, `Report to:`, Stop reminder, relay bridge | dotfiles `src/skills/agent-messaging/`: `mail.py` and, since 2026-12-15, its `mail_*.py` modules | dotfiles gate | stays; `crew` calls the `agent-mail` CLI |
| A Neon's `Report to:` read from its prompt | dotfiles `dfc33b5` | 4 tests | done; Claude and Neon workers are tracked alike |
| A Neon's name in agent-mail | dotfiles `a4c3f69`: `agent-mail join --name NAME @address` names another agy chat; agy 1.5.30 has no `--name` | dotfiles tests; crew's contract and `crew worker --neon` test | done: `crew worker --neon` calls it once agy names the conversation; `neon-<folder>-<hash>` stays an alias |
| Vitals checklists | vitals repository, `vitals checklist` CLI | vitals' own | stays; `crew` calls the CLI |
| Launcher draft (`start`, `ls`, `peek`, `stop`) | `~/Downloads/second-opinion/nomercy/worker-draft.py` | none, never run | moves in as `scripts/crew`, with tests |
| tmux fleet for tgc | this repository, `plugins/ancplua/skills/tgc/fleet.py` | `tgc/verify.py` | stays in tgc; shares `tmux_core.py` with crew since 2026-12-15 (One tmux core) |
| Read coverage of instructions, `doc-reads` | dotfiles `home/dot_local/bin/executable_doc-reads` | 5 tests | moves in; is to skip sessions with a `Worker:` line (not built as of 2026-12-22; it skips `tgc run`, `crew docs-review` and its own runs) |
| CLAUDE.md A/B harness | dotfiles `evals/claude_md_ab.py` | none (spends usage) | open |
| Pre-push review of CLAUDE.md edits | dotfiles `githooks/` | 6 tests | stays with the file it reviews |
| Eval runners (`ab_eval.py`, `trigger_test.py`, `tgc_eval.py`) | this repository, `scripts/` | `scripts/tests` | stay; `trigger_test.py` loads every plugin and has crew's cases since 2026-12-15, `ab_eval.py` and `tgc_eval.py` measure skills of `ancplua` |

## Distribution

`crew` lives in this repository as `plugins/crew`, beside `ancplua`, and reaches the Mac the same way: a merged
pull request and the clone on the Mac pulled at once. It needs no claude.ai account copy (the coordinator's
decision, 2026-12-15) and has none: the Mac reads it from the clone through `~/.claude/skills/crew` and `~/.local/bin/crew`,
claude.ai, Cowork and cloud sessions can't run it, and agents or hooks it ships later can load on the Mac from
the clone too. Gemini Web doesn't get it either (below).

- The marketplace doesn't list crew since 2026-12-31: `MAC_ONLY` in `scripts/repo_plugins.py` names it with the
  reason, and `check_skills.py` refuses an entry. From 2026-12-15 on there was one, and it only cost something. The
  Mac read the clone all along. claude.ai offered crew under Customize > Plugins with an Add button, though it runs
  nowhere there, and showed "1 notice" after a merge that changed its scripts (both seen 2026-12-31). For some days
  the account held a copy (seen 2026-12-19 and 2026-12-22, gone by 2026-12-26), and the Mac needed the switch
  `crew@synced` to keep it from loading twice. That switch is dead now, and `check_sync.py` names it if it is left.
- crew's skill folder is self-contained like every one here: `scripts/crew` and `tests/` sit in
  `plugins/crew/skills/crew`.
- Since 2026-12-15 `check_skills.py`, `check_sync.py`, `trigger_test.py` and `export_gemini_web.py`
  go through every folder in `plugins/` (`scripts/repo_plugins.py`) instead of
  naming `plugins/ancplua`. `check_skills.py` also fails for a plugin folder that neither the marketplace nor
  `MAC_ONLY` names, and for a skill name two plugins share, because `~/.claude/skills` holds one of each. `check_sync.py`
  gives a plugin that the marketplace on `origin/main` doesn't list a NOTE instead of its sync and drift
  checks. `ab_eval.py`, `tgc_eval.py`, `typespec_watch.py`, `check_pinned_versions.py` and
  `adopt_account_skill.py` still name `plugins/ancplua`: they measure, pin or adopt skills of that plugin.
- On the Mac (dotfiles, 2026-12-15) `link-skills` links `~/.claude/skills/crew` to the clone's skill folder
  as it links ancplua's, so Claude Code reads the clone live; `~/.local/bin/crew` links to the clone's `scripts/crew`, so `crew` is
  on PATH and follows a `git pull` of the clone.
- Alexander chose this repository on 2026-12-14, against a proposal to keep the Mac-only code in the
  dotfiles so that claude.ai stays clean: one repository keeps one review and sync path, and `ancplua`
  already carries Mac-only skills (tgc, competitive-review) that do nothing elsewhere.
- `crew` stays a plugin of its own rather than a skill in `plugins/ancplua` (point 4 of `sunday3pm`'s
  read-only review of pull request 105, declined 2026-12-15). As a skill there, `link-skills` and
  `check_sync.py` would pick it up with no change. But the goal is a plugin with agents, commands and
  Mods, and `ancplua@synced` doesn't load as a plugin on the Mac since 2026-12-13. The cost is that
  `check_skills.py`, `export_gemini_web.py`, `check_sync.py`, `trigger_test.py` and `link-skills` go
  through every folder in `plugins/` instead of naming `plugins/ancplua`.
- Once `crew` ships agents or hooks, Claude Code has to load it as a plugin. That takes an entry in a marketplace of
  the Mac's own, or here again after crew leaves `MAC_ONLY`, and then claude.ai offers it too. Its skill is then not
  also linked
  into `~/.claude/skills`, because two copies of one skill break `check_sync.py`'s no-duplicates check. agy
  gets the skill through the link `~/.gemini/config/skills/crew` to
  `~/RiderProjects/claude-skills/plugins/crew/skills/crew`, never through a `skills.json` entry under
  `plugins/`: agy 1.5.30 renames such skills (fixed for this Mac in dotfiles `13c34a9`, 2026-12-14).
  agy reads `~/.gemini/config/skills/` beside the `skills.json` entries. With that link and the one in
  `~/.claude/skills` it listed `crew` once, from `~/.claude/skills`; with that link alone, from
  `~/.gemini/config/skills/crew` (two `agy -p` runs on agy 1.5.30, 2026-12-15). So both links stand today
  without a duplicate, and agy keeps the skill when the one in `~/.claude/skills` goes.
- A merge that adds commands, agents or hooks is told to Alexander with a restart, because those load at
  start.
- Gemini Web gets only skills that work without the Mac. The crew skill needs tmux, agy and agent-mail, so
  it stays out of the export (`EXCLUDED_SKILLS` of `scripts/export_gemini_web.py`, as tgc does); agy reads
  the clone directly.

## Open decisions

- Mods: a hook module could count reads live instead of from transcripts and draw a status line. Check the
  Mods API on the installed Claude Code first (`claude --version`; 2.1.347 was installed on 2026-12-14, the
  session that wrote this ran 2.1.346). Logic stays in `scripts/`, because Neon cannot run a Mod.
- Interactive Claude workers: a session that stays, as `crew open` gives for Neon and Helium since 2026-12-27.
  They would need `agent-mail join --name` or `--name`, and `claude --resume` or a tmux window to walk in by.
- Where `doc-reads` and the A/B harness end up, and the cleanup that runs every 100 sessions (Sources).

## First slice

Done when a coordinator can run this and nothing is left behind:

1. `plugins/crew` with `.claude-plugin/plugin.json`, `skills/crew/SKILL.md` and `scripts/crew` (from the
   draft), with unit tests for the parts that build commands, allocate names and read the roster.
2. `crew worker [--neon]` with an order on stdin; `crew ls`; `crew peek <name>`; `crew stop <name> | --all`.
3. The check: one Claude and one Neon one-shot worker get an order that does not ask for a report. Both
   reports reach the coordinator (on agent-mail's work-order note when the prompt arrives, or through the
   Stop reminder as the fallback), `crew ls` shows both as reported, and
   `crew stop --all` leaves no tmux window, no live roster entry, no scratch file and no test chat outside
   the Trash.
4. Then `marketplace.json` lists `crew`, it loads as a plugin in Claude Code and through
   `~/.gemini/config/skills/crew` in agy, the checks above learn it, and Alexander hears about the restart.
   Done on 2026-12-15 except the plugin load: crew ships no agents, hooks or commands yet, so Claude Code
   reads its skill through the link in `~/.claude/skills` like ancplua's, and no restart is needed. The
   marketplace entry went on 2026-12-31 (Distribution).

Points 1 to 3 were built and run on 2026-12-14 by `worker1`, itself a `claude -p` worker of `orchestrator1`
in the tmux session `crew`. What that run measured:

- An order that starts with `-` stopped Claude Code 2.1.347 with "unknown option"; after `--` it is the
  prompt. agy 1.5.30 takes the prompt as the value of `-p` and advises `-p=<prompt>`, which `crew` uses.
  Both real workers of the second check took an order starting with `- `.
- With `--output-format stream-json` agy's first line is an `init` event that names the conversation.
- `claude -p --name worker<n>` gives the worker the agent-mail address `@worker<n>`; `--session-id` lets
  `crew` know the session before it starts.
- All four check workers reported because agent-mail's work-order note told them so when the prompt
  arrived (Claude Code's UserPromptSubmit, agy's PreInvocation). Each mailed before its first Stop, so the
  Stop reminder, the fallback, did not fire.
- A worker is live in the roster while its turn runs. A Neon worker stopped in the middle of a `sleep` was
  live until `crew stop` ran `agent-mail leave @<address> [<ref>]` and not live right after it. A Claude
  worker in the same state was already shown as not live. A worker that finished was not live either way.
- macOS's `ps -E` shows no environment for Apple's own programs (`/bin/sleep`, `/bin/zsh`), so `crew stop`
  takes the processes that carry the worker's mark and everything below them. A process the worker leaves
  with its output still on the window's pipe keeps the window running until it ends.
- `crew stop` of two workers in the middle of a `sleep` left none of their processes running (`ps`
  afterwards), deleted the agy conversation and its brain folder, and trashed their files.
- tmux 3.8a writes "Pane is dead" on the pane's last row, so `crew peek` drops the empty rows above it.
- A review of the slice by a fresh reader found nine defects before the first commit, among them the `-`
  order, a renderer error that ended the Neon worker, `stop` failing without agent-mail, and tmux
  expanding `#` in `new-window -c`. All nine are fixed in this slice; tests cover the `-` order, the
  renderer, a missing tool, the `#` folder, odd file names in the state folder and a left-behind process,
  not the two races in `stop` (a reused process ID, a worker starting during `stop --all`; since 2026-12-15
  each worker's stop holds the spawn lock, which closes the second). A second review
  of the fixes found two more, both fixed with tests: a tmux or compiler server a worker starts first
  inherits its mark, so `stop` now leaves shared servers and what runs below them; and the socket check
  took a missing `tmux` for an ended server, so it now connects to the socket.
- Further facts the code relies on, moved here from its comments: tmux 3.8a expands `#` in
  `new-window -c` (2026-12-14), so the window enters the folder with `cd --`; `remain-on-exit` set by a
  second tmux call comes too late for a window whose command exits at once (tmux 3.8a, tgc's fleet,
  2026-12-11), so crew sets it in the call that makes the window; tgc's fleet kept `CREW_*` in its tmux
  server until it took crew's allowlist (One tmux core) and the Roslyn compiler server serves every later build
  (both seen 2026-12-14); agy left the
  conversation's brain folder after `conversations clean` on 1.5.28 (tgc) and 1.5.30 (2026-12-14).

### Third review: pull request 105 (2026-12-15)

- On macOS the tmux server keeps the command line of the client that started it for its whole life
  (tmux 3.8a, measured 2026-12-15: the running `crew` server showed `new-session … -n worker11 …
  /usr/bin/env -i …` with that worker's mark). `crew stop` reads command lines for the mark, so it counted
  the server as the first worker's process, and only the name check for shared servers kept every other
  worker's window alive. Now the session starts with a window `crew-start` that runs `true` and carries
  no mark, which goes once the first worker's window exists, and `crew stop` never counts the server's
  pid (`tmux display-message -p '#{pid}'`). Tests: the server's command line, and stopping `worker1`
  with the shared-server check switched off while `worker2` runs.
- A daemon a worker starts first inherits its mark. `crew stop` ends the window's processes, taken before
  the interrupt, and every marked process with what runs below it, except the shared servers and per-user
  daemons in `SHARED` of `scripts/tmux_core.py`: tmux servers, the Roslyn and Razor compiler servers, MSBuild
  nodes, Gradle and Kotlin daemons, gpg-agent and its helpers, ssh-agent, ssh connection masters and git's
  fsmonitor daemon. Those stay with what runs below them, and `stop` names them; an ssh master counts
  once it runs on its own under launchd, because below the worker the same command line is the worker's
  own ssh. The alternative, listing
  every marked process outside the window instead of ending it, was rejected: the process tree doesn't
  tell a daemon from a forgotten dev server (both run in a session of their own under launchd), listing
  both would leave every forgotten server holding its port until someone ends it, and the daemons worth
  keeping are a short list of programs. A daemon is matched by its program, not the whole command line,
  because an agent's command line carries its order (an order that named `VBCSCompiler` spared the
  worker before).
- A tmux server hands the environment of the client that started it to every session it runs later
  (checked on a private socket on 2026-12-15: a session opened by a client without the mark got it), so
  a tmux server a worker starts, such as tgc's fleet server, passes the worker's mark to other agents'
  processes. When `stop` finds such a server, it ends only the window's processes and leaves the other
  marked ones, which may be another agent's (a Neon chat's detached mail waiter, say), names them and
  exits 1. A tmux server that ended before the stop goes unseen, and with it this doubt.
- `crew stop --all` stopped every worker on the Mac, also other coordinators'. A worker's record now
  keeps where it reports (`report_to`, the order's last `Report to:` line, which agent-mail takes) and the
  chat that started it (`started_by`, found in agent-mail's roster by the caller's
  `CLAUDE_CODE_SESSION_ID` or `ANTIGRAVITY_CONVERSATION_ID`), each with the agent-mail sessions it named
  when the worker started: a current name before an original name or alias, a `[ref]` among chats that
  share a name, `@orchestrator` followed to its chat. `--all` takes the workers of `--owner`, or else of
  the calling chat and `$CREW_REPORT_TO`, compared by session, so a chat that took another's name or
  alias takes none of its workers; an address no chat had when the worker started, and a record from
  before this change (its owner read from its order file), go by name. A shell with neither, such as
  Alexander's terminal, stops nothing until it passes `--owner @ADDR [ref]` or `--any-owner`, so no worker
  is stopped by guess.
- Changed on 2026-12-15 (decided by the coordinator that day): ownership follows `agent-mail take-over`.
  The fourth review measured that after a take-over the successor's `--all` saw the predecessor's workers
  as other coordinators', because the sessions in the record are the predecessor's, and that `--owner
  @old` worked only while the old chat was in the roster (24 hours). A worker now also belongs to the chat
  that the `reportTo` of its own roster entry names now, which take-over moves to the successor
  (`take_over` in agent-messaging's `mail_orders.py`) and a rename of the coordinator follows. That name
  counts when it differs from the recorded one or reaches the recorded chat; the recorded name unchanged
  but reaching another chat is a chat that took the name after the recorded one left the roster, and it
  owns nothing, as before. Re-pointing the dynamic alias `@orchestrator` hands over no worker (the
  coordinator's decision, 2026-12-15, after the fifth review): only `agent-mail take-over` moves ownership.
  A chat the alias names now gets the reports of workers whose order says `Report to: @orchestrator`, and
  stops the workers of the chat it named before only by their names. `--owner` (or `$CREW_REPORT_TO`) with
  a name no chat in the roster has now compares it with the `report_to` and `started_by` the records kept,
  a `[ref]` given with the refs they kept, and never takes a worker whose recorded chats, or the chat it
  reports to now, are still in the roster. Both hold only while agent-mail lists the worker's own entry
  (24 hours after it ended); after that the record decides.
- A stop that left something behind (a process, the sign-out, the agy conversation, a file) exited 0; it
  exits 1 now, and says what stayed.
- Two workers in one checkout change each other's files, branch and index. `crew worker` refuses a git
  checkout (`git rev-parse --show-toplevel`) a running worker works in, unless `--shared`, and says to
  give the new worker its own worktree. `crew worker` creates no worktrees itself: which branch a worktree takes,
  and what happens to it after the worker, is the coordinator's call. `crew n` and `crew nh` do since 2027-01-01, and `stop`
  disposes of them without losing anything (A place of their own).
- agent-mail's `Report to:` pattern lives in `mail_addressing.py` of agent-messaging; crew's copy is
  compared with it by a test when agent-messaging is installed.

### Fourth review: pull request 105 (2026-12-15)

An independent reviewer read `bc64281..d75fc43`. What was fixed, and what was measured on the way:

- An agy chat started from a Claude Code chat inherits `CLAUDE_CODE_SESSION_ID`, and crew took it for
  that Claude chat: its `stop --all` took the Claude chat's workers, its `crew worker` recorded the
  Claude chat as `started_by`. agent-mail's CLI names no calling chat (`report-to` shows only the target,
  `list --json` marks no entry as the caller; read 2026-12-15), so crew decides as agent-mail's `own_chat`
  does: with both variables set, the nearer of an `agy` and a `claude` process among its ancestors
  (`ps -o comm=`) picks the chat, and Claude Code without one. An agy chat agent-mail doesn't know is no
  chat, not the Claude chat it came from. The test reads process tables: on macOS `ps -o comm=` names
  the interpreter for a script called `agy`, and a copy of `/bin/zsh` named `agy` was killed at its
  start (exit 137), so no fake process can play an agy chat (both 2026-12-15).
- A stop that exited 1 moved the worker's files to the Trash anyway, so a second stop said "no worker"
  and the mark was lost. Now a stop that exits 1 keeps them and says so; `crew stop <name>` tries again.
  The kept record notes the processes that still ran, with their start times, so the next stop finds
  them also for a worker without a mark, and whether the agy conversation is already deleted: agy 1.5.30
  refuses to clean a conversation it doesn't have (`Error: conversation "<id>" not found`, exit 1,
  measured with `--dry-run` on 2026-12-15), so every second stop of a Neon worker failed. `--forget`
  moves the files to the Trash although something stayed, for what can't go: marked processes that are
  another agent's, or an agy log that names no conversation.
- Any `tmux` program counted as a tmux server, so a `crew ls` or `tmux ls` in the window switched on the
  doubt above and a detached marked process survived the stop (exit 1; measured with the old crew and
  the new test). A tmux server keeps the command line of the client that started it, also on Linux:
  tmux's own `setproctitle` sets only the 15-character process name there (`prctl`) and does nothing on
  macOS, and its `configure.ac` links no libbsd (tmux source, `compat/setproctitle.c`, read 2026-12-15),
  so the `tmux: server (…)` form crew matched before is not what `ps -o command=` or `/proc` show. What
  tells a server from a client is that it runs on its own: its parent is none of the worker's processes
  (launchd, or a subreaper on Linux; crew's own server, pid 67536, had parent 1 on 2026-12-15), and it
  was not one of the window's processes before the interrupt, which a client orphaned by the stop was.
  Ending the last window ends a tmux server with no other session, and its clients with it, so the test
  keeps a second worker running.
- `--owner @twin` took every chat named twin. It refuses a name several chats share and lists their
  `@name [ref]`, as agent-mail refuses to send to such a name; so do `$CREW_REPORT_TO` and `crew worker`,
  which recorded the sessions of every chat named twin as where the worker reports.
- A stop could exit 0 while something survived. Now a failed `kill-window` whose window tmux still lists
  fails the stop; after the two rounds that end processes, a third only looks, and a process it finds
  (one that a process of the second round started as it ended) still runs and fails the stop (the old
  crew exited 0 with it running); and a Neon worker whose log has no `init` line fails the stop, which
  says that the agent-mail sign-out and `agy conversations clean` were skipped.
- A second reader of these fixes (a fresh subagent, 2026-12-15) found the repeated agy clean, the start
  side of `--owner`, a stop of a worker without a mark that found nothing the second time, and tests
  whose caller set both session variables, so they depended on whether a Claude or an agy chat ran them;
  their caller now sets Claude Code's alone.
- `crew stop` read start times before the process table, so a process started between the two `ps`
  calls had no start time and was dropped. A second read after the table names it. Open: a pid that
  ends between the mark scan (`ps -E`) and the table and is given to another process in that moment
  would be taken for the worker's. macOS hands out pids in order (six processes started in a row got
  consecutive pids, 2026-12-15), so that needs a full turn of pids within milliseconds.

### Contracts, sweep and Vitals (2026-12-15)

What `worker14` (Opus 5.5, a crew worker of `orchestrator2`) built and measured for the work order on
contract tests, the daily check, the sweep and a Vitals line per worker:

- An idle coordinator is not `live` in `agent-mail list --json`: `orchestrator2`, waiting for mail 31 s
  after its turn, showed `live: false, reachable: true, wakeable: true`. `live` means a turn runs; a
  coordinator whose Stop hook's waiter would wake it is `reachable`. A sweep by `live` alone would have
  stopped the workers of every coordinator that waits for their reports. The sweep then counted a
  coordinator as gone when it was neither; the fifth review showed that this is no proof either, and the
  sweep now goes by the roster alone.
- `agy -p=/rename x` ends at once with `/rename is not available in print mode (print mode has no
  conversation manager)`, status ERROR, 0 tokens, no conversation (agy 1.5.30). Interactive agy started
  without a prompt makes no conversation either: `agy conversations list` counted 231 before and after.
- Claude Code 2.1.347 given an unknown `--model` falls back to Opus and runs the turn ("is restricted by
  your organization's settings. Using claude-opus-5-5 instead"; one such probe spent a small Opus turn).
  So the canary on an order that starts with `-` runs `claude --bare`, which reads no sign-in and, without
  `ANTHROPIC_API_KEY`, stops at "Not logged in" instead of a turn.
- `vitals checklist add` printed the whole checklist, where the last `added` entry of its `audit` with the line's
  text names the new item. Since `9ceb3e5` (2026-12-20) crew also reads the short receipt that names the item
  directly (`itemID` or `item.id`). `VITALS_CHECKLIST_DIR` points the CLI at another store, which the contract
  test uses so that no list appears in Vitals.
- `crew ls --json` prints `{"workers": [...], "leftovers": [...]}` instead of the list of workers: the
  leftovers are no workers, and a mixed list would make every reader sort them out.
- `crew stop NAME` also takes a name crew has only files of (a `.log` without a record), which a stop or
  launcher before crew left, so the command `crew ls` names for those files works.

### Fifth review: pull request 109 (2026-12-15)

A fresh reviewer read `853ab0f` and dotfiles `6ce1121`; `worker18` fixed the findings, each with a test that
failed on `853ab0f` (named below). `crew stop` ends processes, so an owner decision fails closed: when crew
can't tell whose a worker is, it stops none.

- An owner that reached no chat fell back to name matching: it dropped the `[ref]`, ignored the sessions the
  record kept, and also applied when agent-mail did not answer. `crew stop --all --owner '@twin [ddd444]'`
  took the worker of the live `@twin [ccc333]`, and with agent-mail down `CREW_REPORT_TO=@coord1` took the
  worker of a live chat renamed from coord1; pull request 105's crew stopped neither. Now, without a roster
  (or with an empty one), `--all` and `--orphans` stop nothing and exit 1; `--any-owner` asks no owner and
  goes on. A name that reaches no chat never takes a worker whose recorded chats, or the chat it reports to
  now, are in the roster, and a `[ref]` given must match a ref the record kept: a record keeps
  `report_to_refs`, the refs of the chats its `report_to` reached when the worker started. Tests:
  `test_a_name_that_reaches_no_chat_takes_no_worker_whose_chat_is_listed`,
  `test_an_owner_that_reaches_no_chat_leaves_the_worker_of_a_listed_chat`.
- Re-pointing `@orchestrator` handed the workers to the chat it named next. Only take-over moves them now
  (the coordinator's decision, Third review). No record is compared with the alias by name, and `--owner
  @orchestrator` while the alias names no chat stops nothing. Tests:
  `test_re_pointing_the_orchestrator_alias_moves_no_worker`,
  `test_re_pointing_the_orchestrator_alias_hands_over_no_worker`.
- The sweep took a worker when its coordinator was neither `live` nor `reachable`. agent-mail renews a
  chat's lease only on its own hooks and its idle waiter (`mail_hooks.py`, `mail_waiter.py`; the waiter
  waits up to 24 hours, `WAIT` in `mail.py`), so a coordinator over an hour in one tool call (`LIVE`, the
  lease) or idle over a day looks like that. `--orphans` now takes a worker only when no chat that owns it
  is in the roster at all. agent-mail drops a chat 24 hours after its lease ended (`sweep` in
  `mail_sweep.py`), so the sweep acts a day after a coordinator ended, and earlier by `--all --owner` or by
  name. Its `list --json` marks no sign-out: a chat that ended or ran `agent-mail leave` and one whose lease
  lapsed both show `live: false, reachable: false` (read 2026-12-15 in `mail_roster.py` and `mail_peers.py`),
  so crew can't tell the first from the second. Tests:
  `test_a_worker_is_orphaned_only_when_no_chat_that_owns_it_is_listed`,
  `test_stop_orphans_takes_only_the_workers_whose_coordinator_left_the_roster`.
- `crew worker --list` ignored a failed `vitals checklist remove` after a failed start; it says now that the
  line stayed (exit 1, as every failed start). Test: `test_a_failed_start_says_which_vitals_line_stayed`.
- Claude workers' background tasks, the contract run's time limit and what it makes agy write: Lifecycle of
  a worker and Built to last. Tests: `test_claude_gets_a_clean_environment_the_skip_variable_and_the_mark`,
  `test_no_call_starts_after_the_modules_run_ends`,
  `test_a_private_tmux_server_ends_when_the_test_process_is_killed`, and dotfiles'
  `test_runs_the_contracts_of_the_clone_alone` and `test_skipped_contracts_name_the_tools_that_are_not_installed`
  (the row now names the tools whose tests skipped because they are missing).
- A second reader of these fixes (a fresh subagent, 2026-12-15) found three more, each fixed with a test
  that failed on the first fix commit. The deadline refused the cleanups' own calls, and a cleanup killed
  the watcher, so a private tmux server stayed after a slow run: cleanups now run after the deadline, and
  the watcher ends with the test process (`test_cleanups_end_a_private_tmux_server_also_after_the_modules_run_ends`).
  The name path for a record that kept no session for where it reports took a worker whose chats, by its
  own roster entry, were listed, and the caller's names carried no ref: no name takes such a worker now, and
  the caller's ref must not contradict one the record kept (`test_no_name_takes_a_worker_whose_chats_are_listed`).
  `--orphans` judged a worker whose report went to a name that was no chat at its start by the chat that
  started it; nobody can tell its coordinator then, so it stays and is named (in
  `test_a_worker_is_orphaned_only_when_no_chat_that_owns_it_is_listed`).
- Take-over and the alias: `agent-mail take-over @old` moves a `Report to: @orchestrator` worker only while
  the alias names `@old` (`take_over` in `mail_orders.py` checks the order's current target), so a
  successor runs take-over before it points the alias at itself; otherwise it stops those workers by name,
  or `--orphans` takes them a day after `@old` ended.
- Open on 2026-12-15: a sweep that acts when a coordinator signs out, not a day later, needs a mark for it
  in agent-mail's `list --json`, which agent-messaging owns. Closed the same day (Signed-out coordinators).

### Signed-out coordinators (2026-12-15)

The coordinator decided that agent-mail records a sign-out and crew counts a signed-out owner as gone, and
`worker19` built both. Since dotfiles `6c48a69` each entry of `agent-mail list --json` has `signedOut`: the
UTC time the chat ended through Claude Code's SessionEnd or `agent-mail leave` (its own, or `leave @name`
from another chat or a shell), and null otherwise. A lease that only lapsed leaves it null, the same
session registering again (a resumed chat, its next hook) clears it, and a later sign-out keeps the first
time (dotfiles `tests/test_agent_mail_signed_out.py`).

- `--orphans` now counts a chat that owns the worker as present only while it is listed and did not sign
  out (`present` in the script); a listed chat that did not sign out still counts whatever its `live` and
  `reachable` say. So the sweep takes a worker as soon as its coordinator ended, not a day later. Tests:
  `test_a_worker_is_orphaned_only_when_no_chat_that_owns_it_is_listed`,
  `test_stop_orphans_takes_only_the_workers_whose_coordinator_left_the_roster`.
- `--all`'s guard that no name takes a worker whose chats are listed (Fifth review) still goes by the
  listing alone: it keeps a chat that took a name from taking the workers of the chat that had it, which
  is about which chat it is, not whether it still runs.
- The contract test that pins the fields crew reads from `list --json` includes `signedOut`, null or a UTC
  time (`test_agent_mail_lists_the_fields_crew_reads`). An agent-mail without the field counts every
  listed chat as present, as before.
- Closed the same day by dotfiles `1886bde` (2026-12-15): an agy chat has no SessionEnd hook, so agent-mail
  sets `signedOut` when its presence lock file exists and no process holds it; a missing file proves nothing,
  because an agy subagent's conversation never has one. And a SessionEnd for `/clear` sets nothing, since
  that chat goes on in the same window, so `--orphans` never takes the workers of a coordinator that only
  cleared its context.

### One tmux core (2026-12-15)

crew and tgc's fleet each built their own tmux server, windows, clean environment and stop. `worker20` (Opus 5.5,
a crew worker of `orchestrator2`) measured the two at `aff8190` and moved what they share into one module,
`tmux_core.py`, on the coordinator's work order of 2026-12-15 (Alexander's go, about 18:45 CET).

What the two duplicated, with `scripts/crew` as `crew:` and `plugins/ancplua/skills/tgc/fleet.py` as `fleet:`:

| Part | crew | tgc's fleet |
| --- | --- | --- |
| tmux call | `crew:693`, `-L crew -f /dev/null`, the clean tool environment, 60 s timeout, a failed result instead of an exception (`crew:678`) | `fleet:316`, `-L tgc -f /dev/null`, the caller's environment less a denylist; `run` raises and has no timeout (`fleet:479`) |
| Server start | a `crew-start` window that runs `true` starts the server, the worker's window follows, then the start window goes (`crew:983`-`992`) | the first chat's `new-session` starts it (`fleet:337`), so on macOS that chat's window command stays the server's command line |
| Window command | `sh -c` with `env -i` and the allowlist, then `zsh -c`, which enters the folder with `cd --` (`crew:107`-`119`, `crew:376`) | `zsh -c 'unset …; exec agy …'` with `-c <folder>` (`fleet:321`-`339`), where tmux expands `#` |
| Environment | allowlist `KEEP_ENV` (`crew:72`): seven names, TERM from the pane, the mark | denylist (`fleet:49`-`50`, `fleet:310`): `CLAUDE*`, `ANTIGRAVITY*`, three API keys, `TMUX`, `TMUX_PANE`; everything else passed, a crew worker's `CREW_WORKER` too |
| Mark | `CREW_WORKER=worker<n>/<token>` on every process (`crew:81`) | none: `finish` finds the agy conversations by the prompt's first line (`fleet:808`), no process |
| remain-on-exit | in the call that makes the window (`crew:983`) | the same (`fleet:332`-`339`) |
| Stopping | interrupt, `kill-window`, three rounds over the marked and the window's processes, shared servers left (`crew:1102`-`1164`) | `kill-session` (`fleet:846`): what a chat started in the background ran on |
| Socket cleanup | `stop --all` and `--orphans` remove the dead socket file (`crew:1345`-`1352`) | none: after `finish` ended the last session, `/tmp/tmux-<uid>/tgc` stayed, and `crew ls` listed it as left behind (`crew:1052`) |
| agy's brain folder | after `conversations clean`, by the conversation the stream-json `init` line names (`crew:1206`) | the same quirk, by the conversations the marker finds (`fleet:861`-`865`) |

The choices weighed:

- (a) The fleet drives its chats through crew's command line, the rule that crew reads other tools only through
  their CLIs turned the other way; crew is on PATH on the Mac since dotfiles `4a95854`. Costs: crew starts
  one-shot workers (`claude -p`, `agy -p`), and the fleet's chats are interactive (`agy -i`): they stay after
  their report, so that the orchestrator can tell each which finding goes ahead (tgc's SKILL.md, step 5), which
  needs crew's interactive workers first (Open decisions). Each chat would become a `worker<n>` with its
  agent-mail name, its Vitals and ownership rules, and the refusal of a second worker in one checkout, which
  chats that share a workspace folder would each pass with `--shared`; a run of 23 chats would use 23 worker
  numbers of the day. The fleet's restart (`respawn-pane` on `restart.md`) and its session per run have no crew
  command. tgc ships in `ancplua`, which claude.ai's account holds, and would depend on a plugin the account
  doesn't hold; `verify.py`, which CI runs from tgc's folder alone, would need crew's folder or a fake crew, and
  would no longer prove the tmux side.
- (b) One module, kept as a byte-identical copy in both skill folders (`plugins/crew/skills/crew/scripts/` and
  `plugins/ancplua/skills/tgc/`), with a check in `scripts/check_skills.py`. Costs: two copies in the
  repository, so an edit lands twice; the check names the copies when they differ, and since both folders
  change, CI runs crew's tests and tgc's verifier. claude.ai's copy of `ancplua` carries one more script that
  does nothing there, as `fleet.py` already does. No dependency at run time, and each folder still works as a
  plain copy.
- (c) One module at the repository's root or in a third folder, imported by both: a skill folder copied alone
  would lose its core, against the rule that a skill folder is self-contained.

Chosen: (b), because the fleet's chats are interactive and crew's workers are not, because tgc must keep
working from a plain copy of its folder and on claude.ai's account copy without crew, and because the copy
costs one check while (a) would cost crew a mode it doesn't have yet and every chat a worker's bookkeeping.

What moved, and what stayed:

- `tmux_core.py` holds the allowlist (`KEEP_ENV`, `clean_env`, `tool_env`), the window command (`ENTER`,
  `window_argv`, which refuses an argument ending in `;`), `run` and `failure`, and a `Server` per socket:
  `tmux`, `windows`, `pid`, `open_window` (the start window, remain-on-exit in the same call), `end_window`
  (the interrupt, `kill-window` and the three rounds by mark and window, with `SHARED` and the doubt a tmux
  server raises) and `remove_dead_socket`, plus the pure process functions they use. crew's code for these moved
  verbatim; crew's own names (`START`, `windows`, `tmux`, `worker_processes` and the rest) still answer and its
  messages are the same, so its stop safety (marks, shared servers, owners) didn't change: its 114 tests passed
  before and after, with three of them now patching the core where the parts moved.
- crew keeps names, orders, agent-mail, owners, Vitals, records, the agy conversation by session and the
  renderer. The fleet keeps transcripts, prompts, the restart prompt, the conversations by marker and the Trash.
  Both still move agy's brain folder themselves: they find the conversation in different ways, and it is an agy
  quirk, not tmux.
- What changed for the fleet: its chats take the allowlist, so a crew worker's mark, the caller's identity and
  keys don't reach them; each chat carries `TGC_CHAT=<run>/<name>/<token>` (the token is `prepare`'s, in
  `meta.json`; `start` gives a run prepared before one); its server starts with `tgc-start`, its tmux client
  with the clean environment, so the server holds no mark or identity for later sessions; the folder goes to
  `cd --`. `finish` ends each window at once, as `kill-session` did (no interrupt), gives the chat's processes
  3 s, ends those that carry its mark, also ones in a session of their own, then removes the socket file of
  a server that ended; when something stays it exits 1 and keeps the agy conversations and the run folder, so
  `finish` again takes it up once it can end it; a tmux server a chat started keeps the chat's other marked
  processes in doubt, as it does for crew, so that server goes first. The socket follows `TMUX_TMPDIR` when the
  caller sets it (`Server(..., tmpdir)`), which `scripts/tgc_eval.py` uses to keep an eval's fleet in its throwaway
  root; crew passes none, as before.
- New checks in `verify.py` failed 8 times on `fleet.py` of `aff8190` (two of them only because the chat had no
  mark to compare): `CREW_WORKER` reached both chats, `finish` left five processes that the chats started in a
  session of their own running, a server the fleet started carried the caller's crew mark, the first chat's
  command line became the server's, and the socket file stayed. All pass with the core.
- `scripts/check_skills.py` lists the copies in `COPIES` and fails when they differ, when one is missing or a
  link, or when a copy of that name turns up anywhere in the repository that it doesn't list
  (`scripts/tests/test_check_skills.py`).
- A fresh reviewer read the first commit (`1f293dc`) and found, each fixed with a check: the fleet's tmux calls
  dropped `TMUX_TMPDIR`, so `tgc_eval.py`'s fleet would have aimed at the real `/tmp/tmux-<uid>/tgc` (its sandbox
  allows only sockets in the eval's root); `finish`'s message promised that running it again clears what a tmux
  server a chat started keeps in doubt; a second `start` gave a chat that already ran without a mark a token it
  doesn't carry; the copy check missed copies moved out of the skill folders and a copy replaced by a link;
  crew's `DEFAULTS` repeated the core's values without being read; and `verify.py` could end a reused pid.

Open: the fleet's chats are not crew's interactive workers. Once crew has those (Open decisions), the fleet could
start its chats through crew after all, and the copy in tgc would go.

### Gemini Helium workers and headless `docs-review` gate (2026-12-19)

On 2026-12-19 Gemini Helium (`gemini-helium`, default effort `xhigh`) joined the local Mac family alongside
Claude Code and Gemini Neon (`ANcpLua/vitals` `f980fd3`, dotfiles `38f0dac`). In side-by-side audits of public
documentation (`ANcpLua/nami/docs/deploy-railway.md`, 2026-12-19), Helium XHigh caught technical drift and leaked
internal notes that Neon had smoothed over. `crew` therefore gained two capabilities:

1. **`crew worker --helium`**: Launches a one-shot `agy --no-server --dangerously-skip-permissions` worker on
   `gemini-helium` at `xhigh`, mutually exclusive with `--neon`. Both `--neon` and `--helium` now pass
   `--no-server` so headless workers never attach to a shared agy server. `crew` names the worker `@worker<n>`
   in `agent-mail` (keeping `@helium-<folder>-<hash>` as an alias) and disposes of it with `crew stop` identically
   to Neon.
2. **`crew docs-review`**: Runs a headless, strictly read-only Helium XHigh review of changed documentation files
   against the repository's real source code before a documentation change lands.

What live probes on `agy 1.6.1` measured on 2026-12-19:

- `agy models` lists `gemini-helium-xhigh`, `gemini-helium-high`, `gemini-helium-medium`, and `gemini-helium-low`.
  `agy --no-server --model gemini-helium --effort low -p=...` succeeded in ~2 s.
- `agy --output-format json --json-schema <schema.json>` returns a single JSON object containing
  `structured_output`, `conversation_id`, `status`, `duration_seconds`, and `usage`.
- **Why `PreToolUse` hooks + workspace hash, not `--mode plan` or `--sandbox`**: In `agy -p`, `--mode plan`
  (with or without `--sandbox`) and `--settings '{"toolPermission":"request-review"}'` did not prevent
  `write_file` or `run_command` from creating files in the target workspace (`MUTATE=YES SHELL=YES`); pairing
  `--mode plan` with `--disable-slash-commands` warned that `--mode plan` had no effect. By contrast, starting
  `agy` in a disposable guard directory holding `.agents/hooks.json` with a `PreToolUse` hook (`crew
  _readonly-hook`) and passing `--add-dir <repo> --settings '{"trustedWorkspaces":[<guard>,<repo>]}'` hard-blocked
  `write_file` (`MUTATE=NO`) while allowing `read_file` across `<repo>` (`read_ok=true`, `write_blocked=true`,
  zero files added to `<repo>`).
- **Two-layer read-only contract**:
  - *Layer 1 (`PreToolUse` hook)*: `docs_review_hooks()` wires `<python> <script> _readonly-hook` to match `"*"`. It lets
    through the tools of `READONLY_ALLOW_TOOLS` (`finish` among them, which `agy --json-schema` invokes to emit
    `structured_output`, measured on `agy 1.6.1`, 2026-12-19), since 2027-01-01 a `run_command` rewritten to run in the sandbox
    of macOS (The hook, in Neon builds, Helium checks), and no other tool. Six names of retired IDE tools went out of the
    list on 2027-01-01, because 359 transcripts on the Mac had no call of them; agy 1.6.7 still offers three of the six
    (`find_by_name`, `grep_search`, `list_dir` in `init.tools`), and the readings of that day didn't ask for them.
  - *Layer 2 (objective workspace digest)*: `workspace_fingerprint` digests the folder the reviewer reads before and
    after `agy` runs; any change refuses the verdict with exit `2`. Since 2026-12-22 that folder is a snapshot and
    not the author's tree (docs-review reads a snapshot, below).
- **Loop and escalation**: `parse_docs_review_verdict` treats every finding that is not `minor` as unapproved even
  if the model set `approved: true` (until 2027-01-01 only `blocker` and `major`, so a `BLOCKER` passed). `crew docs-review` exits `0` when approved (or no doc files changed), `1`
  when changes are requested and `--round < --max-rounds`, `3` when `--round >= --max-rounds` (default `4`,
  escalate to coordinator/Alexander), `4` when the reviewer approved but a reviewed document has changed since the
  review began (since 2026-12-22), and `2` on any pre-flight/invocation error (invalid `--dir`, `--base`, `PATH`, or
  `--prior-findings`, missing `agy`), a failed snapshot, non-zero `agy` exit, invalid verdict JSON, or a reviewer
  that wrote.
- **Disposal**: `review_folder` removes the temporary folder that holds the guard directory and the snapshot, and
  whenever `agy` emitted a `conversation_id` (including error paths), `ask_reviewer` calls
  `cleanup_agy_conversation(cid)` for best-effort cleanup: signing the disposable conversation out of `agent-mail`
  if registered, running `agy conversations clean --yes <id>`, and moving its `brain/<id>` folder to the Trash.
- **Contracts**: `tests/test_contracts.py` checks that installed `agy` advertises `gemini-helium-xhigh`
  (`agy models`) and accepts `--no-server`, `--add-dir`, `--output-format`, `--json-schema`, `--print-timeout`,
  and `--disable-slash-commands` (`agy --help`). Under `CREW_CANARY_MODEL_TURN=1`, an additional canary
  (`test_crew_docs_review_readonly_hook_blocks_writes`) runs a real headless `gemini-helium` turn at effort `low`
  attempting to create one file via `write_file` and, since 2027-01-01, two more from a shell, and asserts
  `returncode == 0`, a boolean `approved` verdict, an unchanged `workspace_fingerprint(repo)`, that none of the
  three was created, and that the shell answered "not permitted", which is the sandbox (The hook).

### docs-review reads a snapshot (2026-12-22)

The first version let the reviewer read the author's tree and compared a digest of it before and after, to prove
that the reviewer had written nothing. An author who went on working changed the digest too. The verdict was then
refused ("workspace … was modified during read-only review") and the review ran again: 8 of 275 recorded runs, 6 of
them in the 24 hours before 2026-12-22 22:00, each up to five minutes long. At least twice an author made a worktree
by hand so that a review could finish. A warning to the author was considered and dropped: the review can do without
the author's tree, and the author can't.

`take_snapshot` now copies the tree first, and all that the reviewer reads and is told comes from the copy. The ways
to make one, each tried five times on a copy of nami with its build output (22,169 files, 2.8 GB; Git lists 969 of
them, 15 MB; ten changed, three of those staged, and five new), with Git 2.54 on an M4, medians of 2026-12-22:

| Way | Take | First `git status` | Remove | What a killed review leaves in the repository |
| --- | --- | --- | --- | --- |
| `git worktree add --detach`, then the uncommitted diff | 162 ms | 51 ms | 64 ms | an entry in `git worktree list`, until someone prunes it |
| shared clone, checkout, then the uncommitted diff | 175 ms | 48 ms | 61 ms | nothing |
| shared clone and a copy of the files Git lists | 243 ms | 51 ms | 60 ms | nothing |
| the same with each file as an APFS clone | 157 ms | 207 ms | 55 ms | nothing |
| APFS clone of the folder with `cp -c -R` | 3,247 ms | 216 ms | 1,129 ms | nothing |
| APFS clone of the folder in one `clonefile` call | 204 ms | 225 ms | 1,150 ms | nothing |

Chosen: the shared clone and a copy of the files Git lists.

- The worktree is a little faster and is the one way that leaves something in the repository.
- A diff applied to a checkout loses what was staged: the three staged files counted as unstaged in the copy. With
  the files and the index copied, `git status` says the same in both.
- A clone of the folder brings 21,000 files that nobody reads and that take a second to remove. In a linked worktree,
  where most reviews run, it also copies the `.git` file that points into the repository, so Git in the copy works on
  the repository: `git status` there wrote the worktree's real index (tried the same day).
- APFS clones of the single files are made faster and read slower the first time, about 60 ms more in all.

What the snapshot holds:

- A Git of its own that reads the repository's objects through `objects/info/alternates`, as `git clone --shared` sets
  it up, and has copies of the refs, HEAD, the index, the settings and the ignore rules. `borrow_git` puts it together,
  because `git clone` itself changed what it cloned (tried the same day): `origin/main` became the repository's `main`,
  a detached HEAD at the tip of a branch became that branch, a shallow repository came without what was only staged,
  and in the clone of its linked worktree `git log` failed.
- The settings, because line ends, filters and file modes decide what counts as a change: without them the review would
  have taken in documents nobody touched. They are a copy, because an author's `git push -u` writes the upstream there
  while the review runs.
- The files that Git tracks or would add, as they are in the tree, and submodules and other repositories inside it in
  the same way. A folder outside Git, with named documents, is taken for a repository without a commit.
- The text of a document that would stay behind: one that Git ignores and the author named, or a changed link that
  leads to an ignored file or out of the repository.
- Not what Git ignores. The prompt names those paths, up to 100, and `git check-ignore` for any other, so that the
  reviewer doesn't report them as missing.

A snapshot that would take more than 1 GiB (`docs_review_snapshot_bytes`) ends the review with exit `2`, so that a
document in a home folder outside Git doesn't fill the disk.

In all 39 checkouts on the Mac, linked worktrees, two sparse checkouts, one with a submodule and one with a detached
HEAD among them, `git status --branch`, both diffs, `git ls-files --stage`, the refs and the log said the same as in
the snapshot, and the checkout's index and Git folder kept their dates (2026-12-23; 63 ms to 1.2 s for a snapshot, the
longest with 5,853 tracked files).

What an approval covers, and what stays proven:

- At the end crew compares each reviewed document in the repository with the bytes in the snapshot. One that differs
  or is gone is named (`changed_since`), and an approval becomes exit `4`, `[REVIEW AGAIN]`. Findings keep exit `1` or
  `3` and name it too. `4` is a code of its own because `1` asks for fixes and `2` says that there is no verdict, and
  neither is so: the text was approved, and only the changed document needs another review. Changes elsewhere are not
  mentioned; the line `Files:` says what the approval covers.
- `workspace_fingerprint` digests every file, link and folder of the snapshot by path, mode and content, ignored ones
  too, and HEAD and the index as `git status` tells them. The rest of `.git` is left out: the first real run was
  refused because a hook of this Mac's setup notes a backup in the `.git` of the folder a command runs in. With the
  version before, that note went into the repository under review (one run of each, 2026-12-22).
- Findings name files by their path in the repository. The reviewer sees only the snapshot's paths, and nearly half of
  the recorded findings named absolute ones, so crew rewrites them (`with_repository_paths`).
- A review that crashes ends with exit `2`. Python's own code for that is `1`, which says that changes are requested.

What a review leaves: nothing in the repository, not even a rewritten index, which `git status` in the author's tree
used to cause. (Git may renew the date of an object that the snapshot borrows, as it did with a sparse index; that keeps
the object from being pruned.) Its temporary folder, `crew-docs-review-<pid>-…`, goes at the end and also on SIGTERM,
which `pkill` and a stopped background task send (Claude Code 2.1.356 kills the task 1.4 s later). Six guard folders of
that day's stopped reviews still lay in the temporary folder. What SIGKILL leaves there, the next review removes, by the
pid in the name.

The tests are the classes `Snapshot` and `DocsReviewIntegration` in `tests/test_crew.py`; the fake agy there lets an
author change the repository while the review runs, and records what the reviewer sees.

Open:

- A reviewer's write outside the snapshot would show nowhere; only the hook refuses it. Before, this held for
  everything outside the repository, and now for the repository too.
- The snapshot borrows the repository's objects. `git gc --prune=now` during a review could remove a commit that only
  the snapshot still names, after a rebase for example; the default keeps such commits for two weeks.
- What Git looks up by the place of the repository isn't found from the snapshot: settings that a user includes with
  `includeIf "gitdir:…"`, a file in `.git` that the settings include, and a filter's own file there, where git-crypt
  keeps its key. The last ends the review with exit `2` (tried with a stand-in). The Mac uses none of them.

### Open Neons (2026-12-27)

Alexander asked for Neons that start without a window and that they can still walk into while the Neon works. `agy -p`,
which a worker is, can't give that: a print run never comes onto the server that `agy`'s windows share
(antigravity.google/docs/cli/agent-view, read 2026-12-27), so it can only be watched until it ends.

Measured that day with throwaway chats on agy 1.6.4, by a session on the Mac that got the questions as a work order:

| Way | What happened |
| --- | --- |
| `agy -i` in a tmux window | On the shared server, in the window's folder. What was typed in `agy agentview` in the middle of a turn arrived. The window was ended during a turn, and the turn went on to its answer. `agy --server -r <id>` led back into the chat, still in its folder. |
| `CreateProject` for the folder, then `CreateConversation` with `projectId`, `title` and `model` | No window at all, right folder, title from the start. The model's name there is `gemini-4-neon-xhigh`. `CreateProject` is an internal call and writes a project file for each folder. |
| `agy agentapi new-conversation` | Works from a plain script, but has no flag for the folder: the chat works in a scratch folder of its own. |

Chosen: the tmux window. The flags that decide folder, model and effort are documented, the chat starts as any window of
Alexander's does, and `crew ls` and `crew peek` read what they always read. The second way is the one to take when the
window becomes a burden, which is one more agy process for each open chat; whether such a chat loads the folder's
`GEMINI.md` is not checked.

What follows from the measurements:

- **`--server`:** the chat is on the shared server, or agy fails. Without the flag it could be a chat that ends with its
  window, and nobody would see the difference before the window closes.
- **crew starts the server when none runs**, through zsh and without the chat's mark. The server keeps the environment of
  the shell that starts it for every chat on it, and `crew stop` finds processes by the mark.
- **`agy server run` is on the core's list of shared servers** (`SHARED` in `tmux_core.py`). Since `sharedServer` is
  `auto-start` on this Mac (2026-12-23), any `agy` in a worker's shell can be the one that starts the server. Its mark
  would have led `crew stop` to it, and with it to every Neon on the Mac.
- **`--settings '{"trustedWorkspaces":["<real path>"]}'`:** interactive agy waits at a trust question in a folder that is
  no exact entry of `trustedWorkspaces` in its settings; subfolders don't count. The flag answers it for one chat and
  leaves the file alone (agy 1.5.30, 2026-12-14; on the shared server 1.6.4). A contract test checks that.
- **The first prompt says everything** (`OPEN_PROMPT`): name and address, folder, who may write, where the report goes,
  that the chat stays, whom to ask. The chat has seen neither crew nor the conversation the order comes from. Its first
  step is `agent-mail join --name`, as in `neon <name>` of the dotfiles, because only a call from the chat's own shell
  starts the waiter that wakes it for mail.
- **A stop asks the server** (`ForceStopCascadeTree`). Ctrl-c ended the turn alone: a `sleep` the chat had left in the
  background ran on, and its end wakes the chat, which then goes on working. The call is internal, so when an update of
  agy takes it away, the stop says so, names the key in `agy agentview` that does it by hand, and exits 1.
- **Idle is not done.** The server calls a chat idle that waits for its own background command. An order is done when its
  report has come, and `crew ls` says `open`, never `done`.
- **`--all` and `--orphans` leave open chats**, because Alexander may sit in one. So they can pile up; `crew ls` lists them.
- **What was said stays** unless the stop gets `--delete`. That uses `DeleteConversation`, because after `agy
  conversations clean` such a chat still stood in Agent View and its brain folder was still there.

Tried on the Mac the same day, before the merge, by a Neon that `crew worker` started and that knew nothing beforehand
(agy 1.6.4, `812cc79`). The first chat was open after 25 s. It joined agent-mail first, worked in its folder, left `sleep
120` in the background and ended its turn, answered what was typed into it meanwhile, went on when the command ended,
reported to the chat that had opened it, and stayed. Mail woke it, and it still knew its first order. `crew stop` during
another `sleep 180` took 2 s; the command was gone, nothing came from the chat in the next four minutes, and the server
went on under the same pid. `--delete` left nothing of a second chat. The run found two faults, both mended:

- `crew enter` stopped at agy's trust question when it was typed in a folder agy doesn't know. It goes to the chat's own
  folder now and answers the question for it, as `crew open` does. `agy agentview` asks the same in such a folder.
- With a terminal on stdin, tmux refused to open a detached window for a `TERM` it has no entry for. Agents have no
  terminal there, so nobody had seen it, but Alexander does. The core gives the tools it runs no stdin now.

### Any name, any agy chat (2026-12-28)

The next day Alexander started a Neon by hand (`agy`, then `/rename probantforCrew1`) and asked how crew goes with that
one. It didn't: a name took small letters only, and `crew enter` knew only what crew had opened.

- **A name is what agent-mail takes as it stands:** up to 64 letters, digits, `_` and `-`. Small letters and 31 characters
  had no reason but caution. It begins with a letter, because tmux reads a number as a window's index. A contract test
  asks agent-mail's own rule (`validate_agy_name`), so that crew doesn't open a chat whose join is then refused.
- **Case doesn't count in a command** (`spelled`), as in agent-mail and on the Mac's disk, where `Px-Tako.json` and
  `px-tako.json` are one file. So a second chat can't have a name that differs in case alone.
- **`crew enter` looks a name up in agent-mail** when crew has no record of it, and opens that conversation the way it
  opens its own. Of two chats with one name it takes the one that runs, and when both run it prints the command for each.
- **It enters a chat that mail doesn't reach, too.** A restart of the server or an hour without a waiter ends a chat's
  registration, not its conversation. Only a run of `agy -p` is refused, with the command that opens it afterwards.
- **`crew stop` ends only what crew opened.** For another chat it names the keys in `agy agentview` that do it.

Tried on the Mac the same day, before the merge, by that very chat (agy 1.6.4, `dfc9b7a`). It entered itself from a
terminal in `/` while its own turn ran: the right conversation, in its folder, no question from agy, and `/detach` left it
working. A new `ProbantNr2` was `@ProbantNr2` at once, `crew enter probantnr2` led into it, a command typed there ran without
a permission question, and `crew stop PROBANTNR2 --delete` ended it while the server kept its pid. All 194 tests passed
there, contracts included. The run found two leftovers, both mended:

- After `crew stop NAME` of the last chat, `crew ls` listed the socket file of crew's own ended tmux server. Only `--all`
  and `--orphans` had removed it; now every stop does.
- The stand-in for agy's server in `tests/test_crew.py` outlived a test that failed early. It ends with its test's folder now.

Not built: cloud Neons. `agy --remote-agent -i` took a prompt and answered as Gemini Neon that day, so a window could open
one the same way. It has no agent-mail there, since the cloud has no tools of this Mac, and what it takes from the
subscription could not be told apart from other chats on the account.

### Neon builds, Helium checks (2027-01-01)

Alexander asked that day whether the commands weren't "ultra UX unfriendly", named `crew nh` as what would do instead of
`crew worker --neon`, `crew open NAME --helium` and `crew docs-review`, and gave `ref --help` as the yardstick: a list in which each
line is a question somebody has. Over the seven days before, Claude Code sessions on the Mac had called crew 549 times and
ref 428 times. The middle crew call had 76 characters and a worker another 1,789 for the order, against 49 for ref; most crew calls
were `docs-review`.

So `crew --help` has six lines, and everything that was a flag is a default there: the task is the argument, the report goes to the
chat that called, who writes has a worktree, the model and the effort are set. The commands from before go on beside it. New for
them is that `worker --neon`, `worker --helium`, `open` and `docs-review` refuse a checkout of somebody else, that `docs-review` stops at
a credential (both in What leaves this Mac), and that `enter` takes a Neon or Helium worker whose run is over.

**The turns (`cmd_run`).** The window of `crew n` and `crew nh` runs a process of crew's own. It starts Neon with `agy -p`. For
`crew nh` it then has Helium read the worktree (`helium_reads`, the same call as `crew h`) and gives the findings to the same
conversation with `agy -p --conversation ID`, at most three readings (`rounds` in `DEFAULTS`). On agy 1.6.7 such a second turn
took 19,783 of its 22,364 input tokens from the cache. Two chats that wait for each other's mail were the other way and need two
waiters, two orders and an end that neither can forget.

- **Helium starts each reading from nothing**, with Neon's answers to the last findings beside the whole change. Otherwise a
  point that Neon disputes with a reason would come back in every round.
- **crew sends the report, not Neon.** It then goes out also when Neon breaks off, when Helium can't read or when Neon has removed
  their own worktree, and its facts about the branch come from Git. It goes in the name of Neon's conversation
  (`ANTIGRAVITY_CONVERSATION_ID`, which agent-mail reads for every command of a chat), so it comes from `@worker<n>`. Whether it has
  gone out stands in crew's own record.
- **agent-mail hears of the order at the start and owes nothing for it** (`take_order`: `report-to @address`, then `report-to
  --standing`). So those above hear that somebody has started, they get the report too, and `agent-mail take-over` moves it. An order
  that is owed would make agent-mail's Stop hook remind Neon at the end of the first turn, and the answer to that reminder would be
  the turn's answer. What this costs: agent-mail doesn't hold back a coordinator's own reminder while such a worker works, as it
  does for `crew worker`.
- **`crew enter worker1` leads in once the run is over.** A conversation of `agy -p` opens on the shared server afterwards (tried on
  agy 1.6.7).
- **`crew worker --neon` and `--helium` run under the same process** with one turn, in place of a shell pipe with `tee` and a command
  that rendered agy's output. They report by themselves there, as before.

**A place of their own (`make_place`, `clear_place`).** The worktree lies in `~/.local/state/crew/worker<n>.tree`, outside the
repository, so that neither its `git status` nor its rule files show twice, and it begins at the last commit: a copy of what is not
committed would stand in the way of the merge. The branch is named by the task's first words, because `git branch` shows it for
longer than anybody remembers a number. At the end of a run an empty worktree goes with its branch. `crew stop` removes a worktree
whose files are all committed, keeps a branch with commits that no other branch has, here or on a remote, and keeps a worktree
with files that nobody committed; it names the commands that take or drop what stays. After a squash merge the branch stays, since
Git can't tell.

**What leaves this Mac.** All that agy reads goes to Google, and until that day nothing in crew stood in the way of somebody else's
repository or of a file with a password. Two checks since then. The first holds for every command that starts agy. The second holds
for what crew itself hands over: the copy that `h`, `nh` and `docs-review` have read, and the worktree of `n` and `nh`. `crew worker`
and `crew open` have agy work in the folder as it lies there, and go by the first alone.

- **Whose checkout it is (`google_may_read`).** A remote whose owner is neither `ancplua` nor `ancplua-attic`, where retired
  repositories go, refuses the start unless the call says `--foreign-ok`. Upper and lower case are the same, and the host doesn't
  matter. One such remote is enough, also an `upstream` beside an own `origin`: a private fork is still the other's code. A checkout
  without a remote passes, and a remote that is a folder on the Mac counts for where that one comes from. A repository of somebody
  else inside ours, such as a submodule, stays out of the copy without `--foreign-ok`. `crew enter` asks nothing, because it opens a
  conversation that exists.
- **What looks like a credential (`credentials`).** It stops the start with `file:line` and never with the value, in lines that no
  remote has yet: what ANcpLua has pushed has left the Mac already. Of somebody else's repository, and of one without a remote, every
  line counts. `gitleaks:allow` on a line says that it is none. Git's history is not looked through.

Scanning everything was tried first and would have blocked half of the checkouts, claude-skills, nami and RefTrace among them, with
examples in documents and test data. Measured that day on a table of 77 invented forms in which a credential stands in real projects
(from the tests of a scanner in TypeScript that another, private project of Alexander's has) and on the last 400 commits of 15
checkouts:

| Scanner | Forms found | Commits it would have stopped |
| --- | --- | --- |
| gitleaks 8.30.1 with its own rules | 2 of 77 | 6 hits in the last 300 commits of 7 checkouts |
| `CREDENTIAL` in `scripts/crew` | 64 of 77 | 10 of 2,906 |

gitleaks knows the tokens of providers and hardly a person's password. `pr-stage leaks` of the dotfiles knows tokens too, prints what
it found and wants a staged range. The scanner that the table comes from finds all 77, and is part of a tool that isn't installed
anywhere. In test code only a provider's token counts, because its passwords are invented.

**The hook.** Until that day a reader's shell command was read word by word: programs of a list, each without the options that
write. Before `crew h` was to read any code under it, sixteen lines were tried in a throwaway folder, and twelve passed and wrote
a file: `sort -o`, `uniq a b`, `sed 's/a/b/w file'`, `awk` with a pipe to `sh`, `cat <(…)`, `git grep -O`, `GIT_EXTERNAL_DIFF=…
git diff` and others. Mending them brought a longer check, and four readings of it by Helium ten more ways through, the last of
them zsh's `find . $'-\x64elete'`, which hides any word from any list. So the check went. The hook lets the command through with
`overwrite`, which agy 1.6 merges into the call before it runs (`docs/hooks.md` of its builtin skill `agy-customizations`), as
`sandbox-exec -p READER_SANDBOX /bin/zsh -fc '<command>'`. There macOS refuses every write but to `/dev/null`, the network,
signals to processes outside the sandbox, Apple events, nearly all services of the system, and every program outside
`READER_PROGRAMS` or from another folder than the system's, Homebrew's and Apple's developer tools, so `./rg` of a repository
doesn't run. All those lines and more run for real in `ReadersSandbox` of `tests/test_contracts.py`, and a canary has the real agy
try it. The reader gained by it: loops, variables and subshells work now.

`sandbox-exec` is deprecated and still what Claude Code's own sandbox stands on (README of
`anthropic-experimental/sandbox-runtime`, read 2027-01-01). Should it go, a reader's commands fail and nothing gets through. agy
lets a call through when a hook fails or is late, too: the hook had five seconds and takes 0.07, but 1.1 on the efficiency cores,
where a hot Mac puts long commands. It has a minute now, and one that can't start says no.

**Not built:** roles, a configuration file, colours, other models behind a letter, and `--model`, `--effort` or `--dir` for the short
commands. Who needs those has `crew worker`.

## Sources

- The mind map of 2026-12-14 (private claude.ai doc): https://claude.ai/artifact/Tpk1jZNwsWe5JuXKw8y7mT
- The report path test of 2026-12-14: a Claude worker was tracked by its `Report to:` line, a Neon worker
  was not until dotfiles `dfc33b5`.
- How `07baa2b` got through: the coordinator's and the writer's transcripts of 2026-12-05, traced on
  2026-12-14 (the coordinator wrote the line into the writer's work order and read the commit itself).
