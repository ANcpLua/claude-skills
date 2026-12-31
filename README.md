# claude-skills

The single source for ANcpLua's portable Claude skills. The repository is a plugin marketplace
named `ancplua` that offers one plugin, `ancplua` at `plugins/ancplua`, the skills below. claude.ai syncs
it from this repository, and every Claude surface loads it from the account, except Claude Code and agy on
Alexander's Mac, which read the clone. A second plugin lives here since 2026-12-15, `crew` at `plugins/crew`:
the command line a coordinator on that Mac starts, watches and disposes of its workers with
([docs/specs/crew.md](docs/specs/crew.md)). Only the Mac can run it, so the marketplace leaves it out since
2026-12-31. The repository's scripts go through every folder in `plugins/` (`scripts/repo_plugins.py`).

| Skill | Use it for |
| --- | --- |
| `csharp-15` | C# 15 on .NET 11: union types, closed classes, runtime async, `with(...)` arguments, extension indexers, labeled `break`/`continue`, the memory-safety preview, `[ExtendedLayout]` |
| `csharp-union-types` | Designing, matching, null handling and JSON serialization of C# 15 unions and closed hierarchies |
| `mstest` | Writing, running, reviewing and troubleshooting MSTest tests on Microsoft.Testing.Platform: projects, selection and filters, lifecycle, data rows, extensions, reviews, Native AOT |
| `mstest-assertions` | Picking the most precise MSTest 4.5 assertion for a test contract |
| `nami-typespec` | Maintaining the TypeSpec contract of `ANcpLua/nami` (models, emitters, lint rules, schema pipeline) and raising its TypeSpec version; its TypeSpec statements are probes that CI compiles against the pinned release |
| `editing-instructions` | Writing AGENTS.md, CLAUDE.md, skills and their descriptions ([background for people](docs/agent-maintained-systems.md)) |
| `writing-documents` | Writing documents people read (specs, decision records, proposals, guides) as Markdown in the repository that owns the topic |
| `mac-agents` | Reaching the agents on Alexander's Mac (Claude Code sessions and local Neon) from a claude.ai chat, Cowork, a cloud session or Gemini Web through the Mac agents / Agents Relay connector: checklists first, the right recipient, a request that stands alone, waiting, and what a request may set in motion |
| `agent-outbox` | A queue of requests in an artifact's database on claude.ai that survives the Mac being off: adding a request, claiming it so that exactly one agent has it, claim deadlines, and giving up after three attempts |
| `document-requests` | Having a local Claude Code or `agy` session on the Mac write a feature spec, PRD or ADR requested from a claude.ai chat, Cowork, a cloud session or Gemini Web through the Mac agents / Agents Relay connector, and publish it as a private artifact (on Claude surfaces) |
| `competitive-review` | Gemini reviewers (two Neon LOW by default, Neon XHIGH for a thorough look, Helium XHIGH for documents) review the day's commits, code or instructions, for bugs, redundant logic, parameter drift and dead code (in instructions: copies of a rule that drift apart), each told that it competes for a promotion; runs on the Mac only |
| `px-check` | Giving a session back what a compaction dropped (`recall`, `find`), and checking an agent's report against its Claude Code session log: `facts` puts runs and their results, commits and pushes, files changed and read, details without a source, and Alexander's own words beside the report, and `brief` has a fresh subagent read the whole log for what the report leaves out; needs a log under `~/.claude/projects`, so a claude.ai chat can't use it on itself. What it is for, how it is built and how a change is checked: [docs/specs/px-check.md](docs/specs/px-check.md) |
| `probes` | Fourteen small Python tools, and ways of working that need none, for the moment when something has to be proven right or a wrong answer explained: a check says 0, a review's code has moved, two versions differ in hundreds of lines, nobody knows what a line of shell really runs. Until 2026-12-27 the repository `ANcpLua/probes` |
| `nihil` | What can go from a repository: the users outside this disk that such a search misses, proof in a copy, and what the five gods of the old nihil plugin (147 KB of workflows and hooks, June to July 2026) are in Claude Code today |
| `tgc` | `/tgc`, memory questions and cleanup on the Mac: inventories caches, build output and old Claude Code transcripts, has one Gemini 4 Neon chat per old transcript mine it in a tmux session, forwards what survives judging, and deletes transcripts only on Alexander's word; runs on the Mac only |

