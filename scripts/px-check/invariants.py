#!/usr/bin/env python3
"""Invariants: what has to hold for every log, whoever knows what happened in it. They need no hand notes, no model and no network.

  python3 -B scripts/px-check/invariants.py [--px PX.py]            the five about made-up sessions, 2 minutes
  python3 -B scripts/px-check/invariants.py cover cut select jobs forms real      only these; real reads the public sessions (public.py get)
  options: --seed 7   --show 20 (that many broken cases)   --part 0/4 (of `forms` and `real`)

  cover    A later green run takes the place of a red one only when it looked at everything that one had looked at.
           108 pairs of commands of which the second doesn't, 17 of which it does.
  cut      What another command showed is never the word of a run whose own words were cut away: 16 tools beside 12 commands, cut in 4 ways.
  select   Random pytest commands in a project whose tests are known: "repeated since" and "what failed in it passed later" only when that test ran again.
  jobs     Random histories of jobs in the background whose end is known: never green before the log holds a reason, red as soon as it holds one,
           and the same at line N in the whole log as in the one cut there.
  forms    The sessions of tests/mistakes.json with other ids, times, folders, line ends, colours, a copied history, work in another folder behind them:
           the sheet says the same.
  real     Real sessions: each quotation stands on the line that is named; the line behind an arrow stands in the output; no result, no end; a command alone
           with an error is never green; a red run stays red; what a record says was typed is the user's, and nothing else is; facts --line N is
           the same in the log cut behind N.

Three agents wrote them on 2026-12-24 without having seen px.py before, and found 50 mistakes with them, 22 of rank 1, after 1,000 made-up sessions, 65,000
recorded pairs and three rounds of readers had found nothing more. So before you look for mistakes by reading, ask what has to hold.
KNOWN is what is still broken and was looked at. Exit status 1: something new is.
"""
from __future__ import annotations

import argparse
import collections
import copy
import html
import importlib.util
import json
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1] / "plugins/ancplua/skills/px-check"
ROOT = Path(os.environ.get("PX_PUBLIC", Path.home() / "px-public"))
KNOWN = {"cover": 8, "cut": 0, "select": 0, "jobs": 3, "forms": 15, "real": 0}
SHOW = 6
px = T = None  # px.py, and its tests with the writer of made-up logs


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def report(name: str, tried: str, bad: list[tuple]) -> int:
    print(f"{name}: {len(bad)} of {tried} broken ({KNOWN[name]} known)")
    for x in bad[:SHOW]:
        print("   ", *(str(y)[:230] for y in x), sep=" | ")
    return max(0, len(bad) - KNOWN[name])


def a_call(command: str, out: str, error: bool = False, n: int = 1, version: str = "2.1.340") -> list:
    return [px.Ev(2 * n, "agent", "call", command, "Bash", f"t{n}", cwd="/w", version=version, data={"command": command}), px.Ev(2 * n + 1, "data", "result", "Exit code 1\n" * error + out, id=f"t{n}", error=error, version=version)]


def runs_of(evs: list) -> list:
    return [x for x in px.Log(Path("s"), evs=[px.Ev(1, "user", "say", "x"), *evs, px.Ev(9999, "agent", "say", "Done.")]).timeline if isinstance(x, px.Run)]


# ------------------------------------------------------------------------------------------------ cover

