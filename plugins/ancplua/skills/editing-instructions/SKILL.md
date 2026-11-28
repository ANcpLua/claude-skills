---
name: editing-instructions
description: Use when writing or revising instructions for agents - AGENTS.md, CLAUDE.md, a SKILL.md or its description, plugin manifests, or setup steps. Check each rule against the code, configuration or docs it describes, date what can change, and keep the rule with the owner it describes.
---

# Editing agent instructions

Read the current instruction and the source it describes. Check paths, commands and installed behavior. When the evidence has changed, correct or remove the original line and any copies that point readers elsewhere.

Keep recurring procedures in a skill that loads when that work starts. Keep product facts with the code, machine-wide setup in the dotfiles, and a short pointer wherever a reader needs to find the owner. Link each harness to the canonical skill directory.

Write a default as a default. Give the reason for a restriction. For a workaround or limit that can change, include the date of the observation and what to check before removing it. For example, when two clients share a rate-limited endpoint, name the observed limit and the existing client to reuse. A later agent can measure the limit again.

## Deployed instructions

When a file is deployed from somewhere else, such as a dotfiles manager, a template repository or a plugin marketplace, edit the source and redeploy. Never edit the deployed copy. Pull with `git pull --ff-only` right before the edit, keep other agents' changes, deploy only the target you changed, and compare the deployed copy with its source before you push.

## Skill descriptions

Claude reads only a skill's `name` and `description` when it decides whether to load the skill, so the description carries the triggering.

- Open with the situation that should load the skill ("Use when ..."), then list the words a request for that work would contain.
- Name the neighbouring skill that owns an adjacent task, so the two don't compete.
- Stay within 1,024 characters, the Agent Skills limit that claude.ai enforces on upload. Claude Code cuts `description` plus `when_to_use` at 1,536 characters in its skill listing.
- For a skill that also loads on claude.ai, use only the specification's frontmatter keys: `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools`. An upload with any other key fails.
- `name` uses lowercase letters, digits and hyphens, and matches the skill's folder.
