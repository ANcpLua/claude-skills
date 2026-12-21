# claude-skills: instructions for agents

This repository is the only source of the skills in `plugins/<plugin>/skills/`: `ancplua`, and since
2026-12-15 `crew` (Mac only, `docs/specs/crew.md`). Its scripts go through every folder in `plugins/`
(`scripts/repo_plugins.py`). claude.ai syncs it from `main`, and every Claude surface loads the account's copy, except Claude Code and agy on the
Mac, which read this clone. [README.md](README.md) explains how
an edit travels and lists the skills that stay elsewhere because they need this Mac.

Before you change anything here, take a moment. A change reaches every Claude session that loads
this plugin: claude.ai chat, Cowork, cloud sessions and Claude Code. The repository is public, so
anyone can read and install what you write, and a plugin listed in Claude's directory reaches
everyone who uses Claude. Be certain of what you change and why, and leave the skills a little
better than you found them.

- Edit a skill here and nowhere else. Copies in `~/.claude/skills`, on claude.ai or in a plugin
  cache are deployed output.
- Every change to `main` goes through a pull request; a GitHub ruleset refuses a direct push since
  2026-12-01. claude.ai syncs the account copy within seconds when a pull request merges, but not on
  a push, although a push puts the same commit on `main`; the account copy would then wait for the
  next merge or for Check for updates in Customize > Plugins > Manage marketplaces. Measured: merges reached the account after 5 s
  (2026-11-29 and 2026-12-01); direct pushes had not after 31 minutes (here, 2026-11-29) and
  15 minutes (`ANcpLua/RefTrace`, 2026-12-01). The README has the details. A change needs no raise
  of `version` in `plugins/ancplua/.claude-plugin/plugin.json` (dropped 2026-12-13): claude.ai
  numbers the account copy with its own counter (`ancplua` 0059 after pull request 80, 0061 after
  82, while `plugin.json` went 1.10.10 to 1.10.12), and the plugin loading reference says the
  manifest's `version` isn't read for a marketplace hosted on claude.ai (read 2026-12-13).
- Whoever merges runs `git pull --ff-only` in `~/RiderProjects/claude-skills` at once: since
  2026-12-13 Claude Code on the Mac reads these skills from that clone through links in
  `~/.claude/skills`, with `ancplua@synced` off, and open sessions pick up the edit live. crew needs
  no account copy: only the Mac can run it, and the account doesn't install a newly listed plugin by
  itself (no Claude Code start brought `crew@synced` after pull request 107, measured 2026-12-15);
  if Alexander turns it on in Customize > Plugins, `crew@synced` goes off too. agy reads
  the clone through `~/.gemini/config/skills.json` (read 2026-12-08). A skill change needs no word
  to Alexander; a merge that adds commands, agents, hooks or MCP servers, which load at start, is
  told to them with a restart (dotfiles `docs/mac/skills.md`, After a merge). For the same reason, edit on a branch in a worktree and leave that clone on
  a clean `main`. When a skill Gemini Web holds changed, replace and install it there through the
  Mac skill `gemini-web-skill-sync` (which uses Claude in Chrome; `agy` has no browser, so Neon
  mails a Claude Code session with `Report to:`).
- A skill folder is self-contained: `SKILL.md`, its references, examples and scripts, and the
  verifier that proves them. It works as an ordinary directory copy, with no other files from this
  repository. A file two skill folders share is therefore a byte-identical copy in each, listed in `COPIES` of
  `scripts/check_skills.py`, which fails when the copies differ (since 2026-12-15 `tmux_core.py` of crew and
  tgc, `docs/specs/crew.md`, One tmux core).
- Before merging, run `python3 scripts/check_skills.py`, `claude plugin validate --strict .`,
  `claude plugin validate --strict plugins/ancplua` and `claude plugin validate --strict plugins/crew`
  (`--strict` fails on warnings the runtime tolerates, such as the `version` field that `plugins/crew`
  was missing before `2c9a624` added it; all three exit 0 on Claude Code 2.1.353, 2026-12-21). CI runs the first one and every skill verifier. Then
  test the working tree with `claude --plugin-dir plugins/ancplua` on a prompt that should load the
  skill you changed, and on one that should not.
