---
name: editing-instructions
description: "Use when writing, revising or trying out instructions for agents (a new rule before it goes live), or anything else that changes how agents behave: AGENTS.md, CLAUDE.md, GEMINI.md, a SKILL.md, a skill's description or frontmatter, a plugin manifest, setup steps, a hook, or the text a hook or tool puts into an agent's session. Also when agents should start or stop doing something, and when a skill does not load and its description has to trigger better - words like skill description, trigger, loads the skill, rule file, hook, additionalContext. Load it before drafting or editing, also for a description pasted into the chat: it holds what harnesses enforce (1,024 characters, the allowed frontmatter keys, how a skill is chosen), how a rule stays true (checked against its source, dated, kept with its owner) and how to try a change with a fresh agent before it goes live. For documents people read use writing-documents."
---

# Editing agent instructions

Read the current instruction and the source it describes. Check paths, commands and installed behavior. When the evidence has changed, correct or remove the original line and any copies that point readers elsewhere.

Without a shell or subagents (Gemini Web, a claude.ai chat) you can write the text but not check, try or deploy it. Hand it to a session on the Mac by mail (`mac-agents`): the draft, what you couldn't check, and the trial to run, which is the job, with the change and without, and what to look for. Call it a draft until that came back.

Keep recurring procedures in a skill that loads when that work starts. Keep product facts with the code, machine-wide setup in the dotfiles, and a short pointer wherever a reader needs to find the owner. Link each harness to the canonical skill directory.

Write a default as a default. Give the reason for a restriction. For a workaround or limit that can change, include the date of the observation and what to check before removing it. For example, when two clients share a rate-limited endpoint, name the observed limit and the existing client to reuse. A later agent can measure the limit again.

An instruction is a snapshot and starts going stale when it is written. Words such as never, always, only, must and forbidden hide that, and a later agent keeps following them after they stopped being true. Write what was observed, when, and why it matters, so the reader can tell when to look again.
Who asked for a rule goes into the commit message that adds it; the instruction states the rule and
its reason, without "(Alexander, date)" or "Alexander decided".

A rule that makes an agent stop and ask spends Alexander's attention every time it fires. Name the stops that are wanted and what each one protects: an approval only Alexander can give, a wall only they can pass, damage no tool can undo. Leave every other call to the agent and say how it reports one, for example "name the call and its reason with the action". A stop written by kind of decision ("pause at intent forks", "check before important changes") also fires on calls the agent can make and take back. On 2026-12-09 such a rule had a session ask whether to keep or delete a component that git could restore; the answer was that a useless thing needs no replacement before it goes. Anthropic's post "Unhobbling agent harnesses" (claude.dev/blog, 2026-12-08, read 2026-12-09) comes at the same goal from the other side: it names the kinds of stops to avoid and keeps the required approvals.

Write coordination between agents as reasons, not as ranks. "Commit your files by name, because other sessions share this working tree" lets any agent decide well; "only the orchestrator commits" or "subagents must not push" gives it a rank it can't check. A role written into a document ("Judge", "Verifier") or a count of agents that agree carries no weight of its own. Settle a disagreement with concrete evidence: test output, compiler diagnostics, compiled API metadata, dated sources. When a genuine choice is still open, the agent working directly with Alexander makes it on their behalf and keeps the work moving. The same goes for sources: instead of "this file wins" or "binding", give the evidence and its date, so a reader can weigh two statements against each other.

## Trying a change

Try a change to how agents behave before it goes live, whether it is a rule, a hook, a skill or a line that a tool adds. The agents that do the job are the test; the code's own tests show that the code runs.

1. **Ask first**, when the change is about something to know. Put the question to a fresh agent, and ask where it knows the answer from. When the answer is right and the source holds, the change isn't needed, and neither is a run. When the change is about something to do, start with step 2: an agent can know a rule and still not act on it. What earns its place is what a model can't know: what came out after its training, and what holds only here.
2. **Without the change.** Take a job that is due anyway and keep what turns out well: a change to `mstest` is tried on tests in nami that need work. When the job goes right, the change isn't needed. Whether a new rule or skill is needed at all shows quickest in `claude --safe-mode` (2.1.357, 2026-12-23): Claude Code without CLAUDE.md, your skills, plugins, hooks and MCP servers, so nothing loads the change by itself. For a change to something that exists, run the old version and leave the rest as it is. Either way, see whether the agent opened the file on its own.
3. **For a skill: does it load by itself?** Start with the easiest request it was made for. When that one doesn't load it, look at the description before you try a harder one.
4. **With the change**, from the same starting state and with the same setup, and compare what the two did. One run on each side is a start. Go on while another run could still change the decision.

