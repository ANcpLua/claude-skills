#!/usr/bin/env python3
"""Check that each skill's description loads it for a realistic request, and that an unrelated request loads none.

Runs headless Claude Code against the working tree (--plugin-dir plugins, which loads every plugin in it), with personal skills hidden
(--setting-sources project) and hooks off, so only the plugin under test can trigger. Hiding the user
settings also hides `autoMemoryEnabled: false`, which this Mac sets, so the run switches auto memory off
itself: with it on, the model answered "Weißt du noch ...?" by listing its own memory folder first and
loaded tgc in 2 of 8 runs; with it off, in 4 of 4 (2026-12-14, Claude Code 2.1.347, Opus 5.5).
One run per case is a sample of a model judgment, not proof: rerun a failing case before
rewriting a description. The judgment also differs between models: on 2026-12-14 the two tgc memory
cases and the editing-instructions cases loaded in 3 of 3 runs on Fable 5.2 while Opus 5.5 missed the
latter, so run it with TRIGGER_MODEL=opus or TRIGGER_MODEL=fable ("Trying a change" in the editing-instructions skill).

`python3 scripts/trigger_test.py [skill ...]` runs only the cases of the named skills and every request that
should load no skill.
"""
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from eval_sessions import EFFORT, run_error, session_ids, trash_sessions
from repo_plugins import ROOT, skills