- After changing a skill with buildable examples, run its verifier from the skill folder with SDK
  11.0.101: `csharp-15/verify.py`, `csharp-union-types/scripts/verify.py` and
  `mstest-assertions/scripts/verify_examples.py`. `dotnet-package-api/verify.py` needs network access
  to nuget.org and to `ANcpLua/dotnet-api-notes`. `mstest/scripts/verify_capabilities.py` takes its
  versions as arguments (CI passes MSTest 4.5.3, SDK 11.0.101, `net11.0`, `--hosting --native-aot`);
  give it `--output` outside the repository. `nami-typespec/scripts/verify.py` needs bun and the npm
  registry; with `--nami <checkout>` it also compares the names the skill uses with `ANcpLua/nami`.
- CI runs a skill's verifier only when that skill's folder or `.github/workflows/verify.yml` changed,
  and all of them every Monday. The Monday run also fails when a pinned package version is no longer
  the newest stable one on nuget.org (`scripts/check_pinned_versions.py`, MSTest for now): recheck the
  skill against the new version, then raise the pin. `nami-typespec` follows nami instead of npm: its
  verifier fails when nami pins another TypeSpec version than the skill was checked with. crew's tests run
  from `plugins/crew/skills/crew` with `python3 -B -m unittest discover -s tests` (the tmux ones need tmux
  and zsh); CI runs them when anything under `plugins/crew/` changed. Its contract tests and canaries
  (`tests/test_contracts.py`, alone with `-p test_contracts.py`) check the tools installed on the Mac and
  skip off macOS, so CI runs only that module's Harness tests (its deadline and tmux watcher); `mac-versions`
  runs the rest (since 2026-12-15). A daily job
  (`.github/workflows/typespec-watch.yml`, `scripts/typespec_watch.py`) keeps one issue per TypeSpec
  release, labelled `typespec-watch`: a preview of which probes a new release changes, with the release notes of the packages nami installs
  (entries that name something in nami's contract sources are marked), then, once nami
  has taken it and every probe passes, a pushed branch `typespec/<version>` with the three mechanical
  edits and a link to open the pull request. It stays green by design; `gh issue list --label
  typespec-watch` shows what waits. `gh workflow run verify.yml` runs all of them on demand, for example
  after raising the pinned SDK.
- To learn whether a skill improves results, add cases to `evals/<skill>.json` and run
  `python3 scripts/ab_eval.py <skill>` (arm A without the plugin, arm B with it, graded by Release builds
  and patterns). It spends usage on every run, so it runs on demand, not in CI. tgc acts on the Mac
  instead of writing code, so it has its own runner, `scripts/tgc_eval.py` (trigger, process, judge).
- Descriptions follow the `editing-instructions` skill: the trigger comes first, at most 1,024
  characters, and only the frontmatter keys of the Agent Skills spec. After changing one, run
  `python3 scripts/trigger_test.py` (or `trigger_test.py <skill>`, that skill's cases and every request that
  should load none) and keep its cases in step with the skills.
- After a merge and that pull, start Claude Code once (the account copy, which the other surfaces
  load, reaches the Mac only at a start) and run `python3 scripts/check_sync.py`. Every line must
  read PASS or NOTE; crew's NOTE says the account doesn't hold it, which it needn't. If its no-drift
  line fails after a merge that changed `plugins/ancplua` without raising `version`, the version
  raise comes back: in this file, in `check_skills.py` and in its CI step.
- When Alexander says they created a skill on claude.ai, adopt it with
  `python3 scripts/adopt_account_skill.py <name>` and follow what it prints.
- The repository is public. Write an outside issue in a commit message as `owner/repo 123`,
  without `#`, so the commit doesn't show up on that issue.
