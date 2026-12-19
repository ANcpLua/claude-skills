---
name: crew
description: "Use when a coordinator on Alexander's Mac hands work to workers - Claude Code, Neon or Helium (agy) one-shot sessions in tmux that build while the coordinator talks with Alexander - or runs a headless read-only Helium XHigh documentation review gate before merging doc changes: starting a worker with a work order, seeing which workers still owe a report, reading a worker's screen, running crew docs-review, or disposing of workers so nothing is left behind. Words that ask for it - crew, coord1, worker1, start a worker, helium worker, delegate this, hand this to a worker, who still owes a report, crew ls, crew peek, crew stop, crew docs-review, helium docs review, dispose of the workers. Mac only (tmux, agy, agent-mail). For a subagent inside your own session use the Agent tool; for Neon chats that mine old transcripts use tgc; for competing Neon Low commit reviews use competitive-review. The design is docs/specs/crew.md of ANcpLua/claude-skills."
---

# crew

`crew` starts workers, runs headless read-only Helium XHigh documentation reviews, shows which workers still
owe a report and disposes of them. Its command line is
`scripts/crew` in this skill's folder, `plugins/crew/skills/crew/scripts/crew` in ANcpLua/claude-skills.
On the Mac the dotfiles put it on PATH as `crew`, a link to that file in the clone
`~/RiderProjects/claude-skills` (since 2026-12-15); elsewhere call it by its path. Its tests run from this
folder with `python3 -B -m unittest discover -s tests -v`: `tests/test_crew.py` against fake agents on a
private tmux server (the tmux ones need tmux and zsh), and `tests/test_contracts.py` against the tools
installed on this Mac. The tmux server, the workers' windows, their clean environment and the stop are
`scripts/tmux_core.py`, which tgc's skill folder carries as a byte-identical copy for its fleet: change both
together and run tgc's `verify.py` too (the repository's `scripts/check_skills.py` fails when they differ). The
design, its decisions and their dates are in `docs/specs/crew.md` of that repository.

## Contracts and canaries

