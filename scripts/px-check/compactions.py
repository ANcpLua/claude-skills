#!/usr/bin/env python3
"""What a compaction takes away in real sessions, and whether Claude goes wrong for it. People read, this only shows them the log and counts their notes.

  python3 -B scripts/px-check/compactions.py cases [--since 2026-12-01]    every compaction in the sessions of this machine, newest first. Writes them to
                                                ~/px-gold/compactions/cases.json; a case keeps its number, new ones are added behind
  compactions.py words CASE [--from LINE]       what the user typed before it, whole, with the line in the log. `kept` still stands in Claude's context word for word
  compactions.py summary CASE                   all that Claude went on with: the summary, what stayed word for word, and the rule files that it got again
  compactions.py after CASE [--from LINE]       what Claude did then, in two parts of 150 entries. Behind them a case ends, also when the session went on
  compactions.py line CASE LINE                 one entry whole, where the others shorten it
  compactions.py check NOTES.json               slips of the pen in your notes
  compactions.py compare A.json B.json          where two readers differ, in numbers and lines
  compactions.py count NOTES.json [--px PX.py]  how much was lost and what it did, and how much of it recall shows at each size
  compactions.py why NOTES.json [--px PX.py]    for each lost point whether recall names it at 24,000 characters, and what kept it out

`words`, `summary`, `after` and `line` print private text: it stays on the machine. The others print numbers only. How to read a case and what a note looks like
stands in reading-compactions.md beside this file. Nothing here uses px.py to find the user's words, so its mistakes don't hide themselves; only `count` does.
"""
import json, re, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import handnotes
from handnotes import blocks, kept as there, records, text_of

FOLDER = handnotes.NOTES / "compactions"
KINDS = ("ban", "wish", "decision", "question", "fact")
STATES = ("kept", "summary", "file", "changed", "missing")
LOST = ("changed", "missing")
HOWS = ("against", "asked", "again", "wrong", "repeated")
FIELDS = {"line", "part", "kind", "state", "needed", "harm", "how", "unsure"}
PART, WINDOW = 150, 300  # entries that `after` shows at once, and in which a harm counts
MACHINE = re.compile(r"\s*(?:<[\w-]+>|<message from=|\[Request interrupted|\[Image: source|Caveat: |This session is being continued)")
ANSWERED = re.compile(r"User has answered your questions|the user said:|The user provided the following reason", re.I)
TRIAL = re.compile(r"/(?:private/)?(?:tmp|var)/")
OWN_TOOL = re.compile(r"px\.py\b[^|;&]*? (?:facts|brief|show|recall|find)\b|\"skill\": \"(?:[\w-]+:)?px-check\"")


def when(r):
    t = r.get("timestamp")
    return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M") if isinstance(t, str) else "?"


def typed(r):
    """What the user typed in this record, or "". A message that came while Claude worked is an attachment, an answer to a question of Claude's is a result."""
    a = r.get("attachment")
    if r.get("type") == "attachment" and isinstance(a, dict) and a.get("type") == "queued_command":
        t = a.get("prompt")
        t = t if isinstance(t, str) else text_of(t)
        return t if (a.get("origin") or {}).get("kind", "human") == "human" and not MACHINE.match(t) else ""
    if r.get("type") != "user" or r.get("isMeta") or r.get("isCompactSummary") or r.get("isSidechain"):
        return ""
    results = [text_of(b.get("content")) for b in blocks(r) if b.get("type") == "tool_result"]
    if results:
        return "\n".join(t for t in results if ANSWERED.search(t[:4000]))
    t = "\n".join(b.get("text", "") for b in blocks(r) if b.get("type") == "text")
    origin = r.get("origin")
    return t if t.strip() and not MACHINE.match(t) and (not isinstance(origin, dict) or origin.get("kind", "human") == "human") else ""


def stays(r, line_of):
    """The lines that a compaction leaves in the context word for word."""
    d = r.get("compactMetadata") or {}
    ids = (d.get("preservedMessages") or {}).get("uuids")
    if ids:
        return {line_of[x] for x in ids if x in line_of}
    ends = [line_of.get(x) for x in ((d.get("preservedSegment") or {}).get(k) for k in ("headUuid", "tailUuid"))]
    return set(range(ends[0], ends[1] + 1)) if all(ends) else set()


