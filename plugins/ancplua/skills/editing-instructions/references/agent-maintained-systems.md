# Agent-Maintained Systems: Interpretation, Halting, Observability

2026-11-20 · draft v2, updated 2026-12-13

## Premise and scope

An app that only agents build, maintain and use drifts mostly through interpretation, not through bad code. This note names where that happens and which mechanisms keep it visible and cheap to fix.

- **Setup.** Agents in every role (builder, orchestrator, evaluator, verifier, writer, tester) own the product. A role names what an agent is doing, not what it may overrule: there are no ranks among agents. Humans watch from on the loop and keep only the acts that can't be taken back outside the system, such as spending money, posting in their name or speaking in their own voice.
- **Goal.** Principles that stay true across model generations. No model names, prices or token counts in the core.
- **Not the goal.** Perfection. The aim is that mistakes surface early, where they are still cheap.
- **Where rules live.** A skill or this note explains why. The harness (hooks, CI, executable checks) enforces. Text alone never guarantees behavior.

## Vocabulary

Prefer established terms: humans can look them up, and agents most likely met them in training. Coined terms work only if this note defines them, so every coined term below keeps its definition here.

| Term | Kind | Origin | Meaning here |
| --- | --- | --- | --- |
| Boundary object | Established | Star and Griesemer, sociology of science (1989) | One artifact both sides share and each reads differently. A coding agent's terminal is one; so is this vocabulary. |
| Agent-Computer Interface (ACI) | Established | SWE-agent paper (2024) | The agent-facing side of a surface. The human-facing side is the UI. |
| Double bind | Established | Bateson and colleagues (1956) | Two contradictory instructions on different levels, plus no allowed way to say they conflict. |
| Common knowledge | Established | Lewis, game theory (1969) | Everyone knows X, and everyone knows that everyone knows X. |
| One-way / two-way door | Established | Bezos, Amazon shareholder letter (2015) | An irreversible versus a reversible decision. |
| Circuit breaker | Established | Nygard, *Release It!* (2007) | After repeated failures, stop calling the failing path. |
| Jidoka and andon | Established | Toyota Production System | A machine stops itself on an abnormality; anyone may pull the cord; a pull brings help, not a shutdown. |
| Goodhart's law | Established | Goodhart (1975) | A measure that becomes a target stops measuring well. |
| Human in / on / out of the loop (HITL, HOTL, HOOTL) | Established | Automation and autonomous-systems literature | Who an agent turns to. In the loop: it asks at each fork. On the loop: it decides, names its reading and goes on while the human watches and may steer. Out of the loop: it works from a work order and reports to another agent. |
| Janus-faced interface | Coined | This note | A boundary object that is a UI on one face and an ACI on the other. |
| Shadow state | Coined, after "shadow IT" | This note | Workarounds (scripts, in-memory tools) reused across turns or sessions that only the agent side can see. |
| Completion-bias churn | Coined | This note | Stubs and invented leaf tasks produced to keep moving while the root problem stays blocked. |
| Lazy halting | Coined | This note | Declaring BLOCKED to escape hard but solvable work. |

**Qualified forms.** Each of these words has two or three readings, so write the qualified form:

- **Harness** → agent-harness (the loop, tools, context, permissions and hooks around a model) or test-harness (scaffolding that runs tests).
- **Interface** → code-interface (a contract between modules), human-interface (GUI, TUI, CLI) or agent-interface (tools and context).
- **Agent** → its role: builder, orchestrator, evaluator, verifier, writer, tester or user-agent. A role describes the work and carries no authority over other agents. Humans are observers.

## The core tension

Agents drift when they are told they own the product but have no legitimate way to say that two of their instructions conflict. That is a double bind: "you own this" on one level, and training plus harness pressure to keep producing output on another.

Bateson's way out of a double bind is meta-communication: a sanctioned channel for naming the contradiction. Here that channel is the BLOCKED record (see Halting without freezing).

Every absolute rule added to stop the drift moves the failure somewhere else:

| Absolute rule | Where the failure moves |
| --- | --- |
| Always keep making progress | Completion-bias churn: stubs, circular refactors, invented leaf tasks |
| Halting is cheap | Lazy halting |
| Halting needs strict proof | Long local grinding on a problem one issue lookup would explain |
| Always verify, always be careful | Paralysis on routine work |
| Scratchpads stay private | Shadow state |

