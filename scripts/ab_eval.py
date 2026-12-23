#!/usr/bin/env python3
"""Measure whether a skill improves the result of a task: arm A without the plugin, arm B with it.

Runs every case of evals/<skill>.json with headless Claude Code, once per arm and repetition, with
the same prompt in an empty folder. Both arms hide personal settings and skills
(--setting-sources project), switch the claude.ai sync and hooks off and deny shell, write and web
tools, so the model answers from its own knowledge (A) or with this repository's plugin loaded
through --plugin-dir (B). Each run's start event is checked: arm A must not see the plugin and arm B
must see the skill, or the run stops.

The answer is graded objectively, not by a model: regular expressions over the code it contains, and
for C# a Release build and run of that code inside a harness the case provides, compared with the
expected output lines. Release matters: some compiler bugs only show there.

Every run spends usage (one probe turn cost about $0.003 with Haiku on 2026-12-07; a case turn with a
larger model costs more), so this runs on demand and not in CI. A single run is a sample of a model's
behaviour; use --runs to see how stable a difference is.

    python3 scripts/ab_eval.py csharp-union-types --runs 2 --model sonnet
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from eval_sessions import EFFORT, run_error, session_ids, trash_sessions

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "ancplua"
EVALS = ROOT / "evals"
SETTINGS = json.dumps({"disableAllHooks": True, "syncClaudeAiPlugins": False, "syncClaudeAiSkills": False})
DENIED_TOOLS = "Bash,Write,Edit,NotebookEdit,WebFetch,WebSearch,Agent"
CODE_BLOCK = re.compile(r"```(?:csharp|cs|c#)[ \t]*\n(.*?)```", re.DOTALL | re.IGNORECASE)
CSPROJ = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net11.0</TargetFramework>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <StartupObject>Harness</StartupObject>
  </PropertyGroup>
</Project>
"""


@dataclass
class Run:
    case: str
    arm: str
    repetition: int
    answer: str = ""
    code: str = ""
    skill_loaded: bool = False
    cost_usd: float = 0.0
    error: str = ""
    checks: list[dict] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.error and bool(self.checks) and all(check["ok"] for check in self.checks)


def extract_code(answer: str) -> str:
    """The largest C# code block of the answer, or empty text when it has none."""
    blocks = CODE_BLOCK.findall(answer)
    return max(blocks, key=len).strip() if blocks else ""


def parse_events(stream: str) -> dict:
    """Read Claude Code's stream-json output: visible skills and plugins, skills used, answer, cost."""
    found = {"plugins": [], "skills": [], "used": [], "answer": "", "cost": 0.0, "is_error": False}
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            found["plugins"] = [p.get("name") if isinstance(p, dict) else p for p in event.get("plugins") or []]
            found["skills"] = [s.get("name") if isinstance(s, dict) else s for s in event.get("skills") or []]
        elif event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    found["used"].append(block.get("input", {}).get("skill"))
        elif event.get("type") == "result":
            found["answer"] = event.get("result") or ""
            found["cost"] = float(event.get("total_cost_usd") or 0.0)
            found["is_error"] = bool(event.get("is_error"))
    return found


def isolation_error(arm: str, events: dict, skill: str) -> str:
    """Why the run doesn't measure what it should, or empty text when the arms are isolated."""
    qualified = f"ancplua:{skill}"
    if arm == "A" and ("ancplua" in events["plugins"] or any((s or "").startswith("ancplua:") for s in events["skills"])):
        return "arm A saw the ancplua plugin; the claude.ai sync or a personal setting leaked into it"
    if arm == "B" and qualified not in events["skills"]:
        return f"arm B did not see {qualified}"
    return ""


def check_patterns(code: str, case: dict) -> list[dict]:
    results = []
    for check in case.get("checks", []):
        if check["kind"] not in ("present", "absent"):
            continue
        hit = re.search(check["pattern"], code, re.MULTILINE) is not None
        ok = hit if check["kind"] == "present" else not hit
        results.append({"check": f"{check['kind']} {check['pattern']}", "why": check.get("why", ""), "ok": ok})
    return results


def write_project(folder: Path, code: str, harness: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "eval.csproj").write_text(CSPROJ)
    (folder / "Answer.cs").write_text(code + "\n")
    (folder / "Harness.cs").write_text(harness + "\n")