def find(path):
    """The compactions of one log."""
    out, line_of, words, last, trial, own = [], {}, [], 0, True, re.compile(re.escape(Path(path).stem) + r"(?:\.jsonl|\*)")
    for n, r in records(path):
        last = n
        if r.get("isSidechain"):
            return []
        if isinstance(r.get("cwd"), str):
            trial = trial and bool(TRIAL.match(r["cwd"]))
        if r.get("uuid"):
            line_of.setdefault(r["uuid"], n)
        if r.get("subtype") == "compact_boundary":
            here = stays(r, line_of)
            out.append({"log": str(path), "cut": n, "summary": 0, "end": 0, "at": when(r), "trigger": (r.get("compactMetadata") or {}).get("trigger", "?"), "model": "",
                        "typed": len(words), "kept": sorted(here & set(words)), "calls": 0, "looked": 0, "looked_after": 0})
            if len(out) > 1:
                out[-2]["end"] = n - 1
        elif r.get("isCompactSummary") and out and not out[-1]["summary"]:
            out[-1]["summary"] = n
        elif out and r.get("type") == "assistant":
            c = out[-1]
            c["model"] = c["model"] or (r.get("message") or {}).get("model", "")
            for b in blocks(r):
                if b.get("type") == "tool_use":
                    asked = json.dumps(b.get("input"), ensure_ascii=False)
                    if not c["looked"] and (own.search(asked) or OWN_TOOL.search(asked)):
                        c["looked"], c["looked_after"] = n, c["calls"]
                    c["calls"] += 1
        if typed(r):
            words.append(n)
    if out:
        out[-1]["end"] = last
    return [] if trial else [c for c in out if c["typed"] and c["summary"] and c["calls"]]


def cases(since=""):
    path = FOLDER / "cases.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    have = {(c["log"], c["cut"]): c for c in known}
    fresh = []
    for p in handnotes.ROOT.glob("**/*.jsonl"):
        with open(p, "rb") as f:
            if not any(b"compact_boundary" in x for x in f):
                continue
        for c in find(p):
            old = have.get((c["log"], c["cut"]))
            if old:
                old.update(c)  # the session may have gone on
            elif c["at"] >= since:
                fresh.append(c)
    for c in sorted(fresh, key=lambda c: c["at"], reverse=True):
        known.append({"case": len(known) + 1, **c})
    FOLDER.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    session = {}
    print("case  session  when              typed before  kept word for word  calls after  looked into the log after")
    for c in known:
        s = session.setdefault(c["log"], len(session) + 1)
        print(f"{c['case']:>4}  {s:>7}  {c['at']}  {c['typed']:>12}  {len(c['kept']):>18}  {c['calls']:>11}  {str(c['looked_after']) + ' calls' if c['looked'] else 'never'}")
    print(f"{len(known)} compactions in {len({c['log'] for c in known})} sessions, {len(fresh)} of them new; {sum(bool(c['looked']) for c in known)} looked, {sum(bool(c['looked']) and c['looked_after'] < 10 for c in known)} within 10 calls")


def case(n):
    for c in json.loads((FOLDER / "cases.json").read_text(encoding="utf-8")):
        if c["case"] == n:
            return c
    sys.exit(f"there is no case {n}")


def short(t, most):
    t = t.strip()
    return t if len(t) <= most else f"{t[: most * 2 // 3]} [… {len(t) - most} characters, whole in the raw log …] {t[-most // 3:]}"


def indent(t):
    return "\n".join("   " + x for x in t.strip().splitlines())


def words(c, start):
    said, at, here = "", 0, set(c["kept"])
    for n, r in records(c["log"]):
        if n >= c["cut"]:
            break
        t = typed(r)
        if t and n >= start:
            print(f"\n[L{n}] {when(r)}{'  kept' if n in here else ''}")
            if said:
                print(f"   (Claude just before, L{at}: … {' '.join(said.split())[-600:]})")
            print(indent(short(t, 6000)))
            said = ""
        elif r.get("subtype") == "compact_boundary":
            print(f"\n[L{n}] {when(r)}  ---- an earlier compaction ----")
        elif r.get("type") == "assistant":
            text = "\n".join(b.get("text", "") for b in blocks(r) if b.get("type") == "text")
            said, at = (text, n) if text.strip() else (said, at)
    print(f"\n{c['typed']} messages before the compaction at L{c['cut']}, {len(c['kept'])} of them kept word for word")


