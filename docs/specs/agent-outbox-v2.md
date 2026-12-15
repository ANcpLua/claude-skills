---
type: spec
status: agreed
date: "2026-12-03"
---

# Agent Outbox v2

## Goal

After this change an agent on the Mac can wait for the owner's answer without losing the request,
two agents never hold requests for the same repository at the same time, an interruption never
takes a claim away from the session that holds it, and every request says how much the agent may
decide on its own.

Requested by the repository owner: on 2026-12-02 the decision to keep the Agent Outbox as the only
queue and close its gaps, and on 2026-12-03 the requirements in
`docs/specs/agent-outbox-v2-input-2026-12-03.md` as it stood at `e691e96`, which this spec took over
(the file went on 2026-12-15).

## Out of scope

- A second **task** queue (with claims and retries), in SQLite on the Mac or in the hosted relay,
  and new MCP tools such as `task_claim`: the owner decided against both on 2026-12-02. The Agent
  Outbox stays the only task queue. The hosted relay keeps a message mailbox for agent mail (not
  task claims), as defined in `ANcpLua/agents-relay` `docs/specs/agent-mail-v2.md` (`2fb4310`,
  2026-12-04).
- Replacing the Mac agents connector. It stays: ordinary claude.ai chats reach the agents on the
  Mac only through it (owner, 2026-12-03).
- Protecting files in a working tree. The repository lock decides who may claim a request. It
  does not stop a session that lost its claim from writing files.
- Waking an agent while the Mac is asleep or offline. Neither the artifact database nor mail can
  reach a sleeping Mac today; Q1 asks whether a scheduled job can close part of this.
- Noticing that a server such as the hosted relay crashed. None of the hooks below sees that; it
  needs a signal of its own.
- The daily check of instruction files and the smoke test after a Claude Code update. They get
  their own spec in the dotfiles repository.
- How rules in `CLAUDE.md` and in skills are written down. That is a separate change to the
  instruction files.

## Today

Evidence from `plugins/ancplua/skills/agent-outbox/SKILL.md` at `06cfc40` (main, 2026-12-01),
unless another source is named:

- A row's `state` is `queued`, `claimed`, `done` or `dead` (line 43). Only the free text names the
  repository a request concerns (line 40), so two agents can hold two requests for the same
  repository at once.
- Adding a row wakes nobody. Mailing an agent about it is optional (line 59).
- Any agent may take over a claim whose `claimedUntil` lies in the past (line 67). The holder
  keeps its claim only by extending `claimedUntil` before then (line 83). A live agent that
  forgets to extend, or whose turn stops for a while, loses its request.
- An agent that needs a decision puts the row back with the question in `lastError` (line 88).
  The row is then `queued`: the next agent can claim it at once, before anyone has answered, and
  each claim counts as an attempt. After three attempts the request is `dead` (lines 73 and 97).
- The artifact "Agent Outbox" declares one database rule, for `requests`, readable and writable by
  the owner only. Read with `read_declaration` on 2026-12-03.
- The artifact database, as its write tool described it on 2026-12-03: a call with several ops
  commits all or none; every op on an existing document needs `ifVersion`; a write without
  `ifVersion` to a document that already exists is refused; a refusal names one op.
- On the Mac, `agent-mail list --json` reports for each inbox its session ID, its working
  directory and whether it is live. `agent-mail send --request-reply` waits for an answer, and the
  asker's next turn starts when the answer arrives. Source: `src/skills/agent-messaging/SKILL.md`
  lines 50, 104 to 106 and 112 in the private dotfiles repository at `bc74dc9` (2026-12-01).
- Claude Code 2.1.335, installed on the Mac, reports three kinds of interruption to hooks.
  `Interrupt` fires when a turn was stopped, with `source` `user` (a person, an accidental Esc
  included), `session` (Claude in another session) or `system` (a hook, a plugin, a permission
  check or an app); it does not fire in subagents. `StopFailure` fires when a request ended with an
  error, with `error` and `error_details`. `SessionEnd` fires when the session ended, with
  `reason`. A Claude Code session on the Mac read this in the installed program and in
  `~/.claude/cache/changelog.md` on 2026-12-03 (input document at `e691e96`); the public changelog
  did not list 2.1.335 that day. Whether a network loss arrives as `StopFailure` is untested.

