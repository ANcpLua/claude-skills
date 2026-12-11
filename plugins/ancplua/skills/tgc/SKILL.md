---
name: tgc
description: Use when Alexander types /tgc, asks an agent about memory (what Claude or the agents keep between sessions, old session transcripts, cleanupPeriodDays), or wants caches, build output or old Claude Code transcripts on the Mac checked or cleared - words like tgc, tmux garbage collect, clear caches, Cache leeren, aufräumen, cleanup, disk full, Speicher voll, bin obj, memory, Gedächtnis, alte Sessions, transcripts. Inventories caches and old transcripts, starts one Gemini 4 Neon chat (agy, xhigh, bypass permissions) per old transcript in a tmux session to mine it for what is still worth keeping, judges and forwards the findings, and deletes transcripts only on Alexander's word. Mac only (tmux, agy on Alexander's Google sign-in). For bin/obj alone use clean-build-artifacts; for a Neon review of commits use competitive-review; for two sessions checking one result use pair-sessions.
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

Alexander wants every list before anything is deleted, and transcripts go only on their word ("löschen"). Caches
that an owner's command refills may be cleared once the inventory was shown.

1. **Inventory, read-only.** `python3 -B fleet.py caches`, the `clean-build-artifacts` helper's `plan` for each
   checkout under `~/RiderProjects`, and `python3 -B fleet.py transcripts --days 15 --keep nami --keep vitals ...`
   (a `--keep` text matches the project folder or the session's working folder). Show Alexander the transcripts
   grouped by project with their size; they pick which go to the fleet.
2. **Start the fleet before anything else long**: the chats take the longest, and everything below runs while they
   work. `python3 -B fleet.py prepare RUN --report-to @ADDRESS --session ID ...` writes one prompt per transcript
   into `~/.local/state/tgc/RUN/NAME/`, then `python3 -B fleet.py start RUN` opens one tmux window per prompt.
   `@ADDRESS` is the agent-mail address the session-start hook gave you; each chat's report comes back to it.
3. **Clear the caches** while the chats run (below), then the build output with the `clean-build-artifacts` helper.
4. **Judge each report as it arrives**; don't wait for all. A report's first line is `tgc NAME: N findings` or
   `tgc NAME: nothing found`. Run its example again in its `work/` folder and check its claim of what exists today
   against the repository. Forward to Alexander only findings that survive, each with its example; don't answer
   the chats. `python3 -B fleet.py peek RUN --brief` shows one line per chat; open a whole screen with
   `peek RUN NAME` only when a report is overdue or a chat asked for help.
5. **On Alexander's word**: "löschen" for a transcript is `fleet.py trash RUN NAME ... --yes` (without names, all of
   the run). It takes the session's `file-history` (the `/rewind` backups) and `session-env` folders along. A finding they call useful gets built in its owner once all reports are in; the chat that found it has
   the context, so a reply to its report is its work order. Then `fleet.py finish RUN --yes` ends the chats, deletes
   their agy conversations so `/resume` in agy lists Alexander's own again, and moves the run folder to the Trash.
   It finds the conversations by the line every prompt opens with, `tgc run RUN, chat NAME:`, in agy's full-text
   index; the preview alone missed 4 of 9 that showed their title instead (agy 1.5.28).

## Caches, as measured on 2026-12-11

- `fleet.py caches` names each cache with its owner's command: `bun pm cache rm`, `uv cache prune`,
  `pip3 cache purge`, `brew cleanup`, `mise cache prune`. A cache whose tool is no longer installed (npm, pnpm, Yarn
  that day) goes to `~/.Trash`. Leave caches whose owner you can't find, `~/Downloads`, `~/Desktop`, Claude.app's
  `vm_bundles` (12 GB, Cowork's VM) and the Chrome profile.
- Clearing NuGet's 14 GB means a long restore for every repository; do it when asked or when a restore is broken.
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
  chat in the transcript's folder or its nearest trusted parent, compared case-insensitively.
- **A chat that exits** keeps its window (`remain-on-exit`, set in the same tmux call as the window; set by a second
  call, a chat that exits at once takes the window and its session with it). tmux's exit notice scrolls the screen
  by one line, so `peek` reads some history too.
- **Shared checkouts:** `start` runs `git fetch` once in every checkout under `~/RiderProjects`, and the prompt tells
  the chats not to fetch: three chats fetching in one checkout collide on its lock files. Heavy steps in the chats go
  through `~/.local/state/heavy-build.lock`.
- **Size:** one chat per transcript. Nine at once ran on 2026-12-11. Plan the fleet by the transcripts, not by
  quota: Neon's allowance on the sign-in did not bind that day. `start` prints what `agy usage` reports.
