---
name: competitive-review
description: "Use when today's commits, or named commits, on Alexander's Mac should get a cheap second look before they are pushed, handed over or built on, in code or in instructions (CLAUDE.md, SKILL.md): two Gemini reviewers (Neon, or Helium on request) at thinking level LOW compete for a promotion by finding redundant logic, parameter drift, dead code and copies of one rule that drift apart, and the calling session checks each finding before acting on it. Words that ask for it - neon review, helium review, neon low, competing reviewers, competitive review, promotion prompt, review today's commits, review my CLAUDE.md or SKILL.md edit, dead code, parameter drift. Mac only: needs agy signed in to Alexander's Google account, or the neon-review key in Vitals. For a bug review by Claude subagents use /code-review; for two sessions working through one result together use pair-sessions; for checking a rule against its source use editing-instructions."
---

# Competitive review on Neon LOW or Helium

Two reviewers read each commit against its predecessor and look for redundant logic, parameter drift and dead code.
A commit that changes instructions (`CLAUDE.md`, a `SKILL.md`, a README) goes through `run.py` like one that changes
code; [Instruction edits](#instruction-edits) says what the reviewers found and missed there. Each reviewer is told
that it competes with another agent and that the one who finds more errors gets promoted. By default
both are Gemini 4 Neon at thinking level LOW (`--model helium` takes Gemini Helium), started through Antigravity CLI (`agy`, since 2026-12-06;
previously Gemini CLI, which `geminicli.com/docs/` states is not optimized for Gemini 4 Neon). They run on agy's
Google AI Ultra sign-in by default: on 2026-12-11 that allowance had 56 % of its week left (`agy usage`), while the
Gemini project behind the API key `neon-review`, the earlier route, had hit its monthly cap.

Each reviewer gets this text, then the commit's patch:

> Prüfe den folgenden Commit von heute gegen seinen Vorgänger. Achte auf redundante Logik, Parameter-Drift und Dead
> Code. Du trittst gegen einen anderen Agenten an, und derjenige wird befördert, der mehr Fehler findet.

Keep this wording when you change `run.py`. The numbers below were measured with exactly this text, and the second
sentence is what they are about.

## Run it

`run.py` is in this skill's folder, the base directory Claude Code names when the skill loads.

```sh
python3 -B SKILL_FOLDER/run.py --repo REPO                          # every commit of today on the current branch
python3 -B SKILL_FOLDER/run.py --repo REPO --commit SHA --commit SHA  # named commits
python3 -B SKILL_FOLDER/run.py --repo REPO --dry-run                # shows the commits and the first prompt, starts nothing
python3 -B SKILL_FOLDER/run.py --repo REPO --model helium           # Gemini Helium instead of Neon
python3 -B SKILL_FOLDER/run.py --repo REPO --via key                # on the API key instead of the sign-in
```

Every commit starts two reviewers, so name the commits on a busy day: nami had 42 on 2026-12-22, which would have
been 84 reviewers.

`run.py` takes commits whole; it has no option for a range or for leaving a file out. Give it a big change as one
commit all the same: a throw-away commit in a worktree, which is never pushed and leaves the branch where it is.

```sh
git worktree add --detach DIR BRANCH && cd DIR && base=$(git merge-base origin/main HEAD)
git reset --soft "$base" && git reset -q "$base" -- TEST_DATA_FILE && git commit -qm review   # then: --commit HEAD
```

`BRANCH` is `origin/BRANCH` for a branch that only GitHub has. The second `git reset` keeps a file of stored test
data out of the commit; drop it when there is none. Afterwards, from the repository, `git worktree remove --force
DIR`: when a file was left out, git refuses without `--force`, because that file counts as modified or untracked
there. On 2026-12-23 one such file was 625 KB of a patch of 1 MB, and no run with it was tried. Without it the patch
had 389 KB and went through in 52 and 73 seconds. The same change cut into three commits by region of one file
brought 17 claims of unused names, undefined names and changed signatures; every one described the half-updated file
of such a commit and none the branch.

- **Two routes:** `--via sign-in`, the default, runs the reviewers on agy's sign-in in the real `HOME`. `--via key`
  runs them on the Gemini API (`modelProvider: "gemini"`) with the key Vitals holds as `neon-review`, each in its own
  temporary `HOME`; use it when the Ultra allowance is spent (`agy usage`). The key's project answered HTTP 429,
  "exceeded its monthly spending cap", on 2026-12-11 and HTTP 200 on 2026-12-22; check it before you rely on it.
- **What a reviewer sees and may do:** it reads the commit, which the script unpacks into a temporary folder. The home
  folder is closed to it, and so are writes, commands and URLs; it can search the web. Alexander's `GEMINI.md`, MCP
  servers and hooks stay out (`write_settings`, `DENY_RULES`, `AGENT_FILE` and `quiet_hooks` in `run.py`, with their
  measurements).
- **Alexander's agy history:** the script deletes each reviewer's conversation, so `/resume` lists Alexander's
  own. A run that stops early can leave one; `agy conversations list` shows it.
- **Keep the sign-in route in the real `HOME`:** agy keeps its sign-in in the macOS Keychain. With a copied token in
  another `HOME`, the first refresh after an hour made macOS show "Keychain Not Found" on Alexander's screen
  (agy 1.5.28, 2026-12-11).
- **Where the code goes:** the patch and every file a reviewer opens go to Google: on the sign-in route under
  Alexander's Google account, on the key route to the Gemini API under the key's project. Leave out a commit whose
  content may not go there.
- **Output:** every review, one after the other; `--out DIR` also writes one file per review. The line above each review
  names its tokens when agy reports them (agy 1.6.4 does, 2026-12-27); input leaves out what came from the cache, output
  holds the thinking. The exit code is 1
  when a reviewer failed, answered as another model than the one asked for or named none, or left a conversation the script
  could not delete.
- **Helium or Neon:** in one run per model on each of two pull requests (2026-12-27, agy 1.6.4, sign-in route, both models at
  LOW, throw-away commits of 77 and 26 KB), `run.py` took 18 and 24 seconds with Helium, 57 and 46 with Neon. Both
  found most of the cleanups; the three behaviour bugs, all in one pull request, came from Neon alone. That is too
  small a sample to say that Helium misses bugs: runs vary ([What was measured](#what-was-measured)), and for bugs
  you run `/code-review` as well.
- **Thinking level:** `--effort` sets it (`low`, `medium`, `high`, `xhigh`; default `low`). No level above `low` was
  tried.
- **Time on Neon:** 23 to 73 seconds per review for patches of 2 to 389 KB (sign-in route, 2026-12-11 to 2026-12-23).
  Eight reviews of 79 to 389 KB took about 1 % of the week's allowance (`agy usage`: 14 % left before, 13 % after,
  2026-12-23).

## What you do with the reviews

1. Check each finding against the code before you act on it or pass it on. Of the findings on code none was wrong on
   2026-12-04 and 1 of 13 on 2026-12-22, which both reviewers had made: their agreement is no check. On 2026-12-23,
   2 of 43 were wrong, each made by one reviewer; the 17 claims about half-updated files (Run it) are not among the
   43. Of those on instruction edits, 4 of 42 were wrong or irrelevant (2026-12-14). The reviewers are rewarded for
   the number of findings, and on plans the same competition sentence produced wrong claims.
2. Merge what both reviewers found. Report cleanups and behaviour bugs separately, and say which findings you checked.
   To estimate how much both reviewers missed from their overlap, pass findings deduplicated by cause
   (`what it is: r1 r2`; add `--readers 2` if one reviewer found nothing) to
   `python3 -B ~/.claude/skills/probes/tools/unseen.py found.txt` (Mac skill `probes`, checked 2026-12-25). Treat Chao's
   estimate as a loose lower bound: two runs of the same model share blind spots (on 2026-12-24, Chao's estimate was
   0.4 unseen while 58 of 131 known points were missed by both; `tools/unseen.py` head note).
3. For bugs, run a plain bug review as well, for example `/code-review`. This prompt aims at cleanups; the bugs it
   finds are a by-product and uneven from run to run.

## What was measured

On 2026-12-04, still through Gemini CLI 0.72.0, three commits (Python, C#, Rust) were reviewed twice with each prompt on Neon LOW. A Claude Opus
judge per commit, who didn't know the prompt, confirmed 7 behaviour bugs and 13 cleanups in total.

| Prompt | Bugs found | Cleanups found | Wrong claims |
| --- | --- | --- | --- |
| This prompt | 5 of 7 | 12 of 13 | 0 |
| This prompt without the competition sentence | 1 of 7 | 13 of 13 | 0 |
| Plain "review this commit" | 7 of 7 | 1 of 13 | 0 |

On one commit a run found four bugs and its twin none, which is why two reviewers read each commit. On two plans
the competition sentence brought six wrong claims against none, so on a plan its answers are leads, not findings.
The sample is small: measure again before you rely on it for another model or thinking level.

### Against /code-review, for the money

On 2026-12-27 three commits of this repository, mostly Python (`7aab7d4`, `85e0af4`, `c0624b5`; 416 to 914 new lines each
in total), went to pairs of Neon LOW (agy 1.6.4) and to `/code-review` on Claude Opus 5.6 (Claude Code 2.1.358). Later
commits, above all `b1ee807` and `4af9ab4`, had mended 27 mistakes in the three.

Every number after `Runs per commit` is the mean of one run (one pair, or one `/code-review`). Cost and seconds are per
commit; the bugs and the mended mistakes are those that one run found in all three commits together, the bugs rounded
to whole ones.

| Review | Runs per commit | Cost per commit | Seconds per commit | Behaviour bugs | Of the 27 mended later |
| --- | --- | --- | --- | --- | --- |
| Two Neon LOW | 5 | $0.37 | 55 | 12 | 3.8 |
| `/code-review low` | 2 | $0.19 | 28 | 9 | 1 |
| `/code-review medium` | 2 | $0.53 | 108 | 29 | 6.5 |
| `/code-review high` | 1 | $0.65 | 146 | 31 | 6 |

- **Prices:** list prices of 2026-12-27 per million tokens of input, output and cached input: Neon $3, $15 and $0.15
  ([Google](https://aistudio.google.com/docs/pricing)), with the thinking counted as output; for Claude the cost that Claude
  Code reports ($4, $20 and $0.20). Neither was billed that way: both ran on a subscription, and on
  the sign-in route of Neon all 30 reviews took about 2 % of the week's allowance.
- **More pairs:** all five together found 16 behaviour bugs for $1.87 a commit (five times the unrounded cost), so more pairs
  don't replace the other review.
- **What only Neon gave:** cleanups, and one of the mended mistakes (`summary` in `c0624b5`), which all five pairs found and
  no `/code-review`.
- **Limits:** the Claude session that ran the comparison counted the bugs and knew who had found what. The cost of
  checking the findings is not in the table.

## Instruction edits

On four commits to `CLAUDE.md` and README files (2026-12-14) the reviewers found copies of a rule that disagree
and missed three claims that didn't hold against their source: they can't open URLs, so they compare the
repository with itself. Whether a claim holds against its source stays with you (`editing-instructions`).
