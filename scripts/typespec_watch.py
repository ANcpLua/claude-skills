#!/usr/bin/env python3
"""Watch TypeSpec releases for the nami-typespec skill, without an alarm nobody can resolve.

The skill describes TypeSpec as ANcpLua/nami uses it, so it follows the version nami pins. Three versions
are compared: the one the skill was checked with (its scripts/package.json), the one nami pins
(contracts/package.json of a checkout) and npm's `latest`.

- nami pins another version than the skill: nami has moved. Every probe runs with nami's version. When all
  pass, the three mechanical edits are made (pins, lockfile, the version line in SKILL.md), the verifier runs
  again and the branch typespec/<version> is pushed; the tracking issue links the pull request to open. When
  a probe fails, the issue lists the failures and the branch is not pushed.
- else npm has a newer release: a preview. The probes run with it and the issue shows what the release will
  change. Nobody can act on the skill before nami takes the release, so this is information, not a failure.
- else nothing differs. An open issue for the current version moves on to its last step.

The issue carries the order of the three steps: nami, the skill, the copy in Gemini Web. The run exits 0 in
every case above and non-zero only when the watch itself breaks.

What in a release concerns nami, and what is noise, is answered in two ways. A probe pins behaviour nami
relies on today, so a failing probe concerns nami by construction, and the issue names the nami file the
reference gives beside it. For everything else the issue quotes the release notes of the packages nami
installs and marks each entry that names something found in nami's contract sources. That mark is a pointer
for reading, not a verdict; whether nami adopts a new feature is decided in nami.

    python3 scripts/typespec_watch.py --nami <checkout of ANcpLua/nami>
    python3 scripts/typespec_watch.py --nami <checkout> --version 1.20.0-dev.0   # preview one version by hand
    python3 scripts/typespec_watch.py --nami <checkout> --dry-run                 # print, write nothing

Needs bun and gh on PATH, and GH_TOKEN with contents: write and issues: write (the workflow's own token).
A pull request opened with that token would not start the Verify workflow, which is why the run pushes a
branch and leaves opening the pull request to whoever follows the issue's link.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "ancplua" / "skills" / "nami-typespec"
PACKAGE = SKILL / "scripts" / "package.json"
LABEL = "typespec-watch"
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "ANcpLua/claude-skills")
VERSION_LINE = re.compile(r"(checked with TypeSpec `)([^`]+)(`)")


def skill_pin(package: Path = PACKAGE) -> str:
    return json.loads(package.read_text(encoding="utf-8"))["dependencies"]["@typespec/compiler"]


def nami_pin(nami: Path) -> str:
    package = json.loads((nami / "contracts" / "package.json").read_text(encoding="utf-8"))
    return {**package.get("dependencies", {}), **package.get("devDependencies", {})}["@typespec/compiler"].lstrip("^~")


def npm_latest() -> str:
    request = urllib.request.Request("https://registry.npmjs.org/@typespec/compiler/latest", headers={"User-Agent": "claude-skills-typespec-watch"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)["version"]


def order(version: str) -> tuple:
    """Sort key: 1.20.0 is newer than 1.20.0-dev.3, which is newer than 1.19.0."""
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    return (numbers, 0, ()) if pre else (numbers, 1, ())


def newer(candidate: str, than: str) -> bool:
    return order(candidate) > order(than)


def decide(skill: str, nami: str, npm: str) -> tuple[str, str]:
    """What this run does and for which version: ("sync", nami's), ("preview", npm's) or ("idle", the skill's)."""
    if nami != skill:
        return "sync", nami
    if newer(npm, skill):
        return "preview", npm
    return "idle", skill


def failures(output: str) -> list[str]:
    return [line for line in output.splitlines() if line.startswith("FAIL")]


def bump(skill: Path, old: str, new: str, install: bool = True) -> list[Path]:
    """The three mechanical edits of an upgrade. Packages that share the compiler's version move with it."""
    package_path = skill / "scripts" / "package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["dependencies"] = {name: new if pin == old else pin for name, pin in package["dependencies"].items()}
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    skill_md = skill / "SKILL.md"
    text, count = VERSION_LINE.subn(rf"\g<1>{new}\g<3>", skill_md.read_text(encoding="utf-8"))
    if count != 1:
        raise SystemExit(f"SKILL.md has {count} 'checked with TypeSpec' lines; expected one")
    skill_md.write_text(text, encoding="utf-8")
    if install:
        subprocess.run(["bun", "install"], cwd=skill / "scripts", check=True, capture_output=True, text=True)
        shutil.rmtree(skill / "scripts" / "node_modules", ignore_errors=True)
    return [package_path, skill / "scripts" / "bun.lock", skill_md]


NAMI_ROOTS = ("contracts/", "docs/", "eng/", "internal/", "src/")
CORPUS_SUFFIXES = {".tsp", ".ts", ".mjs", ".yaml"}
CORPUS_SKIP = {"node_modules", "dist", "generated", "json-schema", "openapi"}
FENCED = re.compile(r"(```|~~~).*?(```|~~~)", re.DOTALL)


def nami_places(reference: str, probe: str) -> list[str]:
    """The nami paths a reference names in the text that leads up to one probe (its "In nami" lines)."""
    marker = re.search(rf"<!--\s*probe:\s*{re.escape(probe)}\b", reference)
    if not marker:
        return []
    before = reference[: marker.start()]
    start = max(before.rfind("\n## "), before.rfind("-->"))  # back to the section heading or the probe before
    spans = re.findall(r"`([^`\n]+)`", FENCED.sub("", before[max(start, 0):]))
    return list(dict.fromkeys(span for span in spans if span.startswith(NAMI_ROOTS) and not re.search(r"[<>*{}\s]", span)))


def nami_packages(nami: Path) -> set[str]:
    package = json.loads((nami / "contracts" / "package.json").read_text(encoding="utf-8"))
    return {name for name in {**package.get("dependencies", {}), **package.get("devDependencies", {})} if name.startswith("@typespec/")}


def contract_corpus(nami: Path) -> str:
    """The hand-written sources of nami's contract: what a release note has to name to be marked."""
    texts = []
    for path in sorted((nami / "contracts").rglob("*")):
        if path.is_file() and path.suffix in CORPUS_SUFFIXES and not set(path.relative_to(nami).parts) & CORPUS_SKIP:
            texts.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(texts)


def distinctive_names(entry: str) -> list[str]:
    """Names in the inline code of one release-note entry that are specific enough to search for: a decorator,
    a camelCase or dotted identifier, a hyphenated option or diagnostic code. Plain words such as `default` are
    left out, because they occur everywhere."""
    found = []
    for span in re.findall(r"`([^`\n]+)`", FENCED.sub("", entry)):
        for part in re.split(r"[\s(),]+", span):
            part = part.strip(".;:\"'")
            if len(part) >= 5 and (part.startswith("@") or re.search(r"[a-z][A-Z]", part) or "-" in part.strip("-")):
                found.append(part)
    return list(dict.fromkeys(found))


def named_in(name: str, corpus: str) -> bool:
    if name.startswith("@"):
        return re.search(re.escape(name) + r"\b", corpus) is not None
    pieces = [name] + [piece for piece in name.split(".") if len(piece) >= 5]
    return any(re.search(r"(?<![\w-])" + re.escape(piece) + r"(?![\w-])", corpus) for piece in pieces)


def notes_for_nami(notes: str, packages: set[str], corpus: str) -> str:
    """The release notes cut down to the packages nami installs, each entry reduced to its first line and marked
    when it names something nami's contract sources contain."""
    lines, left_out = [], []
    for section in re.split(r"^## ", notes, flags=re.MULTILINE)[1:]:
        package, _, body = section.partition("\n")
        package = package.strip()
        entries = re.split(r"^- ", body, flags=re.MULTILINE)[1:]
        if package not in packages:
            left_out.append(f"`{package}`")
            continue
        if not entries:
            continue
        lines.append(f"**{package}**")
        lines.append("")
        for entry in entries:
            # A pull request is named by number alone: a link or `owner/repo#N` here would show up on that pull request.
            first = re.sub(r"\[#(\d+)\]\([^)]*\)", r"(pull request \1)", entry.strip().split("\n")[0])
            first = first if len(first) <= 260 else first[:257] + "..."
            hits = [name for name in distinctive_names(entry) if named_in(name, corpus)]
            lines.append(f"- ● {first} *nami names {', '.join(f'`{hit}`' for hit in hits[:4])}*" if hits else f"- {first}")
        lines.append("")
    if left_out:
        lines.append(f"Left out, because nami does not install them: {', '.join(left_out)}.")
    return "\n".join(lines).strip()


def release_notes(version: str) -> str | None:
    """The notes of a stable release of microsoft/typespec; None for a version that has no release, such as a dev build."""
    done = run(["gh", "api", f"repos/microsoft/typespec/releases/tags/typespec-stable@{version}", "--jq", ".body"])
    return done.stdout if done.returncode == 0 and done.stdout.strip() else None


def notes_text(version: str, nami: Path) -> str:
    notes = release_notes(version)
    if notes is None:
        return f"`{version}` has no release notes yet (no `typespec-stable@{version}` release in `microsoft/typespec`)."
    return notes_for_nami(notes, nami_packages(nami), contract_corpus(nami))


def issue_title(version: str) -> str:
    return f"nami-typespec: TypeSpec {version}"


def issue_body(version: str, skill: str, nami: str, npm: str, probes: str, second_step: str, notes: str = "") -> str:
    """The issue text. It holds nothing that changes from run to run, so an unchanged state edits nothing."""
    tick = lambda done: "x" if done else " "  # noqa: E731
    notes_section = [] if not notes else [
        "### Release notes, for the packages nami installs",
        "",
        "● marks an entry that names something found in nami's contract sources. It is a pointer for reading, not a "
        "verdict: an entry can matter without sharing a name. Whether nami adopts a new feature is decided in nami "
        "and recorded in its `docs/typespec.md`.",
        "",
        notes,
        "",
    ]
    return "\n".join([
        f"The `nami-typespec` skill was checked with TypeSpec `{skill}`. nami pins `{nami}`. npm's `latest` is `{npm}`.",
        "",
        f"### Probes on {version}",
        "",
        "A probe pins behaviour nami relies on today, so a failing one concerns nami by construction.",
        "",
        probes,
        "",
        *notes_section,
        "### Order",
        "",
        f"- [{tick(nami == version)}] 1. nami pins `{version}` (a Renovate pull request or `mise run typespec:update` in `ANcpLua/nami`)",
        f"- [{tick(skill == version)}] 2. the skill is checked with `{version}`: {second_step}",
        "- [ ] 3. the copy in Gemini Web is replaced (`gemini-web-skill-sync` on the Mac). Tick this by hand and close the issue.",
        "",
        "Written by `scripts/typespec_watch.py`; `plugins/ancplua/skills/nami-typespec/references/when-typespec-moves.md` has the procedure.",
    ])


def probes_text(ok: bool, output: str) -> str:
    failed = failures(output)
    total = re.search(r"TypeSpec \S+: (\d+) probes", output)
    count = total[1] if total else "the"
    if ok:
        return f"All {count} probes pass."
    if not failed:
        return "The verifier could not run:\n\n```text\n" + output.strip()[-1500:] + "\n```"
    shown = []
    for line in failed[:30]:
        shown.append(line[:400])
        located = re.match(r"FAIL\s+(\S+\.md) probe (\S+):", line)
        reference = SKILL / "references" / located[1] if located else None
        if reference is not None and reference.is_file():
            places = nami_places(reference.read_text(encoding="utf-8"), located[2])
            if places:
                shown.append("      in nami: " + ", ".join(places))
    body = "\n".join(shown)
    return f"{len(failed)} problem(s) among {count} probes. Each names the statement beside it in the references:\n\n```text\n{body}\n```"


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, **kwargs)


