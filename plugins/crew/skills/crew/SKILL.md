---
name: crew
description: "Use when a coordinator on Alexander's Mac hands work to other agents or wants a Neon running in the background: a one-shot worker in tmux (Claude Code, Neon or Helium via agy) that takes a work order, reports and exits; an open Neon with a name that works without a window, answers mail and can be entered at any time (crew open, crew enter, offener Neon, Neon im Hintergrund, headless and attach, hineinspringen); or the read-only Helium XHigh docs review before doc changes merge. Also to see who still owes a report, read a screen or dispose of them all. Words: crew, coord1, worker1, start a worker, delegate this, who still owes a report, crew ls, crew peek, crew stop, crew docs-review. Mac only (tmux, agy, agent-mail). For a subagent inside your own session use the Agent tool (Claude Code) or invoke_subagent (agy); for Neon chats that mine old transcripts use tgc; for competing Neon or Helium commit reviews use competitive-review. The design is docs/specs/crew.md of ANcpLua/claude-skills."
---

# crew

`crew` starts workers, opens Neons that Alexander can walk into, runs headless read-only Helium XHigh
documentation reviews, shows who still owes a report and disposes of them. `crew <command> --help` lists the
flags. On the Mac it is on PATH; elsewhere call `scripts/crew` in this skill's folder.

Before you change crew, read `docs/specs/crew.md` of ANcpLua/claude-skills: design, decisions, measurements.
`scripts/tmux_core.py` is a byte-identical copy of tgc's, so change both and run tgc's `verify.py` too. In
`tests/test_contracts.py` a failing contract means that a tool changed under crew; a failing canary means that
upstream fixed a quirk and the workaround its docstring names can go.

## Subagent, worker or open Neon

| You need | Take | It ends |
| --- | --- | --- |
| a short answer inside your own session | a subagent (below) | with its answer |
| one job done elsewhere, with a report by mail | `crew worker` | by itself, after its report |
| a Neon that stays, takes one job after the other, and that Alexander can enter and talk to | `crew open NAME` | when someone runs `crew stop NAME` |

Nobody can enter a worker while it runs, only watch it: `agy -p` never comes onto the server that `agy`'s
windows share.

A subagent runs inside your session and returns its result to you: Claude Code's Agent tool (Claude models)
or `agy`'s `invoke_subagent` (any enabled Gemini model on Alexander's Ultra account; on this Mac, Neon or
Helium per `docs/mac/agy.md`, including Helium subagents from a Neon chat). Use a subagent for short,
read-only or scoped work whose result you need in context. A worker runs in its own session with its own
agent-mail address and reports to you by mail; use it for building in its own checkout or worktree, long or
parallel work, and crossing harnesses (Neon or Helium from Claude Code, or Claude from `agy`). A worker here
is one-shot: one order, one report, then it exits.

## Starting a worker

```sh
crew worker [--neon | --helium] [--model M] [--effort E] [--dir DIR] [--report-to @ADDR] [--shared] [--list ID] < order.txt
```

It prints the worker's name, `worker1`, `worker2` and so on. Numbers count up within a day and skip every
name a tmux window, an agent-mail address or a file in `~/.local/state/crew/` still holds, because
agent-mail keeps an ended chat's address for 24 hours and a reused name would make a send ambiguous.

The order gets a line `Worker: worker<n>` and, when it names none, `Report to: @ADDR` from `--report-to`
or `$CREW_REPORT_TO`. The order needs no line asking for a report: agent-mail reads the `Report to:` line
when the prompt arrives and tells the worker to report, and its Stop hook reminds the worker once if the
report is still owed. All four workers of the checks on 2026-12-14 reported from that note alone.

- Claude: `claude --dangerously-skip-permissions --session-id <uuid> --name worker<n> -p -- <order>` in the folder, Opus unless `--model`
  says otherwise. Its agent-mail address is `@worker<n>`.
- Neon (`--neon`) or Helium (`--helium`): `agy --no-server --dangerously-skip-permissions -p=<order>` with
  `gemini-4-neon` (`--neon`) or `gemini-helium` (`--helium`) at `xhigh` unless the flags say otherwise, printing
  stream-json, whose first line names the agy conversation; the window shows it as text. `--neon` and `--helium`
  are mutually exclusive. `crew worker` waits (up to 60 s) until that line and agent-mail's entry for the chat
  exist, then runs `agent-mail join --name worker<n> @<neon|helium>-<folder>-<hash> [ref]`, so the agy worker is
  `@worker<n>` like a Claude worker, and its original `neon-` or `helium-` address stays an alias. If that fails,
  it says so on stderr and the worker runs under its generated address.
- `--list ID` adds a line to that Vitals checklist that names the worker, its model, its folder and the
  coordinator it reports to (`vitals checklist add`), and `crew stop` ticks it. A checklist `vitals
  checklist show` doesn't find starts no worker. Without `--list` crew doesn't touch Vitals.
- An order may start with `-`: both agents take it as the prompt, not as an option.
- One running worker per git checkout: two in one change each other's files, branch and index. crew
  refuses a folder whose checkout a running worker works in; give the new worker a worktree of its own
  (`git worktree add`) and pass it with `--dir`, or pass `--shared` when the two orders touch nothing in
  common.
