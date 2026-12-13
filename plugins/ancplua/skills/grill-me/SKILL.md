---
name: grill-me
description: Use when Alexander says "grill me", types /grill-me, or wants a plan, design, rule set or decision questioned until both sides understand it the same way - questions in rounds, each with a recommended answer, and the decisions written into the files that own them only after Alexander confirms. Words that ask for it - grill me, grill-me, interview me, ask me the questions, stress-test my plan, go through each rule with me, one question at a time. In Claude Code the questions come as AskUserQuestion boxes, in agy through its ask_question tool; in claude.ai, Cowork and Gemini as numbered questions. When the decisions land in a CLAUDE.md, GEMINI.md or SKILL.md, write them with editing-instructions; when they become a spec, decision record or report people read, with writing-documents.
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

## A round in Claude Code

Use AskUserQuestion: up to four questions per call, two to four options each.

- Put your recommended option first and end its label with "(Recommended)".
- Make each question stand on its own. Name the thing it is about and what you found, inside the
  question: while the dialog is open, Alexander may not see your earlier text or tool output.
- Give each question a header of at most 12 characters. Use an option preview only to compare
  concrete alternatives, such as two layouts or two code snippets.
- With more than four frontier questions, ask the four that unlock the most and the rest in the next
  call.

## A round in agy

When `ask_question` is in your tool list, call it with one or more multiple-choice questions and
the same rules as AskUserQuestion above: recommendation first, each question standalone (check the
tool's schema for its current option format; if it is absent, fall back to the numbered Markdown
format below). Last check: `ask_question` present (agy 1.5.25 probe, 2026-12-06; still present in
agy 1.5.30, 2026-12-13).

## A round elsewhere

In claude.ai, Cowork and Gemini, write the round as numbered questions in Markdown, each with
its recommendation, worded so that "yes" accepts the recommendation:

```
**Q1 · <title>**: <the question, its options and what you found>
➡️ Recommendation: <your answer>
```

agy has a built-in `/grill-me` that asks one question at a time through its `ask_question` tool
(agy 1.5.25 probe, 2026-12-06; `/grill-me` still listed in agy 1.5.30, 2026-12-13); this skill asks
a whole round at once.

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
