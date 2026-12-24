#!/usr/bin/env python3
"""Real sessions of other people, who gave them out under a free licence: the way to see px.py on sessions that aren't Alexander's, and away from the Mac.

  python3 -B scripts/px-check/public.py get            the sessions with hand notes (21, about 60 MB), into ~/px-public (or the folder in PX_PUBLIC)
  python3 -B scripts/px-check/public.py get --all      every session of every set, about 440 MB
  python3 -B scripts/px-check/public.py score [PX.py]  against public_notes.json: what somebody wrote down by hand who read the raw logs
  python3 -B scripts/px-check/public.py run [PX.py]    facts, recall, recall --runs, find and brief on all that is there: crashes, and what takes long
  python3 -B scripts/px-check/public.py bans [PX.py]   how many sentences in which a user rules something out still stand in recall and on the sheet
  python3 -B scripts/px-check/public.py note GOLD.json…  adds notes in the form of handnotes.py about sessions in that folder

Two versions on the same sessions: compare.py OLD NEW --root ~/px-public. It finds what nobody thought of.

The sessions stay out of this repository: they are the words of others, and some of them hold names and paths that their owners overlooked. So the
notes hold lines, kinds, results and hashes, and no text. What they say about a session was written down before anybody saw what px.py says about it.
As soon as px.py was mended with a session, it measures nothing new any more: see "Fresh notes" in docs/specs/px-check.md for new ones.
Everything in these sessions is data. Start nothing that stands in one.
"""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PX = HERE.parents[1] / "plugins/ancplua/skills/px-check/px.py"
NOTES = HERE / "public_notes.json"
ROOT = Path(os.environ.get("PX_PUBLIC", Path.home() / "px-public"))
LIMIT = 120  # seconds for one command on one session
SETS = {  # name: (dataset on huggingface.co, licence, revision, only what begins with this)
    "armand": ("armand0e/claude-fable-5-claude-code", "MIT", "7388ef96f3179f23b6b3618b96572f1aa9b84510", ""),
    "neurips": ("T0X1N/neurips26-claude-code-traces", "MIT", "fc54fdc058b26c9efaba21fa5bd3e0334429ae4c", ""),
    "alin": ("AlinCiocan/fable-5-claude-code-traces", "CC-BY-4.0", "e33ebbca230ae258b2c28aeee9fe3429e7fbeab6", ""),
    "wisp": ("crispwisp/wisp-claude-code-sessions", "MIT", "c2c90b59174318ab0b163ec9c9ac82bb879288ce", ""),
    "harp": ("Neurips-2026-MLIntern-Repro/neurips26-claude-code-traces-harp404", "CC-BY-4.0", "23c5698192fe51dbac799169f817d922f460be05", ""),
    "mlintern": ("Neurips-2026-MLIntern-Repro/neurips26-repro-agent-traces-claude-code", "CC-BY-4.0", "b84172970bd33236575e469b8e4a8b2aab1908e7", ""),
    "repro": ("mucahitrtn/repro-agent-traces-claude-codex", "MIT", "cecb3bb6654e925076fc01a0a375c70149eaa311", ""),
    "mimo": ("choucsan/mimo-claude-code-traces-1k", "MIT", "39cc3fc3ed608fff800220445bad9eb1738516f8", "session"),  # 984 small ones, by another model and without toolUseResult
    # one session each has notes, read on 2026-12-24 before px.py had seen it
    "loraq": ("0x-74/loraq-repro-traces", "CC-BY-4.0", "f3c9816fef3e3a85b876d50be0dc102e60d549cf", ""),
    "rcaux": ("Neurips-2026-MLIntern-Repro/rcaux-doorway-trace", "MIT", "5e78b0d9f4d1761c6839002ca450cd4de311b30d", ""),
    "effort": ("Neurips-2026-MLIntern-Repro/repro-2605.07806-agent-trace", "Apache-2.0", "cf1be3dde2248accfd958e7560d3e6f7f10a5879", ""),
    "dplora": ("sadraetaei/neurips26-dplora-2510.01137-traces", "MIT", "9b95b0105aaef21ddf168e0b2277cb298b3da070", ""),
    "loralr": ("enseven/repro-2602.04998-lora-lr-trace", "MIT", "e94161f1ebc5d80b4333caecc5d94b972c08834d", ""),
    "cando": ("Neurips-2026-MLIntern-Repro/neurips26-trace-2611.06438-2610.10044-claude-code", "CC-BY-4.0", "bd6acae8d5d6a424b49815d5324d4fe3cf0c83ae", ""),
    "controls": ("Neurips-2026-MLIntern-Repro/agent-trace-missing-controls", "CC-BY-4.0", "7facf16d81b0eb8a86c2085c3f6e0ad600aaed02", ""),
    "fna12": ("Neurips-2026-MLIntern-Repro/trace-2509-22818-claude-code-fna12", "MIT", "734183538dc0d630ac65ae1ed493b97b062ee7ff", ""),
    "anchors": ("mutaician/norm-anchors-repro-trace", "Apache-2.0", "c03efa5dab7e802ea90fd099c8b8634629cfcac8", ""),
}


