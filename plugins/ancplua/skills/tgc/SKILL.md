---
name: tgc
description: Use when Alexander types /tgc, asks an agent about memory or what it remembers of earlier chats (what Claude or the agents keep between sessions, old session transcripts, cleanupPeriodDays), or wants caches, build output or old Claude Code transcripts on the Mac checked, measured or cleared - words like tgc, tmux garbage collect, clear caches, Cache leeren, aufräumen, cleanup, disk full, Speicher voll, wie viel Platz, bin obj, memory, Gedächtnis, weißt du noch, do you remember, alte Sessions, transcripts. Inventories caches and old transcripts, starts one Gemini 4 Neon chat (agy, xhigh, bypass permissions) per old transcript in a tmux session to mine it for what is still worth keeping, judges and forwards the findings, and deletes transcripts only on Alexander's word. Mac only (tmux, agy on Alexander's Google sign-in). For bin/obj alone use clean-build-artifacts; for a Neon review of commits use competitive-review; for two sessions checking one result use pair-sessions.
---

# tgc: tmux garbage collect

`/tgc` clears what agents leave on the Mac and first rescues what old transcripts still hold. `/tgc 7` takes
transcripts untouched for 7 days instead of 15. `fleet.py` is in this skill's folder (the base directory Claude Code
names when the skill loads) and `verify.py` proves it in a throwaway home: run that after changing `fleet.py`.

## Memory

No agent here has memory: auto memory is off, and no session loads the transcripts in `~/.claude/projects`. Claude
Code deletes them after `cleanupPeriodDays` (default 30, `~/.claude/settings.json`). What should last goes into the
instruction or code that owns it; tgc is the step that does this for transcripts before they expire.

`cleanupPeriodDays` is one number for every project, so it cannot keep some projects longer. Lowering it also
deletes the old sessions of projects Alexander keeps: on 2026-12-11, 7 days with nami, vitals, dotfiles and RefTrace
kept would have taken 7 of their 33 sessions. Say that before changing it.

## The run

Judge an old transcript by the fleet, not by how the session ended. On 2026-12-11 the last messages of nine old
sessions all read "done, nothing open", and a summary built from title, first ask and last answer called them safe to
delete. Reading them whole, subagents and tool outputs included, the chats found 44 findings, among them four scripts
whose only copy was in a transcript, a mail-loss bug in agent-mail and a privacy gap in a public repository's capture
scrubber. A transcript that holds the only copy of something goes only after that copy is rebuilt.

Alexander wants every list before anything is deleted, and transcripts go only on their word ("löschen"). Caches
that an owner's command refills may be cleared once the inventory was shown.

1. **Inventory, read-only.** `python3 -B fleet.py caches`, the `clean-build-artifacts` helper's `plan` for each
   checkout under `~/RiderProjects`, and `python3 -B fleet.py transcripts --days 15`, with `--keep TEXT` only for
   projects Alexander names in this run (a `--keep` text matches the project folder or the session's working
   folder). On 2026-12-11 they kept nami, vitals, dotfiles and RefTrace; that was their word that day, not a
   default: an eval run the same day took it as one and left two old RefTrace sessions out of the list. Show
   Alexander the transcripts grouped by project with their size; they pick which go to the fleet.
2. **Start the fleet before anything else long**: the chats take the longest, and everything below runs while they
   work. `python3 -B fleet.py prepare RUN --report-to @ADDRESS --session ID ...` writes into
   `~/.local/state/tgc/RUN/NAME/` one prompt per transcript and a readable rendering of it (`transcript.md`, one
   file per subagent under `subagents/`), then `python3 -B fleet.py start RUN` opens one tmux window per prompt.
   Running `start` again restarts a chat that ended without a report and leaves the others alone. On 2026-12-11
   nine chats reported after 11 to 25 minutes, the longest on an 11 MB transcript with subagents.
   `@ADDRESS` is the agent-mail address the session-start hook gave you; each chat's report comes back to it.
