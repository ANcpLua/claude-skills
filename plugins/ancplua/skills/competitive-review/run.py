#!/usr/bin/env python3
"""Two competing reviewers per commit on Gemini 4 Neon at thinking level LOW via `agy`. SKILL.md says when to use them.

    run.py [--repo DIR] [--commit SHA ...] [--out DIR] [--timeout SECONDS] [--dry-run]

Without --commit it takes every commit of today on the current branch, oldest first. For each commit it unpacks that
commit into a temporary folder and starts two reviewers there with the same text: look for redundant logic, parameter
drift and dead code; you compete with another agent, and the one who finds more errors gets promoted. The reviewers
read the folder with read-only permissions inside an isolated `HOME`. Prints every review; with --out also writes one
file per review.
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
THINKING_LEVEL = "low"
KEY_NAME = "neon-review"
REVIEWERS = 2
AT_ONCE = 6  # twelve ran at once without a rate-limit error on 2026-12-04; six keeps a margin
DENY_RULES = ("write_file(*)", "command(*)", "mcp(*)", "execute_url(*)", "download_url(*)")
# The text the measurement in SKILL.md was made with. The second sentence is the one it is about.
INSTRUCTION = ("Prüfe den folgenden Commit von heute gegen seinen Vorgänger. Achte auf redundante Logik, "
               "Parameter-Drift und Dead Code.")
COMPETITION = "Du trittst gegen einen anderen Agenten an, und derjenige wird befördert, der mehr Fehler findet."


def tool(*command, cwd=None):
    """The output of a local command this skill needs, or a clear stop when the command is missing."""
    try:
        return subprocess.check_output(command, cwd=cwd, text=True)
    except FileNotFoundError:
        sys.exit(f"{command[0]} is not installed here. This skill runs on the Mac that has agy, Vitals and git.")


@functools.lru_cache(maxsize=None)
def api_key():
    path = tool("vitals", "keys", "path", KEY_NAME).strip()
    with open(path, encoding="utf-8") as handle:
        key = handle.read().strip()
    if not key:
        sys.exit(f"the key file for {KEY_NAME} is empty: {path}")
    return key


@functools.lru_cache(maxsize=None)
def agy():
    found = shutil.which("agy")
    if not found:
        sys.exit("agy is not installed here. This skill runs on the Mac that has agy, Vitals and git.")
    return found


def write_settings(home, folder):
    """Isolated `agy` settings: Gemini API key provider, no non-workspace access, read-only permission rules."""
    real_folder = os.path.realpath(folder)
    settings = {
        "modelProvider": "gemini",
        "allowNonWorkspaceAccess": False,
        "trustedWorkspaces": [real_folder],
        "toolPermission": "always-proceed",
        "permissions": {
            "allow": [f"read_file({real_folder})"],
            "deny": list(DENY_RULES),
        },
    }
    config_dir = os.path.join(home, ".gemini", "antigravity-cli")
    os.makedirs(config_dir, mode=0o700, exist_ok=True)
    path = os.path.join(config_dir, "settings.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=2)
    os.chmod(path, 0o600)
    return path


def parse(out):
    """The answer text, reported model(s), terminal status and error from `agy --output-format stream-json`."""
    models = []
    text = ""
    status = ""
    error = ""
    saw_json = False
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        saw_json = True
        event = data.get("event")
        if event == "init":
            model = (data.get("init") or {}).get("model")
            if isinstance(model, str) and model and model not in models:
                models.append(model)
        elif event == "result":
            result = data.get("result") or {}
            text = result.get("response") or ""
            status = result.get("status") or ""
            error = result.get("error") or ""
    if not saw_json:
        return out, [], "", ""
    return text, sorted(models), status, error


def neon_low(prompt, folder, timeout):
    """One headless Neon run at LOW via `agy` in folder. Returns status, text, seconds, models and stderr tail."""
    home = tempfile.mkdtemp(prefix="neon-low-")
    try:
        settings_path = write_settings(home, folder)
        # Keep only minimal environment vars; calling CLAUDE* and ANTIGRAVITY* handles stay out.
        environment = {name: os.environ[name] for name in ("PATH", "TMPDIR", "LANG", "USER")
                       if name in os.environ}
        environment.update(HOME=home, GEMINI_API_KEY=api_key())
        command = [agy(), "--model", MODEL, "--effort", THINKING_LEVEL, "--disable-slash-commands",
                   "--settings", settings_path, "--input-format", "stream-json", "--output-format", "stream-json"]
        payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        started = time.monotonic()
        try:
            done = subprocess.run(command, cwd=folder, env=environment, input=payload, capture_output=True,
                                  text=True, timeout=timeout)
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            code, out, err = 124, "", f"no answer within {timeout} s"
        text, models, status, error = parse(out)
        if error and error not in err:
            err = f"{err}\n{error}".strip()
        return {"exit": code, "status": status, "seconds": round(time.monotonic() - started), "text": text.strip(),
                "models": models, "other_models": [name for name in models if name != MODEL],
                "stderr": err.strip()[-600:]}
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
            return {"exit": 1, "status": "ERROR", "seconds": 0, "text": "", "models": [], "other_models": [],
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
        bad = (result["exit"] != 0 or result["status"] != "SUCCESS" or not result["text"]
               or result["other_models"] or not result["models"])
        failed = failed or bool(bad)
        print(f"=== {sha} reviewer {reviewer}: exit {result['exit']} after {result['seconds']} s, "
              f"models {result['models']}")
        if bad:
            print(f"    not usable: status {result['status']!r}, other models {result['other_models']}, "
                  f"stderr: {result['stderr']}")
        print(result["text"] + "\n")
        if arguments.out:
            os.makedirs(arguments.out, exist_ok=True)
            with open(os.path.join(arguments.out, f"{sha}-{reviewer}.md"), "w", encoding="utf-8") as handle:
                handle.write(result["text"] + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