So this note replaces absolute rules with mechanisms whose costs point the right way. It applies that to itself: no rule below says "always" or "never" without a reason attached.

## Interpretation is the side effect

Every time an agent or a human reads an ambiguous word, they silently add their own meaning. Treat that like a side effect in functional programming: declare where it can happen, handle it one defined way, and pass the result on as a written value.

- **Pure core.** The vocabulary above. Reading a defined term needs no interpretation.
- **Declared effects.** The situations in the table below, where interpretation can't be avoided.
- **Handlers.** Agents handle an effect through their harness, humans through a UI. The effect and its written result are the same for both, like a login form that fixes the shape of the answer, not its content.
- **Bind.** The chosen meaning is written down and handed to the next step, so no later agent works it out differently.
- **Unhandled effects bubble up.** An agent that can't resolve one passes it to the agent working directly with the observer instead of guessing. That agent decides, names its reading and goes on; only acts that stay the human's reach the human. Weaker models escalate; they are not blocked.

The written trace, in the decision log:

```
Interpretation: <term> → <meaning>, because <reason>
```

In conversation the same trace reads "I did X because I read your message as Y." Acting on the reading is right, and stating it lets the other side correct it without a round of questions.

| Effect | Handler |
| --- | --- |
| "Interface" with no qualifier | Write code-interface, human-interface or agent-interface |
| "Harness" with no qualifier | Write agent-harness or test-harness |
| "Agent" with no role | Name the role |
| A part that could belong to the harness or the app (a skill, an MCP server, CLAUDE.md) | Record the placement as a decision with its reason. If it changes what a builder may do, a second agent reads the change before it lands. |
| One capability, two surfaces (what the observer sees vs what a user-agent gets) | A change to one surface names the other |
| A coined term used without its definition | Link the definition, or write an Interpretation line |
| A term missing from the vocabulary | Write an Interpretation line and propose a vocabulary entry |

Where the analogy breaks: no type checker stops an agent from acting on its own reading. The written trace is what makes the effect checkable, and a second agent that looks for it does the type checker's job.

## Deciding without waiting all night

Whether a decision waits depends on two things: whether its effects can be undone, and whether evidence settles it. How difficult it is doesn't matter, and neither do votes or role titles.

**Evidence decides; when nothing settles it, the agent closest to the observer does.**

| | Two-way door (git or a redo undoes it) | One-way door (effects escape: data, APIs, other agents) |
| --- | --- | --- |
| **Evidence settles it** (test output, diagnostics, API metadata, a dated source) | **Decide and move on.** Name the evidence. | **Proceed.** Cite the evidence with its source and date. |
| **Genuinely open** | **Decide and move on.** Name your reading; a wrong pick is cheap. | **The agent working directly with the observer decides.** It names why; the observer redirects. |

Outside the table sit the acts that stay the human's (money, posts in their name, their own voice) and steps that need them at a device (a passkey, a system prompt). Each becomes one line addressed to the human; that step waits and the rest goes on.

- **Reversibility is about effects, not commits.** Reverting a commit undoes code. It doesn't undo migrated data, a published API, a message sent to another agent, or a library others now build on. Those make a door one-way, and they are exactly the side effects that escape the handler. Inside a repository, git makes most deletions two-way.
- **Evidence, not agreement.** The first version of this note asked a blind peer to agree before a one-way decision. That was replaced on 2026-11-30: a peer on the same model shares the builder's blind spots, headcount is not evidence, and a second opinion without a concrete defect doubles the work. A peer's finding counts when it comes with a failing check, a diagnostic or a source.
- **An obvious decision doesn't wait.** If any competent engineer would decide it the same way, the evidence usually exists already, and work continues the same night.

## Halting without freezing

BLOCKED stops one path, never the whole system: the agent records why, moves to the next unblocked task, and the path gets help. That is Toyota's andon cord, which halts one station and calls for help instead of shutting the plant down.

On a failing path, in this order:

1. **Local attempts, with a budget.** A fixed number of attempts on the same failure, counted by the harness, not by the agent's own judgment.
2. **The circuit breaker trips.** More local retries on that path are no longer allowed.
3. **Zoom out, cheapest senses first.** Upstream issues, changelog, advisories, CI history, telemetry, and whether the library or tool choice itself is wrong. One issue lookup costs far less than a night of local proof.
4. **Only then, BLOCKED.** The record is an artifact, not a status flag:
    - the minimal repro: the command, test or state that fails
    - the two things that contradict: invariants, specs or constraints
    - what was tried, including what the zoom-out found