Where they load from the plugin they are namespaced `/ancplua:<skill>`; on the Mac, as personal
skills, plain `/<skill>`. Every surface triggers them the same
way, by matching the request against the skill's `description`.

## How an edit reaches each surface

Merge a pull request into `main`. A ruleset on `main` refuses a direct push since 2026-12-01,
because a direct push to `main` puts the same commit there, but claude.ai starts its sync on the
merge of a pull request, not on a push. After a direct push the account copy waits for the next
merged pull request or for **Check for updates**.

No plugin here has a `version` in its `plugin.json` or its marketplace entry, and `check_skills.py` refuses one.
Until 2026-12-13 every change to `ancplua` raised its number. Then nobody did, and it stood at 1.10.12 through 87
commits to `plugins/ancplua`, until it went on 2026-12-31. claude.ai numbers each synced copy with its own counter
(`ancplua` was at 0144 on 2026-12-27, `~/.claude/plugins/synced/*/manifest.json`) and used the one in `plugin.json`
only as a label: Customize > Plugins > Files listed ten synced copies in a row as 1.10.12 (seen 2026-12-31). Where someone installs the plugin from
GitHub, a `version` holds them on their first copy until the number changes, and without one the commit is the
version (code.claude.com/docs/en/plugins/loading.md, How Claude Code computes the version, read 2026-12-31).
`claude plugin validate` warns that the number is missing, which `--strict` turns into a failure, so run it without.

| Surface | Gets the new version | Source |
| --- | --- | --- |
| claude.ai account | Seconds after the merge, while **Sync automatically** is on for the marketplace | Measured in this repository. 2026-11-28: the account had a new version 5 s and 6 s after pull requests 7 and 9 merged; pull requests 8 and 10 changed nothing under `plugins/` and produced none. 2026-11-29: a direct push to `main` that added a skill and raised the version to 1.2.0 (4ce521b, 22:25 UTC) was not on the account 1, 5, 15 and 31 minutes later, each read after a fresh Claude Code start; pull request 11, whose only plugin change was the version 1.2.1, then brought all of `main` to the account 5 s after its merge. 2026-12-01: pull request 27 reached the account 5 s after its merge; in `ANcpLua/RefTrace`, whose marketplace syncs the same way, the direct push e212ccf (03:11:50 UTC) had not moved the account's sync time 1, 5 and 15 minutes later, each read after a fresh Claude Code start, and the earlier direct push 26c6d9d (2026-11-30, 22:20 UTC) reached the account only at 02:16 UTC, by a trigger not identified, before a Check for updates at 02:41 UTC. The support article "Manage plugins for your organization" names a merged pull request as the trigger in two passages and a direct push in one, and gives 30 minutes as the upper limit for a sync |
| claude.ai chat (web and desktop) | The next conversation | claude.com/docs/plugins/overview |
| Cowork | The next task | claude.com/docs/plugins/overview |
| Cloud sessions (claude.ai/code) | The next session start | code.claude.com/docs/en/plugins/loading.md |
| Claude Code and agy on the Mac | At the `git pull --ff-only` of the clone after the merge, open sessions included: `~/.claude/skills/<skill>` links to the clone's folder, Claude Code picks up a `SKILL.md` edit there within a running session, and `ancplua@synced` is off (since 2026-12-13; measured that day), as is `ancplua@inline`, the copy Claude.app hands to the sessions it starts (since 2026-12-26) | code.claude.com/docs/en/skills; dotfiles `docs/mac/skills.md` ("After a merge") |

**Check for updates** in Customize > Plugins > Manage marketplaces pulls `main` by hand.

## One-time setup

1. On claude.ai, under Customize > Plugins > Add > Add marketplace: select `ANcpLua/claude-skills`,
   then turn on **Sync automatically** for it under Manage marketplaces, and turn on the plugin
   `ancplua`. Claude can't operate Customize, so a person does this step.