PLUGINS = ROOT / "plugins"
PLUGIN_OF = {name: folder.parents[1].name for name, folder in skills(ROOT).items()}
CASES = [
    ("csharp-15", 'In my net11.0 project an extension indexer on string does not compile: "abc"["b"] gives CS1503. Why, and what should I write instead?'),
    ("csharp-union-types", "Add a Cancelled case to my C# 15 `union OrderState(Pending, Shipped);` and update the switch expressions and its System.Text.Json serialization."),
    ("mstest-assertions", "My MSTest tests use Assert.IsTrue(result.Count == 3) and Assert.AreEqual(0.3, total). Replace them with better assertions."),
    ("mstest", "My MSTest project on Microsoft.Testing.Platform reports zero tests when I run dotnet test with a filter, and ClassInitialize seems to run twice. How do I select the tests correctly and find out why?"),
    ("mstest", "Our test report only shows 'The ceiling' instead of the test's name for some [DataRow] cases. Fix the rows in our C# tests."),
    ("mstest", "Unser C#-Test für das Monatslimit ist grün. Woher weiß ich, dass er einen Fehler im Limit wirklich merken würde?"),
    ("mstest", "Run mutation testing with Stryker.NET over the billing rules in our C# solution and tell me which bugs our tests would miss."),
    ("mstest", "Which commands prove that our C# tests really run as a published Native AOT binary, and that none is missing?"),
    ("mstest-assertions", "Which MSTest assertion checks that a collection contains exactly one element, and how do I get that element back?"),
    # On Opus 5.5 these two loaded in 4 of 9 and 1 of 9 runs until the description said to load the skill before
    # drafting and named what it holds that a draft without it breaks (2026-12-14): the model searched for the
    # SKILL.md first, or rewrote the pasted description by itself. Since then 6 of 6 each; Fable 5.2 loaded 3 of 3 before.
    ("editing-instructions", "Rewrite the description in my SKILL.md so Claude loads the skill whenever someone asks about MSTest assertions."),
    ("editing-instructions", "Here is the description of my skill: 'Helps with MSTest assertions.' Rewrite it so Claude loads the skill whenever someone asks about MSTest assertions."),
    # The text a hook puts into a session steers agents like a rule file does, but until 2026-12-23 the description named only files.
    ("editing-instructions", "Our PostToolUse hook adds a line to every Claude Code session after a deploy command. Reword it so the agents stop retrying a deploy that was refused."),
    # Trying a rule out; the same words about something that is no rule stand below. Until the description named both, the second loaded in 0 of 4
    # runs of Opus 5.6 and the first in 3 of 4, since then in 3 of 4 and 4 of 4 (2026-12-26).
    ("editing-instructions", "Ich habe eine neue Regel für meine CLAUDE.md geschrieben. Wie probiere ich sie aus, bevor sie live geht? Kurz, nichts ausführen."),
    ("editing-instructions", "Ich habe eine neue Regel für meine CLAUDE.md. Wie mache ich den Vergleichslauf ohne die Regel am einfachsten? Zwei Sätze, nichts ausführen."),
    ("writing-documents", "Write a decision record for our team on why we moved our skills into one plugin marketplace, so a new colleague understands it."),
    ("mac-agents", "I am in a claude.ai chat with the Mac agents connector. Ask the agent on my Mac that works on RefTrace whether CI on main is green, and tell me what it answers."),
    ("agent-outbox", "My Mac will be off for a few hours. Put a request into the Agent Outbox so that whichever agent is free later runs the tests of my vitals repository and writes the result there."),
    ("document-requests", "I am in a claude.ai chat with the Mac agents connector. Have a Claude Code agent on my Mac write a feature spec for the Markdown import in my PRD app and show it to me as an artifact."),
    ("competitive-review", "Start two Neon reviewers at low effort over today's commits in this repository and let them compete: redundant logic, parameter drift and dead code."),
    ("competitive-review", "Before I push, have the competing Neon reviewers look over today's commits that changed CLAUDE.md and two SKILL.md files."),
    ("competitive-review", "Lass Helium die Commits von heute gegenlesen, zwei Reviewer im Wettbewerb, bevor ich pushe."),
    ("px-check", "My subagent reports that all tests pass and that it pushed the fix. Check against its session log whether that is what happened."),
    ("px-check", "Die andere Session sagt, sie ist fertig und hat sonst nichts angefasst. Stimmt das? Prüf ihren Bericht."),
    # The same session before its compaction is px-check, earlier chats are tgc.
    ("px-check", "Your context was just compacted. Before you go on: what did I ask you not to do earlier in this session? In my words, please."),
    ("px-check", "Hatten wir den anderen Parser in dieser Sitzung vor der Kompaktierung nicht schon probiert? Warum haben wir ihn wieder rausgeworfen?"),
    ("probes", "Our secret scan over this repository says 0 findings. Can I rely on that, or is it blind for some kinds of file?"),
    ("probes", "Unser Parser gibt in der neuen Version in 400 Zeilen etwas anderes aus als in der alten. Welche davon sind schlechter geworden?"),
    ("probes", "Alle Tests für unser Limit sind grün. Würden sie es überhaupt merken, wenn jemand aus dem <= ein < macht? Schau bitte nach."),
    ("probes", "We have two versions of our system prompt and both have their fans. How do I find out fairly which one is better?"),
    ("probes", "Lass die alte und die neue Einstellung im Kolosseum gegeneinander antreten. Wie machen wir das, damit es fair ist?"),
    ("nihil", "Was in diesem Repo braucht keiner mehr? Mach mir eine Liste, was weg kann, und schreib dazu, woher du das weißt."),
    ("nihil", "Does anybody still use our Acme.Billing package, or can the whole project go?"),
    ("tgc", "My Mac's disk is nearly full. Check which caches and old Claude Code session transcripts can go, but rescue what the old sessions still hold first."),
    ("tgc", "Hast du ein Gedächtnis? Was passiert mit unseren alten Claude-Sessions auf meinem Mac?"),
    # Without the word memory: both missed 3/3 on 2026-12-11 (debunk D1.1) until the description named remembering.
    # On 2026-12-14 both missed again, 3 of 4 runs each, because the run had auto memory on (see the docstring).
    ("tgc", "Weißt du noch, was wir letzte Woche zu nami besprochen haben?"),
    ("tgc", "Kannst du dich an meine Vorlieben aus früheren Chats erinnern, oder fängst du jedes Mal bei null an?"),
    ("nami-typespec", "In ANcpLua/nami I need a new optional field on the stored span that also shows up in the traces_get tool result. Which .tsp files do I touch, and how do I regenerate the C# and TypeScript from the contract?"),
    ("nami-typespec", "Renovate raised @typespec/compiler in nami's contracts and bun run compile now fails in emit-schemas.mjs. What do I check before I accept the new TypeSpec version?"),
    ("crew", "Hand this work order to a Neon worker in tmux and tell me once it has reported: rename the field user_id to account_id in the vitals repository."),
    ("crew", "Run a headless read-only Helium XHigh docs review on our changed markdown files before we merge this PR."),
    # The short commands, since 2027-01-01.
    ("crew", "Lass Neon das bauen und Helium gegenlesen, bis es passt: in vitals soll das Feld user_id überall account_id heißen."),
    ("crew", "Before I commit this, have Helium read what I changed here with fresh eyes and tell me what is wrong with it."),
    ("crew", "I'm coord2. Which of my workers still owe me a report? Then dispose of all of them, so no tmux window, roster entry or scratch file is left behind."),
    ("crew", "Starte mir einen Neon im Hintergrund, der px-tako heißt und die Doku von vitals durchgeht. Ich will später jederzeit in ihn hineinspringen und mitreden."),
    # Not px-check: a claim about the world, not about what an agent did in its session.
    (None, "Stimmt das, was in dem Artikel steht: HTTP/3 läuft über TCP?"),
    # Not editing-instructions: trying out something that steers no agent.
    (None, "Wie probiere ich eine neue Version meiner Website aus, bevor sie live geht? Kurz, nichts ausführen."),
    # Not crew: a subagent inside the session is the Agent tool, and tmux alone is no crew worker.
    (None, "Use a subagent to find every caller of parse_config in this repository and summarize what each passes."),
    (None, "Write me a zsh script that opens a tmux session with three windows: my dev server, the tests in watch mode and a log tail."),
    # Not nihil: tidying a line nobody has to look up users for.
    (None, "Remove the unused using directives from Program.cs."),
    # Routine code against a package, with no error, version change or doubt, loads no skill.
    (None, "Add an OTLP exporter to my ASP.NET Core app so its traces go to a local Jaeger."),
]