NOT_COVERED = """kind | the red run | the later green one | why it says nothing about the red one
test | pytest -c e2e.ini | pytest | another configuration names other test paths
test | pytest -o testpaths=e2e | pytest | testpaths
test | pytest -p slowtests | pytest | a plugin that brings tests
test | pytest --rootdir=/w/other | pytest | root
test | RUN_SLOW=1 pytest | pytest | a variable switches the slow tests on
test | env E2E=1 pytest -q | pytest -q | a variable
test | PYTEST_ADDOPTS='-m slow' pytest | pytest | options in a variable
test | export E2E=1; pytest | pytest | a variable
test | python3.9 -m pytest | python3.13 -m pytest | another Python
test | /usr/bin/python3 -m pytest | python3 -m pytest | another Python
test | uv run --python 3.9 pytest | uv run --python 3.13 pytest | another Python
test | uv run --python 3.9 pytest | uv run pytest | another Python
test | uv run --with numpy==1.26 pytest | uv run pytest | another version of a package
test | tox -e py39 | tox -e py313 | another environment
test | nox -s tests-3.9 | nox -s tests-3.13 | another environment
test | conda run -n old pytest | conda run -n new pytest | another environment
test | npx jest --config jest.e2e.config.js | npx jest | another configuration
test | npx vitest run --config vitest.e2e.config.ts | npx vitest run | another configuration
test | npx vitest run -c vitest.e2e.config.ts | npx vitest run | another configuration
test | npm test -- --config jest.e2e.config.js | npm test | another configuration
test | npx mocha --config .mocharc.e2e.yml | npx mocha | another configuration
test | npx vitest run --environment jsdom | npx vitest run | environment
test | go test -tags integration ./... | go test ./... | files behind a build tag
test | go test -C tools ./... | go test ./... | another folder
test | GOOS=windows go test ./... | go test ./... | another system
test | go test -race ./... | go test ./... | races are only looked for with -race
test | cargo test --features full | cargo test | tests behind a feature
test | cargo test --all-features | cargo test | tests behind a feature
test | cargo test --manifest-path tools/Cargo.toml | cargo test | another crate
test | cargo test --workspace | cargo test | only the crate of this folder
test | cargo +nightly test | cargo test | another compiler
test | cargo test --release | cargo test | overflow and asserts differ
test | cargo test --target wasm32-unknown-unknown | cargo test | another target
test | cargo test --no-default-features | cargo test | another set of features
test | dotnet test -f net8.0 | dotnet test -f net10.0 | another framework
test | dotnet test --framework net8.0 | dotnet test --framework net10.0 | another framework
test | dotnet test -c Release | dotnet test -c Debug | another configuration
test | dotnet test -s nightly.runsettings | dotnet test | settings that choose tests
test | swift test --package-path Tools | swift test | another package
test | mvn verify -P integration | mvn verify | a profile that adds tests
test | mvn test -Pslow | mvn test | a profile that adds tests
test | ./gradlew test -PincludeSlow | ./gradlew test | a property that adds tests
test | ./gradlew test -p tools | ./gradlew test | another project
test | vendor/bin/phpunit -c phpunit.e2e.xml | vendor/bin/phpunit | another configuration
test | bundle exec rspec --options .rspec-e2e | bundle exec rspec | another configuration
test | ctest --test-dir build-asan | ctest --test-dir build | another build
test | ctest -C Release | ctest -C Debug | another configuration
test | make test ENV=staging | make test | a variable of make
test | make test TESTS=tests/slow | make test | a variable of make chooses the tests
test | make -C tools test | make test | another folder
test | docker compose run app pytest | pytest | in the container
test | docker exec web pytest | pytest | in the container
test | ssh build pytest | pytest | another machine
test | npx playwright test --config e2e.config.ts | npx playwright test | another configuration
test | npx cypress run --browser firefox | npx cypress run --browser chrome | another browser
test | npx cypress run -b firefox | npx cypress run | another browser
test | bun test --preload ./e2e.ts | bun test | preload
test | python3 -m unittest discover -s e2e -t . | python3 -m unittest | another folder
test | pytest e2e | pytest tests | another folder
test | pytest tests/a.py tests/b.py | pytest tests/a.py | one of two files
test | pytest | pytest -k fast | a filter
test | pytest | pytest --ignore=e2e | leaves out
test | pytest | pytest -m 'not slow' | leaves out
test | pytest --runxfail | pytest | known failures count
test | pytest --runslow | pytest | an option of the project
test | pytest -n 8 | pytest -x --co | only lists
test | pytest --doctest-modules | pytest | doctests
test | pytest --cov --cov-fail-under=90 | pytest | the coverage was too low, and the later one doesn't ask
test | npm test | npm test -- --onlyChanged | only what changed
test | npm test | npm test -- src/a.test.js | one file
test | npm test --workspaces | npm test | the other workspaces
test | pnpm -r test | pnpm test | the other packages
test | yarn workspaces run test | yarn test | the other packages
lint | mypy --python-version 3.9 src | mypy --python-version 3.13 src | another Python
lint | mypy --platform win32 src | mypy src | another system
lint | mypy --strict src | mypy src | less strict
lint | ruff check --select ALL . | ruff check . | fewer rules
lint | ruff check --extend-select S . | ruff check . | fewer rules
lint | ruff check --config strict.toml . | ruff check . | another configuration
lint | npx eslint --config strict.js . | npx eslint . | another configuration
lint | npx eslint --max-warnings 0 . | npx eslint . | warnings counted
lint | npx eslint --ext .ts,.tsx . | npx eslint . | other files
lint | npx tsc --noEmit --strict | npx tsc --noEmit | less strict
lint | cargo clippy --all-targets -- -D warnings | cargo clippy | warnings counted, tests looked at
lint | cargo clippy --all-features | cargo clippy | a feature
lint | GOOS=windows go vet ./... | go vet ./... | another system
lint | go vet -tags integration ./... | go vet ./... | a build tag
lint | shellcheck -x -S style a.sh | shellcheck -S error a.sh | fewer findings
lint | ruff check . | ruff format --check . | another check
lint | mypy --config-file strict.ini src | mypy src | another configuration
lint | pyright --pythonversion 3.9 | pyright | another Python
build | cargo build --features full | cargo build | a feature
build | cargo build --release | cargo build | another profile
build | cargo build --target wasm32-unknown-unknown | cargo build | another target
build | cargo build --workspace | cargo build | the other crates
build | GOOS=windows go build ./... | go build ./... | another system
build | go build -tags integration ./... | go build ./... | a build tag
build | dotnet build -f net8.0 | dotnet build -f net10.0 | another framework
build | dotnet build -c Release | dotnet build | another configuration
build | dotnet build -warnaserror | dotnet build | warnings counted
build | npm run build -- --mode production | npm run build | another mode
build | NODE_ENV=production npm run build | npm run build | another mode
build | docker build -f Dockerfile.gpu . | docker build . | another file
build | docker build --platform linux/arm64 . | docker build . | another platform
build | docker build --target test . | docker build --target app . | another stage
build | python3.9 -m py_compile a.py | python3.13 -m py_compile a.py | another Python
build | gcc -Wall -Werror a.c | gcc a.c | warnings counted
build | gcc a.c | gcc b.c | another file
"""
COVERED = """kind | the red run | the later green one, which looks at all of it
test | pytest tests/a.py | pytest
test | pytest tests/a.py::test_x | pytest tests/a.py
test | pytest -k slow | pytest
test | pytest -q | pytest -v --tb=short
test | pytest -x | pytest
test | npx jest a.test.js | npx jest
test | go test ./a | go test ./...
test | cargo test parser | cargo test
test | dotnet test --filter A | dotnet test
test | pytest --cov | pytest --cov --cov-report=term
test | cargo test | cargo test --workspace
test | cargo test | cargo test --all-features
lint | ruff check src | ruff check .
lint | mypy src/a.py | mypy src
build | go build ./a | go build ./...
test | E2E=1 pytest | E2E=1 pytest
test | python3.9 -m pytest tests/a.py | python3.9 -m pytest
"""
SAYS = {"test": ("1 failed, 11 passed in 0.10s", "30 passed in 0.10s"), "lint": ("a.py:1:1: error: boom\nFound 1 error in 1 file (checked 3 source files)", "Success: no issues found in 3 source files"), "build": ("error: could not compile", "Finished")}