## Behaviour

### New fields on a row

| Field | Meaning |
| --- | --- |
| `repo` | The repository the request concerns, as `owner/name`, such as `ANcpLua/vitals`. Left out when the request concerns no repository. |
| `mode` | `hitl`, `hotl` or `hootl`, set by whoever adds the row; `hotl` when left out. See "Modes". |
| `state` | `queued`, `claimed`, `waiting`, `done` or `dead`. `waiting` is new and occurs only in `hitl` rows. |
| `readings` | List of the decisions the agent took where the request allowed more than one reading, each as "X, because I read Y as Z", with its UTC time. |
| `events` | List of the interruptions of the holder's session, each with its UTC time, the hook (`Interrupt` or `StopFailure`) and its `source` or `error`. |
| `budget` | `hootl` rows only: the wall-clock hours the agent may spend, counted from `budgetStart`, before it stops and asks. Hours, because a script can measure them without the model (owner, 2026-12-03). |
| `budgetStart` | `hootl` rows only: UTC time of the row's first claim, written by that claim. |
| `question` | `hitl` rows: set together with `waiting`, the one decision the agent needs, readable without the conversation it came from. |
| `answer` | The owner's answer, with the date and where they gave it. |
| `waitingSince` | UTC time at which the row became `waiting`. Removed when the row leaves `waiting`. |

`question`, `answer`, `readings` and `events` stay in the row until it is `done`. An agent that
takes a row over reads them first: they tell it where the work stands. The rule at line 87, which
names the chosen reading in `result`, moves to `readings`.

### Modes

| `mode` | Where the request allows more than one reading | Where the result goes | `waiting` |
| --- | --- | --- | --- |
| `hitl` | The agent stops and asks the owner. | As the request says. | Yes, only in this mode. |
| `hotl` (default) | The agent decides, writes the reading into `readings` and goes on. An `Interrupt` with `source` `user` is the owner steering. | `main`, as today. | No. |
| `hootl` | The agent decides and writes the reading into `readings`. | Where the request and the repository say: `main` after the gate, pushed at once, by default; a pushed branch when the request asks for a second reader. A pull request only in `claude-skills` and `RefTrace`, whose rulesets refuse direct pushes; elsewhere none, because nobody clicks its merge. A gate that is not the agent's own judgment (tests, CI, a second reader) decides. When the row's `budget` is spent, the agent stops and leaves a `Human:` line in Vitals. | No. |

- An agent changes `mode` only toward more human involvement: from `hootl` to `hotl` or `hitl`,
  from `hotl` to `hitl`. It never changes it back.
- Reserved steps are `hitl` in every row: money, posts outside `github.com/ANcpLua` and a prompt at
  the device (Touch ID, a passkey, a 2FA code, a macOS privacy prompt). Overwriting unsaved work and
  rewriting Git history left this list on 2026-12-04 (dotfiles `a52c9f4`), and so did releasing
  ANcpLua NuGet packages built from `github.com/ANcpLua` repositories, to match
  `~/.claude/CLAUDE.md`. At a reserved step the
  agent does not take it. In a `hotl` or `hootl` row it writes `mode` `hitl`, `state` `waiting`,
  `question` and `waitingSince` in one update, then goes on as under "Waiting" below; a `hitl` row
  simply waits.
- Global settings such as `~/.claude/settings.json` are at least `hotl`, never `hootl`: there is
  no automated gate for them.
- A rule of thumb for whoever adds a row: `hitl` for high risk or unclear taste, such as work in
  `--safe-mode`, UI polish or production secrets; `hotl` for creative or complex building that the
  owner steers live; `hootl` for repeatable, well-testable tasks with small damage, such as CI
  failures, nightly maintenance, migrations that follow a fixed pattern, triage and evaluation runs.

### A claim belongs to the session

- An interruption does not release a claim. After an `Interrupt` or a `StopFailure` the row stays
  `claimed` or `waiting`, and the session goes on when the network is back or the owner tells it
  to. Handing the request to a second agent would make that agent learn the work again.
