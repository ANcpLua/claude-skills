#!/usr/bin/env python3
"""Competing reviewers, two per commit by default, via `agy`: Gemini 4 Neon at thinking level LOW, or Helium at XHIGH with --model helium.
SKILL.md says when to use them.

    run.py [--repo DIR] [--commit SHA ...] [--model neon|helium] [--effort LEVEL]
           [--reviewers N] [--via sign-in|key] [--out DIR] [--timeout SECONDS] [--dry-run]

Without --commit it takes every commit of today on the current branch, oldest first. For each commit it unpacks that
commit into a temporary folder and starts the reviewers there with the same text: look for redundant logic, parameter
drift and dead code; you compete with another agent, and the one who finds more errors gets promoted. The reviewers
read the folder with read-only permissions. By default they run on agy's sign-in in the real HOME, under a project
agent that keeps GEMINI.md and MCP servers out, and each reviewer's conversation is deleted afterwards. --via key runs
them on the Gemini API key Vitals holds as neon-review, inside an isolated HOME. Prints every review; with --out also
writes one file per review.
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
import uuid

MODELS = {"neon": "gemini-4-neon", "helium": "gemini-helium"}
EFFORTS = ("low", "medium", "high", "xhigh")
USUAL_EFFORT = {"neon": "low", "helium": "xhigh"}  # SKILL.md, Which call when
KEY_NAME = "neon-review"
REVIEWERS = 2  # unless --reviewers says otherwise
AT_ONCE = 6  # twelve ran at once without a rate-limit error on 2026-12-04; six keeps a margin
DENY_RULES = ("write_file(*)", "command(*)", "mcp(*)", "read_url(*)", "execute_url(*)", "download_url(*)")
# The text the measurement in SKILL.md was made with. The second sentence is the one it is about.
INSTRUCTION = ("Prüfe den folgenden Commit von heute gegen seinen Vorgänger. Achte auf redundante Logik, "
               "Parameter-Drift und Dead Code.")
COMPETITION = "Du trittst gegen einen anderen Agenten an, und derjenige wird befördert, der mehr Fehler findet."
# The project agent the sign-in route runs as. Without inherited customizations agy 1.5.28 leaves out
# ~/.gemini/GEMINI.md, the commit's own GEMINI.md and AGENTS.md, MCP servers, subagents, slash commands and the hooks of
# hooks.json; the descriptions of the user's skills still reach the reviewer (measured 2026-12-11).
AGENT = "competitive-review"
AGENT_FILE = (f"---\nname: {AGENT}\n"
              "description: Read-only reviewer of one commit, started by the competitive-review skill.\n"
              "inheritCustomizations: false\ninheritMcp: false\n---\n")
APP_DATA = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli")


def tool(*command, cwd=None):
    """The output of a local command this skill needs, or a clear stop when the command is missing."""
    try:
        return subprocess.check_output(command, cwd=cwd, text=True)
    except FileNotFoundError:
        sys.exit(f"{command[0]} is not installed here. This skill runs on the Mac that has agy, git and, for the key, "
                 "Vitals.")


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
        sys.exit("agy is not installed here. This skill runs on the Mac that has agy and git.")
    return found


def require_sign_in():
    try:
        signed_in = subprocess.run([agy(), "login", "--status"], capture_output=True, timeout=60).returncode == 0
    except subprocess.TimeoutExpired:
        signed_in = False
    if not signed_in:
        sys.exit("agy is not signed in here. Sign in with `agy login`, or run the reviewers on the key with --via key.")


def write_settings(directory, folder, via):
    """`agy` settings for one reviewer: read-only permission rules, and the home folder closed, so that what goes to
    Google is the commit and nothing private. `allowNonWorkspaceAccess: false` alone doesn't close it: a reviewer read
    a file outside its folder. The deny rule stops that, also through a symbolic link, and beats a narrower allow rule
    (agy 1.6.2, 2026-12-22). The key route also selects the Gemini API key provider."""
    real_folder = os.path.realpath(folder)
    settings = {
        "allowNonWorkspaceAccess": False,
        "trustedWorkspaces": [real_folder],
        "toolPermission": "always-proceed",
        "permissions": {
            "allow": [f"read_file({real_folder})"],
            "deny": [*DENY_RULES, f"read_file({os.path.realpath(os.path.expanduser('~'))})"],
        },
    }
    if via == "key":
        settings = {"modelProvider": "gemini", **settings}
    os.makedirs(directory, mode=0o700, exist_ok=True)
    path = os.path.join(directory, "settings.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=2)
    os.chmod(path, 0o600)
    return path


def write_agent(folder):
    """The project agent in the unpacked commit. `git archive` keeps symbolic links, so a link in its path is replaced
    by a folder of the copy instead of being followed out of it."""
    path = folder
    for part in (".agents", "agents"):
        path = os.path.join(path, part)
        if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
            os.unlink(path)
        os.makedirs(path, exist_ok=True)
    path = os.path.join(path, f"{AGENT}.md")
    if os.path.lexists(path):
        os.unlink(path)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(AGENT_FILE)


def quiet_hooks(scratch):
    """Environment that keeps the hooks of ~/.gemini/config/hooks.json away from a reviewer, should agy run them.

    interoception switches itself off when its configuration folder holds a file `off` (tested 2026-12-22). agent-mail
    has no switch: an empty registry of its own and a Neon check that gives no answer make it neither register the
    reviewer nor tell it an address (mail.py, enforce_agy_neon; measured 2026-12-11 on agy 1.5.28 without the project
    agent, where the hooks run).
    """
    nerves, mail = os.path.join(scratch, "interoception"), os.path.join(scratch, "agent-mail")
    for folder in (nerves, mail):
        os.makedirs(folder, mode=0o700)
    open(os.path.join(nerves, "off"), "w").close()
    return {"INTEROCEPTION_CONFIG": nerves, "INTEROCEPTION_HOME": nerves, "AGENT_MAIL_STATE": mail,
            "AGENT_MAIL_NEON_CHECK_CMD": "/usr/bin/false"}


def forget(conversation):
    """Delete a reviewer's conversation from agy's history, so /resume lists only Alexander's own. Returns what went
    wrong, or "". `agy conversations clean` leaves the conversation's brain folder, its transcripts, behind (agy 1.5.28,
    2026-12-11), so that goes too."""
    try:
        conversation = str(uuid.UUID(conversation))
    except ValueError:
        return f"agy named no conversation ID that could be deleted: {conversation!r}"
    try:
        done = subprocess.run([agy(), "conversations", "clean", "--yes", conversation], capture_output=True,
                              text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return f"agy conversations clean {conversation} gave no answer within 120 s"
    if done.returncode != 0:
        return f"agy conversations clean {conversation}: {(done.stderr or done.stdout).strip()[-300:]}"
    shutil.rmtree(os.path.join(APP_DATA, "brain", conversation), ignore_errors=True)
    return ""


def parse(out):
    """The answer text, reported model(s), terminal status, error and conversation ID from `agy --output-format
    stream-json`."""
    found = {"text": "", "models": [], "status": "", "error": "", "conversation": ""}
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
        if isinstance(data.get("conversation_id"), str) and not found["conversation"]:
            found["conversation"] = data["conversation_id"]
        event = data.get("event")
        if event == "init":
            model = (data.get("init") or {}).get("model")
            if isinstance(model, str) and model and model not in found["models"]:
                found["models"].append(model)
        elif event == "result":
            result = data.get("result") or {}
            found.update(text=result.get("response") or "", status=result.get("status") or "",
                         error=result.get("error") or "")
    if not saw_json:
        found["text"] = out
    found["models"].sort()
    return found


def run_reviewer(prompt, folder, timeout, via, model, effort):
    """One headless run of model at effort via `agy` in folder. Returns status, text, seconds, models, stderr tail and,
    on the sign-in route, what went wrong deleting its conversation."""
    scratch = tempfile.mkdtemp(prefix="reviewer-")
    try:
        # Keep only minimal environment vars; calling CLAUDE* and ANTIGRAVITY* handles stay out.
        environment = {name: os.environ[name] for name in ("PATH", "TMPDIR", "LANG", "USER") if name in os.environ}
        command = [agy()]
        if via == "key":
            # The scratch folder is HOME: no sign-in, user GEMINI.md, skills, hooks, MCP servers or /resume history.
            settings_path = write_settings(os.path.join(scratch, ".gemini", "antigravity-cli"), folder, via)
            environment.update(HOME=scratch, GEMINI_API_KEY=api_key())
        else:
            # The real HOME: agy keeps its sign-in in the macOS Keychain, and in another HOME a token refresh made
            # macOS show "Keychain Not Found" on Alexander's screen (2026-12-11).
            settings_path = write_settings(scratch, folder, via)
            write_agent(folder)
            environment.update(HOME=os.path.expanduser("~"), **quiet_hooks(scratch))
            command += ["--agent", AGENT]
        command += ["--model", model, "--effort", effort, "--disable-slash-commands", "--settings",
                    settings_path, "--input-format", "stream-json", "--output-format", "stream-json"]
        payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        started = time.monotonic()
        try:
            done = subprocess.run(command, cwd=folder, env=environment, input=payload, capture_output=True,
                                  text=True, timeout=timeout)
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired as expired:
            code, out, err = 124, (expired.stdout or b"").decode("utf-8", "replace"), f"no answer within {timeout} s"
        found = parse(out)
        if found["error"] and found["error"] not in err:
            err = f"{err}\n{found['error']}".strip()
        seconds = round(time.monotonic() - started)
        # A run that ended before agy named its conversation can still have left one:
        # `agy conversations clean --agent competitive-review --dry-run` (agy 1.6.7+; `--yes` deletes, and a shorter
        # positive `--older-than` overrides the 10-minute default idle guard).
        cleanup = forget(found["conversation"]) if via == "sign-in" and found["conversation"] else ""
        return {"exit": code, "status": found["status"], "seconds": seconds, "text": found["text"].strip(),
                "models": found["models"], "other_models": [name for name in found["models"] if name != model],
                "stderr": err.strip()[-600:], "conversation": found["conversation"], "cleanup": cleanup}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def git(repo, *arguments):
    return tool("git", "-C", repo, "--no-pager", *arguments)


def prompt_for(repo, sha):
    patch = git(repo, "show", "-m", "--first-parent", "--no-color", "--no-ext-diff", "--no-textconv",
                "--stat", "--patch", "--format=commit %H%nSubject: %s%n%n%b", sha)
    return (f"{INSTRUCTION} {COMPETITION}\n\nReview commit {sha} of {os.path.basename(repo)}. The repository in the "
            f"current directory is at that commit.\n\n{patch}\n")


def review(repo, sha, timeout, via, model, effort):
    """One reviewer on one commit, in a temporary copy of the repository at that commit."""
    folder = tempfile.mkdtemp(prefix="competitive-review-")
    try:
        archive = subprocess.Popen(["git", "-C", repo, "archive", sha], stdout=subprocess.PIPE)
        subprocess.check_call(["tar", "-x", "-C", folder], stdin=archive.stdout)
        if archive.wait() != 0:
            return {"exit": 1, "status": "ERROR", "seconds": 0, "text": "", "models": [], "other_models": [],
                    "stderr": f"git archive failed for {sha}", "conversation": "", "cleanup": ""}
        return run_reviewer(prompt_for(repo, sha), folder, timeout, via, model, effort)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=".", help="the repository whose commits are reviewed (default: here)")
    parser.add_argument("--commit", action="append", default=[], metavar="SHA",
                        help="a commit to review; repeat it for several (default: today's commits on this branch)")
    parser.add_argument("--model", choices=tuple(MODELS), default="neon",
                        help="who reviews (default neon)")
    parser.add_argument("--effort", choices=EFFORTS,
                        help="thinking level (default low for neon, xhigh for helium)")
    parser.add_argument("--reviewers", type=int, choices=(1, 2, 3, 4), default=REVIEWERS,
                        help=f"how many read each commit (default {REVIEWERS})")
    parser.add_argument("--via", choices=("sign-in", "key"), default="sign-in",
                        help=f"agy's sign-in (default) or the Gemini API key Vitals holds as {KEY_NAME}")
    parser.add_argument("--out", help="folder for one file per review, named <sha>-<reviewer>.md")
    parser.add_argument("--timeout", type=int, default=1200,
                        help="seconds per reviewer (default 1200; Neon XHIGH took up to 612)")
    parser.add_argument("--dry-run", action="store_true", help="print the commits and the first prompt, call nothing")
    arguments = parser.parse_args()
    effort = arguments.effort or USUAL_EFFORT[arguments.model]
    repo = git(arguments.repo, "rev-parse", "--show-toplevel").strip()
    wanted = arguments.commit or git(repo, "log", "--since=midnight", "--no-merges", "--reverse",
                                     "--format=%H").split()
    commits = [git(repo, "rev-parse", "--short", f"{name}^{{commit}}").strip() for name in wanted]
    if not commits:
        sys.exit("no commit of today on this branch; name one with --commit")
    if arguments.dry_run:
        print(f"{len(commits)} commit(s), {arguments.reviewers} {arguments.model} reviewer(s) each at {effort} via "
              f"{arguments.via}: {' '.join(commits)}\n")
        print(prompt_for(repo, commits[0])[:1500])
        return
    if arguments.via == "key":
        api_key()
    else:
        require_sign_in()
    jobs = [(sha, reviewer) for sha in commits for reviewer in range(1, arguments.reviewers + 1)]
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda job: review(repo, job[0], arguments.timeout, arguments.via,
                                                  MODELS[arguments.model], effort), jobs))
    failed = False
    for (sha, reviewer), result in zip(jobs, results):
        bad = (result["exit"] != 0 or result["status"] != "SUCCESS" or not result["text"]
               or result["other_models"] or not result["models"])
        failed = failed or bool(bad) or bool(result["cleanup"])
        deleted = (f", conversation {result['conversation']} deleted"
                   if arguments.via == "sign-in" and result["conversation"] and not result["cleanup"] else "")
        print(f"=== {sha} reviewer {reviewer} via {arguments.via}: exit {result['exit']} after {result['seconds']} s, "
              f"models {result['models']}{deleted}")
        if bad:
            print(f"    not usable: status {result['status']!r}, other models {result['other_models']}, "
                  f"stderr: {result['stderr']}")
        if result["cleanup"]:
            print(f"    conversation {result['conversation']} is still in agy's history: {result['cleanup']}")
        print(result["text"] + "\n")
        if arguments.out:
            os.makedirs(arguments.out, exist_ok=True)
            with open(os.path.join(arguments.out, f"{sha}-{reviewer}.md"), "w", encoding="utf-8") as handle:
                handle.write(result["text"] + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