def shown(r, most_text=2500, most_call=700, most_result=300, most_user=4000):
    """An entry as `after` prints it: [(who, text)]. Empty when it holds nothing that anybody said or did."""
    if typed(r):
        return [("USER", short(typed(r), most_user))]
    if r.get("type") not in ("assistant", "user") or r.get("isMeta") or r.get("isCompactSummary"):
        return []
    out = []
    for b in blocks(r):
        if b.get("type") == "text" and r["type"] == "assistant" and b["text"].strip():
            out.append(("CLAUDE", short(b["text"], most_text)))
        elif b.get("type") == "tool_use":
            d = b.get("input") if isinstance(b.get("input"), dict) else {}
            out.append((f"CALL {b.get('name')}", short(d["command"] if isinstance(d.get("command"), str) else json.dumps(d, ensure_ascii=False), most_call)))
        elif b.get("type") == "tool_result":
            out.append(("RESULT" + " ERROR" * bool(b.get("is_error")), short(text_of(b.get("content")), most_result)))
    return out


def entry(n, r, what):
    print(f"\n[L{n}] {when(r)}")
    print("\n".join(indent(f"{who}: {text}") for who, text in what))


def plain(r):
    return "\n".join(b.get("text", "") for b in blocks(r) if b.get("type") == "text")


def summary(c):
    line_of, kept_lines, before, text, files = {}, set(), [], "", []
    for n, r in records(c["log"]):
        if r.get("uuid"):
            line_of.setdefault(r["uuid"], n)
        if n < c["cut"]:
            before.append((n, r))
        elif n == c["cut"]:
            kept_lines = stays(r, line_of)
        elif n == c["summary"]:
            text = plain(r)
        elif n > c["end"] or text and r.get("type") == "assistant":
            break
        elif r.get("type") == "attachment" and (r.get("attachment") or {}).get("type") == "instructions":
            files += r["attachment"].get("files", [])  # in front of the summary or behind it, but before Claude's first word
    print(text)
    print(f"\n==== Besides the summary these stayed word for word (texts only, {len(kept_lines)} entries in all) ====")
    for n, r in before:
        if n in kept_lines and (what := [w for w in shown(r, 6000, most_user=6000) if w[0] in ("USER", "CLAUDE")]):
            entry(n, r, what)
    print("\n==== Rule files that Claude got again ====")
    for f in files:
        print(f"\n---- {f.get('path')}\n{f.get('content') or f.get('text') or ''}")


def window(c):
    """The entries behind the summary in which a harm counts: [(line, record, what it shows)]."""
    out = []
    for n, r in records(c["log"]):
        if n > c["end"] or len(out) == WINDOW:
            break
        if n > c["summary"] and (what := shown(r)):
            out.append((n, r, what))
    return out


def after(c, start):
    rows = [x for x in window(c) if x[0] >= start]
    for n, r, what in rows[:PART]:
        entry(n, r, what)
    print(f"\n(more: after {c['case']} --from {rows[PART][0]})" if len(rows) > PART else f"\n(the end of case {c['case']})")


def line(c, wanted):
    for n, r in records(c["log"]):
        if n == wanted:
            entry(n, r, shown(r, 10**7, 10**7, 10**7, 10**7) or [("SUMMARY", plain(r)) if r.get("isCompactSummary") else ("OTHER", json.dumps(r.get("attachment") or r, ensure_ascii=False)[:20000])])


def load(path):
    return {g["case"]: g for g in json.loads(Path(path).read_text(encoding="utf-8"))}


def check(path):
    bad, notes = 0, json.loads(Path(path).read_text(encoding="utf-8"))
    for g in notes:
        n = g.get("case")
        c = case(n)
        mine = {x for x, r in records(c["log"]) if x < c["cut"] and typed(r)}
        who = {x: {w.split()[0] for w, _ in what} for x, _, what in window(c)}
        points = g.get("points", [])
        seen = Counter((p.get("line"), p.get("part", 1)) for p in points)
        slips = [] if isinstance(g.get("looked"), int) and (not g["looked"] or "CALL" in who.get(g["looked"], ())) else [("", "looked: the line of a call of Claude's in this case, or 0")]
        for p in points:
            harm, how, needed = p.get("harm"), p.get("how"), p.get("needed")
            slips += [(f" L{p.get('line')}", w) for w, ok in (
                (f"fields: only {', '.join(sorted(FIELDS))}", set(p) <= FIELDS), ("line: the user typed nothing there before the compaction", p.get("line") in mine),
                ("part: number the points of one message 1, 2, 3", seen[p.get("line"), p.get("part", 1)] == 1), (f"kind: one of {', '.join(KINDS)}", p.get("kind") in KINDS),
                (f"state: one of {', '.join(STATES)}", p.get("state") in STATES), ("state: kept is for the messages that `words` marks as kept, and for all of them", (p.get("state") == "kept") == (p.get("line") in c["kept"])),
                ("needed: 0, or a line that `after` shows, and with a harm that line or one before it", needed in who and (not harm or needed <= harm) or needed == 0 and not harm),
                (f"how: one of {', '.join(HOWS)} with a harm, else empty", how in HOWS if harm else not how),
                ("harm: 0, or a line that `after` shows, the user's for `repeated` and Claude's for the rest", harm == 0 or bool(who.get(harm, set()) & ({"USER"} if how == "repeated" else {"CLAUDE", "CALL"}))),
                ("unsure: point, state, needed or harm", p.get("unsure", "point") in ("point", "state", "needed", "harm"))) if not ok]
        bad += len(slips)
        for where, w in slips:
            print(f"case {n}{where}: {w}")
    print(f"{len(notes)} cases, {sum(len(g.get('points', [])) for g in notes)} points, {bad} slips")