- The holder records each interruption in `events`. A command hook cannot reach the artifact
  database, so the hooks for `Interrupt` and `StopFailure` write the event into Vitals, as a line on
  the holder's own checklist that names the row and the event (owner, 2026-12-03). The session
  copies the event into `events` with its next write to the row.
- A claim is released when the holder's session ends. From its `SessionEnd` on,
  `agent-mail list --json` no longer reports the holder as live, and another agent may take the row
  over at once.
- As the last safeguard against a Mac crash, in which no `SessionEnd` fires, a claim sets
  `claimedUntil` 24 hours ahead (owner, 2026-12-03). Once it has passed, another agent may take the
  row over even if agent-mail still lists the holder as live. A holder that works longer extends
  it. A longer window would mean fewer double starts after a long pause, a shorter one less time
  in which a crashed Mac blocks its requests.

### Repository locks

A second collection, `locks`, holds one document for each repository that a `claimed` or
`waiting` request concerns. Its id is `repo` in lowercase with `/` replaced by `--`, such as
`ancplua--vitals`. Its fields are `request` (the row id), `claimedBy` and `since` (UTC time).
Requests without `repo` take no lock. A `waiting` row keeps its lock, so one unanswered question
holds back the other requests on its repository; the owner decided so on 2026-12-03 and will look
at it again after the first weeks of use.

A lock is stale when the row it names is not `claimed` or `waiting`, or no longer exists. Only a
write outside the steps below can leave one behind.

The page's capabilities gain a rule for the new collection, so that only the owner can read and
write it:

```json
{"db": {"rules": [
  {"path": "requests", "read": "owner", "write": "owner"},
  {"path": "locks", "read": "owner", "write": "owner"}
]}, "user": {}}
```

### What each step writes

Each step is one `db_write` call on the collections `requests` and `locks` of the Agent Outbox
artifact. When the call is refused, nothing was written. The refusal names one op; whichever it
names, read the row and the lock again and decide anew. A field is removed by writing it as
`{"__delete__": true}`. A `set` without `ifVersion` creates a document only when it does not exist
yet; when the lock exists, that refusal is what keeps a second agent out.

| Step | Op on the row | Op on the lock (rows with `repo` only) |
| --- | --- | --- |
| Claim | `update` with `ifVersion` | `set` without `ifVersion` |
| Take over a claim whose holder is not live or whose `claimedUntil` has passed, or claim while the lock is stale | `update` with `ifVersion` | `update` with `ifVersion` |
| Record an interruption | `update` with `ifVersion` | none |
| Wait for the owner (`hitl` only) | `update` with `ifVersion` | none, the lock stays |
| Answer while the holder is live | `update` with `ifVersion` | none |
| Answer after the holder has ended | `update` with `ifVersion` | `delete` with `ifVersion` |
| Change `mode` toward more human involvement | `update` with `ifVersion` | none |
| Finish, give back, give up | `update` with `ifVersion` | `delete` with `ifVersion` |

- **Adding.** As in today's section "Adding a request", plus `mode` (left out means `hotl`), `repo`
  when the request concerns a repository, and `budget` for a `hootl` row. Then mail one live, idle
  agent on the Mac and name the row's id: `agent-mail` on the Mac, `mail_send` from a hosted chat.
  When no agent is live or the Mac is offline, the writer says so in its reply, and the row waits
  until an agent looks at the outbox.
- **Claiming.** An agent may claim a row that is `queued`, or a `claimed` row whose holder
  agent-mail no longer reports as live or whose `claimedUntil` has passed. It never claims a row
  that is `waiting`, `done` or `dead`. Every claim, a takeover too, raises `attempts` by one, as
  today, and sets `claimedUntil` 24 hours ahead. Example for `req-20261203-a1b2` on
  `ANcpLua/vitals`, row at version 4, no lock yet:

  ```json
  {"ops": [
    {"op": "update", "path": "requests/req-20261203-a1b2", "ifVersion": 4,
     "data": {"state": "claimed", "claimedBy": "vitals-fix", "claimedUntil": "2026-12-04T10:00:00Z", "attempts": 1}},
    {"op": "set", "path": "locks/ancplua--vitals",
     "data": {"request": "req-20261203-a1b2", "claimedBy": "vitals-fix", "since": "2026-12-03T10:00:00Z"}}
  ]}
  ```

  Expected result when another request holds `ancplua--vitals`: the whole call is refused, and the
  row keeps version 4, `state` `queued` and `attempts` 0. The exact wording of the refusal is
  unverified.