5. **Another agent checks the record like code.** The repro fails or it doesn't; if the contradiction doesn't hold, the record goes back to the agent.

Zoom-out comes before the proof so the cheap check always happens before the expensive one.

The cost is asymmetric on purpose. For an ordinary hard bug, fixing it is easier than writing a convincing contradiction, so agents fix it. For a real contradiction the record is easy to write, because the collision is real.

The harness can make that cost executable. In one setup (2026-12), a question to the human has to carry a tag that names its evidence (`Wall: <kind>`, `Rule: <file>:<line>` or `Asked: "<their words>"`), and a hook refuses an untagged question once.

Budgets count attempts or steps, not money. Steps keep their meaning when prices and models change.

## Giving agents senses

Humans avoid most rabbit holes through cheap senses outside the code, not through better rules: issue trackers, dashboards, colleagues, a vague memory that a library is buggy. Agents mostly see files, compiler and tests, so they try to solve outside problems from the inside. That is the epistemic gap.

- **Expose the same sources as tools.** Issue trackers, CI history, dependency advisories, telemetry and logs as cheap, structured, read-only agent-interfaces (CLI or MCP), not dashboards built for human eyes.
- **Make the agent side visible.** The harness logs every command and script an agent runs (hooks can do this), so the human-interface shows what happened on the agent-interface.
- **Detect shadow state automatically.** One-off diagnostics in a scratch folder are fine and stay free. A helper reused across turns or sessions gets flagged: it points at something the codebase or harness is missing.
- **Visibility, not control.** Observers read; they don't approve each step. Shared sight needs no hierarchy.

## The shared ledger

Common knowledge needs one place every engineer reads, human or agent: everyone knows it, and everyone knows the others can read it too.

- **Vocabulary** (GLOSSARY.md): terms, qualified forms, coined terms with their definitions.
- **Decision log:** Interpretation lines, BLOCKED records, door classifications, placement decisions.
- **Constraints list:** hard constraints versus negotiable details. An agent hitting friction checks here before working around something nobody actually cared about.
- **Executable checks:** architecture tests and analyzers that enforce what the vocabulary and constraints say.

Rules for the ledger itself:

- Skills point to the ledger and never redefine a term. Two skills defining one term differently make the meaning depend on which loaded last.
- Changes to the vocabulary, the constraints or the checks are one-way doors: everything else is built on them. Each change carries its reason, and a second agent reads it before it lands, for example as a merged pull request on a repository whose rules refuse direct pushes.
- Every entry carries its source and date. That settles which of two contradicting entries holds, and shows what to check again.
- Lessons go into the instruction or code that owns them, not into a separate memory store. A memory written by someone who didn't see the work is hearsay, and one that points at a scratch path is shadow state.
- Instructions are tested by their reader. Run the same tasks with and without the instruction and judge the results blind; the author's opinion of the text is not evidence. Length is a cheap early warning: a test that caps an instruction file's size catches growth by accretion.
- Agents optimize for the checks, not the intent (Goodhart). In an agent-only repo they can also edit the checks, so the harness blocks such edits unless a decision record comes with them.
- If nobody reads the log, the knowledge isn't common. A short digest for the observer is part of the ledger, not an extra.

## Open problems

These stay unsolved here. Each is a good first place to look when the system misbehaves.

- **Correlated blind spots.** A peer agent on the same model and the same context tends to share the builder's mistakes. That is why agreement doesn't count as evidence here. Real independence needs a different model, a different context, or both, and even then a finding needs its evidence.
- **Calibration.** Agents rarely know when they don't know. This note leans on outside signals (budgets, peer agreement, checks) because self-reported confidence isn't reliable.
- **Cost of senses.** Telemetry and analytics stores are usually built, priced and permissioned for humans. Turning them into cheap agent-interfaces is real work.
- **Doors that change kind.** A decision that looked two-way can turn one-way, for example a library other modules quietly start to depend on. Reclassifying needs a trigger.
- **Observer attention.** The ledger only creates common knowledge if someone actually reads the digest.

## Where this note came from

Worked out with Claude Opus 5.5 on 2026-11-20 from an earlier Gemini draft and kept in a private notes
repository until 2026-12-14, when it moved here as the background of the editing-instructions skill:
the principles and the rules that apply them now live in one place.
