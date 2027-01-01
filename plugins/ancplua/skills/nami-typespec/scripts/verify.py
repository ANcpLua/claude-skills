#!/usr/bin/env python3
"""Prove this skill against a TypeSpec release: compile every probe in its Markdown files and check its shape.

A probe is an HTML comment followed by the fenced code blocks it names:

    <!-- probe: optional-or-nullable | expect: ok -->
    <!-- probe: needs-flag | expect: error auto-decorator-disabled -->
    <!-- probe: with-library | files: main.tsp, lib.mts, tspconfig.yaml | expect: ok -->
    <!-- probe: emitted | emit: @typespec/openapi3 | expect: ok
         | json: @typespec/openapi3/openapi.json#/components/schemas/Row/properties/x/default == 5 -->
    <!-- probe: api | files: main.tsp, check.mjs | expect: run -->

`expect: ok` allows no diagnostic at all; `error` and `warning` name the exact set of codes the compile reports;
`run` executes check.mjs with bun and wants exit code 0. `json:` reads a file the emitter wrote, by JSON
pointer; `== absent` wants the pointer to lead nowhere. A comment may span lines, one clause per line.

    python3 scripts/verify.py                      # the TypeSpec version pinned in scripts/package.json
    python3 scripts/verify.py --typespec 1.20.0    # a newer release, before raising the pin
    python3 scripts/verify.py --nami ../nami       # also: every nami path, task and script the skill names exists
    python3 scripts/verify.py --only auto-dec      # probes whose name contains the text

Needs bun on PATH and, for the install, network access to the npm registry.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
DOCS = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
PROBE = re.compile(r"^<!--\s*probe:\s*(?P<body>.+?)\s*-->\s*$")
FENCE = re.compile(r"^```(?P<lang>[\w-]*)\s*$")
CHECKED_WITH = re.compile(r"checked with TypeSpec `([^`]+)`", re.IGNORECASE)
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
# Roots of the nami repository; a code span that starts with one of them names a path there.
NAMI_ROOTS = ("contracts/", "docs/", "eng/", "internal/", "src/", "mise.toml")
SKILL_BYTES = 24_000  # agy cuts an instruction file past 24,000 bytes (editing-instructions, read 2026-12-06)
SKILL_LINES = 500  # Agent Skills guidance for the SKILL.md body
CONTENTS_FROM = 100  # a reference longer than this starts with a table of contents (Anthropic's authoring guide)


def fail(problems: list[str], text: str) -> None:
    problems.append(text)
    print(f"FAIL  {text}")


def parse_probes(doc: Path, problems: list[str]) -> list[dict]:
    """The probes of one Markdown file: clauses of the comment plus the code blocks that follow it."""
    lines = doc.read_text(encoding="utf-8").splitlines()
    probes = []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line.startswith("<!-- probe:"):
            while "-->" not in line and index < len(lines):  # a long comment continues on the next lines
                line += " " + lines[index].strip()
                index += 1
        match = PROBE.match(line)
        if not match:
            continue
        clauses: dict[str, list[str]] = {}
        parts = [part.strip() for part in match["body"].split(" | ")]
        clauses["name"] = [parts[0]]
        for part in parts[1:]:
            key, _, value = part.partition(":")
            clauses.setdefault(key.strip(), []).append(value.strip())
        names = [name.strip() for name in clauses.get("files", ["main.tsp"])[0].split(",")]
        files = {}
        for name in names:
            while index < len(lines) and not lines[index].strip():
                index += 1
            if index >= len(lines) or not FENCE.match(lines[index]):
                fail(problems, f"{doc.name}: probe {parts[0]} has no code block for {name}")
                break
            index += 1
            start = index
            while index < len(lines) and lines[index].strip() != "```":
                index += 1
            files[name] = "\n".join(lines[start:index]) + "\n"
            index += 1
        probes.append({"doc": doc.name, "clauses": clauses, "files": files})
    return probes


def install(version: str | None, work: Path) -> Path:
    """Install the pinned packages, or the same packages at another compiler version, and return node_modules."""
    package = json.loads((SCRIPTS / "package.json").read_text(encoding="utf-8"))
    pinned = package["dependencies"]["@typespec/compiler"]
    if version and version != pinned:
        # The libraries that share the compiler's version number move with it; the others keep their pin.
        package["dependencies"] = {name: version if pin == pinned else pin for name, pin in package["dependencies"].items()}
        (work / "package.json").write_text(json.dumps(package, indent=2), encoding="utf-8")
        command = ["bun", "install"]
    else:
        shutil.copy(SCRIPTS / "package.json", work / "package.json")
        shutil.copy(SCRIPTS / "bun.lock", work / "bun.lock")
        command = ["bun", "install", "--frozen-lockfile"]
    done = subprocess.run(command, cwd=work, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"bun install failed:\n{done.stdout}{done.stderr}")
    return work / "node_modules"


def pointer(document, path: str):
    """Resolve an RFC 6901 JSON pointer."""
    for token in path.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        document = document[int(token)] if isinstance(document, list) else document[token]
    return document


def run_probe(probe: dict, modules: Path, work: Path) -> str | None:
    """Run one probe; the return value is what went wrong, or None."""
    clauses = probe["clauses"]
    name = clauses["name"][0]
    folder = work / "probes" / name
    folder.mkdir(parents=True)
    for file_name, content in probe["files"].items():
        (folder / file_name).parent.mkdir(parents=True, exist_ok=True)  # a probe may hold a small package in a subfolder
        (folder / file_name).write_text(content, encoding="utf-8")
    (folder / "node_modules").symlink_to(modules, target_is_directory=True)
    expect = clauses.get("expect", ["ok"])[0]

    if expect == "run":
        done = subprocess.run(["bun", "check.mjs"], cwd=folder, capture_output=True, text=True, timeout=120)
        return None if done.returncode == 0 else f"check.mjs exited {done.returncode}: {(done.stdout + done.stderr).strip()[-600:]}"

    spec = {"emit": clauses.get("emit", []), "options": {}}
    (folder / "probe.json").write_text(json.dumps(spec), encoding="utf-8")
    done = subprocess.run(["bun", str(SCRIPTS / "run_probe.mjs"), str(folder)], capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        return f"the compile crashed: {(done.stdout + done.stderr).strip()[-600:]}"
    diagnostics = json.loads(done.stdout.strip().splitlines()[-1])["diagnostics"]
    got = sorted({(item["severity"], item["code"]) for item in diagnostics})
    if expect == "ok":
        want = []
    else:
        severity, _, codes = expect.partition(" ")
        want = sorted((severity, code.strip()) for code in codes.split(","))
    if got != want:
        shown = "; ".join(f"{item['severity']} {item['code']} at {item['where'] or '?'}: {item['message'][:140]}" for item in diagnostics)
        return f"expected {expect}, the compile reported: {shown or 'no diagnostics'}"
    for check in clauses.get("json", []):
        location, _, literal = check.partition(" == ")
        file_name, _, path = location.partition("#")
        target = folder / "out" / file_name
        if not target.is_file():
            emitted = sorted(str(p.relative_to(folder / "out")) for p in (folder / "out").rglob("*") if p.is_file()) if (folder / "out").is_dir() else []
            return f"{file_name} was not emitted; emitted: {emitted}"
        try:
            value = pointer(json.loads(target.read_text(encoding="utf-8")), path)
        except (KeyError, IndexError, ValueError):
            value = "<absent>"
        wanted = "<absent>" if literal.strip() == "absent" else json.loads(literal)
        if value != wanted:
            return f"{location}: expected {literal}, found {json.dumps(value)}"
    return None


def check_shape(problems: list[str], pinned: str) -> None:
    """Checks that need no compiler: the version line, links, portable paths and size budgets."""
    skill_text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    stated = CHECKED_WITH.search(skill_text)
    if not stated:
        fail(problems, "SKILL.md: no 'checked with TypeSpec `<version>`' line")
    elif stated[1] != pinned:
        fail(problems, f"SKILL.md says checked with TypeSpec {stated[1]}, scripts/package.json pins {pinned}")
    size = len(skill_text.encode("utf-8"))
    if size > SKILL_BYTES or skill_text.count("\n") > SKILL_LINES:
        fail(problems, f"SKILL.md has {size} bytes and {skill_text.count(chr(10))} lines; the budget is {SKILL_BYTES} bytes and {SKILL_LINES} lines")
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if "://" not in target and not (doc.parent / target).exists():
                fail(problems, f"{doc.name}: link to {target} leads nowhere")
        for local in re.findall(r"(?:/Users/|~/)[\w./-]*", text):
            fail(problems, f"{doc.name}: {local} is a path on one machine; name the repository and a path inside it")
        if doc.parent.name == "references":
            if text.count("\n") > CONTENTS_FROM and "\n## Contents\n" not in text[:1500]:
                fail(problems, f"{doc.name}: longer than {CONTENTS_FROM} lines and no '## Contents' at the top")
            if len(text.encode("utf-8")) > SKILL_BYTES:
                fail(problems, f"{doc.name}: {len(text.encode('utf-8'))} bytes; split it, the budget of one file is {SKILL_BYTES}")
        for anchor in re.findall(r"\]\(#([^)]+)\)", text):
            headings = {re.sub(r"[^a-z0-9 -]", "", line.lstrip("# ").lower()).replace(" ", "-") for line in text.splitlines() if line.startswith("#")}
            if anchor not in headings:
                fail(problems, f"{doc.name}: link to #{anchor} matches no heading")


def check_nami(nami: Path, problems: list[str], version: str) -> None:
    """Everything the skill names in the nami repository still exists there, and nami pins the version being verified."""
    if not (nami / "contracts" / "package.json").is_file():
        fail(problems, f"--nami {nami}: no contracts/package.json there")
        return
    package = json.loads((nami / "contracts" / "package.json").read_text(encoding="utf-8"))
    theirs = {**package.get("dependencies", {}), **package.get("devDependencies", {})}.get("@typespec/compiler", "")
    if theirs.lstrip("^~") != version:
        fail(problems, f"nami pins @typespec/compiler {theirs}, this run verifies {version}: run the verifier with --typespec {theirs.lstrip('^~')}, update what fails, raise the pin")
    scripts = set(package.get("scripts", {}))
    mise = (nami / "mise.toml").read_text(encoding="utf-8") if (nami / "mise.toml").is_file() else ""
    seen: set[str] = set()
    for doc in DOCS:
        for span in re.findall(r"`([^`\n]+)`", doc.read_text(encoding="utf-8")):
            if span in seen:
                continue
            seen.add(span)
            # node_modules exists only after an install, which a fresh checkout on CI has not had.
            if span.startswith(NAMI_ROOTS) and not re.search(r"[<>*{}\s]", span) and "node_modules" not in span:
                path = span.split(":", 1)[0]
                if not (nami / path).exists():
                    fail(problems, f"{doc.name}: `{span}` is not in nami")
            for task in re.findall(r"mise run ([\w:.-]+)", span):
                if not re.search(rf'^\[tasks\.(?:"{re.escape(task)}"|{re.escape(task)})\]', mise, re.MULTILINE):
                    fail(problems, f"{doc.name}: `mise run {task}` is not a task in nami's mise.toml")
            for script in re.findall(r"bun run ([\w:.-]+)", span):
                if script not in scripts and not (nami / "contracts" / "node_modules" / ".bin" / script).exists() and script != "tsp":
                    fail(problems, f"{doc.name}: `bun run {script}` is not a script in nami's contracts/package.json")
    print(f"nami: checked {len(seen)} code spans against {nami}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--typespec", help="compiler version to install instead of the pin in scripts/package.json")
    parser.add_argument("--nami", type=Path, help="a checkout of ANcpLua/nami to compare the skill's names with")
    parser.add_argument("--only", help="run only the probes whose name contains this text")
    parser.add_argument("--keep", action="store_true", help="keep the work folder and print where it is")
    args = parser.parse_args()
    if not shutil.which("bun"):
        raise SystemExit("bun is not on PATH; the probes run the TypeSpec compiler with it")

    problems: list[str] = []
    pinned = json.loads((SCRIPTS / "package.json").read_text(encoding="utf-8"))["dependencies"]["@typespec/compiler"]
    version = args.typespec or pinned
    probes = [probe for doc in DOCS for probe in parse_probes(doc, problems)]
    names = [probe["clauses"]["name"][0] for probe in probes]
    for name in sorted({name for name in names if names.count(name) > 1}):
        fail(problems, f"probe name {name} is used more than once")
    check_shape(problems, pinned)
    if args.nami:
        check_nami(args.nami.resolve(), problems, version)

    selected = [probe for probe in probes if not args.only or args.only in probe["clauses"]["name"][0]]
    work = Path(tempfile.mkdtemp(prefix="nami-typespec-verify-"))
    try:
        modules = install(version, work)
        print(f"TypeSpec {version}: {len(selected)} probes from {len(DOCS)} files")
        for probe in selected:
            name = probe["clauses"]["name"][0]
            wrong = run_probe(probe, modules, work)
            if wrong:
                fail(problems, f"{probe['doc']} probe {name}: {wrong}")
            else:
                print(f"PASS  {name}")
    finally:
        if args.keep:
            print(f"work folder kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)

    if problems:
        print(f"\n{len(problems)} problem(s). A probe that fails on a new TypeSpec release marks a statement beside it that changed: correct the statement and the probe together.")
        return 1
    print(f"\nAll {len(selected)} probes and the shape checks passed on TypeSpec {version}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