2. In `~/.claude/settings.json` on the Mac: `syncClaudeAiPlugins` and `syncClaudeAiSkills` are
   `true`, so the Mac gets everything the account holds.
3. Also in that file: `skillOverrides` hides the synced Anthropic skills that duplicate a Claude
   Code skill or only work in the desktop app, and `enabledPlugins` turns off a synced plugin that
   overlaps Claude Code (`mattpocock-skills@synced`) and any marketplace copy of a synced plugin
   (`debug-trace@reftrace`).
4. On the Mac, `~/.claude/skills/<skill>` links to each skill folder of the clone but `mac-agents`, which is for web chats (`link-skills`,
   run by every `chezmoi apply` of the dotfiles), and `claude plugin disable ancplua@synced` keeps
   the account copy from loading beside them.
   Claude.app hands the account's plugins to the sessions it starts by itself, as `<plugin>@inline`, so
   `"ancplua@inline": false` stands in `enabledPlugins` too (since 2026-12-26: until then such a session
   listed each skill that the Mac links twice). No other personal copy of these skills belongs there.

`python3 scripts/check_sync.py` checks the result: both syncs on, the Mac reading the clone (every
skill linked, `<plugin>@synced` and `<plugin>@inline` off), the account copy equal to `origin/main`, the clone at `origin/main`, no other personal skill of the same name, and no skill on the
account that isn't Anthropic's or this repository's, no settings entry that points at nothing, and no
memory: auto memory off, no memory files, and the declined `import-memory` skill neither on the account
nor runnable on the Mac. It also names synced plugins that run hooks, MCP or LSP servers or executables
on the Mac.

## A skill created on claude.ai

A skill created in chat and saved under Customize > Skills reaches chat, Cowork and cloud sessions
directly, and the Mac through skill sync. To make it part of this source:

1. `python3 scripts/adopt_account_skill.py <name>` copies it from `~/.claude/skills/synced` into
   `plugins/ancplua/skills/<name>`.
2. Rewrite its description trigger-first, add a case to `scripts/trigger_test.py`, and merge a
   pull request.
3. Remove the skill under Customize > Skills on claude.ai. Until then `check_sync.py` reports it
   as a duplicate.

## Working on a skill

- Edit `plugins/<plugin>/skills/<skill>/` on a branch. On the Mac, use a worktree: agy reads the
  skills from the files of `~/RiderProjects/claude-skills`.
- Test the working tree before merging: `claude --setting-sources project --plugin-dir plugins/ancplua` (or
  `--plugin-dir plugins` for every plugin). `--setting-sources project` leaves out the personal settings and
  skills, as the scripts below do, so that only the working tree answers. With the personal settings a
  `--plugin-dir` plugin loads beside the clone's links in `~/.claude/skills`, and on the Mac not at all since
  2026-12-26, when `ancplua@inline` went off there (dotfiles `docs/mac/skills.md`). Measured that day on Claude
  Code 2.1.358: 30 skills, the 14 of the working tree under `ancplua:` and `crew:`, and no personal one.
- Run `python3 scripts/check_skills.py`, `claude plugin validate .`, `claude plugin validate plugins/ancplua` and
  `claude plugin validate plugins/crew`; the missing version is the only warning they should have. CI repeats the
  first check and runs every skill's verifier.
- Follow the `editing-instructions` skill for descriptions: the trigger comes first, at most
  1,024 characters, and only the six frontmatter keys of the Agent Skills spec.
- Merge the pull request and follow dotfiles `docs/mac/skills.md` ("After a merge", summarized in
  [CLAUDE.md](CLAUDE.md)): run `git pull --ff-only` in `~/RiderProjects/claude-skills`, which open
  Mac sessions and agy read live, start Claude Code once and run `python3 scripts/check_sync.py`, and if a skill Gemini Web holds changed, sync it
  with the Mac skill `gemini-web-skill-sync` (Claude in Chrome; `agy` mails a Claude Code session
  with `Report to:`).

