---
name: writing-documents
description: "Use when writing or revising a document that people read: a spec, design or decision record, proposal, brief, report, guide, README section or post-mortem. Gathers the context from repositories and sources itself, verifies every claim with its source and date, and has a fresh reader test the result. The document lives as Markdown in the repository that owns its topic. For a spec, PRD or ADR asked for in a chat without that repository (claude.ai, Gemini Web), use document-requests; for instructions aimed at agents (AGENTS.md, CLAUDE.md, skills), editing-instructions."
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
(`Mac agents` or `Agents Relay`), use document-requests.

In a chat without the repository, a request to write the document here is a request for a draft: write it in the
chat and say that it isn't filed. To have it filed, a spec, PRD or ADR goes through document-requests, and any other
kind (a report, a guide, a post-mortem) as an ordinary job by mail (`mac-agents`), with the draft in it. Read public
repositories, the template's included, on github.com. From a private one Gemini Web's GitHub connector gives search
snippets and no whole files (2026-12-15): ask Alexander for **Import code**, or a Mac session by mail, and don't take
a snippet for the file.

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
the draft, and fix what it misreads or has to guess. Where you can't start one, as in a web chat, mail the draft
and the questions to a Mac session or have Alexander paste them into a new chat; answering them yourself is no
test, so otherwise say that it wasn't done. That reader tests whether the text is clear, not whether it is true:
a change to facts or commands also passes `crew docs-review` on the Mac before it is merged. Commit the file the
way the repository's instructions say, and update or remove any older document it replaces, so readers don't
find two versions. In Claude Code: if claude.ai has a page titled `<repository folder> documents` that shows the
document, publish it again as "Showing a document in the browser" in the template README describes, because the
page is a copy.
