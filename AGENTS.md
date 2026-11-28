# claude-skills: instructions for agents

This repository is the only source of the skills in `plugins/ancplua/skills/`. claude.ai syncs it
from `main`, and every Claude surface loads the account's copy. [README.md](README.md) explains how
an edit travels and lists the skills that stay elsewhere because they need this Mac.

- Edit a skill here and nowhere else. Copies in `~/.claude/skills`, on claude.ai or in a plugin
  cache are deployed output.
- A skill folder is self-contained: `SKILL.md`, its references, examples and scripts, and the
  verifier that proves them. It works as an ordinary directory copy, with no other files from this
  repository.
- Before pushing, run `python3 scripts/check_skills.py`, `claude plugin validate .` and
  `claude plugin validate plugins/ancplua`. CI runs the first one and every skill verifier. Then
  test the working tree with `claude --plugin-dir plugins/ancplua` on a prompt that should load the
  skill you changed, and on one that should not.
- After changing a skill with buildable examples, run its verifier from the skill folder with SDK
  11.0.100: `csharp-15/verify.py`, `csharp-union-types/scripts/verify.py` and
  `mstest-assertions/scripts/verify_examples.py`.
- Descriptions follow the `editing-instructions` skill: the trigger comes first, at most 1,024
  characters, and only the frontmatter keys of the Agent Skills spec. After changing one, run
  `python3 scripts/trigger_test.py` and keep its cases in step with the skills.
- Leave `version` out of `plugin.json` unless the first-push check in the README shows that
  claude.ai needs it.
- The repository is public. Write an outside issue in a commit message as `owner/repo 123`,
  without `#`, so the commit doesn't show up on that issue.