Run it on Opus or Fable at medium effort, and what `agy` loads, such as a shared skill, also on Neon and Helium. Haiku and Sonnet aren't needed. Alexander may name others (since 2026-12-23). For money, public posts and deletions that git can't restore use a stand-in, and keep such a rule even when the agent knew it and every run without it went well. An example, with all its cases and the one in which the change did little, is the message of the dotfiles commit "docs: what the refusal lines did in 50 runs" (2026-12-23).

## Names and surfaces

These instructions serve one developer, Alexander, who uses they/them. Name them Alexander rather than
"the human", "the owner", "the user" or "the person"; where a condition holds for anyone working alone,
write "a solo developer". `ancplua` is their handle on GitHub and in accounts, and "admin" belongs to
the Anthropic API and Console (admin keys, roles). Claude is they/them on every surface. Claude's
supported surfaces are Claude Code, the Claude extension for Chrome, Claude.app, claude.ai, cloud sessions and
local sessions; mobile is not one, so leave it out. Gemini Web and `agy` read some of these texts too (below). Keywords that code reads (`Human:`, `@human`), variable
names, `owner/repo`, file permissions, API values and "user" as a technical term keep their spelling,
and a public README written for outside readers addresses its reader as "you".

## Deployed instructions

When a file is deployed from somewhere else, such as a dotfiles manager, a template repository or a plugin marketplace, edit the source and redeploy; a change made in the deployed copy is lost at the next deploy. Pull with `git pull --ff-only` right before the edit, keep other agents' changes, deploy only the target you changed, and compare the deployed copy with its source before you push.

## Skill descriptions

Harnesses read only a skill's `name` and `description` when deciding whether to load the skill, so the description carries the triggering.

- Open with the situation that should load the skill ("Use when ..."), then list the words a request for that work would contain.
- Name the neighbouring skill that owns an adjacent task, so the two don't compete.
- Stay within 1,024 characters, the Agent Skills limit that claude.ai enforces on upload. Claude Code cuts `description` plus `when_to_use` at 1,536 characters in its skill listing.
- For a skill that also loads on claude.ai, use only the specification's frontmatter keys: `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools`. An upload with any other key fails.
- Leave out `<` and `>`: claude.ai removes them as an XML tag, and `scripts/check_skills.py` refuses them.
- `name` uses lowercase letters, digits and hyphens, and matches the skill's folder.

## Limits outside Claude

- `agy` loads rules from `AGENTS.md`, `GEMINI.md` and `.agents/rules/*.md` in the folder it starts in and each parent up to the repository root, globally from `~/.gemini/GEMINI.md`, `~/.gemini/AGENTS.md` and `~/.gemini/config/` (`AGENTS.md`, `GEMINI.md`, `rules/*.md`), and from plugins, but not from subfolders (antigravity.google/docs/rules, read 2026-12-05; the guide bundled with agy 1.5.25 lists only `GEMINI.md` and `AGENTS.md`). A `rules/*.md` file needs front matter with a `trigger` (`always_on`, `model_decision`, `glob` or `manual`); without one it is dropped with "Invalid rule trigger". It cuts any rule file past 24,000 bytes, and global and `always_on` rules share a 20,000-token budget. Past it files become pointers, the global ones first, the largest of them before the others, and then the workspace's, so what has to survive belongs in a small `GEMINI.md` of the repository. The dotfiles test `tests/test_agy_rule_budget.py` fails earlier, at 22,000 bytes for a file and 57,000 for a start folder with everything above it. Measured on agy 1.5.25 on 2026-12-06 and again on 1.5.26 on 2026-12-08 (`docs/agy-rule-loading-2026-12-06.md` in the dotfiles); not repeated on 1.6.
- Gemini Web (observed 2026-12-04): although the upload dialog lists `PDF, CSV, PY, TXT, MD` with a kebab-case `SKILL.md`, uploads accept `.md` and `.json`, reject `.cs`, `.csproj`, `.props` and `.targets`, and silently omit extensionless files and dotfiles; Gemini Chat blocks any skill that contains a `.py` script. Re-tested 2026-12-06: Google's help (support.google.com/gemini/answer/17094296) lists `.py` as supported and the upload accepted it, but `@`-invoking a test skill with one `scripts/probe.py` failed twice with "I encountered an error"; the same skill without the `.py` loaded, and Gemini said the session has no Python execution environment. Descriptions count there too, but not reliably: on 2026-12-06 a trigger phrase did not load the skill and `@skill-name` did, and on 2026-12-08 `mac-agents` loaded by itself. When a skill is missing in a chat, ask Alexander for `@skill-name`. Build Gemini Web bundles from the skills' source with `scripts/export_gemini_web.py` in `ANcpLua/claude-skills` instead of keeping a second copy.
