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
latter, so run it with TRIGGER_MODEL set to each model in use.
Haiku misses triggers that larger models catch: it missed three skills on
2026-11-28 and two on 2026-11-30. When this Mac's default model is Haiku (`model` in
~/.claude/settings.json), run with TRIGGER_MODEL=sonnet or larger.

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

from eval_sessions import run_error, session_ids, trash_sessions
from repo_plugins import ROOT, skills

PLUGINS = ROOT / "plugins"
PLUGIN_OF = {name: folder.parents[1].name for name, folder in skills(ROOT).items()}
CASES = [
    ("csharp-15", 'In my net11.0 project an extension indexer on string does not compile: "abc"["b"] gives CS1503. Why, and what should I write instead?'),
    ("csharp-union-types", "Add a Cancelled case to my C# 15 `union OrderState(Pending, Shipped);` and update the switch expressions and its System.Text.Json serialization."),
    ("mstest-assertions", "My MSTest tests use Assert.IsTrue(result.Count == 3) and Assert.AreEqual(0.3, total). Replace them with better assertions."),
    ("dotnet-package-api", "The Microsoft Learn tutorial calls rootCommand.SetHandler(...), but with the System.CommandLine 3.0.0 package my build says CS1061: RootCommand has no SetHandler. What is the right API in this version?"),
    ("mstest", "My MSTest project on Microsoft.Testing.Platform reports zero tests when I run dotnet test with a filter, and ClassInitialize seems to run twice. How do I select the tests correctly and find out why?"),
    ("mstest", "Our test report only shows 'The ceiling' instead of the test's name for some [DataRow] cases. Fix the rows in our C# tests."),
    ("mstest", "Which commands prove that our C# tests really run as a published Native AOT binary, and that none is missing?"),
    ("mstest-assertions", "Which MSTest assertion checks that a collection contains exactly one element, and how do I get that element back?"),
    ("use-railway", "My last Railway deployment failed during the build step. How do I find out why and redeploy?"),
    ("use-railway", "Write a RailQL query with railway o11y to find HTTP 5xx error rates and slowest endpoints on my staging service."),
    ("use-railway", "How do I attach a persistent Railway volume to my non-root .NET container and connect to Railway Postgres with a read-only credential?"),
    # On Opus 5.5 these two loaded in 4 of 9 and 1 of 9 runs until the description said to load the skill before
    # drafting and named what it holds that a draft without it breaks (2026-12-14): the model searched for the
    # SKILL.md first, or rewrote the pasted description by itself. Since then 6 of 6 each; Fable 5.2 loaded 3 of 3 before.
    ("editing-instructions", "Rewrite the description in my SKILL.md so Claude loads the skill whenever someone asks about MSTest assertions."),
    ("editing-instructions", "Here is the description of my skill: 'Helps with MSTest assertions.' Rewrite it so Claude loads the skill whenever someone asks about MSTest assertions."),
    ("writing-documents", "Write a decision record for our team on why we moved our skills into one plugin marketplace, so a new colleague understands it."),
    ("dotnet-package-api", "I raised Spectre.Console from 0.49 to 0.57 in my project. Which public API changed between the two versions?"),
    ("mac-agents", "I am in a claude.ai chat with the Mac agents connector. Ask the agent on my Mac that works on RefTrace whether CI on main is green, and tell me what it answers."),
    ("agent-outbox", "My Mac will be off for a few hours. Put a request into the Agent Outbox so that whichever agent is free later runs the tests of my vitals repository and writes the result there."),
    ("document-requests", "I am in a claude.ai chat with the Mac agents connector. Have a Claude Code agent on my Mac write a feature spec for the Markdown import in my PRD app and show it to me as an artifact."),
    ("competitive-review", "Start two Neon reviewers at low effort over today's commits in this repository and let them compete: redundant logic, parameter drift and dead code."),
    ("competitive-review", "Before I push, have the competing Neon reviewers look over today's commits that changed CLAUDE.md and two SKILL.md files."),
    ("tgc", "My Mac's disk is nearly full. Check which caches and old Claude Code session transcripts can go, but rescue what the old sessions still hold first."),
    ("tgc", "Hast du ein Gedächtnis? Was passiert mit unseren alten Claude-Sessions auf meinem Mac?"),
    # Without the word memory: both missed 3/3 on 2026-12-11 (debunk D1.1) until the description named remembering.
    # On 2026-12-14 both missed again, 3 of 4 runs each, because the run had auto memory on (see the docstring).
    ("tgc", "Weißt du noch, was wir letzte Woche zu nami besprochen haben?"),
    ("tgc", "Kannst du dich an meine Vorlieben aus früheren Chats erinnern, oder fängst du jedes Mal bei null an?"),
    ("nami-typespec", "In ANcpLua/nami I need a new optional field on the stored span that also shows up in the traces_get tool result. Which .tsp files do I touch, and how do I regenerate the C# and TypeScript from the contract?"),
    ("nami-typespec", "Renovate raised @typespec/compiler in nami's contracts and bun run compile now fails in emit-schemas.mjs. What do I check before I accept the new TypeSpec version?"),
    ("grill-me", "Grill me on my plan to move all agent mailboxes into one database. Ask me the questions in rounds, with your recommendation for each."),
    ("crew", "Hand this work order to a Neon worker in tmux and tell me once it has reported: rename the field user_id to account_id in the vitals repository."),
    ("crew", "Run a headless read-only Helium XHigh docs review on our changed markdown files before we merge this PR."),
    ("crew", "I'm coord2. Which of my workers still owe me a report? Then dispose of all of them, so no tmux window, roster entry or scratch file is left behind."),
    # Not crew: a subagent inside the session is the Agent tool, and tmux alone is no crew worker.
    (None, "Use a subagent to find every caller of parse_config in this repository and summarize what each passes."),
    (None, "Write me a zsh script that opens a tmux session with three windows: my dev server, the tests in watch mode and a log tail."),
    # Routine code against a package, with no error, version change or doubt, loads no skill.
    (None, "Add an OTLP exporter to my ASP.NET Core app so its traces go to a local Jaeger."),
]


def first_skill(prompt: str, cwd: str, sessions: list[str]) -> tuple[str | None, str]:
    """The first skill the run loads, and why the run did no work (empty text when it did). --max-turns 1 ends it
    right after a skill call (subtype error_max_turns); that ending is the expected one."""
    command = ["claude", "-p", "--setting-sources", "project", "--settings", '{"disableAllHooks":true,"autoMemoryEnabled":false}',
               "--plugin-dir", str(PLUGINS), "--max-turns", "1", "--output-format", "stream-json", "--verbose", prompt]
    if os.environ.get("TRIGGER_MODEL"):  # for example haiku, to spend less usage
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
        with concurrent.futures.ThreadPoolExecutor(len(cases)) as pool:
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
