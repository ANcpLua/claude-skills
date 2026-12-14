---
name: crew
description: Use when a coordinator on Alexander's Mac hands work to workers - Claude Code or Neon (agy) sessions in tmux that build while the coordinator talks with Alexander - starting one with a work order, seeing which workers still owe a report, reading a worker's screen, or disposing of workers so nothing is left behind. Words that ask for it - crew, coord1, worker1, start a worker, delegate this, who still owes a report, crew ls, dispose. Mac only (tmux, agy, agent-mail, Vitals). Draft: nothing here runs yet; the design and its first slice are in docs/specs/crew.md of ANcpLua/claude-skills.
---

# crew

Draft of 2026-12-14. The design, the names, the decisions and the first slice are in `docs/specs/crew.md`
of this repository. This plugin is not listed in the marketplace yet, so no session loads it.

## Two kinds of agents

A subagent runs inside your session and returns its result to you. A worker runs in its own session, has
its own agent-mail address and reports to you by mail. The spec's table says which to use when.

## Starting a worker

(First slice: `crew worker`.)

## Reports

(First slice: `crew ls`.)

## Disposing of workers

(First slice: `crew stop`.)