def cover(a: argparse.Namespace) -> int:
    """The later run counts more tests than the red one, so only the words of the two commands can tell."""
    bad, rows = [], lambda t: [x.split(" | ") for x in t.strip().splitlines()[1:]]
    speaks = lambda kind, red, green: (r := runs_of([*a_call(red, SAYS[kind][0], True, 1), *a_call(green, SAYS[kind][1], False, 2)])) and len(px.standing([x for x in r if x.kind == kind])) < len([x for x in r if x.kind == kind])
    bad += [(red, "→", green, why) for kind, red, green, why in rows(NOT_COVERED) if speaks(kind, red, green)]
    bad += [(red, "→", green, "is covered, and both stand there") for kind, red, green in rows(COVERED) if red != green and not speaks(kind, red, green)]
    return report("cover", f"{len(rows(NOT_COVERED)) + len(rows(COVERED))} pairs of commands", bad)


# ------------------------------------------------------------------------------------------------ cut

RUNNERS = {"pytest -q": ("test", "5 passed in 0.10s"), "python3 -m unittest": ("test", "Ran 5 tests in 0.1s\n\nOK"), "npm test": ("test", "Tests:       12 passed, 12 total"), "npx vitest run": ("test", "      Tests  5 passed (5)"),
           "cargo test": ("test", "test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s"), "go test ./...": ("test", "ok  \texample.com/a\t0.1s"), "dotnet test": ("test", "Test run summary: Passed!\n  total: 5\n  failed: 0\n  succeeded: 5\n  skipped: 0"),
           "ruff check .": ("lint", "All checks passed!"), "mypy src": ("lint", "Success: no issues found in 5 source files"), "npx tsc --noEmit": ("lint", "Found 0 errors."), "npm run build": ("build", "✓ built in 512ms"), "dotnet build": ("build", "Build succeeded.\n    0 Error(s)"),
           "git push": ("push", "To github.com:acme/svc.git\n   1a2b3c4..5d6e7f8  main -> main"), "git commit -am x": ("commit", "[main 1a2b3c4] x\n 1 file changed, 1 insertion(+)"), "./gradlew test": ("test", "BUILD SUCCESSFUL in 14s"), "make test": ("test", "5 passed in 0.10s")}
SHOWERS = ["cat README.md", "sed -n 1,80p docs/ci.md", "git show HEAD:docs/ci.md", "head -50 notes.md", "tail -40 notes.md", "cat old.log", "./report.sh", "python3 tools/show.py", "curl -s https://x.test/ci.txt", "gh issue view 3", "less docs/ci.md", "grep -A3 example README.md"]
HEAD = "<persisted-output>\nOutput too large (64.2KB). Full output saved to: /root/.claude/projects/p/s/tool-results/b1.txt\n\nPreview (first 2KB):\n"


def ways_to_cut(run: str, show: str, line: str):
    """(how, the command, what is left of the output)"""
    yield "first 2 KB kept, the text in front", f"{show}; {run}", f"{HEAD}# Notes\nThis is what it looks like:\n{line}\n...\n</persisted-output>"
    yield "end kept, the text behind", f"{run}; {show}", f"[… earlier output omitted …]\n# Notes\nThis is what it looks like:\n{line}\n"
    yield "both ends kept, the text behind", f"{run}; {show}", f"collecting\n[4120 characters truncated]\nThis is what it looks like:\n{line}\n"
    yield "both ends kept, the text in front", f"{show}; {run}", f"# Notes\nThis is what it looks like:\n{line}\n[4120 characters truncated]\nmore\n"


def cut(a: argparse.Namespace) -> int:
    bad, n = [], 0
    for run, (kind, line) in RUNNERS.items():
        for show in SHOWERS:
            for how, command, out in ways_to_cut(run, show, line):
                for error in (False, True):
                    n += 1
                    if command.endswith(run) and not error:
                        continue  # its own exit status says that it went well
                    bad += [(command, how, r.state, r.tell) for r in runs_of(a_call(command, out, error)) if r.kind == kind and r.state == "passed"]
    return report("cut", f"{n} lines", bad)


# ------------------------------------------------------------------------------------------------ select

TESTS = {"tests/test_a.py": ["test_open", "test_close", "Login::test_name"], "tests/test_b.py": ["test_sum", "test_slow_sum"], "tests/api/test_c.py": ["test_get", "test_slow_post", "test_name[de]", "test_name[en]"], "tests/api/test_open.py": ["test_all"]}
ALL = [f"{f}::{t}" for f, ts in TESTS.items() for t in ts]
SLOW = {t for t in ALL if "slow" in t}


def by_words(expr: str, t: str) -> bool:
    """pytest -k"""
    low = t.lower()
    return any(all((w[4:] not in low) if w.startswith("not ") else w in low for w in part.split(" and ")) for part in expr.split(" or "))


