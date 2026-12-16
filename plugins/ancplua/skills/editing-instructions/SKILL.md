---
name: editing-instructions
description: "Use when writing or revising instructions for agents: AGENTS.md, CLAUDE.md, GEMINI.md, a SKILL.md, a skill's description or frontmatter, a plugin manifest, setup steps, or the rules whiteboard on which Alexander ticks new rules before they go in. Also when a skill does not load and its description has to trigger better - words like skill description, trigger, loads the skill, rule file. Load it before drafting, also for a description pasted into the chat: it holds what harnesses enforce (1,024 characters, the allowed frontmatter keys, how a skill is chosen) and how a rule stays true (checked against its source, dated, kept with its owner). For documents people read use writing-documents."
---

# Editing agent instructions

The reasons behind these rules (interpretation as a side effect, deciding by evidence and reversibility,
halting with a budget, the shared ledger, testing an instruction on its reader) are in
[references/agent-maintained-systems.md](references/agent-maintained-systems.md). Read it when a rule
here seems to get in the way, before working around it.

Read the current instruction and the source it describes. Check paths, commands and installed behavior. When the evidence has changed, correct or remove the original line and any copies that point readers elsewhere.

Keep recurring procedures in a skill that loads when that work starts. Keep product facts with the code, machine-wide setup in the dotfiles, and a short pointer wherever a reader needs to find the owner. Link each harness to the canonical skill directory.

Write a default as a default. Give the reason for a restriction. For a workaround or limit that can change, include the date of the observation and what to check before removing it. For example, when two clients share a rate-limited endpoint, name the observed limit and the existing client to reuse. A later agent can measure the limit again.

An instruction is a snapshot and starts going stale when it is written. Words such as never, always, only, must and forbidden hide that, and a later agent keeps following them after they stopped being true. Write what was observed, when, and why it matters, so the reader can tell when to look again.
Who asked for a rule goes into the commit message that adds it; the instruction states the rule and
its reason, without "(Alexander, date)" or "Alexander decided".

A rule that makes an agent stop and ask spends Alexander's attention every time it fires. Name the stops that are wanted and what each one protects: an approval only Alexander can give, a wall only they can pass, damage no tool can undo. Leave every other call to the agent and say how it reports one, for example "name the call and its reason with the action". A stop written by kind of decision ("pause at intent forks", "check before important changes") also fires on calls the agent can make and take back. On 2026-12-09 such a rule had a session ask whether to keep or delete a component that git could restore; the answer was that a useless thing needs no replacement before it goes. Anthropic's post "Unhobbling agent harnesses" (claude.dev/blog, 2026-12-08, read 2026-12-09) comes at the same goal from the other side: it names the kinds of stops to avoid and keeps the required approvals.

Write coordination between agents as reasons, not as ranks. "Commit your files by name, because other sessions share this working tree" lets any agent decide well; "only the orchestrator commits" or "subagents must not push" gives it a rank it can't check. A role written into a document ("Judge", "Verifier") or a count of agents that agree carries no weight of its own. Settle a disagreement with concrete evidence: test output, compiler diagnostics, compiled API metadata, dated sources. When a genuine choice is still open, the agent working directly with Alexander makes it on their behalf and keeps the work moving. The same goes for sources: instead of "this file wins" or "binding", give the evidence and its date, so a reader can weigh two statements against each other.

## Names and surfaces

These instructions serve one developer, Alexander, who uses they/them. Name them Alexander rather than
"the human", "the owner", "the user" or "the person"; where a condition holds for anyone working alone,
write "a solo developer". `ancplua` is their handle on GitHub and in accounts, and "admin" belongs to
the Anthropic API and Console (admin keys, roles). Claude is they/them on every surface. The supported
surfaces are Claude Code, the Claude extension for Chrome, Claude.app, cloud sessions and local
sessions; mobile is not one, so leave it out. Keywords that code reads (`Human:`, `@human`), variable
names, `owner/repo`, file permissions, API values and "user" as a technical term keep their spelling,
and a public README written for outside readers addresses its reader as "you".

## Deployed instructions

When a file is deployed from somewhere else, such as a dotfiles manager, a template repository or a plugin marketplace, edit the source and redeploy; a change made in the deployed copy is lost at the next deploy. Pull with `git pull --ff-only` right before the edit, keep other agents' changes, deploy only the target you changed, and compare the deployed copy with its source before you push.

## A rules whiteboard before the rules

