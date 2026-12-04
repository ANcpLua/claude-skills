#!/usr/bin/env python3
"""Two competing reviewers per commit on Gemini 4 Neon at thinking level LOW. SKILL.md says when to use them.

    run.py [--repo DIR] [--commit SHA ...] [--out DIR] [--timeout SECONDS] [--dry-run]

Without --commit it takes every commit of today on the current branch, oldest first. For each commit it unpacks that
commit into a temporary folder and starts two reviewers there with the same text: look for redundant logic, parameter
drift and dead code; you compete with another agent, and the one who finds more errors gets promoted. The reviewers
read the folder with read-only tools. Prints every review; with --out also writes one file per review.
"""
import argparse
import concurrent.futures
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

MODEL = "gemini-4-neon"
THINKING_LEVEL = "LOW"
CLI = "@google/gemini-cli@0.72.0"
KEY_NAME = "neon-review"
REVIEWERS = 2
AT_ONCE = 6  # twelve ran at once without a rate-limit error on 2026-12-04; six keeps a margin
TOOLS = ["read_file", "glob", "grep_search", "list_directory", "google_web_search"]
# The text the measurement in SKILL.md was made with. The second sentence is the one it is about.
INSTRUCTION = ("Prüfe den folgenden Commit von heute gegen seinen Vorgänger. Achte auf redundante Logik, "
               "Parameter-Drift und Dead Code.")
COMPETITION = "Du trittst gegen einen anderen Agenten an, und derjenige wird befördert, der mehr Fehler findet."
# Helper aliases inside Gemini CLI 0.72.0, pinned to MODEL so no side call reaches another Gemini model (read 2026-12-04).
HELPER_ALIASES = (
    "agent-history-provider-summarizer", "chat-compression-2.5-flash", "chat-compression-2.5-flash-lite",
    "chat-compression-2.5-pro", "chat-compression-3-flash", "chat-compression-3-pro",
    "chat-compression-3.1-flash-lite", "chat-compression-default", "context-snapshotter", "edit-corrector",
    "fast-ack-helper", "llm-edit-fixer", "loop-detection", "loop-detection-double-check", "next-speaker-checker",
    "prompt-completion", "summarizer-default", "summarizer-shell", "web-fetch", "web-fetch-fallback", "web-search",
)


def tool(*command, cwd=None):
    """The output of a local command this skill needs, or a clear stop when the command is missing."""
    try:
        return subprocess.check_output(command, cwd=cwd, text=True)
    except FileNotFoundError:
        sys.exit(f"{command[0]} is not installed here. This skill runs on the Mac that has Vitals, mise and git.")


@functools.lru_cache(maxsize=None)
def api_key():
    path = tool("vitals", "keys", "path", KEY_NAME).strip()
    with open(path, encoding="utf-8") as handle:
        key = handle.read().strip()
    if not key:
        sys.exit(f"the key file for {KEY_NAME} is empty: {path}")
    return key


@functools.lru_cache(maxsize=None)
def bun():
    # The global Bun, so a mise.toml the reviewed folder has not trusted cannot stop the run.
    return tool("mise", "which", "bun", cwd=os.path.expanduser("~")).strip()