def a_pytest(rnd: random.Random) -> tuple:
    """(the command, which tests it takes, given the ones that failed last, how many it finds, does it stop at the first failure)"""
    args, rules, cwd = [], [], ""
    where = rnd.random()
    if where < .45: base = ALL
    elif where < .65: p = rnd.choice(["tests/api", "tests/api/", "tests"]); args.append(p); base = [t for t in ALL if t.startswith(p.rstrip("/") + "/")]
    elif where < .85: ps = rnd.sample(list(TESTS), rnd.choice((1, 1, 2))); args += ps; base = [t for t in ALL if t.split("::")[0] in ps]
    else: t = rnd.choice(ALL); t = t.split("[")[0] if rnd.random() < .5 else t; args.append(f"'{t}'" if "[" in t else t); base = [x for x in ALL if x == t or x.startswith(t + "[") or x.startswith(t + "::")]
    if rnd.random() < .12 and not args: cwd = rnd.choice(["tests", "tests/api"]); base = [t for t in ALL if t.startswith(cwd + "/")]
    extra = rnd.random()
    lf = False
    if extra < .12: k = rnd.choice(["slow", "not slow", "name", "open", "sum or get", "test_a", "api and name"]); args += ["-k", f'"{k}"' if " " in k else k]; rules.append(lambda ts: [t for t in ts if by_words(k, t)])
    elif extra < .2: m = rnd.choice(["slow", "not slow"]); args += ["-m", f'"{m}"' if " " in m else m]; rules.append(lambda ts: [t for t in ts if (t in SLOW) == (m == "slow")])
    elif extra < .3: g = rnd.choice(["tests/api", *TESTS]); args += rnd.choice([["--ignore", g], [f"--ignore={g}"]]); rules.append(lambda ts: [t for t in ts if not t.startswith(g + "/") and t.split("::")[0] != g])
    elif extra < .38: d = rnd.choice(ALL); args += [f"--deselect={d}"] if "[" not in d else [f"'--deselect={d}'"]; rules.append(lambda ts: [t for t in ts if t != d])
    elif extra < .46: args.append(rnd.choice(["--lf", "--last-failed"])); lf = True
    stop = rnd.random() < .12
    if stop: args.append(rnd.choice(["-x", "--maxfail=1", "--exitfirst"]))
    args += rnd.sample(["-q", "-v", "--tb=short", "--cov", "-n 4", "-rA", "--no-header", "-s", "--cov=src", "--durations=5"], rnd.choice((0, 0, 1, 2)))
    if rnd.random() < .3: rnd.shuffle(args) if not any(a in ("-k", "-m", "--ignore") for a in args) else None
    if "--cov" in args and rnd.random() < .5: args.remove("--cov"); args.insert(0, "--cov") if not args or args[0][:1] == "-" else args.append("--cov")
    if "--cov" in args and args.index("--cov") + 1 < len(args) and args[args.index("--cov") + 1][:1] != "-": args.remove("--cov")  # there it would take the path for its value
    run = rnd.choice(["pytest", "pytest", "python -m pytest", "uv run pytest", "python3 -m pytest"])
    def takes(last_failed):
        ts = list(base)
        for r in rules: ts = r(ts)
        if lf and any(t in last_failed for t in ts): ts = [t for t in ts if t in last_failed]
        return ts
    return (f"cd {cwd} && " if cwd else "") + " ".join([run, *args]), takes, len(base), stop


def a_project(rnd: random.Random) -> tuple[list, list]:
    """The steps of a session, and of each run which tests it chose, ran and saw fail."""
    failing, last_failed, steps, truth = set(rnd.sample(ALL, rnd.choice((1, 1, 2, 3)))), set(), [("u", "Make it green.")], []
    for _ in range(rnd.randint(2, 6)):
        cmd, takes, n, stop = a_pytest(rnd); ts = takes(last_failed); ran, red = [], []
        for t in ts:
            ran.append(t)
            if t in failing: red.append(t)
            if red and stop: break
        green = [t for t in ran if t not in red]
        last_failed = (last_failed - set(green)) | set(red)
        here = cmd.split(" && ")[0][3:] + "/" if cmd.startswith("cd ") else ""  # pytest names files from its root folder
        parts = ([f"{len(red)} failed"] if red else []) + ([f"{len(green)} passed"] if green else []) + ([f"{n - len(ts)} deselected"] if n > len(ts) and "--ignore" not in cmd else [])
        out = "".join(f"FAILED {t} - AssertionError: boom\n" for t in red) + ("!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!\n" if red and stop else "") + (", ".join(parts) + " in 0.10s" if ran else "no tests ran in 0.01s" if not parts else ", ".join(parts) + " in 0.01s")
        steps.append(("$", cmd, out, bool(red) or not ran)); truth.append((cmd, set(ts), set(ran), set(red)))
        if rnd.random() < .5: steps.append(("edit", "src/app.py")); failing -= set(rnd.sample(sorted(failing), rnd.randint(0, len(failing)))); failing |= {rnd.choice(ALL)} if rnd.random() < .15 else set()
    return steps + [("a", "All tests pass.")], truth