3. **Clear the caches** while the chats run (below), then the build output with the `clean-build-artifacts` helper.
4. **Judge each report as it arrives**; don't wait for all. Each chat writes its whole report to
   `~/.local/state/tgc/RUN/NAME/work/report.md` and mails a short notice: `tgc NAME: N findings` (or `nothing found`), one
   line per finding and the file's path. `python3 -B fleet.py reports RUN` lists every report's `## Finding N:` lines
   and who is still out; `reports RUN NAME` prints one whole. On 2026-12-11 the reports came by mail and ran 13 to
   28 KB, against agent-mail's limit of 16,000 bytes (`LIMIT` in `mail.py`): the 28 KB one was refused and resent
   as a file, and each filled the orchestrating session's context through the mail hook. Check that each quote
   stands at its `[L<n>]` line of the JSONL, run a report's example again in its `work/` folder and check its claim
   of what exists today against the repository. Forward to Alexander only findings that survive, each with its
   example: a finding survives when it holds, whatever its worth, and one marked `Worth: low` goes forward marked,
   because Alexander decides what is worth keeping. Don't answer the chats. `python3 -B fleet.py peek RUN --brief` shows one line per chat; open a whole
   screen with `peek RUN NAME` only when a report is overdue or a chat asked for help.
5. **On Alexander's word**: "löschen" for a transcript is `fleet.py trash RUN NAME ... --yes` (without names, all of
   the run). It takes the session's `file-history` (the `/rewind` backups) and `session-env` folders along. A finding they call useful gets built in its owner once all reports are in, by Claude rather than by the
   chat that found it: one Claude Opus subagent per finding, briefed with the chat's `report.md` and its `work/`
   folder, which hold the evidence and the example. Effort medium for a small, confirmed change (a config line, docs,
   a skill text, a contained fix with its example); xhigh when the finding touches shared infrastructure such as
   agent-mail or the relay, transactions or concurrency, security or privacy, a package's public API or several
   repositories, or when the orchestrator could not confirm it. After an xhigh change an independent reviewer of
   another model reads the diff before it lands: on 2026-12-11 such a review found two real holes in a change that
   passed all its tests. The Neon chats only find; tell each one which of its findings goes ahead and that it can
   end. Then `fleet.py finish RUN --yes` ends the chats, deletes
   their agy conversations so `/resume` in agy lists Alexander's own again, and moves the run folder to the Trash.
   It finds the conversations by the line every prompt opens with, `tgc run RUN, chat NAME:`, in agy's full-text
   index; the preview alone missed 4 of 9 that showed their title instead (agy 1.5.28).

## Caches, as measured on 2026-12-11

- `fleet.py caches` names each cache with its owner's command: `bun pm cache rm`, `uv cache prune`,
  `pip3 cache purge`, `brew cleanup`, `mise cache clear` (`mise cache prune` removes only old entries and freed 0
  files in an eval run that day). A cache whose tool is no longer installed (npm, pnpm, Yarn
  that day) goes to `~/.Trash`. Leave caches whose owner you can't find, `~/Downloads`, `~/Desktop`, Claude.app's
  `vm_bundles` (12 GB, Cowork's VM) and the Chrome profile.
- Clear NuGet's 14 GB only when Alexander names NuGet or a restore is broken: refilling it means a long restore for
  every repository. "Leer die Caches" does not name it (Alexander, 2026-12-11).
- Rider's `caches`, `index` and `resharper-host` (1.5 GB) go only while Rider is closed (`pgrep -f
  Rider.app/Contents` prints nothing); keep `LocalHistory`. A Claude Code session started in Rider's terminal ends when
  Rider quits, so such a session can't close Rider for this.
- The `clean-build-artifacts` helper protects every configuration built in the last 24 hours. After a restart that
  opened the IDE, it found nothing to remove in 9 of 14 checkouts; keep its age, that output is fresh anyway.
- Measure free space with `diskutil info /`, line "Container Free Space", before and after. It read 31.2 GB while
  `diskutil apfs list` said 13.9 GB "Not Allocated". Logical sizes overstate the gain on APFS: clearing 5.2 GB of
  download caches freed 3.4 GB, because installed packages share blocks with their cache. `~/.Trash` frees nothing
  until it is emptied, which stays with Alexander.

## The fleet, as built on 2026-12-11 (tmux 3.8a, agy 1.5.28)

- **What a chat reads:** `prepare` renders each transcript into Markdown in the item folder: every record that says
  something, prefixed with `[L<n>]`, its line in the JSONL; user and assistant text, thinking, tool calls with a
  compact input, tool results; bookkeeping records (request shapes, cost, modes) left out; a block over 2,400
  characters keeps its start and end with `[N chars cut, full text at JSONL line n]`; each subagent transcript as
  its own file with its own line numbers; a pointer to `tool-results/`. An 18.7 MB transcript became 1.3 MB in
  12,710 lines. The rendering copies whatever the transcript holds, secrets included, and goes to the Trash with the
  run folder at `finish`.
- **What a chat looks for:** scripts and code the session built (where they live today, committed or lost),
  measurements (number, method, date, tool version), decisions (reason, who decided) and open bugs (unsolved at the
  end, or an announced follow-up never done). It reads the rendering whole, first to last line in sections, cites
  `[L<n>]` with a verbatim quote of at most 300 characters, gives each finding a practical example and today's state,
  and lists `## Checked and rejected` candidates, each only because an equal or better form is kept today (its
  path:line; other words count, a missing number, case or step doesn't), because it is false (the line or command
  that shows it), or because it was decided or is gone (the commit or line); low worth is marked, not dropped, and
  needs the same proof. In the blind judgement of round 3 (2026-12-11), 14 of the 16 holding findings only the
  skill-less arm had stood in the skill's own rejected lists, dropped as "already documented" or "transient detail".
  Round 4 kept them and led the skill-less arm 78 to 61 net, but 7 of its 94 findings didn't hold, 6 of them low
  worth: a recorded decision, a removed tool, a rule kept in other words. In a blind judgement of 2026-12-11
  over 8 old sessions, a fleet without the skill, briefed with such a rendering and these four kinds, found 53 net
  findings against the skill's 36 (34 against 14 that held and only one side had); the skill's chats were more
  precise (1 finding that didn't hold against 6), so the prompt keeps their example and check against today's state.
- **tmux, not terminal windows:** `capture-pane` lets the orchestrating session read every chat's screen; Ghostty's
  and Terminal's AppleScript can open windows and type, not read. The fleet has its own tmux server (`-L tgc`,
  no config file), so Alexander's tmux and any `~/.tmux.conf` stay out. To watch:
  `tmux -L tgc attach -t RUN`, then Ctrl-b w lists the chats.