def verify(*arguments: str) -> tuple[bool, str]:
    done = run([sys.executable, str(SKILL / "scripts" / "verify.py"), *arguments], cwd=ROOT)
    return done.returncode == 0, done.stdout + done.stderr


def upsert_issue(title: str, body: str, dry_run: bool) -> None:
    if dry_run:
        print(f"--- issue: {title}\n{body}\n---")
        return
    run(["gh", "label", "create", LABEL, "--repo", REPOSITORY, "--color", "1D76DB", "--description", "A TypeSpec release and the nami-typespec skill"])
    listed = run(["gh", "issue", "list", "--repo", REPOSITORY, "--state", "open", "--label", LABEL, "--json", "number,title,body"])
    if listed.returncode != 0:
        raise SystemExit(f"gh issue list failed: {listed.stderr.strip()}")
    existing = next((issue for issue in json.loads(listed.stdout) if issue["title"] == title), None)
    if existing is None:
        made = run(["gh", "issue", "create", "--repo", REPOSITORY, "--title", title, "--label", LABEL, "--body", body])
        if made.returncode != 0:
            raise SystemExit(f"gh issue create failed: {made.stderr.strip()}")
        print(f"opened {made.stdout.strip()}")
    elif existing["body"].strip() != body.strip():
        edited = run(["gh", "issue", "edit", str(existing["number"]), "--repo", REPOSITORY, "--body", body])
        if edited.returncode != 0:
            raise SystemExit(f"gh issue edit failed: {edited.stderr.strip()}")
        print(f"updated issue {existing['number']}")
    else:
        print(f"issue {existing['number']} is up to date")


