---
name: crew
description: "Use when work on Alexander's Mac should go to Neon or Helium (Gemini), or when a change needs fresh eyes before it is committed or pushed: crew nh (Neon builds it, Helium checks it until it holds), crew n (Neon does it and reports), crew h (Helium reads what changed here, code and documents alike), crew alone (who is working, who still owes me a report), crew open and enter (a Neon who stays in the background and whom Alexander can visit), crew docs-review (documents against the code before a merge), crew worker (a one-shot Claude Code, Neon or Helium with a work order). Words: crew, let Neon build it, Neon soll das bauen, Helium gegenlesen lassen, delegate this, worker1, start a worker, who still owes a report, offener Neon, Neon im Hintergrund, hineinspringen, crew stop. Mac only (tmux, agy, agent-mail). For a subagent inside your own session use the Agent tool (Claude Code) or invoke_subagent (agy); for two reviewers who compete for bugs competitive-review; for Neon chats that mine old transcripts tgc."
---

# crew

Type `crew --help`: six lines for what one usually wants. `crew help <command>` tells more about one, `crew help all`
names the rest. On the Mac crew is on PATH; elsewhere call `scripts/crew` in this skill's folder. What stands here is what
the help can't say in a line.

| You want | Type |
| --- | --- |
| something built, and read by somebody else before you get it | `crew nh "<task>"` |
| something done or found out | `crew n "<task>"` |
| your own change read before it goes on | `crew h && git commit …` |
| to know who works and who owes you a report | `crew` |
| a Neon who stays, takes one job after the other, and whom Alexander can visit | `crew open px-tako < order.md` |
| Claude Code as a worker, or another folder, model or effort | `crew worker … < order.md` |
| documents checked in rounds, or a verdict as JSON | `crew docs-review` |
| a short answer inside your own session | a subagent: the Agent tool (Claude Code), `invoke_subagent` (agy) |

## Giving a task

- **Write it for somebody who has seen nothing of your conversation:** the goal, the files, what done means, what stays as it
  is. A sentence goes behind the command, anything longer on stdin.
- **Neon works from your last commit**, in a worktree and on a branch `crew/<first words of the task>` that crew makes. What
  you have not committed is not in there, and crew says so.
- **Go on with something else, or end your turn:** the report comes by mail to the chat that called and wakes it, also when Neon
  broke off. It names the branch, what Helium found, what Neon said to it and what is open. A chat that is itself a one-shot run
  (`claude -p`, a worker) ends with its turn, so it keeps the turn and looks with `crew` every 240 seconds at most.
- **Then** `git merge crew/…` and `crew stop worker1`. A stop loses nothing: commits stay on their branch and uncommitted files
  in the worktree, and crew says how to take or drop them. An empty worktree, and after a merge the branch, go by themselves.
- **Several in one repository:** settle first who edits which files. In December 2026 three chats started eleven audits on
  four topics in Ward because most began before they had talked.

## Having something read

- `crew h` reads what is not committed, else the commits that are not pushed. With `--base REF` it reads all that has changed since
  that commit. They read a copy, so you can go on working. It took 2 to 6 minutes on 2027-01-01 for 3 to 130 KB of diff: give the
  call ten, or run it in the background.
- **Exit 1 is a list of claims.** Check each against the code before you act on it. Exit 2 means that nobody has read it.
- `crew nh` lets Helium read at most three times. What is open then stands in the report, and is yours to decide.
- `crew docs-review` is the gate before documents merge: `crew docs-review --base origin/main`, after fixes again with `--round 2
  --prior-findings FILE`. Exit 3, no approval after the last round, goes to the coordinator or Alexander. When Helium's quota is
  spent (`agy usage`) and it can't wait, have a fresh Claude subagent compare the documents with the code, and say so in the
  commit.

## What leaves this Mac

All that Neon and Helium read goes to Google. So crew refuses a checkout with a remote that is neither ANcpLua's nor ancplua-attic's, unless you pass
`--foreign-ok` because its owner allows it. `n` (in Git), `nh`, `h` and `docs-review` also stop with `file:line` at what looks like a password or
token: in lines that ANcpLua has not pushed, and anywhere in a repository of somebody else or without a remote. That finds the usual
forms and not all, so keep out yourself what you know to be secret. When a hit is none, `gitleaks:allow` on its line says so.

## A Neon who stays

`crew open px-tako < order.md` opens a Neon on the agy server; without an order (`< /dev/null`) they wait for one. The name is their
mail address, and the next order goes there: `agent-mail send '@px-tako' '<text>'`. Alexander goes in with `crew enter px-tako`, in a
terminal, also in the middle of the work, and `/detach` leaves them working. Tell Alexander that line, since you have no terminal to
enter with. `crew enter` also takes a Neon whom Alexander started by hand, and a Neon or Helium worker whose run is over.

`open` in the list does not mean done: somebody who waits for a command of their own in the background shows it too. An order is done
when its report has come. Only `crew stop px-tako` ends them, `--all` and `--orphans` don't, and what was said stays unless you add
`--delete`.

## Ending many

`crew stop --all` takes your own workers, those that report to your chat or that it started; `--owner '@ADDR [ref]'` another
coordinator's, `--any-owner` all; `--orphans` those whose coordinator has signed out or left agent-mail's list. Exit 1 means that something stayed: crew
names it and keeps the worker's files, so end that and stop once more, or add `--forget` when it belongs to somebody else. Who
takes over from another coordinator runs `agent-mail take-over @old`, which moves the workers too.

## Before you change crew

Read `docs/specs/crew.md` of ANcpLua/claude-skills: design, decisions, measurements. `scripts/tmux_core.py` is a byte-identical copy
of tgc's, so change both and run tgc's `verify.py` too. In `tests/test_contracts.py` a failing contract means that a tool changed
under crew, and a failing canary that upstream fixed a quirk and the workaround its docstring names can go.
