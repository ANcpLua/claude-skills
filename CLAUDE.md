# claude-skills: instructions for agents

This repository is the only source of the skills in `plugins/<plugin>/skills/`: `ancplua`, and since
2026-12-15 `crew` (Mac only, `docs/specs/crew.md`). Its scripts go through every folder in `plugins/`
(`scripts/repo_plugins.py`). claude.ai syncs it from `main`, and every Claude surface loads the account's
copy, except Claude Code and agy on the Mac, which read this clone. [README.md](README.md) explains how an
edit travels and lists the skills that stay elsewhere because they need this Mac.

A change here reaches every Claude session that loads this plugin: claude.ai chat, Cowork, cloud
sessions and Claude Code. The repository is public, so anyone can read and install what you write,
and a plugin listed in Claude's directory reaches everyone who uses Claude.

- Edit a skill here and nowhere else. Copies in `~/.claude/skills`, on claude.ai or in a plugin
  cache are deployed output.
- Every change to `main` goes through a pull request, made on a branch in a worktree: a ruleset refuses
  direct pushes, and claude.ai syncs the account copy on a merge, not on a push (measurements in the
  README). Leave the clone `~/RiderProjects/claude-skills` on a clean `main`, because Claude Code and agy
  on the Mac read the skills from it live. No `plugin.json` and no marketplace entry has a `version`: a number
  that nobody raises keeps an install from GitHub on its first copy (`check_skills.py` refuses one; README, How an
  edit reaches each surface).
- Whoever merges runs `git pull --ff-only` in that clone at once and follows "After a merge" in dotfiles
  `docs/mac/skills.md`, which covers what Alexander is told and the copies in Gemini Web
  (`gemini-web-skill-sync`). `ancplua@synced` and `ancplua@inline` stay off on the Mac, so that only the clone's
  copy loads there: `@synced` is the copy Claude Code downloads, `@inline` the one Claude.app hands to the sessions
  it starts (`scripts/check_sync.py`, invariant 2). `crew` has no account copy: the marketplace leaves out what only
  the Mac can run (`MAC_ONLY` in `scripts/repo_plugins.py`, since 2026-12-31).
- A skill folder is self-contained: `SKILL.md`, its references, examples and scripts, and the
  verifier that proves them. It works as an ordinary directory copy, with no other files from this
  repository. A file two skill folders share is therefore a byte-identical copy in each, listed in `COPIES` of
  `scripts/check_skills.py`, which fails when the copies differ (since 2026-12-15 `tmux_core.py` of crew and
  tgc, `docs/specs/crew.md`, One tmux core).
- Before merging, run `python3 scripts/check_skills.py` and `claude plugin validate` on `.`, `plugins/ancplua` and
  `plugins/crew`, where the missing version is the only warning; of these, CI runs only `check_skills.py`. Then try the working tree
  with `claude --setting-sources project --plugin-dir plugins` on a prompt that should load the changed skill
  and on one that should not. Without `--setting-sources project` the personal settings apply, and since
  2026-12-26 they switch `ancplua@inline` off, which is also the name of the working tree's copy.
- Each skill's verifier command is its job in `.github/workflows/verify.yml`, which runs when the skill's
  folder changed and every Monday. The agents that tried the skill are its test: when they did well, merge.
  CI runs beside other work, such as the Gemini Web upload. When it turns red during the upload, stay calm and
  finish: the fix brings the next CI run, and the skill is uploaded again then. Give
  `mstest/scripts/verify_capabilities.py` an `--output` outside the repository. When the Monday run reports
  a newer package version, recheck the skill against it, then raise the pin.
- crew's contract tests and canaries (`tests/test_contracts.py` in its skill folder) check the tools
  installed on the Mac, macOS's sandbox among them, which keeps its readers from writing. They skip in CI, so run
  them on the Mac after a change to crew.
- Before a change to px-check read [docs/specs/px-check.md](docs/specs/px-check.md): what Alexander wants with it, how `px.py`
  is built, and the checks in `scripts/px-check/` that say whether it got better. Its own tests only say that nothing old
  came back. No line of a real session log goes into this repository.
- The daily `typespec-watch` run stays green by design; `gh issue list --label typespec-watch` shows what
  waits.
- `python3 scripts/ab_eval.py <skill>` (cases in `evals/<skill>.json`) and, for tgc, `scripts/tgc_eval.py`
  measure whether a skill improves results. They spend usage, so they run on demand.
- Descriptions follow the `editing-instructions` skill. After changing one, run
  `python3 scripts/trigger_test.py <skill>` and keep its cases in step with the skills.
- After a merge and that pull, start Claude Code once, because the account copy reaches the Mac only at a
  start, and run `python3 scripts/check_sync.py`: every line reads PASS or NOTE.
- When Alexander says they created a skill on claude.ai, adopt it with
  `python3 scripts/adopt_account_skill.py <name>` and follow what it prints.
- The repository is public. Write an outside issue in a commit message as `owner/repo 123`,
  without `#`, so the commit doesn't show up on that issue.