`tests/test_contracts.py` checks what crew assumes about the tools it doesn't own: tmux, agy, Claude Code,
agent-mail and Vitals. A contract that fails means a tool changed under crew. A canary switches a workaround
of crew's off and expects the quirk it works around, so a canary that fails means upstream fixed the quirk
and the workaround its docstring names can go. A test skips when its tool is missing, and the module skips off
macOS. Run them alone with
`python3 -B -m unittest discover -s tests -p 'test_contracts.py' -v` (about 7 s); the two model-turn
canaries (the Neon brain-folder canary and the Helium `crew docs-review` read-only hook canary) run only with
`CREW_CANARY_MODEL_TURN=1` (raise `CREW_CONTRACT_SECONDS` above its default 240 if needed). No test starts a
tool call after `CREW_CONTRACT_SECONDS` while the cleanups still run, and a private tmux server ends once the
test process is gone, also a killed one. A run makes
agy write its logs and caches under `~/.gemini` and check for an update (the spec's Built to last).
`mac-versions` runs the module from the clone whenever it runs, as its row `crew (test_contracts.py)`.

## Subagent or worker

A subagent runs inside your session and returns its result to you; use it for short or narrow work whose
result you need in context. A worker runs in its own session with its own agent-mail address and reports
to you by mail; use it for building, long or parallel work, and anything Neon or Helium does. A worker here is
one-shot: one order, one report, then it exits.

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

- Claude: `claude --session-id <uuid> --name worker<n> -p -- <order>` in the folder, Opus unless `--model`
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
  untracked working-tree changes. Exits `0` (skipped) when no documentation files changed.
- **Read-only enforcement** (measured on `agy 1.6.1`, 2026-12-19): `agy -p --mode plan` and `--sandbox` did not
  block file writes or mutating shell commands. Instead, `crew docs-review` starts `agy` in a disposable
  temporary guard directory containing `.agents/hooks.json` (`docs_review_hooks()` runs
  `<python> <script> _readonly-hook` as a `PreToolUse` hook matching `"*"`) and grants access to the repository
  via `--add-dir <repo>` and `--settings '{"trustedWorkspaces":[...]}'`. The hook allows read-only inspection
  tools (plus `finish`, the terminal tool `agy --json-schema` calls) and allowlisted read-only shell commands
  (`READONLY_ALLOW_BINS` in `scripts/crew`, e.g. `cd`, `rg` without `--pre`/`--pre-glob`, `grep`, `cat`,
  `head`, `tail`, `find` without `-delete`/`-exec*`/`-ok*`/`-fls`/`-fprint*`, `sed` without `-i`/`-f`, read-only
  `git` subcommands), hard-denying every other tool and mutating shell construct (unquoted `>` other than
  `/dev/null` and fd-dups such as `2>&1`/`1>&2`, subshells, multiline commands, background `&`). Before and after
  the run, `workspace_fingerprint()` hashes `git status`, staged/unstaged diffs, and untracked file contents
  (with a size+mtime fallback outside git) and refuses the verdict (exit `2`) if anything changed.
- **Loop and exit codes**: Helium returns structured JSON via `agy --output-format json --json-schema`
  (`approved`, `summary`, `findings` with `blocker`, `major`, `minor`). Any `blocker` or `major` finding forces
  `approved: false`. With `--json`, `crew docs-review` prints a normalized JSON wrapper (`approved`, `skipped`,
  `escalated`, `round`, `max_rounds`, `model`, `effort`, `files`, `summary`, `findings`, `conversation_id`,
  `duration_seconds`, or `error` on exit `2`).
  - `0`: approved (or no doc changes).
  - `1`: changes requested (`--round < --max-rounds`); fix the findings and rerun with `--round <N+1>` (optionally
    passing `--prior-findings FILE`) until `crew docs-review` exits `0`.
  - `3`: max rounds reached (`--round >= --max-rounds`, default `4`) without approval; escalate to the coordinator
    or Alexander rather than looping forever.
  - `2`: pre-flight/invocation error (invalid `--dir`, `--base`, `PATH`, or `--prior-findings`, missing `agy`),
    non-zero `agy` exit, invalid verdict JSON, or workspace mutation detected.
- **Cleanup**: `cmd_docs_review`'s `finally:` block always removes the temporary guard directory and, whenever
  `agy` emitted a `conversation_id`, runs best-effort disposal (`cleanup_agy_conversation()`): signs the
  conversation out of `agent-mail` if registered, runs `agy conversations clean --yes <id>`, and moves its
  `brain/<id>` folder to the Trash.

## Reports and screens

- `crew ls [--json]`: each worker's harness, model, window state (`running`, `exited <status>`), report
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
crew stop NAME | --all [--owner '@ADDR [ref]' | --any-owner] | --orphans [--forget] [--grace SECONDS]
```

`--all` takes the workers of one coordinator: those that report to it and those it started. crew records
both when it starts a worker (`report_to`, `started_by` in `crew ls --json`), with the agent-mail session
and ref each named then, and compares chats by that session. A worker also belongs to the chat its own
entry in agent-mail's roster reports to now (`reportTo` of `agent-mail list --json`), so after
`agent-mail take-over @old` the successor's `--all` takes the workers that reported to `@old`; a chat that
only took `@old`'s name or alias takes none of them. Only take-over moves workers: when `@orchestrator`
names another chat, that chat gets the reports, and the workers stay the chat's the alias named when they
started, so the new one stops them only by `NAME`. Run `agent-mail take-over @old` before pointing the
alias at the successor: take-over moves an `@orchestrator` worker only while the alias still names `@old`.
No name takes a worker whose chats are still in the roster. `--owner @old` for a chat agent-mail no longer
lists compares that name with the names the records kept, and a `[ref]` given with the refs they kept.
Without `--owner` the coordinator is the chat crew
runs in, which agent-mail knows by its session, and `$CREW_REPORT_TO`. A plain shell that has neither
stops nothing until it passes `--owner @ADDR` or `--any-owner`, which takes every worker, also one
started outside crew. A worker named by `NAME` is stopped whoever owns it. An agy chat started from a
Claude Code chat carries both chats' sessions, and the nearer process decides which chat runs crew, as in
agent-mail. A name several chats share reaches none of them until its `[ref]` picks one: `crew worker`
starts no worker that reports to it, and `--owner` or `$CREW_REPORT_TO` stop nothing. Without an answer
from agent-mail, or with an empty roster, `--all` stops nothing and exits 1; `--any-owner` asks no owner
and goes on.

`--orphans` is the sweep: it takes a worker only when its coordinator is provably gone, that is, no chat
that owns it (as `--all` decides, by session) is in agent-mail's roster, or each such chat there signed
out (`signedOut`, set by Claude Code's SessionEnd except for `/clear`, by `agent-mail leave`, and for an agy chat
by a presence lock file no process holds; since 2026-12-15). agent-mail
drops a chat 24 hours after its lease ended. A listed chat that did not sign out counts as present
whatever its `live` and `reachable` say: agent-mail renews a lease only on the chat's own hooks and its
idle waiter, so a coordinator over an hour in one tool call, or idle over a day, is neither. A listed
hosted chat (`@cloud-…`) counts as present too.
Without an answer from agent-mail, or with an empty roster, it stops nothing and exits 1. A worker whose
record doesn't say which chat is its coordinator stays and is named: one started from a plain shell for a
`$CREW_REPORT_TO` no chat had, or one whose report went to such a name and whose own roster entry is gone.

For each worker, one after another, under the lock `crew worker` takes, so no worker starts under its name
meanwhile:

1. An interrupt (Ctrl-c), then up to `--grace` seconds (default 10) for the agent to end, so `heavy` slots,
   child processes and its own end hooks get their turn. Then the window ends.
2. Its processes go: the window's processes, taken before the interrupt, every process whose environment
   carries the worker's `CREW_WORKER` mark, and every process below one, also one it left in the
   background or in a session of its own. crew waits up to `--grace` seconds again, then sends SIGTERM and
   SIGKILL, 3 seconds each, and compares each process's start time before a signal, so a process ID the
   system gave to another process is left alone. A second round ends what the first one's processes
   started meanwhile, and a last look counts what the second one's started as still running. crew's own
   tmux server is never a worker's process. A shared server or daemon the worker started first (a tmux
   server, the Roslyn or Razor compiler server,
   an MSBuild node, a Gradle or Kotlin daemon, gpg-agent, ssh-agent, an ssh connection master, git's
   fsmonitor daemon) carries the mark too, but other sessions use it: crew leaves it and everything below
   it running and names it. A tmux server passes the mark to every session it runs, also other agents', so
   when the worker started one, crew ends only the window's processes, names the other marked ones and
   exits 1. A tmux client, such as a `crew ls` in the window, is no server. On macOS `ps` shows no
   environment for Apple's own programs (seen 2026-12-14), so one such as `sleep` whose parent already
   ended is not found, unless an earlier stop named it.
3. `agent-mail leave @address [ref]` signs it out of the roster at once.
4. A Neon or Helium worker's conversation is deleted with `agy conversations clean --yes <id>`, and the brain
   folder agy leaves behind goes to the Trash.
5. Its Vitals line (`--list`) is ticked, once the rest is gone; while something stays, the line stays open.
6. Its order, log and record go to the Trash. If something stayed (below), they stay too, and the record
   notes the processes that still ran and whether the agy conversation is already deleted, so another
   `crew stop` still knows the worker and can finish the job. When what stayed can't go,
   such as marked processes that are another agent's, `--forget` moves the files to the Trash anyway and
   leaves the rest as it is.

Claude Code keeps a Claude worker's transcript like any session's: transcripts are how a coordinator's
and a worker's steps are traced afterwards (the spec's Sources did that on 2026-12-14). `--all` and
`--orphans` leave the window crew itself runs in, and remove crew's own `crew-start` window that a failed
start left and its tmux socket file when a connection to it is refused. Without
`ps` or `tmux` on PATH, `crew stop` stops nothing and says why. It exits 1 when something stayed behind:
its window, a process, the agent-mail sign-out (also when agent-mail did not answer, or when an agy
worker's log names no conversation), the agy conversation, the Vitals tick or a file.