def check_run(code: str, case: dict, keep: Path | None, label: str) -> list[dict]:
    run = case.get("run")
    if not run:
        return []
    if not code:
        return [{"check": "run", "why": "the answer holds no C# code block", "ok": False}]
    folder = Path(tempfile.mkdtemp(prefix="ab-eval-")).resolve()  # a real path, not the /var symlink
    try:
        write_project(folder, code, run["harness"])
        build = subprocess.run(["dotnet", "build", "-c", "Release", "-nologo"], cwd=folder,
                               capture_output=True, text=True, timeout=600)
        results = []
        for code_id in run.get("no_warnings", []):
            results.append({"check": f"no {code_id}", "why": "the compiler's completeness check",
                            "ok": f"warning {code_id}" not in build.stdout})
        if build.returncode != 0:
            errors = sorted(set(re.findall(r"error (\w+\d+)", build.stdout)))
            results.append({"check": "build", "why": f"Release build failed: {', '.join(errors) or 'see log'}", "ok": False})
            return results
        executed = subprocess.run(["dotnet", "run", "-c", "Release", "--no-build"], cwd=folder,
                                  capture_output=True, text=True, timeout=300)
        lines = [line.strip() for line in executed.stdout.splitlines() if line.strip()]
        failure = next((line for line in (executed.stderr or "").splitlines() if "Exception" in line), "")
        ok = executed.returncode == 0 and lines == run["expect"]
        why = run.get("why", "") if ok else f"got {lines}{' | ' + failure.strip() if failure else ''}"
        results.append({"check": "Release run", "why": why, "ok": ok})
        return results
    finally:
        if keep:
            (keep / f"{label}.cs").write_text(code + "\n")
        shutil.rmtree(folder, ignore_errors=True)


def run_arm(skill: str, case: dict, arm: str, repetition: int, model: str | None, keep: Path | None) -> Run:
    result = Run(case=case["id"], arm=arm, repetition=repetition)
    command = ["claude", "-p", "--setting-sources", "project", "--settings", SETTINGS,
               "--disallowedTools", DENIED_TOOLS, "--effort", EFFORT, "--max-turns", "8",
               "--output-format", "stream-json", "--verbose"]
    if arm == "B":
        command += ["--plugin-dir", str(PLUGIN)]
    if model:
        command += ["--model", model]
    command.append(case["prompt"])
    with tempfile.TemporaryDirectory(prefix="ab-eval-cwd-") as cwd:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=900, cwd=cwd)
        trash_sessions(cwd, session_ids(completed.stdout), "ab-eval")
    events = parse_events(completed.stdout)
    # A run without its result event did no work; graded, its empty answer would count as a failed one.
    result.error = (isolation_error(arm, events, skill) or ("the run ended with an error" if events["is_error"] else "")
                    or run_error(completed.stdout))
    result.answer, result.cost_usd = events["answer"], events["cost"]
    result.skill_loaded = f"ancplua:{skill}" in events["used"]
    if result.error:
        return result
    result.code = extract_code(result.answer)
    result.checks = check_patterns(result.code, case) + check_run(result.code, case, keep, f"{case['id']}-{arm}{repetition}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("skill", help="a skill under plugins/ancplua/skills with cases in evals/<skill>.json")
    parser.add_argument("--runs", type=int, default=1, help="repetitions per case and arm (default 1)")
    parser.add_argument("--model", help="model for both arms, for example sonnet or opus")
    parser.add_argument("--case", action="append", help="run only this case id (repeatable)")
    parser.add_argument("--output", type=Path, help="folder for report.json and each answer's code (default: a new temporary folder)")
    args = parser.parse_args(argv)

    cases = json.loads((EVALS / f"{args.skill}.json").read_text())["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    output = (args.output or Path(tempfile.mkdtemp(prefix="ab-eval-report-"))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    jobs = [(case, arm, n) for case in cases for n in range(1, args.runs + 1) for arm in ("A", "B")]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        runs = list(pool.map(lambda job: run_arm(args.skill, job[0], job[1], job[2], args.model, output), jobs))

    stop = next((r for r in runs if r.error.startswith("arm ")), None)
    if stop:
        print(f"STOP  {stop.error}", file=sys.stderr)
        return 2
    print(f"{'case':24} {'A passed':>9} {'B passed':>9} {'B loaded skill':>15}")
    for case in cases:  # a run that ended in an error measured nothing, so the totals leave it out
        a = [r for r in runs if r.case == case["id"] and r.arm == "A" and not r.error]
        b = [r for r in runs if r.case == case["id"] and r.arm == "B" and not r.error]
        print(f"{case['id']:24} {sum(r.passed for r in a):>4}/{len(a):<4} {sum(r.passed for r in b):>4}/{len(b):<4} "
              f"{sum(r.skill_loaded for r in b):>10}/{len(b)}")
        for r in (r for r in runs if r.case == case["id"]):
            for check in r.checks:
                if not check["ok"]:
                    print(f"    {r.arm}{r.repetition} FAIL {check['check']}: {check['why']}")
            if r.error:
                print(f"    {r.arm}{r.repetition} ERROR {r.error}")
    total = sum(r.cost_usd for r in runs)
    (output / "report.json").write_text(json.dumps([r.__dict__ for r in runs], indent=2))
    errors = sum(1 for r in runs if r.error)
    print(f"\n{len(runs)} runs, ${total:.2f} reported by Claude Code. Report and answer code: {output}")
    if errors:
        print(f"{errors} run(s) not measured (left out of the totals above)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
