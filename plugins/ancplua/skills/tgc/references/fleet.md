# The fleet

How `fleet.py` prepares, starts, guards and ends the Neon chats of a tgc run ([SKILL.md](../SKILL.md), steps 2
to 5), and why. Keep it in step with `fleet.py` and `verify.py`.

- **What a chat reads:** `prepare` renders each transcript into Markdown in the item folder: every record that says
  something, prefixed with `[L<n>]`, its line in the JSONL; user and assistant text, thinking, tool calls with a
  compact input, tool results; bookkeeping records (request shapes, cost, modes) left out; a block over 2,400
  characters keeps its start and end with `[N chars cut, full text at JSONL line n]`, and the prompt has the chat
  read that line in windows of 40,000 characters (`sed -n '<n>p' <file> | cut -c 1-40000`): in the 40 newest
  transcripts of 2026-12-13, 235 lines ran over 46,080 characters, the longest to 1.95 million, more than a
  command's output shows; each subagent transcript as its own file with its own line numbers; a pointer to
  `tool-results/`. An 18.7 MB transcript became 1.3 MB in 12,710 lines (2026-12-11). The rendering copies whatever
  the transcript holds, secrets included, and goes to the Trash with the run folder at `finish`.
- **What a chat looks for:** scripts, measurements, decisions, open bugs and rule friction, as `PROMPT` in
  `fleet.py` describes them. Keep its rejection rules when you shorten it: a candidate goes only because it is
  kept, false, decided or gone, and low worth is marked, not dropped. The README of ANcpLua/claude-skills
  (Measuring whether a skill helps) shows what each rule brought. Rule friction joined on 2026-12-14: with it the
  chats found 10 of 10 known frictions in a held-out set of three transcripts
  (`evals/tgc/held-out-friction.json` there, Claude standing in for Neon, 2 runs each), without it 3 of 10.
- **Reports are files:** the whole report stays in `work/report.md` and the mail is a short notice, because full
  reports ran 13 to 28 KB on 2026-12-11 and agent-mail's `LIMIT` is 16,000 bytes.
- **tmux, not terminal windows:** `capture-pane` lets the orchestrating session read every chat's screen; Ghostty's
  and Terminal's AppleScript can open windows and type, not read. The fleet has its own tmux server (`-L tgc`,
  no config file), so Alexander's tmux and any `~/.tmux.conf` stay out. To watch:
  `tmux -L tgc attach -t RUN`, then Ctrl-b w lists the chats. Server, windows, environment and stop are
  `tmux_core.py`, the module crew's workers run on, kept as a copy in this folder since 2026-12-15 (the
  repository's `docs/specs/crew.md`, One tmux core). A new server starts with a window `tgc-start` that runs
  `true` and goes once the first chat's window exists: on macOS a tmux server keeps the command line of the client
  that started it, and before, that was the first chat's.
- **Each window runs** `agy --dangerously-skip-permissions --model gemini-4-neon --effort xhigh -i "<prompt>"`, from
  `zsh -c`, which enters the chat's folder with `cd --` (tmux expands `#` in `new-window -c`). With
  `-i` the prompt is turn 1, which fires agy's session hook so the chat registers in agent-mail and its idle waiter
  can wake it for mail later (measured agy 1.5.28, 2026-12-11: a chat started without a turn registered nothing).
  Verify registration with `agent-mail list` or `python3 -B fleet.py peek RUN --brief`.