## Measuring whether a skill helps

`scripts/trigger_test.py` checks that a skill loads; `scripts/ab_eval.py` checks that it improves the
result. For each case in `evals/<skill>.json` it runs headless Claude Code twice with the same prompt:
arm A without this plugin, arm B with it (`--plugin-dir`). Both arms hide personal settings and skills,
switch the claude.ai sync and hooks off and deny shell, write and web tools; each run's start event
proves the isolation, or the eval stops. A run that did no work (a usage limit at once ends with an error
result and exit 0; a run that died has no result) counts as not measured: it stays out of the totals and
the script exits 1, as `trigger_test.py` and `tgc_eval.py` do. The answer is graded objectively: patterns
in its C# code, then a Release build and run of that code inside the case's harness, compared with the
expected lines.

```sh
python3 scripts/ab_eval.py csharp-union-types --model opus --runs 2
```

Every run spends usage, so it runs on demand and not in CI. One run per arm is a sample; raise
`--runs` before drawing a conclusion. A case states when it was written and what it depends on, such
as a compiler bug that a later SDK fixes. The idea of comparing runs with and without a skill comes
from Anthropic's skill-creator plugin and from `make eval` in `ANcpLua/ancplua-fprog`.

tgc clears caches and transcripts instead of writing code, so `scripts/tgc_eval.py` measures it in three
ways, with the cases Alexander signed off on 2026-12-11 in `evals/tgc/cases.json` (a folder of its own,
because `evals/*.json` holds the code cases of `ab_eval.py`):

- `trigger`: the first skill Claude Code loads for each prompt, with Alexander's personal skills visible,
  so a prompt meant for `clean-build-artifacts` measures the description and not the harness.
- `process`: each case in a throwaway HOME (fake transcripts, caches and tools that log their calls),
  arm A without the plugin and arm B with it, graded on the end state, the commands and the answer. Claude
  Code keeps the real home for its sign-in; its tools get the fake one.
- `judge`: for a run of both arms on real old sessions, a fresh model reads the two reports per session
  blind, checks every finding read-only and scores by Alexander's rule: findings only one arm has count
  separately, findings that do not hold subtract. Blind means nothing in the prompt names an arm: the order is
  drawn per session from a seed drawn per run, each reviewer's own folders (the fleet's
  `~/.local/state/tgc/<run>/<chat>/`, a session's scratchpad) and the names given with `--redact` are hidden,
  and `--cutoff` takes a bare time. When one arm ran later (`--cutoff-b`), the judge checks every finding at both
  times without being told which report was written when; the script then scores each arm at its own time, and
  a gap fixed in between counts for neither arm. Each prompt is saved next to its verdict. Until 2026-12-13 each
  report came with its own time and the run name stood in arm B's reports (debunk D1.5), so the rounds in the
  table below were not blind in this sense.

`trigger` and `process` take `--cases FILE` for another set of the same shape, `--plugin DIR` for the plugin
measured (a copy of an older commit, say) and `--quiet` for the totals alone. With all three, an agent that
tunes the skill scores a held-out set it never reads against a baseline and its last round.

Headless runs write their own transcripts, file-history and session-env under `~/.claude`; the runner
moves them to the Trash, so tgc's next inventory doesn't list the eval. Every run loads only project
settings, so Alexander's `bypassPermissions` doesn't apply; a trigger run's writes need an approval a
headless run never gets, while its read-only commands run against the real Mac. Process and judge runs
put their Bash commands in Claude Code's sandbox: they read anywhere, write only in the run's own folder and the per-user
temp folder, and cannot signal other processes (measured on 2026-12-11; with the user settings loaded, a write
outside went through), and the sandbox docs say they get no network by default. The sandbox replaced two regex guards that an independent review got past twice. Personal skills come back to the trigger
run as a temporary plugin of their SKILL.md copies.