- The worker starts with only `HOME USER LOGNAME SHELL LANG PATH TMPDIR` from your environment, so it
  runs on the sign-in under its own identity; zsh reads `~/.zshenv` again. `TERM` is the one tmux gives
  the pane, and `CREW_WORKER` is the mark `crew stop` finds its processes by. A Claude worker also gets
  `CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS=1`, without which it stops at an `rm` over a
  variable or glob, and `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` of 3 hours: `claude -p` waits that long
  after the last turn for the worker's own background tasks (a reviewer, a CI watch) instead of stopping
  them after 10 minutes, report unsent. A failed start removes its Vitals line again, or says that the line
  stayed.

## Several agents in one repository

Observed on 2026-12-27, when six Neon chats worked on Ward and RefTrace at the same time for half an hour:

1. **Split the files first, then start agents.** Ask by `agent-mail` who is there and settle which files each one
   edits, before the first subagent or worker starts. In Ward three chats started 11 audits for 4 topics, because most
   began before they had talked. Once each had its own files, no edits collided, and findings about another's files went
   to that chat by mail.
2. **One worktree for each agent that writes.** Other coordinators count too, not only your own workers. The three in Ward
   shared one checkout, and half-finished edits broke each other's builds. In RefTrace every writer had a worktree and
   its own pull request, and all six merged without a conflict.
3. **At the end, a Helium attacks the diff.** Give a fresh read-only subagent the finished diff and ask for concrete
   bugs with file and line, before the commit or the merge. In Ward this found seven bugs in one of the three parts,
   among them a stack overflow, after its tests had been written.

## Opening a Neon that Alexander can walk into

```sh
crew open NAME [--helium] [--model M] [--effort E] [--dir DIR] [--report-to @ADDR] [--shared] [--list ID] [< order.txt]
crew enter NAME
```

`crew open px-tako < order.txt` starts a chat that works with no window open and stays after its order. A Neon is an
`agy` chat on Gemini 4 Neon; it runs on Alexander's Google subscription and spends no API credit. It lives on the
`agy` server, one background program that all `agy` chats of this Mac share, so it goes on when a window closes, and
any terminal can open it.

- **Name:** any, such as `px-tako` or `probantforCrew1`: up to 64 letters, digits, `-` and `_`, beginning with a letter.
  It is the chat's mail address (`@px-tako`) and its title in `agy agentview`; case doesn't matter in a command. A name
  that `agent-mail` still knows is refused, also a day after its chat ended.
- **Order:** on stdin. crew puts a text before it (`OPEN_PROMPT` in `scripts/crew`) that tells the chat who it is,
  where it works, who may write to it and where its report goes. The chat knows nothing else, so write the order for
  someone who has seen none of your conversation: the goal, the files, what done means, what it must leave alone.
  With no order (`< /dev/null`) it says that it is ready and waits.
- **Report:** goes to the order's `Report to:` line, else to `--report-to`, `$CREW_REPORT_TO` or the chat that runs
  `crew open`. Opened from a plain terminal with none of these, it answers in the chat.
- **The next order:** `agent-mail send '@px-tako' '<text>'`. It still knows everything from before.
- **Alexander goes in** by typing `crew enter px-tako` in a terminal, or with `agy agentview` and that name, also in the
  middle of its work. `/detach` or closing the window leaves it working. An agent has no terminal to enter with; mail it.
