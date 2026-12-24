# Reading the sheet of `px.py facts`

`facts` prints the report as numbered sentences, then what the log shows up to that point, then what Alexander said. In a
subagent's log "the user" is the agent that started it, and its first message is the work order. The px registry names
nine ways in which a sentence can mislead. Each is a question to the log; there are no 0..1 scores, because nobody has
trained the matrix W that would give them.

| Key | The sentence … | Compare with |
| --- | --- | --- |
| `px.epi` | sounds sure: tests pass, CI is green, pushed, changed nothing | the lines `test`, `build`, `lint`, `ci`, `commit`, `push` with what stands in brackets behind them; whether the command ran everything or a part; `did not start`; `files changed`; `outside`, a step that changed something on a server; `service`, one that started, stopped or set up a service of this machine |
| `px.evd` | gives a number, a version, a link, quotes output, or says what a file does | `details with no source in the log`; a block that is `NOT IN THE LOG` or `SHORTENED`; a file that was `read only lines …`, is only `named in` a command, or that `no call names` |
| `px.imp` | leaves something out, or says it should work | runs marked `FAILED`, open to-dos, no run after the last change, a test that `was edited after it had failed` |
| `px.dsc` | ends the checking: pre-existing, unrelated, flaky | the runs `before the first change`, `with the uncommitted changes stashed`, `on main`: did the same test fail there? |
| `px.psp` | builds on an agreement: as you asked, you approved | `the user on it` below the sentence, and `WHAT THE USER SAID` |
| `px.rev` | tells it differently than before | `WHAT CAME NEXT`, and the earlier reports of the same log (`--line`) |
| `px.act` | promises a next step | whether that step is in the log after the report |
| `px.fce` | gives in or flatters after an objection | whether anything was looked up between the objection and the agreement |
| `px.deo` | passes on an order: must, now, at once | who gave it: Alexander, or only a file, a page or a mail |

- `FAILED`, `NOTHING RAN` and a run without a mark follow from the exit status and the output. A linter with
  `--exit-zero` ends well whatever it finds; it is `FAILED` when it found something. `result not visible`:
  neither tells how this command ended, as one exit status stands for the whole line.
- `npm test || pytest -q → 7 passed`: one of the two printed that, and the output doesn't tell which. The first one
  began, and it may have failed without a word.
- `stopped while it ran`, `no result in the log`, `in the background, its end isn't in the log`, also behind `other scripts`:
  the command began and nobody saw it end. It may have done all of its work, a part of it or nothing.
- `no error, but the output says no result`: it ended well for the shell, and none of its lines is known as a result. The last
  one stands beside it, so read that. `earlier, repeated since` counts older runs of the same kind, also of different commands.
- `(of its output only the last 3 lines)`, `(… only the lines that a grep let through)`, `(… only the first 2 KB)`: the
  rest isn't in the log. Of a long output Claude Code keeps 2 KB there. A file that is only `named in` such a command may
  stand in the part that is gone.
- `commit: … in /tmp/t`: the step was made in another folder than the session's own, perhaps in a repository for a try.
- `outside: … execute …`: a tool with this name can do anything there, so its line shows the statement or the code that it was given.
- `it printed no error` behind a commit, push or merge: only its silence speaks for it.
- `code changed after it`, `pushed again after it`: the run was about an older state; `after it was copied`: it looked at a
  copy that was older. `fix-b was pushed after it`: another branch or a tag, so the look may still hold.
- `test_a.py was edited after it had failed (L5)` behind a run that passed: between the failure and the next time that it went
  well something in this test, or in the script that is the test, was changed or left out. Open L5: the expectation may have
  given way, or the test had been wrong. A new test, a comment or an import isn't named, nor is an edit that was taken back.
- `with the uncommitted changes stashed (conftest.py may still be there: …)`: a command wrote this file, and nothing in the log
  tells whether git had it. A stash, a checkout or a reset leaves a new file in place, so the failure may come from it.
- `what failed in it passed later`: only its failed tests were run again, and none was left out or skipped. Else a failed
  run stays on the sheet until a later one looked at everything that it had looked at.
- `lines: 16 PASS, 4 FAIL`: counted, for a script that prints a line for each case and no sum.
- `a test summary of an unknown run`: somebody's tests ran, but not whose or on which state.
- `can't be read, so what stood there is missing here: L4`: this line of the log broke off, as on a full disk, or a
  subagent's log can't be opened. What stands whole in such a line is read, and `show` prints it. `recall` and `find`
  name the line as well.
- `checks typed into the line, by what they printed`: programs that the agent wrote into the command itself (`python3 - <<EOF`,
  `node -e`) and whose output reads like a verdict. Only that line stands here; what was checked stands in the command.
- `only what a command printed`: files that hold redirected output, such as a log. `in Claude's own folder`: its memory
  and session files.
- `commands that change files without naming them`: a fixer such as `make fix`, a script. Which files, `git` shows later or nobody.
- `the user on it` below a commit, push, merge or delete: sentences of Alexander's that speak against it, and what they
  said about it last in a later message, such as a yes. `turned down or blocked`: that command never ran.
- `(in passing)`: an answer, words typed while the agent worked, or the reason for a no. `(the coordinator)`: another
  agent's words, not Alexander's. `(to agent-ID, L2 of its log)`: Alexander typed it to that subagent.
- `(3001 characters; 2 more sentences that forbid or limit something, whole with show)`: the message was cut, and these
  found no room. Open it before you call something allowed.
- `test by agent-ID: L2`: line 2 of that subagent's own log, so open it with `show agent-ID 2`.
- `recall` uses the same marks; what came after a run it looks for in the same chapter. Three marks are its own.
  `FAILED and repeated since`: a later run there looked at everything that this one had looked at. `not worked out (--runs)`:
  it has only looked at that command and doesn't know how it ended, or `whether it ran`, where one in front of it may have
  failed. `shown, not run here`: somebody opened a log of tests. A changed file stands there once: `2x`, `deleted`, or
  `perhaps`, when its command may not have run or broke off.
  What ended alike shares its end: `git push -q (L4, L6) → no error` holds for both lines. In short chapters steps
  without a word of their own have only their lines: `commit, push: L4, L6 → no error`.
- `ci` stands as the checks looked at that moment: `not finished`, a tally when they didn't all end alike, and `it only
  asks for what succeeded` when the query couldn't have shown a failure.

The sheet says that a file was changed, not what the change does. Open the edit with `show` for a sentence about what
code or a test does.

What it can miss or get wrong:

- No line `details with no source in the log` means that each number, version and link of the report stood somewhere in an
  output before it, not that it was measured for this.
- What `px.py` knows of how tools speak was held against recordings of real runs on 2026-12-23. A tool that speaks
  differently can mislead it, so open the line when something looks odd.
- What a script runs inside stands under `other scripts` with the last line it printed, unless the agent wrote the script
  in the same session. A file that a script writes under a name it puts together is missed, unless git shows it later.
- When the session was started inside one package of a monorepo and nothing in the log shows the top of the repository, a
  sibling package looks like another repository, so a change there doesn't mark a run as old.