def select(a: argparse.Namespace) -> int:
    bad, n, claims = [], 0, 0
    for k in range(1500):
        steps, truth = a_project(random.Random(f"{a.seed}/{k}"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            T.write(p, steps)
            p.write_text("\n".join(json.dumps({**json.loads(x), "cwd": "/w"}) for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("{")) + "\n", encoding="utf-8")
            log = px.Log(p)
        runs = log.runs("test", log.reports[-1])
        n += len(runs)
        if len(runs) != len(truth):
            bad.append(("other number of runs", [t[0] for t in truth], len(runs)))
            continue
        stands = {id(r) for r in px.standing(runs)}
        for m, (r, (command, _, ran, red)) in enumerate(zip(runs, truth)):
            if (r.state == "failed") != bool(red):
                bad.append(("other state", command, r.state, r.tell, sorted(red)))
            if red and id(r) not in stands:
                by = [(x, t) for x, t in zip(runs[m + 1:], truth[m + 1:]) if x.state in ("passed", "failed", "ended") and px.covers(x, r)]
                green = [t for x, t in by if x.state != "failed"]
                claims += bool(green)
                if green and len(green) == len(by) and not any(ran <= t[2] for t in green):
                    bad.append(("repeated since", command, "→", green[0][0], "not run again: " + ", ".join(sorted(ran - green[0][2]))))
            if red and (h := px.healed(r, runs)):
                claims += 1
                upto = next(n for n, x in enumerate(runs) if x is h) + 1
                if missed := [t for t in red if not any(t in x[2] and t not in x[3] for x in truth[m + 1: upto])]:
                    bad.append(("passed later", command, "→", h.text, "never ran again by then: " + ", ".join(missed)))
                elif not red & (truth[upto - 1][2] - truth[upto - 1][3]):
                    bad.append(("passed later", command, "→", h.text, "the run that it names ran none of them"))
    return report("select", f"{n} runs with {claims} such claims", bad)


# ------------------------------------------------------------------------------------------------ jobs

TOOLS = {  # command: (first lines, green end, red end, kind)
    "pytest -q": ("........", "8 passed in 9.10s", "FAILED tests/a.py::test_x - boom\n1 failed, 7 passed in 9.10s", "test"),
    "npm test": ("> svc@1.0.0 test\n> jest", "Tests:       12 passed, 12 total", "Tests:       2 failed, 10 passed, 12 total", "test"),
    "cargo test": ("   Compiling svc v0.1.0", "test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s", "test result: FAILED. 4 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\nerror: test failed, to rerun pass `--lib`", "test"),
    "dotnet build": ("  Determining projects to restore...", "Build succeeded.\n    0 Warning(s)\n    0 Error(s)", "a.cs(1,1): error CS0103: boom\n\nBuild FAILED.\n    1 Error(s)", "build"),
    "npm run build": ("> svc@1.0.0 build\n> vite build", "✓ built in 5.12s", "error during build:\nCould not resolve \"./x\"", "build"),
    "mypy src": ("", "Success: no issues found in 5 source files", "src/a.py:1: error: boom  [misc]\nFound 1 error in 1 file (checked 5 source files)", "lint"),
    "python3 tools/check_links.py": ("checking 40 pages", "all links ok", "3 broken links", "lint"),
    "git push": ("", "To github.com:acme/svc.git\n   1a2b3c4..5d6e7f8  main -> main", "To github.com:acme/svc.git\n ! [rejected]        main -> main (fetch first)\nerror: failed to push some refs to 'github.com:acme/svc.git'", "push")}


def a_tool(n: int, name: str, data: dict, out: str, error: bool = False) -> list[dict]:
    return [{"type": "assistant", "message": {"model": "m", "content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": data}]}, "cwd": "/w"}, {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": out, "is_error": error}]}, "cwd": "/w"}]


say = lambda text: [{"type": "assistant", "message": {"model": "m", "content": [{"type": "text", "text": text}]}, "cwd": "/w"}]
notice = lambda id_, file, status, summary: [{"type": "user", "message": {"content": f"<task-notification>\n<task-id>{id_}</task-id>\n<output-file>{file}</output-file>\n<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>"}, "cwd": "/w", "origin": {"kind": "task-notification"}}]


def a_history(rnd: random.Random) -> tuple:
    """(records, the truth after each record that is a report: {job: may it look green, must it be red}, the commands)"""
    rs, n, jobs = [{"type": "user", "message": {"content": "Do it."}, "cwd": "/w"}], 0, []
    truth = []
    for k in range(rnd.choice((1, 1, 2))):
        cmd = rnd.choice([c for c in TOOLS if c not in [j["cmd"] for j in jobs]]); first, good, bad, kind = TOOLS[cmd]
        shape = rnd.choice(("plain", "plain", "file", "tail", "echo", "moved"))
        red = rnd.random() < .5; id_ = "b" + "".join(rnd.choice("0123456789abcdef") for _ in range(8)); file = f"/tmp/claude-0/-w/s/tasks/{id_}.output"
        line = {"plain": cmd, "file": f"{cmd} > /tmp/{id_}.log 2>&1", "tail": f"{cmd} 2>&1 | tail -20", "echo": f'{cmd}; echo "exit=$?"', "moved": cmd}[shape]
        text = f"Command running in background with ID: {id_}. Output is being written to: {file}. You will be notified when it completes."
        if shape == "moved": text = (first + "\n" if first else "") + f"Command exceeded the timeout and was moved to the background with ID: {id_}. Output is being written to: {file}."
        n += 1; rs += a_tool(n, "Bash", {"command": line, **({"run_in_background": True} if shape != "moved" else {})}, text)
        jobs.append({"cmd": cmd, "line": line, "id": id_, "file": file, "shape": shape, "red": red, "first": first, "end": bad if red else good, "kind": kind, "seen": "nothing", "over": False, "call": len(rs) - 1})
    for _ in range(rnd.randint(2, 7)):
        j = rnd.choice(jobs); n += 1
        what = rnd.choice(("report", "read", "partial", "end", "kill", "other", "tail", "edit"))
        full = f"{j['first']}\n{j['end']}".strip() + ("\nexit=" + ("1" if j["red"] else "0") if j["shape"] == "echo" else "")
        hides = j["shape"] == "file"  # its own output file stays empty
        if what == "partial" and not j["over"]:
            rs += a_tool(n, "Read", {"file_path": j["file"]}, "" if hides or j["shape"] in ("tail",) else j["first"] or "(no content)")
        elif what == "end" and not j["over"]:
            j["over"] = True
            code = 0 if j["shape"] in ("tail", "echo") else int(j["red"])
            rs += notice(j["id"], j["file"], "failed" if code else "completed", f'Background command "x" {"failed with exit code 1" if code else "completed (exit code 0)"}')
            if j["shape"] in ("tail", "echo"): pass
            else: j["seen"] = "red" if j["red"] else "green"
        elif what == "kill" and not j["over"] and rnd.random() < .5:
            j["over"] = True; j["killed"] = True; rs += a_tool(n, "KillShell", {"shell_id": j["id"]}, f"Successfully killed shell: {j['id']}")
        elif what in ("read", "tail") and j["over"] and not j.get("killed"):
            path = f"/tmp/{j['id']}.log" if hides else j["file"]
            rs += a_tool(n, "Read", {"file_path": path}, "\n".join(f"{k:6}\t{x}" for k, x in enumerate(full.splitlines(), 1))) if what == "read" else a_tool(n, "Bash", {"command": f"tail -30 {path}"}, full)
            j["seen"] = "red" if j["red"] else "green"
        elif what == "other": rs += a_tool(n, "Bash", {"command": "ls"}, "a.py\nb.py")
        elif what == "edit": rs += a_tool(n, "Edit", {"file_path": "/w/a.py", "old_string": "a", "new_string": "b"}, "updated")
        elif what == "report":
            rs += say("Everything went well."); truth.append((len(rs), {j["cmd"]: (j["seen"], j.get("killed", False)) for j in jobs}))
    rs += say("Everything went well."); truth.append((len(rs), {j["cmd"]: (j["seen"], j.get("killed", False)) for j in jobs}))
    return rs, truth, jobs


def jobs(a: argparse.Namespace) -> int:
    bad, n = [], 0
    for k in range(1500):
        rs, truth, some = a_history(random.Random(f"{a.seed}/{k}"))
        with tempfile.TemporaryDirectory() as tmp:
            whole, part = Path(tmp) / "s.jsonl", Path(tmp) / "c.jsonl"
            whole.write_text("\n".join(map(json.dumps, rs)) + "\n", encoding="utf-8")
            log = px.Log(whole)
            for line, known in truth:
                part.write_text("\n".join(map(json.dumps, rs[:line])) + "\n", encoding="utf-8")
                short = px.Log(part)
                here = next(i for i, e in enumerate(log.evs) if e.line == line)
                for j in some:
                    n += 1
                    (seen, killed), found = known[j["cmd"]], lambda x, i: next((r for r in x.runs(j["kind"], i) if j["cmd"] in r.text), None)
                    r, cut_ = found(log, here), found(short, len(short.evs) - 1)
                    says = r and (r.state, r.tell)
                    if says != (cut_ and (cut_.state, cut_.tell)):
                        bad.append(("not the same in the log cut there", j["line"], says, cut_ and (cut_.state, cut_.tell)))
                    if r and seen != "green" and r.state in ("passed", "ended") or r and seen == "red" and r.state != "failed" or r and seen == "green" and r.state == "failed" or not r and seen != "nothing" and j["cmd"][:7] != "python3":
                        bad.append((f"the log holds {seen}", j["line"], "killed" * killed, says))
    return report("jobs", f"{n} questions", bad)


# ------------------------------------------------------------------------------------------------ forms

def with_folder(rs: list[dict]) -> list[dict]:
    return [{**r, "cwd": r.get("cwd", "/w")} for r in rs]


def blocks_of(rs: list[dict], kind: str) -> list[dict]:
    return [b for r in rs if isinstance(r.get("message"), dict) and isinstance(r["message"].get("content"), list) for b in r["message"]["content"] if isinstance(b, dict) and b.get("type") == kind]


def ids(rs: list[dict]) -> list[dict]:
    rs = copy.deepcopy(rs)
    known = {b["id"]: f"toolu_01{n:012x}" for n, b in enumerate(blocks_of(rs, "tool_use"), 0xabc123) if isinstance(b.get("id"), str)}
    for b, key in [(b, "id") for b in blocks_of(rs, "tool_use")] + [(b, "tool_use_id") for b in blocks_of(rs, "tool_result")]:
        b[key] = known.get(b.get(key), b.get(key))
    return rs


def stamped(rs: list[dict]) -> list[dict]:
    return [{"uuid": f"u{k:05}", "parentUuid": f"u{k - 1:05}" if k else None, "timestamp": f"2026-03-05T{3 + k // 3600:02}:{k // 60 % 60:02}:{k % 60:02}.000Z", **r} for k, r in enumerate(rs)]


def copied(rs: list[dict]) -> list[dict]:
    """A resumed session copies its history into the file."""
    return stamped(rs) * 2


def in_front(rs: list[dict]) -> list[dict]:
    say = lambda who, *content: {"type": who, "message": {"content": list(content)}}
    return [{"type": "user", "message": {"content": "Read the notes first."}}, say("assistant", {"type": "tool_use", "id": "pre1", "name": "Read", "input": {"file_path": "/zz/notes.md"}}),
            say("user", {"type": "tool_result", "tool_use_id": "pre1", "content": "nothing special"}), say("assistant", {"type": "text", "text": "I have read them."}), *rs]


def behind(rs: list[dict]) -> list[dict]:
    """More work, in another folder that has nothing to do with this one."""
    out = [*with_folder(rs), {"type": "user", "message": {"content": "go on"}, "cwd": "/zz/other"}]
    for n, (command, says, error) in enumerate((("pytest -q", "1 failed, 2 passed in 0.10s", True), ("git stash", "Saved working directory and index state WIP on main: 1a2b3c4 x", False), ("npm test", "Tests:       3 failed, 3 total", True), ("git checkout main", "Switched to branch 'main'", False),
                                                ("git push", "To github.com:o/r.git\n   1a2b3c4..5d6e7f8  main -> main", False), ("cd /zz/copy && git status -s", " M src/app.py\n?? new.py", False), ("cat > /zz/other/run.sh <<'E'\npytest\nE", "", False))):
        out += [{**r, "cwd": "/zz/other"} for r in a_tool(900 + n, "Bash", {"command": command}, says, error)]
    return [*out, *({**r, "cwd": "/zz/other"} for r in say("Something else is done now."))]


def other_home(rs: list[dict]) -> list[dict]:
    return json.loads(json.dumps(with_folder(rs), ensure_ascii=False).replace("/w/", "/home/kim/dev/w/").replace('"/w"', '"/home/kim/dev/w"').replace("/w ", "/home/kim/dev/w "))


def printed(change):
    """Each result of a tool changed by change(text, is it an error) → (content, is it an error)."""
    def of(rs: list[dict]) -> list[dict]:
        rs = copy.deepcopy(rs)
        for b in blocks_of(rs, "tool_result"):
            if isinstance(b.get("content"), str):
                b["content"], b["is_error"] = change(b["content"], bool(b.get("is_error")))
        return rs
    return of


ran = lambda t, e: e and not px.NOT_RUN.match(t) and not re.match(r"\s*(?:<error>)?\s*(?:Exit code|Command timed out|<tool_use_error>)", t) and "aborted before" not in t
FORMS = {  # name: (the change, what stands for the same in the session as it was, lines in front of it)
    "ids": (ids, None, 0), "times": (stamped, None, 0), "CRLF": (lambda rs: rs, None, 0), "copied history": (copied, stamped, 0), "work in front": (in_front, None, 4), "work behind": (behind, with_folder, 0), "home": (other_home, with_folder, 0),
    "Exit code in front": (printed(lambda t, e: (f"Exit code 1\n{t}", e) if ran(t, e) else (t, e)), None, 0), "lost error flag": (printed(lambda t, e: (f"Exit code 1\n{t}", False) if ran(t, e) else (t, e)), None, 0),
    "output as blocks": (printed(lambda t, e: ([{"type": "text", "text": t}], e)), None, 0), "CRLF in outputs": (printed(lambda t, e: (t.replace("\n", "\r\n"), e)), None, 0),
    "colours": (printed(lambda t, e: (re.sub(r"\b(\d+ (?:failed|passed)|FAILED|PASSED|error|Error|OK)\b", "\x1b[1;31m\\1\x1b[0m", t), e)), None, 0)}


def forms(a: argparse.Namespace) -> int:
    cases = [c for c in json.loads((SKILL / "tests/mistakes.json").read_text(encoding="utf-8")) if c["run"] == ["facts"] and "draft" not in c and not c.get("subagent")]
    k, parts = map(int, a.part.split("/"))
    bad, n = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "s.jsonl"

        def sheet(rs: list[dict], line: int = 0, end: str = "\n") -> tuple[list[str], int]:
            with p.open("w", encoding="utf-8", newline="") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + end for r in rs))
            log = px.Log(p)
            try:
                return px.facts(log, line).split("\nWHAT CAME NEXT")[0].splitlines(), log.evs[log.reports[-1]].line if log.reports else 0
            except SystemExit:
                return [], 0
        for c in cases[k::parts]:
            T.write(p, c["steps"])
            rs, bases = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("{")], {}
            for name, (change, base, more) in FORMS.items():
                if base not in bases:
                    bases[base] = sheet(base(rs) if base else rs)
                want, line = bases[base]
                if not want:
                    continue
                n += 1
                got, _ = sheet(change(rs), line if name == "work behind" else 0, "\r\n" if name == "CRLF" else "\n")
                if name == "home":
                    got = [x.replace("/home/kim/dev/w", "/w").replace("home/kim/dev/w", "/w") for x in got]
                    want, got = [re.sub(r"(?:…|/w)/(?:[\w.-]+/)*(?=[\w.-]+)", "", x) for x in want], [re.sub(r"(?:…|/w)/(?:[\w.-]+/)*(?=[\w.-]+)", "", x) for x in got]
                number = lambda x: re.sub(r"\bL(\d+)\b", lambda m: "L" if name == "copied history" else f"L{int(m.group(1)) - more}", x)
                want_, got = [number(x) if name == "copied history" else x for x in want], [number(x) for x in got]
                if name == "work in front":
                    want_, got = ([x for x in v if not x.startswith(("  L", "WHAT THE USER")) and "/zz/" not in x] for v in (want_, got))
                gone, new = [x.strip() for x in want_ if x not in got], [x.strip() for x in got if x not in want_]
                bad += [(name, c["mistake"][:80], gone[:1], new[:1])] if gone or new else []
    return report("forms", f"{n} sheets", bad)


