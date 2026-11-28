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

1. **Repository.** Create `ANcpLua/claude-skills` as a public repository and push `main`. It is
   public because nothing in it is private that isn't public already (checked 2026-11-28: no
   secrets; `nami` and the author name are already public in other ANcpLua repositories), and
   standard GitHub-hosted runners are free only for public repositories. `.github/workflows/verify.yml`
   runs the manifest check and the three skill verifiers on every push.
2. **Account (a person).** In Customize > Plugins > Add > Add marketplace, enter
   `ANcpLua/claude-skills`, turn on **Sync automatically**, and turn on the plugin `ancplua`.
3. **First-push check.** Change one word in a description, push, and confirm that the account copy
   shows it. If it doesn't, add `"version": "1.0.0"` to `plugins/ancplua/.claude-plugin/plugin.json`
   and record in the README that every change raises it.
4. **Mac settings.** In `~/.claude/settings.json`: `"syncClaudeAiPlugins": true`, keep
   `"syncClaudeAiSkills": false`, and add `"mattpocock-skills@synced": false` unless that plugin
   is removed from the account. Restart Claude Code and confirm that `claude plugin list` shows
   `ancplua@synced` as enabled.
5. **Remove the duplicates on the Mac.** Delete the links `~/.claude/skills/csharp-15` and
   `~/.claude/skills/csharp-union-types` and the folders `~/.claude/skills/mstest-assertions` and
   `~/.claude/skills/use-railway`. Otherwise each skill is listed twice, as `csharp-15` and
   `ancplua:csharp-15`, and the two copies compete for the same requests.
6. **editing-instructions.** Remove `src/skills/editing-instructions` from the dotfiles together
   with its links, and move its Mac paragraph (chezmoi source first, `git pull --ff-only`, scoped
   apply) into `~/.claude/CLAUDE.md`.
7. **Old sources.** Archive `ANcpLua/csharp-union-types`. In `ANcpLua/csharp15`, delete `skill/`
   and `cloud/releases.json` and point the README at this repository; keep the `Union/` demo there
   or move it too.
8. **`~/.claude/CLAUDE.md`.** Replace the rows "Skill editing-instructions" and "Skills csharp-15
   and csharp-union-types" with one row:

   | What | Owner | Where and how |
   | --- | --- | --- |
   | Portable skills: csharp-15, csharp-union-types, mstest-assertions, use-railway, editing-instructions | `ANcpLua/claude-skills` | One plugin `ancplua` in that repository's marketplace. claude.ai syncs it on each push to `main`; chat, Cowork, cloud sessions and Claude Code load it from the account (`ancplua@synced`). Edit the clone under `~/RiderProjects/claude-skills`, test with `claude --plugin-dir plugins/ancplua`, push. |

   Also note in the Rules list that `syncClaudeAiPlugins` is `true` and why
   `syncClaudeAiSkills` stays `false`.

9. **Optional, after the December 1 Codex removal.** Drop the local `reftrace` marketplace and
   `debug-trace@reftrace` from `settings.json`, so `debug-trace` also arrives only through the
   account as `debug-trace@synced`. Until then the local copy wins the name, and the synced copy
   is listed as not loaded.