- **Environment:** the window starts with `env -i` and takes only the core's allowlist from the caller (`HOME USER
  LOGNAME SHELL LANG PATH TMPDIR`), `TERM` from tmux and its own mark `TGC_CHAT=<run>/<name>/<token>`; zsh reads
  `~/.zshenv` again. So the caller's `CLAUDE*` and `ANTIGRAVITY*` variables (the calling chat's messaging socket and
  identity), the Gemini, Google and Anthropic API keys and a crew worker's `CREW_WORKER` stay out, and agy stays on
  the sign-in. `env -i` also keeps out what a tmux server started earlier holds from its own start. Until
  2026-12-15 the window dropped a list of names instead, which let `CREW_WORKER` through when a crew worker ran
  tgc. `tmux` itself runs with the allowlist, so a server the fleet starts holds no identity or mark for later
  sessions. `verify.py` plants all of these and checks that none arrives.
- **Trust question:** `prepare` picks each chat's starting folder by exact match against `trustedWorkspaces` in
  `~/.gemini/antigravity-cli/settings.json` (climbing to the nearest trusted parent, else `$HOME`) and prints
  `starts in <workspace>` for every chat. After `start`, run `python3 -B fleet.py peek RUN --brief` (or
  `peek RUN NAME`) to verify no window sits at `"Do you trust the contents of this project?"`. Measured
  (agy 1.5.28, 2026-12-11): `--dangerously-skip-permissions` did not skip that prompt outside `trustedWorkspaces`,
  and agy compared paths exactly (a lowercase `.../riderprojects/vitals` entry left an eval chat at the prompt).
- **A chat that exits** keeps its window (`remain-on-exit`, set in the same tmux call as the window by
  `open_window` of `tmux_core.py`; measured
  tmux 3.8a, 2026-12-11: set by a second call, a chat that exits at once takes the window and its session with it).
  tmux's exit notice scrolls the screen by one line, so `peek` reads some history too. Running `start` again restarts
  such a chat when it left no `work/report.md`, on `restart.md`: its prompt with a note after the first paragraph that
  it is a restart and which files its `work/` folder holds, so it goes on from the last line its `notes.md` names
  instead of reading from line 1 again.
- **Shared checkouts:** `start` runs `git fetch` once in every checkout under `~/RiderProjects`, and the prompt tells
  the chats not to fetch: three chats fetching in one checkout collide on its lock files. Heavy steps in the chats go
  through `heavy <command>`, whose first slot is `~/.local/state/heavy-build.lock`.
- **Trust boundary and `finish` cleanup:** the chats run with bypass permissions on untrusted transcript text and can
  write anywhere in `HOME`. So `trash` rebuilds every path from the session id instead of reading paths from
  `meta.json`, a window gets no `TMUX` (through which one chat could type into another), and `finish` deletes only agy
  conversations in `conversation_summaries.db` (preview and `conversations_fts`) whose first user message opens with
  the exact marker `tgc run RUN, chat NAME: `, then moves any leftover `brain/<id>` folder to the Trash and prints
  `<N> agy conversations deleted` — check that count against the run's chats (or `agy conversations list`). Measured
  (agy 1.5.28, 2026-12-11): preview alone missed 4 of 9 chats that showed their title instead, the full-text index
  ignored case and read `_` as `-`, and `agy conversations clean` left `brain/<id>` behind. A review on 2026-12-11
  showed in a temporary home that a tampered `meta.json` sent any folder to the Trash; `verify.py` now plants such a
  file, a dirty tmux server and look-alike conversations.
- **What a chat leaves running:** `finish` ends each window at once (no interrupt, as `kill-session` did before
  2026-12-15), gives its processes 3 s, then ends every process that carries the chat's mark, also one in a session
  of its own such as a waiter or a server the chat started; shared servers and daemons (the Roslyn compiler server,
  MSBuild nodes, gpg-agent and the rest of `SHARED` in `tmux_core.py`) stay. The token comes from `prepare`, in
  `meta.json`. When a process stays, `finish` names it, exits 1 and keeps the agy conversations and the run folder;
  `finish` again takes up what is left once it can end it. A tmux server a chat started keeps the chat's other marked
  processes in doubt (it hands the mark to whatever it runs, crew's rule in `tmux_core.py`), so that server is ended
  first. The socket follows `TMUX_TMPDIR` when the caller sets it, as `scripts/tgc_eval.py` does to keep an eval's
  fleet in its throwaway root. Then it removes the socket file a server with no session left leaves behind
  (tmux 3.8a). `verify.py` has the fake agy leave such a process and checks that `finish` ends it.
- **Without Neon**, when `agy usage` shows an empty quota and the transcripts can't wait: after `prepare` run
  `git fetch` in the checkouts, which `start` does otherwise. Then start one fresh Claude agent per `prompt.md` with the
  Agent tool, of a type without Edit and Write. Tell it to follow the prompt, but to skip `agent-mail`, the notes and all
  files, and to answer with the whole report in the prompt's format. Save its answer as `NAME/work/report.md`, where
  `reports` looks, and run the examples there yourself. The rest goes on as with a fleet, `finish` included; there are no
  chats to tell or to end.
- **Size and usage:** one chat per transcript. Before `start`, check `agy usage` (`start` prints it as
  `Gemini left: ...` before opening windows) and `tmux ls` on both the default and the `tgc` socket
  (`tmux -L tgc ls`): run one fleet at a time, and send fewer transcripts when the five-hour limit is low. Measured
  (agy 1.5.28, 2026-12-11): 9 chats at xhigh reported after 11 to 25 minutes (longest on an 11 MB transcript with
  subagents) without touching the five-hour limit; later that day 23 chats at xhigh at once (16 of an eval, 7 fixing
  findings) took it from 40 % to 0 % in 13 minutes, and every chat stalled until the reset an hour later.