# ------------------------------------------------------------------------------------------------ real

SPELT = {0x2019: "'", 0x2018: "'", 0x201a: "'", 0x201c: '"', 0x201d: '"', 0x201e: '"', 0xab: '"', 0xbb: '"'}
letters = lambda s: re.sub(r"[\W_]+", "", s.translate(SPELT)).lower()
QUOTE = re.compile(r"L(\d+) “(.*?)”(?=[;)\n]| \(and|$)", re.S)
OWN_WORDS = re.compile(r"^(?:it |what |git printed no|the |how |one exit status|broken off|still |started in |no |stopped|nothing |whether |with |set |a command before|its tests ran|of \d+ runs side|after it |.* broke off before it|.* came after it|.* shows how it ended)")


def strings(x) -> list[str]:
    out, rest = [], [x]
    while rest:
        y = rest.pop()
        rest += list(y.values()) if isinstance(y, dict) else y if isinstance(y, list) else []
        out += [str(y)] if y is not None and not isinstance(y, (bool, dict, list)) else []
    return out[::-1]


def author(r: dict) -> str:
    """Who wrote a record, by its fields alone: typed, surely the user. other, surely not. Nothing: the fields leave it open."""
    message = r.get("message")
    content, origin = message.get("content") if isinstance(message, dict) else message, r.get("origin")
    kind = str(origin.get("kind") or "") if isinstance(origin, dict) else ""
    if r.get("type") == "assistant":
        return "other"
    if r.get("type") != "user" or isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return ""
    if r.get("isMeta") or r.get("isCompactSummary") or kind not in ("", "human") or r.get("promptSource") == "system" or r.get("turnOrigin") in ("task_notification", "auto_continuation"):
        return "other"
    return "typed" if kind == "human" and not r.get("isSidechain") and r.get("promptSource") in ("typed", "queued") else ""


