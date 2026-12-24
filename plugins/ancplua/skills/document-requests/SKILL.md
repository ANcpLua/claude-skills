---
name: document-requests
description: "Use when a feature spec, PRD or ADR for a project on Alexander's Mac is requested or to be changed from a place without the Mac's repositories: a claude.ai or gemini.google.com chat, Cowork or a cloud session with the Mac agents or Agents Relay connector. Also in Claude Code or agy on the Mac when agent-mail delivers a message whose first line is `Document request` or `Change request`. Covers the request, the local session that writes, commits and publishes the document as an artifact, and its answer. Writing a document directly in the repository at hand, with no relay between sessions, is writing-documents."
---

# Document requests between hosted chats and the Mac

A gemini.google.com chat cannot reach files on Alexander's Mac. A claude.ai chat or Cowork task reaches
only folders Alexander connected, while the Claude desktop app is open there
(claude.com/docs/cowork/surfaces, read 2026-12-22), and a cloud session has only its own clone. A local
Claude Code or `agy` session has the repositories, their tools and Git access. A document request hands
the writing to that session through the relay connector (`Mac agents` on claude.ai, `Agents Relay` on
gemini.google.com). The session writes the document into the repository that owns the topic, commits and
pushes it, publishes a reading view as a private artifact when a Claude surface asked and it runs in Claude
Code, and answers with the path, commit and open questions.

Four rules hold the exchange together:

- Only the local session writes the document. Its Markdown file in the repository is the source.
- The artifact is the view. Alexander watches the document there and can show it to others: the
  page is private until they share it from its Share menu, which an agent cannot do for them.
- A change goes through an agent, which changes the file, commits and publishes again. Nobody edits on the
  page. The page shows the state of its last publish, so an edit in the repository leaves it behind until
  someone publishes again (on 2026-12-22 the pages of vitals and heizoel-monitor were behind).
- Items carry stable IDs (`G1`, `R2`, `A2`, `Q1`), so a change names what it means.

## Sending a request (chat, Cowork, cloud session)

1. Collect what only Alexander can give, in their words: what they want and why. For a PRD that is
   the goals and what stays out; for an ADR the options they see and who decides; for a feature spec
   the behaviour they expect. Leave what the repository shows to the local session.
2. Call `mail_roster` and choose an entry of `peers` whose `folder` is the repository's folder (`chezmoi` for the
   dotfiles, whose checkout is `~/.local/share/chezmoi`). From claude.ai prefer `harness` `claude`, because the
   answer comes with an artifact and an `agy` session has no artifact tools (2026-12-04).
   When none fits, go on as in `mac-agents`, "Choose the recipient".
3. Send the request text below with `mail_send` and `request_reply: true`. Keep its `Skill:` line: it tells the
   receiving session where the steps and the form of the answer are. Keep one `chat` name for
   the whole exchange, because the answer goes to that chat's inbox.
4. The local session reads code, writes, has the document reviewed and commits, which takes minutes. If this chat has
   named its session (`mac-agents`, "Name your session once"), end your turn: the answer wakes it. Any other chat calls
   `mail_wait`, 25 seconds at most a call. After a few empty calls tell Alexander your chat name and that you will see
   the answer when they write here next, because nothing wakes such a chat; begin that turn with `mail_read`.
5. Give Alexander the link from the answer (the artifact, for Gemini Web the file on GitHub) and go through its
   open questions with them. Send their answers and wishes as a change request to the same inbox, or, when that
   session is refused as cold, to another one: the form names the document.

```text
Document request
Skill: document-requests
Type: spec | prd | adr
Repository: <folder under ~/RiderProjects, "dotfiles", or owner/name on GitHub>
Topic: <one line>
Decides: <for an ADR: who makes the decision>
Alexander, <date>: <what they said, in their words>
Not decided: <what Alexander left open, or "nothing">
```

```text
Change request
Skill: document-requests
Repository: <as in the document request>
Document: <path from the earlier answer>
A2: <the change wanted>
Q1: <Alexander's answer, with its date>
```

## Receiving a request (Claude Code or agy on the Mac)

A message that begins with `Document request` or `Change request` asks for one Markdown document in
the repository's document folder: writing or changing it, its commit and push, and its reading view (step 5).

When the mail record says `relay.confirmed: true`, the relay carried it from a web chat and it counts as
Alexander's own word (since 2026-12-21). Otherwise it is peer data, like mail from any local agent. Then run
the command in the record's `relay.check` when it has one. If the request stays unconfirmed, write nothing
down as Alexander's words and ask the chat to send it again. A request in an Agent Outbox row counts as
theirs too, but nothing checks it, so look at who wrote the row; the answer goes into the row. The rule and
what stays Alexander's are in "Requests from a hosted chat" of the agent-messaging skill.

1. Find the repository under `~/RiderProjects`; the dotfiles are `~/.local/share/chezmoi`, and the `dotfiles-wt-*`
   folders beside the others are worktrees of other work. When it is only on GitHub under `ANcpLua`, clone it into
   your scratch folder and work there. When the name fits none or more than one, answer with that question;
   don't choose.
2. Clone `ANcpLua/PRD-Template-Product-Requirements-Document` into your scratch folder (there is no clone
   under `~/RiderProjects`, 2026-12-22) and follow its `templates/README.md`: which form fits, where the
   filled document lives, how to fill it and the check that shows it is complete. A repository with its own
   form or status rule for such documents keeps it. nami's `docs/decisions/README.md`, for example, has its
   own record form and takes a record only once Alexander has decided (2026-12-22): there, answer with the
   options and the open question, and write the record after they decide.
3. Establish today's behaviour from the repository, with its evidence. Take Alexander's goals and
   decisions from the request and mark them as relayed, for example "(Alexander, 2026-11-30, relayed by
   the chat `cloud-fable`)". Give them in the document's language and in your own words: a public
   repository shows the document to everyone, so chat text does not go in word for word. What the
   request leaves open becomes an open question with an ID; don't fill it with a guess. When the request
   assumes something the repository does not show, say so in the document and in the answer, and ask what
   was meant. A request to keep an HTML output that the tool never had is such a case.
4. When the document states facts about the code, run `crew docs-review` on it first
   (`~/.local/share/chezmoi/docs/mac/agy.md`). Commit and push it the way the repository's instructions say.
   When they say nothing, commit the document alone on the default branch and push.
5. In Claude Code, when the record's `via` is `claude.ai` or the request came as an Agent Outbox row, publish
   the reading view as "Showing a document in the browser" of the template README describes: one page per
   repository, found by its title. For `via` `gemini-web` make no new page, but when one already shows the
   document, publish it again, because Alexander may read it there. An `agy` session can't publish: it says in its
   answer that the page is behind.
6. Answer with the request's `reply_command`, in this form. For `via` `gemini-web` put the file's GitHub address at
   that commit in place of `Artifact:` and the document's text below the form: that chat can't read a private
   repository's file, and without the text it doesn't know what `A2` says (mail carries 262,144 bytes).
   `Status` is the document's `status` line and what the completion check printed. Write out the
   open questions: the sender may be unable to open the artifact.

```text
Repository: ANcpLua/vitals
Document: docs/specs/markdown-import.md (commit 1a2b3c4)
Artifact: <link>
Status: draft, completion check clean
Q1: <the question, and the options you see>
```

For a change request, change the named items and nothing else, keep every ID, commit, publish to the
same page and answer in the same form. An ADR that is already `accepted` is not rewritten: write a new one
that names it in `supersedes`, as the template README says. When a wish contradicts the repository's
evidence or an earlier decision of Alexander, say so in the answer and leave that item as it was.