Alexander's working agreement has one source, `home/.chezmoitemplates/mac.md` in the dotfiles (`~/.local/share/chezmoi`), which includes `delegation.md` and `modes.md` and renders `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md` and the copy that `mac_rules` serves to claude.ai and Gemini Web chats. A change there that adds or changes a behaviour rule, has several points, or conflicts with existing lines starts as a claude.ai Whiteboard filled from [references/rules-whiteboard.json](references/rules-whiteboard.json): every rule with Alexander's own words, a tick, a comment field, editable text and a Copy button, and beside them one pink card per conflict with an existing line. A typo, path or date fix goes straight to the file. On the first such board (rules a–i, 2026-12-15) Alexander ticked, commented and rewrote rules in place and saw the conflicts before anything reached the file.

1. Read `mac.md`, `delegation.md` and `modes.md`, and the owner of any line a rule touches (a `docs/mac/` file, a skill), for lines the new rules change or contradict. Each becomes a card: `**<rule> ↔ <file>:<line>:**`, what the line says now, and the question it raises. With none, the section holds the template's `none_found` text, which names the files read and the date.
2. `list_types` gives the Whiteboard type (slug `b4ef24ed-f310-48cd-8ab3-011fe096f376` on 2026-12-16), and `create_from_type` makes the board, titled after the change. These are claude-artifacts tools, loaded with ToolSearch; agy and Gemini Web had none on 2026-12-16, so they mail a Claude Code session for the board.
3. One `db_write` fills it: `board_meta` and `elements` from the template with every `{{...}}` replaced, and one card per conflict where `conflict_card.layout` puts it. The rules go into `state` of `e3` as a JSON string, each with `id`, `text` as it would stand in the file, `quote` with Alexander's words, `via` where they said them when not in this chat, `status` with the target file and section, `done: false` and `comment: ""`. The embed's `html` stays as it is, because words written into it would become page code.
4. Alexander gets the link in the chat they read; working from a work order, as a `Human:` line on the task's Vitals list and in the report, since the tick is theirs.
5. Before writing into the shared source, read `elements/e3` again. A ticked rule (`done: true`) goes in with the text and comment as Alexander left them; an unticked one waits on the board. Then record the commit in that rule's `status`: change that field alone in the state just read and write it with its `ifVersion`, because a write of `state` replaces what Alexander saved.

`tests/test_instruction_budget.py` in the dotfiles holds the rendered files to a byte budget; a rule that doesn't fit goes to its topic's owner, with at most a map row in `mac.md`.

## Skill descriptions

Harnesses read only a skill's `name` and `description` when deciding whether to load the skill, so the description carries the triggering.

- Open with the situation that should load the skill ("Use when ..."), then list the words a request for that work would contain.
- Name the neighbouring skill that owns an adjacent task, so the two don't compete.
- Stay within 1,024 characters, the Agent Skills limit that claude.ai enforces on upload. Claude Code cuts `description` plus `when_to_use` at 1,536 characters in its skill listing.
- For a skill that also loads on claude.ai, use only the specification's frontmatter keys: `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools`. An upload with any other key fails.
- `name` uses lowercase letters, digits and hyphens, and matches the skill's folder.

## Limits outside Claude

- `agy` loads rules from `AGENTS.md`, `GEMINI.md` and `.agents/rules/*.md` in the folder it starts in and each parent up to the repository root, globally from `~/.gemini/GEMINI.md`, `~/.gemini/AGENTS.md` and `~/.gemini/config/` (`AGENTS.md`, `GEMINI.md`, `rules/*.md`), and from plugins, but not from subfolders (antigravity.google/docs/rules, read 2026-12-05; the guide bundled with agy 1.5.25 lists only `GEMINI.md` and `AGENTS.md`). It cuts any rule file past 24,000 bytes, and global and `always_on` rules share a 20,000-token budget past which the largest become pointers (agy 1.5.25, 2026-12-06; on 1.5.23 a 26,870-character file was cut at 23,952); the dotfiles test `tests/test_agy_rule_budget.py` pins these limits against local repositories. `~/.gemini/config/skills.json` takes absolute paths, without `~/`.
- Gemini Web (observed 2026-12-04): although the upload dialog lists `PDF, CSV, PY, TXT, MD` with a kebab-case `SKILL.md`, uploads accept `.md` and `.json`, reject `.cs`, `.csproj`, `.props` and `.targets`, and silently omit extensionless files and dotfiles; Gemini Chat blocks any skill that contains a `.py` script. Re-tested 2026-12-06: Google's help (support.google.com/gemini/answer/17094296) lists `.py` as supported and the upload accepted it, but `@`-invoking a test skill with one `scripts/probe.py` failed twice with "I encountered an error"; the same skill without the `.py` loaded, and Gemini said the session has no Python execution environment. A plain trigger phrase did not load the skill; `@skill-name` did. Build Gemini Web bundles from the skills' source with `scripts/export_gemini_web.py` in `ANcpLua/claude-skills` instead of keeping a second copy.