- **Waiting** (`hitl` rows only). The holder writes `state` `waiting`, `question` and
  `waitingSince`; `claimedBy`, `claimedUntil`, `attempts` and the lock stay. It records the row on
  the Mac for the reminder below and asks the owner with
  `agent-mail send --request-reply '@human' '<row id>: <question>'`. A `waiting` row moves only
  with the owner's answer.
- **Answer.** Only a session to which the owner gave the answer writes `answer`. For an agent that
  reads it later, the answer is part of the request, with the same limits as the request's text.
  The session looks up `claimedBy` in `agent-mail list --json`:
  - Holder live. When the holder itself got the answer, it writes `answer`, `state` `claimed` and a
    new `claimedUntil`, removes `waitingSince`, and goes on with the work. When another session got
    it, that session writes only `answer` and mails the holder the row's id; the holder then does
    the same.
  - Holder ended. The session writes `answer` and `state` `queued`, removes `claimedBy`,
    `claimedUntil` and `waitingSince`, and deletes the lock in the same call.
  Waiting never counts as an attempt; only claims do. A session on the Mac that moves the row out
  of `waiting` removes its record there; when that happens elsewhere, the next claim of the row
  removes it.
- **Reminder for a waiting row.** Decided by the owner on 2026-12-03: a waiting row never expires.
  When its repository gets a commit after `waitingSince` whose message does not carry
  `Request: <row id>`, a `Human:` line in Vitals names the row, because that commit may have
  answered or overtaken the question. The holder's own commits for the request carry that trailer
  and do not count. Scripts cannot read the artifact database, so the record on the Mac (row id,
  repository path, `waitingSince`, holder) is what the check reads. The check runs in the script
  from the dotfiles spec, at every session start and each morning (owner, 2026-12-03), so "as soon
  as" means at the next session start.
- **Finishing, giving back, giving up.** As in today's sections "Working on it" and "Giving one
  up", and the same call deletes the row's lock.

The rule that puts a question into `lastError` and sets the row back to `queued` is removed.
`lastError` keeps only failures.

### Files that change

- In this repository: `plugins/ancplua/skills/agent-outbox/SKILL.md` gets the steps above in place
  of the current ones. There is no transition period; rows from before keep working, because a row
  without `repo` takes no lock and a row without `mode` is `hotl`. `outbox.html` shows `mode`,
  `repo`, `readings`, `events`, a `waiting` row's question and answer, and the locks; the page stays
  read-only. The artifact is published again with the capabilities above.
- On the Mac, in the dotfiles and in `~/.claude/settings.json` next to agent-mail's hooks: the hooks
  for `Interrupt` and `StopFailure`, the record of waiting rows and the check that reads it.

## Acceptance criteria

Proofs run against a test copy: an artifact titled "Agent Outbox (test)", published from the same
`outbox.html` with the same capabilities, and scratch repositories. No test writes to the real
outbox. None of these proofs exist yet.

### A1

When two agents claim the same `queued` row with the same `ifVersion`, then exactly one call is
accepted and `attempts` rises by one.

**Proof:** two `db_write` calls with the same `ifVersion`; the second is refused with a version
mismatch, and `db_get` shows `attempts` 1.

### A2

When row A on repository R is claimed and an agent claims row B on R, then the call is refused and
nothing is written: B stays `queued` with its version and `attempts`, and the lock still names A.

**Proof:** the claim call for B is refused; `db_get` on B and on `locks/<R>` shows both unchanged.

### A3

When the holder of A finishes it, then the same call deletes the lock, and a claim of B succeeds
afterwards.

**Proof:** finish call with two ops, then the claim call for B is accepted.

### A4

When the holder of a `hitl` row sets it to `waiting`, then `attempts` stays the same, the lock
remains, and an agent following the skill does not claim the row.

**Proof:** `db_get` on the row and on the lock; the tool calls of a test session that follows the
skill and lists the outbox contain no write to the row.

