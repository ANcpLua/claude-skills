---
name: competitive-review
description: "Use when today's commits, or named commits, on Alexander's Mac should get a cheap second look before they are pushed, handed over or built on, in code or in instructions (CLAUDE.md, SKILL.md): two Gemini 4 Neon reviewers at thinking level LOW compete for a promotion by finding redundant logic, parameter drift, dead code and copies of one rule that drift apart, and the calling session checks each finding before acting on it. Words that ask for it - neon review, neon low, competing reviewers, competitive review, promotion prompt, review today's commits, review my CLAUDE.md or SKILL.md edit, dead code, parameter drift. Mac only: needs agy signed in to Alexander's Google account, or the neon-review key in Vitals. For a bug review by Claude subagents use /code-review; for two sessions working through one result together use pair-sessions; for checking a rule against its source use editing-instructions."
---

# Competitive review on Neon LOW

Two reviewers read each commit against its predecessor and look for redundant logic, parameter drift and dead code.
A commit that changes instructions (`CLAUDE.md`, a `SKILL.md`, a README) goes through `run.py` like one that changes
code; [Instruction edits](#instruction-edits) says what the reviewers found and missed there. Each reviewer is told
that it competes with another agent and that the one who finds more errors gets promoted. Both are
Gemini 4 Neon at thinking level LOW, started through Antigravity CLI (`agy`, since 2026-12-06;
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
python3 -B SKILL_FOLDER/run.py --repo REPO --via key                # on the API key instead of the sign-in
```

- **Two routes:** `--via sign-in`, the default, runs the reviewers on agy's sign-in in the real `HOME`. `--via key`
  runs them on the Gemini API (`modelProvider: "gemini"`) with the key Vitals holds as `neon-review`, each in its own
  temporary `HOME`; use it when the Ultra allowance is spent (`agy usage`). On 2026-12-11 the key's project answered
  with HTTP 429, "exceeded its monthly spending cap"; check it again before you rely on it.
- **What a reviewer sees:** for each commit the script unpacks that commit into a temporary folder, so the reviewers
  read the code the patch belongs to. On the sign-in route the script writes a project agent
  `.agents/agents/competitive-review.md` with `inheritCustomizations: false` and `inheritMcp: false` into that
  folder. Measured (agy 1.5.28, 2026-12-11): under that agent a reviewer got agy's own system prompt, the patch, and
  the names, paths and one-line descriptions of the 22 skills agy loads for Alexander; it did not get
  `~/.gemini/GEMINI.md`, the commit's own `GEMINI.md` or `AGENTS.md`, MCP servers, subagents or slash commands, and
  agy ran none of the hooks in `~/.gemini/config/hooks.json`. Should a later agy run them, the reviewer's
  environment keeps them out: agent-aspects finds its `off` file in `AGENT_ASPECTS_CONFIG`, and agent-mail, which has
  no off switch, gets an empty registry (`AGENT_MAIL_STATE`) and a Neon check without an answer
  (`AGENT_MAIL_NEON_CHECK_CMD`), so it neither registers the reviewer nor tells it an address or hands it mail (and
  `run.py` verifies `model` from the stream-json `init` event on every run). On the key route the temporary `HOME`
  keeps all of these out, skills included.
- **What a reviewer may do:** both routes run with `--disable-slash-commands`, `allowNonWorkspaceAccess: false`,
  `read_file` allowed on the unpacked folder, and deny rules blocking `write_file(*)`, `command(*)`, `mcp(*)`,
  `execute_url(*)` and `download_url(*)` so they cannot write files or run commands.
- **Alexander's agy history:** after each review on the sign-in route the script deletes the reviewer's conversation
  with `agy conversations clean --yes <ID>` and removes its folder under `~/.gemini/antigravity-cli/brain/`, which
  that command leaves behind (agy 1.5.28, 2026-12-11), so `/resume` lists Alexander's own conversations. A run that
  stops before agy names its conversation can leave one; `agy conversations list` shows it.
- **Keep the sign-in route in the real `HOME`:** agy keeps its sign-in in the macOS Keychain. With a copied token in
  another `HOME`, the first refresh after an hour made macOS show "Keychain Not Found" on Alexander's screen
  (agy 1.5.28, 2026-12-11).
- **Where the code goes:** the patch and every file a reviewer opens go to Google: on the sign-in route under
  Alexander's Google account, on the key route to the Gemini API under the key's project. Leave out a commit whose
  content may not go there.
- **Output:** every review, one after the other. `--out DIR` also writes one file per review, and `--dry-run` prints
  the commits and the prompt without calling the API. The exit code is 1 when a reviewer exits non-zero, returns a
  non-`SUCCESS` status, gives no answer, or reports a model other than `gemini-4-neon` (or none) in `init`, and when
  a reviewer's conversation could not be deleted.
- **What it needs:** `agy` (Antigravity CLI) signed in (`agy login --status`) and `git`; `--via key` needs `vitals`
  for the key instead of the sign-in. Without them the script stops with a message, which is what happens on every
  surface other than the Mac.
- **Time:** 31 to 94 seconds per review for patches of 30 to 39 KB; twelve reviews ran at once without a rate-limit
  error (measured 2026-12-04 on the earlier Gemini CLI 0.72.0 runner with the key; switched to `agy 1.5.25` on
  2026-12-06). On the sign-in route two reviews of a 3 KB patch ran at once in 23 to 43 seconds, in two runs
  (agy 1.5.28, 2026-12-11), and eight reviews of patches of 5 to 28 KB, six at a time, took 27 to 38 seconds each
  (agy 1.5.30, 2026-12-14).

## What you do with the reviews

1. Check each finding against the code before you act on it or pass it on. In the measurement of 2026-12-04 no
   finding on a commit was wrong; on 2026-12-14, 4 of 42 were wrong or irrelevant (see Instruction edits). The
   reviewers are rewarded for the number of findings, and on plans the same competition sentence produced wrong
   claims.
2. Merge what both reviewers found. Report cleanups and behaviour bugs separately, and say which findings you checked.
3. For bugs, run a plain bug review as well, for example `/code-review`. This prompt aims at cleanups; the bugs it
   finds are a by-product and uneven from run to run.

## What was measured

On 2026-12-04 (on the earlier Gemini CLI 0.72.0 runner) three commits of that day (Python, C# and Rust) were reviewed twice with each prompt on Neon LOW. A
Claude Opus judge per commit checked every finding against the code without knowing which prompt a review came from.
The judges confirmed 7 behaviour bugs and 13 cleanups in total.

| Prompt | Bugs found | Cleanups found | Wrong claims |
| --- | --- | --- | --- |
| This prompt | 5 of 7 | 12 of 13 | 0 |
| This prompt without the competition sentence | 1 of 7 | 13 of 13 | 0 |
| Plain "review this commit" | 7 of 7 | 1 of 13 | 0 |

- The list of three things to look for finds the cleanups. The competition sentence adds bugs outside that list.
- The effect is uneven: on one commit a run with the sentence found four bugs and its twin found none. That is why
  the script starts two reviewers per commit.
- On two plans written before their code, the competition sentence added to a plain review found more real problems
  (9 against 7, and 5 against 4) and made six wrong claims against none. This skill reviews commits; a plan review
  with that sentence gives leads to check, not findings.
- The measurement is small: two runs per prompt and target, one judge per target. Measure again before you rely on
  these numbers for another model or thinking level.

## Instruction edits

On 2026-12-14 (agy 1.5.30, this prompt, `run.py` unchanged) the reviewers read the commits that had put a claim
into `CLAUDE.md` or `README.md` of `ANcpLua/claude-skills` which a fix of 2026-12-13 corrected (fixes b8fb9c7, 23b2889
and 5511ee4). `git blame -w` on each fix's parent named 516fc4a, 5511ee4, e300953 and ee0e1c7; two reviewers read each.

- Found, by both reviewers of 516fc4a: the commit added the 2026-12-07 measurement of `/reload-plugins` to
  `CLAUDE.md`, the README's merge steps and `mac-agents`, while the README's table row kept only 2026-11-28; the same
  measurement now stood in four places, and they proposed one place with pointers from the others. 5511ee4 then
  updated that row, and b8fb9c7 replaced the README's copies with a pointer to one self-checking step.
- Missed: that the restart claim contradicted the plugin loading reference (corrected in 23b2889), that the rule to
  raise `version` with every plugin change had no measurement of the version's effect behind it (introduced in
  e300953, dropped in 5511ee4), and that a README row cited that reference for a restart claim the page contradicts
  (ee0e1c7). The reviewers cannot open URLs (`execute_url` and `download_url` are denied), and the prompt asks about
  redundancy, drift and dead code, so they compare the repository with itself.
- Of 42 findings, 4 were wrong or irrelevant on checking: twice that `fetch-depth: 0` was left over in CI, although
  the same job's unit tests read `HEAD~1`, and twice that a script should pass `--base` to a version check whose
  condition that script had just met itself.

So on an instruction edit the reviews point to copies of a rule that disagree; whether a claim still holds against
its source stays with the calling session, as `editing-instructions` describes. One case in three is a small sample:
measure again before relying on it for another kind of instruction.
