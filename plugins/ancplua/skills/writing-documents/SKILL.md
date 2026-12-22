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
`ANcpLua/PRD-Template-Product-Requirements-Document` (clone it into a scratch folder; the Mac keeps no
clone, 2026-12-22). `templates/README.md` there says which form fits, where the filled document lives and
when it is complete. When the request reaches you from a hosted chat through the relay connector
(`Mac agents` or `Agents Relay`), use document-requests. In a chat without local file access, either draft
inline when Alexander asks for a draft or delegate through document-requests.

## Writing it

Read what exists before you ask: the repository and its docs, linked issues and pull requests, earlier versions
of the document, the official documentation of the tools. Ask Alexander, in one short message, for what no
source holds: the decision they want, the audience, a preference between options. When the audience or the goal
is unclear, show them the title and the section headings before drafting.

- Lead each section with its conclusion, then the reasoning and evidence.
- Take factual claims from their source, not from memory. Write what changes over time as a dated observation
  with its source ("as of 2026-11-28, the Claude Code docs say ..."), so a later reader knows what to recheck.
- A document is stale the moment it is written. Absolutes such as never, always, only and forbidden
  hide that; write the observation, its date and its reason instead. Give evidence rather than rank
  sources or people, so the reader can weigh it.
- Mark what you couldn't verify as unverified, with what would settle it.
- Name the owner or source of each decision, so the reader knows whom to ask.

Then have a fresh agent that hasn't seen this conversation answer two or three of the reader's questions from
the draft, and fix what it misreads or has to guess. Commit the file the way the repository's instructions say,
and update or remove any older document it replaces, so readers don't find two versions. If claude.ai has a page
titled `<repository folder> documents` that shows the document, publish it again as "Showing a document in the
browser" in the template README describes, because the page is a copy.