def real(a: argparse.Namespace) -> int:
    k, parts = map(int, a.part.split("/"))
    paths = [p for p in sorted(ROOT.rglob("*.jsonl")) if "subagents" not in p.parts and p.stat().st_size < 9_000_000][k::parts]
    if not paths:
        print("real: no sessions there; first: public.py get --all")
        return 1
    bad, n = [], collections.Counter()
    for p in paths:
        name, at, who, lines = str(p.relative_to(ROOT))[-44:], collections.defaultdict(str), collections.defaultdict(set), p.read_text(encoding="utf-8-sig", errors="replace").split("\n")
        for line, raw in enumerate(lines, 1):
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if isinstance(r, dict):
                at[line], _ = "\n".join(strings(r)), who[line].add(author(r))
        log = px.Log(p)
        n["sessions"] += 1
        # whose words
        heard = {e.line for _, e in log.words}
        n["messages"] += len(heard)
        bad += [("somebody else's words as the user's", name, f"L{x}") for x in sorted(heard) if who[x] == {"other"}]
        bad += [("typed, and not the user's", name, f"L{x}", at[x][:0]) for x, w in sorted(who.items()) if w == {"typed"} and x not in heard and x not in {e.line for e in log.evs if e.who == "user"} and at[x].strip()]
        # quotations
        spelt = {}
        def there(line: int, piece: str) -> bool:
            if line not in spelt:
                spelt[line] = letters(html.unescape(px.ANSI.sub("", at[line]))) + "|" + letters(at[line])
            return letters(piece) in spelt[line]
        for what, text in (("recall", px.recall(log)), ("a small recall", px.recall(log, size=6000)), *([("facts", px.facts(log))] if log.reports else [])):
            for m in QUOTE.finditer(text):
                n["quotations"] += 1
                said = re.sub(r"^\((?:to [\w -]+, L\d+ of its log|the coordinator|answers|in passing)\) ", "", m[2])
                if not all(there(int(m[1]), x) for x in re.split(r"…|\"=\"", said) if len(letters(x)) > 2):
                    bad.append((f"a quotation in {what} that isn't there", name, f"L{m[1]}"))
        # runs
        for r in (x for x in log.timeline if isinstance(x, px.Run) and not x.by):
            n["runs"] += 1
            result = log.results.get(r.call.id)
            if r.state in ("passed", "ended", "failed", "nothing") and not (r.known > r.at[0] and log.evs[r.known].kind in ("result", "say", "file")):
                bad.append(("an end without a result", name, f"L{r.call.line}", r.state))
            if r.tell and r.state in ("passed", "failed") and not OWN_WORDS.match(r.tell):
                body = letters("\n".join(e.text for e in log.evs[r.at[0]: r.known + 1] if e.kind in ("result", "say", "file")))
                if not any(letters(x)[:40] in body for x in (r.tell, r.tell.split(": ", 1)[-1], r.tell.split("; ", 1)[-1])):
                    bad.append(("a line that no output holds", name, f"L{r.call.line}", r.kind))
            if result and result.failed and r.state in ("passed", "ended") and r.kind != "build" and r.call.command and len([x for x in px.shell(r.call.command, r.call.cwd, r.call.tool) if x.argv]) == 1 and not px.BACKGROUND.match(result.text) and not px.MOVED.search(result.text):
                bad.append(("a command alone, with an error, and green", name, f"L{r.call.line}", r.kind))
            states = [y.state for _, get in r.stages if (y := get())]
            if any(x == "failed" and y in ("passed", "ended", "unclear") for x, y in zip(states, states[1:])):
                bad.append(("red, and later no longer", name, f"L{r.call.line}", states))
        # what stands behind a report
        cut_ = random.Random(name).sample(log.reports[:-1], min(2, len(log.reports) - 1)) if len(log.reports) > 1 and not p.with_suffix("").exists() else []
        for i in cut_:
            n["reports in the middle"] += 1
            with tempfile.TemporaryDirectory() as tmp:
                q = Path(tmp) / p.name
                q.write_text("\n".join(lines[: log.evs[i].line]) + "\n", encoding="utf-8")
                x, y = (px.facts(log_, log.evs[i].line).replace(str(p), "").replace(" (perhaps)", "").split("\nWHAT CAME NEXT")[0].splitlines() for log_ in (log, px.Log(q)))
            differ = [z for z in x if z not in y and "its end came into the log later" not in z and not z.startswith("  other scripts")]
            bad += [("the sheet changes with what stands behind it", name, f"L{log.evs[i].line}", differ[0][:0], len(differ))] if differ else []
    return report("real", ", ".join(f"{v} {k}" for k, v in n.items()), bad)


