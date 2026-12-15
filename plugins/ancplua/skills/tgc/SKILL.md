---
name: tgc
description: Use when Alexander types /tgc, asks an agent about memory or what it remembers of earlier chats (what Claude or the agents keep between sessions, old session transcripts, cleanupPeriodDays), or wants caches, build output or old Claude Code transcripts on the Mac checked, measured or cleared - words like tgc, tmux garbage collect, clear caches, Cache leeren, aufräumen, cleanup, disk full, Speicher voll, wie viel Platz, bin obj, memory, Gedächtnis, weißt du noch, do you remember, alte Sessions, transcripts. Inventories caches and old transcripts, has one Gemini 4 Neon chat per old transcript mine it for what is still worth keeping, and deletes transcripts only on Alexander's word. Mac only (tmux, agy). For bin/obj alone use clean-build-artifacts; for a Neon review of commits use competitive-review; for two sessions checking one result use pair-sessions.
---

# tgc: tmux garbage collect

`/tgc` clears what agents leave on the Mac and first rescues what old transcripts still hold. `/tgc 7` takes
transcripts untouched for 7 days instead of 15. `fleet.py` is in this skill's folder (the base directory Claude Code
names when the skill loads) and `verify.py` proves it in a throwaway home: run that after changing `fleet.py`, and
keep [references/fleet.md](references/fleet.md), how the fleet is built and why, in step with it. `tmux_core.py`
beside them, the chats' tmux server, windows, clean environment and stop, is a byte-identical copy of the crew
skill's `scripts/tmux_core.py`: change both together and run crew's tests too (`scripts/check_skills.py` of
ANcpLua/claude-skills fails when they differ).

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
   file per subagent under `subagents/`), and prints each chat's `starts in <workspace>` (exact match against
   `trustedWorkspaces`). Before `start`, check `tmux ls` and `tmux -L tgc ls` so only one fleet runs at a time, and
   check `agy usage` (`start` also prints `agy usage` before opening windows). Then `python3 -B fleet.py start RUN`
   opens one tmux window per prompt; running `start` again restarts a chat that ended without a report, told that it
   is a restart and what its `work/` folder holds, and leaves the others alone. After `start`, run
   `python3 -B fleet.py peek RUN --brief` to confirm no chat stopped at an agy trust prompt. `@ADDRESS` is the
   agent-mail address the session-start hook gave you; each chat's report comes back to it. Details, watch commands
   and dated fleet measurements live in [references/fleet.md](references/fleet.md).
3. **Clear the caches** while the chats run, by [references/caches.md](references/caches.md) (owner commands, what
   stays, NuGet only when named, Rider closed, free space before and after), then the build output with the
   `clean-build-artifacts` helper.
4. **Judge each report as it arrives**; don't wait for all. Each chat writes its whole report to
   `~/.local/state/tgc/RUN/NAME/work/report.md` and mails a short notice: `tgc NAME: N findings` (or `nothing found`), one
   line per finding and the file's path (keeping reports out of agent-mail's `LIMIT` in `mail.py` and the
   orchestrator's mail hook; what each chat looks for and the dated report-size measurement are in
   [references/fleet.md](references/fleet.md)). `python3 -B fleet.py reports RUN` lists every report's `## Finding N:` lines
   and who is still out; `reports RUN NAME` prints one whole. Check that each quote
   stands at its `[L<n>]` line of the JSONL, run a report's example again in its `work/` folder and check its claim
   of what exists today against the repository. Forward to Alexander only findings that survive, each with its
   example: a finding survives when it holds, whatever its worth, and one marked `Worth: low` goes forward marked,
   because Alexander decides what is worth keeping. A rule-friction finding (an agent worked around a rule, edited it
   back and forth, hit the same hook twice, asked the same question twice, or a rule fired where it was never needed)
   is checked the same way against the rule's owner file as it reads today; when several reports name friction with
   one rule, forward it once with the sessions and their counts. Don't answer the chats. `python3 -B fleet.py peek RUN --brief` shows one line per chat; open a whole
   screen with `peek RUN NAME` only when a report is overdue or a chat asked for help.
5. **On Alexander's word**: "löschen" for a transcript is `fleet.py trash RUN NAME ... --yes` (without names, all of
   the run). It takes the session's `file-history` (the `/rewind` backups) and `session-env` folders along. A finding they call useful gets built in its owner once all reports are in, by Claude rather than by the
   chat that found it: one Claude Opus subagent per finding, briefed with the chat's `report.md` and its `work/`
   folder, which hold the evidence and the example. Effort medium for a small, confirmed change (a config line, docs,
   a skill text, a contained fix with its example); xhigh when the finding touches shared infrastructure such as
   agent-mail or the relay, transactions or concurrency, security or privacy, a package's public API or several
   repositories, or when the orchestrator could not confirm it. A rule-friction finding is built in the rule's owner
   with the `editing-instructions` skill: the case the rule missed, an exception or the rule's removal, dated by the
   sessions that showed it. After an xhigh change an independent reviewer of
   another model reads the diff before it lands: on 2026-12-11 such a review found two real holes in a change that
   passed all its tests. The Neon chats only find; tell each one which of its findings goes ahead and that it can
   end. Then `fleet.py finish RUN --yes` ends the chats and what they left running in the background (every
   process of a chat carries its mark), deletes their agy conversations so `/resume` in agy lists Alexander's own
   again, and moves the run folder to the Trash. When a process stays, it names it, exits 1 and keeps the
   conversations and the run folder; end what it names (a tmux server a chat started leaves the chat's other
   processes in doubt), then run `finish` again.
   Check the `<N> agy conversations deleted` line it prints (or `agy conversations list`) to confirm none of the
   run's chats remain; how `finish` matches and cleans them is in [references/fleet.md](references/fleet.md).
