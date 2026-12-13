# The fleet, as built on 2026-12-11 (tmux 3.8a, agy 1.5.28)

How `fleet.py` prepares, starts, guards and ends the Neon chats of a tgc run ([SKILL.md](../SKILL.md), steps 2
to 5), and why. Keep it in step with `fleet.py` and `verify.py`.

- **What a chat reads:** `prepare` renders each transcript into Markdown in the item folder: every record that says
  something, prefixed with `[L<n>]`, its line in the JSONL; user and assistant text, thinking, tool calls with a
  compact input, tool results; bookkeeping records (request shapes, cost, modes) left out; a block over 2,400
  characters keeps its start and end with `[N chars cut, full text at JSONL line n]`, and the prompt has the chat
  read that line in windows of 40,000 characters (`sed -n '<n>p' <file> | cut -c 1-40000`): in the 40 newest
  transcripts of 2026-12-13, 235 lines ran over 46,080 characters, the longest to 1.95 million, more than a
  command's output shows; each subagent transcript as its own file with its own line numbers; a pointer to
  `tool-results/`. An 18.7 MB transcript became 1.3 MB in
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
  by one line, so `peek` reads some history too. Running `start` again restarts such a chat when it left no
  `work/report.md`, on `restart.md`: its prompt with a note after the first paragraph that it is a restart and
  which files its `work/` folder holds, so it goes on from the last line its `notes.md` names instead of reading
  from line 1 again.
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