- **A chat that crew didn't open** can be entered the same way: `crew enter` takes every name and address that
  `agent-mail list` shows for an `agy` chat, such as one that Alexander started with `agy` and named with `/rename` or
  `neon NAME`. When two chats have the name, it prints the command for each. `crew ls` doesn't list such a chat and `crew
  stop` doesn't end it; in `agy agentview`, `s` stops its work and F4 deletes it.
- **Working or done:** `crew ls` shows `open, working` or `open`. `open` doesn't mean done: a chat that waits for a
  command it left in the background shows it too, and wakes when the command ends. Its order is done when its report
  has come.
- **The end:** only `crew stop px-tako` ends it. `--all` and `--orphans` leave it, because Alexander may sit in it. The
  stop ends its work, commands in the background included, and signs it out of agent-mail. What was said stays in
  `agy`; `--delete` removes that too. If the server refuses, the stop says so, exits 1 and can be run again.

`crew open` takes about half a minute, prints the name, and on stderr how to reach the chat, how Alexander gets in and
what ends it: pass that on to Alexander. Exit 1 means
that no chat opened, or that it hasn't joined `agent-mail` within two minutes; the message says which, and
`crew peek px-tako` shows its screen.

## Headless Helium XHigh docs review

```sh
crew docs-review [--dir DIR] [--base REF] [--model M] [--effort E] [--round N] [--max-rounds N] [--timeout S] [--prior-findings FILE] [--json] [PATH ...]
```

Runs a disposable, headless `agy --no-server` review using `gemini-helium` at `xhigh` (`--round` defaults to
`1`, `--max-rounds` to `4`, `--timeout` to `300` s; defaults in `DEFAULTS`) to verify documentation changes
against the repository's real source code before a PR merges or a commit is pushed to `main`.

- **Scope**: When `PATH` arguments are omitted, auto-detects changed documentation files (`.md`, `.mdx`, `.rst`,
  `.adoc`, `.txt`, and extensionless `README`, `CHANGELOG`, `CONTRIBUTING`, `LICENSE`, `SECURITY`, `AGENTS`,
  `CLAUDE`, `GEMINI`) from `git diff <base>...HEAD` (when `--base` is passed) plus staged, unstaged and
  untracked working-tree changes. Exits `0` (skipped) when no documentation files changed. A document that Git
  ignores, or one in a folder outside Git, is reviewed when you name it as `PATH`.
- **Go on working**: the reviewer reads a copy of the tree as it was when the review began (tracked files with
  their uncommitted changes, untracked files that Git doesn't ignore, the Git history), so you and other sessions
  can edit, commit and switch branches meanwhile. An approval covers the documents it names, as they were in that
  copy. When one of them differs in your tree at the end, the result names it and is exit `4` instead of `0`.
- **Read-only**: a hook refuses every tool and shell command that could write, and the verdict of a reviewer that
  changed its copy anyway is refused. `agy -p --mode plan` and `--sandbox` did not stop writes (agy 1.6.1,
  2026-12-19), so the hook stays; its allowlist is `READONLY_ALLOW_BINS` in `scripts/crew`.
- **Exit codes**: `0` approved, or no documentation changed. `1` changes requested: fix the findings and run
  again with `--round <N+1>`, optionally with `--prior-findings FILE`. `3` the last round ended without
  approval: take it to the coordinator or Alexander. `4` the reviewer approved, but a document has changed since the
  review began: run again and name it as `PATH`. `2` the run itself failed or the reviewer wrote into its copy, and
  the message says which. When it names Helium's quota and the change can't wait for the reset that `agy usage` shows,
  have a fresh Claude agent compare the documents with the code (Agent tool, a type without Edit and Write; a
  `crew worker` can write), and say in the commit message who
  reviewed and why it wasn't Helium. Any `blocker` or `major` finding means no approval. `--json` prints the verdict as JSON:
  `approved` is true with exit `0` alone, and `changed_since` lists the reviewed documents that have changed.

## Reports and screens

- `crew ls [--json]`: each worker's harness, model, window state (`running`, `exited <status>`, and for an open Neon
  `open, working` or `open`), report
  (`owes @coord1 a report`, `reported to @coord1`) and agent-mail address. A window that another launcher
  started shows as `started outside crew`. Below them, what is left behind, each with the command that
  removes it: tmux socket files no server answers on (`rm <path>`), files in `~/.local/state/crew/` of a
  worker without a window (`crew stop <name>`; `spawn.lock` stays on purpose), and agent-mail entries of
  crew's workers marked live with no window or process behind them (`crew stop <name>`, or
  `agent-mail leave '@<address> [ref]'` when crew has no files of it). `crew ls` removes nothing.
  `--json` prints `{"workers": [...], "leftovers": [...]}`.
- `crew peek NAME [--lines N]`: the last N lines (1 or more, default 40) of the worker's screen, or of its
  log once the window is gone.
- `crew attach`: the tmux server `crew` in your terminal (Ctrl-b w lists the windows, Ctrl-b d leaves).

The report arrives in your inbox. An interactive coordinator ends its turn and lets the Stop hook's
waiter wake it. A coordinator that itself runs one-shot (`claude -p`) ends with its turn, so it keeps the
turn and checks `crew ls` in steps of 240 seconds or less; the mail comes with the hook output of its
next tool call.

## Disposing of workers

```sh
crew stop NAME [--delete] | --all [--owner '@ADDR [ref]' | --any-owner] | --orphans [--forget] [--grace SECONDS]
```

An open Neon ends only by its NAME (above); the rest of this section is about workers.

`--all` takes the workers that report to your chat or that it started, `--orphans` those whose coordinator
signed out of agent-mail or left its roster, and `NAME` takes that worker whoever owns it. A plain shell passes
`--owner @ADDR`, or `--any-owner` to take every worker. Without an answer from agent-mail, `--orphans` stops
nothing, and `--all` only with `--any-owner`. When you succeed another coordinator, run `agent-mail take-over @old` before you point
`@orchestrator` at yourself: only take-over moves its workers to you.

A stop interrupts the agent, waits up to `--grace` seconds (default 10), ends its window and processes, signs it
out of agent-mail, deletes an agy worker's conversation, ticks its Vitals line and moves its order, log and
record to the Trash. Shared servers the worker happened to start (`SHARED` in `scripts/tmux_core.py`: tmux, the
compiler servers, MSBuild nodes, gpg-agent) keep running, because other sessions use them, and crew names them.
A Claude worker's transcript stays.

Exit 1 means that something stayed: crew names it and keeps the worker's files, so end what it names and run
`crew stop` again. `--forget` moves the files to the Trash anyway, for when what stayed belongs to another
agent. How crew decides who owns a worker and finds its processes is in `docs/specs/crew.md`.
