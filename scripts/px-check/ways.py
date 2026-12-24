#!/usr/bin/env python3
"""A look inside `worked_out`: every way a line could have gone, which of them px.py dropped and by what, and what it knows of each command from the rest.

  python3 -B scripts/px-check/ways.py CASES.py [NAME]     CASES.py as for replay.py; NAME: only the cases whose name holds it.  --all: more than 24 ways

For when replay.py shows a line that is wrong or says too little. Look for the way that the line really went:
  it isn't there                    `ways` never played it: a loop, a group, `set -e`
  dropped by the lines              a command printed something that `printed_by` doesn't allow it, or doesn't know as its own
  dropped by its own words          a sign was read out of lines that belong to another command
  dropped by the rest               what `asked_of` wants: signs, an `echo`, what git always says
  it is left, and others with it    px.py doesn't know what one of the commands prints for sure (`Speech.first`, `needs`)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from replay import T

px = T.px


def looked_at(log, call, said) -> list[dict]:
    """What each `worked_out` of a call knew when it returned. A long line is worked out in pieces."""
    seen, now = [], {"ways": [], "dealt": set(), "fits": {}}

    def watch(frame, event, arg):
        if event != "return":
            return
        name, here = frame.f_code.co_name, frame.f_locals
        if name == "ways":
            now.update(ways=arg or [], dealt=set(), fits={}, many=arg is None)
        elif name == "dealt" and not here.get("loosely"):
            now["dealt"] = {id(way) for way, _ in arg or []}
        elif name == "fits" and "strict" in here:
            now["fits"].setdefault((id(here["way"]), here["strict"]), arg)
        elif name == "worked_out" and arg is not None:
            seen.append({**now, "found": here["found"], "ends": arg, "failed": here["failed"], "level": here.get("level", 3)})

    sys.setprofile(watch)
    try:
        px.dealt_out(log, call, said)
    finally:
        sys.setprofile(None)
    return seen


def dropped(way, s: dict) -> str:
    """What a way was dropped by; nothing when it is left."""
    lines, fits, level = s["dealt"], s["fits"], s["level"]
    if s["failed"] is not None and way.status is not None and way.status == s["failed"]:
        return "the exit status"
    anew = level == 0 and lines and not any(fits.get((i, 0)) for i in lines)  # what tools usually print dropped every way that their own words ask for
    if lines and id(way) not in lines and not anew:
        return "the lines"
    if fits.get((id(way), level)) or level == 3 and lines and not any(yes for (_, k), yes in fits.items() if k == 3):
        return ""
    return "the rest" if any(i == id(way) for i, _ in fits) else "its own words"


def show(s: dict, most: int) -> None:
    for x in s["found"]:
        end = s["ends"][id(x)]
        signs = "; ".join(f"{kind}: {'green' if g.ok else 'red' if g.ok is False else 'open'} `{g.line[:90]}`" for kind, g in end.signs.items())
        own, may = (len([y for y in part.splitlines() if y.strip()]) for part in end.part or ("", ""))
        print(f"    {' or '.join(sorted(end.could)) or 'nobody knows':<34} {x.text[:60]}   {signs}   {f'lines of its own: {own} for sure, {may} at most' if may else ''}".rstrip())
    if not s["ways"]:
        print("    too many ways to play them" if s.get("many") else "    no ways were played")
        return
    why = [(dropped(way, s), way) for way in s["ways"]]
    print(f"    {len(why)} ways, {sum(not by for by, _ in why)} left at level {s['level']}")
    for by, way in sorted(why, key=lambda x: x[0])[:most]:  # those that are left first
        print(f"      {f'dropped by {by}' if by else 'left':<26} {'  '.join(('-' if id(x) in way.bad else '+') + x.text[:40] for x in way.ran)}")


def main(argv: list[str]) -> None:
    file, *name = [a for a in argv if a[:2] != "--"] or sys.exit(__doc__)
    scope: dict = {"call": T.call}
    exec(compile(Path(file).read_text(encoding="utf-8"), file, "exec"), scope)
    for case in scope["CASES"]:
        title, steps = (case["name"], case["steps"]) if isinstance(case, dict) else case[:2]
        if name and name[0] not in title:
            continue
        print(f"### {title}")
        with tempfile.TemporaryDirectory() as tmp:
            T.write(Path(tmp) / "s.jsonl", list(steps))
            log = px.Log(Path(tmp) / "s.jsonl")
            for _, call in log.calls:
                if (said := log.results.get(call.id)) and call.command:
                    print(f"  $ {call.command[:200]}   ({'an error' if said.failed else 'no error' if said.failed is False else 'its end is not known'})")
                    for s in looked_at(log, call, said):
                        show(s, 10_000 if "--all" in argv else 24)


if __name__ == "__main__":
    main(sys.argv[1:])
