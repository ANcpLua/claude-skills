# Adopting this repository as the skill source

Prepared 2026-11-28. Nothing below has run yet. Delete this file once every step is done.

## What changed against the existing copies

The plugin copies started from the existing skills and were then corrected by playground builds
on SDK 11.0.100 (GA), MSTest 4.5.3 and Microsoft.Testing.Platform 2.5.3:

| Skill | Corrections |
| --- | --- |
| `csharp-15` | `UseRuntimeAsync` has no effect, in either direction; string and array element access never reaches an extension indexer; memory-safety step 1 needs `AllowUnsafeBlocks` only for an unsafe context; analyzers read `SourceModule.MemorySafetyRulesVersion`; `closed` on `net10.0` needs the `IsClosedTypeAttribute` polyfill |
| `csharp-union-types` | New `polyfills/IsClosedTypeAttribute.cs`; closed-hierarchy JSON needs `$type` first or `AllowOutOfOrderMetadataProperties`, and throws `NotSupportedException`; new `TypeClassifier` row for closed hierarchies; diagnostics promoted through `WarningsAsErrors` because `.editorconfig` sections don't apply under symlinked folders; `allowPrerelease` off; RC-era define and comments renamed; `scripts/sync.py` and its tests removed, since the marketplace replaces the export |
| `mstest-assertions` | Rechecked on 4.5.3; `IsExactInstanceOfType`, inclusive bounds, `IsNegative` and the `delta` overloads added; null-collection behavior; MSTEST analyzer table; `ref` comes from the RefTrace package on nuget.org; examples pinned to SDK 11.0.100 and MSTest.Sdk 4.5.3 and verified in `Recommended` analyzer mode |
| `use-railway` | Description cut from 1,019 to 533 characters (the claude.ai limit is 1,024), with the onboarding instruction left to the body and the triggers scoped to Railway. A precaution, not a measured fix: on 2026-11-28 the old description also stayed silent on an OpenTelemetry prompt in three runs |
| `editing-instructions` | The Mac-only paragraph and the Codex-based skill test are left out; skill-description rules added |

Checked on 2026-11-28 with Claude Code 2.1.332 and the default model:

- `claude plugin validate` passes for the marketplace and the plugin. The warnings are the
  intentionally missing `version` and the directory-listing checks, which a plugin outside
  Anthropic's directory doesn't need.
- `claude --plugin-dir plugins/ancplua` lists the five skills as `ancplua:*`.
- Each skill's verifier passes on the plugin copy: `csharp-15` (all examples),
  `csharp-union-types` (51/51), `mstest-assertions` (18 examples and both AOT probes).
- Trigger test, with personal skills hidden through `--setting-sources project`: one realistic
  prompt per skill loaded that skill, and an OpenTelemetry prompt loaded none
  (`python3 scripts/trigger_test.py`).

## Steps, in order

Status on 2026-11-28 is in brackets.

1. **Repository** [done]. `ANcpLua/claude-skills` is public: nothing in it is private that isn't
   public already (no secrets; `nami` and the author name are already public in other ANcpLua
   repositories), and standard GitHub-hosted runners are free only for public repositories.
2. **Mac settings** [done]. Both syncs on, `skillOverrides` for eight overlapping Anthropic skills,
   `mattpocock-skills@synced` and `debug-trace@reftrace` off. `debug-trace@synced` and
   `ancplua-lean-proof@synced` load; neither brings hooks or servers.
3. **Account (a person)** [done 16:49]. Customize > Plugins > Add > Add marketplace: select
   `ANcpLua/claude-skills` and Sync. Under Manage marketplaces, turn on **Sync automatically** for
   it. Turn on the plugin `ancplua`.
4. **First sync** [done: `ancplua@synced` 1.0.0 equals `origin/main`]. Start Claude Code once, then `python3 scripts/check_sync.py` must show
   the plugin present and equal to `origin/main`.
5. **Merge-trigger check** [open: with the next pull request that changes a skill]. Merge a pull request with a version bump and confirm with
   `check_sync.py` after the next start that the account copy followed.
6. **Remove the duplicates on the Mac** [done; copies in `~/.Trash/claude-skills-duplicates-2026-11-28`]. Delete the links `~/.claude/skills/csharp-15`,
   `csharp-union-types` and `editing-instructions` and move the folders `mstest-assertions` and
   `use-railway` to the Trash. `check_sync.py` must then pass completely.
7. **editing-instructions** [done: dotfiles 7dbe65d]. Remove `src/skills/editing-instructions` from the dotfiles with
   its links in `~/.agents/skills` and `~/.claude/skills`, and move its Mac paragraph into
   `~/.claude/CLAUDE.md`.
8. **Old sources** [moved to the December 1 Codex removal in `~/.claude/CLAUDE.md`, because the ChatGPT sync agents still read and write them]. Archive `ANcpLua/csharp-union-types`. In `ANcpLua/csharp15`, delete
   `skill/` and `cloud/releases.json` and point the README here.
9. **`~/.claude/CLAUDE.md`** [done: dotfiles 14b7596 and 7dbe65d]. One row for this repository, the sync settings and the adopt
   flow, replacing the rows for editing-instructions and the two C# skills.