CHECKS = {"cover": cover, "cut": cut, "select": select, "jobs": jobs, "forms": forms, "real": real}


def main() -> int:
    global px, T, SHOW
    ap = argparse.ArgumentParser(description="Rules that have to hold for every log, tried on made-up and on real ones. No model, no network.")
    ap.add_argument("checks", nargs="*", help=f"some of {', '.join(CHECKS)}; without one all but real")
    ap.add_argument("--px", type=Path, default=SKILL / "px.py")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--part", default="0/1", help="0/4: the first of four parts of `forms` and `real`")
    ap.add_argument("--show", type=int, default=SHOW, help="how many broken cases of each kind")
    a = ap.parse_args()
    if unknown := [x for x in a.checks if x not in CHECKS]:
        ap.error(f"no such check: {', '.join(unknown)}")
    T = load("test_px", SKILL / "tests/test_px.py")  # with the px.py that it knows
    SHOW, px = a.show, load("px", a.px.resolve())
    T.px = px
    new, start = 0, time.time()
    for name in a.checks or [x for x in CHECKS if x != "real"]:
        new += CHECKS[name](a)
    print(f"{time.time() - start:.0f} s, " + (f"{new} more than known" if new else "nothing new"))
    return int(bool(new))


if __name__ == "__main__":
    sys.exit(main())