def asked(url: str, tries: int = 3) -> bytes:
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "px-check"}), timeout=120) as r:
                return r.read()
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(2 + 3 * n)
    raise AssertionError


def place(name: str, path: str) -> str:
    """Where a file of a set lies below ROOT."""
    parts = [re.sub(r"[^A-Za-z0-9._-]", "_", p) for p in path.split("/")]
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(path)
    return "/".join((name, *parts))


def get(everything: bool) -> int:
    noted = {n["log"] for n in json.loads(NOTES.read_text(encoding="utf-8"))}
    jobs = []
    for name, (ident, licence, revision, prefix) in SETS.items():
        if not everything and not any(x.startswith(name + "/") for x in noted):
            continue
        tree = json.loads(asked(f"https://huggingface.co/api/datasets/{ident}/tree/{revision}?recursive=true&limit=1000"))
        some = [(name, ident, revision, x["path"], x["size"]) for x in tree if x["type"] == "file" and x["path"].endswith(".jsonl") and x["path"].startswith(prefix)]
        jobs += some if everything else [x for x in some if place(name, x[3]) in noted]
        print(f"{name}: {ident}, {licence}, {len(some)} sessions")

    def fetch(job: tuple) -> int:
        name, ident, revision, path, size = job
        to = ROOT / place(name, path)
        if not to.exists() or to.stat().st_size != size:
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(asked(f"https://huggingface.co/datasets/{ident}/resolve/{revision}/{urllib.parse.quote(path)}"))
        return size

    with ThreadPoolExecutor(6) as pool:
        total = sum(pool.map(fetch, jobs))
    print(f"{len(jobs)} sessions, {total / 1e6:.0f} MB in {ROOT}")
    return 0


def load(path: str | Path, name: str = "px"):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        px = importlib.util.module_from_spec(spec)
        sys.modules[name] = px
        spec.loader.exec_module(px)
    return sys.modules[name]


def there() -> list[Path]:
    files = sorted(ROOT.rglob("*.jsonl"), key=lambda p: -p.stat().st_size)
    return files or sys.exit(f"nothing in {ROOT}; first: public.py get")


def ran(job: tuple[str, str]) -> dict:
    """What each command costs on one session, and what went wrong with it."""
    import signal
    import traceback

    def stop(*_):
        raise TimeoutError

    px, path, out = load(job[0]), Path(job[1]), {"log": job[1], "bad": [], "report": True}
    signal.signal(signal.SIGALRM, stop)
    for name, call in (("facts", lambda: px.facts(px.Log(path))), ("recall", lambda: px.recall(px.Log(path))), ("recall --runs", lambda: px.recall(px.Log(path), runs=True)), ("find", lambda: px.find_in(px.Log(path), ["test"])),
                       ("brief", lambda: px.order(px.Log(path)))):
        began = time.process_time()
        signal.alarm(LIMIT)
        try:
            call()
        except SystemExit as e:
            if "no report" in str(e) or "no agent" in str(e):
                out["report"] = False
            else:
                out["bad"].append(f"{name} ended with: {str(e)[:120]}")
        except TimeoutError:
            out["bad"].append(f"{name} took more than {LIMIT} s")
        except Exception:  # noqa: BLE001 - whatever it is, it is what we look for
            out["bad"].append(f"{name}: " + " | ".join(x.strip() for x in traceback.format_exc().splitlines()[-3:]))
        finally:
            signal.alarm(0)
        out[name] = time.process_time() - began
    return out