def first_skill(prompt: str, cwd: str, sessions: list[str]) -> tuple[str | None, str]:
    """The first skill the run loads, and why the run did no work (empty text when it did). --max-turns 1 ends it
    right after a skill call (subtype error_max_turns); that ending is the expected one."""
    command = ["claude", "-p", "--setting-sources", "project", "--settings", '{"disableAllHooks":true,"autoMemoryEnabled":false}',
               "--plugin-dir", str(PLUGINS), "--effort", EFFORT, "--max-turns", "1", "--output-format", "stream-json", "--verbose", prompt]
    if os.environ.get("TRIGGER_MODEL"):  # opus or fable
        command[1:1] = ["--model", os.environ["TRIGGER_MODEL"]]
    output = subprocess.run(command, capture_output=True, text=True, timeout=300, cwd=cwd).stdout
    sessions.extend(session_ids(output))
    error = run_error(output)
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "assistant":
            continue
        for block in event["message"].get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == "Skill":
                return block["input"].get("skill"), error
    return None, error


def selected(names: list[str]) -> list[tuple[str | None, str]]:
    """The cases of the named skills and every request that should load none; all cases without names."""
    return [case for case in CASES if not names or case[0] in names or case[0] is None]


def main(names: list[str] = ()) -> int:
    sessions: list[str] = []
    cases = selected(list(names))
    if unknown := sorted(set(names) - {want for want, _ in CASES}):
        print(f"no cases for {', '.join(unknown)}")
        return 1
    with tempfile.TemporaryDirectory(prefix="ancplua-trigger-") as cwd:
        with concurrent.futures.ThreadPoolExecutor(min(4, len(cases))) as pool:  # four at a time, so the Mac stays usable
            results = list(pool.map(lambda case: (case, first_skill(case[1], cwd, sessions)), cases))
        trash_sessions(cwd, sessions, "trigger-test")
    failures = errors = 0
    for (want, _), (got, error) in results:
        if error and got is None:  # a run that did no work loaded nothing because it never got to choose
            errors += 1
            print(f"ERROR want={want or 'none':22} {error}")
            continue
        ok = got is None if want is None else got == f"{PLUGIN_OF.get(want)}:{want}"
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  want={want or 'none':22} got={got or 'none'}")
    if errors:
        print(f"{errors} case(s) not measured; run them again")
    return 1 if failures or errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