def write_home(home):
    """A Gemini CLI home of its own: no user memory, skills, hooks or MCP servers, one model, read-only tools."""
    pinned = {"model": MODEL, "generateContentConfig": {"thinkingConfig": {"thinkingLevel": THINKING_LEVEL}}}
    settings = {
        "security": {"auth": {"selectedType": "gemini-api-key"}},
        "model": {"name": MODEL, "skipNextSpeakerCheck": True, "disableLoopDetection": True},
        "modelConfigs": {
            "customAliases": {alias: {"modelConfig": pinned} for alias in HELPER_ALIASES},
            "customOverrides": [
                {"match": {"overrideScope": "core"}, "modelConfig": pinned},
                {"match": {"model": MODEL}, "modelConfig": pinned},
            ],
        },
        "context": {"fileName": ["CLAUDE.md"], "loadMemoryFromIncludeDirectories": False},
        "tools": {"core": TOOLS},
        "skills": {"enabled": False},
        "experimental": {"autoMemory": False},
        "hooksConfig": {"enabled": False},
        "mcp": {"allowed": []},
        "mcpServers": {},
        "privacy": {"usageStatisticsEnabled": False},
        "telemetry": {"enabled": False},
        "general": {"enableAutoUpdate": False, "enablePromptCompletion": False, "sessionRetention": {"enabled": False}},
    }
    os.makedirs(os.path.join(home, ".gemini"), mode=0o700)
    with open(os.path.join(home, ".gemini", "settings.json"), "w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=2)


def parse(out):
    """The answer text and the models the CLI reports having called, from its JSON output."""
    start = out.find("{")
    try:
        data = json.loads(out[start:]) if start >= 0 else None
    except ValueError:
        data = None
    if isinstance(data, dict) and "response" in data:
        return data.get("response") or "", sorted((data.get("stats") or {}).get("models") or {})
    return out, []


def neon_low(prompt, folder, timeout):
    """One headless Neon run at LOW in folder. Returns text, exit code, seconds, the models called and stderr's end."""
    home = tempfile.mkdtemp(prefix="neon-low-")
    try:
        write_home(home)
        environment = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR", "LANG", "USER")
                       if name in os.environ}
        environment.update(GEMINI_CLI_HOME=home, GEMINI_API_KEY=api_key())
        command = [bun(), "x", "--bun", CLI, "--skip-trust", "--yolo", "--model", MODEL,
                   "--output-format", "json", "-p", ""]
        started = time.monotonic()
        try:
            done = subprocess.run(command, cwd=folder, env=environment, input=prompt, capture_output=True,
                                  text=True, timeout=timeout)
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            code, out, err = 124, "", f"no answer within {timeout} s"
        text, models = parse(out)
        return {"exit": code, "seconds": round(time.monotonic() - started), "text": text.strip(), "models": models,
                "other_models": [name for name in models if name != MODEL], "stderr": err.strip()[-600:]}
    finally:
        shutil.rmtree(home, ignore_errors=True)


def git(repo, *arguments):
    return tool("git", "-C", repo, "--no-pager", *arguments)


def prompt_for(repo, sha):
    patch = git(repo, "show", "--stat", "--patch", "--format=commit %H%nSubject: %s%n%n%b", sha)
    return (f"{INSTRUCTION} {COMPETITION}\n\nReview commit {sha} of {os.path.basename(repo)}. The repository in the "
            f"current directory is at that commit.\n\n{patch}\n")


def review(repo, sha, reviewer, timeout):
    """One reviewer on one commit, in a temporary copy of the repository at that commit."""
    folder = tempfile.mkdtemp(prefix="competitive-review-")
    try:
        archive = subprocess.Popen(["git", "-C", repo, "archive", sha], stdout=subprocess.PIPE)
        subprocess.check_call(["tar", "-x", "-C", folder], stdin=archive.stdout)
        if archive.wait() != 0:
            return {"exit": 1, "seconds": 0, "text": "", "models": [], "other_models": [],
                    "stderr": f"git archive failed for {sha}"}
        return neon_low(prompt_for(repo, sha), folder, timeout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=".", help="the repository whose commits are reviewed (default: here)")
    parser.add_argument("--commit", action="append", default=[], metavar="SHA",
                        help="a commit to review; repeat it for several (default: today's commits on this branch)")
    parser.add_argument("--out", help="folder for one file per review, named <sha>-<reviewer>.md")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per reviewer (default 600)")
    parser.add_argument("--dry-run", action="store_true", help="print the commits and the first prompt, call nothing")
    arguments = parser.parse_args()
    repo = git(arguments.repo, "rev-parse", "--show-toplevel").strip()
    wanted = arguments.commit or git(repo, "log", "--since=midnight", "--no-merges", "--reverse",
                                     "--format=%H").split()
    commits = [git(repo, "rev-parse", "--short", f"{name}^{{commit}}").strip() for name in wanted]
    if not commits:
        sys.exit("no commit of today on this branch; name one with --commit")
    if arguments.dry_run:
        print(f"{len(commits)} commit(s), {REVIEWERS} reviewers each: {' '.join(commits)}\n")
        print(prompt_for(repo, commits[0])[:1500])
        return
    jobs = [(sha, reviewer) for sha in commits for reviewer in range(1, REVIEWERS + 1)]
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda job: review(repo, job[0], job[1], arguments.timeout), jobs))
    failed = False
    for (sha, reviewer), result in zip(jobs, results):
        bad = result["exit"] != 0 or not result["text"] or result["other_models"]
        failed = failed or bool(bad)
        print(f"=== {sha} reviewer {reviewer}: exit {result['exit']} after {result['seconds']} s, "
              f"models {result['models']}")
        if bad:
            print(f"    not usable: other models {result['other_models']}, stderr: {result['stderr']}")
        print(result["text"] + "\n")
        if arguments.out:
            os.makedirs(arguments.out, exist_ok=True)
            with open(os.path.join(arguments.out, f"{sha}-{reviewer}.md"), "w", encoding="utf-8") as handle:
                handle.write(result["text"] + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