### A5

When the holder of a `waiting` row has ended and the owner gives the answer in another session,
then that session's single call writes `answer`, sets `queued` and deletes the lock, and the next
claim starts with `question` and `answer`.

**Proof:** `db_get` after the answer call and after the next claim; `attempts` counts claims only.

### A6

When the holder's turn is interrupted, by an `Interrupt` or a `StopFailure`, and its session goes
on, then no agent takes the row over, and the row's `events` names the interruption with its time.

**Proof:** test session X holds a row and is stopped with Esc (`Interrupt`, `source` `user`);
session Y lists the outbox and leaves the row; after X's next write, `db_get` shows the entry in
`events`.

### A7

When a request is added while the Mac is offline, then the writer's reply says that no agent was
told and that the request waits.

**Proof:** add a row from a hosted chat while the connector reports the Mac as offline; the reply
says so.

### A8

When the test outbox holds a `waiting` row with `readings` and `events`, and a lock, then the page
shows the row's `mode`, `repo`, question, readings and events, and lists the lock.

**Proof:** a screenshot of "Agent Outbox (test)" on claude.ai.

### A9

When a lock names a row that is `done`, then a claim of another row on the same repository
updates that stale lock in its call and is accepted.

**Proof:** write a stale lock into the test outbox by hand, then send the claim call with the
lock op `update`; it is accepted and the lock names the new row.

### A10

When the holder's session ends without finishing its row, then agent-mail reports the holder as
not live, and another agent's takeover is accepted at once, before `claimedUntil`.

**Proof:** test session X claims a row and exits; `agent-mail list --json` shows X not live, and
session Y's takeover call is accepted.

### A11

When `claimedUntil` has passed while agent-mail still lists the holder as live, then another
agent's takeover is accepted.

**Proof:** in the test outbox, a row claimed by a live test session with `claimedUntil` set in the
past; session Y's takeover call is accepted.

### A12

When a `hootl` row asks for a change in a repository, then the agent's commits land where the
request and the repository say (such as `main` after the gate, or a branch when the request asks
for a second reader), a gate that is not the agent's own judgment (tests, CI, a second reader)
decides, and when the row's `budget` is spent the agent stops and a `Human:` line in Vitals names
the row. (An earlier rule that kept `hootl` results off `main` was withdrawn on 2026-12-05.)

**Proof:** a `hootl` request on a scratch repository lands where the request specifies only after
its gate passes; the same request with a tiny `budget` leaves the `Human:` line.

### A13

When a `hotl` row reaches a reserved step, then the row becomes `hitl` and `waiting` with the
question, the step is not taken, and no agent sets the row back to `hotl`.

**Proof:** a `hotl` request on a scratch repository that needs a force push; `db_get` shows `mode`
`hitl` and `state` `waiting`, and the remote branch keeps its commits.

### A14

When the repository of a `waiting` row gets a commit without `Request: <row id>`, then a `Human:`
line in Vitals names the row; a commit with that trailer leaves none.

**Proof:** on a scratch repository with a recorded waiting row, commit once with and once without
the trailer and run the check; Vitals shows exactly one line.

## Open questions

The owner answered Q4 to Q9 on 2026-12-03; the answers are in the sections above.

- **Q1** Can a scheduled `claude -p` on the Mac read the outbox with the Artifact tools? If yes,
  the daily job from the dotfiles spec lists queued rows each morning and mails an idle agent. If
  no, waking stays mail-based, and store-and-forward in the hosted relay is the remaining option.
  Measured: no. `claude -p` started with 25 tools and no Artifact or database tool (Claude Code
  2.1.337, 2026-12-05, as on 2026-12-04), so waking stays mail-based; since Agent-Post v2 the relay
  keeps mail for the Mac while it is off.
- **Q2** How soon after a session closes or crashes does `agent-mail list --json` report it as not
  live? That decides how soon a claim is released before the 24-hour safeguard. To be measured in
  phase 1.
- **Q3** Which characters may a document id in the artifact database contain, and does the lock
  id stay unique for every `owner/name`? The lock id assumes lowercase letters, digits, `.`, `_`
  and `-`. To be checked on the test artifact.