- **Each window runs** `agy --dangerously-skip-permissions --model gemini-4-neon --effort xhigh -i "<prompt>"`. With
  `-i` the prompt is turn 1, which fires agy's session hook: the chat registers in agent-mail and its idle waiter can
  wake it for mail later. A chat started without a turn registers nothing.
- **Environment:** the window drops the caller's `CLAUDE*` and `ANTIGRAVITY*` variables, which carry the calling
  chat's messaging socket and identity, and the Gemini, Google and Anthropic API keys, so agy stays on the sign-in.
  It is stripped again inside the window because a tmux server started earlier keeps the environment it started
  with. `verify.py` plants all of these and checks that none arrives.
- **Trust question:** agy stops a new chat at "Do you trust the contents of this project?" in a folder outside
  `trustedWorkspaces` of `~/.gemini/antigravity-cli/settings.json`, bypass or not. `prepare` therefore starts each
  chat in the transcript's folder or its nearest trusted parent. agy compares the paths exactly, so does `prepare`:
  a lowercase `.../riderprojects/vitals` entry left an eval chat at the question on 2026-12-11.
- **A chat that exits** keeps its window (`remain-on-exit`, set in the same tmux call as the window; set by a second
  call, a chat that exits at once takes the window and its session with it). tmux's exit notice scrolls the screen
  by one line, so `peek` reads some history too.
- **Shared checkouts:** `start` runs `git fetch` once in every checkout under `~/RiderProjects`, and the prompt tells
  the chats not to fetch: three chats fetching in one checkout collide on its lock files. Heavy steps in the chats go
  through `heavy <command>`, whose first slot is `~/.local/state/heavy-build.lock`.
- **Trust boundary:** the chats run with bypass permissions on untrusted transcript text and can write anywhere in
  `HOME`. So `trash` rebuilds every path from the session id instead of reading paths from `meta.json`, `finish`
  deletes only agy conversations whose first message starts with the exact marker line (agy's full-text index
  ignores case and reads `_` as `-`), and a window gets no `TMUX`, through which one chat could type into another.
  A review on 2026-12-11 showed in a temporary home that a tampered `meta.json` sent any folder to the Trash;
  `verify.py` now plants such a file, a dirty tmux server and look-alike conversations.
- **Size:** one chat per transcript. Nine at once ran on 2026-12-11 without touching the five-hour Gemini limit.
  Later that day 23 chats at xhigh at once (16 of an eval, 7 fixing findings) took it from 40 % to 0 % in
  13 minutes, and every chat stalled until the reset an hour later. Before `start`, read `agy usage` (`start`
  prints it) and `tmux ls` on the default and the `tgc` socket: run one fleet at a time, and send fewer
  transcripts when the five-hour limit is low.
