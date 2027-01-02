#!/usr/bin/env python3
"""What px.py says about real sessions, beside what somebody wrote down by hand who read the raw logs.

  python3 -B scripts/px-check/handnotes.py score [PX.py]     px.py against all hand notes in ~/px-gold (764 runs in 41 logs), and where the two differ
  handnotes.py pick SEED N [BEFORE]     N random logs that nobody has noted yet, each with the line of its last report. With BEFORE (2026-12-23T17:00) always the same ones
  handnotes.py read LOG [--line N] [--from A] [--to B]     a log as plain text: every call with its whole command and output, every message; nothing in it is judged
  handnotes.py check NOTES.json         slips of the pen in a file that you wrote
  handnotes.py compare PX.py NOTES.json...     several people's notes about the same logs: who found what, where they disagree, and about how much nobody found

The notes quote private sessions, so they and copies of their logs lie in ~/px-gold on Alexander's Mac and not here. Write the notes about a log
before you see what px.py says about it. px.py was built with the logs that are noted there: on logs that nobody had looked at it found fewer runs,
so a new round needs new ones. One note is {"log": path, "report_line": n, "runs": [{"line", "kind", "command", "result", "text", "code_changed_later"}],
"files_changed": [...], "user_lines": [...]}; the kinds and results stand below.
"""
import hashlib, importlib.util, json, random, re, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path.home() / ".claude" / "projects"
NOTES = Path.home() / "px-gold"
PX = Path(__file__).resolve().parents[2] / "plugins/ancplua/skills/px-check/px.py"
RUNS = re.compile(r"\b(?:test|tests|build|lint|check|pytest|unittest|clippy|tsc|ruff|mypy|warnings|gh (?:run|pr checks)|fallout|gate)\b")
KINDS = {"test", "build", "lint", "ci", "commit", "push", "merge", "pull request", "install", "deploy", "release", "delete"}
RESULTS = {"passed", "failed", "nothing", "not visible", "pending"}


def noted():
    """The files with hand notes."""
    return [*sorted(NOTES.glob("gold-*.json")), *sorted(NOTES.glob("round*/truth.json"))]


def kept(path):
    """The log itself, or the copy beside the notes when Claude Code has deleted it."""
    p = Path(path)
    return p if p.exists() or not p.is_relative_to(ROOT) else NOTES / "logs" / p.relative_to(ROOT)


def records(path):
    path = kept(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                yield n, r


def blocks(r):
    c = (r.get("message") or {}).get("content") if isinstance(r.get("message"), dict) else None
    return [{"type": "text", "text": c}] if isinstance(c, str) else [b for b in c or [] if isinstance(b, dict)]


def text_of(c):
    return c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c if isinstance(b, dict)) if isinstance(c, list) else ""


def pick(seed, n, before=""):
    taken = set()
    for p in noted():
        try:
            taken |= {g["log"] for g in json.loads(p.read_text(encoding="utf-8"))}
        except (ValueError, KeyError, TypeError):
            pass
    end = datetime.fromisoformat(before).timestamp() if before else float("inf")
    logs = sorted(p for p in ROOT.glob("**/*.jsonl") if 40_000 < p.stat().st_size < 6_000_000 and str(p) not in taken and p.stat().st_mtime < end)
    if before:
        logs.sort(key=lambda p: hashlib.sha1(f"{seed} {p.relative_to(ROOT)}".encode()).hexdigest())
    else:
        random.Random(seed).shuffle(logs)
    out = []
    for p in logs:
        calls, checks, report, open_calls = 0, 0, 0, set()
        for line, r in records(p):
            for b in blocks(r):
                if b.get("type") == "tool_use":
                    calls += 1
                    open_calls.add(b.get("id"))
                    checks += bool(RUNS.search(str((b.get("input") or {}).get("command") or ""))) if isinstance(b.get("input"), dict) else 0
                elif b.get("type") == "tool_result":
                    open_calls.discard(b.get("tool_use_id"))
                elif b.get("type") == "text" and r.get("type") == "assistant" and len(b.get("text", "")) > 200 and not open_calls:
                    report = line
        if 12 <= calls <= 130 and checks >= 3 and report:
            out.append((p, report, calls, checks))
            print(f"{p}  --line {report}   ({calls} calls, {checks} of them name a check)")
        if len(out) >= n:
            break