Baseline on 2026-12-11 after two independent reviews fixed the runner (8c3ab5e, Opus 5.5): `trigger`
recall 24/26 and specificity 18/18 (2 runs per case; the misses are "Wie viel Platz belegen …"),
`process` 1/8 and 2/8 cases without the plugin (two single runs) and 21/24 with it (3 runs per case; the
misses kept SKILL.md's example keep list as a rule). The trigger run keeps the sandbox off: with it, the
model measured "Wie viel Platz" itself instead of loading a skill, so the numbers would describe the
harness.

The hillclimb of 2026-12-11 (Opus 5.5 orchestrating, Gemini 4 Neon xhigh chats) ran each round on the same
order over 8 of Alexander's real sessions, 10-20 days old. Arm A was Opus without the skill, its fleet briefed
by Opus itself. A blind `judge` scored every round per session by Alexander's rule; a later round was checked
against its own start time (`--cutoff-b`). Net is the findings that hold minus those that do not:

| round (version) | net vs arm A | not holding vs arm A |
| --- | --- | --- |
| base (v1.10.2) | 36 vs 53 | 1 vs 6 |
| 3: rendered transcript, four kinds of finding (v1.10.7) | 39 vs 54 | 1 vs 6 |
| 4: reject only what is kept or false, low worth marked (v1.10.8) | 78 vs 61 | 7 vs 3 |
| 5: also reject what was decided or is gone (v1.10.9), 4 of the 8 sessions | 43 vs 39 | 0 vs 1 |

Rounds 1 and 2 fixed what `process` and `trigger` caught. In round 3's first three sessions, 14 of the 16
holding findings only arm A had stood in round 3's own rejected lists. Round 4 found more
than arm A but reported recorded decisions and archived things as defects. Round 5 kept round 4's yield
(41 vs 40 on the same sessions) and was as precise as the base. With the skill, a fleet started 30-40 s after the
order against 3 min without it, and the chats of rounds 4 and 5 reported 10-20 min after the order. The regression check of
v1.10.9 gave trigger recall 26/26 and specificity 18/18, and `process` 16/16. A held-out set that the tuning agent
never read scored the same on the base and on v1.10.9: trigger 6/6 and 6/6, `process` 4/4.

On 2026-12-13 ten trigger cases without the word memory joined the set (t14-t20, n10-n12; t14 and t16 are the
debunk's prompts). On v1.10.9 they gave recall 15/21 and specificity 9/9 (3 runs each): "Weißt du noch, was wir
letzte Woche zu nami besprochen haben?" and its English twin missed 3/3. With "what it remembers of earlier
chats" in the description (v1.10.10): 21/21 and 9/9, and the 22 earlier cases 26/26 and 18/18 (2 runs each).

## Exporting skills for Gemini Web

`plugins/<plugin>/skills/` remains the single source. Measured on 2026-12-04, Gemini Web's skill
upload accepts `.md` and `.json`, rejects `.cs`, `.csproj`, `.props` and `.targets`, and silently
omits extensionless files and dotfiles; Gemini Chat blocks any skill containing a `.py` script. Re-tested 2026-12-06: Google's help (support.google.com/gemini/answer/17094296) lists `.py` as supported and the upload accepted it, but `@`-invoking a test skill with one `scripts/probe.py` failed twice with "I encountered an error"; the same skill without the `.py` loaded, and Gemini said the session has no Python execution environment. A plain trigger phrase did not load the skill; `@skill-name` did.

Build clean, uploadable copies outside the repository with:

```sh
python3 scripts/export_gemini_web.py --output /tmp/gemini-web-skills --manifest /tmp/gemini-web-skills/manifest.json
```

By default, the script exports the 9 web-usable skills (`csharp-15`, `csharp-union-types`,
`document-requests`, `editing-instructions`, `mac-agents`, `mstest`,
`mstest-assertions`, `nami-typespec`, `writing-documents`) keeping `.md` and `.json` files
byte-identical so SHA-256 digests match the skill folders under `plugins/`. `agent-outbox` (requires `claude.ai` artifact database
tools and `outbox.html`), `tgc` (runs only on the Mac, with tmux and agy on Alexander's sign-in, and ships
`fleet.py`), `competitive-review` (runs only on the Mac, on agy's sign-in or the
Gemini key Vitals holds, and ships `run.py`), `crew` (runs only on the Mac, with tmux, agy and
agent-mail, and ships `scripts/crew`), `px-check` (reads Claude Code session logs on disk, and ships
`px.py`), `nihil` (searches repositories and builds a copy in a shell) and `probes` (runs its Python tools in a shell) stay excluded unless named explicitly with `--skills`. Pass
`--wrap-examples` to wrap linked `.cs` examples as fenced `.cs.md` files with rewritten links,
`--drop-harnesses` to drop `probes/`, `verification/`, `assets/runner-evidence/` and `scripts/`, and
`--zip` to also write one `.zip` archive per skill.

Gemini Web has no marketplace sync (2026-12-06): a changed skill reaches it only through the skill's
More > Replace skill, one upload per skill.
Measured 2026-12-06 on `debug-trace` from `ANcpLua/RefTrace`: Gemini Web's Skills > the skill > More >
Replace skill took this exporter's `.zip` (`<skill>/SKILL.md` inside) although its upload dialog lists
only PDF, CSV, PY, TXT and MD files and folders. It reported "Upload successful" and showed the name,
description and instructions of `SKILL.md` on `main`. Replace also moves the skill from Installed to All,
so Gemini stops using it: install it again with the skill's More > Install. The list shows either change
only after about 10 seconds and a reload. Measured on 2026-12-07 on the six installed skills of this plugin.
On the Mac, an agent with Claude in Chrome runs those Replace and Install clicks through the Mac skill
`gemini-web-skill-sync` (dotfiles `home/dot_claude/skills/gemini-web-skill-sync`), which exports the
local clones with `--wrap-examples --drop-harnesses --zip`, hashes what Gemini Web holds from inside its page, replaces only stale skills and verifies
the hashes; `agy` has no browser, so Neon mails a Claude Code session with `Report to:`. Measured
2026-12-08: `gemini-web-skill-sync` found 2 of 8 installed skills stale and replaced and re-installed both,
and uploaded a new skill (`document-requests`) through Create > Upload + Save skill, which installed
directly without a separate Install click.
A new skill must be added to
`DEFAULT_SKILLS` or `EXCLUDED_SKILLS` in `scripts/export_gemini_web.py`; a unit test fails until it is.

## Upstream

`upstream/anthropics-skills` is a submodule pinned to Anthropic's public `anthropics/skills`. `writing-documents`
borrows ideas from its `doc-coauthoring` (skeleton first, section by section, a fresh reader test), but no
text: that skill carries no license, and the repository has no repository-wide one (checked 2026-11-28).
Dependabot opens a pull request each month when upstream changed; it lists the upstream commits. Read
the changes to `skills/doc-coauthoring` and decide whether `writing-documents` should follow. Nothing under
`upstream/` ships in the plugin, and Anthropic's own `doc-coauthoring` stays off on every surface.

## Not in this repository

Skills that depend on this Mac's tools stay with those tools and load only on the Mac (in Claude
Code and, via `~/.gemini/config/skills.json`, in `agy`). In a cloud session or in web chat they
would trigger and then fail.

| Skill | Owner | Depends on |
| --- | --- | --- |
| `agent-messaging` | dotfiles `src/skills/agent-messaging` | `~/.local/bin/agent-mail`, its SQLite mailbox, local hooks |
| `clean-build-artifacts` | dotfiles `src/skills/clean-build-artifacts` | Local checkouts under `~/RiderProjects` |
| `pair-sessions` | dotfiles `home/dot_claude/skills/pair-sessions` | Other agent sessions on the same Mac |
| `gemini-web-connector`, `gemini-web-skill-sync` | dotfiles `home/dot_claude/skills/` | Claude in Chrome on this Mac (Gemini Web custom connectors and skill uploads) |
| `vitals-checklist`, `vitals-keys` | `ANcpLua/vitals` `skills/` | The `vitals` CLI and the menu app |
| `ref` | `ANcpLua/RefTrace` marketplace | Already on the account as its own plugin, `debug-trace` |
