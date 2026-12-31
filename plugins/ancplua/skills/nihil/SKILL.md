---
name: nihil
description: Use when a repository, project, package or folder has to justify what is in it - "was kann weg", "was braucht hier keiner mehr", "räum hier auf", what can go, dead code, unused API, files or dependencies, first-principles cleanup - or when Alexander says nihil, Shiva, Ma'at, Athena, Odin, Zeus or raze. Names the users that no search on this disk finds, and what the gods of the old nihil plugin are in Claude Code today. For bugs in a change use /code-review, for tidying the current diff /simplify, for bin and obj folders clean-build-artifacts.
---

# Nihil

Nothing is sacred, and nothing is worthless by default: what stays is what somebody needs.

One agent is enough for this. Two things go wrong.

**It stops too early.** Count from the entry points what can be reached, with a script over the compiler's own index
where there is one; names in data files, scripts and other build variants are not in it. Take the rest out and count
again, because what only dead code called is dead now too, until a pass finds nothing new. Compare what the program does
before and after.

**It misses the user on another disk.** Ask for users in three places:

1. **Beside it:** the other repositories in the same folder. Nothing in Vitals calls twelve functions of its mail
   client, and Pigeon next to it lives on them.
2. **On GitHub:** `gh search code '"PACKAGE"' --owner OWNER` finds the owner's private repositories too, and without
   `--owner` it finds strangers. Note which version each one pins, and whether it is archived. Look whether the repository
   you stand in is archived itself.
3. **Where it is published:** the package's page on nuget.org, npm or PyPI, with its downloads and dependents.

Then prove it in a copy: delete, build, test, and build the users you found against what is left.

Report three lists: what can go and why, what looks dead and lives and who calls it, and what you could not see. What
others see from outside goes when Alexander says so.

Where this comes from, 2026-12-31: in 18 runs over repositories with known dead code no model deleted anything that
lives, but Haiku 5.5 left much of the dead code standing each time and Opus 5.6 in one of six runs. On three real
repositories, one run each way, Opus alone never asked beyond this disk. With this page it found users on GitHub every
time: five repositories of one library, one of ErrorOrX, and two that need a script of Vitals which looks dead there.
The two libraries it also built against what was left.

## The gods today

| God | Today |
| --- | --- |
| Shiva, who deletes | this page |
| Ma'at, who weighs a change | `/code-review`, and `/simplify` to tidy it |
| Odin, who researches | `/deep-research QUESTION` |
| Athena, who redesigns | "use a workflow: three designs from different angles, then judge them against each other" |
| Zeus, who leads them all | `/effort ultracode` |
| Raze, who asks nobody | the working agreement: in Alexander's repositories design and deletions are the agent's call |
| The modes, which locked the door | `claude --restricted --tools "Read,Grep,Glob" --strict-mcp-config` for a session that can only read |

The lock is the one thing that no model can promise by itself. Plan mode is none where bypass permissions are available:
on 2026-12-31 (Claude Code 2.1.358, macOS) all 18 ways to write got through it, and none through the command above.