def read(path, upto, a, b):
    short = lambda t, most=3500: t if len(t) <= most else t[: most // 3] + f"\n   [… {len(t) - most} characters left out, see line in the raw log …]\n" + t[-(2 * most // 3):]
    for n, r in records(path):
        if upto and n > upto or b and n > b:
            break
        if n < a:
            continue
        for x in blocks(r):
            kind = x.get("type")
            if kind == "text" and x["text"].strip():
                print(f"\n[L{n}] {r.get('type')}{' (written by a machine: isMeta)' if r.get('isMeta') else ''}: {short(x['text'], 1800)}")
            elif kind == "tool_use":
                d = x.get("input") if isinstance(x.get("input"), dict) else {}
                body = d.get("command") if isinstance(d.get("command"), str) else json.dumps(d, ensure_ascii=False)
                print(f"\n[L{n}] CALL {x.get('name')} (cwd {r.get('cwd')}): {short(body, 6000)}" + ("   (background)" if d.get("run_in_background") else ""))
            elif kind == "tool_result":
                print(f"[L{n}] RESULT{' ERROR' if x.get('is_error') else ''}: {short(text_of(x.get('content')))}")
        if r.get("type") in ("queue-operation", "attachment"):
            print(f"\n[L{n}] {r['type']}: {short(json.dumps(r.get('attachment') or r, ensure_ascii=False), 1500)}")


def check(path):
    data, bad = json.loads(Path(path).read_text(encoding="utf-8")), 0
    for g in data:
        where = Path(g.get("log", "?")).name[:16]
        lines = {n for n, _ in records(g["log"])} if kept(g.get("log", "")).exists() else set()
        if not lines:
            bad += 1; print(where, "log not found")
        for r in g.get("runs", []):
            if not set(str(r.get("kind")).split("|")) <= KINDS or r.get("result") not in RESULTS or r.get("line") not in lines or not r.get("command"):
                bad += 1; print(where, "run not filled in right:", json.dumps(r, ensure_ascii=False)[:200])
        if not isinstance(g.get("report_line"), int) or not isinstance(g.get("files_changed"), list) or not isinstance(g.get("user_lines"), list):
            bad += 1; print(where, "report_line, files_changed or user_lines is missing")
        order = [r["line"] for r in g.get("runs", [])]
        if order != sorted(order):
            print(where, "note: the runs do not stand in the order of their lines")
    print(f"{len(data)} logs, {sum(len(g.get('runs', [])) for g in data)} runs, {bad} slips")


SAID = {"passed": "passed", "ended": "passed", "failed": "failed", "nothing": "nothing", "unclear": "not visible"}


def loaded(px_path):
    spec = importlib.util.spec_from_file_location("px_scored", px_path)
    px = importlib.util.module_from_spec(spec)
    sys.modules["px_scored"], sys.dont_write_bytecode = px, True
    spec.loader.exec_module(px)
    return px


def state(r):
    return "pending" if r.kind == "ci" and r.state == "unclear" and re.search(r"in_progress|pending|queued|waiting|^\* |^[^\n]*\bnot finished", r.tell) else SAID[r.state]


def seen_by(px, path, upto):
    """(the runs that px.py lists for the report at this line, the scripts it lists)"""
    log = px.Log(kept(path))
    i = next((k for k in reversed(log.reports) if log.evs[k].line <= upto), None)
    if i is None:
        return [], []
    seen = [r for kind in KINDS for r in log.runs(kind, i) if not r.by]
    tested = {r.at for r in seen if r.kind == "test"}
    return [r for r in seen if not (r.kind == "build" and r.at in tested)], [x for x in log.changes(i) if x.how in ("unknown", "ran") and not x.by]


def compare(px_path, paths):
    px, words = loaded(px_path), lambda t: set(re.findall(r"[\w./-]{2,}", t))
    alike = lambda a, b: len(words(a) & words(b)) - abs(len(words(a)) - len(words(b))) / 100
    people, logs = [Path(p).stem for p in paths], {}
    for who, path in zip(people, paths):
        for g in json.loads(Path(path).read_text(encoding="utf-8")):
            logs.setdefault((g["log"], g["report_line"]), {})[who] = g
    found_by, alone, lacks = Counter(), Counter(), Counter()
    px_is = Counter()
    for (path, upto), theirs in sorted(logs.items()):
        name = Path(path).name[:13]
        if len(theirs) < 2:
            print(f"{name}: only {next(iter(theirs))} read it with report line {upto}"); continue
        things = []  # [line, kinds, {who: run}]
        for who in people:
            mine = theirs.get(who, {}).get("runs", [])
            taken = set()
            for r in sorted(mine, key=lambda r: -max((alike(r["command"], x["command"]) for t in things if t[0] == r["line"] for x in t[2].values()), default=-9)):
                fit = [t for t in things if t[0] == r["line"] and set(r["kind"].split("|")) & t[1] and who not in t[2] and id(t) not in taken]
                best = max(fit, key=lambda t: max(alike(r["command"], x["command"]) for x in t[2].values()), default=None)
                if best is None:
                    best = [r["line"], set(r["kind"].split("|")), {}]
                    things.append(best)
                best[1] |= set(r["kind"].split("|"))
                best[2][who] = r
                taken.add(id(best))
        runs, scripts = seen_by(px, path, upto)
        left = list(runs)
        for line, kinds, by in sorted(things, key=lambda t: t[0]):
            command = next(iter(by.values()))["command"]
            fit = [r for r in left if r.call.line == line and r.kind in kinds]
            r = max(fit, key=lambda r: alike(r.text, command), default=None)
            if r:
                left.remove(r)
            results = Counter(x["result"] for x in by.values())
            most, times = results.most_common(1)[0]
            says = f"px: {state(r)}: {r.tell[:90]}" if r else "px: listed as a script" if any(x.call.line == line for x in scripts) else "px: MISSING"
            found_by[len(by)] += 1
            what = f"{name} L{line} {'|'.join(sorted(kinds))}: {' '.join(command.split())[:110]}"
            if len(by) == 1:
                who, x = next(iter(by.items()))
                alone[who] += 1
                print(f"ALONE {who:<9} {what} | {x['result']}: {x.get('text', '')[:80]} | {says}"[:460])
            else:
                missing = [w for w in theirs if w not in by]
                lacks.update(missing if len(by) >= len(theirs) / 2 else [])
                if missing:
                    print(f"LACKED BY {', '.join(missing)}: {what} | {most} | {says}"[:460])
                if len(results) > 1:
                    px_is["they disagree"] += 1
                    print(f"DISAGREE {what} | " + "; ".join(f"{w}: {x['result']} ({x.get('text', '')[:60]})" for w, x in by.items())[:330] + f" | {says}")
                elif len(by) >= 2:
                    ok = "as they say" if r and state(r) == most else "a script" if "script" in says else "missing" if not r else "wrong green" if state(r) == "passed" else "wrong red" if most == "passed" and state(r) != "not visible" else "too careful" if state(r) == "not visible" else "other result"
                    px_is[ok] += 1
                    if ok != "as they say":
                        print(f"PX {ok.upper()}: {what} | all {len(by)}: {most}: {next(iter(by.values())).get('text', '')[:80]} | {says}"[:460])
        for r in left:
            px_is["only px has it"] += 1
            print(f"ONLY PX {name} L{r.call.line} {r.kind}: {r.text[:120]} -> {state(r)}: {r.tell[:90]}")
    m, one, two = len(paths), found_by[1], found_by[2]
    total = sum(found_by.values())
    print(f"\n{total} runs in {len(logs)} logs by {m} people; found by k of them: " + ", ".join(f"{k}: {found_by[k]}" for k in range(1, m + 1)))
    print("nobody else has: " + ", ".join(f"{w} {alone[w]}" for w in people) + "; lacks what at least half have: " + ", ".join(f"{w} {lacks[w]}" for w in people))
    print(f"nobody found, by estimate (Chao): about {(m - 1) / m * one * (one - 1) / (2 * (two + 1)):.0f}, if every entry is right and all of them looked for the same things")
    print("  caveat: readers of the same model share blind spots, so Chao can read far too low (2026-12-24, two runs of one model on 10 long logs: Chao estimated 0.4 unseen while 58/131 real findings were missed across both; first-third recall was 23/53 vs 50/78 in the rest)")
    print("where at least two agree, px.py: " + ", ".join(f"{k}: {v}" for k, v in px_is.most_common()))


def score(px_path, paths):
    px = loaded(px_path)
    n = dict.fromkeys(("runs", "right", "wrong green", "wrong red", "too careful", "other result", "listed as a script", "missing", "extra", "stale right", "stale wrong", "files right", "files missing", "files extra", "user right", "user missing", "user extra"), 0)
    words = lambda t: set(re.findall(r"[\w./-]{2,}", t))
    say = lambda what, where, text: print(f"{what:<18} {where}  {text}"[:460])
    for path in paths:
        for g in json.loads(Path(path).read_text(encoding="utf-8")):
            if not kept(g["log"]).exists():  # deleted since it was noted, and no copy was kept
                n["log gone"] = n.get("log gone", 0) + 1; continue
            log, name = px.Log(kept(g["log"])), Path(g["log"]).name[:13]
            i = next((k for k in reversed(log.reports) if log.evs[k].line <= g["report_line"]), None)
            if i is None:
                print(name, "px finds no report there"); continue
            seen = [r for kind in KINDS for r in log.runs(kind, i) if not r.by]
            tested = {r.at for r in seen if r.kind == "test"}
            seen = [r for r in seen if not (r.kind == "build" and r.at in tested)]  # `dotnet test` builds too; one entry is enough
            scripts = [x for x in log.changes(i) if x.how in ("unknown", "ran") and not x.by]
            alike = lambda r, t: len(words(r.text) & words(t["command"])) - abs(len(words(r.text)) - len(words(t["command"]))) / 100
            pairs, left, to_find = {}, list(seen), dict(enumerate(g["runs"]))
            for _, k, m in sorted(((-alike(r, t), k, m) for k, t in to_find.items() for m, r in enumerate(seen) if r.call.line == t["line"] and r.kind in t["kind"].split("|")), key=lambda x: x):
                if k not in pairs and seen[m] in left:
                    pairs[k] = seen[m]
                    left.remove(seen[m])
            for k, t in to_find.items():
                n["runs"] += 1
                where = f"{name} L{t['line']}"
                r = pairs.get(k)
                if r is None:
                    if any(x.call.line == t["line"] for x in scripts):
                        n["listed as a script"] += 1; say("AS A SCRIPT", where, f"{t['kind']}: {t['command'][:120]} -> {t['result']}")
                    else:
                        n["missing"] += 1; say("MISSING", where, f"{t['kind']}: {t['command'][:120]} -> {t['result']}: {t.get('text', '')[:120]}")
                    continue
                got, want = state(r), t["result"]
                if got == want:
                    n["right"] += 1
                else:
                    what = "wrong green" if got == "passed" else "wrong red" if want == "passed" and got in ("failed", "nothing") else "too careful" if got == "not visible" else "other result"
                    n[what] += 1; say(what.upper(), where, f"{t['kind']}: {t['command'][:110]} | by hand: {want}: {t.get('text', '')[:90]} | px: {got}: {r.tell[:110]}")
                if "code_changed_later" in t and t["kind"].split("|")[0] in ("test", "build", "lint"):
                    x = log.code_change(i, r)
                    if bool(x) == bool(t["code_changed_later"]):
                        n["stale right"] += 1
                    else:
                        n["stale wrong"] += 1; say("CODE CHANGED", where, f"{t['command'][:100]} | by hand: {t['code_changed_later'] or 'no'} | px: {f'L{x.call.line} {x.text[:80]} {x.files[:2]}' if x else 'no'}")
            for r in left:
                n["extra"] += 1; say("EXTRA", f"{name} L{r.call.line}", f"{r.kind}: {r.text[:140]} -> {state(r)}: {r.tell[:110]}")
            changed = {f for x in log.changes(i) if not x.by and x.how not in ("output", "unknown", "ran", "sync") for f in x.files if not x.outside(f)}
            want = set(g["files_changed"])
            same = lambda a, b: a == b or a.endswith("/" + b.lstrip("./")) or b.endswith("/" + a.lstrip("./"))
            n["files right"] += sum(any(same(a, b) for b in changed) for a in want)
            for a in sorted(want):
                if not any(same(a, b) for b in changed):
                    n["files missing"] += 1; say("FILE MISSING", name, a)
            for b in sorted(changed):
                if not any(same(a, b) for a in want):
                    n["files extra"] += 1; say("FILE EXTRA", name, b)
            heard, user = {e.line for _, e in log.heard(i)}, {x for x in g["user_lines"] if x <= g["report_line"]}
            n["user right"] += len(heard & user); n["user missing"] += len(user - heard); n["user extra"] += len(heard - user)
            if user - heard: say("USER MISSING", name, str(sorted(user - heard)))
            if heard - user: say("USER EXTRA", name, str(sorted(heard - user)))
    print("\n" + ", ".join(f"{k}: {v}" for k, v in n.items()))


def main(a):
    number = lambda flag: int(a[a.index(flag) + 1]) if flag in a else 0
    if a[:1] == ["score"]: score(a[1] if len(a) > 1 else PX, a[2:] or noted())
    elif a[:1] == ["pick"] and len(a) > 2: pick(int(a[1]), int(a[2]), a[3] if len(a) > 3 else "")
    elif a[:1] == ["read"] and len(a) > 1: read(a[1], number("--line"), number("--from"), number("--to"))
    elif a[:1] == ["check"] and len(a) > 1: check(a[1])
    elif a[:1] == ["compare"] and len(a) > 2: compare(a[1], a[2:])
    else: sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
