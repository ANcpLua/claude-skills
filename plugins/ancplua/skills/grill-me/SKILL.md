---
name: grill-me
description: "Use when Alexander says \"grill me\", types /grill-me, or wants a plan, design, rule set or decision questioned until both sides understand it the same way: questions in rounds, each with a recommended answer, and the decisions written into the files that own them only after Alexander confirms. Words that ask for it - grill me, grill-me, interview me, ask me the questions, stress-test my plan, go through each rule with me, one question at a time. Decisions bound for a CLAUDE.md, GEMINI.md or SKILL.md are written with editing-instructions; a spec, decision record or report people read, with writing-documents."
---

# Grill me

Question Alexander about a plan, a design or a set of rules until you both understand it the same
way. Alexander makes the decisions; you find the facts.

## The design tree

Each decision branches into the decisions that depend on it. The **frontier** is every open decision
whose prerequisites are settled, the questions you can ask now without guessing an answer you haven't
heard yet.

- Ask the whole frontier in one round. A question whose answer depends on another question of the
  same round belongs to a later round.
- After each round, compute the frontier again: an answer unlocks the decisions that waited on it, and
  it can also cut a branch or open a new one.
- A decision Alexander made earlier in the session stands. Ask it again only when new evidence
  contradicts it, and name that evidence.

## Facts are your job

Before a round, read the code, configuration, documentation and logs that answer the factual parts,
and put what you found into the question. Ask Alexander only for what no source holds: goals,
preferences, trade-offs, what they like or miss in what they've used. A lookup that is still running
holds back only the questions that depend on it; ask the rest now. In Claude Code a subagent with a
fresh context can run a long lookup while the round is open.

## Asking a round

In Claude Code use AskUserQuestion and in agy `ask_question`; their own descriptions give the format. Put your
recommendation first. Make each question stand on its own, with the thing it is about and what you found inside
it: while the dialog is open, Alexander may not see your earlier text or tool output. When the frontier holds
more questions than one call takes, start with those that unlock the most.

In claude.ai, Cowork and Gemini, or when agy lists no `ask_question`, write the round as numbered questions in
Markdown, each with your recommendation, worded so that "yes" accepts it.

`agy`'s built-in `/grill-me` also asks related questions in rounds with a recommended answer (`agy changelog`
`1.6.2`, 2026-12-22); this skill carries the same rules across every surface and adds upfront fact lookup,
confirmation before edits, and writing each decision into its owning file.

## Answers that don't fit the options

An answer may be free text that changes the question, asks one back or contradicts something
recorded earlier. Answer its question first. Name a contradiction with its source and date, then fold
the answer into the tree.

## Finishing

The session is done when the frontier is empty: every branch visited, nothing silently assumed. List
the decisions briefly (decision, reason, the file it goes into) and ask Alexander to confirm the list.
Change nothing before that confirmation. Then write each decision into the file that owns it and
report what changed, with the commits.

The rounds of the design tree follow the grilling skill in Matt Pocock's `mattpocock/skills` (MIT).