def open_issue_exists(title: str) -> bool:
    listed = run(["gh", "issue", "list", "--repo", REPOSITORY, "--state", "open", "--label", LABEL, "--json", "title"])
    return listed.returncode == 0 and any(issue["title"] == title for issue in json.loads(listed.stdout))


def push_branch(version: str, files: list[Path], old: str) -> str:
    branch = f"typespec/{version}"
    git = lambda *arguments: subprocess.run(["git", *arguments], cwd=ROOT, check=True, capture_output=True, text=True)  # noqa: E731
    git("checkout", "-B", branch)
    git("add", *[str(path.relative_to(ROOT)) for path in files])
    git("-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-m",
        f"nami-typespec: checked with TypeSpec {version}\n\nnami pins {version}; every probe passes on it. The pins in scripts/package.json, the lockfile and the\nversion line in SKILL.md move from {old} to {version}. Made by scripts/typespec_watch.py.")
    git("push", "--force", "origin", f"HEAD:refs/heads/{branch}")
    return branch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--nami", type=Path, required=True, help="a checkout of ANcpLua/nami")
    parser.add_argument("--version", help="preview this version instead of npm's latest")
    parser.add_argument("--dry-run", action="store_true", help="print the issue text; change no file, issue or branch")
    args = parser.parse_args()

    skill, nami = skill_pin(), nami_pin(args.nami)
    npm = npm_latest()
    action, version = decide(skill, nami, npm)
    if args.version and action != "sync":
        action, version = "preview", args.version
    print(f"skill {skill}, nami {nami}, npm latest {npm}: {action} {version}")

    if action == "preview":
        ok, output = verify("--typespec", version)
        if skill == version:  # a preview asked for by hand of the version everything already agrees on
            second = "done"
        else:
            second = "waits for step 1" + ("; every probe already passes, so three mechanical edits will do" if ok else "; the statements beside the failing probes will need a correction")
        upsert_issue(issue_title(version), issue_body(version, skill, nami, npm, probes_text(ok, output), second, notes_text(version, args.nami)), args.dry_run)
        return 0

    if action == "sync":
        ok, output = verify("--typespec", version, "--nami", str(args.nami))
        if not ok:
            second = "correct the statements beside the failing probes, raise the pin and open a pull request, as `when-typespec-moves.md` describes"
            upsert_issue(issue_title(version), issue_body(version, skill, nami, npm, probes_text(ok, output), second, notes_text(version, args.nami)), args.dry_run)
            return 0
        if args.dry_run:
            second = f"the branch `typespec/{version}` would be pushed"
        else:
            files = bump(SKILL, skill, version)
            again, again_output = verify("--nami", str(args.nami))
            checked = run([sys.executable, str(ROOT / "scripts" / "check_skills.py")], cwd=ROOT)
            if not again or checked.returncode != 0:
                raise SystemExit(f"the bumped skill does not verify:\n{again_output[-1500:]}\n{checked.stdout[-500:]}")
            branch = push_branch(version, files, skill)
            second = f"the branch `{branch}` holds the three edits and verifies. Open the pull request: https://github.com/{REPOSITORY}/compare/main...{branch}?expand=1"
        upsert_issue(issue_title(version), issue_body(version, skill, nami, npm, probes_text(ok, output), second, notes_text(version, args.nami)), args.dry_run)
        return 0

    # Idle: an issue for the version everything now agrees on has reached its last step.
    title = issue_title(version)
    if not args.dry_run and open_issue_exists(title):
        upsert_issue(title, issue_body(version, skill, nami, npm, "The skill's pull request is merged; CI ran the probes on it.", "done"), False)
    else:
        print("nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
