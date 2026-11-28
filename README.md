# claude-skills

The single source for ANcpLua's portable Claude skills. The repository is a plugin marketplace
named `ancplua` that offers one plugin, also named `ancplua`, at `plugins/ancplua`. claude.ai
syncs the plugin from this repository, and every Claude surface loads it from the account.

| Skill | Use it for |
| --- | --- |
| `csharp-15` | C# 15 on .NET 11: union types, closed classes, runtime async, `with(...)` arguments, extension indexers, labeled `break`/`continue`, the memory-safety preview, `[ExtendedLayout]` |
| `csharp-union-types` | Designing, matching, null handling and JSON serialization of C# 15 unions and closed hierarchies |
| `mstest-assertions` | Picking the most precise MSTest 4.5 assertion for a test contract |
| `use-railway` | Operating Railway projects, services, databases, deployments and traces |
| `editing-instructions` | Writing AGENTS.md, CLAUDE.md, skills and their descriptions |

In Claude Code the skills are namespaced `/ancplua:<skill>`. Every surface triggers them the same
way, by matching the request against the skill's `description`.

## How an edit reaches each surface

Push to `main`. Nothing else is needed once the one-time setup below is done.

| Surface | Gets the new version | Source, as of 2026-11-28 |
| --- | --- | --- |
| claude.ai account | The marketplace syncs on each push to the default branch while **Sync automatically** is on. Otherwise, select **Check for updates** in Customize > Plugins | claude.com/docs/plugins/overview, "Get updates" |
| claude.ai chat (web and desktop) | The next conversation after the account synced | claude.com/docs/plugins/overview |
| Cowork | The next task | claude.com/docs/plugins/overview |
| Cloud sessions (claude.ai/code) | The next session start | code.claude.com/docs/en/plugins/loading.md, "Plugins synced from claude.ai" |
| Claude Code on the Mac | `ancplua@synced` downloads in the background at the next start. Run `/reload-plugins` or restart | same page, "Sync timing in terminal sessions" |

The plugin sets no `version`. Claude Code then identifies a plugin version by its commit, so every
push counts as a new version. Whether claude.ai also needs a raised `version` to pick up a push
is not documented. The first push after the setup checks this: if the account copy doesn't
change, add `"version"` to `plugins/ancplua/.claude-plugin/plugin.json` and raise it on every
change.

## One-time setup

1. On claude.ai, under Customize > Plugins > Add > Add marketplace: enter `ANcpLua/claude-skills`,
   turn on **Sync automatically**, then turn on the plugin `ancplua`. Claude in Chrome can't open
   Customize, so a person does this step.
2. In `~/.claude/settings.json` on the Mac: set `syncClaudeAiPlugins` to `true` and keep
   `syncClaudeAiSkills` at `false`. Skill sync would also bring Anthropic's account skills, several
   of which overlap with Claude Code's own.
3. Set any account plugin that shouldn't load in Claude Code to `false` in `enabledPlugins`, for
   example `"mattpocock-skills@synced": false`, or remove it from the account.

Running these steps a second time changes nothing.

## Working on a skill

- Edit `plugins/ancplua/skills/<skill>/`.
- Test the working tree before pushing: `claude --plugin-dir plugins/ancplua`. A `--plugin-dir`
  plugin replaces the synced copy of the same name for that session.
- Run `python3 scripts/check_skills.py`, `claude plugin validate .` and
  `claude plugin validate plugins/ancplua`. CI repeats the check and runs every skill's verifier.
- Follow the `editing-instructions` skill for descriptions: the trigger comes first, at most
  1,024 characters, and only the six frontmatter keys of the Agent Skills spec.
- Push to `main`.

## Not in this repository

Skills that depend on this Mac's tools stay with those tools and load only in Claude Code on the
Mac. In a cloud session or in chat they would trigger and then fail.

| Skill | Owner | Depends on |
| --- | --- | --- |
| `agent-messaging` | dotfiles `src/skills/agent-messaging` | `~/.local/bin/agent-mail`, its SQLite mailbox, local hooks |
| `clean-build-artifacts` | dotfiles `src/skills/clean-build-artifacts` | Local checkouts under `~/RiderProjects` |
| `pair-sessions` | dotfiles `home/dot_claude/skills/pair-sessions` | Other agent sessions on the same Mac |
| `vitals-checklist`, `vitals-keys` | `ANcpLua/vitals` `skills/` | The `vitals` CLI and the menu app |
| `debug-trace` | `ANcpLua/RefTrace` marketplace | Already on the account as its own plugin |