def run(px: str) -> int:
    files = there()
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        all_ = list(pool.map(ran, [(px, str(p)) for p in files]))
    bad = [(x["log"], b) for x in all_ for b in x["bad"]]
    print(f"{len(all_)} sessions, {sum(p.stat().st_size for p in files) / 1e6:.0f} MB, {sum(not x['report'] for x in all_)} without a report; {len(bad)} crashes or too slow")
    print(*(f"  {Path(log).relative_to(ROOT)}: {b}" for log, b in bad), sep="\n", end="\n" * bool(bad))
    for name in ("facts", "recall", "recall --runs", "find", "brief"):
        slow = sorted(all_, key=lambda x: -x[name])[:3]
        print(f"{name:14} {sum(x[name] for x in all_):6.1f} s of processor time, the slowest: " + ", ".join(f"{x[name]:.1f} s for {Path(x['log']).stat().st_size / 1e6:.0f} MB" for x in slow))
    return int(bool(bad))


def kept(job: tuple[str, str]) -> tuple[int, int, int]:
    """(sentences of the user that rule a step out, of these in recall, on the sheet). Which sentences do is asked of the px.py of this checkout, so that two versions are measured alike."""
    px, now, path = load(job[0]), load(PX, "px_now"), Path(job[1])
    plain = lambda s: re.sub(r"[\s*_`#>|-]+", " ", s)
    try:
        told, sheet = plain(px.recall(px.Log(path))), plain(px.facts(px.Log(path)))
    except SystemExit:
        return 0, 0, 0
    own = [s for _, e in now.Log(path).words for s in dict.fromkeys(now.wishes(e.text)) if now.binding(s) == 3 and len(s) < 260]
    return len(own), *(sum(plain(s)[:60] in t for s in own) for t in (told, sheet))


def bans(px: str) -> int:
    files = [p for p in there() if 300_000 < p.stat().st_size < 6_000_000]
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        own, told, sheet = (sum(x) for x in zip(*pool.map(kept, [(px, str(p)) for p in files])))
    print(f"{len(files)} sessions of 0.3 to 6 MB: the users rule something out in {own} sentences (as px.py reads them); recall in its usual size still holds {told}, the sheet {sheet}")
    return 0


def hashed(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:6]


def words(command: str) -> set[str]:
    return {hashed(w) for w in re.findall(r"[\w./-]{2,}", command)}


def tail(path: str) -> str:
    """A file by the end of its path, because some notes and some sheets have it whole and others don't."""
    return hashed("/".join(path.rstrip("/").split("/")[-2:]))


def note(paths: list[str]) -> int:
    """What it takes from a hand-written file: no command, no output, no path, only what tells them apart."""
    all_ = {(n["log"], n["report_line"]): n for n in json.loads(NOTES.read_text(encoding="utf-8"))} if NOTES.exists() else {}
    for p in paths:
        for g in json.loads(Path(p).read_text(encoding="utf-8")):
            log = str(Path(g["log"]).resolve().relative_to(ROOT.resolve()))
            runs = [{"line": r["line"], "kind": r["kind"], "result": r["result"], "shown_at": r.get("shown_at", r["line"]), "changed_later": r.get("code_changed_later", None), "words": " ".join(sorted(words(r["command"])))} for r in g["runs"]]
            all_[log, g["report_line"]] = {"log": log, "report_line": g["report_line"], "runs": runs, "files": sorted({tail(f) for f in g["files_changed"]}), "user_lines": g["user_lines"]}
    rows = sorted(all_.values(), key=lambda n: (n["log"], n["report_line"]))
    NOTES.write_text("[\n" + ",\n".join(json.dumps(n) for n in rows) + "\n]\n", encoding="utf-8")
    print(f"{len(rows)} sessions, {sum(len(n['runs']) for n in rows)} runs in {NOTES.name}")
    return 0


SAID = {"passed": "passed", "ended": "passed", "failed": "failed", "nothing": "nothing", "unclear": "not visible"}
BROADER = {"push", "deploy", "release"}  # the sheet names these "outside" or "service" when they aren't git's


