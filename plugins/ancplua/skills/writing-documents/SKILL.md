---
name: writing-documents
description: "Use when writing or revising a document that people read: a spec, design or decision record, proposal, brief, report, guide, README section or post-mortem. Gathers the context from repositories and sources itself, verifies every claim with its source and date, drafts section by section and has a fresh reader test the result. The document lives as Markdown in the repository that owns its topic. For instructions aimed at agents (AGENTS.md, CLAUDE.md, skills), use editing-instructions."
---

# Writing documents people read

A document is finished when its reader can act on it without asking the author anything, and every
claim in it still holds when someone checks it.

## Where the document lives

Write it as a Markdown file in the repository that owns its topic, next to the code or decisions it
describes, and Git keeps its history. Don't put it in a chat reply or a hosted document editor unless Alexander asks for that.
A plain `.md` or `.txt` file needs nothing beyond this skill.

A feature spec, PRD or ADR starts from the forms in `templates/` of
`ANcpLua/PRD-Template-Product-Requirements-Document` (on the Mac under `~/RiderProjects`). Its README
says which form fits, where the filled document lives and when it is complete. When the request
reaches you from a hosted chat through the relay connector (`Mac agents` or `Agents Relay`), use
document-requests. In a chat without local file access, either draft inline when Alexander asks for
a draft or delegate through document-requests.

## 1. Gather the context yourself

Before asking anything, read what already exists: the repository, its README and docs, the code the
document describes, linked issues and pull requests, earlier versions of the document, and the
official documentation of the tools involved. Note for each fact where you found it and when.

Ask Alexander for what no source can give you: the decision they want, the audience, a
preference between options. Ask in one short message, after you've looked.

## 2. Skeleton first

Write the title, one sentence on who reads it and what they should be able to do afterwards, and
the section headings, each with one line on what it settles. Leave out sections the reader doesn't
need. When the audience or the goal is unclear, show Alexander the skeleton before drafting.

## 3. Draft section by section

- Lead each section with its conclusion, then the reasoning and evidence.
- Verify every factual claim before you write it: run the command, read the source, open the file.
  Write what changes over time as a dated observation with its source ("as of 2026-11-28, the
  Claude Code docs say ..."), so a later reader knows what to recheck.
- A document is stale the moment it is written. Absolutes such as never, always, only and forbidden
  hide that; write the observation, its date and its reason instead. Give evidence rather than rank
  sources or people, so the reader can weigh it.
- Mark what you couldn't verify as unverified, with what would settle it, instead of leaving the
  check to Alexander at the end.
- Name the owner or source of each decision, so the reader knows whom to ask.

## 4. Reader test

Give the draft to a fresh agent that hasn't seen this conversation, together with two or three
questions the intended reader would bring. Fix every place where it misreads the text, can't find
an answer or has to guess.

## 5. Finish

Commit the file the way the repository's own instructions say. In Alexander's repositories that is
`main`, pushed at once, except `ANcpLua/claude-skills` and `ANcpLua/RefTrace`, which take a pull
request because claude.ai syncs them on a merge. In the commit
message, say what you verified and what is still open. Update or remove any older document the new
one replaces, so readers don't find two versions.
