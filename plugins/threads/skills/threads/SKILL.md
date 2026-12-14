---
name: threads
description: Use when an orchestrator on Alexander's Mac hands work to threads - Claude Code or Neon (agy) sessions in tmux that build while the orchestrator talks with Alexander - starting one with a work order, seeing which threads still owe a report, reading a thread's screen, or disposing of threads so nothing is left behind. Words that ask for it - start a thread, worker, delegate this, who still owes a report, dispose, threads ls. Mac only (tmux, agy, agent-mail, Vitals). Draft: nothing here runs yet; the design and its first slice are in docs/specs/threads.md of ANcpLua/claude-skills.
---

# threads

Draft of 2026-12-14. The design, the decisions and the first slice are in `docs/specs/threads.md` of this
repository. This plugin is not listed in the marketplace yet, so no session loads it.

## Two kinds of agents

A subagent runs inside your session and returns its result to you. A thread runs in its own session, has
its own agent-mail address and reports to you by mail. The spec's table says which to use when.

## Starting a thread

(First slice: `scripts/threads start`.)

## Reports

(First slice: `scripts/threads ls`.)

## Disposing of threads

(First slice: `scripts/threads dispose`.)