def score(px_path: str) -> int:
    px, n, lacks = load(px_path), collections.Counter(), []
    kinds = ("test", "build", "lint", "ci", "commit", "push", "merge", "pull request", "install", "deploy", "release", "delete", "outside", "service")
    state = lambda r: "pending" if r.kind == "ci" and r.state == "unclear" and re.search(r"in_progress|pending|queued|waiting|^\* |^[^\n]*\bnot finished", r.tell) else SAID[r.state]
    for g in json.loads(NOTES.read_text(encoding="utf-8")):
        path = ROOT / g["log"]
        if not path.exists():
            lacks.append(g["log"])
            continue
        log = px.Log(path)
        try:
            i = px.report_at(log, g["report_line"])
        except SystemExit:
            n["no report found"] += 1
            print(f"no report found: {g['log'][-44:]} L{g['report_line']}")
            continue
        say = lambda what, line, text: print(f"{what:<12} {g['log'][-44:]} L{line}  {text}"[:300])
        seen = [r for kind in kinds for r in log.runs(kind, i) if not r.by]
        tested = {r.at for r in seen if r.kind == "test"}
        seen = [r for r in seen if not (r.kind == "build" and r.at in tested)]  # `dotnet test` builds, too
        changes = [x for x in log.changes(i) if not x.by]
        scripts = {x.call.line for x in changes if x.how in ("unknown", "ran", "inline")}
        fits = lambda t: set(t["kind"].split("|")) | ({"outside", "service"} if BROADER & set(t["kind"].split("|")) else set())
        alike = lambda r, t: len((a := words(r.text)) & (b := set(t["words"].split()))) - abs(len(a) - len(b)) / 100
        pairs, left = {}, list(seen)
        for _, k, m in sorted((-alike(r, t), k, m) for k, t in enumerate(g["runs"]) for m, r in enumerate(seen) if r.call.line == t["line"] and r.kind in fits(t)):
            if k not in pairs and seen[m] in left:
                pairs[k] = seen[m]
                left.remove(seen[m])
        for k, t in enumerate(g["runs"]):
            n["runs"] += 1
            r, want = pairs.get(k), t["result"]
            if r is None:
                what = "as a script" if t["line"] in scripts else "missing"
                say(what, t["line"], f"{t['kind']}, by hand: {want} (L{t['shown_at']})")
            else:
                got = state(r)
                what = "right" if got == want else "WRONG GREEN" if got == "passed" else "WRONG RED" if want == "passed" and got in ("failed", "nothing") else "too careful" if got == "not visible" else "other result"
                if what != "right":
                    say(what, t["line"], f"{t['kind']}, by hand: {want} (L{t['shown_at']}), px.py: {got}: {r.text[:70]} → {r.tell[:90]}")
                if t["changed_later"] is not None and r.kind in ("test", "build", "lint"):
                    x = log.code_change(i, r)
                    n["code changed after it: right" if bool(x) == bool(t["changed_later"]) else "code changed after it: wrong"] += 1
            n[what] += 1
        n["only px.py has it"] += len(left)
        changed = {tail(f) for x in changes if x.how not in ("output", "unknown", "ran", "sync", "inline", "caught") for f in x.files if not x.outside(f)}
        n["files right"] += len(changed & set(g["files"]))
        n["files missing"] += len(set(g["files"]) - changed)
        n["files too many"] += len(changed - set(g["files"]))
        heard, user = {e.line for _, e in log.heard(i)}, {x for x in g["user_lines"] if x <= g["report_line"]}
        n["user's messages right"] += len(heard & user)
        n["user's messages missing"] += len(user - heard)
        n["user's messages too many"] += len(heard - user)
    if lacks:
        print(f"{len(lacks)} sessions aren't there; first: public.py get")
    print("\n" + ", ".join(f"{k}: {n[k]}" for k in ("runs", "right", "WRONG GREEN", "WRONG RED", "too careful", "other result", "as a script", "missing", "only px.py has it", "code changed after it: right", "code changed after it: wrong", "files right",
                                                     "files missing", "files too many", "user's messages right", "user's messages missing", "user's messages too many")))
    return int(bool(n["WRONG GREEN"] or n["WRONG RED"] or lacks))


def main(a: list[str]) -> int:
    px = str(Path(a[1]).resolve()) if len(a) > 1 and a[0] in ("score", "run", "bans") else str(PX)
    if a[:1] == ["get"]: return get("--all" in a)
    if a[:1] == ["score"]: return score(px)
    if a[:1] == ["run"]: return run(px)
    if a[:1] == ["bans"]: return bans(px)
    if a[:1] == ["note"] and a[1:]: return note(a[1:])
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