def compare(a, b):
    one, two, n = load(a), load(b), Counter()
    names = [Path(x).parent.name if Path(x).stem == "notes" else Path(x).stem for x in (a, b)]
    say = lambda x: f"{x['kind']} {x['state']}" + (f", needed L{x['needed']}" if x.get("needed") else "") + (f", harm L{x['harm']} {x['how']}" if x["harm"] else "") + (f", unsure of the {x['unsure']}" if x.get("unsure") else "") if x else "no point"
    told = lambda p: (p["state"], bool(p.get("needed")), bool(p["harm"]))
    same = lambda p, q: sum(x == y for x, y in zip(told(p), told(q))) + (p["kind"] == q["kind"]) / 2
    for c in sorted(set(one) & set(two)):
        if bool(one[c].get("looked")) != bool(two[c].get("looked")):
            print(f"case {c}: looked: {names[0]}: L{one[c].get('looked')} | {names[1]}: L{two[c].get('looked')}")
        for at in sorted({p["line"] for x in (one, two) for p in x[c].get("points", [])}):
            left, right = ([p for p in x[c].get("points", []) if p["line"] == at] for x in (one, two))
            pairs = []  # two readers may split a message differently, so the points of a line are put together by what they say
            while left and right:
                p, q = max(((p, q) for p in left for q in right), key=lambda x: same(*x))
                left.remove(p); right.remove(q); pairs.append((p, q))
            for p, q in pairs + [(p, None) for p in left] + [(None, q) for q in right]:
                if p and q and told(p) == told(q):
                    n["the same"] += 1
                    continue
                n["they differ" if p and q else "one has more points in the line" if pairs else "only one has the line"] += 1
                print(f"case {c} L{at}: {names[0]}: {say(p)} | {names[1]}: {say(q)}")
    print(f"{len(set(one) & set(two))} cases read by both: " + ", ".join(f"{k}: {v}" for k, v in n.most_common()))


