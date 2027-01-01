---
name: competitive-review
description: "Use when today's commits, or named commits, on Alexander's Mac should get a second look before they are pushed, handed over or built on, in code or in instructions (CLAUDE.md, SKILL.md): Gemini reviewers (Neon LOW for a quick look, Neon XHIGH for a thorough one, Helium XHIGH for documents) compete for a promotion by finding bugs, redundant logic, parameter drift, dead code and copies of one rule that drift apart; the calling session checks each finding. Words that ask for it - neon review, helium review, neon low, neon xhigh, competing reviewers, competitive review, promotion prompt, review today's commits, review my CLAUDE.md or SKILL.md edit, dead code, parameter drift. Mac only: needs agy signed in to Alexander's Google account, or the neon-review key in Vitals. For a bug review by Claude subagents use /code-review; for two sessions working through one result together use pair-sessions; for checking a rule against its source use editing-instructions; for a whole document crew docs-review."
---

# Competitive review on Neon or Helium

Two reviewers, unless told otherwise, read each commit against its predecessor and look for redundant logic, parameter
drift and dead code; the bugs they meet on the way they report too.
A commit that changes instructions (`CLAUDE.md`, a `SKILL.md`, a README) goes through `run.py` like one that changes
code; [Instruction edits](#instruction-edits) says what the reviewers found and missed there. Each reviewer is told
that it competes with another agent and that the one who finds more errors gets promoted. By default
both are Gemini 4 Neon at thinking level LOW (`--model helium` takes Gemini Helium at XHIGH), started through
Antigravity CLI (`agy`, since 2026-12-06;
previously Gemini CLI, which `geminicli.com/docs/` states is not optimized for Gemini 4 Neon). They run on agy's
Google AI Ultra sign-in by default: on 2026-12-11 that allowance had 56 % of its week left (`agy usage`), while the
Gemini project behind the API key `neon-review`, the earlier route, had hit its monthly cap.

Each reviewer gets this text, then the commit's patch:

> Prüfe den folgenden Commit von heute gegen seinen Vorgänger. Achte auf redundante Logik, Parameter-Drift und Dead
> Code. Du trittst gegen einen anderen Agenten an, und derjenige wird befördert, der mehr Fehler findet.

Keep this wording when you change `run.py`. The numbers below were measured with exactly this text, and the second
sentence is what they are about.

## Which call when

| You want | Call |
| --- | --- |
| A look at code that nobody has read yet, in about a minute | `run.py` (two Neon LOW) |
| Many bugs, with ten minutes to wait | `run.py --effort xhigh --reviewers 1` (one Neon XHIGH) |
| As many bugs as possible, for twice the allowance | `run.py --effort xhigh` (two Neon XHIGH) |
| Bugs in about two minutes, few findings to sort | `/code-review medium` with Claude Opus 5.6 |
| A commit to documents or instructions | `run.py --model helium` (two Helium XHIGH) |
| Whether a whole document is out of date | `crew docs-review` (skill `crew`) |

A Neon LOW beside a Neon XHIGH added no bug in the measurement of 2026-12-27; a second Neon XHIGH added about seven to 44.
The reasons stand in two sources, kept apart because they were made in different ways: [Alexander's
experience](#alexanders-experience) and [What was measured](#what-was-measured). Where they differ, both stand.

## Run it

`run.py` is in this skill's folder, the base directory Claude Code names when the skill loads.

```sh
python3 -B SKILL_FOLDER/run.py --repo REPO                          # every commit of today on the current branch
python3 -B SKILL_FOLDER/run.py --repo REPO --commit SHA --commit SHA  # named commits
python3 -B SKILL_FOLDER/run.py --repo REPO --dry-run                # shows the commits and the first prompt, starts nothing
python3 -B SKILL_FOLDER/run.py --repo REPO --effort xhigh --reviewers 1  # one Neon XHIGH, the thorough look
python3 -B SKILL_FOLDER/run.py --repo REPO --model helium           # Gemini Helium at XHIGH instead of Neon
python3 -B SKILL_FOLDER/run.py --repo REPO --via key                # on the API key instead of the sign-in
```

Every commit starts two reviewers unless `--reviewers` says otherwise, so name the commits on a busy day: nami had 42 on
2026-12-22, which would have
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
  own. A run that stops early can leave one; `agy conversations clean --agent competitive-review --dry-run` lists
  it and `--yes` deletes it (agy 1.6.7+; filter-based clean skips conversations modified in the last 10 minutes
  unless a shorter positive `--older-than` is passed, and leaves `brain/<id>` behind).
- **Keep the sign-in route in the real `HOME`:** agy keeps its sign-in in the macOS Keychain. With a copied token in
  another `HOME`, the first refresh after an hour made macOS show "Keychain Not Found" on Alexander's screen
  (agy 1.5.28, 2026-12-11).
- **Where the code goes:** the patch and every file a reviewer opens go to Google: on the sign-in route under
  Alexander's Google account, on the key route to the Gemini API under the key's project. Leave out a commit whose
  content may not go there.
- **Output:** every review, one after the other; `--out DIR` also writes one file per review. The exit code is 1
  when a reviewer failed, answered as another model than the one asked for or named none, or left a conversation the script
  could not delete.
- **Helium or Neon:** in one run per model on each of two pull requests (2026-12-27, agy 1.6.4, sign-in route, both models at
  LOW, throw-away commits of 77 and 26 KB), `run.py` took 18 and 24 seconds with Helium, 57 and 46 with Neon. Both
  found most of the cleanups; the three behaviour bugs, all in one pull request, came from Neon alone. That is too
  small a sample to say that Helium misses bugs: runs vary ([What was measured](#what-was-measured)), and for bugs
  you run `/code-review` as well.
- **How many, and how long they may take:** `--reviewers` takes 1 to 4, default 2. `--timeout` defaults to 1200 seconds per reviewer.
- **Thinking level:** `--effort` sets it (`low`, `medium`, `high`, `xhigh`). Neon starts at `low`, Helium at `xhigh`,
  since Alexander finds Helium LOW of no use.
- **Time on Neon XHIGH:** 369 to 612 seconds per review (12 reviews, sign-in route, 2026-12-27; the Mac throttled for heat
  in part of them), so a timeout below 612 would have lost one. The 12 took about 5 % of the week's allowance.
- **Time on Neon LOW:** 23 to 73 seconds per review for patches of 2 to 389 KB (sign-in route, 2026-12-11 to 2026-12-23).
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
3. After Neon LOW or Helium run a plain bug review as well, for example `/code-review`. This prompt aims at cleanups; at
   LOW the bugs it finds are a by-product and uneven from run to run. Neon XHIGH finds many bugs beside the cleanups, and
   still not all that `/code-review` finds.

## What was measured

On 2026-12-04, still through Gemini CLI 0.72.0, three commits (Python, C#, Rust) were reviewed twice with each prompt on
Neon LOW. A Claude Opus
judge per commit, who didn't know the prompt, confirmed 7 behaviour bugs and 13 cleanups in total.

| Prompt | Bugs found | Cleanups found | Wrong claims |
| --- | --- | --- | --- |
| This prompt | 5 of 7 | 12 of 13 | 0 |
| This prompt without the competition sentence | 1 of 7 | 13 of 13 | 0 |
| Plain "review this commit" | 7 of 7 | 1 of 13 | 0 |

On one commit a run found four bugs and its twin none, which is why two reviewers read each commit. On two plans
the competition sentence brought six wrong claims against none, so on a plan its answers are leads, not findings.
The sample is small.

### Neon LOW, Neon XHIGH and /code-review

On 2026-12-27 three commits of this repository, mostly Python (`7aab7d4`, `85e0af4`, `c0624b5`; 416 to 914 new lines
each), went
to Neon through `run.py` (agy 1.6.4, sign-in route) and to `/code-review` on Claude Opus 5.6 (Claude Code 2.1.358). A bug is
wrong behaviour on a plausible input. The numbers are different bugs in all three commits together, the mean of the runs.

| Review | Bugs | Seconds per commit | List price per commit |
| --- | --- | --- | --- |
| One Neon LOW | 10.5 | 50 | $0.18 |
| Two Neon LOW | 13 | 55 | $0.37 |
| One Neon XHIGH | 44 | 514 | $1.44 |
| Neon XHIGH and Neon LOW | 44 | 514 | $1.63 |
| Two Neon XHIGH | 50.5 | 535 | $2.88 |
| `/code-review medium`, Claude Opus 5.6 | about 26 | 108 | $0.53 |
| `/code-review high`, Claude Opus 5.6 | about 27 | 146 | $0.65 |

- **What it costs to read:** one Neon XHIGH also brought about 57 edge cases and 24 cleanups. `/code-review` stops at
  ten findings
  per commit unless `--max-findings` says otherwise, and reached ten in every medium and high run; without that limit it
  wasn't tried.
- **Each finds what the other doesn't:** `/code-review` alone saw that `standins` started real programs when
  the line set PATH (mended in `bf1ce91`).
- **Wrong claims:** 2 of 169 different points, both from Neon XHIGH.
- **How far to trust it:** the judge was a Claude session. It judged the 373 Neon findings before it knew the level behind
  each, and counted `/code-review` afterwards, knowing whose they were. Neon XHIGH ran twice with two reviewers, Neon LOW
  once, `/code-review medium` twice, `high` once.
- **Prices:** list prices of 2026-12-27 per million tokens of input, output and cached input: Neon $3, $15 and $0.15
  ([Google](https://aistudio.google.com/docs/pricing)), with the thinking counted as output; for Claude the cost that
  Claude Code reports (reckoned at $4, $20 and $0.20 per million tokens). Neither was billed that way, both ran on a subscription. `run.py` prints no tokens.

### Documents with planted mistakes

On 2026-12-27 five documents of this repository got 20 mistakes and a false `AGENTS.md`, and each model read them once
with the
order of `crew docs-review`. Claude Fable XHIGH found 20 (764 s), Claude Opus XHIGH 18 (240 s), Helium XHIGH and Helium HIGH
14 each (156 and 149 s). All four reported the `AGENTS.md`. Claude Opus had chosen the mistakes, which can favour Claude.

## Alexander's experience

Told on 2026-12-27, from a month of daily use on the API key and on the subscription. It wasn't measured again.

- **Neon LOW:** for everything that nobody has looked at yet, and when it has to be really fast; the best pick there
  after Claude
  Opus XHIGH. On the API key very cheap and better than on the subscription.
- **Neon medium:** always worse and slower than LOW. **Neon HIGH:** sometimes better than XHIGH.
- **Neon XHIGH:** for everything that is already known, also as orchestrator. It thinks long and is steadily useful, on the
  subscription much faster, with ideas of its own, and it takes feedback well. It needs clear instructions and a next
  one when
  it is done. Up to five at once are manageable. As a writing worker XHIGH is the better level nine times in ten.
- **Helium XHIGH:** the only one of the team for documents, 10 to 20 % ahead of the second best at finding what is out of
  date. More effort is not more knowledge there: on simpler documents HIGH often beats XHIGH. Helium LOW is of no use.
- **agy itself:** the shared server is worth using; the built-in orchestrator and swarm were not (mid-December 2026).

## Instruction edits

On four commits to `CLAUDE.md` and README files (2026-12-14) the reviewers found copies of a rule that disagree
and missed three claims that didn't hold against their source: they can't open URLs, so they compare the
repository with itself. Whether a claim holds against its source stays with you (`editing-instructions`).
