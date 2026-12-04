---
name: editing-instructions
description: Use when writing or revising instructions for agents - AGENTS.md, CLAUDE.md, a SKILL.md or its description, plugin manifests, or setup steps. Check each rule against the code, configuration or docs it describes, date what can change, and keep the rule with the owner it describes.
---

# Editing agent instructions

Read the current instruction and the source it describes. Check paths, commands and installed behavior. When the evidence has changed, correct or remove the original line and any copies that point readers elsewhere.

Keep recurring procedures in a skill that loads when that work starts. Keep product facts with the code, machine-wide setup in the dotfiles, and a short pointer wherever a reader needs to find the owner. Link each harness to the canonical skill directory.

Write a default as a default. Give the reason for a restriction. For a workaround or limit that can change, include the date of the observation and what to check before removing it. For example, when two clients share a rate-limited endpoint, name the observed limit and the existing client to reuse. A later agent can measure the limit again.

An instruction is a snapshot and starts going stale when it is written. Words such as never, always, only, must and forbidden hide that, and a later agent keeps following them after they stopped being true. Write what was observed, when, and why it matters, so the reader can tell when to look again.
Who asked for a rule goes into the commit message that adds it; the instruction states the rule and
its reason, without "(the human, date)" or "the person decided".

Write coordination between agents as reasons, not as ranks. "Commit your files by name, because other sessions share this working tree" lets any agent decide well; "only the orchestrator commits" or "subagents must not push" gives it a rank it can't check. A role written into a document ("Judge", "Verifier") or a count of agents that agree carries no weight of its own. Settle a disagreement with concrete evidence: test output, compiler diagnostics, compiled API metadata, dated sources. When a genuine choice is still open, the agent working directly with the person makes it on their behalf and keeps the work moving. The same goes for sources: instead of "this file wins" or "binding", give the evidence and its date, so a reader can weigh two statements against each other.

## Deployed instructions

When a file is deployed from somewhere else, such as a dotfiles manager, a template repository or a plugin marketplace, edit the source and redeploy; a change made in the deployed copy is lost at the next deploy. Pull with `git pull --ff-only` right before the edit, keep other agents' changes, deploy only the target you changed, and compare the deployed copy with its source before you push.

## Skill descriptions

Claude reads only a skill's `name` and `description` when it decides whether to load the skill, so the description carries the triggering.

- Open with the situation that should load the skill ("Use when ..."), then list the words a request for that work would contain.
- Name the neighbouring skill that owns an adjacent task, so the two don't compete.
- Stay within 1,024 characters, the Agent Skills limit that claude.ai enforces on upload. Claude Code cuts `description` plus `when_to_use` at 1,536 characters in its skill listing.
- For a skill that also loads on claude.ai, use only the specification's frontmatter keys: `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools`. An upload with any other key fails.
- `name` uses lowercase letters, digits and hyphens, and matches the skill's folder.