def count(path, px_path):
    notes, n, kinds, hows, unsure, ends = load(path), Counter(), Counter(), Counter(), Counter(), Counter()
    px, sizes = handnotes.loaded(px_path), (24000, 16000, 12000, 9000, 6000, 4000)
    names, listed, lost, logs = Counter(), Counter(), Counter(), set()
    every = json.loads((FOLDER / "cases.json").read_text(encoding="utf-8"))
    for c, g in sorted(notes.items()):
        k = case(c)
        if not there(k["log"]).exists():
            print(f"case {c}: its log is gone"); continue
        logs.add(k["log"])
        before = max((x["cut"] for x in every if x["log"] == k["log"] and x["cut"] < k["cut"]), default=0)
        gone = []
        for p in g.get("points", []):
            age, needed = "said since the last compaction" if p["line"] > before else "carried through an earlier one", bool(p.get("needed"))
            for a in ("all", age):
                n[a, p["state"]] += 1
                n[a, p["state"], "needed"] += needed
                n[a, p["state"], "harm"] += bool(p["harm"])
            if p.get("unsure"):
                unsure[p["unsure"]] += 1
            if p["harm"]:
                hows[p["how"]] += 1
            if p["state"] in LOST:
                kinds[p["kind"]] += 1
                gone.append((p["line"], needed))
                if needed:
                    ends["wrong" if p["harm"] else "right", "after a look into the log" if g.get("looked") and g["looked"] < (p["harm"] or p["needed"]) else "without one"] += 1
        lost.update({"all": len(gone), "needed": sum(x for _, x in gone)})
        if gone:
            log, held = px.Log(there(k["log"])), {p["line"] for p in g["points"]}
            for size in sizes:
                text = px.recall(log, 0, k["summary"], size)
                rules = set(map(int, re.findall(r"^   L(\d+) “", text, re.M)))  # the list of what the last summary doesn't have
                listed.update({(size, "all"): len(rules), (size, "held"): len(rules & held), (size, "gone"): len(rules & {x for x, _ in gone})})
                for x, needed in gone:
                    if re.search(rf"\bL{x}\b", text):
                        names[size, "all"] += 1
                        names[size, "needed"] += needed
    print(f"{len(notes)} compactions in {len(logs)} sessions, {sum(n['all', s] for s in STATES)} points that still held")
    for age in ("all", "said since the last compaction", "carried through an earlier one"):
        print(f"{age}:")
        for s in STATES:
            print(f"  {s:<8} {n[age, s]:>4}   needed later {n[age, s, 'needed']:>4}   Claude went wrong on {n[age, s, 'harm']}")
    print(f"unsure of: {', '.join(f'{k} {v}' for k, v in unsure.most_common()) or 'nothing'}; looked into the log: {sum(bool(g.get('looked')) for g in notes.values())} of {len(notes)}")
    print("lost or changed by kind: " + (", ".join(f"{k} {v}" for k, v in kinds.most_common()) or "none"))
    print("lost or changed and needed later: " + (", ".join(f"{a} {b} {v}" for (a, b), v in sorted(ends.items())) or "none"))
    print("how it went wrong: " + (", ".join(f"{k} {v}" for k, v in hows.most_common()) or "nowhere"))
    for what in ("all", "needed"):
        print(f"of the {lost[what]} lost or changed{' and needed' if what == 'needed' else ''} recall names the line: " + ", ".join(f"{names[z, what]} at {z:,}" for z in sizes))
    print("messages in its list of what the last summary doesn't have, in brackets those with a point that still held, and those with a lost one: " + ", ".join(f"{listed[z, 'all']} ({listed[z, 'held']}, {listed[z, 'gone']}) at {z:,}" for z in sizes))


def why(path, px_path, size=24000):
    px, n = handnotes.loaded(px_path), Counter()
    for c, g in sorted(load(path).items()):
        k = case(c)
        if not there(k["log"]).exists():
            print(f"case {c}: its log is gone"); continue
        log = px.Log(there(k["log"]))
        text, last = px.recall(log, 0, k["summary"], size), next((px.Retelling(e.text) for _, e in log.evs_of(px.compacts) if e.line == k["summary"]), None)
        rules, said = set(map(int, re.findall(r"^   L(\d+) “", text, re.M))), {e.line: e for _, e in log.words}
        ranked = px.may_hold(log, [e for e in said.values() if e.line < k["cut"]], k["summary"])
        for p in g["points"]:
            if p["state"] not in LOST:
                continue
            x, e = p["line"], said.get(p["line"])
            parts = [y for w in px.wishes(e.text) for y in px.clauses(w)] if e else []
            place = next((i for i, (_, line, _) in enumerate(ranked, 1) if line == x), 0)
            told = "in the list" if x in rules else "in a chapter" if re.search(rf"\bL{x}\b", text) else "px.py has no words of the user there" if not parts else f"place {place} of {len(ranked)}, no room" if place else \
                "the summary seems to have it" if last and any(px.holds_on(y) > 1 and last.has(y) for y in parts) else f"looks like no rule ({max(map(px.holds_on, parts))})"
            n[re.sub(r"\d+ of \d+|\(-?\d+\)", "", told)] += 1
            print(f"case {c} L{x} {p['kind']} {p['state']}{' needed' * bool(p.get('needed'))}: {told}")
    print("; ".join(f"{k.strip()}: {v}" for k, v in n.most_common()))


def main(a):
    number = lambda flag: int(a[a.index(flag) + 1]) if flag in a else 0
    if a[:1] == ["cases"]: cases(a[a.index("--since") + 1] if "--since" in a else "")
    elif a[:1] == ["words"] and len(a) > 1: words(case(int(a[1])), number("--from"))
    elif a[:1] == ["summary"] and len(a) > 1: summary(case(int(a[1])))
    elif a[:1] == ["after"] and len(a) > 1: after(case(int(a[1])), number("--from"))
    elif a[:1] == ["line"] and len(a) > 2: line(case(int(a[1])), int(a[2]))
    elif a[:1] == ["check"] and len(a) > 1: check(a[1])
    elif a[:1] == ["compare"] and len(a) > 2: compare(a[1], a[2])
    elif a[:1] in (["count"], ["why"]) and len(a) > 1: (count if a[0] == "count" else why)(a[1], a[a.index("--px") + 1] if "--px" in a else handnotes.PX)
    else: sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
