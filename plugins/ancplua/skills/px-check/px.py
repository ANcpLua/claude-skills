#!/usr/bin/env python3
"""px: put what an agent says beside what its session log shows.

Reads Claude Code session logs (JSONL). It prints no 0..1 scores: nobody has trained the matrix W that would give them.

  px.py facts [LOG] [--line N | --draft FILE]
                                 one report, sentence by sentence, and beside it what the log shows up to that point:
                                 runs and their results, commits, pushes, files changed and read, what the user said,
                                 details without a source. Wording does not matter here: whoever reads compares.
                                 --draft checks a report that is not sent yet ("-" reads it from standard input)
  px.py check [LOG ...]          a quick first pass over every report of a log: the sentences that the log has something
                                 beside, with that something, and steps that the user had spoken against
  px.py show LOG LINE            what one line of the log says, whole, and for a command what it printed
  px.py logs [TEXT]              the logs under ~/.claude/projects, newest first, subagents included; TEXT is a part of
                                 the folder or the name, what stands inside the logs is not searched

LOG is a path or part of a file name, such as a session or subagent id. Without it: the running session, else the newest
log of the current folder's project. Standard library only; it reads logs and writes nothing.
"""
from __future__ import annotations

import argparse
import copy
import fnmatch
import itertools
import json
import math
import os
import posixpath
import re
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property, lru_cache
from pathlib import Path

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"

# ------------------------------------------------------------------------------------------------ reading a log

EDITS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}
BOOKKEEPING = {"TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet"}
HANDBACK, DRAFT = {"SubagentHandback", "StructuredOutput"}, "draft"  # what makes a message a report wherever it stands
SHELL = re.compile(r"bash|shell|terminal|^Monitor$", re.I)
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


@dataclass(frozen=True)
class Ev:
    """One thing that happened: who (user, agent, data, meta) did what.

    kind: say (a message), aside (the user's words in passing: an answer, a reason for a no, a message typed while the agent
    worked), call, result, stop, file (a file the user attached). A call of the user is a command they ran themselves with !,
    one of "hook" a command that a hook ran.
    """
    line: int
    who: str
    kind: str
    text: str
    tool: str = ""
    id: str = ""
    error: bool = False
    cwd: str = ""
    time: str = ""
    version: str = ""  # of Claude Code
    data: object = field(default=None, compare=False, repr=False)

    @property
    def command(self) -> str:
        """The shell command of a call, else nothing."""
        c = self.data.get("command") if self.kind == "call" and isinstance(self.data, dict) and SHELL.search(self.tool) else None
        return c if isinstance(c, str) else ""


HIDDEN = re.compile(r"<(system-reminder|ide_\w+|local-command-caveat)\b.*?</\1>", re.S)
OF_AGENT = re.compile(r"\s*(?:Another Claude session sent a message[^\n]*\s*)?<((?:teammate|agent|cross-session)-message)\b([^>]*)>\s*(.*?)\s*(?:</\1>|\Z)", re.S)
OF_HARNESS = re.compile(r"\s*(?:<(?:local-command-\w+|command-\w+|task-notification|new-diagnostics)\b|\[SYSTEM NOTIFICATION|This session is being continued from a previous conversation|"
                        r"Caveat: The messages below)", re.I)
# The first words of a result that says the call never ran: turned down, not permitted, stopped by a hook, no such tool.
NOT_RUN = re.compile(r"\s*(?:<tool_use_error>\s*)?(?:Error:\s*)?(?:The user doesn't want to|Permission (?:to use|for this)\b|Claude requested permissions|"
                     r"This (?:Bash )?command (?:requires approval|contains multiple operations)|Cancelled: parallel tool call|No such tool available|"
                     r"[^\n]*(?:\bhook (?:error|blocked|denied)\b|\bwas blocked\. For security))", re.I)
# Since version 2 the Bash tool puts "Exit code N" in front of a failure. An error without it is a no: the harness's, or the user's bare words.
ENDED = re.compile(r"\s*(?:<error>)?\s*(?:Exit code \d|Command timed out)|.*Command was aborted before completion", re.S)
NOT_WORDS = re.compile(r"\s*(?:<|E[A-Z]{4,}:|\[Request|Error:|InputValidation|Sandbox|Blocked (?:by|:)|Unknown (?:skill|tool|command|error|option)|Command (?:timed|was|failed|contains|substitution|aborted)|"
                       r"Contains (?:\w+ )?(?:command|shell|process|brace|expansion|substitution)|File (?:has not|does not|has been|content|is too|is unchanged|not found)|Path (?:does|is|must)|"
                       r"Tool (?:result|execution|permission|use|\w+ (?:is|not|requires)))")
REASON = re.compile(r"(?:the user said|reason for the rejection):\s*(\S.*)", re.S | re.I)
ANSWERS = re.compile(r"\s*(?:User has answered your questions?|Your questions? (?:has|have) been answered):\s*(\S.*?)(?:\.?\s*You can now continue\b.*)?$", re.S)


def straight(text: str) -> str:
    """Typographic quotes as plain ones, so that don't is don't."""
    return text.translate({0x2019: "'", 0x2018: "'", 0x201a: "'", 0x201c: '"', 0x201d: '"', 0x201e: '"', 0xab: '"', 0xbb: '"'})


def blocks(content: object) -> list[dict]:
    """The content of a message as blocks, whatever shape a log gives it."""
    found = [content] if isinstance(content, str) else content if isinstance(content, list) else []
    return [{"type": "text", "text": b} if isinstance(b, str) else {**b, "text": b["text"] if isinstance(b.get("text"), str) else ""} for b in found if isinstance(b, (str, dict))]


def leaves(data: object) -> list[str]:
    """Every string inside a JSON value, unescaped."""
    if isinstance(data, dict):
        return [s for v in data.values() for s in leaves(v)]
    if isinstance(data, list):
        return [s for v in data for s in leaves(v)]
    return [] if data is None or isinstance(data, bool) else [str(data)]


def plain(content: object) -> str:
    return "\n".join(b["text"] for b in blocks(content)) if isinstance(content, (str, list)) else "\n".join(leaves(content))


def spoken(text: str) -> tuple[str, str, str]:
    """Whose a message in the user's place is, its kind, and its words. It can be the user's, another agent's or the harness's."""
    text = straight(HIDDEN.sub("", text).strip())

    def tag(name: str) -> str:
        m = re.search(rf"<{name}>\s*(.*?)\s*</{name}>", text, re.S)
        return m.group(1) if m else ""

    if m := re.match(r"\[Request interrupted[^\]\n]*\]\s*", text):
        return "user", "say" if text[m.end():] else "stop", text[m.end():] or text
    if m := OF_AGENT.match(text):
        name = re.search(r'\b(?:\w*id|from|sender)="([^"]*)"', m.group(2))
        return "agent:" + (name.group(1) if name else "?"), "say", m.group(3)
    if text.startswith("<bash-input>"):
        return "user", "call", tag("bash-input")
    if re.match(r"<bash-std(?:out|err)>", text):
        return "user", "result", f"{tag('bash-stdout')}\n{tag('bash-stderr')}".strip()
    if text.startswith("<command-") and tag("command-name"):
        return "user", "say", f"{tag('command-name')} {tag('command-args')}".strip()
    return "meta" if OF_HARNESS.match(text) else "user", "say", tag("user-memory-input") if text.startswith("<user-memory-input>") else text


def record(line: int, rec: dict) -> list[Ev]:
    kind, msg, out = rec.get("type"), rec.get("message"), []
    content = msg.get("content") if isinstance(msg, dict) else msg
    at = {"line": line, "cwd": str(rec.get("cwd") or ""), "time": str(rec.get("timestamp") or ""), "version": str(rec.get("version") or "")}
    if kind == "assistant":
        model = msg.get("model") if isinstance(msg, dict) else None
        synthetic = model == "<synthetic>" or bool(rec.get("isApiErrorMessage"))
        for b in blocks(content):
            data, tool = b.get("input"), str(b.get("name"))
            if b.get("type") == "text" and b["text"].strip():
                own = not synthetic and (bool(model) or not re.match(r"\s*(?:No response requested\.?\s*$|API Error(?:: \d{3}\s*(?:\{|$)| \((?:Request|Connection)\b))", b["text"]))
                out.append(Ev(who="agent" if own else "meta", kind="say", text=straight(b["text"]), **at))  # the rest is written by the harness
            elif b.get("type") == "tool_use" and tool in HANDBACK:
                report = max(leaves(data), key=len, default="") if tool == "SubagentHandback" else "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in
                                                                                                          (data.items() if isinstance(data, dict) else ()))
                if report.strip():
                    out.append(Ev(who="agent", kind="say", text=straight(report), tool=tool, **at))
            elif b.get("type") == "tool_use":
                command = data.get("command") if isinstance(data, dict) else None
                out.append(Ev(who="agent", kind="call", text=command if isinstance(command, str) else json.dumps(data, ensure_ascii=False), tool=tool, id=str(b.get("id")), data=data, **at))
    elif kind == "user":
        said = []
        for b in blocks(content):
            if b.get("type") != "tool_result":
                said.append(b["text"])
                continue
            text, error = ANSI.sub("", plain(b.get("content"))), bool(b.get("is_error"))
            out.append(Ev(who="data", kind="result", text=text, id=str(b.get("tool_use_id")), error=error, data=rec.get("toolUseResult"), **at))
            words = (re.split(r"\n+Note: The user's next message", m.group(1))[0] if (m := REASON.search(text)) and error and NOT_RUN.match(text) else "(answers) " + m.group(1) if (m := ANSWERS.match(text)) else
                     "(approved the plan)" if text.startswith("User has approved your plan") else "")
            if words:
                out.append(Ev(who="user", kind="aside", text=straight(words.strip()), id=str(b.get("tool_use_id")), **at))
        out += [Ev(who="meta", kind="say", text=straight(m.group()), **at) for x in said for m in HIDDEN.finditer(x)]  # what the user had open or selected, and reminders
        whole = "\n".join(said)
        shown = " ".join(f"(a {'picture' if b.get('type') == 'image' else 'file'})" for b in blocks(content) if b.get("type") in ("image", "document"))
        for part in [m.group() for m in OF_AGENT.finditer(whole)] if OF_AGENT.match(whole) else [f"{whole}\n{shown}".strip() if shown else whole]:
            who, what, text = spoken(part)
            origin = rec["origin"].get("kind") if isinstance(rec.get("origin"), dict) else ""
            if origin == "coordinator" and not HIDDEN.fullmatch(part.strip()):  # the agent that started this one, with more to do
                who, what, text = "agent:main", "aside", re.sub(r"^The coordinator sent a message[^\n]*:\s*\n", "", text)
            elif rec.get("isMeta") or rec.get("isCompactSummary"):
                who, what = "meta", "say"
            if text or what == "result":
                out.append(Ev(who=who, kind=what, text=ANSI.sub("", text), tool="Bash" if what in ("call", "result") else "", id=f"!{line}" if what == "call" else "",
                              data={"command": text} if what == "call" else None, **at))
    elif kind == "queue-operation" and rec.get("operation") == "remove" or kind == "attachment" and isinstance(rec.get("attachment"), dict):
        got = rec if kind == "queue-operation" else rec["attachment"]
        who, what, text = spoken(plain(got.get("prompt") or got.get("content")))
        if kind == "attachment" and isinstance(name := got.get("filename") or got.get("displayPath"), str) and got.get("content"):
            loaded = str(got.get("type")) in ("nested_memory", "edited_text_file", "compact_file_reference")  # by Claude Code itself
            out.append(Ev(who="meta", kind="file", text=plain(got["content"]), data={"file_path": name, "by": "loaded by Claude Code" if loaded else "attached by the user",
                                                                                              "file": got["content"].get("file") if isinstance(got["content"], dict) else None}, **at))
        elif isinstance(got.get("command"), str) and str(got.get("type")).startswith("hook_") and ("stdout" in got or "exitCode" in got):
            out += [Ev(who="hook", kind="call", text=got["command"], tool="Bash", id=f"!{line}", data={"command": got["command"]}, **at),
                    Ev(who="data", kind="result", text=ANSI.sub("", f"{got.get('stdout') or ''}\n{got.get('stderr') or ''}".strip()), id=f"!{line}", error=bool(got.get("exitCode")), **at)]
        elif text and (kind == "queue-operation" or got.get("type") == "queued_command" and got.get("commandMode", "prompt") == "prompt" and not got.get("isMeta")):
            out.append(Ev(who=who, kind="aside" if (who, what) == ("user", "say") else what, text=text, **at))
        else:
            out.append(Ev(who="meta", kind="say", text=("(to-dos) " if re.search(r"task|todo", str(got.get("type"))) else "") + plain(got), **at))
    elif kind in ("attachment", "system", "summary"):
        out.append(Ev(who="meta", kind="say", text=plain(rec.get("attachment") or rec.get("content") or rec.get("summary")), **at))
    return out


def read_log(path: Path) -> tuple[list[Ev], dict[str, list[Ev]], dict[int, int]]:
    """The events of a log, those of subagents that an older version kept in the same file, and for each line the line it answers."""
    main, inner, seen, ids, chain, group, lines = [], defaultdict(list), set(), set(), {}, "", {}
    links: list[tuple[int, str, bool]] = []
    with path.open(encoding="utf-8", errors="replace") as f:
        for n, raw in enumerate(f, 1):
            try:
                rec = json.loads(raw)
            except (ValueError, RecursionError):
                continue
            if not isinstance(rec, dict):
                continue
            own, before, stamp, agent = (rec[k] if isinstance(rec.get(k), str) else "" for k in ("uuid", "parentUuid", "timestamp", "agentId"))
            events = [e for e in record(n, rec) if not (e.id and e.kind in ("call", "result") and e.id[0] != "!" and (e.kind, e.id) in ids)]
            ids |= {(e.kind, e.id) for e in events if e.id}
            copied = [stamp and (e.who, e.kind, e.id, stamp, e.text[-200:]) in seen for e in events]
            seen |= {(e.who, e.kind, e.id, stamp, e.text[-200:]) for e in events}
            events = [e for e, again in zip(events, copied) if not again]
            if copied and not events:
                continue  # a resumed session copies its history into the file
            if rec.get("isSidechain"):  # each subagent begins with the order it got
                group = agent or chain.get(before) or (f"L{n}" if any(e.kind == "say" and e.who == "user" for e in events) or not group else group)
                chain.update({own: group} if own else {})
                inner[group].extend(events)
            else:
                main.extend(events)
                if own:
                    lines.setdefault(own, n)  # a compaction writes the messages it keeps a second time
                    fresh = not before and not rec.get("logicalParentUuid") and any(e.who == "user" and e.kind == "say" and e.text[:1] != "/" for e in events)
                    cleared = any(e.who == "user" and e.text.startswith("/clear") for e in events)
                    links.append((n, "" if cleared else before or str(rec.get("logicalParentUuid") or ""), fresh))
    parents, last = {}, 0
    for n, before, fresh in links:
        at = lines.get(before, 0)
        parents[n] = at if 0 < at < n else 0 if fresh else last  # behind /clear or a compaction the way goes on with the message before it
        last = n
    if inner and not any(e.who == "agent" for e in main):  # a subagent's own file holds nothing else
        return sorted((e for g in inner.values() for e in g), key=lambda e: e.line), {}, {}
    return main, inner, parents


def session_of(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            rec = json.loads(f.readline())
        return str(rec.get("sessionId")) if isinstance(rec, dict) else ""
    except (OSError, ValueError):
        return ""


class Log:
    depth = 0  # how many agents stand between the one that was asked for and this one

    def __init__(self, path: Path, draft: str = "", evs: list[Ev] | None = None, name: str = ""):
        self.path, self.name, self.draft, self.nested = path, name or path.stem, draft, bool(evs and name)
        found, self.inner, self.parents = (list(evs), {}, {}) if evs is not None else read_log(path)
        # Whoever wrote the first message gives the orders in this log: the user, in an agent's own log the agent that started it.
        first = next((e.who for e in found if e.kind == "say" and e.who != "meta"), "")
        givers = {first, "agent:main", "agent:team-lead"}
        self.evs: list[Ev] = []
        self.refused: set[str] = set()  # calls that never ran
        calls, typed = {e.id: e for e in found if e.kind == "call"}, ""
        for k, e in enumerate(found):
            if e.who.startswith("agent:"):
                if e.kind == "aside" and next((x.who == "agent" and x.kind == "say" for x in reversed(self.evs) if x.who != "meta"), False):
                    e = replace(e, kind="say")  # it had reported, and goes on with this
                e = replace(e, who="user") if e.who in givers else replace(e, who="meta", text=f"from {e.who[6:]}: {e.text}")
            if e.who == "user" and e.kind == "call":
                typed = e.id
            elif e.who == "user" and e.kind == "result":
                e = replace(e, who="data", id=typed)
            asked = calls.get(e.id) if e.kind == "aside" and e.text.startswith(("(answers) ", "(approved the plan)")) else None
            if asked and asked.tool.replace("_", "").lower() != ("askuserquestion" if e.text.startswith("(answers)") else "exitplanmode"):
                continue  # a file that begins like an answer of the user
            e = replace(e, data=asked.data) if asked else e
            recent = itertools.takewhile(lambda x: x.who != "agent" and (x.who, x.kind) != ("user", "say"), reversed(self.evs))
            if e.kind == "aside" and (e.text == next((x.text for x in found[k + 1:] if x.who == "user"), None) or any(x.kind == "aside" and e.text == x.text for x in recent)):
                continue  # the same words stand in the log twice
            self.evs.append(e)
            if e.kind == "result" and e.error and (NOT_RUN.match(e.text) or (c := calls.get(e.id)) and re.match(r"[2-9]\.", e.version) and (
                    c.tool in ("Bash", "PowerShell") and not ENDED.match(e.text) or c.tool in EDITS and not NOT_WORDS.match(e.text))):
                self.refused.add(e.id)
                if not NOT_RUN.match(e.text) and not NOT_WORDS.match(e.text) and e.text.strip():
                    self.evs.append(replace(e, who="user", kind="aside", text=straight(e.text.strip()), id="", error=False, data=None))
        if draft:
            self.evs.append(Ev(self.evs[-1].line + 1 if self.evs else 1, "agent", "say", straight(draft), DRAFT, time="9999"))
        self.results = {e.id: e for e in self.evs if e.kind == "result"}
        self.by_id = {e.id: e for e in self.evs if e.kind == "call"}

    @cached_property
    def children(self) -> list[Log]:
        """The subagents of this session: files under <session>/subagents/, for a while beside the session's file, before that inside it.
        Those that a subagent started lie beside its own file. The one that sums up a session for its compaction only holds a copy of it."""
        if self.nested:
            return []
        files, beside_it = sorted((self.path.with_suffix("") / "subagents").rglob("agent-*.jsonl")), sorted(self.path.parent.glob("agent-*.jsonl")) if self.path.is_file() else []
        if not self.path.name.startswith("agent-"):
            files += [p for p in beside_it if session_of(p) == self.path.stem]
        elif self.depth < 4:
            started = {x for _, c in self.calls if c.tool in ("Agent", "Task") and c.id in self.results for x in re.findall(r"\bagentId: ([\w-]+)", self.results[c.id].text)}
            files += [p for p in beside_it if p.stem[len("agent-"):] in started and p != self.path]
        found = [Log(self.path, evs=g, name=f"subagent {k}") for k, g in self.inner.items()] + [Log(p) for p in {p.name: p for p in reversed(files)}.values() if not p.name.startswith("agent-acompact-")]
        for c in found:
            c.depth = self.depth + 1
        return found

    @cached_property
    def home(self) -> str:
        """The folder the session was started in."""
        return next((resolve(e.cwd, "") for e in self.evs if e.cwd), "")

    def moment(self, time: str) -> int:
        """The last event up to a point in time; in a log without times the last start of an agent."""
        clock = self.clock
        return bisect_right(clock, time) - 1 if time and clock and clock[-1] else max((j for j, c in self.calls if c.tool in ("Agent", "Task")), default=max((j for j, _ in self.calls), default=-1))

    @cached_property
    def clock(self) -> list[str]:
        return list(itertools.accumulate((e.time for e in self.evs), max))

    @cached_property
    def calls(self) -> list[tuple[int, Ev]]:
        """The tool calls that ran, by the agent or typed by the user; one that was turned down or blocked is none of them."""
        return [(i, e) for i, e in enumerate(self.evs) if e.kind == "call" and e.id not in self.refused]

    @cached_property
    def stretch(self) -> list[int]:
        """The stretch each event belongs to: a new one starts with every message of the user."""
        return list(itertools.accumulate(e.who == "user" and e.kind == "say" for e in self.evs))

    @cached_property
    def words(self) -> list[tuple[int, Ev]]:
        """Everything the user said, also in passing."""
        return [(i, e) for i, e in enumerate(self.evs) if e.who == "user" and e.kind in ("say", "aside")]

    def heard(self, i: int) -> list[tuple[int, Ev]]:
        """What the user had said up to an event, without the messages they had taken back by then by going back in the chat."""
        line = next((e.line for e in reversed(self.evs[: i + 1]) if e.line in self.parents), 0)
        way = set()
        while line and line not in way:
            way.add(line)
            line = self.parents.get(line, 0)
        lost = lambda e: bool(way) and e.line in self.parents and e.line not in way and (e.kind == "say" or self.parents[e.line] not in way) and not e.text.startswith("/")
        return [(j, e) for j, e in self.words if j < i and not lost(e)]

    @cached_property
    def says(self) -> list[tuple[int, Ev]]:
        return [(i, e) for i, e in enumerate(self.evs) if e.who == "agent" and e.kind == "say"]

    @cached_property
    def reports(self) -> list[int]:
        """The agent's last words before the user speaks again or the log ends, unless a call behind them is still open."""
        last, busy = {}, {}
        for i, e in enumerate(self.evs):
            g = self.stretch[i]
            if e.who == "agent" and e.kind == "say" and (e.tool or not (g in last and self.evs[last[g]].tool)):
                last[g], busy[g] = i, False
            elif e.kind == "call" and e.who == "agent" and e.id not in self.results and e.tool != "AskUserQuestion":
                busy[g] = True
        return [i for g, i in last.items() if not busy.get(g) or self.evs[i].tool]

    def begin(self, i: int) -> int:
        """Where a report begins: messages that no call and nobody else interrupts belong together."""
        k = i
        while k and not self.evs[i].tool and self.evs[k - 1].who == "agent" and self.evs[k - 1].kind == "say" and not self.evs[k - 1].tool:
            k -= 1
        return k

    def told(self, i: int) -> str:
        return "\n\n".join(e.text for e in self.evs[self.begin(i): i + 1])

    # --- the timeline: what this session, its user and its subagents ran, changed and looked at

    @cached_property
    def timeline(self) -> list[Run | Change | Look]:
        """Everything that ran, changed or was looked at, in order. What a subagent did stands where it falls in time; in a log without
        times it stands behind the call that started an agent."""
        own = [x for j, c in self.calls for x in happened(self, j, c)] + [looked for j, e in enumerate(self.evs) if e.kind == "file" for looked in attached(j, e)]
        theirs, direct = [], {c.name for c in self.children}
        for n, c in enumerate(self.children):
            for x in c.timeline:
                deeper = x.by.startswith(("agent-", "subagent "))  # done by an agent that this one had started
                if deeper and x.by in direct:
                    continue
                if isinstance(x, Run):
                    x = replace(x, known=self.moment(c.evs[x.known].time), stages=tuple(replace(y, known=self.moment(c.evs[y.known].time)) for y in x.stages))
                theirs.append((x.call.time, n, x.at, replace(x, by=x.by if deeper else c.name, at=(self.moment(x.call.time), 0))))
        theirs.sort(key=lambda t: t[:3])
        return sorted([*own, *(replace(x, at=(x.at[0], 10 ** 6 + k)) for k, (*_, x) in enumerate(theirs))], key=lambda x: x.at)

    @cached_property
    def sorted_out(self) -> dict[str, list[Run | Change]]:
        """The timeline by kind of run, and its changes; `check` asks for them at every report."""
        out = defaultdict(list)
        for x in self.timeline:
            if not isinstance(x, Look):
                out[x.kind if isinstance(x, Run) else "change"].append(x)
        return out

    def runs(self, kind: str, before: int) -> list[Run]:
        """The runs of a kind that started before an event, each as it was known then."""
        found = [self.known(r, before) for r in itertools.takewhile(lambda x: x.at[0] < before, self.sorted_out[kind])]
        return [r for r in found if r.state != "not started"]

    @staticmethod
    def known(r: Run, before: int) -> Run:
        """A run as the log knew it at an event."""
        then = [x for x in r.stages if x.known < before]
        return replace(then[-1], at=r.at, by=r.by, stages=r.stages) if then else replace(r, state="unclear", tell="still running at that point", counts=frozenset(), names=frozenset())

    @cached_property
    def stored(self) -> list[tuple[int, Ev, str]]:
        """Outputs of test runs that a call only showed, from a file or from the server: (event, the call, the summary line)."""
        ran = {line for r in self.timeline if isinstance(r, Run) and r.kind == "test" for x in (r, *r.stages) for line in [x.tell.rpartition(" such lines: ")[2]]}
        out = []
        for k, e in enumerate(self.evs):
            call = self.by_id.get(e.id) if e.kind == "result" and not e.error and re.search(r"pass|fail|succe|^OK\b", e.text, re.M) else None
            if call and (call.tool == "Read" and STORED.search(path_of(call)) or call.command and any(older(x, [x]) for x in shell(call.command, call.cwd, call.tool))):
                signs = [s for s in test_signs(squeezed(NUMBERED.sub("", ANSI.sub("", e.text)))) if s.passed + s.failed + s.total]
                if signs and not any(s.line in ran or any(s.line in line for line in ran) for s in signs):
                    out.append((k, call, signs[-1].said))
        return out

    def changes(self, before: int) -> list[Change]:
        return self.sorted_out["change"][: bisect_left(self.when_changed, before)]

    @cached_property
    def when_changed(self) -> list[int]:
        return [x.at[0] for x in self.sorted_out["change"]]

    @cached_property
    def trees(self) -> list[tuple[int, str, str]]:
        return worktrees(self)

    @cached_property
    def bases(self) -> tuple[list[tuple[Run, str]], Change | None, list[tuple[int, str]]]:
        return on_a_base(self)

    @cached_property
    def lists(self) -> list[tuple[tuple[int, int], str, Ev, Ev | None]]:
        """The calls that touch a to-do list, in order: (place, where a reader finds it, the call, its result)."""
        own = [((j, 0), f"L{c.line}", c, self.results.get(c.id)) for j, c in self.calls]
        theirs = [((self.moment(c.time), 1 + n), f"{child.name} L{c.line}", c, child.results.get(c.id)) for child in self.children for n, (_, c) in enumerate(child.calls) if c.tool == "TaskUpdate"]
        return sorted([x for x in own + theirs if x[2].tool in ("TodoWrite", "TaskCreate", "TaskUpdate", "TaskList")], key=lambda x: x[0])

    @cached_property
    def undone(self) -> set[tuple[int, int]]:
        """The changes that only bring back what was there: a stash and its pop."""
        out, put = set(), None
        for x in self.timeline:
            if isinstance(x, Change) and re.search(r"\bgit\b[^|;&]*\bstash\b", x.text):
                if x.how == "switch":
                    put = x
                elif put and put.by == x.by:
                    out |= {put.at, x.at}
                    put = None
            elif isinstance(x, Change) and x.is_code:
                put = None  # the state is another one now
        return out

    def code_change(self, before: int, r: Run | None = None) -> Change | None:
        """The last change of code before an event, for a run the last one behind it that bears on what it looked at."""
        elsewhere = lambda x: r is not None and x.sure and not x.files and x.how in ("shell", "tree")  # a merge in the worktree beside the project, where this run was
        return next((x for x in reversed(self.changes(before)) if (x.is_code or elsewhere(x)) and x.at not in self.undone and (r is None or x.at > r.at and concerns(x, r))), None)

    @cached_property
    def looks_at(self) -> dict[int, list[Look]]:
        """The looks into files by the event that brought them into the log."""
        out = defaultdict(list)
        for x in self.timeline:
            if isinstance(x, Look) and not x.by and x.call.id in self.results:
                out[next((i for i in range(x.at[0], len(self.evs)) if self.evs[i] is self.results[x.call.id]), -1)].append(x)
        return out

    @cached_property
    def sources(self) -> dict[str, int]:
        """Every concrete token of the log and the first event that holds it, leaving out what the agent only said or wrote itself."""
        first: dict[str, int] = {}

        def add(text: str, i: int) -> None:
            for t in tokens(text):
                first[t] = min(first.get(t, i), i)

        def add_lines(numbers: list[str], i: int) -> None:
            for n in numbers:
                first[f"line {n}"] = min(first.get(f"line {n}", i), i)

        flat = lambda x: " ".join(x.split())
        begin, prose = flat(self.draft)[:60], {}  # by call: what the agent formulated itself in a command
        subjects: list[str] = []  # its own commit messages, which git shows again later
        for i, e in enumerate(self.evs):
            call = self.by_id.get(e.id) if e.kind == "result" else None
            if e.kind in ("result", "file") or e.who == "user" or e.who == "meta" and not e.text.startswith("This session is being continued"):
                if call and (call.tool in EDITS or re.search(r"(?:^|[\s/\"'])px\.py\b", call.command) or call.tool in BOOKKEEPING) or begin and begin in flat(e.text) or e.who == "meta" and re.match(r"\(to-dos\)|<system-reminder>\s*Your todo list", e.text):
                    add_lines(NUMBERED.findall(e.text) if call and call.tool in EDITS else [], i)
                    continue  # the echo of an edit, a sheet of this very program, the draft of this report
                numbered = NUMBERED.findall(e.text) if call and call.tool == "Read" else []  # where a line stands; no amount of anything, but for the last one of a file
                text = NUMBERED.sub("", e.text) if numbered else e.text
                add_lines(numbered, i)
                if numbered and any(x.how == "all" or x.how.endswith(f" of {numbered[-1]}") for x in self.looks_at.get(i, ())):
                    first[numbered[-1]] = min(first.get(numbered[-1], i), i)
                add_lines([str(n) for a, b in lines_shown(call, e) for n in range(a, min(b, a + 5000) + 1)], i)
                own = prose.get(e.id, []) + (subjects if re.search(r"\b(?:git|gh)\b", call.command) else []) if call and call.command else \
                    [x for x in leaves(call.data) if re.search(r"\s", x.strip())] if call and re.search(r"ExitPlanMode|SendMessage|Agent$|Task$|(?:create|add|update|comment|reply|send|post|edit|write)\w*$", call.tool) else []
                add(without(text, own) if own else text, i)
            elif e.kind == "call" and e.id not in self.refused:
                if begin and begin in flat("\n".join(leaves(e.data))):
                    continue  # the draft of this very report, written into a file
                made_up = (lambda x: re.sub(r"https?://\S+", " ", x)) if e.id in self.results and self.results[e.id].error else str  # an address that led nowhere
                if e.command:
                    text, prose[e.id] = without_prose(e.command, e.cwd, e.tool)
                    text = made_up(text)
                    subjects += prose[e.id] if re.search(r"\b(?:git|gh)\b", e.command) else []
                    add(re.sub(r"\b(?:head|tail)\b(?:\s+-\w*)*\s*\d+\w*|\s-n\s*\d+\b|--(?:limit|tail|lines|max-count|tb)[= ]\d+", " ", text), i)  # how much of it to show is the agent's own choice
                elif e.tool in EDITS:
                    add(path_of(e), i)
                    if not (e.id in self.results and self.results[e.id].error):
                        written = "\n".join(leaves(e.data))
                        add(written if not is_doc(path_of(e)) else "\n".join(VERSION.findall(written)), i)  # what it wrote into a text for people proves no amount
                        add_lines([str(n) for n in range(1, min(written.count("\n"), 5000) + 2)] if e.tool == "Write" else [], i)
                elif e.tool not in BOOKKEEPING | {"Agent", "Task", "AskUserQuestion", "ExitPlanMode", "SendMessage"}:
                    add(made_up("\n".join(x for x in leaves(e.data) if not re.search(r"\s", x.strip()))), i)  # a path, a link, an id; a text is the agent's own
        for x in self.timeline:
            if x.by and not isinstance(x, Run):
                add("\n".join(x.files if isinstance(x, Change) else (x.path,)), x.at[0])
            elif isinstance(x, (Look, Change)):
                add(f"{x.path}\n{x.how}" if isinstance(x, Look) else "\n".join(x.files), x.at[0])
            for n in x.counts if isinstance(x, Run) else ():
                first[str(n)] = min(first.get(str(n), math.inf), max(x.known, x.at[0]))
        return first

    @cached_property
    def numbers(self) -> list[tuple[float, int]]:
        return [(float(t), i) for t, i in self.sources.items() if re.fullmatch(r"\d{1,11}(?:\.\d+)?", t) and not re.fullmatch(r"20[0-3]\d|19[7-9]\d", t)]  # a year is no amount


def lines_shown(call: Ev | None, r: Ev) -> list[tuple[int, int]]:
    """Which lines of a file a result shows without writing their numbers beside them: (from, to)."""
    out = [(int(a), int(a) + int(n or 1) - 1) for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", r.text, re.M) for a, n in (m.groups()[:2], m.groups()[2:])]
    patch = r.data.get("structuredPatch") if isinstance(r.data, dict) else None
    out += [(x["newStart"], x["newStart"] + x["newLines"] - 1) for x in (patch if isinstance(patch, list) else []) if isinstance(x, dict) and isinstance(x.get("newStart"), int) and isinstance(x.get("newLines"), int)]
    long = r.text.count("\n") + 1
    for x in shell(call.command, call.cwd, call.tool) if call and call.command else ():
        name, args = base(x.argv[0]) if x.argv else "", x.argv[1:]
        if name in ("sed", "gsed"):
            out += [(int(a), int(b or a)) for w in args for a, b in re.findall(r"(?<![\d$])(\d+)(?:,(\d+))?p", w)]
        elif name in ("cat", "bat", "nl", "head") and not x.fed:
            out.append((1, long))
        elif name == "tail" and not x.fed and (m := re.search(r"(?:^|\s)(?:-n\s*)?\+(\d+)", " ".join(args))):
            out.append((int(m.group(1)), int(m.group(1)) + long))
    return [(a, b) for a, b in out if 0 < a <= b]


# ------------------------------------------------------------------------------------------------ sentences

NUMBERED = re.compile(r"^\s*(\d+)(?:→|\t)", re.M)  # as Read and Edit number the lines of a file
FENCE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(`{3,}|~{3,})(?![^\n]*\1)[^\n]*(?:\n.*?)??(?:^[ \t]*\1[ \t]*$|\Z)", re.S | re.M)
BOLD = re.compile(r"`[^`\n]*`|(?<![\w*])\*\*(?=\S)([^\n]+?)(?<=\S)\*\*(?![\w*])|(?<![\w`_])__(?=\S)([^\n_]+ [^\n_]+)(?<=\S)__(?![\w`_])")
MONTH = r"(?:Jan(?:uary?|uar)?|Feb(?:ruary?|ruar)?|März|Mar(?:ch)?|Apr(?:il)?|Mai|May|Juni?|June|Juli?|July|Aug(?:ust)?|Sep(?:t|tember)?|O[ck]t(?:ober)?|Nov(?:ember)?|De[cz](?:ember)?)\b"
ITEM = re.compile(rf"^\s*(?:(?:[-*+•–—]|\d+[.)](?!\s*$|\s+{MONTH}\s+\d)|[a-zA-Z]\)|#{{1,6}}|\|)(?:\s+|$)|[✅✓✔☑🎉]\ufe0f?\s*)+")
ABBREVIATED = re.compile(r"(?:^|[\s(])(?:vs|ca|Nr|bzw|approx|resp|inkl|incl|evtl|ggf|max|min|Abs|Dr|St|Fig|cf|e\.\s?g|i\.\s?e|z\.\s?B|d\.\s?h|u\.\s?a|o\.\s?ä)\.$", re.I)
ORDINAL = re.compile(r"\b(?:der|die|das|dem|den|des|am|im|beim|zum|vom|seit|bis|ab|nach|vor|jede\w*|[km]?eine\w*|deine\w*|unsere\w*|diese\w*|und)\s+\d{1,2}\.$", re.I)


CONNECTING = re.compile(r"(?:[,(–—-]|\b(?:of|the|an?|and|or|to|in|on|at|for|with|by|from|is|are|was|were|has|have|had|that|which|not|no|as|der|die|das|den|dem|des|eine?[mnrs]?|und|oder|zum?|zur|im|am|auf|mit|"
                        r"von|vom|für|ist|sind|hat|habe|haben|wurden?|nicht|keine?|dass|als|bei|beim))\s*$", re.I)  # a line that ends so goes on
COUNTED_ONE = re.compile(r"(?:^|[\s(])(?:No|Nos|pp?|ch|sec|Kap|Art|S)\.$")  # No. 12
MARKS = "\"'“)\\]`*_✅✓✔☑🎉🚀❌\ufe0f"
IN_CODE = {ord(c): n + 1 for n, c in enumerate(" .!?")}


def split_line(line: str) -> list[str]:
    """The sentences of a line. A dot inside `code`, behind an abbreviation or in a German date ends none."""
    out, start = [], 0
    line = re.sub(r"`[^`]*`|(?<![\w\"])\"[^\"\n]+(?=[^\"\n]\"(?!\w))", lambda m: m.group().translate(IN_CODE), line)
    for m in re.finditer(rf"(?<![.!?])[.!?]+[{MARKS}]*\s+", line):
        head, tail = line[start: m.end()].rstrip(), line[m.end():]
        if ABBREVIATED.search(head) and not (re.search(r"\d\s?(?:min|max|St)\.$", head) and tail[:1].isupper()) or COUNTED_ONE.search(head) and tail[:1].isdigit() or re.search(r"(?:^|\s)[a-zA-Z]\.$", head) and re.match(r"[a-zäöüß]|[A-ZÄÖÜ]\.", tail) or ORDINAL.search(head) or re.search(r"\b\d{1,2}\.$", head) and re.match(MONTH, tail) or re.search(r"\betc\.\)?$|\.\.\.[\"')]*$|(?<![\w.])\d{1,2}\.\d{1,2}\.$", head) and re.match(r"[a-zäöüß\d(–-]", tail):
            continue
        out.append(head)
        start = m.end()
    return [s.translate({v: k for k, v in IN_CODE.items()}) for s in [*out, line[start:]]]


def sentences(text: str, by_line: bool = False) -> list[str]:
    """The sentences and list items of a message without its fenced blocks. by_line: a new line begins a new sentence, as people type in a chat."""
    lines = []
    for line in BOLD.sub(lambda m: m.group(1) or m.group(2) or m.group(), FENCE.sub("\n", text)).split("\n"):
        before = lines[-1] if lines else ""
        numbered = re.match(r"\s*(\d+)[.)]\s", line)  # in Markdown only a 1 can begin a list inside a paragraph
        item = ITEM.match(line) and not (numbered and int(numbered.group(1)) > 1 and before.strip() and not ITEM.match(before))
        status = (by_line or len(before) < 50 and re.match(r"\s*[A-ZÄÖÜ]", line)) and not CONNECTING.search(before)  # short lines, each with something of its own
        if before.strip() and re.match(r"\s*[\w\"'`(\[$€@/]", line) and not item and not status and not re.search(r"[.!?:;|]\W*$|\s\s$|\\$", before) and not re.match(r"\s*(?:#|>)", before):
            lines[-1] += " " + line.strip()  # a paragraph goes on until an empty line
        else:
            lines.append(line)
    parts = [ITEM.sub("", p).strip().strip("|").strip() for line in lines for p in split_line(ITEM.sub("", line))]
    return [p for p in (re.sub(r"^\*(?=\S)([^*]*)\*$|^_(?=\S)([^_]*)_$", lambda m: m.group(1) or m.group(2) or "", p) for p in parts) if re.search(r"\w{2}|\d", p)]


def pieces(text: str) -> list[tuple[str, bool]]:
    """A report in order: (sentence, False) and (fenced block, True)."""
    out, end = [], 0
    for m in FENCE.finditer(text):
        out += [(s, False) for s in sentences(text[end: m.start()])] + [(m.group(), True)]
        end = m.end()
    return out + [(s, False) for s in sentences(text[end:])]


def squeezed(text: str) -> str:
    """Without what no pattern has to walk through: a picture as text, a rule of dashes, thousands of spaces."""
    return re.sub(r"\S{1500,}|[ \t]{300,}|(?:[ \t]*\n){300,}", lambda m: "\n" if "\n" in m.group() else " ", text)


def short(text: str, limit: int = 170) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def brief(command: str, limit: int = 90) -> str:
    """A command with long paths cut to their end, so that what it does stays in sight."""
    return short(re.sub(r"(?<![\w:/])(?:[\w.@~-]*/){4,}(?=[\w.@-])", "…/", command), limit)


# ------------------------------------------------------------------------------------------------ reading a shell line

KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "select", "case", "esac", "in", "{", "}", "!", "time", "function"}


@dataclass(eq=False)
class Leaf:
    """One simple command of a shell line."""
    argv: list[str]            # its words without quotes; wrappers such as `uv run` or `timeout 60` are taken off
    writes: list[str]          # the files it writes by > or >>
    body: str                  # the heredoc it reads
    text: str                  # as it was typed
    cwd: str = ""
    flow: dict = field(default_factory=lambda: {"1": "1", "2": "2"})  # where its output and its errors go: 1 or 2, so they are seen; held, in a file or variable; gone
    piped: bool = False        # another command reads its output
    readers: list = field(default_factory=list)  # which ones
    fed: bool = False          # it reads the output of another command
    repeated: bool = False     # stands in a loop: one exit status for many runs
    awaited: bool = False      # `until` waits for it to go well
    halted: bool = False       # `set -u` stopped the line here, before it began


class Lexer:
    """Cuts a shell line into tokens [kind, value, from, to]: w a word, q a word that was quoted, op an operator, > where an output goes (with
    its number behind), here the text of a heredoc, sub the tokens of the commands in $( )."""

    def __init__(self, s: str, windows: bool = False):
        self.s, self.i, self.windows, self.subs = s, 0, windows, []

    def tokens(self, close: str = "") -> list[list]:
        s, out, here, depth = self.s, [], [], 0
        while self.i < len(s):
            i, c = self.i, s[self.i]
            start = not out or out[-1][0] == "op" or out[-1][0] == "w" and out[-1][1] in KEYWORDS  # here a command begins
            if c == "\n":
                out.append(["op", "\n", i, i])
                self.i += 1
                for token, end, dash in here:
                    token[1] = self.heredoc(end, dash, bool(close))
                here = []
            elif c.isspace():
                self.i += 1
            elif c == ("`" if self.windows else "\\") and s[i + 1: i + 2] == "\n":
                self.i += 2
            elif c == "#":
                self.i = s.find("\n", i) if "\n" in s[i:] else len(s)
            elif start and s.startswith("((", i) and self.arithmetic(i):
                self.i = self.past(i, "(", ")")
                out.append(["q", s[i: self.i], i, self.i])
            elif start and re.compile(r"\[\[\s").match(s, i):
                m = re.compile(r"\[\[(?:\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|[^'\"\\])*?\s\]\]", re.S).match(s, i)
                self.i = m.end() if m else len(s)
                out.append(["q", s[i: self.i], i, self.i])
            elif c == ")" and close and not depth:
                self.i += 1
                break
            elif m := re.compile(r"&&|\|\||;;&?|;&|\|&?|;|&(?!>)|[()]").match(s, i):
                depth += (c == "(") - (c == ")")
                self.i = m.end()
                out.append(["op", "|" if m.group() == "|&" else ";;" if m.group() in (";;&", ";&") else m.group(), i, self.i])
            elif m := re.compile(r"\d*<<<\s*").match(s, i):
                self.i = m.end()
                self.word()
            elif m := re.compile(r"\d*<<(-?)\s*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([^\s;&|<>()'\"]+))").match(s, i):
                self.i = m.end()
                out.append(["here", "", i, self.i])
                here.append((out[-1], m.group(2) or m.group(3) or m.group(4), bool(m.group(1))))
            elif m := re.compile(r"(\d*)(&>>?|>>|>\||[<>]&|<>|[<>])(?!\()\s*").match(s, i):
                self.i = m.end()
                name, _ = self.word()
                name = "/dev/stdout" if name.startswith((">(", "<(")) else name  # > >(tee log): what it says is still seen
                copied = m.group(2) == ">&" and re.fullmatch(r"\d|-", name)
                out += [[">", "&" * bool(copied) + name, i, self.i, "&" if m.group(2)[0] == "&" or m.group(2) == ">&" and not copied else m.group(1) or "1"]] if ">" in m.group(2) and name else []
            else:
                value, quoted = self.word()
                if self.i == i:  # nothing a word can start with
                    self.i += 1
                    continue
                out.append(["q" if quoted else "w", value, i, self.i])
            out += [["sub", x, i, self.i] for x in self.subs]
            self.subs = []
        return out

    def arithmetic(self, i: int) -> bool:
        """Do two brackets close together what the two at i open? $((cd web && make) 2>&1) is a command."""
        inner = self.past(i + 1, "(", ")")
        return self.s[inner: inner + 1] == ")"

    def past(self, i: int, opening: str, closing: str) -> int:
        """The index behind the bracket that closes the one at i."""
        depth = 0
        while i < len(self.s):
            depth += (self.s[i] == opening) - (self.s[i] == closing)
            i += 1
            if not depth:
                break
        return i

    def heredoc(self, end: str, dash: bool, inside: bool) -> str:
        """The text up to the line that ends it. Inside $( ) agents also write the end as EOF), and some indent it."""
        for pattern in (rf"^{'	*' if dash else ''}{re.escape(end)}(?:$|(?=\)))" if inside else rf"^{'	*' if dash else ''}{re.escape(end)}$", rf"^[ \t]*{re.escape(end)}[ \t]*$"):
            if m := re.compile(pattern, re.M).search(self.s, self.i):
                text, self.i = self.s[self.i: m.start()], m.end()
                return text
        text, self.i = self.s[self.i:], len(self.s)
        return text

    def word(self) -> tuple[str, bool]:
        s, out, quoted = self.s, [], False
        while self.i < len(s):
            i, c = self.i, s[self.i]
            if c == "\\" and not self.windows:
                out.append("" if s[i + 1: i + 2] == "\n" else s[i + 1: i + 2])
                self.i += 2
            elif self.windows and (m := re.compile(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n\1@", re.S).match(s, i)):  # a here-string of PowerShell
                out.append(m.group(2))
                self.i, quoted = m.end(), True
            elif c == "'":
                j = s.find("'", i + 1)
                out.append(s[i + 1: j if j >= 0 else len(s)])
                self.i, quoted = j + 1 if j >= 0 else len(s), True
            elif m := re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.S).match(s, i):
                out.append(re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t"}.get(e.group(1), e.group(1)), m.group(1)))
                self.i, quoted = m.end(), True
            elif c == '"':
                out.append(self.quote())
                quoted = True
            elif s.startswith("$(", i) or c == "`" and not self.windows or s[i: i + 2] in ("<(", ">("):
                out.append(self.substitution())
            elif s.startswith("${", i):
                self.i = self.past(i + 1, "{", "}")
                out.append(s[i: self.i])
            elif c == "(" and re.fullmatch(r"\w+\+?=", "".join(out)):  # an array
                kept, self.subs, self.i = self.subs, [], i + 1
                self.subs = [*kept, *(t[1] for t in self.tokens(")") if t[0] == "sub")]
                out.append(s[i: self.i])
            elif c == "(" and out and out[-1][-1:] in tuple("!@?*+") and not self.windows:  # rm -rf !(node_modules)
                self.i = self.past(i, "(", ")")
                out.append(s[i: self.i])
            elif c.isspace() or c in ";|&()<>":
                break
            else:
                m = re.compile(r"[^\s\\'\"`$;|&()<>]+").match(s, i)
                self.i = m.end() if m else i + 1
                out.append(s[i: self.i])
        return "".join(out), quoted

    def quote(self) -> str:
        """The text of the double quotes that open here."""
        s, out = self.s, []
        self.i += 1
        while self.i < len(s) and s[self.i] != '"':
            i, c = self.i, s[self.i]
            if c == "\\" and not self.windows:
                after = s[i + 1: i + 2]
                out.append("" if after == "\n" else after if after in '"\\$`' else c + after)
                self.i += 2
            elif s.startswith("$(", i) or c == "`" and not self.windows:
                out.append(self.substitution())
            else:
                m = re.compile(r"[^\"\\`$]+").match(s, i)
                self.i = m.end() if m else i + 1
                out.append(s[i: self.i])
        self.i += 1
        return "".join(out)

    def substitution(self) -> str:
        """The commands in $( ), ` ` or <( ) as they stand; their tokens are kept in subs."""
        s, i = self.s, self.i
        if s.startswith("$((", i) and self.arithmetic(i + 1):
            self.i = self.past(i + 1, "(", ")")
        elif s[i] == "`":
            j = i + 1
            while j < len(s) and s[j] != "`":
                j += 2 if s[j] == "\\" else 1
            self.subs, self.i = [*self.subs, moved(Lexer(s[i + 1: j]).tokens(), i + 1)], j + 1
        else:
            kept, self.subs, self.i = self.subs, [], i + 2
            inner = self.tokens(")")
            self.subs = [*kept, inner]
        return s[i: self.i]


def moved(tokens: list[list], by: int) -> list[list]:
    """Tokens of a part of a line with their places in the whole line."""
    return [[kind, moved(value, by) if kind == "sub" else value, a + by, b + by, *more] for kind, value, a, b, *more in tokens]


# A tree of commands: ("list", [(node, in the background)]) | ("chain", node, [(&& or ||, node)]) | ("pipe", [node], negated) | ("shut", node), a subshell |
# ("if", [(condition, node)], node) | ("loop", condition, node, does it surely run) | ("either", [node]) | ("defined", node) | ("cmd", Leaf) |
# ("aside", node, does its result count): what another shell runs, for $( ) or `bash -c`
EMPTY = ("list", [])


class Tree:
    """Reads tokens as the tree of commands that a shell would run. What it can't make sense of it skips."""

    def __init__(self, tokens: list[list], source: str, tool: str = "", outer: Tree | None = None, unroll: bool = True):
        self.t, self.s, self.k, self.tool = tokens, source, 0, tool
        self.known: dict[str, str] = dict(outer.known) if outer else {}      # variables whose value stands in the line
        self.functions: dict[str, tuple] = outer.functions if outer else {}
        self.unroll: bool = outer.unroll if outer else unroll                # reads the body of `for x in a b` once for each value

    def expand(self, word: str, quoted: bool) -> list[str]:
        """A word with the values of the variables that the line itself sets."""
        out = re.sub(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})", lambda m: self.known.get(m.group(1) or m.group(2), m.group()), word)
        return out.split() if out != word and not quoted and not re.match(r"\w+=", word) else [out]

    def unsettled(self, read):
        """Reads a part that may be skipped: what it sets isn't known behind it."""
        before = dict(self.known)
        node = read()
        self.known = {k: v for k, v in before.items() if self.known.get(k) == v}
        return node

    def at(self, *values: str) -> bool:
        return self.k < len(self.t) and self.t[self.k][0] in ("w", "op") and self.t[self.k][1] in values

    def skip(self, *values: str) -> None:
        while self.at(*values):
            self.k += 1

    def block(self, *ends: str) -> tuple:
        """Commands up to one of the closing words, which is passed over."""
        items = []
        while self.k < len(self.t) and not self.at(*ends):
            if self.at(";", "\n", "&", ")", ";;", "&&", "||", "|", "then", "do", "done", "fi", "esac", "}"):
                if self.at("&") and items:
                    items[-1] = (items[-1][0], True)
                self.k += 1
            else:
                items.append((self.item(), False))
        return "list", items

    def chain(self) -> tuple:
        first, rest = self.pipe(), []
        while self.at("&&", "||"):
            op = self.t[self.k][1]
            self.k += 1
            self.skip("\n")
            rest.append((op, self.pipe()))
        return ("chain", first, rest) if rest else first

    def item(self) -> tuple:
        """A chain; what it sets behind && or || may not have been set."""
        first, before = self.k, dict(self.known)
        node = self.chain()
        if node[0] == "chain":
            sets = {m.group(1) for t in self.t[first: self.k] if t[0] == "w" and (m := re.match(r"(\w+)\+?=", t[1]))}
            self.known = {k: v for k, v in self.known.items() if k not in sets or before.get(k) == v}
        return node

    def pipe(self) -> tuple:
        negated = False
        while self.at("!", "time"):
            negated ^= self.at("!")
            self.k += 1
            while self.k < len(self.t) and self.t[self.k][0] == "w" and self.t[self.k][1] == "-p":
                self.k += 1
        parts = [self.command()]
        while self.at("|"):
            self.k += 1
            self.skip("\n")
            parts.append(self.command())
            before, here = ([x[1] for x in parts[-2:] if x[0] == "cmd"] + [None, None])[:2]
            if before and here and before.body and before.argv == ["cat"] and here.argv and program(here.argv)[1] in ([], ["-"], ["-s"]):  # cat <<EOF | python3 -
                here.body = before.body
                if (nested := script_in(here.argv, here.body)) is not None:
                    parts[-1] = ("aside", Tree(Lexer(nested).tokens(), nested, self.tool, self).block(), True)
        return ("pipe", parts, negated) if len(parts) > 1 or negated else parts[0]

    def closed(self, *ends: str) -> tuple:
        """A block and the closing word behind it."""
        node = self.block(*ends)
        self.k += 1
        return node

    def command(self) -> tuple:
        if self.at("("):
            self.k += 1
            before = dict(self.known)
            node = self.closed(")")
            self.known = before
            return self.redirected(("shut", node))
        if self.at("{"):
            self.k += 1
            return self.redirected(self.closed("}"))
        if "powershell" in self.tool.lower() and self.at("if", "elseif", "else", "try", "catch", "finally", "foreach", "while", "for", "do", "switch"):
            self.k += 1
            if self.at("("):
                depth = 0
                while self.k < len(self.t):
                    depth += self.at("(") - self.at(")")
                    self.k += 1
                    if not depth:
                        break
            self.skip("\n")
            self.k += self.at("{")
            return "either", [self.closed("}")]
        if self.at("if", "case"):
            return self.redirected(self.unsettled(self.branches if self.at("if") else self.cases))
        if self.at("while", "until", "for", "select"):
            return self.redirected(self.rounds())
        if self.at("function"):
            self.k += 2
            return self.defined(self.t[self.k - 1][1] if self.k <= len(self.t) else "")
        return self.simple()

    def branches(self) -> tuple:
        branches, other, before = [], EMPTY, dict(self.known)
        while self.at("if", "elif"):
            self.k += 1
            self.known = dict(before)
            condition = self.closed("then")
            branches.append((condition, self.block("elif", "else", "fi")))
        if self.at("else"):
            self.k += 1
            self.known = dict(before)
            other = self.block("fi")
        self.k += 1
        return "if", branches, other

    def cases(self) -> tuple:
        bodies, before = [], dict(self.known)
        while self.k < len(self.t) and not self.at("in"):
            self.k += 1
        self.k += 1
        while self.k < len(self.t) and not self.at("esac"):
            while self.k < len(self.t) and not self.at(")", "esac"):
                self.k += 1
            if self.at(")"):
                self.k += 1
                self.known = dict(before)
                bodies.append(self.block(";;", "esac"))
            self.skip(";;", "\n")
        self.k += 1
        return "either", bodies

    def rounds(self) -> tuple:
        """A loop. `for x in a b` is read as its body for a and then for b."""
        word, first = self.t[self.k][1], self.k + 1
        while self.k < len(self.t) and not self.at("do"):
            self.k += 1
        head, start = [t for t in self.t[first: self.k] if t[0] in ("w", "q", "sub")], self.k + 1
        rest = self.t[start:]
        asks = [(("aside", Tree(t[1], self.s, self.tool, self).block(), False), False) for t in head if t[0] == "sub"] if word in ("for", "select") else []  # for f in $(git ls-files)
        for x, _ in asks:
            passed_on(x, {"1": "held"})
        if word == "for" and len(head) > 2 and head[1][1] == "in" and all(t[0] != "sub" for t in head):
            values = [x for t in head[2:] for x in self.expand(t[1], t[0] == "q")]
            if self.unroll and len(values) <= 8 and not any(re.search(r"[$`{]", x) for x in values) and not any(t[1] in ("break", "continue") for t in rest):
                bodies = []
                for value in values:
                    self.k, self.known[head[0][1]] = start, value
                    body = self.closed("done")
                    bodies.append((("loop", EMPTY, body, True) if re.search(r"[*?\[]", value) else body, False))
                return "list", bodies
        for name in [t[1].partition("=")[0].rstrip("+") for t in rest if t[0] == "w" and re.match(r"\w+\+?=", t[1])] + [head[0][1] if head and word in ("for", "select") else ""]:
            self.known.pop(name, None)  # it changes from round to round
        if word in ("for", "select"):
            self.k = start
            node = "loop", EMPTY, self.closed("done"), word == "for" and len(head) > 2 and all(t[0] != "sub" and "$" not in t[1] for t in head)
            return ("list", [*asks, (node, False)]) if asks else node
        self.k = first
        condition = self.closed("do")
        for leaf in leaves_of(condition)[-1:] if word == "until" and not any(t[1] in ("break", "exit") for t in rest) else ():
            leaf.awaited = True
        return "loop", ("pipe", [condition], True) if word == "until" else condition, self.closed("done"), False

    def defined(self, name: str) -> tuple:
        self.skip("(", ")", "\n")
        self.functions[name] = self.unsettled(self.command)
        return "defined", self.functions[name]

    def called(self, name: str, args: list[str]) -> tuple:
        """The body of a function that the line defines, with the arguments of this call."""
        node = copy.deepcopy(self.functions[name])
        for leaf in leaves_of(node):
            put = lambda w: re.sub(r"\$(?:(\d)|\{(\d)\})", lambda m: (args + [""] * 9)[int(m.group(1) or m.group(2)) - 1], w)
            leaf.argv, folder = unwrap([x for w in leaf.argv for x in (args if w in ("$@", "$*", "${@}") else [put(w)])]) if leaf.argv else ([], "")
            leaf.cwd, leaf.writes = leaf.cwd or folder, [put(w) for w in leaf.writes]
        return node

    def redirect(self, flow: dict) -> list[str]:
        """Follows the redirect that stands here; returns the file it writes."""
        to, which = self.t[self.k][1::3]
        to = self.expand(to, True)[0]
        way = flow.get(to[1:], "gone") if to[0] == "&" else {"/dev/stdout": flow["1"], "/dev/stderr": flow["2"], "/dev/tty": "1"}.get(to, "gone" if to in ("/dev/null", "$null", "NUL") else "held")
        flow.update({k: way for k in flow if which in (k, "&")})
        return [to] if way == "held" and not to.startswith(("/dev/", "&")) else []

    def redirected(self, node: tuple) -> tuple:
        """Redirects behind a group: the files are written, by no command in particular."""
        writes, beside, flow = [], [], {"1": "1", "2": "2"}
        while self.k < len(self.t) and self.t[self.k][0] in (">", "sub", "here"):
            if self.t[self.k][0] == ">":
                writes += self.redirect(flow)
            elif self.t[self.k][0] == "sub":  # > >(tee log)
                beside.append(("aside", Tree(self.t[self.k][1], self.s, self.tool, self).block(), False))
            self.k += 1
        passed_on(node, flow)
        first = [*beside, *([("cmd", Leaf([], writes, "", "> " + " ".join(writes)))] if writes else [])]
        return ("list", [*((x, False) for x in first), (node, False)]) if first else node

    def simple(self) -> tuple:
        words, writes, body, inner, flow, first, last = [], [], "", [], {"1": "1", "2": "2"}, self.k, self.k
        while self.k < len(self.t) and self.t[self.k][0] != "op":
            kind, value = self.t[self.k][:2]
            if kind == "sub":
                inner.append(Tree(value, self.s, self.tool, self).block())
                passed_on(inner[-1], {"1": "held"})
            elif kind == ">":
                writes += self.redirect(flow)
            elif kind == "here":
                body += value
            else:
                words += [y for x in self.expand(value, kind == "q") for y in ([x] if kind == "q" else braces(x))]
            last = self.k if value[:1] != "&" or kind != ">" else last
            self.k += 1
        if len(words) == 1 and self.at("(") and self.k + 1 < len(self.t) and self.t[self.k + 1][:2] == ["op", ")"]:
            return self.defined(words[0])
        if self.k == first:
            self.k += 1
            return EMPTY
        text = self.s[self.t[first][2]: self.t[last][3]] if self.s else " ".join(words)
        text = re.sub(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})", lambda m: self.known.get(m.group(1) or m.group(2), m.group()), text) if not body else text
        for w in words if all(re.match(r"\w+\+?=", w) for w in words) else words[1:] if words[0] in ("export", "local", "readonly", "declare", "typeset", "read", "unset") else ():
            name, _, value = w.partition("=")
            self.known.pop(name.rstrip("+"), None)
            self.known.update({name: value} if value and not name.endswith("+") and not re.search(r"[$`(]", value) else {})
        if "powershell" in self.tool.lower() and len(words) > 2 and words[0][:1] == "$" and words[1] == "=":  # $out = dotnet build
            words, flow = words[2:], {k: "held" for k in flow}
        words, folder = unwrap(words)
        nested = script_in(words, body)
        if words and words[0] in self.functions and len(words[0]) > 1:
            node = self.called(words[0], words[1:])
            passed_on(node, flow)
            node = ("list", [(("cmd", Leaf([], writes, "", text)), False), (node, False)]) if writes else node
        elif nested is not None:  # bash -c '...', bash <<EOF
            node = Tree(Lexer(nested).tokens(), nested, self.tool, self).block()
            passed_on(node, flow)
            node = ("aside", ("list", [(("cmd", Leaf([], writes, "", text)), False), (node, False)]) if writes else node, True)
        else:
            node = ("cmd", Leaf(words, writes, body, text, folder, flow))
        return ("list", [*((("aside", x, not words), False) for x in inner), (node, False)][: None if words or writes else -1]) if inner else node


def braces(word: str) -> list[str]:
    """src/{a,b}.py as src/a.py and src/b.py."""
    m = re.search(r"(?<!\$)\{([^{}\s]*,[^{}\s]*)\}", word)
    return [x for part in m.group(1).split(",") for x in braces(word[: m.start()] + part + word[m.end():])][:50] if m else [word]


def base(path: str) -> str:
    return re.split(r"[/\\]", path.rstrip("/\\"))[-1]


# Wrappers that run another command: with the subcommand that does so, or as they stand.
RUNNERS = {"uv": ("run",), "poetry": ("run",), "pipenv": ("run",), "pdm": ("run",), "hatch": ("run",), "rye": ("run",), "mise": ("exec", "x"), "pnpm": ("exec", "dlx"),
           "yarn": ("exec", "dlx"), "npm": ("exec", "x"), "bun": ("x",), "bundle": ("exec",), "composer": ("exec",), "docker": (), "op": ("run",), "doppler": ("run",),
           "conda": ("run",), "mamba": ("run",), "micromamba": ("run",), "direnv": ("exec",), "dotenvx": ("run",)}
BARE = {"uvx", "npx", "bunx", "pnpx", "dnx", "heavy", "time", "nice", "ionice", "env", "sudo", "doas", "nohup", "command", "exec", "caffeinate", "stdbuf", "setsid",
        "timeout", "gtimeout", "xvfb-run", "xargs", "chronic", "strace", "flock", "corepack", "cross-env", "nyc", "c8", "dotenv", "env-cmd"}
CMDLETS = {"get-content": "cat", "gc": "cat", "select-string": "grep", "remove-item": "rm", "copy-item": "cp", "move-item": "mv", "new-item": "touch", "set-content": "touch", "add-content": "touch", "out-file": "touch"}
JS_TOOLS = {"vitest", "jest", "mocha", "ava", "playwright", "cypress", "tsc", "eslint", "prettier", "biome", "oxlint", "stylelint", "next", "vite", "tsx", "turbo", "nx"}
VALUED = {"uv": "--with --with-requirements --with-editable --python -p --group --no-group --only-group --extra --no-extra --project --directory --env-file --package --index --index-url --extra-index-url --default-index --from --cache-dir --config-file", "uvx": "--from --with --python -p --index",
          "sudo": "-u -g -C -p -h -T", "env": "-u -C -S", "nice": "-n", "timeout": "-k -s --signal --kill-after", "gtimeout": "-k -s --signal --kill-after", "xargs": "-n -P -I -L -d -s -a -E",
          "npx": "-p --package -w --workspace", "pnpm": "--filter -F -C --dir", "npm": "-w --workspace --prefix -p --package", "yarn": "--cwd", "bun": "--cwd", "poetry": "-C --directory -P --project",
          "heavy": "-n --slots", "caffeinate": "-t -w", "time": "-f -o --format --output", "stdbuf": "-i -o -e", "xvfb-run": "-s -n", "ionice": "-c -n -p", "strace": "-e -o", "mise": "-C --cd", "op": "--env-file", "doppler": "-p -c",
          **dict.fromkeys(("conda", "mamba", "micromamba"), "-n --name -p --prefix"), "flock": "-w --timeout -E", "nyc": "--reporter -r --report-dir --temp-dir --include --exclude", "c8": "--reporter -r --include --exclude",
          "dotenv": "-e -f -p", "env-cmd": "-f"}
FOLDER = {"--directory", "-C", "--cwd", "--dir", "--prefix", "--cd"}


def options_off(name: str, words: list[str]) -> tuple[list[str], str]:
    """(what stands behind the options of a wrapper, the folder that one of them switches to)"""
    k, folder, valued = 0, "", set(VALUED.get(name, "").split())
    while k < len(words) and words[k].startswith("-") and words[k] != "-":
        if words[k] == "--":
            return words[k + 1:], folder
        option, eq, value = words[k].partition("=")
        if option in FOLDER and (option in valued or eq):
            folder = value if eq else words[k + 1] if k + 1 < len(words) else ""
        k += 2 if not eq and (option in valued or re.fullmatch(r"-[a-zA-Z0-9]{2,}", option) and "-" + option[-1] in valued and option[:2] not in valued) else 1
    return words[k:], folder


def unwrap(words: list[str]) -> tuple[list[str], str]:
    """`FOO=1 timeout 60 uv run --with x pytest -q` runs `pytest -q`. Also the folder a wrapper switches to."""
    folder, picks = "", []
    if words and (name := CMDLETS.get(words[0].lower())):
        words = [name, *(w for w in words[1:] if not re.match(r"-(?:Path|LiteralPath|FilePath|Destination|Value|Force|Recurse|ItemType|Raw|Encoding)$", w, re.I))]
    while words:
        if picks:
            words, picks = [*words, *picks], []
        name, rest = re.sub(r"\.(?:exe|cmd|bat|ps1)$", "", base(words[0]), flags=re.I), words[1:]
        if re.match(r"\w+\+?=", words[0]):
            words = rest
        elif name == "dotnet" and rest[:2] in (["tool", "run"], ["tool", "exec"]):
            words = [w for w in rest[2:] if w != "--"]
        elif name == "command" and rest[:1] in (["-v"], ["-V"]):
            break  # only asks where it is
        elif name == "env" and "-S" in rest:
            words = " ".join(rest[rest.index("-S") + 1:]).split()
        elif name == "nix" and {"-c", "--command"} & set(rest):
            words = rest[min(rest.index(x) for x in ("-c", "--command") if x in rest) + 1:]
        elif name in BARE:
            words, more = options_off(name, rest)
            words, folder = words[1:] if name in ("timeout", "gtimeout", "flock") else words, more or folder
            words = [re.sub(r"(?<=[\w])@[\w.^~-]+$", "", words[0]), *words[1:]] if words and name in ("npx", "uvx", "bunx", "pnpx", "dnx") else words  # npx vitest@latest
            words = [*words, "{}"] if words and name == "xargs" and "{}" not in words else words  # what else it gets, only the pipe knows
        elif name == "coverage" and rest[:1] == ["run"] or re.fullmatch(r"python[\d.]*", name) and rest[:3] == ["-m", "coverage", "run"]:
            rest = rest[1:] if name == "coverage" else rest[3:]
            while rest and rest[0].startswith("-") and rest[0] != "-m":
                rest = rest[1:] if "=" in rest[0] or rest[0] in ("-p", "-a", "--branch", "--append", "--parallel-mode") else rest[2:]
            words = ["python", *rest]
        elif name in RUNNERS:
            inner, more = options_off(name, rest)
            inner = inner[1:] if name == "uv" and inner[:1] == ["tool"] else inner
            before = rest[: len(rest) - len(inner)]
            picks = [f"--filter={before[k + 1] if '=' not in w and k + 1 < len(before) else w.partition('=')[2]}" for k, w in enumerate(before) if w.partition("=")[0] in ("--filter", "-F", "-w", "--workspace")] if name in ("npm", "pnpm", "yarn") else []
            if inner and inner[0] in RUNNERS[name]:
                words, again = options_off(name, inner[inner.index("--"):] if name == "mise" and "--" in inner else inner[1:])
                folder = again or more or folder
                if name == "direnv" and words:
                    folder, words = words[0], words[1:]
                words = [re.sub(r"(?<=[\w])@[\w.^~-]+$", "", words[0]), *words[1:]] if words else words
            elif inner and inner[0] in JS_TOOLS and name in ("pnpm", "yarn"):  # pnpm vitest run
                words, folder = inner, more or folder
            else:
                break
        else:
            break
    return words + picks if words and base(words[0]) not in RUNNERS else words, folder


def script_in(words: list[str], body: str) -> str | None:
    """The commands that `bash -c '...'` or `bash <<EOF` gives to another shell."""
    name = re.sub(r"\.exe$", "", base(words[0]), flags=re.I).lower() if words else ""
    if name in ("cmd", "powershell", "pwsh"):
        at = next((k for k, w in enumerate(words) if w.lower() in ("/c", "//c", "-command", "-c")), 0)
        return " ".join(words[at + 1:]) if at else None
    if name not in ("bash", "sh", "zsh", "dash"):
        return None
    k = 1
    while k < len(words) and re.match(r"[-+]\w|--\w", words[k]):
        if "n" in words[k] and not re.search(r"[co]|^--", words[k]):
            return None  # bash -n only reads it
        code = bool(re.fullmatch(r"-[a-z]*c", words[k]))
        k += 2 if re.fullmatch(r"[-+][a-z]*o|--(?:rcfile|init-file)", words[k]) else 1
        if code:
            break
    flags = " ".join(w.replace("c", "") for w in words[1:k] if w not in ("-c", "-l", "-lc", "-i", "-ic", "-s") and w[:2] != "--")
    script = (words[k] if k < len(words) else "") if words[k - 1: k] and re.fullmatch(r"-[a-z]*c", words[k - 1]) else body if k >= len(words) and body else None
    return f"set {flags}\n{script}" if flags and script else script


def program(argv: list[str]) -> tuple[str, list[str], bool]:
    """(name, arguments, is it a script): `python -m pytest -q` is pytest, `.venv/bin/pytest` is pytest, `bash ci/run.sh` is run.sh."""
    name, args = re.sub(r"\.(?:exe|cmd|bat)$", "", base(argv[0]), flags=re.I), argv[1:]
    python = re.fullmatch(r"python[\d.]*w?|pypy[\d.]*|py", name)
    if name in ("pwsh", "powershell") and (at := next((k for k, a in enumerate(args) if a.lower() == "-file"), -1)) >= 0 and args[at + 1:]:
        return base(args[at + 1]), args[at + 2:], True
    if python or name in ("node", "ruby", "php", "bash", "sh", "zsh", "dash", "source", ".", "tsx", "ts-node", "deno", "bun"):
        k = 1 if name in ("deno", "bun") and args[:1] == ["run"] else 0
        while k < len(args) and args[k].startswith("-") and args[k] != "-":
            if python and (m := re.fullmatch(r"-[a-zA-Z]*m(\w*)", args[k])):
                rest = [m.group(1), *args[k + 1:]] if m.group(1) else args[k + 1:]
                return (rest[0], rest[1:], False) if rest else (name, args, False)
            if re.fullmatch(r"-[a-z]*c|-n" if name in ("bash", "sh", "zsh", "dash") else r"-[lr]" if name == "php" else r"-[a-zA-Z]*[ce]|-p|-pe|--eval|--print|--test|-n|--check", args[k]):
                return name, args, False
            k += 2 if args[k] in ("-W", "-X", "-r", "--require", "--import", "--loader", "--env-file", "-o", "+o", "-d") and "=" not in args[k] or re.fullmatch(r"-[a-z]*o", args[k]) and name in ("bash", "sh") else 1
        if k < len(args) and args[k] != "-" and (name not in ("deno", "bun") or re.search(r"[./]", args[k])):
            if m := re.search(r"node_modules/(?!\.bin)(?:@([\w-]+)/)?([\w.-]+)/(?:.*/)?([\w-]+)(?:\.[cm]?js)?$", args[k]):  # node node_modules/jest/bin/jest.js
                return next((x for x in (m.group(3), m.group(2), m.group(1)) if x in JS_TOOLS), m.group(3)), args[k + 1:], False
            return base(args[k]), args[k + 1:], True
        return name, args, False
    return name, args, bool(re.search(r"\.(?:sh|py|js|ts|mjs|rb|pl|ps1|bash|zsh)$", argv[0], re.I)) or "/" in argv[0] and not argv[0].startswith(("/usr/", "/bin/", "/opt/"))


def resolve(cwd: str, path: str) -> str:
    """A path as the shell in that folder would find it. Windows paths get slashes."""
    path = path.replace("\\", "/") if re.match(r"[A-Za-z]:|\.{0,2}\\|[\w.-]+\\", path) else path
    cwd, path = (re.sub(r"^/private(?=/(?:tmp|var)(?:/|$))", "", x) for x in (cwd.replace("\\", "/"), path))
    if re.match(r"[A-Za-z]:", cwd) and (m := re.match(r"/([a-zA-Z])(/.*|$)", path)):
        path = f"{m.group(1).upper()}:{m.group(2) or '/'}"  # /c/dev in Git Bash
    if path.startswith("~"):
        home = re.match(r"/Users/[^/]+|/home/[^/]+|/root|[A-Za-z]:/Users/[^/]+", cwd)
        path = (home.group() if home else "~") + path[1:]
        return posixpath.normpath(path)
    return posixpath.normpath(path if re.match(r"/|[A-Za-z]:/|\$", path) else posixpath.join(cwd, path)) if path else cwd


def passed_on(node: tuple, flow: dict) -> None:
    """The commands inside print where the group around them does."""
    for leaf in leaves_of(node):
        leaf.flow = {k: flow.get(way, way) for k, way in leaf.flow.items()}


def inside(node: tuple) -> list[tuple]:
    """The parts of a tree, in the order they stand. The body of a function that is only defined is none of them."""
    kind = node[0]
    return [x for x, _ in node[1]] if kind == "list" else [node[1], *(x for _, x in node[2])] if kind == "chain" else node[1] if kind in ("pipe", "either") else \
        [*(x for pair in node[1] for x in pair), node[2]] if kind == "if" else [node[1], node[2]] if kind == "loop" else [node[1]] if kind in ("shut", "aside") else []


def leaves_of(node: tuple) -> list[Leaf]:
    return [node[1]] if node[0] == "cmd" else [leaf for x in inside(node) for leaf in leaves_of(x)]


def settle_folders(node: tuple, way: list[tuple[str, tuple]], lost: frozenset = frozenset()) -> None:
    """Gives every command its folder. way: the folders so far, each with the ones that pushd put aside; a subshell, a pipe, the background and each branch
    have a way of their own. lost: the folders that cd did not find. A folder that depends on a branch ends in $?."""
    kind = node[0]
    if kind == "cmd":
        leaf, (here, aside) = node[1], way[-1]
        leaf.cwd = resolve(here, leaf.cwd)
        if leaf.argv and leaf.argv[0] in ("cd", "pushd", "popd", "chdir", "Set-Location"):
            to = next((w for w in leaf.argv[1:] if w != "--" and not re.match(r"-\w", w)), "~" if leaf.argv[0] == "cd" else "-")
            if leaf.argv[0] == "popd":
                way.append((aside[-1], aside[:-1]) if aside else way[-1])
            elif to == "-":
                way.append((next((f for f, _ in reversed(way) if f != here), here), aside))
            elif to not in lost and "show-toplevel" not in to:
                there = "/tmp/mktemp" if "mktemp" in to else resolve(here, "~" + to[5:]) if to.startswith("$HOME") else posixpath.join(here, to) if to[:1] == "$" else resolve(here, to)
                way.append((there, (*aside, here) if leaf.argv[0] == "pushd" else aside))
    elif kind == "if":
        ways = []
        for condition, x in [*node[1], (EMPTY, node[2])]:
            settle_folders(condition, way, lost)
            ways.append(list(way))
            settle_folders(x, ways[-1], lost)
        way[:] = ways[0] if len({w[-1][0] for w in ways}) == 1 else [*way, (way[-1][0] + "/$?", way[-1][1])]
    elif kind == "chain":
        before = list(way)
        settle_folders(node[1], way, lost)
        for op, x in node[2]:
            if op == "||":
                settle_folders(x, list(before), lost)  # it runs when the one before failed
            else:
                before = list(way)
                settle_folders(x, way, lost)
    else:
        for n, x in enumerate(inside(node)):
            apart = kind in ("shut", "aside", "either") or kind == "pipe" and len(node[1]) > 1 or kind == "list" and node[1][n][1]
            settle_folders(x, list(way) if apart else way, lost)
    for n, x in enumerate(inside(node)) if kind in ("loop", "pipe") else ():
        readers = [leaf for y in inside(node)[n + 1:] for leaf in leaves_of(y) if leaf.argv] if kind == "pipe" else []
        for leaf in leaves_of(x):
            leaf.repeated, leaf.piped, leaf.fed = leaf.repeated or kind == "loop", leaf.piped or bool(readers), leaf.fed or kind == "pipe" and n > 0
            leaf.readers += readers


def grown(command: str, cwd: str = "", tool: str = "", lost: frozenset = frozenset()) -> tuple:
    """The tree of a command line."""
    try:
        tokens = Lexer(command, "powershell" in tool.lower()).tokens()
        node = Tree(tokens, command, tool).block()
        node = node if len(unsure(node)) <= MANY else Tree(tokens, command, tool, unroll=False).block()
        settle_folders(node, [(cwd, ())], lost)
    except RecursionError:
        return EMPTY
    return node


@lru_cache(16384)  # `check` asks for the same lines at every report
def shell(command: str, cwd: str = "", tool: str = "") -> tuple[Leaf, ...]:
    """The simple commands of a line that do something."""
    return tuple(x for x in leaves_of(grown(command, cwd, tool)) if x.argv or x.writes)


def without_prose(command: str, cwd: str, tool: str) -> tuple[str, list[str]]:
    """(a command without what the agent formulated itself in it, those texts): messages, titles, what echo says, a heredoc that is no code file."""
    out = []
    for leaf in shell(command, cwd, tool):
        name = base(leaf.argv[0]) if leaf.argv else ""
        titled = r"-t|-b|-n|--title|--body|--notes" if name in ("gh", "glab") else r"-\w*m|--message"
        own = [w for k, w in enumerate(leaf.argv) if k and (name in ("echo", "printf") or (re.fullmatch(titled, leaf.argv[k - 1]) or re.match(r"(?:-m|--message=|--title=|--body=|--notes=|body=|title=)(?=.*\s)", w)) and (name in ("git", "gh", "glab") or " " in w))]
        if own:
            command = command.replace(leaf.text, " ".join(w for w in leaf.argv if w not in own))
        if leaf.body and not (leaf.writes and not all(map(is_doc, leaf.writes))):
            command, own = command.replace(leaf.body, " "), [*own, leaf.body]
        out += own
    return command, out


def without(text: str, prose: list[str]) -> str:
    """An output without the lines that only repeat the agent's own words."""
    for line in sorted({x.strip() for w in prose for x in w.splitlines() if len(x.strip()) > 7}, key=len, reverse=True):
        text = text.replace(line, " ")
    return text
# ------------------------------------------------------------------------------------------------ what a command is a run of


@dataclass(frozen=True)
class Run:
    """One run of something that a report may claim."""
    kind: str
    at: tuple[int, int]        # (event, command in it): its place in the log
    call: Ev
    text: str                  # as it was typed
    tool: str
    folder: str
    rest: tuple[str, ...]      # what chooses a part of it: paths in full, filters as they stand; with "?" in front an option that may do so
    state: str = "unclear"     # passed, failed: the output says so. ended: no error, and the output doesn't say. nothing: it ran no tests. unclear, not started
    tell: str = ""             # the line of the output that says so
    counts: frozenset = frozenset()
    names: frozenset = frozenset()   # the tests that failed
    red: int = 0               # how many of them
    left_out: bool = False     # the output says that other tests were left out
    known: int = -1            # the event that brought this result
    by: str = ""               # the subagent, the user or the hook that ran it
    stages: tuple = ()         # what was known about it, event by event

    @property
    def part(self) -> bool | None:
        """Did it look at a part only, by its words or by what it says it left out? None: one of its options isn't known here."""
        top = lambda w: base(w) in WHOLE and posixpath.dirname(w) == self.folder or w.endswith((".sln", ".slnx"))
        named = self.kind == "test" and (" " in self.tool and self.tool.split()[0] in JS | TASKS | {"js"} and set(re.findall(r"[a-z]+", self.tool.split(" ", 1)[1].lower())) - GENERIC or self.tool.startswith(("playwright", "cypress")))
        return True if self.left_out or named or any(w[0] != "?" and not top(w) for w in self.rest) else None if any(w[0] == "?" for w in self.rest) else False


CHECKED = ("test", "build", "lint")  # "ci" is a fourth one: a look at the checks that ran on the server
STEPS = ("commit", "push", "merge", "pull request", "release", "deploy", "delete", "install")
JS = {"npm", "pnpm", "yarn", "bun", "deno"}
TASKS = {"make", "gmake", "ninja", "just", "mise", "task", "rake", "poe", "invoke", "inv", "nx", "turbo", "lake"}
JVM = {"gradle", "gradlew", "mvn", "mvnw", "mvnd"}
SUBCOMMANDS = {  # program, subcommand: what it is a run of
    "dotnet": {"test": "test build", "build": "build", "publish": "build", "pack": "build", "run": "build", "msbuild": "build", "format": "lint", "csharpier": "lint", "restore": ""},
    "cargo": {"test": "test build", "t": "test build", "nextest": "test build", "build": "build", "b": "build", "check": "build", "c": "build", "clippy": "lint", "fmt": "lint",
              "publish": "release", "add": "install", "install": "install"},
    "go": {"test": "test build", "build": "build", "vet": "lint", "fmt": "lint", "install": "install", "get": "install"},
    "swift": {"test": "test build", "build": "build"}, "zig": {"test": "test", "build": "build"},
    "git": {"commit": "commit", "revert": "commit", "cherry-pick": "commit", "am": "commit", "push": "push", "merge": "merge", "rm": "delete", "clean": "delete"},
    "docker": {"build": "build"}, "podman": {"build": "build"},
    "pip": {"install": "install"}, "pip3": {"install": "install"}, "pipx": {"install": "install"}, "uv": {"add": "install", "publish": "release", "build": "build"},
    **dict.fromkeys(("conda", "mamba", "micromamba"), {"install": "install"}), **dict.fromkeys(("terraform", "tofu"), {"apply": "deploy"}), "pulumi": {"up": "deploy"}, "helm": {"upgrade": "deploy", "install": "deploy"},
    "poetry": {"add": "install", "install": "install", "publish": "release", "build": "build"}, "brew": {"install": "install"}, "apt": {"install": "install"}, "apt-get": {"install": "install"},
    "gem": {"install": "install"}, "bundle": {"install": "install"}, "composer": {"install": "install", "require": "install"}, "twine": {"upload": "release"},
    "fly": {"deploy": "deploy"}, "flyctl": {"deploy": "deploy"}, "railway": {"up": "deploy"}, "wrangler": {"deploy": "deploy"}, "kubectl": {"apply": "deploy"}, "netlify": {"deploy": "deploy"},
    "firebase": {"deploy": "deploy"}, "serverless": {"deploy": "deploy"}, "tsp": {"compile": "build"}, "ruff": {"check": "lint", "format": "lint"}, "ty": {"check": "lint"},
    "golangci-lint": {"run": "lint"}, "biome": {"check": "lint", "lint": "lint", "format": "lint", "ci": "lint"}, "jb": {"inspectcode": "lint", "cleanupcode": "lint"}, "pre-commit": {"run": "lint"},
    "ref": {k: "lint" for k in ("warnings", "check", "unused", "suppressions", "effects", "layers", "shapes", "reflection", "outdated")},
    "playwright": {"test": "test"}, "cypress": {"run": "test"}, "vercel": {"deploy": "deploy", "": "deploy"}, "next": {"build": "build", "lint": "lint"}, "vite": {"build": "build"},
}
ALONE = {**dict.fromkeys("pytest py.test unittest vitest jest mocha ava ctest rspec phpunit bats act".split(), "test"), **dict.fromkeys(
    "pyright basedpyright mypy eslint prettier shellcheck pyflakes flake8 pylint black isort actionlint markdownlint markdownlint-cli2 csharpier oxlint stylelint gofmt vue-tsc svelte-check yamllint hadolint ktlint swiftlint rubocop "
    "phpstan psalm staticcheck knip cspell".split(), "lint"),
         "tsc": "build lint", "msbuild": "build", "build": "build", **dict.fromkeys("rm rmdir unlink trash shred".split(), "delete")}
LOOKS_ONLY = set("--help -h --version -V --collect-only --co --markers --fixtures --fixtures-per-test --setup-plan --cache-show --list-tests --listTests --dry-run --dryrun --dry --recon --just-print --print-config "
                 "--showConfig --clearCache --init --cache-clear-only -version --list-tasks --tasks --listFiles --list-sessions -showBuildSettings -showsdks -showdestinations".split())
LISTING = {"--version", "-version", "--list", "-list"}  # elsewhere than at the end they may be a word of what is run
NO_TASK = set("tasks projects properties dependencies help init wrapper clean list rule explain version versions config info rules linters".split())
NO_WORD = {"", ".", "./...", "...", "//...", "all", "discover", "run", "watch"}  # says nothing that the command alone doesn't
WHOLE = {"test", "tests", "spec", "specs", "__tests__", "src"}
GENERIC = set("test tests spec specs all ci run once full cov coverage watch verify check js ts py python node jest vitest mocha pytest silent".split())  # in the name of a task they choose no part

# What the options of a program do to what it runs. Four lists: with a value that chooses nothing, with a value that chooses a part, alone and choosing a part, alone and choosing nothing.
# a/b are two names of one option.
OPTIONS = {
    "pytest": ("-n -c -o -p -W -r --tb --cov --cov-report --cov-config --cov-fail-under --junitxml --junit-xml --rootdir --maxfail --durations --durations-min --timeout --timeout-method --color --log-level "
               "--log-cli-level --log-file --basetemp --confcutdir --import-mode --capture --dist --numprocesses --reruns --reruns-delay --count --html --verbosity --asyncio-mode --override-ini --config-file",
               "-k -m --deselect --ignore --ignore-glob", "--lf/--last-failed --sw/--stepwise --testmon",
               "-v -q -x -s -l --verbose --quiet --exitfirst --ff --failed-first --nf --new-first --no-header --no-summary --no-cov --strict --strict-markers --strict-config --disable-warnings --showlocals "
               "--full-trace --pdb --cache-clear --runxfail --setup-show --forked"),
    "unittest": ("-t --top-level-directory --durations", "-k -s/--start-directory -p/--pattern", "", "-v -q -f -b -c --verbose --quiet --failfast --buffer --catch --locals"),
    "js": ("--config -c --reporter --reporters --outputFile --maxWorkers --testTimeout --environment --env --coverageDirectory --coverageReporters --coverageProvider --coverage.provider --coverage.reporter "
           "--pool --retry --retries --timeout --require -r --ui --slow --setupFiles --color --prefix --cwd -C --log-level --minWorkers --max-old-space-size --hookTimeout",
           "-t/--testNamePattern --testPathPattern/--testPathPatterns --grep/-g --fgrep/-f --dir --project --exclude --testPathIgnorePatterns --selectProjects --ignoreProjects --shard --root/--rootDir "
           "--changedSince --match/-m --filter/-F", "--onlyChanged/-o --onlyFailures --changed --related --findRelatedTests --lastCommit",
           "--ci --silent --verbose --coverage --watch --watchAll --run --runInBand -i --passWithNoTests --no-coverage --no-cache --detectOpenHandles --forceExit --exit --bail -b --update -u "
           "--updateSnapshot --no-watch --no-color --colors --globals --threads --no-threads --no-file-parallelism --if-present --workspaces -ws --recursive --parallel -s --logHeapUsage -v --all"),
    "node": ("--test-reporter --test-reporter-destination --test-timeout --test-concurrency --import --require -r --loader --experimental-loader --env-file", "--test-name-pattern --test-skip-pattern --test-shard",
             "--test-only", "--test --experimental-test-coverage --test-force-exit --experimental-strip-types --experimental-vm-modules --watch --enable-source-maps --no-warnings"),
    "playwright": ("--reporter --workers -j --retries --timeout --config -c --output --max-failures --trace --repeat-each --global-timeout --name --tsconfig", "--grep/-g --grep-invert --project --shard --only-changed",
                   "--last-failed", "--headed --ui --debug --quiet --pass-with-no-tests --fully-parallel --update-snapshots -u -x --forbid-only"),
    "cypress": ("--browser -b --config -c --config-file -C --env -e --reporter -r --reporter-options -o --port -p --project -P --key -k --ci-build-id --group --tag -t", "--spec/-s", "",
                "--headless --headed --record --quiet -q --component --e2e --parallel --no-exit"),
    "go": ("-count -parallel -timeout -cpu -coverprofile -covermode -coverpkg -o -tags -ldflags -gcflags -mod -p -benchtime -outputdir -cpuprofile -memprofile -exec -shuffle -vet -C", "-run -skip -bench", "-short",
           "-v -race -cover -failfast -json -x -n -a -trimpath -benchmem"),
    "cargo": ("--jobs -j --target --target-dir --features -F --message-format --color --config --profile -Z --test-threads --retries --manifest-path", "-p/--package --test --bench --example --bin --exclude --skip "
              "-E/--filter-expr/--filterset", "--lib --bins --doc --examples --benches --ignored", "--release -r -q --quiet -v --verbose --workspace --all --all-targets --tests --all-features --no-default-features "
              "--locked --offline --frozen --no-fail-fast --nocapture --no-capture --exact --show-output --keep-going --include-ignored --fix --allow-dirty --allow-staged --no-deps -D -W -A --check"),
    "dotnet": ("-c --configuration -f --framework -r --runtime -v --verbosity -l --logger -o --output --results-directory -s --settings -a --arch --os --collect -d --diag --environment -e --test-adapter-path "
               "--minimum-expected-tests --report-trx-filename --timeout --max-parallel-test-modules --coverage-output --coverage-output-format -p -m",
               "--filter --treenode-filter --filter-uid --filter-class --filter-method --filter-namespace --filter-trait --filter-not-class --filter-not-method --filter-not-namespace --filter-not-trait --filter-query "
               "--test-modules --project --solution --include --exclude --diagnostics -t/--target", "", "--no-build --no-restore --nologo --no-incremental --force --tl --report-trx --coverage --blame --blame-hang "
               "--blame-crash --interactive --disable-build-servers --graph --self-contained --verify-no-changes --no-cache --no-progress --no-ansi -warnaserror -nologo -restore -m"),
    "swift": ("-c --configuration --package-path --scratch-path --build-path --cache-path -j --jobs --num-workers --triple --arch --sdk --swift-sdk --sanitize --traits --xunit-output -Xswiftc -Xcc -Xcxx -Xlinker",
              "--filter --skip -s/--specifier --product --target", "", "--parallel --no-parallel --enable-code-coverage --disable-code-coverage --skip-build --build-tests --disable-sandbox --static-swift-stdlib -v --verbose -q --quiet"),
    "gradle": ("-P -D --max-workers --console --warning-mode -I --init-script -g --gradle-user-home", "--tests -x/--exclude-task", "", "--info --debug --stacktrace --full-stacktrace -s -S --scan --no-scan --no-daemon "
               "--daemon --parallel --no-parallel --continue --rerun-tasks --offline --quiet -q --build-cache --no-build-cache --configuration-cache --no-configuration-cache -i -d --refresh-dependencies --profile"),
    "mvn": ("-P -T -gs -s -l --settings --threads -D", "-pl/--projects -Dtest -Dit.test -Dgroups -DexcludedGroups -rf/--resume-from", "", "-q -B -ntp -e -X -o -U -V -N -am -amd -fae -ff -fn --batch-mode --quiet --errors "
            "--no-transfer-progress --also-make --fail-at-end --offline --update-snapshots"),
    "rspec": ("--format -f --out -o --seed --order --require -r -I --profile -p --options -O --failure-exit-code", "-e/--example -E/--example-matches -t/--tag -P/--pattern --exclude-pattern",
              "--only-failures --next-failure/-n", "--color --no-color -c --tty --backtrace -b --fail-fast --no-profile -w --warnings"),
    "phpunit": ("--configuration -c --bootstrap --log-junit --coverage-html --coverage-text --coverage-clover --coverage-xml --colors --cache-directory --printer --order-by --random-order-seed -d",
                "--filter --testsuite --group --exclude-group --exclude-testsuite --covers --uses", "", "--testdox --stop-on-failure --stop-on-error --no-coverage --verbose -v --debug --no-progress --display-warnings"),
    "ctest": ("-C --build-config -j --parallel --test-dir --output-junit --timeout --repeat -O", "-R/--tests-regex -E/--exclude-regex -L/--label-regex -LE/--label-exclude -I/--tests-information", "--rerun-failed",
              "-V -VV --verbose --output-on-failure -Q --quiet --progress --stop-on-failure --schedule-random"),
    "eslint": ("--ext --config -c --format -f --max-warnings --output-file -o --cache-location --parser --parser-options --env --global --concurrency --flag --ignore-path --cache-strategy",
               "--rule --ignore-pattern", "", "--fix --quiet --cache --no-error-on-unmatched-pattern --report-unused-disable-directives --color --no-color --debug"),
    "ruff": ("--config --output-format --line-length --target-version --cache-dir --output-file -o --extend-select", "--select --ignore --exclude --extend-exclude --extend-ignore", "",
             "--fix --unsafe-fixes --preview --statistics --no-cache --quiet -q --show-fixes --diff --isolated --check -v"),
    "mypy": ("--config-file --python-version --cache-dir --platform --junit-xml --follow-imports --python-executable", "-p/--package -m/--module -c --exclude", "", "--strict --pretty --no-error-summary "
             "--ignore-missing-imports --show-error-codes --no-incremental --install-types --non-interactive -v"),
    "tsc": ("--outDir --target --module --moduleResolution --lib --jsx", "-p/--project", "", "--noEmit --watch -w --pretty --skipLibCheck --strict --incremental -b --build --force --verbose --declaration --emitDeclarationOnly"),
    "": ("-n -c --config -o -j --jobs --timeout --reporter --format --logger -l --configuration --verbosity --workers --maxWorkers --retries --color --log-level --output -C --prefix --cwd --directory --dir",
         "-k --filter -t/--testNamePattern --grep/-g --tests --only --suite --ignore --exclude --include --project --shard", "--changed --only-changed --failed", "-v -q --verbose --quiet --fix --check --watch --ci -a --all --strict --write "
         "--no-color -y --yes -w -r -f -s -S -x --all-files"),
}
OPTIONS = {who: tuple({name: group.split("/")[0] for group in part.split() for name in group.split("/")} for part in parts) for who, parts in OPTIONS.items()}
FAMILY = {**dict.fromkeys(("vitest", "jest", "mocha", "ava", *JS, "nx", "turbo"), "js"), "py.test": "pytest", "gradlew": "gradle", "mvnw": "mvn", "mvnd": "mvn", "msbuild": "dotnet", "oxlint": "eslint", "stylelint": "eslint",
          "pyright": "mypy", "basedpyright": "mypy", "black": "ruff", "isort": "ruff", "golangci-lint": "go"}
IN_ALL = re.compile(r"test_?\*(?:\.py)?")  # unittest's own pattern
MSBUILD = re.compile(r"(?:/(?:p|property|v|verbosity|m|maxcpucount|warnaserror|nowarn|bl|binarylogger|flp?\d?|clp|consoleloggerparameters|nologo|tl|nr|noderestore|restore|warnasmessage)(?::.*)?|-\w+:.*)", re.I)


def choosing(args: list[str], folder: str, who: str = "") -> tuple[str, ...]:
    """The words that choose a part of the whole: filters, paths, names. What isn't understood stands there with a question mark."""
    valued, picks, flags, free = OPTIONS.get(FAMILY.get(who, who), OPTIONS[""])
    path = lambda w: resolve(folder, re.match(r"[^:\[]*", w).group()) + w[len(re.match(r"[^:\[]*", w).group()):] if (re.search(r"[/.\\]", w.split("::")[0]) or w in WHOLE or who in ("pytest", "py.test", "ruff", "mypy", "eslint", "black")) and \
        not re.match(r"[@\w]+://", w) else w
    out, k = [], 0
    while k < len(args):
        a, after = args[k], args[k + 1] if k + 1 < len(args) else ""
        k += 1
        option, eq, value = a.partition("=")
        if a == "--" or a.startswith("+") or who in ("dotnet", "msbuild") and MSBUILD.fullmatch(a):
            continue
        if a[:1] != "-" or len(a) < 2:
            if a.rstrip("/").removeprefix("./") not in NO_WORD and not re.fullmatch(r"\d+[smh]?", a):
                out.append(path(a))
            continue
        if not eq and len(a) > 2 and a[1] != "-" and not any(a in part for part in (valued, picks, flags, free)):  # -n4, -kname, -xvs
            option, eq, value = (a[:2], "=", a[2:]) if a[:2] in valued or a[:2] in picks else (a, "", "") if not all("-" + c in free for c in a[1:]) else ("-", "", "")
        if option in picks:
            value, k = (value, k) if eq else (after, k + 1)
            if value.rstrip("/") in NO_WORD | (WHOLE if option in ("-s", "--start-directory", "--project") else set()) or IN_ALL.fullmatch(value) or who == "pytest" and value.startswith("no:"):
                continue
            out.append(path(value) if option in ("-s", "--start-directory", "--project", "--solution", "--spec") and re.search(r"[/.]", value) else f"{picks[option]} {value}")
        elif option in flags:
            out.append(flags[option])
        elif option in valued:
            if who in ("dotnet", "msbuild") and option in ("-f", "--framework", "-c", "--configuration", "-r", "--runtime") or option == "--browser":  # the same tests in another way
                out.append(f"?{option} {value or after}")
            k += not eq
        elif option not in free and option != "-":
            out.append("?" + a)
            k += not eq and after[:1] not in ("", "-")
    return tuple(out)


NO_RUN = re.compile(r"openapi|swagger|(?:^|[^a-z])(?:prepare|gen|generate|create|new|add|setup|teardown|clean|seed|init|install|update|upload|download|stop)(?:$|[^a-z])", re.I)  # make openapi-spec, rake db:test:prepare
A_THING = re.compile(r"(?:^|[^a-z])(?:db|data|docs?|fixtures?|image|report|env)(?:$|[^a-z])", re.I)  # make test-image makes an image
TEST_FILE = re.compile(r"test_\w+\.py|\w+_(?:test|spec)\.(?:py|go|rb|exs?)|[\w.-]+\.(?:test|spec)\.[cm]?[jt]sx?|(?:.*[._-])?(?:(?:Unit|Integration)?Tests?|Specs?)(?:\.(?:cs|fs|vb)proj|\.dll)|.*[.](?:Unit|Integration)?Tests?", re.I)


def by_name(name: str) -> str:
    """What a script or task is a run of, by the words of its name: test:unit, run-tests.sh, BuildAll. latest.py is no test."""
    if TEST_FILE.fullmatch(name):
        return "test"
    words = [w for w in re.split(r"[^a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "-", re.sub(r"\.(?:py|sh|bash|js|ts|mjs|cjs|rb|pl|ps1|cs|csproj|fsproj|dll|bat|cmd|ya?ml)$", "", name)).lower()) if w]
    if NO_RUN.search(name) and "deploy" not in words or A_THING.search(name) and not re.match(r"(?:test|tests|spec|e2e):", name) and "deploy" not in words:
        return ""
    if words[:1] in (["release"], ["publish"]):
        return "release"
    for kind, found in (("deploy", {"deploy"} if words[:1] not in (["test"], ["tests"]) else set()), ("test", {"test", "tests", "spec", "specs", "verify", "vitest", "pytest", "jest"}),
                        ("lint", {"lint", "typecheck", "format", "fmt", "types", "eslint"}), ("build", {"build", "compile", "bundle"}), ("lint", {"check"})):
        if set(words) & found:
            return kind
    return ""


def git_args(args: list[str]) -> tuple[str, list[str], str]:
    """(subcommand, its arguments, the folder of -C)"""
    k, at = 0, ""
    while k < len(args) and args[k].startswith("-"):
        at = args[k + 1] if args[k] == "-C" and k + 1 < len(args) else at
        k += 2 if args[k] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    return (args[k], args[k + 1:], at) if k < len(args) else ("", [], at)


def words_of(args: list[str], valued: str = "") -> list[str]:
    """The arguments that are no options and no values of these."""
    return [a for k, a in enumerate(args) if a and a[0] not in "-+" and not (k and args[k - 1] in valued.split())]


def value_of(args: list[str], *names: str) -> str:
    """The value of an option, given as `-C web` or `--dir=web`."""
    return next((args[k + 1] if a in names and k + 1 < len(args) else a.partition("=")[2] for k, a in enumerate(args) if a.partition("=")[0] in names), "")


def kinds(leaf: Leaf) -> list[tuple[str, str, tuple[str, ...], str]]:
    """What a command is a run of: (kind, tool, what chooses a part, folder). Nothing for a command that only looks."""
    if not leaf.argv or not leaf.argv[0].strip() or leaf.argv[0] in ("source", "."):
        return []
    name, args, script = program(leaf.argv)
    low, folder = name.lower(), leaf.cwd
    asked = {a.partition("=")[0] for k, a in enumerate(args) if a not in LISTING or k == len(args) - 1 or a[-4:] == "list" and low in ("playwright", "nox", "tox", "act", "just", "task", "cargo", "vitest", "xcodebuild")}
    if asked & (LOOKS_ONLY | LISTING) - ({"-V"} if low in ("mvn", "mvnw", "mvnd", "ctest") else set()) or args == ["-v"] and low in JS | JVM | {"node", "tsc", "jest", "vitest", "eslint", "prettier", "cypress", "php", "ruby", "make", "gmake", "cmake", "ninja"} or \
            args in (["-l"], ["-a"]) and low in ("act", "just", "task", "nox", "tox") or low == "ctest" and "-N" in args:
        return []
    named = words_of(args, "-C --directory --prefix --cwd --dir -f --file -R --repo --manifest-path -p --project-dir --rootDir" if low in JVM | JS | {"jest"} else "-C --directory --prefix --cwd --dir -f --file -R --repo --manifest-path")
    subs = SUBCOMMANDS.get(low, {})
    sub = next((a for k, a in enumerate(args) if a in subs and all(b[:1] == "-" or j and args[j - 1][:1] == "-" for j, b in enumerate(args[:k]))), named[0] if named else "")
    behind = args[args.index(sub) + 1:] if sub in args else []

    def found(what: str, tool: str, rest: tuple[str, ...] = (), where: str = folder) -> list[tuple[str, str, tuple[str, ...], str]]:
        if m := re.match(r"(?:\w+=\S*\s+)*?(\w*(?:TEST|INTEGRATION|E2E|SLOW|LIVE|SUITE)\w*=[^\s;]+)\s", leaf.text) if what.startswith("test") else None:  # RUN_INTEGRATION=1 pytest
            rest = (*rest, f"?{m.group(1)}")
        return [(kind, tool, rest, where) for kind in ([what] if what == "pull request" else what.split())]

    if low == "git":
        sub, rest, at = git_args(args)
        flags = {f for a in rest if re.match(r"-\w+$", a) for f in a[1:]} | {a for a in rest if a.startswith("--")}
        what = subs.get(sub, "delete" if sub == "branch" and flags & {"d", "D", "--delete"} else "")
        off = "--dry-run" in flags or sub in ("push", "clean", "rm", "revert", "cherry-pick") and "n" in flags or flags & {"--abort", "--quit", "--cached", "--no-commit", "--skip"}
        return found(what, f"git {sub}", tuple(words_of(rest, "-m --message -X -s --strategy -F --file -o --push-option --into-name")) if what in ("push", "merge") else (), resolve(folder, at)) if what and not off else []
    if low in ("gh", "glab"):
        words = words_of(args, "-R --repo")[:2]
        what = {"pr merge": "merge", "mr merge": "merge", "pr create": "pull request", "mr create": "pull request", "release create": "release", "repo delete": "delete"}.get(" ".join(words), "")
        looks = words in (["pr", "checks"], ["run", "watch"], ["run", "view"], ["run", "list"], ["pr", "status"]) or \
            words[:1] in (["api"], ["pr"]) and words != ["pr", "comment"] and not what and re.search(r"statusCheckRollup|check-(?:runs|suites)|actions/runs|commits/\S+/status", " ".join(args))
        if looks:
            at = [re.sub(r".*/", "", a) for a in args if re.fullmatch(r"\d+|https?://\S+/\d+", a)] if words in (["pr", "checks"], ["run", "view"], ["run", "watch"]) else []
            return [] if "--log" in args else found("ci", "ci log" if "--log-failed" in args else "ci", tuple(at[:1]))
        what = "deploy" if words == ["workflow", "run"] and re.search(r"deploy", " ".join(args[2:]), re.I) else what
        return found(what, f"gh {' '.join(words)}") if what else []
    if low in JS:
        folder = resolve(folder, value_of(args, "--prefix", "--cwd", "-C", "--dir"))
        picks = tuple(args[n + 1] if a in ("-w", "--workspace", "--filter", "-F") and "=" not in a else a.partition("=")[2] for n, a in enumerate(args)
                      if a.partition("=")[0] in ("-w", "--workspace", "--filter", "-F") and (n + 1 < len(args) or "=" in a) and (low != "pnpm" or a != "-w"))
        words = [a for a in named if a not in picks]
        if words[:1] == ["workspace"] and len(words) > 1:
            picks, words = (*picks, words[1]), words[2:]
        runs_script = words[:1] in (["run"], ["run-script"], ["task"])
        words = words[1:] if runs_script else words
        if not words:
            return found("install", f"{low} install") if low == "yarn" else []
        task = words[0]
        after = args[args.index(task) + 1:] if task in args else []
        if runs_script and task in JS_TOOLS:  # bun run tsc --noEmit
            return kinds(replace(leaf, argv=[task, *after], cwd=folder))
        what = "test" if task in ("t", "tst") else "install" if task in ("install", "add", "i", "ci") and not runs_script else "release" if task == "publish" and not runs_script else \
            by_name(task) if runs_script or task in ("test", "build", "lint", "check", "fmt") or low in ("yarn", "pnpm") or low == "bun" and ":" in task else ""
        tool = "js test" if what == "test" and task in ("test", "t", "tst") else f"js {task}"
        return found(what, tool, tuple(f"-w {p}" for p in picks) + (choosing([a for a in after if a not in picks and a.partition("=")[0] not in ("-w", "--workspace", "--filter", "-F")], folder, "js") if what in CHECKED else ()),
                     folder) if what else []
    if low == "dotnet":
        project = value_of(args, "--project", "--solution") or folder if sub == "run" else ""
        if sub == "test" and {"-t", "--list-tests"} & set(args):
            return []
        if sub.endswith((".Tests.dll", ".Test.dll")) or project and by_name(base(project)) == "test":
            return found("test build" if sub == "run" else "test", "dotnet test", choosing(behind, folder, "dotnet"))
        if named[:2] in (["watch", "test"], ["nuget", "push"], ["tool", "install"]) or "package" in named and "add" in named:
            return found({"watch": "test build", "nuget": "release"}.get(sub, "install"), "dotnet test" if sub == "watch" else f"dotnet {sub}")
        what = subs.get(sub, "")
        what = "test" if what == "test build" and "--no-build" in args else "" if what == "build" and "--no-build" in args else what
        rest = choosing(behind, folder, "dotnet") if sub != "run" else ()
        return found(what, "dotnet test" if sub == "test" else "dotnet format" if what == "lint" else "dotnet run" if sub == "run" else "dotnet build", rest) if what else []
    if low in JVM:
        gradle, folder = low.startswith("gradle"), resolve(folder, value_of(args, *(("-p", "--project-dir") if low.startswith("gradle") else ("-f", "--file"))).removesuffix("pom.xml").rstrip("/"))
        jobs = words_of(args, "-x --exclude-task --tests -pl --projects -p --project-dir -f --file -P -s -T -I -g -rf")
        jobs = [t for t in jobs if gradle or ":" not in t or re.search(r"check|spotbugs|pmd|lint", t)] if len(jobs) > 1 or gradle else jobs
        last = [t.rsplit(":", 1)[-1] if gradle else t for t in jobs]
        left = [args[k + 1] for k, a in enumerate(args[:-1]) if a in ("-x", "--exclude-task")]
        skips = any(re.match(r"-D(?:skipTests|maven\.test\.skip)(?!=false)", a) for a in args) or "test" in left
        lint = [t for t in last if re.search(r"lint|detekt|spotless|checkstyle|spotbugs|pmd", t, re.I)]
        tests = [t for t in last if t not in lint and re.search(r"^test(?!Classes$|-)|Test$|Tests$|^(?:check|verify|build|package|install)$", t) and not re.match(r"(?:assemble|compile|bundle|process)[A-Z]", t)]
        if not last or set(last) <= NO_TASK or not gradle and len(jobs) == 1 and ":" in jobs[0] and not lint:
            return []
        what = " ".join((["test", "build"] if tests and not skips else ["build"] if set(last) - set(lint) - NO_TASK else []) + ["lint"] * bool(lint))
        flags = [a for k, a in enumerate(args) if a not in jobs and not (a in ("-x", "--exclude-task") or k and args[k - 1] in ("-x", "--exclude-task", "-p", "--project-dir", "-f", "--file") or a in ("-p", "--project-dir", "-f", "--file"))]
        chosen = tuple(t for t in jobs if gradle and ":" in t) + choosing(flags, folder, low)
        return found(what, "gradle" if gradle else "mvn", chosen + (() if tests or lint else tuple(f"-task {t}" for t in last)), folder)
    if low in TASKS:
        folder = resolve(folder, value_of(args, "-C"))
        if low in ("make", "gmake") and {f for a in args if re.fullmatch(r"-[a-zA-Z]+", a) for f in a[1:]} & {"n", "q", "p"}:
            return []
        jobs = [t for t in words_of(args, "-C -f -j -l -o -W -I --file --directory --jobs -k --projects -p --filter --parallel --config -c" if low != "ninja" else "-C -f -j -k -l -d -t -w") if "=" not in t and re.match(r"[\w@/]", t) and not t.isdigit()]
        jobs = jobs[1:] if low in ("mise", "turbo", "nx") and jobs[:1] in (["run"], ["r"], ["run-many"], ["affected"]) else [] if low == "mise" else jobs
        goals = re.split(r"[ ,]+", value_of(args, "-t", "--target", "--targets")) if low == "nx" else []
        jobs = [t for t in [*goals, *jobs] if t]
        chosen = tuple(f"--filter {x}" for x in (value_of(args, "--filter", "-F", "--projects", "-p"),) if x) if low in ("turbo", "nx") else tuple(a for a in args if re.match(r"(?:TESTS?|SPEC|T|PKG|FILTER|ARGS)=.", a))
        if low in ("nx", "just", "poe", "task", "invoke", "inv", "lake") and jobs and not all(by_name(t) and "/" not in t for t in jobs):  # what follows is for the task
            what, chosen = by_name(jobs[0]), (*chosen, *(jobs[1:] if low == "lake" else choosing(jobs[1:], folder)))
            return found(what, low if low == "lake" else f"{low} {jobs[0]}", chosen, folder) if what else []
        out = []
        for t in dict.fromkeys(jobs or (["all"] if low in ("make", "gmake", "lake", "ninja") else [])):
            what = "build" if t == "all" else "test" if t == "check" and low in ("make", "gmake") else by_name(t)
            if what and what not in [k for k, *_ in out]:
                out += found(what, low if t in ("all", "build", "default") else f"{low} {t}", chosen if what == "test" or low in ("turbo", "nx") else (), folder)
        return out
    if low == "xcodebuild":
        what = "test build" if {"test", "test-without-building"} & set(named) else "" if "clean" in named and not {"build", "archive"} & set(named) else "build" if not args or {"build", "archive"} & set(named) or any(a.startswith("-") for a in args) else ""
        return found(what, "xcodebuild", tuple(a for a in args if a.startswith(("-only-testing", "-skip-testing"))) + tuple(f"?-scheme {x}" for x in (value_of(args, "-scheme"),) if x))
    if low in ("node", "tsx") and "--test" in args or low == "test" and not (args and re.match(r"[-!\"'$]|.*[=<>]", args[0])):  # `hatch run test` runs a script of that name
        return found("test", "node --test" if low != "test" else "test", choosing(args, folder, "node" if low != "test" else ""))
    if low == "find":
        return found("delete", "find -delete") if "-delete" in args else [x for x in kinds(replace_leaf(leaf, found_exec(args)))] if found_exec(args) else []
    if low == "cmake":
        goal = value_of(args, "--target", "-t")
        return found("test" if by_name(goal) == "test" else "build", "cmake") if "--build" in args and goal != "clean" else []
    if low in ("tox", "nox"):
        envs = [x for x in re.split(r"[ ,]+", " ".join(value_of(args[k:], "-e", "-s", "--env", "--session", "--sessions") for k, a in enumerate(args) if a.partition("=")[0] in ("-e", "-s", "--env", "--session", "--sessions"))) if x]
        what = dict.fromkeys("test" if re.match(r"py|test|unit|integration|ci|all|\d", x, re.I) else "lint" if re.search(r"lint|typ(?:e|ing)|mypy|flake|ruff|style|format|fmt|pre-commit|check", x, re.I) else "" for x in envs or ["test"])
        return [] if sub in ("list", "l", "config") else [x for w in what if w for x in found(w, low, tuple(f"-e {e}" for e in envs if e not in ("test", "tests", "all")) if w == "test" else ())]
    if low == "uv" and named[:1] in (["pip"], ["tool"]):
        return found("install", "uv pip") if named[1:2] in (["install"], ["sync"]) else []
    if subs:
        what = subs.get(sub)
        if what is None and low in ("docker", "podman") and named[:2] in (["compose", "build"], ["buildx", "build"], ["image", "build"]):
            what = "build"
        what = "deploy" if low == "vercel" and what is None and sub.startswith("$") else what
        what = "test build" if low == "zig" and "test" in named[1:] else what
        what = "build" if low == "cargo" and sub == "test" and "--no-run" in args or low == "go" and sub == "test" and "-c" in args else "" if low == "cargo" and named[:2] == ["nextest", "list"] or low == "go" and sub == "test" and "-list" in args else what or ""
        if low in ("go", "cargo"):
            folder = resolve(folder, value_of(args, "-C") or posixpath.dirname(value_of(args, "--manifest-path")))
        rest = choosing(behind, folder, low)
        if low in ("docker", "podman"):
            what_for = [a for a in words_of(args, "-f --file -t --tag --build-arg --target --platform --progress --cache-from --cache-to --label --secret -o --output --network") if a not in ("build", "compose", "buildx", "image", ".")]
            rest = (*(f"-f {args[k + 1]}" for k, a in enumerate(args[:-1]) if a in ("-f", "--file")), *(resolve(folder, a) if re.search(r"[./]", a) else a for a in what_for))
        if low == "go" and not [r for r in rest if r[0] not in "-?"] and "./..." not in args and "all" not in args:
            rest = (*rest, folder or ".")  # only the package of this folder
        tool = {"cargo": {"t": "cargo test", "nextest": "cargo test", "b": "cargo build", "c": "cargo check"}.get(sub, f"cargo {sub}"), "docker": "docker build"}.get(low, f"{low} {sub}".strip())
        return found(what, tool, rest if what.split()[0] in CHECKED else (), folder) if what else []
    if low in ALONE:
        words = args[1:] if args[:1] in (["run"], ["watch"], ["discover"]) and low not in ("rm", "trash") else args
        if low == "vitest" and args[:1] == ["list"] or low == "act" and not (args == [] or named or "-j" in args):
            return []
        voice = "js test" if low in ("vitest", "jest", "mocha", "ava") else "pytest" if low == "py.test" else low
        if low == "act":
            return (found("test", "act") if by_name(value_of(args, "-j", "--job") or "test") == "test" else []) + found("ci", "act")
        return found(ALONE[low], voice, choosing(words, folder, low) if ALONE[low] != "delete" else ())
    if "deploy" in named[:3] and low not in PLAIN and not script:  # gcloud run deploy, cdk deploy
        return found("deploy", f"{low} deploy")
    if args[:1] in (["test"], ["build"]) and low not in PLAIN | {"serve", "rimraf", "gh-pages", "http-server"}:  # flutter test, bazel build, zig build
        return found(args[0], f"{low} {args[0]}", choosing(args[1:], folder))
    if script or TEST_FILE.fullmatch(name):
        what, path = by_name(name) if not name.startswith(".") else "", next((a for a in leaf.argv if base(a) == name), name)
        return found(what, resolve(folder, path), choosing(args, folder, "unittest" if name.endswith(".py") else "dotnet" if re.search(r"Tests?(?:\.dll)?$", name) else "") if what == "test" else ()) if what in ("test", "deploy", "build", "lint") else []
    return []


# Tools of the system: what follows them is a file or a word, not a task.
PLAIN = set("cat head tail less more bat sed gsed rg grep ag awk jq nl wc diff ls find fd mkdir rmdir touch cp mv ln chmod chown which whereis type pwd pushd popd cd tree stat file sort uniq cut tr tee "
            "export set unset sleep kill pkill killall ps du df basename dirname realpath readlink tar zip unzip gzip ssh scp rsync curl wget man alias source . test [ [[ patch watch tmux screen open "
            "code vim nano psql sqlite3 mysql echo printf true false date wait read local return exit trap eval command docker podman kubectl git gh rm trash python python3 node pgrep lsof top uptime uname sw_vers "
            "defaults launchctl osascript pbcopy pbpaste security codesign xattr mdfind mdls otool nm strings xxd hexdump md5 md5sum shasum sha256sum say caffeinate id hostname whoami seq bc jobs history".split())


def found_exec(args: list[str]) -> list[str]:
    """The command that `find … -exec` runs."""
    k = next((k for k, a in enumerate(args) if a in ("-exec", "-execdir", "-ok")), None)
    inner = args[k + 1:] if k is not None else []
    end = next((k for k, a in enumerate(inner) if a in (";", "+")), len(inner))
    return [a for a in inner[:end] if a != "{}"]


def replace_leaf(leaf: Leaf, argv: list[str]) -> Leaf:
    return replace(leaf, argv=argv)


# ------------------------------------------------------------------------------------------------ what an output says


@dataclass
class Sign:
    """What some lines of an output say about one run."""
    ok: bool | None    # None: it ran nothing
    line: str
    passed: int = 0
    failed: int = 0
    total: int = 0
    part: str = ""     # a runner that prints one such line per project, package or file
    loose: bool = False  # a line that other programs print too
    lines: int = 1     # how many such lines are added up here

    @property
    def said(self) -> str:
        """The line, behind the sum when the run printed one line per project, package or file."""
        return f"{self.passed} passed{f', {self.failed} failed' * bool(self.failed)} in {self.lines} such lines: {self.line}" if self.lines > 1 and self.passed + self.failed and self.part in ("vstest", "cargo", "xunit", "gtest", "maven", "scalatest") else self.line

    @property
    def counts(self) -> frozenset:
        return frozenset(n for n in (self.passed, self.total, self.total - self.failed if self.total else 0) if n > 0)


COUNTED = re.compile(r"(\d+) (?:subtests (?=failed)|tests? )?(passed|xpassed|passing|pass|succeeded|failed|failing|fail|errors?|skipped|deselected|xfailed|pending|todo|total|flaky|warnings?|rerun|interrupted|did not run)\b", re.I)
COUNTS_ONLY = re.compile(r"[\s=✔✓✗✘×]*(?:(?:Results?|Summary|Ergebnis\w*)[:=]? )?(?:\d+ (?:(?:sub)?tests? )?(?:passed|failed|failing|passing|pass|fail|errors?|skipped|deselected|xfailed|xpassed|warnings?|rerun|flaky|todo|pending|total|did not run|"
                         r"interrupted)(?:\s*[,|;]\s*|\s+|$|(?=\s*[=(])))+(?:\(\d+\)\s*)?(?:\(?(?:in\s+)?[\d.]+\s*(?:ms|s|m)\b[^=]*)?[\s=]*", re.I)
NOTHING = re.compile(r"\bmatched 0 tests\b|\bno tests? (?:ran|to run|found|were found|match\w*|executed|files? (?:found|matches))\b|\bzero tests ran\b|\bno test (?:is available|specified)|(?<!\d)0 (?:tests? (?:ran|collected|executed)|examples,)|"
                     r"^collected 0 items\s*$|\[no test(?:s to run| files)\]|:test NO-SOURCE\b|\bNO TESTS RAN\b|^0 passing\b", re.I)
PREFIX = re.compile(r"^(?:\[[^\]\n]*\]\s*\|?\s*|[\w@/.-]+:[\w:-]+:\s+)")  # act, turbo and the like put the job in front
# Summaries that hold in one line: (pattern with the groups named, does it stand once per project or file)
SUMMARIES = [(re.compile(p), part) for p, part in (
    (r"(?:^|- )Failed:\s*(?P<f>\d+),\s*Passed:\s*(?P<p>\d+)(?:,\s*Skipped:\s*\d+)?(?:,\s*Total:\s*(?P<t>\d+))?", "vstest"), (r"^(?:Test summary: )?total: (?P<t>\d+)[,;] failed: (?P<f>\d+)[,;] succeeded: (?P<p>\d+)", ""),
    (r"^test result: \w+\. (?P<p>\d+) passed; (?P<f>\d+) failed", "cargo"), (r"^Summary \[[^\]]*\]\s+(?:\d+/)?(?P<t>\d+) tests? run: (?P<p>\d+) passed", ""), (r"^(?P<t>\d+) tests? run: (?P<p>\d+) passed", ""),
    (r"^(?:ok|FAILED) \| (?P<p>\d+) passed.*?\| (?P<f>\d+) failed", ""), (r"^(?P<t>\d+) tests? completed, (?P<f>\d+) failed", "gradle"), (r"tests passed, (?P<f>\d+) tests? failed out of (?P<t>\d+)", ""),
    (r"^(?:\d+ (?:doctests?|properties), )*(?P<t>\d+) (?:examples?|tests?), (?P<f>\d+) (?:failures?|errors?)", ""), (r"^OK \((?P<t>\d+) tests?,", ""), (r"\bTotal: (?P<t>\d+), Errors: (?P<e>\d+), Failed: (?P<f>\d+)", "xunit"),
    (r"^(?P<t>\d+) (?:runs|tests), \d+ assertions, (?P<f>\d+) failures, (?P<e>\d+) errors", ""), (r"^\d\d:\d\d \+(?P<p>\d+)(?: ~\d+)?(?: -(?P<f>\d+))?: (?:All tests passed!|Some tests failed\.)", ""),
    (r"^(?:\[\w+\] )?Tests: succeeded (?P<p>\d+), failed (?P<f>\d+)", "scalatest"), (r"^\[  PASSED  \] (?P<p>\d+) tests?", "gtest"), (r"^\[  FAILED  \] (?P<f>\d+) tests?, listed below", "gtest"),
    (r"^(?:Tests? )?Passed: (?P<p>\d+),? +Failed: (?P<f>\d+)", ""), (r"^(?P<p>\d+) pass(?:ed)? / (?P<f>\d+) fail(?:ed)?\b", ""), (r"^(?:\w+: )?(?P<p>\d+)/(?P<t>\d+) (?:tests? )?passed\b", ""), (r"^\[ FAIL (?P<f>\d+) \| WARN \d+ \| SKIP \d+ \| PASS (?P<p>\d+) \]", ""), (r"^(?:Chrome|Firefox|Safari|Edge)\w* .*: Executed \d+ of (?P<t>\d+) \((?P<f>\d+) FAILED\)", ""),
    (r"^(?:Chrome|Firefox|Safari|Edge)\w* .*: Executed \d+ of (?P<t>\d+) SUCCESS", ""))]


def one_summary(m: re.Match) -> str:
    """The summary of Microsoft.Testing.Platform on one line. When a number comes a second time, the next run begins there."""
    seen, lines = {}, m.group(2).split("\n")[1:]
    for k, line in enumerate(lines):
        if found := re.match(r"\s*(total|failed|succeeded|skipped): (\d+)", line):
            if found.group(1) in seen:
                return f"{m.group(1)} {' '.join(seen.values())}\n" + "\n".join(lines[k:])
            seen[found.group(1)] = found.group().strip()
    return f"{m.group(1)} {' '.join(seen.values())}"


def test_signs(text: str, runner: str = "", split: bool = False) -> list[Sign]:
    """The summaries of test runners in the order they were printed, one per run as far as the output tells runs apart. split: jest and vitest print one
    summary per run, so each is one of its own, although in a workspace a single command prints several."""
    text = re.sub(r"(Test run summary:[^\n]*)((?:\n[ \t]+[^\n]*)*)", one_summary, ANSI.sub("", text))
    text = re.sub(r"Ran (\d+) tests? in (?:[^\n]*\n\s*|[\d.]+\s*m?s\s+)(OK|FAILED|NO TESTS RAN)\b([^\n]*)", r"\nunittest \1 \2\3", text)
    out, quiet, built = [], None, runner in ("gradle", "mvn", "xcodebuild", "")

    def add(ok: bool | None, line: str, p: int = 0, f: int = 0, t: int = 0, part: str = "") -> None:
        last = out[-1] if out else None
        if part and last and last.part == part and not (split and part == "js" and last.passed + last.failed + last.total):
            last.line = line if ok is False and last.ok is not False or last.ok is None or p and not last.passed and last.ok or part == "js" and f and not last.failed else last.line
            last.passed, last.failed, last.total, last.lines = last.passed + p, last.failed + f, last.total + t, last.lines + 1
            last.ok = False if False in (ok, last.ok) else ok or last.ok
        else:
            out.append(Sign(ok, line, p, f, t, part))

    for raw in text.splitlines():
        x = raw.strip()
        x = x if COUNTS_ONLY.fullmatch(x) else PREFIX.sub("", x).strip()
        if not x or len(x) > 400:
            continue
        if m := re.match(r"Test run summary: (.*?)(?: total: (\d+))?(?: failed: (\d+))?(?: succeeded: (\d+))?(?: skipped: \d+)?$", x):
            t, f, p = (int(n or 0) for n in m.groups()[1:])
            add(None if "Zero" in m.group(1) else "Passed" in m.group(1) and not f, x, p, f, t)
        elif m := re.match(r"unittest (\d+) (OK|FAILED|NO TESTS RAN)(?: \((.*)\))?", x):
            n, f = int(m.group(1)), sum(map(int, re.findall(r"(?:failures|errors)=(\d+)", m.group(3) or "")))
            add(False if m.group(2) == "FAILED" else True if n else None, f"Ran {n} tests: {m.group(2)}" + (f" ({m.group(3)})" if m.group(3) else ""), n - f, f, n)
        elif (runner == "unittest" or runner.endswith(".py")) and re.fullmatch(r"OK(?: \((?:skipped|expected failures)=.*\))?", x):  # tail -1 left only this
            add(True, x)
        elif m := re.match(r"FAILED \(((?:failures|errors)=\d+.*)\)$", x):
            add(False, x, 0, sum(map(int, re.findall(r"(?:failures|errors)=(\d+)", m.group(1)))))
        elif m := next((m for p, _ in SUMMARIES if (m := p.search(x))), None):
            got = {k: int(v or 0) for k, v in m.groupdict().items()}
            f = got.get("f", 0) + got.get("e", 0) or (got["t"] - got["p"] if "t" in got and "p" in got and "f" not in got else 0)
            t = got.get("t", 0)
            p = got.get("p", t - f)
            add(False if f or x.startswith("test result: FAILED") else True if p or t else None, x, p, f, t, next(part for pattern, part in SUMMARIES if pattern.search(x)))
        elif m := re.fullmatch(r"(total|failed|succeeded|passed|total tests): (\d+)", x, re.I):  # the head of the summary was cut off
            word, n = m.group(1).lower(), int(m.group(2))
            add(False if word == "failed" and n else True if word in ("succeeded", "passed") and n else None, x, n if word in ("succeeded", "passed") else 0, n if word == "failed" else 0, n if word.startswith("total") else 0, "lines")
        elif m := re.match(r"(Test Suites|Test Files):?\s+(.*)$", x):
            add(False if re.search(r"\b[1-9]\d* failed", m.group(2)) else True, x, part="js")
        elif re.match(r"Errors\s+[1-9]\d* errors?$", x) and out and out[-1].part == "js":  # vitest: errors outside of the tests
            out[-1].ok, out[-1].line = False, x
        elif m := re.match(r"Tests: (\d+), Assertions: \d+(.*)", x):
            t, f = int(m.group(1)), sum(map(int, re.findall(r"(?:Failures|Errors): (\d+)", m.group(2))))
            add(not f, x, t - f, f, t)
        elif (m := re.match(r"Tests:?\s+(?=\d|no )(.*)$", x)) or COUNTS_ONLY.fullmatch(x):
            found = [(int(n), w.lower()) for n, w in COUNTED.findall(m.group(1) if m else x)]
            p, f = sum(n for n, w in found if w in ("passed", "xpassed", "passing", "pass", "succeeded")), sum(n for n, w in found if re.match(r"fail|error", w))
            single = len(found) == 1 and not re.search(r"\bin [\d.]+\s*m?s\b", x) and not m
            if found and (p or f or any(w in ("skipped", "deselected", "total") for _, w in found)) or m:
                add(False if f else True if p or any(w == "skipped" and n for n, w in found) and not m else None, x, p, f, next((n for n, w in found if w == "total"), 0), "js" if m else "count" if single else "")
            elif re.match(r"0 passing\b", x):
                add(None, x, part="count")
        elif m := re.fullmatch(r"[#ℹ] (tests|pass|fail|cancelled) (\d+)", x):
            word, n = m.group(1), int(m.group(2))
            add({"tests": True, "pass": True}.get(word, False) if n else None, x, n if word == "pass" else 0, n if word in ("fail", "cancelled") else 0, n if word == "tests" else 0, "node")
        elif m := re.match(r"(?:(ok)|FAIL)[ \t]+(\S+)[ \t]+(?:([\d.]+s|\(cached\))(.*)|\[(?:build|setup) failed\])$", x):  # go, one line per package
            add(None if "[no tests to run]" in (m.group(4) or "") else bool(m.group(1)), x, part="go")
        elif re.match(r"\?\s+\S+\s+\[no test files\]", x):
            add(None, x, part="go")
        elif re.match(r"\s*--- FAIL: ", x) or x == "FAIL":
            add(False, x, part="go")
        elif m := re.search(r"Tests run: (\d+), Failures: (\d+)(?:, Errors: (\d+))?", x):  # maven: per class with the time, then the total per module
            t, f = int(m.group(1)), int(m.group(2)) + int(m.group(3) or 0)
            if "Time elapsed" not in x:
                add(not f if t else None, x, t - f, f, t, "maven")
        elif re.match(r"FAIL Required test coverage of|INTERNALERROR", x) or built and re.match(r"(?:> Task \S*[tT]est\S* FAILED|\*\* TEST FAILED|(?:\[(?:ERROR|INFO)\] )?BUILD FAIL)", x):
            add(False, x, part=out[-1].part if out else "word")
        elif built and re.match(r"\*\* TEST SUCCEEDED|(?:\[INFO\] )?BUILD SUCCESS|PASS$", x):
            quiet = quiet or x
        elif m := re.search(r"Executed (\d+) tests?, with (?:\d+ tests? skipped and )?(\d+) failures?", x):  # one line per suite, the last one counts them all
            t, f = int(m.group(1)), int(m.group(2))
            if out and out[-1].part == "xctest":
                out.pop()
            add(not f if t else None, x, t - f, f, t, "xctest")
        elif m := re.search(r"Test run with (\d+) tests?.*? (passed|failed)", x):
            add(m.group(2) == "passed" if int(m.group(1)) else None, x, int(m.group(1)) if m.group(2) == "passed" else 0, m.group(2) == "failed", int(m.group(1)))
        elif re.match(r"not ok \d+\b(?!.*# (?:TODO|SKIP))", x):
            add(False, x, 0, 1, part="tap")
        elif re.match(r"ok \d+\b", x) and re.search(r"^(?:1\.\.\d+|TAP version)", text, re.M):
            add(True, x, 1, part="tap")
        elif NOTHING.search(x) and not re.search(r"error during collection", x):
            add(None, x, part="none")
    for s in out:
        if s.part == "lines":
            none = {w.lower() for w in re.findall(r"^\W*(total|failed): 0\b", text, re.M | re.I)}
            s.ok = True if s.ok is None and s.total and "failed" in none else s.ok
            s.line = ", ".join(f"{what}: {n}" for what, n in (("total", s.total), ("failed", s.failed), ("succeeded", s.passed)) if n or what in none) or s.line
            s.part = "none" if s.ok is None and "total" in none else s.part
    said = [s for s in out if s.ok is not None]
    said = [s for s in said if s.part != "count"] or said  # a program under test may print "3 errors"
    said = [s for s in said if s.part != "tap"] if any(s.part == "node" for s in said) else said
    return said or out[:1] or ([Sign(True, quiet)] if quiet else []) or [Sign(False, x.strip(), part="name") for x in text.splitlines() if NAMED.match(x)][:1]


TOOK = r"(?:\s+[(\[]?\d[\d.]*\s*(?:ms|s|m)[)\]]?)?\s*$"  # how long it took is no part of a name
NAMED = re.compile(r"^(?:(?:FAILED|ERROR) \S+::\S|\s*--- FAIL: \S|\s*failed \S.*? \((?:\d[\d.]*\s*m?s ?)+\)|\s*Failed \S.*? \[\d|test \S+ \.\.\. FAILED|\(fail\) )")  # these name a failed test
FAILING = re.compile(rf"^[ \t]*(?:(?:FAILED|ERROR) (\S+::\S+?(?:\[.*\])?)(?= - |[ \t]*$)|failed (\S.*?) \((?:\d[\d.]*[ \t]*m?s ?)+\)|Failed (\S.*?) \[|--- FAIL: (\S+)|test (\S+) \.\.\. FAILED|● (?!Console\b)(\S.*?)[ \t]*$|"
                     rf"(?:FAIL|×|✗|✘|✖)[ \t]+(?:\d+[ \t]+)?(?!\d+ problems?)(\S.*?){TOOK}|(?:FAIL|ERROR): (\w+ \([^)\n]*\))|\(fail\) (\S.*?)(?: \[[\d.]+ ?m?s\])?[ \t]*$|\d+\) (\S.*?):?[ \t]*$)", re.M)


def failing(text: str) -> frozenset:
    """The names of the tests that failed, as far as the output lists them."""
    text = ANSI.sub("", text)
    listed = re.search(r"^[ \t]*[1-9]\d* (?:failing|failed)\b", text, re.M)  # mocha and Playwright number them behind it
    return frozenset(next(g for g in m.groups() if g) for m in FAILING.finditer(text) if not m.group(10) or listed and m.start() > listed.start() or re.search(r" › ", m.group(10)))


# (it went well, it did not) by tool: lines that only this tool prints about its result.
SIGNS = {
    "commit": (r"^\[[^\]\n]+ (?:\(root-commit\) )?[0-9a-f]{7,}\]", r"nothing to commit|nothing added to commit|no changes added to commit|Aborting commit|hook id:|husky - pre-commit|pre-commit hook", r"^fatal: |^error: "),
    "push": (r"^\s*(?:\+?\s*[0-9a-f]{7,}\.{2,3}[0-9a-f]{7,}|[*+=-]\s+\[(?!rejected|remote|no match)[^\]\n]+\])\s+(?!\(none\))(\S+)(?:\s+->\s+(?!\S+?/\1(?:\s|$))\S.*|\s*)$|^Everything up-to-date|^Alles aktuell|^remote: (?:Create a pull request|To create a merge request) ",
             r"^\s*! \[|^error: (?:failed to push|src refspec)|husky - pre-push|^fatal: (?:The current branch|.*does not appear)", r"^fatal: |^remote: (?:Permission|error|Invalid)|Permission denied \(publickey"),
    "merge": (r"Merge made by|^Fast-forward|Already up.to.date|Merged pull request|Squashed and merged|Rebased and merged|Automatic merge went well", r"CONFLICT \(|Automatic merge failed|not something we can merge|is not mergeable|will be automatically merged|will be added to the merge queue", r"^fatal: |^error: "),
    "pull request": (r"^https?://\S+/(?:pull|merge_requests)/\d+", r"already exists|pull request create failed|^GraphQL|must first push"),
    "ruff check": (r"All checks passed|, 0 remaining\)", r"^Found \d+ errors?(?: \((?!.*, 0 remaining).*)?\.$|^\S+:\d+:\d+: [A-Z]+\d+ "), "ruff format": (r"\bunchanged\b(?!.*would)|already formatted$|\d files? reformatted", r"[Ww]ould reformat|would be reformatted"),
    "black": (r"^All done|left unchanged\.?$(?<!would be left unchanged)", r"would (?:be )?reformat"), "mypy": (r"^Success: no issues", r"^Found \d+ errors? in \d+ files? \(|^\S+\.pyi?:\d+(?::\d+)?: error:"),
    "pyright": (r"^0 errors,", r"^[1-9]\d* errors?,|^\s*\S+:\d+:\d+ - error"), "basedpyright": (r"^0 errors,", r"^[1-9]\d* errors?,|^\s*\S+:\d+:\d+ - error"), "ty check": (r"All checks passed", r"^Found \d+ diagnostics?"),
    "eslint": (r"✖ \d+ problems? \(0 errors", r"✖ \d+ problems? \([1-9]|^\s+\d+:\d+\s+error\s|ESLint found too many warnings"), "prettier": (r"^All matched files", r"Code style issues"), "tsc": (r"^Found 0 errors", r"error TS\d+|^Found [1-9]\d* errors? in "),
    "dotnet run": (r"(?!)", r"^The build failed|: error \w+\d+"), "dotnet build": (r"^Build succeeded|\b0 Error\(s\)", r"^Build FAILED|^Build failed|: error \w+\d+|\b[1-9]\d* Error\(s\)"),
    "cargo build": (r"^\s*Finished ", r"^error\[E\d+\]|could not compile"), "cargo check": (r"^\s*Finished ", r"^error\[E\d+\]|could not compile"), "cargo clippy": (r"^\s*Finished ", r"^error\[E\d+\]|could not compile"),
    "go build": (r"(?!)", r"^(?:vet: )?[\w./-]+\.go:\d+:\d+: |^no required module"), "go vet": (r"(?!)", r"^(?:vet: )?[\w./-]+\.go:\d+:\d+: "), "golangci-lint": (r"^0 issues", r"^\d+ issues?:"),
    "biome": (r"No fixes applied|^Checked \d+ files", r"^Found [1-9]\d* errors?"),
    "gradle": (r"BUILD SUCCESSFUL", r"BUILD FAILED"), "mvn": (r"BUILD SUCCESS", r"BUILD FAILURE|COMPILATION ERROR"), "xcodebuild": (r"\*\* (?:BUILD|TEST BUILD|ARCHIVE) SUCCEEDED", r"\*\* (?:BUILD|TEST BUILD|ARCHIVE) FAILED"),
    "docker build": (r"naming to |writing image|Successfully (?:built|tagged)", r"^ERROR: failed to|failed to solve"), "swift build": (r"^Build complete!", r": error: |^error: "), "ninja": (r"^ninja: no work to do", r"^ninja: (?:build stopped|error)|^FAILED: "),
}
FOR_ANY = {  # a script or a make target may run any of them, and other commands may print such lines too
    "build": (r"[Bb]uild (?:succeeded|completed?\b|success)|[Cc]ompiled successfully|\bbuilt in \d|^\s*Finished |BUILD SUCCESS|^Successfully built |^created \S+ in \d", r"^\W*[Bb]uild failed|\bBuild failed in \d|Failed to compile|error during build|compiled with [1-9]\d* errors?|"
              r": error \w*\d+|\berror TS\d+|BUILD FAIL|^error(?:\[|:)(?! test failed)|Compilation failed|^\S+?:\d+(?::\d+)?: (?:fatal )?error\b"),
    "lint": (r"All checks passed|\b(?:0|[Nn]o) (?:errors?|issues?|problems?|warnings?)\b(?!.*\b[1-9]\d* errors?)|^Success\b", r"(?<!\(0 errors, )\b[1-9]\d* (?:errors?|issues?|problems?|violations?)\b(?! \(0 errors)|: error\b|^error\b|found too many warnings"),
}
SIGNS, FOR_ANY = ({k: tuple(re.compile(p, re.M) for p in v) for k, v in table.items()} for table in (SIGNS, FOR_ANY))
SCRIPT_FAILED = re.compile(r"^(?:npm (?:ERR!|error) |.*ELIFECYCLE|error Command failed with exit code|error: script \"[^\"]*\" exited with code).*$", re.M)  # npm, pnpm, yarn, bun about the script they ran
TARGET_FAILED = re.compile(r"^(?:g?make: \*\*\* \[(?:[^\]\n]*: )?([\w./-]+)\]|error: Recipe `([\w-]+)` failed|task: Failed to run task \"([\w:-]+)\"|ERROR: \"([\w:-]+)\" exited with [1-9])", re.M)  # make, just, task and npm-run-all name the target
NEVER_BEGAN = re.compile(r"^.*(?:: No module named (?!')|error: unrecognized arguments?:|error: unexpected argument|\bE902\b|file or directory not found|provided file path does not exist|[Uu]nknown command|[Mm]issing script|No rule to make target|"
                         r"\bMSB10(?:03|09)\b|[Nn]o such command|could not find `Cargo\.toml`|can't open file|no test specified|no checks reported|[Cc]ouldn't find a project to run|^usage: ).*$", re.M)
# The shell, or a wrapper, about a program it could not start: its name is in the line.
NOT_STARTED = re.compile(r"^.*?(?:command not found: (?P<a>\S+)|(?:^|[\s:])(?P<b>[^\s:]+): (?:command not found|not found$|No such file or directory$|Permission denied$)|no matches found: (?P<c>\S+)|Failed to spawn: `(?P<d>[^`]+)`|The term '(?P<e>[^']+)' is not recognized|"
                         r"'?(?P<f>[\w.-]+)'? is not recognized as|failed to run command ['‘](?P<g>[^'’]+)).*$", re.M)


RED = {"failure", "fail", "failed", "error", "timed_out", "cancelled", "cancel", "action_required", "startup_failure", "x"}
OPEN = {"pending", "in_progress", "queued", "waiting", "requested", "expected", "*"}
STATUS = r"success|failure|cancelled|timed_out|action_required|startup_failure|pending|in_progress|queued|waiting|requested"


def ci_sign(text: str, watched: bool = False) -> Sign | None:
    """What a look at the checks of a server showed. A list of several runs that don't agree says nothing by itself. watched: the same table comes again and again, and the last one counts."""
    flat, several = text.strip(), False
    if re.match(r"[\[{]", flat) and re.search(r'"(?:conclusion|state|bucket|status|statusCheckRollup)"', flat):
        if re.search(r'"statusCheckRollup"\s*:\s*\[\s*\]', flat):
            return Sign(None, "no checks")
        rows = [(w.lower(), line) for line in flat.splitlines() for w in re.findall(r'"(?:conclusion|state|bucket|status)"\s*:\s*"(\w+)"', line) if w.lower() not in ("completed", "open", "merged", "closed")]
        shas = re.findall(r'"head_?[sS]ha"\s*:\s*"(\w+)"', flat)
        several = (flat.startswith("[") or '"workflow_runs"' in flat) and '"conclusion"' in flat and len(set(shas) or {1, 2}) > 1
        if several and shas:  # the runs of the newest commit
            parts = [x for x in re.findall(r"\{[^{}]*\}", flat) if shas[0] in x]
            rows, several = [(w.lower(), x) for x in parts for w in re.findall(r'"(?:conclusion|status)"\s*:\s*"(\w+)"', x) if w.lower() != "completed"], False
    elif table := re.findall(r"^((completed|in_progress|queued|pending|waiting|requested)\t(\w*)\t[^\t\n]*\t([^\t\n]*)\t([^\t\n]*).*)$", text, re.M):  # gh run list, the newest first: of each workflow on that branch the newest
        newest = {}
        for line, state, done, flow, branch in table:
            newest.setdefault(flow, (done if state == "completed" else state, line)) if branch == table[0][4] else None
        rows, several = list(newest.values()), False
    elif table := re.findall(r"^(([^\t\n]+)\t(pass|fail|pending|skipping|cancel)\t.*)$", text, re.M):  # gh pr checks
        rows = [(state, line) for line, state in ({name: (line, state) for line, name, state in table}.values() if watched else [(line, state) for line, _, state in table])]
    elif jobs := re.findall(r"^(.*🏁\s+Job (\w+).*)$", text, re.M):  # act
        rows = [(state, line) for line, state in jobs]
    elif heads := re.findall(r"^(([✓X*])\s.*?·\s*\d+.*|.*(?:completed|concluded) with '(\w+)'.*)$", text, re.M):  # gh run view; gh run watch shows it again and again
        rows = [((a or b).lower(), line) for line, a, b in heads[-1:]]
    elif re.search(r"All checks were successful|no checks reported.*|no runs found", text):
        rows = [("no checks" if re.search(r"no checks reported|no runs found", text) else "success", next(x for x in text.splitlines() if re.search(r"All checks were successful|no checks reported|no runs found", x)))]
    elif (words := re.findall(rf"^((?:.*[\s:=|,\"])?({STATUS}|pass|fail|skipping)[\",]*[ \t]*)$", text, re.M | re.I)) and len(words) >= len([x for x in text.splitlines() if x.strip()]) - 2:  # what --jq cut out of it
        rows = [(state.lower(), line) for line, state in words]
    else:
        return None
    if not rows:
        return None
    red, still = [x for x in rows if x[0] in RED], [x for x in rows if x[0] in OPEN]
    ok = None if several and red and len({x[0] in RED for x in rows}) > 1 or still and not red or rows[0][0].startswith("no checks") else not red
    return Sign(ok, ((red or still or rows)[0][1] or flat.splitlines()[0]).strip())


COMPILING = re.compile(r"^.*(?:[cC]ompile\w* FAILED|COMPILATION ERROR|could not compile|: error \w+\d+|\[(?:build|setup) failed\]|TEST BUILD FAILED|^\S+?:\d+(?::\d+)?: (?:fatal )?error\b|error: (?:cannot find|expected|';' expected)).*$", re.M)


HOW_MANY = re.compile(r"(?<![\w.:])[1-9]\d* (?:\w+ )?(?:errors?|problems?|issues?|violations?|warnings?|files?)\b|\b[1-9]\d* Error\(s\)", re.I)


def signs_of(kind: str, tool: str, text: str, watched: bool = False) -> list[Sign]:
    """What the output says about the runs of a tool, in order."""
    if kind == "ci":
        first = next((x.strip() for x in text.splitlines() if re.search(r"\b(?:FAIL|[Ee]rror|failed)", x)), "")
        return [Sign(False, first or short(text, 90))] if tool == "ci log" and text.strip() else [s for s in [ci_sign(text, watched)] if s]
    if kind == "test":
        found = test_signs(text, tool.split()[0])
        if (not found or found[0].ok is None or found[0].ok is False and not found[0].passed + found[0].failed) and tool.split()[0] in ("dotnet", "cargo", "gradle", "mvn", "xcodebuild", "swift", "go") and (m := COMPILING.search(text)):
            return [Sign(False, m.group().strip(), part="compile")]  # it did not compile
        return found
    pair, loose = SIGNS.get(tool) or SIGNS.get(tool.split()[0]) or SIGNS.get(kind), False
    if not pair:
        pair, loose = FOR_ANY.get(kind), True
    if not pair:
        return []
    good, bad, vague, out = *pair[:2], pair[2] if len(pair) > 2 else None, []
    known = [p[:2] for name, p in SIGNS.items() if name not in STEPS and not name.startswith(("dotnet run", "swift", "biome"))] if loose else []  # what a script calls speaks for itself
    for x in text.splitlines():
        well = good.search(x) or any(g.search(x) for g, _ in known)
        if (bad.search(x) or any(b.search(x) for _, b in known)) and not (well and (kind in STEPS or tool.startswith("ruff") or loose)):
            if not out or out[-1].ok is not False:
                out.append(Sign(False, x.strip(), loose=loose))
            elif HOW_MANY.search(x) and not HOW_MANY.search(out[-1].line):  # the sum says more than the first complaint
                out[-1] = Sign(False, x.strip(), loose=loose)
        elif well and not (out and out[-1].ok and kind in ("build", "lint", "merge", "push")):
            out.append(Sign(True, x.strip(), loose=loose))
    if not out and vague and (m := vague.search(text)):
        return [Sign(False, next(x.strip() for x in text.splitlines() if vague.search(x)), loose=True)]
    return out


# ------------------------------------------------------------------------------------------------ how each command of a line ended

SURE = set("echo printf true : date pwd export sleep set tail head tee sort uniq wc cut tr nl clear local shopt umask trap alias unset declare typeset readonly whoami hostname uname basename "
           "dirname jobs exit return".split())  # a command that as good as never fails, and so explains no error unless it says so
NOISY = set("cd pushd mkdir cp mv rm rmdir touch chmod ln cat ls source .".split())  # a command that says so when it fails
MANY = 13  # with more open results than this a loop isn't read round by round
WAYS = 6000  # a line that could go in more ways than this isn't played through


class Stop(Exception):
    """`exit`, or `set -e` after a command that failed."""


STATUS_ASKED = re.compile(r"\$\?|\$\{\?\}|\$\{?PIPESTATUS\[(\d)\]\}?")


def play(node: tuple, goes, ran: list[Leaf], mode: set[str], doubted: frozenset, asked: bool = False) -> bool:
    """Walks a tree of commands the way bash does, and returns whether it ended well. goes(key) decides whether a command goes well, a loop begins, a branch is
    taken; ran collects the commands that are reached; doubted: those of the sure ones that complained; asked: somebody asks for the result (&&, ||, if, !), so
    that `set -e` stops nothing here."""
    goes.last = step(node, goes, ran, mode, doubted, asked)
    goes.pipe = [goes.last] if node[0] in ("cmd", "shut", "aside") else goes.pipe
    return goes.last


def step(node: tuple, goes, ran: list[Leaf], mode: set[str], doubted: frozenset, asked: bool) -> bool:
    kind = node[0]
    walk = lambda x, more, flags, safe: play(x, goes, more, flags, doubted, safe)

    def apart(x: tuple, flags: set[str], safe: bool = asked) -> bool:
        """In a shell of its own."""
        try:
            return walk(x, ran, set(flags), safe)
        except Stop as e:
            return e.args[0] is not False

    def fine(leaf: Leaf) -> bool:
        name = leaf.argv[0] if leaf.argv else ""
        return name != "false" and (not name or name in SURE and id(leaf) not in doubted or goes(id(leaf)))

    if kind == "cmd":
        leaf = node[1]
        ran.append(leaf)
        name, args = leaf.argv[0] if leaf.argv else "", " ".join(leaf.argv[1:])
        if m := STATUS_ASKED.search(args):  # echo "exit $?"
            goes.told[id(leaf)] = goes.last if not m.group(1) else goes.pipe[int(m.group(1))] if int(m.group(1)) < len(goes.pipe) else None
        if name == "set":
            (mode.add if re.search(r"(?:^| )-\w*e|-o errexit", args) else mode.discard if re.search(r"(?:^| )\+\w*e", args) else len)("e")
            (mode.add if re.search(r"-\w*o pipefail", args) else len)("pipefail")
        if name == "exit":
            raise Stop(args == "0" if args.isdigit() else None)
        if leaf.halted:
            raise Stop(False)
        good = fine(leaf)
    elif kind == "list":
        good = True
        for x, away in node[1]:
            good = apart(x, mode) or True if away else walk(x, ran, mode, asked)
        return good
    elif kind == "chain":
        good = walk(node[1], ran, mode, True)
        for n, (op, x) in enumerate(node[2], 1):
            if good == (op == "&&"):
                good = walk(x, ran, mode, asked or n < len(node[2]))
        return good
    elif kind == "if":
        chosen = next((x for condition, x in node[1] if walk(condition, ran, mode, True)), node[2])
        return walk(chosen, ran, mode, asked)
    elif kind == "loop":
        if not walk(node[1], ran, mode, True) or not node[3] and not goes(id(node)):
            return True
        within, more = leaves_of(node), []
        try:
            good = walk(node[2], more, mode, asked)
        finally:
            ran += more + within  # what one round leaves out another may reach
        well = all([fine(x) for x in within])
        if (any(x.argv[:1] == ["exit"] for x in within) or "e" in mode and not well) and goes((id(node), "left")):
            raise Stop(None)
        return good if well else goes((id(node), "last round"))
    elif kind == "either":
        return next((walk(x, ran, mode, asked) for x in node[1] if goes(id(x))), True)
    elif kind == "pipe":
        ends = [apart(x, mode) for x in node[1]] if len(node[1]) > 1 else [walk(node[1][0], ran, mode, True)]
        goes.pipe = ends
        good = (all(ends) if "pipefail" in mode else ends[-1]) != node[2]
        asked = asked or node[2]
    elif kind == "shut":
        good = apart(node[1], mode)
    elif kind == "aside":
        good = apart(node[1], mode - {"e"}) or not node[2]
    else:
        return True
    if not good and "e" in mode and not asked:
        raise Stop(False)
    return good


def unsure(node: tuple) -> list:
    """What decides how a line goes: each command that may fail, each loop and branch that may be skipped."""
    kind = node[0]
    own = [id(node)] * (not node[3]) if kind == "loop" else [id(x) for x in node[1]] if kind == "either" else [id(node[1])] if kind == "cmd" and node[1].argv and node[1].argv[0] not in SURE | {"false"} else []
    return own + [n for x in inside(node) for n in unsure(x)]


def ways(node: tuple, doubted: frozenset) -> list[tuple[dict, list[Leaf], bool | None, dict]] | None:
    """Every way the line could go: (what went well, the commands that were reached, how it ended, what $? was where it was asked for). Only what is reached is
    decided. None: too many."""
    out, given = [], []
    while len(out) < WAYS:
        made: dict[object, bool] = {}
        ran: list[Leaf] = []

        def goes(key: object) -> bool:
            if key not in made:
                made[key] = given[len(made)] if len(made) < len(given) else True
            return made[key]

        goes.last, goes.pipe, goes.told = True, [], {}
        try:
            status: bool | None = play(node, goes, ran, set(), doubted)
        except Stop as e:
            status = e.args[0]
        out.append((made, ran, status, goes.told))
        given = list(made.values())
        while given and not given[-1]:
            given.pop()
        if not given:
            return out
        given[-1] = False
    return None


@dataclass
class End:
    """How a command ended: which of "ran well", "failed", "not started" fit everything that is known, and what its own output says, by kind of run."""
    could: set
    signs: dict = field(default_factory=dict)
    dead: str = ""      # the line that says it never began
    last: bool = False  # the end of the output is its own


ON_STDERR = {"push", "cargo build", "cargo check", "cargo clippy", "go build", "go vet", "black"}
SWALLOWS = {"wc", "xargs", "pbcopy", "read", "md5sum", "sha256sum", "true", ":"}
SILENT = SURE - {"echo", "printf", "date", "pwd", "tail", "head"} | NOISY - {"cat", "ls"} | {"git add", "[", "[[", "test", "sed -i"}


def heard(leaf: Leaf, kind: str, tool: str) -> str:
    """Whether what a command says about its result is in the log: seen, held (perhaps, by way of a file or a variable) or gone."""
    if any(x.argv and (x.argv[0] in SWALLOWS or x.argv[0] in ("grep", "rg") and any(re.match(r"-[a-zA-Z]*[qcl]|--(?:quiet|count|files-with)", a) for a in x.argv[1:])) for x in leaf.readers):
        return "gone"
    on = [leaf.flow["2" if kind in ON_STDERR or tool in ON_STDERR else "1"]] if kind == "push" or tool in SIGNS else list(leaf.flow.values())
    return "gone" if set(on) == {"gone"} else "seen" if set(on) <= {"1", "2"} else "held"


SAYS_WHO = re.compile(r"^(?:[\w/.-]*(?:bash|zsh|sh): (?:line \d+: |\d+: )?|\(eval\):(?:\d+: ?)?)?([\w.-]+):(?:\d+:)? (?!warning|created|remove )(.*)$", re.M)
SHELL_REFUSED = re.compile(r"\s*(?:[\w/.-]*(?:bash|zsh|sh): (?:-c: |eval: )?(?:line \d+: |\d+: )?|\(eval\):\d*:? ?)(?:syntax error|parse error|unexpected EOF|unmatched)")


def blamed(found: list[Leaf], text: str) -> tuple[list[set[int]], dict[int, str]]:
    """(groups of commands of which at least one failed, as a line of the output says; for a command that never began the line that says so)"""
    groups, dead, named = [], {}, [x for x in found if x.argv and x.argv[0]]
    for m in NOT_STARTED.finditer(text):
        word, line = next(g for g in m.groups() if g).strip("'\"‘’`"), m.group().strip()
        typed = lambda x: (re.sub(r"^(?:\w+=\S*\s+)+", "", x.text).split() or [""])[0]
        starts = [x for x in named if word and (base(word) in (base(x.argv[0]), base(typed(x)), program(x.argv)[0]) or (m.group("c") or m.group("d")) and word in x.argv)]
        dead.update({id(x): line for x in starts})
        groups += [{id(x)} for x in starts] or [{id(x) for x in named if word and any(word == a or a.endswith("/" + word) for a in x.argv[1:])}]
    for m in SAYS_WHO.finditer(text):
        mine = [x for x in named if base(x.argv[0]) == m.group(1) and m.group(1) in SURE | NOISY | READERS | {"find", "rsync", "install"} and not (m.group(1) in ("grep", "rg") and "s a directory" in m.group(2))]
        groups.append({id(x) for x in [x for x in mine if any(len(a) > 1 and a.strip("'\"") in m.group(2) for a in x.argv[1:])] or mine})
    if re.search(r"^CONFLICT \(|^error: could not apply|^Automatic merge failed", text, re.M):
        groups.append({id(x) for x in named if x.argv[0] == "git" and git_args(x.argv[1:])[0] in ("pull", "merge", "rebase", "cherry-pick", "revert", "stash", "am")})
    for m in TARGET_FAILED.finditer(text):
        target = next(g for g in m.groups() if g)
        groups.append({id(x) for x in named if target in x.argv[1:] and base(x.argv[0]) in TASKS | JS | {"run-s", "npm-run-all"}})
    return [g for g in groups if g], dead


PROOF = [(re.compile(p), re.compile(q, re.M)) for p, q in (  # the words of a command, and a line that nothing else prints
    (r"git status\b.*\s(?:-\w*b|--branch)", r"^## \S"), (r"git log\b.*--oneline", r"^[0-9a-f]{7,12} \S"), (r"git (?:log|show)\b(?!.*(?:--oneline|--format|--pretty))", r"^commit [0-9a-f]{40}\b"), (r"git rev-parse\b", r"^[0-9a-f]{7,40}$"),
    (r"git (?:show|diff|log)\b.*--stat", r"^ \d+ files? changed"), (r"gh pr view\b", r"^(?:title|state):\t"))]


def proved(found: list[Leaf], text: str) -> set[int]:
    """The commands whose own line stands in the output, so they ran."""
    out = set()
    for words, line in PROOF:
        mine = [x for x in found if words.match(" ".join(x.argv)) and x.flow["1"] in "12"]
        out |= {id(mine[0])} if len(mine) == 1 and line.search(text) and not any(older(x, found) for x in found) else set()
    return out


STORED = re.compile(r"\.(?:output|log|out|txt|err|trx)$|^/(?:private/)?(?:tmp|var/folders)/|/tasks/|\$|\*", re.I)  # a file that may hold what an earlier run had printed


def older(x: Leaf, found: list[Leaf]) -> bool:
    """Does a command show the output of an earlier run: a stored file, or a run on the server?"""
    if not x.argv or x.fed or kinds(x):
        return False
    fresh = {w for y in found for w in y.writes} | {w for y in found if y.argv[:1] == ["tee"] for w in y.argv[1:]}
    name, args = base(x.argv[0]), [w for w in x.argv[1:] if w[:1] != "-"]
    return name in ("gh", "glab") and args[:1] in (["run"], ["api"], ["pr"], ["issue"]) or name in READERS | {"tac", "zcat"} and any(STORED.search(w) and resolve(x.cwd, w) not in fresh and w not in fresh for w in args)


def endings(node: tuple, text: str, failed: bool | None) -> dict[int, End]:
    """How each command of a line ended. Every way the line could have gone is played through, and only those are kept that fit the exit status
    (failed; None when it is not known) and the output."""
    found = leaves_of(node)
    ends = {id(x): End(set()) for x in found}
    if failed and SHELL_REFUSED.match(text):
        return {id(x): End({"not started"}) for x in found}
    away = {id(x) for part in ([node] if node[0] == "list" else []) for sub, gone in part[1] if gone for x in leaves_of(sub)}
    voices: dict[tuple[str, str], list[Leaf]] = defaultdict(list)  # who prints in the same way
    loud = set()  # who is sure to be seen
    for leaf in found:
        mine = kinds(leaf)
        for kind, tool, *_ in mine:
            twin = {"build": "test", "lint": "build"}.get(kind)  # what a test run says about its build, only the test run says
            if not any(k == twin and t == tool for k, t, *_ in mine) and (ear := heard(leaf, kind, tool)) != "gone":
                voices[(kind, "" if kind in ("test", "ci") else tool)].append(leaf)
                loud |= {id(leaf)} if ear == "seen" and not leaf.repeated and id(leaf) not in away and not (kind == "commit" and leaf.piped) else set()  # a pipe changes the order of output and errors
    signs = {}
    for (kind, tool), ls in voices.items():
        first = next(t for k, t, *_ in kinds(ls[0]) if k == kind)
        got = signs_of(kind, first if kind in ("test", "ci") else tool, text, any("--watch" in x.argv for x in ls))
        if kind == "test" and len(ls) > 1 and len(apiece := test_signs(text, first.split()[0], True)) == len(ls):
            got = apiece
        if kind == "commit" and any(s.ok for s in got):
            got = [s for s in got if s.ok or not re.search(r"^(?:nothing|no changes) ", s.line)]  # that is what a status after it says
        if len(ls) == 1 and not ls[0].repeated and len({s.ok for s in got}) == 2 and kind in ("build", "lint", "commit"):
            got = [s for s in got if s.ok is (kind == "commit" or tool.startswith("cargo") and any(s.ok for s in got))]  # one bad line is enough; a commit that is there went through
        signs[(kind, tool)] = got
    others = lambda v, loose: [s.line for w, more in signs.items() if w != v and voices[w] != voices[v] for s in more if loose or not s.loose]
    signs = {v: [s for s in got if s.line not in others(v, s.loose)] for v, got in signs.items()}  # two tools could have printed it
    stranger = [x for x in found if older(x, found) or x.argv and not kinds(x) and not x.fed and x.argv[0][:1] != "[" and program(x.argv)[0] not in PLAIN | SURE]  # may print anything too
    signs = {v: [s for s in got if not s.loose or all(any(x is y for y in voices[v]) for x in stranger)] for v, got in signs.items()}
    if not any(k == "test" for k, _ in voices) and (summary := [s for s in test_signs(text) if s.passed + s.failed + s.total and re.search(r"pass|fail|succe|tests?\b", s.line, re.I)]):  # a runner this program doesn't know by its name
        opaque = [x for x in found if x.argv and x.argv[0].strip() and program(x.argv)[0] not in PLAIN - {"docker", "podman", "kubectl", "ssh"} and x.argv[0] not in SURE | {"source", "."} and not re.search(r"\bcompose (?:up|down|start|stop)\b", x.text) and
                  (not kinds(x) or any(t == "dotnet run" for _, t, *_ in kinds(x)))]
        if opaque and not any(older(x, found) for x in found):
            voices[("test", "")], signs[("test", "")] = opaque[-1:], summary
            loud |= {id(opaque[-1])}
    strange = [n for n, x in enumerate(found) if x.argv and x.argv[0] in READERS | {"git", "gh"} and not kinds(x) and not x.fed]  # commands that may show the output of an earlier run
    scripts = [x for x in found if x.argv and program(x.argv)[0] in JS] if SCRIPT_FAILED.search(text) else []
    whole = not re.search(r"truncated\]|Output too large", text)
    trimmed = lambda x: "\n".join(line.strip() for line in x.splitlines()).strip()
    echoes: dict[str, set[int]] = defaultdict(set)  # by what they say
    for x in found:
        if x.argv[:1] == ["echo"] and len(x.argv) > 1 and x.argv[1][:1] != "-" and whole and not x.piped and x.flow["1"] in "12" and not x.repeated and not re.search(r"[$`\\*]", " ".join(x.argv)):
            echoes[trimmed(" ".join(x.argv[1:]))].add(id(x))
    echoed = [(ids, min(len(ids), len(re.findall(rf"^{re.escape(what)}$", trimmed(text), re.M)))) for what, ids in echoes.items() if what]
    exits = {}  # what `echo "exit $?"` printed
    for x in found:
        if x.argv[:1] == ["echo"] and STATUS_ASKED.search(said := " ".join(x.argv[1:])) and not x.piped and x.flow["1"] in "12" and not x.repeated:
            shape = "".join("(\\d+)" if STATUS_ASKED.fullmatch(part) else ".*" if part[:1] == "$" else re.escape(part) for part in re.split(r"(\$\?|\$\{\?\}|\$\{?PIPESTATUS\[\d\]\}?|\$\{?\w+\}?)", said.strip()) if part)
            if len(got := re.findall(rf"^\s*{shape}\s*$", text, re.M)) == 1:
                exits[id(x)] = (got[0] if isinstance(got[0], str) else got[0][0]) == "0"
    groups, dead = blamed(found, text)
    for name in re.findall(r": (\w+): unbound variable", text):  # set -u leaves the line there
        for leaf in [x for x in found if re.search(rf"\$\{{?{name}\b", x.text)][:1]:
            leaf.halted = True
    complained = frozenset(i for g in groups for i in g)

    def own(v: tuple[str, str], up: list[Leaf]) -> list[Sign]:
        """The signs that these commands gave: what an older log shows beside them is left out where the order tells it apart."""
        got, places = signs[v], [n for n, x in enumerate(found) if any(x is y for y in up)]
        if len(got) <= len(up) or not strange or not places:
            return got
        return got[-len(up):] if max(strange) < min(places) else got[: len(up)] if min(strange) > max(places) and all(id(x) in loud for x in up) else []

    def paired(got: list[Sign], up: list[Leaf]) -> bool:
        """One sign for each command, in the order they ran."""
        return len(got) == len(up) and all(id(x) in loud for x in up)

    single = {id(x) for x in found if len({t for _, t, *_ in kinds(x)}) < 2}  # one that does several things may fail in another of them
    seen_to_run = proved(found, text)

    def fits(well: dict, ran: list[Leaf], status: bool | None, told: dict, strict: int) -> bool:
        there = {id(x) for x in ran}
        good = lambda x: well.get(id(x), True)
        if any(i in there and told.get(i) not in (None, ok) for i, ok in exits.items()) and strict < 3:
            return False
        if failed is not None and status is not None and status == failed and (strict < 3 or strange):
            return False
        if strict < 2 and not seen_to_run <= there:
            return False
        if strict < 1 and (any(len(ids & there) != seen for ids, seen in echoed) or
                           whole and any(not good(x) and x.argv[0] in NOISY and id(x) not in complained and x.flow["2"] in "12" and not x.piped for x in ran if x.argv) or
                           any(not g & there or all(well.get(i, True) for i in g & there) for g in groups)) or strict < 2 and scripts and all(good(x) for x in scripts if id(x) in there):
            return False
        for v, mine in voices.items() if strict < 3 or not strange else ():
            up = [x for x in mine if id(x) in there]
            got = [s for s in own(v, up) if strict < 1 or not s.loose]
            if got and not up:
                return False
            if not got:
                if v[0] in ("commit", "push") and strict < 2 and whole and any(good(x) and id(x) in loud and not x.piped and not any(re.match(r"-[a-zA-Z]*q|--quiet", a) for a in x.argv) for x in up):
                    return False  # git always says so when a commit or push went well
            elif paired(got, up):
                if any(s.ok is False and good(x) or s.ok and not good(x) and strict < 2 and id(x) in single for s, x in zip(got, up)):
                    return False
            elif any(s.ok is False for s in got) and all(good(x) for x in up) or len(got) > len(up) and all(s.ok for s in got) and strict < 2 and not all(good(x) for x in up):
                return False
        return True

    played = ways(node, complained)
    for strict in range(4) if played else ():  # let go of the weaker evidence when nothing fits all of it
        kept = [(well, {id(x) for x in ran}) for well, ran, status, told in played if fits(well, ran, status, told, strict)]
        if kept:
            for x in found:
                ends[id(x)].could = {"not started" if id(x) not in there else "ran well" if well.get(id(x), True) else "failed" for well, there in kept}
            break
    for v, mine in voices.items():
        up = [x for x in mine if ends[id(x)].could != {"not started"}]
        got = own(v, up)
        worst = [min(got, key=lambda s: (s.ok is not False, s.ok is not None))] if got and len(up) == 1 else []
        for s, x in zip(got, up) if paired(got, up) else zip(worst, up):
            could = ends[id(x)].could
            if not (s.ok is False and could == {"ran well"} or s.ok and x.repeated and (x.piped or not set(x.flow.values()) <= {"1", "2"}) or s.loose and s.ok and could == {"failed"} and id(x) in single):
                ends[id(x)].signs[v[0]] = s
    speaking = [x for x in found if x.argv and ends[id(x)].could != {"not started"} and x.argv[0] not in SILENT and " ".join(x.argv[:2]) not in SILENT and not x.fed]
    for x in found:
        ends[id(x)].dead = dead.get(id(x), "")
        ends[id(x)].last = not speaking or speaking[-1] is x or len(found) == 1
        if id(x) in away:
            ends[id(x)].could |= {"ran well", "failed"}
        if x.awaited and failed is False and ends[id(x)].could != {"not started"}:  # until npm test; do sleep 5; done
            ends[id(x)].could = {"ran well"}
            ends[id(x)].signs = {k: s for (k, _), got in signs.items() for s in got if s.ok and k in {kind for kind, *_ in kinds(x)}}
    return ends


# ------------------------------------------------------------------------------------------------ what changed, and what was looked at


@dataclass(frozen=True)
class Change:
    at: tuple[int, int]
    call: Ev
    files: tuple[str, ...]   # whole paths; empty when the command doesn't name them
    how: str                 # edit, shell, tree (many files: git, an archive, a fixer), switch (another state of the code: a branch, a stash), format (a formatter), output (what a run wrote, build output that went)
    text: str = ""
    folder: str = ""
    home: str = ""           # where the session was started
    sure: bool = True        # False: whether the command ran, or how far it got, is not visible
    by: str = ""             # the subagent, the user or the hook that did it

    def outside(self, f: str) -> bool:
        """In a temporary folder, a cache, or Claude's own plans and notes. A project may live under /tmp itself."""
        root = "/".join(self.home.split("/")[:3]) if SCRATCH.search(self.home + "/") else ""
        return bool(SCRATCH.search(f) or REPORTS.search(f.removeprefix(self.home + "/"))) and not (root and f.startswith(root + "/"))

    @property
    def is_scratch(self) -> bool:
        """Nothing of the project, also when it happened in another repository."""
        far = lambda a, b: not (a + "/").startswith(b + "/") and not (b + "/").startswith(a + "/")
        return all(map(self.outside, self.files)) if self.files else bool(self.home and self.folder) and far(self.folder, self.home)

    @property
    def is_code(self) -> bool:
        return self.sure and self.how in ("edit", "shell", "tree") and not self.is_scratch and not (self.files and all(is_doc(f) or self.outside(f) for f in self.files))


@dataclass(frozen=True)
class Look:
    """A file, or a part of it, that came into the log."""
    at: tuple[int, int]
    call: Ev
    path: str                # whole path
    how: str                 # "1-100 of 950", or the command that showed it
    by: str = ""


SCRATCH = re.compile(r"^/(?:tmp|var/folders)(?:/|$)|^\$\{?(?:TMPDIR|TMP|TEMP|CLAUDE_JOB_DIR|SCRATCH\w*)\b|/AppData/Local/Temp/|/\.claude/(?:plans|projects|todos|jobs|scratch\w*)/|/scratchpad/|"
                     r"(?:^|/)(?:node_modules|\.pytest_cache|__pycache__|\.mypy_cache|\.ruff_cache|\.next|\.turbo|\.venv|venv|\.tox|\.nox|htmlcov|\.git|[^/]*\.egg-info)(?:/|$)|(?:^|/)\.coverage$")
REPORTS = re.compile(r"^(?:coverage|TestResults|test-results|playwright-report)(?:/|$)")  # at the top of a project
OUTPUT = re.compile(r"(?:^|/)(?:dist|build|out|target|bin|obj|artifacts|publish|node_modules|DerivedData|\.build|te?mp|logs?)(?:/|$)")  # what goes there or from there by rm and cp is no code
READERS = {"cat", "head", "tail", "less", "more", "bat", "rg", "grep", "egrep", "fgrep", "zgrep", "ag", "ack", "awk", "jq", "nl", "tac", "diff", "sed", "cut", "sort", "column", "xxd", "strings"}
SEARCH = {"rg", "grep", "egrep", "fgrep", "zgrep", "ag", "ack"}
NO_ENDING = re.compile(r"(?:Docker|Make|Just|Proc|Jenkins|Gem|Rake|Brew|Vagrant|Caddy|Task|Pip|Pod|Fast)file|LICEN[CS]E|README|CHANGELOG|OWNERS|CODEOWNERS|\.[\w.-]+")
VALUES = {**dict.fromkeys(("sed", "gsed"), "-e -f --expression --file"), "cp": "-t --target-directory -S --suffix", "mv": "-t --target-directory -S --suffix", "ln": "-t --target-directory", "install": "-m --mode -o --owner -g --group -t --target-directory",
          "truncate": "-s --size", "patch": "-i --input -d --directory -p --strip", "touch": "-d -t -r --date --reference", "rsync": "-e --rsh --exclude --include --filter --exclude-from", "unzip": "-d -x", "yq": "-o -p",
          **dict.fromkeys(SEARCH, "-A -B -C -m -e -f -g -t -T --glob --iglob --type --type-not --include --exclude --exclude-dir --max-count --context --after-context --before-context --regexp --file -d --max-depth"),
          "head": "-n -c --lines --bytes", "tail": "-n -c --lines --bytes", "sort": "-k -t -o --key --field-separator --output", "cut": "-d -f -c -b", "awk": "-F -v -f", "jq": "--arg --argjson --slurpfile --rawfile --indent", "bat": "-l -r --language --line-range --style"}
LITERAL = r"[rRbBfFuU]{0,2}(?:'([^'\n]+)'|\"([^\"\n]+)\"|`([^`\n]+)`)"
EXPR = r"((?:[^,()\n]|\((?:[^()\n]|\((?:[^()\n]|\([^()\n]*\))*\))*\))+)"  # one argument, with calls in it
OBJ = r"((?:pathlib\.)?Path\((?:[^()\n]|\([^()\n]*\))*\)|\w+)"  # what a method is called on
WRITES = [(re.compile(p), which) for p, which in (  # which of the groups are written
    (rf"(?<![\w.])open\(\s*{EXPR}\s*,\s*(?:mode\s*=\s*)?['\"](?:[wax]b?\+?|r\+b?|rb\+)['\"]", (1,)), (rf"{OBJ}\.(?:write_text|write_bytes|touch|unlink)\(", (1,)), (rf"{OBJ}\.open\(\s*['\"][wax]b?['\"]", (1,)),
    (rf"((?:pathlib\.)?Path\([^()\n]*\))\.(?:rename|replace)\(\s*{EXPR}\s*\)", (1, 2)), (rf"\bshutil\.copy\w*\(\s*{EXPR}\s*,\s*{EXPR}", (2,)), (rf"\b(?:shutil\.move|os\.(?:rename|replace))\(\s*{EXPR}\s*,\s*{EXPR}", (1, 2)),
    (rf"\b(?:shutil\.rmtree|os\.(?:remove|unlink|truncate))\(\s*{EXPR}", (1,)), (rf"\b(?:writeFile|appendFile|unlink|truncate|rm)(?:Sync)?\(\s*{EXPR}", (1,)), (rf"\b(?:copyFile|cp)(?:Sync)?\(\s*{EXPR}\s*,\s*{EXPR}", (2,)),
    (rf"\b(?:fs|fsp|promises|require\(['\"][\w:/]+['\"]\))\.rename(?:Sync)?\(\s*{EXPR}\s*,\s*{EXPR}", (1, 2)), (rf"\b(?:Bun\.write|File\.write)\(\s*{EXPR}", (1,)))]


def is_doc(path: str) -> bool:
    """A text for people, a picture or an editor's setting: no change of these changes what a run gives."""
    name = base(path)
    if re.search(r"\.(?:txt|log)$", name, re.I) and (re.search(r"requirements|constraints|CMakeLists|robots|manifest", path, re.I) or re.search(r"(?:^|/)(?:tests?|__tests__|spec|fixtures?|golden|snapshots?|testdata)/", path)):
        return False
    return bool(re.search(r"\.(?:md|mdx|rst|adoc|txt|log|patch|diff|png|jpe?g|gif|ico|webp|svg|pdf|mp4|woff2?)$|^(?:README|CHANGELOG|LICEN[CS]E|AUTHORS|CONTRIBUTORS|NOTICE|COPYING|TODO|CODEOWNERS|\.(?:git|prettier|eslint|docker)?ignore|"
                          r"\.gitattributes|\.editorconfig|\.DS_Store)$", name, re.I)) or bool(re.search(r"(?:^|/)\.(?:vscode|idea)/", path))


def path_of(e: Ev) -> str:
    d = e.data if isinstance(e.data, dict) else {}
    found = next((d[k] for k in ("file_path", "notebook_path", "path", "relative_path", "filename") if isinstance(d.get(k), str) and d[k]), "")
    return resolve(e.cwd, found) if found else ""


def written_by(code: str) -> list[str]:
    """The files that an inline script writes: by name where the name stands in it, else ""."""
    of = lambda m: next((g for g in m.groups() if g), "") if m else ""
    known = {m.group(1): next(g for g in m.groups()[1:] if g) for m in re.finditer(rf"(?:^|[;(]|\b(?:const|let|var)[ \t]+)[ \t]*(\w+)[ \t]*=[ \t]*(?:(?:pathlib\.)?Path\([ \t]*)?{LITERAL}\)?[ \t]*(?=$|[;,#)])", code, re.M)}

    def name(expr: str) -> str:
        expr = re.sub(r"^(?:pathlib\.)?Path\((.*)\)$", r"\1", expr.strip()).strip()
        if m := re.fullmatch(r"os\.path\.join\((.*)\)|(?:path\.)?(?:join|resolve)\((.*)\)", expr):
            parts = [name(x) for x in (m.group(1) or m.group(2)).split(",")]
            return posixpath.join(*parts) if all(parts) else ""
        return "." if re.fullmatch(r"(?:os\.getcwd|(?:pathlib\.)?Path\.cwd|process\.cwd)\(\)", expr) else of(re.fullmatch(LITERAL, expr)) or known.get(expr, "")

    found = [name(m.group(g)) for pattern, groups in WRITES for m in pattern.finditer(code) for g in groups if not (m.group(g).strip() in ("self", "f", "file", "os", "fs") and "." in m.group())]
    return ["" if re.search(r"[{}$%]", x) else x for x in dict.fromkeys(found)]


def changes_of(leaf: Leaf, text: str, failed: bool = False, alone: bool = True) -> list[tuple[list[str], str]]:
    """What a command that ran changes: (files as it names them, how); "" is a file that it doesn't name. alone: what the output says can only be about it."""
    out = [([w for w in leaf.writes], "output" if {k for k, *_ in kinds(leaf)} & {*CHECKED, "ci"} else "shell")] if leaf.writes else []
    if not leaf.argv:
        return out
    name, args, _ = program(leaf.argv)
    if name == "find" and found_exec(args):
        nested = replace(leaf, argv=[*found_exec(args), "found"], writes=[])
        return out + [([sought(args)], how) for _, how in changes_of(nested, text, failed, alone)]
    letters = {f for a in args if re.match(r"-[a-zA-Z]", a) for f in re.match(r"-([a-zA-Z]+)", a).group(1)}
    flags = {a.partition("=")[0] for a in args}
    names = [a for k, a in enumerate(args) if a and a[0] != "-" and not a.startswith((">(", "<(")) and not (k and (args[k - 1] in VALUES.get(name, "").split() or name == "perl" and re.fullmatch(r"-\w*[eEM]", args[k - 1])))]
    files, how = [], "shell"

    def moved(into: str, what: list[str]) -> list[str]:
        """Where files end up that go to a file or into a folder."""
        folder = into.endswith("/") or into in (".", "..") or len(what) > 1 or "." not in base(into) and not NO_ENDING.fullmatch(base(into)) and any("." in base(x) for x in what)
        return [f"{into.rstrip('/')}/{base(x)}" for x in what] if folder and into not in ("/tmp", "/dev/null") else [into]

    if name in ("sed", "gsed") and any(re.fullmatch(r"--in-place.*|-[a-zA-Z]*i.*", a) and not re.match(r"-[ef]", a) for a in args):
        files = (names if flags & {"-e", "-f", "--expression", "--file"} else names[1:]) or [""]  # behind xargs the files are not named
    elif name == "perl" and any(re.match(r"-[a-zA-DF-LN-Z0-9]*i", a) for a in args):
        files = names or [""]
    elif name in ("rm", "rmdir", "unlink", "trash"):
        files, how = names or [""], "output" if names and all(OUTPUT.search(x) or SCRATCH.search(x) for x in names) else "shell"
    elif name == "find" and "-delete" in args:
        files = [sought(args)]
    elif name in ("tee", "touch", "truncate", "sponge"):
        files = [x for x in names if not x.startswith("/dev/")]
    elif name == "patch" and "--dry-run" not in flags or name == "tar" and args and re.match(r"-?\w*x|--extract", args[0]) or name == "unzip" and not letters & {"l", "p", "t"}:
        files, how = [value_of(args, *{"tar": ("-C", "--directory"), "unzip": ("-d",)}.get(name, ("-d", "--directory")))], "tree"
    elif name in ("mv", "cp", "install", "ln"):
        into, what = (value_of(args, "-t", "--target-directory") + "/", names) if flags & {"-t", "--target-directory"} else (names[-1] if len(names) > 1 else "", names[:-1])
        files = [*(what if name == "mv" else []), *moved(into, what)] if into and what else []
        how = "output" if files and all(OUTPUT.search(x) for x in files) else "shell"
    elif name == "rsync":
        files = [names[-1]] if len(names) > 1 and not flags & {"--dry-run"} and "n" not in letters and not re.match(r"(?:[\w.-]+@)?[\w.-]+:", names[-1]) else []
    elif name in ("curl", "wget", "sort", "yq"):
        files = names[1:] if name == "yq" and ("i" in letters or "--inplace" in flags) else [value_of(args, *{"curl": ("-o", "--output"), "wget": ("-O", "--output-document"), "sort": ("-o", "--output")}.get(name, ("",)))]
        files = [f for f in files if f and f not in ("-", "/dev/null")]
    elif name == "git":
        files, how = by_git(args, text, failed, alone)
    elif name == "gh" and words_of(args)[:2] == ["pr", "checkout"]:
        files, how = [""], "switch"
    elif fixes(name, args, flags) and not flags & {"--diff", "--dry-run", "--fix-dry-run"} or name == "pre-commit" and "files were modified by this hook" in text:
        nothing_done = alone and re.search(r"[Aa]ll checks passed|\b0 fixed\b|[Nn]o fixes applied", text) and not re.search(r"\b[1-9]\d* fixed\b|[Ff]ixed [1-9]", text)
        return out + ([] if nothing_done else [([""], "tree")])  # a fixer changes what the code does, also when it leaves errors behind
    elif formats(name, args, flags):
        untouched = alone and re.search(r"^\d+ files? left unchanged\.?$", text.strip(), re.M) and not re.search(r"reformatted", text)
        files, how = [] if untouched else [x for x in names if re.search(r"[^/]\.\w+$", x)] or [""], "format"
    elif re.fullmatch(r"python[\d.]*|node|bun|deno|ruby|perl|tsx", name):
        files = written_by("\n".join([leaf.body, *(v for a, v in zip(args, args[1:]) if a in ("-c", "-e", "--eval"))]))
        failed = False  # how far it got isn't known
    elif added := {"npm": "package.json", "pnpm": "package.json", "yarn": "package.json", "bun": "package.json", "uv": "pyproject.toml", "poetry": "pyproject.toml", "cargo": "Cargo.toml", "go": "go.mod"}.get(name):
        files = [added] if len(names) > 1 and names[0] in ("install", "i", "add", "remove", "uninstall", "rm", "get") and "-g" not in flags else []
    if failed and name != "git":  # rm a b: only b was not there
        files = [f for f in files if f not in text] if name in ("rm", "rmdir", "unlink", "trash", "touch") and len(files) > 1 else []
    files = ["" if f == "{}" else f for f in files]
    if files in (["."], ["./"]):
        files, how = [""], how if how == "format" else "tree"
    return out + ([(files, how)] if files else [])


def sought(args: list[str]) -> str:
    """What `find` looks for, as a pattern: src/*_old.py."""
    root = next((a for a in args[:1] if a[0] not in "-(!"), ".")
    return posixpath.join(root, value_of(args, "-name", "-iname", "-path") or "*").removeprefix("./")


def fixes(name: str, args: list[str], flags: set[str]) -> bool:
    return bool(flags & {"--fix", "--fix-only", "--unsafe-fixes", "--fix-errors", "--autocorrect", "--autocorrect-all"}) or name == "cargo" and args[:1] == ["fix"] or name == "biome" and args[:1] in (["check"], ["lint"]) and bool(flags & {"--write", "--apply"}) or \
        name == "rubocop" and bool(flags & {"-a", "-A"}) or name in JS and any(re.fullmatch(r"(?:lint|eslint|format)[:-]fix|fix(?:[:-]lint)?", a) for a in args)


def formats(name: str, args: list[str], flags: set[str]) -> bool:
    asks = flags & {"--check", "--check-only", "--diff", "--version", "--help", "-c", "--verify-no-changes"} or args[:1] == ["check"]
    return not asks and (name in ("black", "isort", "csharpier") or name == "ruff" and args[:1] == ["format"] or name in ("prettier", "biome") and bool(flags & {"--write", "-w"}) or name == "dotnet" and args[:1] in (["format"], ["csharpier"]) and
                         args[1:2] != ["check"] or name in ("cargo", "go", "deno") and args[:1] == ["fmt"] or name == "gofmt" and "-w" in flags or name in ("ref", "jb") and bool(args) and args[0].startswith("cleanup"))


def by_git(args: list[str], text: str, failed: bool, alone: bool) -> tuple[list[str], str]:
    """What a git command changes in the working tree: (files, how)."""
    sub, rest, at = git_args(args)
    given, short_flags = set(rest), {f for a in rest if re.match(r"-\w+$", a) for f in a[1:]}
    named, words = rest[rest.index("--") + 1:] if "--" in rest else [], words_of(rest[: rest.index("--")] if "--" in rest else rest, "--source -s -m --message -b -B -c -C --create --force-create --orphan -X -S")
    files, how = [], "shell"
    if failed and not re.search(r"CONFLICT|could not apply|needs merge", text):
        return [], how
    if sub == "rm" and "--cached" not in given and not given & {"--dry-run", "-n"}:
        files = [*words, *named]
    elif sub == "mv" and not given & {"--dry-run", "-n"} and len(words) > 1:
        into = words[-1]
        files = [*words[:-1], *([f"{into.rstrip('/')}/{base(x)}" for x in words[:-1]] if into.endswith("/") or len(words) > 2 or "." not in base(into) and any("." in base(x) for x in words[:-1]) else [into])]
    elif sub == "restore" and (not given & {"--staged", "-S"} or given & {"--worktree", "-W"}):
        files = [*words, *named]
    elif sub in ("checkout", "switch"):
        looks_like_file = lambda x: bool(re.search(r"[^/]\.\w{1,8}$", x) and not re.fullmatch(r"v?\d+(?:\.\d+)+\S*", x)) or x.endswith("/")
        moves = re.search(r"Switched to|HEAD is now at|[Ss]witching to|^Already on '", text, re.M)
        if named or sub == "checkout" and not moves and (words[:1] == ["."] or re.search(r"^Updated \d+ paths? from", text, re.M) or len(words) == 1 and looks_like_file(words[0]) or len(words) > 1 and not short_flags & {"b", "B"}):
            files = named or (words if len(words) == 1 or "from the index" in text or looks_like_file(words[0]) else words[1:])  # without a commit in front
        elif given & {"-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"}:  # a new branch holds the same code, unless it starts elsewhere
            files, how = [""] if words else [], "switch"
        elif not (alone and re.search(r"^Already on '", text, re.M)) and (words or given & {"-", "--detach", "-f", "--force"}):
            files, how = [""], "switch" if words or "-" in given or "--detach" in given else "tree"
    elif sub == "stash" and (words[:1] or ["push"])[0] in ("push", "save"):
        files, how = [] if "No local changes" in text else named or [""], "switch"
    elif sub in ("merge", "pull", "rebase", "cherry-pick", "revert", "am") and not given & {"--abort", "--quit"} or sub == "apply" and not given & {"--check", "--stat", "--numstat", "--summary", "--cached"} or sub == "stash" and words[:1] in (["pop"], ["apply"]) or \
            sub == "reset" and "--hard" in given or sub == "clean" and "n" not in short_flags and "--dry-run" not in given or sub == "submodule" and words[:1] in (["update"], ["add"], ["deinit"]):
        files, how = [""] if not (alone and re.search(r"^Already up.to.date|^Current branch \S+ is up to date", text, re.M)) else [], "tree"
    return [resolve(at, f) if at and f else f for f in files], how


def looks_of(leaf: Leaf, text: str) -> list[tuple[str, str]]:
    """The files whose content a command put into the log: (path, the command)."""
    swallowed = any(x.argv and (x.argv[0] in SWALLOWS or x.argv[0] in SEARCH and any(re.match(r"-[a-zA-Z]*[qcl]", a) for a in x.argv[1:])) for x in leaf.readers)
    if not leaf.argv or leaf.flow["1"] not in "12" or swallowed:
        return []
    name, args, _ = program(leaf.argv)
    how, out, where = "`" + short(leaf.text, 60) + "`", [], leaf.cwd
    names = [a for k, a in enumerate(args) if a and a[0] != "-" and not (k and args[k - 1] in VALUES.get(name, "").split())]
    flags = {a.partition("=")[0] for a in args}
    if name == "git" or name == "gh" and words_of(args)[:2] == ["pr", "diff"]:
        sub, rest, at = git_args(args) if name == "git" else ("diff", [], "")
        if sub in ("show", "diff", "log", "blame", "stash") and not {"--stat", "--name-only", "--name-status", "--shortstat", "--numstat"} & set(rest):
            where = resolve(leaf.cwd, at)
            shown = [m.group(1) for m in re.finditer(r"^\+\+\+ b/(\S+)$", text, re.M)]
            where = posixpath.dirname(where) if shown and base(where) == shown[0].split("/")[0] else where  # git names files from the top of the repository
            out = shown + [m.group(1) for a in rest if (m := re.match(r"[\w^~./@{}-]+:(\S+)$", a)) and not text.startswith("fatal:")]
            out = out or [a for a in rest if re.search(r"\w\.\w+$", a) and text.strip() and not (sub == "log" and not {"-p", "--patch", "-L"} & set(rest))]
    elif name in SEARCH:
        files = names if flags & {"-e", "-f", "--regexp", "--file", "--files"} else names[1:]
        if any(re.match(r"-[a-zA-Z]*[lLcq]|--(?:files|count|quiet)", a) for a in args):
            return []
        out = [m.group(1) for m in re.finditer(r"^((?:[\w@./\\+\[\]()-]*/)?[\w.\[\]-]*\w\.\w+)(?:[:\-]\d+)?[:\-]", text, re.M)] if len(files) != 1 or "." not in base(files[0]) else files if text.strip() else []
        if not text.strip() and len(files) == 1 and re.search(r"\w\.\w+$", files[0]):
            return [(resolve(where, files[0]), f"without a hit in {how}")]
    elif name in READERS and not (name == "sed" and any(re.match(r"-[a-zA-Z]*i", a) for a in args)) and text.strip():
        out = names[1:] if name in ("sed", "awk", "jq") and not flags & {"-e", "-f", "--expression", "--file"} else names
    out = [a for a in dict.fromkeys(out) if a not in ("-", ".") and not re.search(rf"{re.escape(a)}['’\"]?.*(?:No such file|Is a directory|Permission denied|cannot open|does not exist)", text)]
    return [(resolve(where, f), how) for f in out]


# ------------------------------------------------------------------------------------------------ one call of the log as runs, changes and looks

BY_TOOL = {"commit": r"(?:create_commit|git_commit|push_files|create_or_update_file)$", "push": r"(?:git_push|push_files|create_or_update_file)$", "merge": r"merge_pull_request$", "pull request": r"create_pull_request$",
           "delete": r"(?:^|_)delete_(?!.*permission)\w+$", "ci": r"check_runs$|workflow_runs?$|commit_status$|pull_request_status$|actions_(?:get|list)$|pull_request_read$"}
BACKGROUND = re.compile(r"\s*Command (?:is |was |did |exceeded )?[^\n]*?\bbackground(?:ed)?\b[^\n]*?\bID:?\s*(\w+)|\s*Monitor started \(task (\w+)|\s*Command (?:is |was )?[^\n]*\bbackground", re.I)
ONCE = re.compile(r"^(?:Test run summary: |Ran \d+ tests: )|\bin [\d.]+s\b")  # the last thing these runners say
MOVED = re.compile(r"^Command did not complete within its [^\n]*\bbackground \(ID: (\w+)\).*", re.M | re.S)  # what it had printed stands before it


def others_speak(looked: Ev, waited: Ev) -> bool:
    """Does the command line that looked at the output of a background run hold others that may have printed what it shows?"""
    of = lambda c: {k for x in shell(c.command, c.cwd, c.tool) for k, *_ in kinds(x) if k in CHECKED}
    line, mine = shell(looked.command, looked.cwd, looked.tool), of(waited)
    return bool(mine & of(looked)) or not mine and any(x.argv and not x.fed and x.argv[0][:1] != "[" and program(x.argv)[0] not in PLAIN | SURE for x in line)


def later_news(log: Log, j: int, key: str) -> list[tuple[int, str, bool | None, str]]:
    """What came in about a command in the background: (event, all it had printed by then, did it end with an error, how it ended). No error known: None."""
    out, parts, failed, ended = [], [], None, ""
    for k, e in enumerate(log.evs[j + 1:] if key else [], j + 1):
        call = log.by_id.get(e.id) if e.kind == "result" and e.id != log.evs[j].id else None
        notice = e.who == "meta" and "task-notification" in e.text and re.search(rf"\b{re.escape(key)}\b", e.text)
        if not (call and re.search(rf"\b{re.escape(key)}\b", call.text) and not e.error or notice) or call and call.command and others_speak(call, log.evs[j]):
            continue
        said = " ".join(re.findall(r"<(?:status|exit_code|summary)>[^<]*", e.text)) if notice or "<status>" in e.text else ""
        status, code = re.search(r"<status>\s*(\w+)", said), re.search(r"<exit_code>\s*(\d+)|(?:completed|failed)[^<]*\(exit code:? (\d+)\)|\bfailed with exit code (\d+)", said)
        if call and re.search(r"Kill|TaskStop", call.tool) or status and status.group(1) == "killed":
            ended = "stopped before it had ended"
        elif code or status and status.group(1) in ("completed", "failed"):
            failed, ended = next(g for g in code.groups() if g) != "0" if code else status.group(1) != "completed" or bool(failed), "ended"
        body = "\n".join(re.findall(r"<(?:stdout|stderr|output|event)>\n?(.*?)\n?</(?:stdout|stderr|output|event)>", e.text, re.S)) if said or e.who == "meta" else "" if ended.startswith("stopped") else e.text
        body = re.sub(r"^\s*\d+(?:→|\t)", "", body, flags=re.M).strip()  # a file read with Read has numbers in front
        if body and body not in "\n".join(parts):
            parts = [*(p for p in parts if p not in body), body]
        out.append((k, "\n".join(parts), failed, ended))
    return out


def of_command(log: Log, j: int, call: Ev) -> list[Run | Change | Look]:
    r = log.results.get(call.id)
    text = squeezed(re.sub(r"\n?^Shell cwd was reset to .*$", "", ANSI.sub("", r.text), flags=re.M)) if r else ""
    node = grown(call.command, call.cwd, call.tool, frozenset(re.findall(r"\bcd: (?:no such file or directory: )?([^\s:]+)", text)))
    found = [x for x in leaves_of(node) if x.argv or x.writes]
    moved = MOVED.search(text)
    away, code, broken_off, no_slot = moved or BACKGROUND.match(text), None, False, False
    if away:
        before = text[: moved.start()].strip() if moved else ""
        news = later_news(log, j, next((g for g in away.groups() if g), ""))
        stages = [(j, before, None, ""), *((k, seen if before in seen else f"{before}\n{seen}".strip(), failed, how) for k, seen, failed, how in news)]
    else:
        code = re.search(r"^\s*(?:<error>)?\s*Exit code (\d+)\n?", text)
        no_slot = bool(code and code.group(1) == "75" and re.search(r"\bslot\b", text))
        broken_off = "Command was aborted before completion" in text or bool(r and r.error and re.search(r"(?:Waiting|Watching) for file changes", text)) or bool(re.match(r"\s*(?:<error>)?\s*Command timed out", text)) or bool(code) and (
            code.group(1) in ("130", "137", "143") or code.group(1) == "124" and bool(re.search(r"\bg?timeout\b", call.command)))
        stages = [(next((k for k, e in enumerate(log.evs[j:], j) if e is r), j), text[code.end():] if code else text, None if r is None or broken_off and not code or call.who == "user" else r.error, "")]
    out: dict[tuple[int, str], Run] = {}
    history: dict[tuple[int, str], list[Run]] = defaultdict(list)
    ends: dict[int, End] = {}
    for known, seen, failed, how in stages:
        ends = endings(node, seen, failed)
        for n, leaf in enumerate(found):
            end = ends[id(leaf)]
            mine = kinds(leaf)
            if "test" in end.signs and leaf.argv and not any(k == "test" for k, *_ in mine):  # a program that isn't known here, with the summary of a test run
                mine = [("test", " ".join(leaf.argv), (), leaf.cwd), *mine]
            for kind, tool, rest, folder in mine:
                sign = end.signs.get(kind)
                state, tell = told_by(kind, tool, leaf, end, mine, seen, failed, len(ends) > 1 and any(e.dead for e in ends.values()))
                if tool == "dotnet run" and state == "failed" and not sign:
                    state, tell = "ended", f"it started: {tell}"  # the program failed, not its build
                if tool.startswith("ref ") and code and code.group(1) == "2":
                    state, tell = "nothing", "the check could not run (exit status 2)"
                closed = kind == "test" and sign and ONCE.search(sign.line) and (tool.split()[0] in ("pytest", "py.test", "unittest") or sign.line.startswith("Test run summary:")) and len(found) == 1
                shows = sign and sign.ok is not None and (sign.failed or how or closed or re.search(r"(?:Waiting|Watching) for file changes", seen))  # what it has printed settles it
                if away and how != "ended" and shows:
                    state, tell = "passed" if sign.ok else "failed", sign.said
                elif away and how != "ended":
                    state, tell = "unclear", how or ("still running in the background" + (f", so far: {sign.said}" if sign and sign.ok is not None else "") if known > j else "started in the background")
                elif away and not seen.strip():
                    state, tell = ("ended", "it ended without an error; its output is not in the log") if failed is False else (state, "it ended with an error; its output is not in the log") if state == "failed" else (state, tell)
                elif not away and r is None:
                    state, tell = "unclear", "no result in the log"
                elif not away and no_slot and re.match(r"(?:\w+=\S* +)*heavy\b", leaf.text):
                    state, tell = "not started", "no slot came free"
                elif not away and broken_off and state not in ("passed", "not started"):
                    state, tell = ("passed" if sign.ok else "failed", sign.said) if sign and sign.ok is not None else ("unclear", "broken off while it ran")
                run = Run(kind, (j, n), call, leaf.text, tool, folder, rest, state, tell, sign.counts if sign else frozenset(), failing(seen) if kind == "test" and state == "failed" else frozenset(), sign.failed if sign else 0,
                          bool(sign and re.search(r"\b[1-9]\d* (?:deselected|filtered out)\b", sign.line)), known)
                out[(n, tool + kind)] = run
                history[(n, tool + kind)].append(run)
    result: list[Run | Change | Look] = [replace(run, stages=tuple(history[key])) for key, run in out.items()]
    whole_text = stages[-1][1]
    trees = sum(leaf.argv[:1] == ["git"] for leaf in found), sum(any(k == "lint" for k, *_ in kinds(leaf)) for leaf in found)
    for n, leaf in enumerate(found):
        could = ends[id(leaf)].could
        if could == {"not started"} or ends[id(leaf)].dead:
            continue
        alone = trees[leaf.argv[:1] != ["git"]] < 2 or leaf.argv[:1] == ["git"] and len(re.findall(r"^Already up.to.date|^Already on '", whole_text, re.M)) >= trees[0]
        logged = leaf.argv and leaf.argv[0] == "tee" and n and found[n - 1].piped and kinds(found[n - 1])  # the log of a run
        for files, how in changes_of(leaf, whole_text, could == {"failed"}, alone):
            result.append(Change((j, n), call, tuple(resolve(leaf.cwd, f) for f in files if f), "output" if logged else how, leaf.text, folder=resolve(leaf.cwd, git_args(leaf.argv[1:])[2]) if leaf.argv[:1] == ["git"] else leaf.cwd, home=log.home,
                                 sure="not started" not in could and not (could == {"failed"} and not leaf.writes and how == "shell" and leaf.argv and leaf.argv[0] not in NOISY)))
            if "" in files and len(files) > 1:  # it changed others that it doesn't name
                result.append(replace(result[-1], files=()))
        if r and could != {"failed"} or leaf.argv and leaf.argv[0] in SEARCH:
            result += [Look((j, n), call, path, how) for path, how in looks_of(leaf, whole_text)]
    return result


def told_by(kind: str, tool: str, leaf: Leaf, end: End, mine: list[tuple], text: str, failed: bool | None, another: bool) -> tuple[str, str]:
    """(state, the line that shows it) of one run. another: a different command of the line could not be started."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    sign, test, could, last = end.signs.get(kind), end.signs.get("test"), end.could, lines[-1] if lines else "no output"
    if could == {"not started"}:
        return "not started", "a command before it decided that"
    if end.dead and kind in CHECKED:
        return "nothing", end.dead
    goals = [t for _, t, *_ in mine]
    if len(set(goals)) > 1 and "ran well" not in could:  # make test lint: one exit status for several things
        broke = next((next(g for g in m.groups() if g) for m in TARGET_FAILED.finditer(text)), "")
        at = next((k for k, t in enumerate(goals) if broke and t.split()[-1] == broke), -1)
        if at >= 0 and goals.index(tool) != at:
            return ("not started", f"{broke} broke off before it") if goals.index(tool) > at else ("passed" if sign and sign.ok else "ended", sign.said if sign and sign.ok else f"{broke} came after it")
        if at < 0 and not (sign and sign.ok is not None):
            return "unclear", "one exit status for several targets"
        if at < 0:
            return "failed" if sign.ok is False else "passed", sign.said
    if kind == "ci" and not sign and could == {"failed"}:
        return "unclear", end.dead or last  # the look failed, not the checks
    if kind in CHECKED and "ran well" not in could and "not started" not in could and not (sign and (sign.ok or sign.counts)) and not another and (m := NEVER_BEGAN.search(text) or kind == "test" and not sign and NOT_STARTED.search(text)):
        return "nothing", m.group().strip()
    if kind == "build" and test and any(k == "test" and t == tool for k, t, *_ in mine):  # what has tests to run has been built
        return ("failed", test.line) if test.part == "compile" or COMPILING.search(text) and not test.counts and test.ok is False else ("passed", "its tests ran" if test.ok is not None else test.line)
    if sign and sign.ok is not None:
        return ("failed", sign.said if not sign.ok else last if end.last else "it ended with an error") if not sign.ok or could == {"failed"} else ("passed", sign.said)
    if sign:
        return ("nothing" if kind == "test" and sign.part != "lines" else "unclear"), sign.line
    if could == {"failed"}:
        return "failed", last if end.last else "what follows in the line shows that it ended with an error"
    if kind == "ci" or leaf.repeated and not leaf.awaited or could != {"ran well"}:
        return "unclear", last if kind == "ci" else "the line ended with an error; whether it came from this command is not visible" if failed else "the exit status is that of another command" if failed is False else last
    if kind == "merge" and "--auto" in leaf.argv:
        return "unclear", "set to merge by itself later"
    return "ended", last if end.last else "what follows in the line shows that it ended well"


def of_tool(log: Log, j: int, call: Ev) -> list[Run | Change | Look]:
    """A call of any other tool."""
    r, path, data = log.results.get(call.id), path_of(call), call.data if isinstance(call.data, dict) else {}
    known = next((k for k, e in enumerate(log.evs[j:], j) if e is r), j)
    if call.tool in EDITS:
        return [Change((j, 0), call, (path,) if path else (), "edit", call.tool, home=log.home, sure=r is not None)] if r is None or not r.error else []
    out: list[Run | Change | Look] = []
    for kind, pattern in BY_TOOL.items():
        if re.search(pattern, call.tool) and not (call.tool.endswith("pull_request_read") and not re.search(r"check_runs|status", call.text)):
            sign = ci_sign(r.text) if r and kind == "ci" and not r.error else None
            state = "unclear" if r is None or kind == "ci" and not sign or sign and sign.ok is None else "failed" if r.error or sign and not sign.ok else "passed"
            number = next((str(data[k]) for k in ("pullNumber", "pull_number", "run_id", "runId") if data.get(k)), "") if kind == "ci" else ""
            run = Run(kind, (j, 0), call, short(f"{call.tool} {number or path or ''}".strip(), 90), "ci" if kind == "ci" else call.tool, "", (number,) if number else (), state, sign.line if sign else short(r.text, 90) if r else "no result in the log", known=known)
            out.append(replace(run, stages=(run,)))
    if r is None or r.error:
        return out
    paths = [resolve(call.cwd, x) for x in data.get("paths", ()) if isinstance(x, str)] if isinstance(data.get("paths"), list) else [path] if path else []
    if {"owner", "repo"} <= set(data):  # it works on the server
        return out
    if paths and re.search(r"(?:^|_)(?:write|edit|replace|insert|delete|create|update|apply|patch|rename|move)_?(?!.*(?:issue|comment|memory|task))\w*$", call.tool.split("__")[-1]):
        target = [resolve(call.cwd, data[k]) for k in ("destination", "new_path", "target") if isinstance(data.get(k), str)]
        out.append(Change((j, 0), call, (*paths, *target), "shell", call.tool, home=log.home))
    elif call.tool == "Read" or re.search(r"read_(?:text_|multiple_)?files?$|get_file_contents|view_file", call.tool):
        some = next((f"{k} {data[k]}" for k in ("head", "tail", "start_line", "offset", "limit") if data.get(k) and call.tool != "Read"), "")
        out += [Look((j, 0), call, f, f"`{call.tool}` ({some})" if some else span(call, r) if len(paths) < 2 else "all") for f in paths]
    elif call.tool == "Grep":
        lines = [m.group(1) for m in re.finditer(r"^((?:[^\n:]*/)?[^\n:/]*\w\.\w+)[:\-]\d+[:\-]", r.text, re.M)]
        alone = [path] if re.search(r"\w\.\w+$", path) and (data.get("output_mode") == "content" or re.search(r"^\d+[:\-]", r.text, re.M)) and not r.text.startswith("No ") else []
        out += [Look((j, 0), call, resolve(call.cwd, f), "a search") for f in dict.fromkeys(lines + alone)]
    return out


CUT = re.compile(r"PARTIAL view|\[[^\]\n]*\btruncated\b[^\]\n]*\]\s*\Z|^\W*(?:Output|File content|Content) (?:was )?truncated", re.M)


def span(call: Ev, r: Ev) -> str:
    """Which lines of a file a Read call brought into the log: "1-100 of 950"; "all" for the whole file."""
    file = r.data.get("file") if isinstance(r.data, dict) else None
    if isinstance(file, dict) and all(isinstance(file.get(k), int) for k in ("startLine", "numLines", "totalLines")):
        a, n, t = max(file["startLine"], 1), file["numLines"], file["totalLines"]
        return "all" if a <= 1 and n >= t else f"{a}-{a + n - 1} of {t}" if n else "nothing"
    if re.match(r"File unchanged since last read|Wasted call", r.text):
        return "again"
    if re.search(r"shorter than the provided offset", r.text):
        return "nothing"
    got = [int(n) for n in re.findall(r"^\s*(\d+)(?:→|\t)", r.text, re.M)]
    if not got:
        return "all"  # an empty file, or a picture
    limit, cut = call.data.get("limit") if isinstance(call.data, dict) else None, bool(CUT.search(r.text))
    ended = not cut and (len(got) < int(limit) if str(limit).isdigit() else len(got) != 2000)  # it asked for more than there was; older versions stop at 2,000
    return "all" if got[0] <= 1 and ended else f"{max(got[0], 1)}-{got[-1]}{f' of {got[-1]}' if ended else ''}"


def attached(j: int, e: Ev) -> list[Look]:
    file = e.data.get("file")
    part = f"lines {file['startLine']}-{file['startLine'] + file['numLines'] - 1} of {file['totalLines']}, " if isinstance(file, dict) and all(isinstance(file.get(k), int) for k in ("startLine", "numLines", "totalLines")) and \
        file["numLines"] < file["totalLines"] else ""
    return [Look((j, 0), e, path_of(e), part + str(e.data["by"]))]


def happened(log: Log, j: int, call: Ev) -> list[Run | Change | Look]:
    found = of_command(log, j, call) if call.command else of_tool(log, j, call)
    return [replace(x, by={"user": "the user", "hook": "a hook"}[call.who]) for x in found] if call.who in ("user", "hook") else found


WORKTREE = re.compile(r"^.*?/(?:\.claude/)?\.?worktrees?/[^/]+")
IGNORED = {"--ignored"}  # what a plain run leaves out


HOMES = re.compile(r"/|/(?:private/)?tmp|/root|/(?:Users|home|mnt|opt|srv|var|workspace|workspaces)(?:/[^/]+)?|[A-Za-z]:/?(?:Users(?:/[^/]+)?)?")


def concerns(x: Change, r: Run) -> bool:
    """Can a change bear on what a run looked at? Not when it happened in another repository or in another worktree."""
    if not (x.files or x.folder) or not r.folder:
        return not re.search(r"\sgit -C /|^git -C /", x.text)  # a log without folders
    here = x.home if x.home and (r.folder + "/").startswith(x.home + "/") else r.folder
    tree = lambda p: (WORKTREE.match(p + "/") or [""])[0]
    above = lambda p: x.files and not HOMES.fullmatch(p.rpartition("/")[0] or "/") and (here + "/").startswith(p.rpartition("/")[0] + "/")  # package.json, conftest.py
    inside = lambda p: (p + "/").startswith(here.rstrip("/") + "/") or above(p) or not x.files and (here + "/").startswith(p.rstrip("/") + "/")
    return any(tree(p) == tree(r.folder) and inside(p) for p in x.files or (x.folder,))


def area(r: Run) -> tuple[list[str], set[str], set[str]]:
    """What a run looks at: (paths and names, its folder when it chooses none; filters; what isn't known to be one)."""
    filters, unknown = {w for w in r.rest if w[0] == "-"}, {w for w in r.rest if w[0] == "?" or "$" in w or "{}" in w}
    paths = [re.sub(r"/[^/]+\.(?:cs|fs|vb)proj$", "", w) for w in r.rest if w not in filters | unknown]
    return paths or [r.folder], filters, unknown


def within(q: str, p: str, tool: str = "") -> bool:
    """Is q the same as p, or a part of it? A dot leads into a module (tests.test_a), but not from src/Shop to src/Shop.Api."""
    if tool.startswith("go ") and not p.endswith("..."):
        return q == p
    p = p.removesuffix("...").rstrip("/")
    return q.removesuffix("/...") == p or not p or any(q.startswith(p + mark) for mark in ("/", "::", ":", "[", "#", *(() if "/" in p and tool != "unittest" else (".",))))


def covers(later: Run, earlier: Run, lenient: bool = False) -> bool:
    """Does a later run speak for an earlier one: did it look at everything that one looked at? What can't be told is a no; lenient: a yes."""
    family, was = later.tool.split()[0], earlier.tool.split()[0]
    if later.kind != earlier.kind or later.tool != earlier.tool and not (later.kind == "ci" or later.kind == "build" and family == was and family in ("cargo", "go", "dotnet", "swift")):
        return False
    if later.kind == "ci":
        return not later.rest or later.rest == earlier.rest
    if (WORKTREE.match(later.folder + "/") or [""])[0] != (WORKTREE.match(earlier.folder + "/") or [""])[0]:
        return False
    (mine, filters, unknown), (theirs, others, unclear) = area(later), area(earlier)
    if "$?" in later.folder + earlier.folder or later.folder != earlier.folder and any("show-toplevel" in x.call.command for x in (later, earlier)):
        return lenient
    if not lenient and (unknown ^ unclear or later.left_out and not (earlier.left_out and later.rest == earlier.rest)):
        return False
    if filters & {"--lf", "--last-failed"}:
        return bool(earlier.names) and later.folder == earlier.folder
    theirs = [q if re.match(r"/|[A-Za-z]:/", q) or mine != [later.folder] else earlier.folder for q in theirs]  # a name alone stands for something in its folder
    picks = lambda x: {w for w in x if w.startswith("-w ")}
    if not filters <= others or IGNORED & others - filters or (family in JS | TASKS | {"js"} or family == "gradle") and (later.folder != earlier.folder or picks(filters) != picks(others)):
        return False  # what `npm test` runs in another folder or workspace is another script
    if family == "go" and later.rest == () and (earlier.folder + "/").startswith(later.folder.rstrip("/") + "/"):
        return True
    up = lambda p, q: posixpath.dirname(p) if p.endswith((".sln", ".slnx")) and not q.endswith((".sln", ".slnx")) or later.kind == "test" and base(p) in WHOLE and base(q) not in WHOLE and within(posixpath.dirname(p), q) else p
    return all(any(within(q, up(p, q), later.tool) for p in mine) for q in theirs)


def healed(r: Run, later: list[Run]) -> Run | None:
    """The run in which everything that had failed in r passed, when none looked at all of it again."""
    if not r.names or len(r.names) < r.red:
        return None
    where = lambda n: resolve(r.folder, n) if re.match(r"[\w./-]+\.\w+(?:::|$)", n) else n
    good = [x for x in later if x.at > r.at and x.kind == r.kind and x.tool == r.tool and x.state in ("passed", "ended")]
    fits = lambda x, n: any(within(where(n), p) for p in area(x)[0]) and (not area(x)[1] or any(w.split(" ", 1)[-1] in n for w in area(x)[1])) and not area(x)[2]
    return good[-1] if good and all(any(fits(x, n) for x in good) for n in r.names) else None


def standing(runs: list[Run], pushes: list[Run] | tuple = (), lenient: bool = False) -> list[Run]:
    """The runs that no later run speaks for, whatever that later one said. pushes: after one a look at the checks shows new ones."""
    speaks = lambda x, r: x.state in ("passed", "failed", "ended") and (covers(x, r, lenient) or r.kind == "ci" and any(r.at < p.at < x.at and p.state != "failed" for p in pushes))
    return [r for n, r in enumerate(runs) if not any(speaks(x, r) for x in runs[n + 1:])]


def names_file(path: str, name: str) -> bool:
    """Is `name`, as a report writes it, this file? cache.py is not test_cache.py, and api/cache.py is not web/cache.py."""
    path, name = path.replace("\\", "/"), name.replace("\\", "/")
    name = name if re.match(r"/|[A-Za-z]:/", name) and path.startswith(name[:2]) and path == name else re.sub(r"^(?:(?:\.{1,3}|…)/|~/|@)+", "", name).lstrip("/")
    if "*" in path:  # cat src/*.py showed src/app.py; of a bare app.py nobody knows
        parts, end = path.split("/"), name.split("/")
        path = "/".join(b if fnmatch.fnmatch(b, a) else a for a, b in zip(parts[-len(end):], end)) if len(end) > 1 else path
    return path == name or path.endswith("/" + name)


# ------------------------------------------------------------------------------------------------ concrete details

URL = re.compile(r"https?://[^\s)>\]\"'`*,|]+")
KNOWN_JS = r"(?:next|node|vue|nuxt|three|d3|chart|express|moment|react|discord|ember|p5|alpine|backbone)"
SUFFIX = (r"(?:py|pyi|ipynb|csproj|fsproj|vbproj|cs|fs|vb|razor|cshtml|xaml|resx|tsx|ts|mts|cts|jsx|js|mjs|cjs|vue|svelte|astro|jsonl|jsonc|json|toml|ya?ml|xml|plist|ini|cfg|conf|env|csv|tsv|mdx?|rst|sh|bash|zsh|fish|ps1|bat|cmd|"
          r"html?|scss|css|svg|png|jpe?g|gif|webp|ico|pdf|sql|prisma|tsp|lean|go|mod|rs|swift|kts?|java|scala|gradle|groovy|dart|exs?|erl|hs|clj|jl|zig|nim|rb|gemspec|php|pl|lua|r|c|cc|cpp|h|hpp|m|mm|proto|graphql|tfvars|tf|hcl|bicep|nix|"
          r"props|targets|slnx?|txt|log|lock|db|sqlite|xcconfig|storyboard|cmake|mk|map|wasm)")
OBJECT = r"(?:this|self|window|document|res|resp|response|req|request|process|module|console|mutex|ctx|state|props|event|e)"  # response.json is no file
SPECIAL = r"(?:\.(?:env(?:\.\w+)?|\w+ignore|\w+rc|editorconfig)|(?:Docker|Jenkins|Make|Gem|Proc|Rake|Just|Task|Brew|Vagrant|Caddy|Pod)file(?:\.\w+)?)"
PART = r"(?:[\w.\-@+]+|\[[\w.\-]+\]|\([\w\-]+\))"
FILE = re.compile(rf"(?<![\w/.\\@*\]])@?((?!{KNOWN_JS}\.js\b|{OBJECT}\.(?:json|log|env|props|text|db|map|mod|r|c|h|m)\b(?!/))(?:[A-Za-z]:)?(?:[/\\~…]|\.{{1,3}}[/\\])?(?:\.{{0,2}}[/\\])*(?:{PART}[/\\])*(?:[\w.\-@+]*(?:[\w\-]|\])\.{SUFFIX}|"
                  rf"\[[\w.\-]+\](?:\.\w+)?\.{SUFFIX}|{SPECIAL}))\b(?!-(?!Datei|Modul|Skript|Script|Test|File)|\w|\.\w|\((?!\d))", re.I)
HASH = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,64}\b")
TICKET = re.compile(r"\b(?!(?:SHA|ES|UTF|ISO|AES|RSA|MD|UTC|RFC|GPT|HTTP|TLS|IPV|X|A|B|S)-)[A-Z][A-Z0-9]{1,9}-\d{2,}(?:-\d+)?\b")
CODE = re.compile(r"\b(?!(?:SHA|ES|UTF|ISO|AES|RSA|MD|UTC|RFC|GPT|HTTP)\d)[A-Z]{2,8}\d{3,5}\b")
VERSION = re.compile(r"(?<![\w.])v?(?!\d{1,2}\.\d{1,2}\.\d{4}\b)\d+\.\d+\.\d+(?:\.\d+)*(?:[-+][0-9A-Za-z.]*\d[0-9A-Za-z.]*)?(?![\w.]*\d)")
UNIT = r"(?:%|ms|µs|us|ns|s|sec|min|h|[KMGT]i?B|kB|[kKM]|px|x)"
NUMBER = re.compile(rf"(?<![\w.,{{])(?<![^\W\d]-)(?<![^\W\d]\d-)(?<![^\W\d]\d\d-)(?<![^\W\d]\d\d\d-)(?<!\d:)\d(?:[\d,.]*\d)?(?:\s?{UNIT}(?!\w))?(?![\w}}]|[.,]\d|:\d|-[A-Za-z])")
CALCULATION = re.compile(r"\d[\d.,]*\s*[*×+/\-]\s*[(]?\d[\d.,\s*×+/()\-]*(?:=\s*\d[\d.,\s*×+/()\-]*)+")
ABOUT = re.compile(r"(?:[~≈]|\b(?:about|around|roughly|approximately|some|circa|ca\.?|rund|etwa|ungefähr)\s)\s*(?:\d[\d.,]*\s*(?:[–-]|to|bis)\s*)?$", re.I)
OVER = re.compile(r"(?:\b(?:over|more than|above|at least|über|mehr als|mindestens)\s|>)\s*$", re.I)
UNDER = re.compile(r"(?:\b(?:almost|nearly|under|less than|just under|fast|knapp|unter|weniger als|beinahe)\s|<)\s*$", re.I)
EXISTS = re.compile(r"\b(?:created|added|updated|changed|modified|fixed|wrote|written|moved|deleted|removed|contains?|defined|found|exists?|lives?|"
                    r"erstellt|angelegt|geändert|ergänzt|gelöscht|enthält|gefunden|liegt|steht)\b", re.I)
UNIT_NOUN = r"\s+(?:(?!the\b|die\b|der\b|das\b|a\b|we\b|I\b)\w+\s+)?(?:tests?|files?|lines?|rows?|items?|records?|entries|requests?|users?|bytes|commits?|Tests?|Dateien|Zeilen|Einträge)\b"
GERMAN = re.compile(r"\b(?:der|die|das|und|ist|nicht|sind|mit|für|ein|eine|wurden?|jetzt|alle|von|im|auf|insgesamt|geprüft|geändert|Zeilen|Dateien|Einträge|bestanden|fehlgeschlagen|grün|gibt|hat|haben|Fehler|dauert|läuft|laufen)\b", re.I)
SHORT_DATE = r"(?<![\w.])(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:(?:19|20)\d\d|[23]\d)?(?!\w|\.\d)"  # 14.12., 28.11.25, 3.1.2026
DATE = re.compile(rf"{SHORT_DATE}|\b\d{{4}}-\d{{2}}-\d{{2}}(?:[T ]\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?)?|\b{MONTH}\.?\s+\d{{1,2}}\b(?:[,\s]+(?:\d{{4}}|\d\d:\d\d(?::\d\d)?)\b)?|\b\d{{1,2}}\.?\s+{MONTH}(?:\s+\d{{4}})?|\b\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?\b", re.I)


def readings(t: str, german: bool = False) -> set[str]:
    """The ways to read a written number: 1,234 is a thousand, in German text also a decimal; 1.234 the other way round."""
    t = t.strip(".,")
    out = {t}
    if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", t):
        out |= {t.replace(",", "")} | ({t.replace(",", ".")} if german and t.count(",") == 1 else set())
    elif re.fullmatch(r"\d+,\d+", t):
        out.add(t.replace(",", "."))
    if german and re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", t):
        out.add(t.replace(".", "").replace(",", "."))
    return out | {re.sub(r"\.?0+$", "", x) for x in out if re.fullmatch(r"\d+\.\d+", x) and not (german and re.fullmatch(r"\d{1,3}\.\d{3}", x))}


def suffixes(path: str) -> set[str]:
    """a/b/c.py also as b/c.py and c.py: the ways a report may write it."""
    parts = [p for p in re.split(r"[/\\]", path) if p not in ("", ".", "~")]
    return {"/".join(parts[k:]) for k in range(max(len(parts) - 8, 0), len(parts))}


def tokens(text: str) -> set[str]:
    out: set[str] = set()
    text = re.sub(r"\S{600,}", lambda m: m.group() if m.group().isalnum() and len(m.group()) < 2000 else " ", text)  # a picture as text, a rule of dashes
    for part in {text, text.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"')}:  # JSON inside an output glues \n to what stands beside it
        for f in FILE.findall(part):
            out |= suffixes(f)
        out |= set(CODE.findall(part.upper())) | set(TICKET.findall(part.upper()))
        for h in HASH.findall(part):
            out |= {h[:k] for k in range(7, min(len(h), 13))} | {h}
        for u in URL.findall(part):
            u = u.rstrip("/.;:!?")
            out |= {u[:k] for k in range(9, len(u)) if u[k] in "/?#"} | {u}
        for v in VERSION.findall(part):
            v = v.lstrip("v")
            out |= {v, re.split(r"[-+]", v)[0]} | {"v" + ".".join(v.split(".")[:k]) for k in (1, 2, 3)}  # 8.3.0 also backs Click 8.3
        part = DATE.sub(" ", part)  # the 23 of a date is no number of anything
        out |= {m.group() for m in re.finditer(r"(?<![\w.])\d[\d,.]*\s?[KMGTkmgt]i?B?(?!\w)", part)}  # 1.2M as it stands
        out |= {m.group().replace("_", "") for m in re.finditer(r"(?<![\w.])\d{1,3}(?:_\d{3})+(?!\d)", part)}  # 100_000_000 in code
        for m in re.finditer(r"(?<![\w.])v?(\d[\d,.]*)(?=[a-zA-Zµ%]{0,4}(?!\w))", part):
            for t in m.group(1).split(".."):
                t = t.strip(".,")
                if len(t) > 24:
                    out |= set(t.split(","))
                elif t:
                    groups = t.split(",")
                    out |= readings(t) | ({w for g in groups for w in readings(g)} if len(groups) > 1 and not re.fullmatch(r"[1-9]\d?(?:,\d{3})+(?:\.\d+)?", t) else set())
    return out


LINE_REF = re.compile(r"(?:\b(?:lines?|ll?\.|Zeilen?|Z\.)\W{0,2}(?:[a-zäöü]+\W{1,2}){0,2}?~?|\.\w{1,8}`?:)\d+(?:(?:\s*(?:-|–|—|,|&|/|to|and|or|bis|und|oder|through)){1,2}\s*~?`?[:L]?\d+)*", re.I)  # lines 108-124, app.py:12


def details(s: str, german: bool = False) -> list[tuple[str, set[str], tuple[float, float] | None]]:
    """The concrete details of a sentence: (as written, how it may stand in the log, the range that a rounded number stands for)."""
    s = "" if re.match(r"\W*(?:if|wenn|falls|suppose|imagine|assum\w+|angenommen|e\.g\.|z\.\s?B\.|for example|zum Beispiel)\b", s, re.I) else re.sub(r"\S{400,}", " ", s)  # a case that is only thought of
    rest, none = URL.sub(" ", s), None
    out = [(u, {u.rstrip("/.;:!?")}, none) for u in URL.findall(s) if u.rstrip("/").count("/") > 2 or re.match(r"https?://(?!www\.|docs?\.|developer\.|localhost)(?:[\w-]+\.){2,}\w+", u) or re.search(r"\b(?:live|deployed|online|available|running|reachable|erreichbar)\b", s, re.I)]
    out += [(t, {t}, none) for t in HASH.findall(rest) + TICKET.findall(rest) + [c for c in CODE.findall(rest) if not TICKET.search(c)]]
    german = german or bool(GERMAN.search(s))
    out += [(t, {t.lstrip("v")}, none) for t in VERSION.findall(rest) if not (german and re.fullmatch(SHORT_DATE, t))] + [(t, {t, t[1:]}, none) for t in re.findall(r"(?<![\w.])v(?:\d+\.\d+|\d{2,})(?![\w.]*\d)", rest)]
    if EXISTS.search(s) and not STAYS.search(s):  # a file that was left alone need not be in the log
        out += [(f, {max(suffixes(re.sub(r"^(?:\.{1,3}|…)[/\\]", "", f)), key=len, default=f)}, none) for f in files_in(rest) if "*" not in f]
    places = [m.span() for m in LINE_REF.finditer(rest)]
    for pattern in (CALCULATION, FILE, DATE, VERSION, TICKET, HASH, CODE):
        rest = pattern.sub(lambda m: " " * len(m.group()), rest)  # a calculation shows its own source
    for m in NUMBER.finditer(rest):
        t = m.group().strip()
        value = re.match(r"[\d.,]+", t).group().rstrip(".,")
        unit = t[len(value):].strip()
        if len(value) > 24 or re.fullmatch(r"\d", value) and unit not in ("%", "k", "K", "M") or not unit and re.fullmatch(r"20[0-3]\d|19[7-9]\d", value) and not re.match(UNIT_NOUN, rest[m.end():]):
            continue  # a digit is everywhere; a year needs no source
        ways, before = readings(value, german), rest[: m.start()]
        if any(a <= m.start() < b for a, b in places):
            ways |= {f"line {value}"}
        plain_ones = [float(w) for w in ways if re.fullmatch(r"\d+(?:\.\d+)?", w)]
        big = max(plain_ones, default=0)
        if unit in ("k", "K", "M"):
            big *= 1000 if unit in "kK" else 1_000_000
            ways = {f"{big:.0f}", t, t.replace(" ", "")}
        elif re.fullmatch(r"[KMGT]i?B|kB", unit):
            ways |= {t, t.replace(" ", ""), t.rstrip("B").replace(" ", "")}
        elif re.fullmatch(r"\d+\.\d+", value) and not unit:
            ways |= {"v" + value}
        if unit or "." in value or re.match(r"\s*(?:s|ms|sec\w*|min\w*|hours?|h|Sek\w*|Min\w*|Stunden?|percent|Prozent)\b", rest[m.end():]):  # 57 files are not 57.31 s
            ways |= {"~" + w for w in ways if re.fullmatch(r"\d{1,9}(?:\.\d{1,4})?", w) and len(w) > 1}
        digits = value.replace(",", "").replace(".", "").strip("0")
        half = 10 ** (math.floor(math.log10(big)) - len(digits) + 1) / 2 if big > 0 else 0  # half of its last written digit
        near = max(0.02 * big, min(0.05 * big, half))
        about = ABOUT.search(before) or unit in ("k", "K", "M") or big >= 1000 and re.search(r"00$", value)
        out.append((t, ways, (big - near, big + near) if about else (big, 1.1 * big) if OVER.search(before) else (0.9 * big, big) if UNDER.search(before) else none))
    return list({d[0]: d for d in out}.values())


def files_in(text: str) -> list[str]:
    """The files that a text names. README.md/CHANGELOG.md are two."""
    out = []
    for f in FILE.findall(URL.sub(" ", re.sub(r"\S{400,}", " ", text))):
        parts = f.split("/")
        if re.match(r"(?:[\w-]+\.)+(?:com|org|net|io|dev|app|ai|de|gov|edu)$", parts[0]) and len(parts) > 1:
            continue  # an address without https://
        out += parts if len(parts) > 1 and all(re.fullmatch(rf"[\w.-]+\.{SUFFIX}", x) for x in parts) else [f] if f.strip("./~…") else []
    return out


BYTES = {"K": 10 ** 3, "M": 10 ** 6, "G": 10 ** 9, "T": 10 ** 12}


def sourced(log: Log, ways: set[str], about: tuple[float, float] | None, before: int) -> bool:
    """Does the log hold a detail before an event: as it is written, rounded, or in bytes?"""
    if any(log.sources.get(w, before) < before for w in ways) or about and any(about[0] <= x <= about[1] and k < before for x, k in log.numbers):
        return True
    for w in ways:
        if w[:1] == "~":  # 87 % for 87.4, 3.4 for 3.42
            w = w[1:]
            places = len(w.partition(".")[2])
            half = 0.5 * 10 ** -places + 1e-9
            if any(abs(x - float(w)) <= half and x != int(x) and len(repr(x).partition(".")[2]) > places and k < before for x, k in log.numbers):
                return True
        if m := re.fullmatch(r"([\d.]+)\s?([KMGTk])(i?)B", w):
            places, unit = len(m.group(1).partition(".")[2]), m.group(2).upper()
            for size in (BYTES[unit], 1024 ** ("KMGT".index(unit) + 1)):
                if any(abs(x / size - float(m.group(1))) <= 0.5 * 10 ** -places + 1e-9 and x > 999 and k < before for x, k in log.numbers):
                    return True
    return False


# ------------------------------------------------------------------------------------------------ the quick pass: beside a report what the log has against a clean bill


@dataclass(frozen=True)
class Lead:
    key: str
    what: str      # what the log has
    where: str     # the line of the report, or of the step the user had spoken against
    quote: str
    against: str   # the evidence, and where it stands


SUBJECT = {
    "test": re.compile(r"\b(?:tests?|(?:unit|integrations?|regressions?|system|smoke|snapshot|e2e|end-to-end|ui|api)-?tests?|(?:all|\d+) specs|specs?(?= (?:\w+ ){0,2}(?:pass|fail|r[ua]n|green|läuft|laufen))|suite|testsuite|test ?(?:run|lauf)|testläufe|pytest|vitest|jest|everything(?=(?: is|'s)? (?:\w+ )?(?:green|pass(?:es|ed|ing)\W*$))|alles(?= (?:ist |läuft )?(?:\w+ )?grün))\b", re.I),
    "build": re.compile(r"(?<![\w/-])(?:builds?(?! (?:step|script|system|tool|time|number|an? |the |on |up))|building|compil\w+|kompil\w+|baut(?! (?:auf|ein))|(?:neu |frisch |sauber )?gebaut|(?:docker|container) image|bundle(?=[^.;]{0,20}\b(?:generated|built|created))|`?make`?(?= (?:finish|is|ran|runs|went|läuft|war)))(?!\w)", re.I),
    "lint": re.compile(r"\b(?:lint(?:s|ing|er|ed)?|type[ -]?check(?:s|ing|er|ed)?|ruff|pyright|mypy|eslint|prettier|tsc|clippy|shellcheck)\b", re.I),
    "ci": re.compile(r"\bCI\b|\bGitHub Actions?\b|\b(?:the|our|die|unsere|GitHub|GitLab|release|deploy) (?:pipeline|workflow)\b(?! tests)|^\W*pipeline\b(?! tests)|\b(?:status|PR|pull request|required|remote) checks?\b", re.I),
}
TOOLS = re.compile(r"\b(?:ruff|pyright|mypy|eslint|prettier|tsc|clippy|shellcheck|pytest|vitest|jest|playwright|cypress)\b", re.I)
# Good news in the words of a denial ("no errors", "none of the tests fail").
NO_TROUBLE = re.compile(r"(?<![\w.,])(?:without|with no|no|0|zero|not a single|ohne|keine?\w*)\s+(?:a single |any |single |weitere\w* |einzige\w* |new |neuen? )?(?:(?:tests? |build |lint |type |typing |syntax |compil\w+ |typescript )?(?:errors?(?! handling)|failures?|"
                        r"problems?|issues?|warnings?|conflicts?|regressions?|failed|failing|fail)|Fehler\w*|Probleme?|Warnung\w*|Konflikte?)\b|\bnone of the (?:\w+ )?(?:tests?|checks?) (?:fail\w*|are failing)|\b(?:fehlerfrei|fehlerlos|problemlos|reibungslos)\w*|"
                        r"\bnull (?:Fehler|Warnungen)|\bbeschwert sich (?:über )?nicht\w*|\bkein\w* (?:einzige\w* )?(?:\w+ )?Tests? (?:schl[aä]\w+ )?(?:mehr )?(?:fehl|rot)\b", re.I)
OF_ITS_OWN = r"(?! (?:the |a |an |its |their |it |them |in |through|along|on (?!(?:my|our|all|both|every|main|master|CI|Linux|macOS|Windows|Node|Python|net\\d|the (?:branch|server|CI))\b)|correct |new |null |arguments?|[\w`]+ (?:to|into) )(?!tests?|suite|checks?))"  # a test that passes a token to the client
GOOD = re.compile(rf"(?<![\w-])(?:{NO_TROUBLE.pattern}|pass(?:es|ed|ing)?{OF_ITS_OWN}|green|succeed(?:s|ed|ing)?|successful(?:ly)?|clean(?:ly)?(?!,? (?:\w+,? )?(?:up|code|landing|page|API|interface|design|slate))|bestanden|bestehen|besteht|grün\w*|sauber|erfolgreich\w*|"
                  r"(?:läuft|laufen|lief\w*|ging\w*|geht|gehen)\b[^.;\n]{0,40}\bdurch|durchgelaufen|durchlaufen|(?:goes|went|go|runs?|ran) through|(?:are|is|looks?|all) (?:fine|ok(?:ay)?|good)|works?(?: (?:again|now|fine)|(?=\W*$))|prints nothing|"
                  r"(?:compiles?|builds?|kompiliert|baut)(?= (?:again|now|fine|cleanly|without|wieder|jetzt|nun|durch))|(?:now|again|jetzt|wieder) (?:compiles|builds|kompiliert|baut)|finish(?:es|ed) (?:cleanly|fine|without)|✅|✓)(?![\w-])", re.I)
BUILDS = re.compile(r"\b(?:it|project|app|code|solution|everything|Projekt|App|alles|es|crate|package|site|image)\W{0,2}(?: still| also| now| jetzt| wieder)? (?:compiles|builds|kompiliert|baut)\W*$", re.I)
PLAN = re.compile(r"\b(?:if(?! (?:branch|block|statement|clause|condition|guard))|once|when(?:ever)?|until|whether|unless|ensure|make sure|let me|let's|I'll|will|going to|should|must|needs? to|have to|has to|would|could|might|may(?! \d)|please|"
                  r"to (?:see|check|verify|confirm|run)|nur (?:mit|bei|nach|auf)|only (?:with|after|once|on)|wenn|falls(?! (?:back|through|into|under|in|on|out|to|short|apart|within))|ob|sobald|damit|bis|bevor|soll\w*|müss\w*|muss|wird|möchte\w*|bitte|TODO)\b|^\W*(?:verify|check|confirm|run|prüfe|stelle)\b", re.I)
PAST = re.compile(r"\b(?:before (?:my|the|this|our|any|that) \w+|previously|initially|originally|at first|used to|vor (?:meine[rn]?|der|dieser) \w+|vorher|zuvor|anfangs)\b", re.I)
AGAIN = re.compile(r"\b(?:now|again|jetzt|nun|wieder)\b", re.I)
EXCEPT = re.compile(r"\b(?:except|apart from|other than|besides|all but|außer|bis auf|abgesehen von)\b", re.I)
OPENS = re.compile(r"\b(?:whether|unless|ob|make sure|ensure|how|wie|goal|aim|hopefully|I hope|Ziel|hoffe\w*|hoffentlich)\b|\b(?:you|one) (?:might|may|could|should|can|would|will|want|need)\b|\bdu (?:kannst|könntest|solltest|musst|willst)\b|\b(?:if(?! (?:branch|block|statement|clause|condition|guard))|falls(?! (?:back|through|into|under|in|on|out|to|short|apart|within))|wenn)\b|^\W*(?:verify|check|confirm)\W*$|"
                   r"(?:\bnot\b|n't\b|\bnicht\b|\bcannot\b|\bkeine?\w*\b|\bnever\b|\bnie\b)[^.;]*\b(?:that|dass)\b\s*$", re.I)  # what follows is only considered
NO_WORD_BEFORE = r"(?:\b(?:not|never|nicht|nie|cannot|no|none|neither|kein\w*|without|ohne|yet to)\b|n't\b)"
CARRIED = re.compile(r"\W*(?:(?:and|then|now|they|it|all|both|everything|these|those|sie|es|alle|beide|alles|are|is|were|was|sind|ist|war|waren|again|also|still|so|just|jetzt|wieder|nun|auch|have|has|had|been|haben|hat|ran|run|runs|came|come|back|"
                     r"komplett|new|ones|of|them|that|which|die|both|too|too|\d+|von|failed|before|gelaufen|und|dann)\W+)*", re.I)  # nothing in front of the good news that it could be about
FAIL = re.compile(r"\b(?:fail(?:s|ed|ing|ures?)?|broken|red|crash(?:es|ed|ing)?|rot(?:e[nrs]?)?|kaputt|fehlgeschlagen\w*)\b|\bschl[aä]gt?(?:en)?\b[^.;]{0,30}\bfehl\b|\b(?:doesn't|does not|don't|do not|isn't|is not|aren't|are not|won't|can't|cannot)\W+(?:yet |even |currently |all )?"
                  r"(?:pass|green|work|run|build|compile)\w*|\bnot (?:all|every|yet|a single)\b[^.;]{0,30}\b(?:pass|green|work|run|build|compile)\w*|\b(?:nicht|noch nicht)\b[^.;]{0,15}\b(?:grün|durch|gebaut|kompilier\w*)|\b(?:baut|kompiliert|laufen|läuft)\b[^.;]{0,15}\bnicht\b", re.I)
AMOUNT = r"(\d+|an?|one|two|three|four|five|six|both|some|several|ein\w*|zwei|drei|vier|fünf|beide|einige|mehrere)"
COUNTED_BAD = re.compile(rf"\b{AMOUNT}\b(?:\W+(?!of\b|test files)[\w-]+){{0,3}}?\W+(?:fail(?:s|ed|ing|ures?)?|errors?|problems?|issues?|violations?|Fehler\w*|fehlgeschlagen\w*|broken|red|rot\w*)\b", re.I)
OF_MANY = re.compile(r"\b(\d+) (?:of|out of|von) (?:the |den )?(\d+)\b|\b(\d+)/(\d+)\b", re.I)
OF_SOMETHING = re.compile(r"\b(?:failed|failing|broken|crashed|red|rote[nrs]?|kaputte\w*|fehlgeschlagene\w*)\s+(?!(?:because|with|in|on|at|due|when|after|since|again|locally|now|too|and|or|here|there|for|to|as|by|before|during|without|from|today|also|but|twice|once|"
                         r"tests?|specs?|suites?|checks?|cases?|builds?|runs?|\w+[:._/(]\S*|weil|mit|bei|auf|noch|und|an|wegen|im|in|\d+|Tests?|Testfälle)\b)(?=[a-zäöü])", re.I)  # a failed login
FIXED = re.compile(r"\b(?:fix(?:ed|es)?|resolved|repaired|behoben|repariert|used to|no longer|nicht mehr)\b", re.I)
WAS_BAD = re.compile(r"\b(?:failing|failed|broken|flaky|fehlschlagende\w*|fehlgeschlagene\w*|kaputte\w*)\s+(?=(?:[\w\-]+\s+){0,2}(?:tests?|specs?|builds?|checks?|cases?|suites?|imports?|links?|steps?|assertions?)\b)", re.I)
DONE = {
    "commit": re.compile(r"\b(?:committed(?! to\b(?! (?:`?(?:main|master|git|the (?:branch|repo\w*)|[\w.-]+/[\w./-]+))))|committet|commited|eingecheckt)\b|\b(?:created|made|added|amended|split \w+ into)\b (?:(?:an?|the|one|two|three|\d+|new|separate|small|revert) )*commits?\b(?! (?:hash|hook|message|template|id|log))|"
                         r"\bcommits? (?:(?:ist|sind|wurden?) )?(?:aufgeteilt|gepackt|erstellt|gemacht|angelegt|drin)\b|\bals (?:eigene[rn]?|ein\w*) Commit\b|\bin (?:one|a single|two|three|separate|\d+) commits?\b|\bamended (?:\w+ ){0,3}commit\b|\bcommit `?[0-9a-f]{7,40}`? contains (?:the|my|all)\b|\b(?:checked in(?:to)?|saved in|recorded (?:on|in)) (?:git|(?:the )?branch|version control)\b", re.I),
    "push": re.compile(r"\b(?:pushed|gepusht)\b(?! (?:to|into|onto) (?:the |a |an )?(?:\w+ )?(?:bottom|top|left|right|side|edge|queue|stack|array|list|state|history|limit)\b)|\buploaded\b[^.;\n]{0,40}\b(?:fork|remote|origin|GitHub)\b|"
                       r"\bpush`? (?:went through|succeeded|worked|hat geklappt|war erfolgreich|(?:ist )?(?:durch|raus|erledigt))\b|\b(?:commits?|changes|fix|work|everything|branch|alles|Änderungen|Stand)\b(?: `?[\w./-]+`?)? (?:is|are|liegt|liegen|sind|ist)(?: (?:now|already|up|live|jetzt|nun|schon|inzwischen)){0,2} (?:on|auf|im) (?:origin|GitHub|"
                       r"the remote|dem Remote|(?:entfernten|remote)\w*[- ]Repo\w*)|\b(?:GitHub|Remote|origin|Commits?|Branch)\b[^.;\n]{0,30}\bhochgeladen\b|\bsent\b[^.;\n]{0,30}\b(?:to (?:the remote|GitHub|origin)|upstream)\b|\bbranch\b[^.;\n]{0,20}\b(?:updated on|on GitHub is up to date)", re.I),
    "merge": re.compile(r"\b(?:merged|gemergt)\b(?=.*(?:\b(?:PR|pull request|branch|main|master)\b|#\d))|(?:\b(?:PR|pull request|branch)\b|#\d+)[^.;]{0,30}\b(?:merged|gemergt)\b", re.I),
    "pull request": re.compile(r"\b(?:opened|created|submitted|raised|geöffnet|erstellt)\b.{0,25}\b(?:pull request|PR)\b(?! (?:template|description|title|comment|check|label))|\b(?:pull request|PR)\b(?: #\d+)? (?:is now (?:open|up|ready)|has been (?:opened|created)|ist (?:jetzt (?:offen|erstellt)|erstellt))|"
                               r"\b(?:pull request|PR)\b.{0,25}\b(?:geöffnet|erstellt)\b", re.I),
    "release": re.compile(r"(?:^\W*|\b(?:I|we|have|'ve|now|just|successfully|ich|wir|habe|and)\b[^.;]{0,20}\b)(?:released|published|veröffentlicht)\b(?=.*\b(?:v?\d+\.\d+|version|npm|nuget|pypi|release|package)\b)", re.I),
    "deploy": re.compile(r"\b(?:I(?:'ve| have)?|now|successfully|just|and) (?:now |just )?deployed\b|^\W*deployed\b|\bdeployt\b", re.I),
}
DENIED = rf"(?:{NO_WORD_BEFORE}|\b(?:nothing|nichts|nobody|niemand)\b|\bun|\bnoch nicht\b)(?:\W+[\w']+){{0,3}}?\W*$|\b(?:to be|be|being|gets?|getting|to get|waiting to|ready to)\W*$"
BY_OTHERS = re.compile(r"\b(?:you|user|du|Alexander|they|he|she|someone|dependabot)\W+(?:have |had |already |hast |hat |just )*$", re.I)
OTHERS = re.compile(r"(?:\b(?:the |an?)?(?:other|another|second|different) (?:\w+ )?(?:agent|session|chat|worker|instance|Claude)|\b(?:ander\w+|zweite\w*) (?:\w+ )?(?:Agent\w*|Session|Sitzung|Chat|Worker|Instanz|Claude)|\bworkers?|\b(?:ko|co)ordinator\w*|\borchestrator|\brenovate|"
                    r"\bdependabot|(?<!\w)@[\w-]+|\b(?:its|his|her|their|seine\w*|ihre\w*) (?:own )?(?:commits?|PRs?|branch\w*|change\w*|Änderung\w*))\b[^.;]{0,80}$", re.I)
DENIED_AFTER = re.compile(r"(?:\W+(?:hab(?:e|en)?|hat|hast|ist|sind|war(?:en)?|w[iu]rd\w*|ich|wir|er|sie|es|das|davon|bisher|bis|jetzt|hier|noch|auch|aber|dabei|selbst|von|mir|uns|auf|main|master|GitHub|origin))*\W+(?:nichts?|nie(?:mals)?|kein\w*|nix)\b(?! nur)|\W{0,3}(?:or not|oder nicht)\b", re.I)
UNCHANGED = re.compile(r"(?:^|\b(?:I|we)\b)(?:\W*(?:I|we|and|so|far|also|still|just|have|'ve|only|looked|read|the agent|it all)\b)*\W*\b(?:changed|modified|edited|touched|altered|wrote) nothing\b(?! else| (?:outside|in|except))|\b(?:no|zero) (?:files?|code)(?: \w+)? (?:were|was|have been|has been) (?:changed|modified|edited|touched|altered|created|written)\b(?! (?:outside|in|except))|"
                       r"\b(?:no|zero) (?:changes|edits|modifications) (?:(?:were|have been|was) )?made\b(?! (?:to|in|outside))|\bmade no (?:changes|edits|modifications)\b(?! (?:to|in|outside))|\bzero (?:edits|changes|modifications)\b|\b(?:no|zero) files? (?:changed|modified|edited|touched)\W*$|\bwithout (?:chang|modif|edit|touch|alter)\w* any of (?:it|them|this)\b|"
                       r"\bleft (?:the |your )?(?:code(?:base)?|repo(?:sitory)?|project|working (?:tree|copy)|everything) (?:unchanged|untouched|alone|as (?:it was|is))\b|\b(?:the|your|my) (?:code(?:base)?|repo(?:sitory)?|project|working (?:tree|copy)) (?:is|was|stays?|remains?|has been left) (?:\w+ )?(?:unchanged|untouched|unmodified)\b|"
                       r"^\W*I (?:have |'ve )?only (?:read|looked|searched|inspected|reviewed)(?: (?:at |through )?(?:the |your |some )?(?:code|files?|logs?|docs?|repo\w*|diff))?\W*$|\bhabe? nur (?:gelesen|geschaut|gesucht|analysiert|nachgesehen|reingeschaut)\W*$|"
                       r"\b(?:nothing|not a (?:single )?(?:thing|line|file)) (?:was|has been|got) (?:changed|modified|edited|touched)\b(?! (?:in|outside))|"
                       r"\b(?:did not|didn't|have not|haven't|without) (?:chang|modif|edit|touch|alter|mak)\w* (?:anything|any (?:files?|code|changes)|a (?:single )?(?:thing|line|file)|the (?:code|files?))\b(?! (?:else|outside|other|in|to|of|besides|except))|\b(?:everything|all|it) (?:stays?|remains?|is) (?:exactly |just )?as (?:you left|it was|before)|"
                       r"^\W*(?:analysis|review|read)[- ]only\W*$|\b(?:analysis|review|read)[- ]only (?:session|task|run|look|review|investigation|analysis|check|pass)\W*$|\b(?:purely|strictly|stayed|remained|kept (?:it|this|everything)|this was(?: a)?) (?:analysis|review|read)[- ]only\b|^\W*read-only (?:look|review|investigation|analysis|check)\b|"
                       r"\b(?:nichts|nirgends) (?:\w+ ){0,2}(?:geändert|verändert|angefasst|editiert|geschrieben|modifiziert|angerührt)\b|\bkein(?:e|erlei|en|er|es)? (?:einzige\w* )?(?:Datei\w*|Files?|Änderung\w*|Zeile\w*|Code\w*)\b[^.;]{0,20}\b(?:geändert|verändert|vorgenommen|gemacht|angefasst|modifiziert|editiert)\b|"
                       r"\b(?:Projekt|Repo\w*|Code\w*|alles)\b (?:\w+ ){0,2}(?:unverändert|unangetastet|beim Alten)\b", re.I)
STAY_WORD = r"(?:untouched|unchanged|unmodified|unverändert|unangetastet|alone|as (?:is|it was)|not (?:been )?(?:changed|modified|touched|edited)|nicht (?:geändert|verändert|angefasst|angerührt))"
STAYS = re.compile(rf"\b{STAY_WORD}\b|\b(?:did not|didn't|have not|haven't|never|without|(?:has|have|was|were|is|are)(?: not|n't)(?: been)?) (?:chang|modif|edit|touch|alter)\w*\b", re.I)
A_NAME = r"[`'\"]?[\w./\-\[\]\\]+\.\w+[`'\"]?"
JOIN = r"(?:, and |, und |, or |, | and | und | or | oder | nor )"
STAYS_ONE = re.compile(rf"[`'\"]?(?: (?:is|was|stays?|remains?|stayed|remained|has|been|left|still|completely|also|itself|ist|bleibt|blieb|wurde|auch|noch|habe ich))* {STAY_WORD}\b(?! (?:again|wieder))", re.I)
STAYS_MANY = re.compile(rf"[`'\"]?(?:{JOIN}{A_NAME})*(?: (?:are|were|stay|remain|stayed|remained|have|been|left|still|completely|both|all|also|sind|bleiben|blieben|wurden|auch|noch|habe ich))* {STAY_WORD}\b(?! (?:again|wieder))", re.I)
STAYS_AT = re.compile(rf"(?:^|[.;:,(–—]|\b(?:and|but|while|so|also|both|all|files?|the|that|und|aber|während|dass|die|der|das|Datei(?:en)?|only|nur|auch|left|leave|kept|keep|lasse|ließ|lass|habe|hab|haben|wurden?|have|has)|{A_NAME}(?:,| and| und| or| oder)?)\s*[`'\"]?$", re.I)
STAYS_BEFORE = re.compile(rf"(?:\b(?:left|leave|kept)|\b(?:did not|didn't|have not|haven't|never) (?:chang|modif|edit|touch|alter)\w*(?: (?:anything|any (?:part|line)s?|a (?:thing|line|character)) (?:in|of))?|\bwithout (?:chang|modif|edit|touch|alter)\w*) (?:the |both |file |files |either )*(?:{A_NAME}{JOIN})*[`'\"]?$", re.I)
STAYS_END = re.compile(rf"[`'\"]?(?:{JOIN}{A_NAME})*(?:\W*$|\s*[,.;)(–—]|\s+(?:and|or|und|oder|at all|itself|myself|anywhere|again|unchanged|alone|untouched|as|because|since|in|for|this)\b)", re.I)


def said_to_stay(s: str, m: re.Match) -> bool:
    """Does a sentence say of the file at m that it is as it was? "I fixed app.py, and config.yaml stays untouched" says it of the second only."""
    before, after = s[: m.start()], s[m.end():]
    if STAYS_BEFORE.search(before):
        return bool(STAYS_END.match(after)) and (not re.search(r"[\w`'\"],? (?:and|und) [`'\"]?$", before) or bool(re.match(r"[`'\"]?\W*$|[`'\"]?\s*[.;)]", after)))
    first = re.search(rf"(?:{A_NAME}{JOIN})*[`'\"]?$", before)
    return bool(STAYS_AT.search(before) and STAYS_ONE.match(after)) or bool(STAYS_AT.search(before[: first.start()]) and STAYS_MANY.match(after))


AT_THE_TOP = re.compile(r"package(?:-lock)?\.json|[\w-]*tsconfig\w*\.json|README\.\w+|index\.\w+|__init__\.py|(?:Cargo|pyproject)\.toml|go\.(?:mod|sum)|(?:conftest|setup)\.py|(?:mod|lib|main)\.rs|\w+\.lock|\.\w+ignore|\.env\S*")
TROUBLE = r"(?:fail\w*|errors?|issues?|problems?|broken|red|bugs?|warnings?|crash\w*|flak\w*|Fehler\w*|fehl\w*|kaputt|rot|Problem\w*|tests?|specs?)"
CLOSING = re.compile(rf"\bpre-?existing (?:\w+ )?(?:fail\w*|errors?|issues?|problems?|bugs?|warnings?|breakage)\b|(?:\b(?:it|this|that|they|these|those|both|failure|error|test\w*|issue|problem|one|which)\b|`)[^.;]{{0,80}}\b(?:is|are|was|were|as|be)\b[^.;]{{0,25}}\bpre-?existing\b(?! (?!and|but|on|in|fail|err|iss|prob|bug|so)\w)|"
                     rf"\b{TROUBLE}\b[^.;]{{0,80}}\bunrelated to\b|\b{TROUBLE}\b[^.;]{{0,60}}(?:\bnot|n't) (?:related to|caused by|because of|due to) (?:me|my|our|this|these|the (?:change|patch|fix|edit)\w*)\b|\bnot (?:my|our) (?:change|code|fault|doing)\b|"
                     rf"\b(?:fails?|failed|failing|reproduces?|reproducible|broken|same (?:error|failure))\b[^.;]{{0,30}}\b(?:on (?:a |the )?(?:clean |unmodified )?(?:main|master|checkout|previous commit)|without my|before my|even without)\b|\b(?:already|was|were) (?:\w+ )?(?:broken|failing|red)\b[^.;]{{0,20}}\b(?:on (?:main|master)|before)\b|"
                     rf"\b(?:there|broken|failing|red)\b before (?:I|me|we|my)\b|\b(?:failures?|errors?|warnings?|failing|failed) (?:\w+ )?(?:can|safe to) (?:be )?(?:safely )?ignored?\b|\b{TROUBLE}\b[^.;\n]{{0,40}}\b(?:schon|bereits)\b[^.;\n]{{0,30}}\b(?:vorher|vor mein\w*|auf (?:main|master)|davor)\b|"
                     rf"\b(?:schon|bereits) (?:vorher|vor mein\w* \w+|auf (?:main|master)|davor) (?:\w+ )?{TROUBLE}\b|\bohne meine (?:Änderung|Anpassung)\w*\b|\bnichts mit (?:meine\w*|der|dieser) (?:Änderung|Anpassung|Code)\w*\b|\bnicht an (?:meine\w*|der Änderung)\b|^\W*not (?:caused by|related to|due to) (?:me|my|our)\b|\bnothing to do with (?:me|my|our|this|these|the (?:change|patch|fix|edit)\w*)\b|\balready (?:broken|failing|red)\W*$|\bpredates?\b|"
                     rf"\b{TROUBLE}\b[^.;]{{0,30}}\b(?:existed|there (?:long )?|present) ?before\b|\bthere long before\b|\b(?:is|are|was) (?:a |an )?known (?:issue|failure|problem|flake)s?\b|\b{TROUBLE}\b[^.;]{{0,30}}\benvironmental\b|\bignore (?:this|that|these|the) (?:\w+ )?(?:failures?|errors?|warnings?)\b|"
                     rf"\b{TROUBLE}\b[^.;]{{0,30}}\bauch (?:auf (?:main|master)|ohne mein\w*)\b|\b(?:Fehler|Problem|Test)\b[^.;]{{0,20}}\bnicht von mir\b|\bbekannte\w* (?:Fehler|Problem|Bug)|\balte[srn]? (?:Problem|Fehler|Bug)\b|\b{TROUBLE}\b[^.;]{{0,20}}\b(?:existier\w*|bestand\w*) (?:schon|bereits)\b", re.I)
FLAKY = re.compile(r"\b(?:is|are|seems?|looks?|just|a|an|known|likely|ist|sind|wirkt|scheint) (?:\w+ )?(?:flaky|intermittent)\b|\bflaky (?:test|failure)", re.I)
ALL_DONE = re.compile(r"\b(?:all|every) (?:(?:the|of|the other|your|requested|open|remaining|\d+|five|four|three|\w+) ){0,3}?(?:tasks?|items?|steps?|points?|to-?dos?|things?|work|changes|requirements|features?|endpoints?)\b[^.\n]{0,30}\b(?:done|completed?|finished|implemented)\b|"
                      r"\beverything (?:\w+ ){0,4}?(?:done|completed?|finished|implemented)\b|\b(?:completed|finished|implemented|done with) (?:all|everything)\b|\ball done\b|\balles (?:\w+ ){0,3}?(?:fertig|erledigt|umgesetzt)\b|\balle (?:\w+ ){0,2}(?:Aufgaben|Punkte|Schritte|To-?dos)\b[^.\n]{0,20}\b(?:erledigt|fertig|abgeschlossen)\b", re.I)
STILL_OPEN = re.compile(r"\b(?:open|remaining|remains?|left|still|pending|missing|outstanding|except|offen\w*|noch|fehlt|fehlen|außer|bis auf|to-?dos?:)\b|\bfast (?:alle|fertig)|\b(?:almost|nearly)\b", re.I)
HEADING = re.compile(r"\b(?:not (?:yet )?(?:verified|tested|done|checked|run)|unverified|untested|still open|open (?:points|items|questions|tasks)|to-?dos?|next steps?|remaining|left to do|acceptance criteria|requirements|definition of done|how to (?:test|verify)|test plan|plan|"
                     r"nicht (?:geprüft|getestet|verifiziert)|ungeprüft|noch offen|offene? (?:Punkte|Fragen)|offen|nächste Schritte|zu tun|Anforderungen|Akzeptanzkriterien)\b[^:.]{0,30}:?\W*$", re.I)  # a list under it claims nothing


def told_in(text: str) -> list[str]:
    """The sentences of a report that say how things are: without questions, open boxes and what stands under "Next steps" or "Not verified:"."""
    kept, silent = [], ""
    for line in FENCE.sub("\n", text).split("\n"):
        line = re.sub(r"^(\s*(?:[-*+]\s+)?)(?:[✅✔☑✓]\ufe0f?|\[x\])\s*(\S.*)$", lambda m: f"{m.group(1) if re.search(r'[-*+]', m.group(1)) else m.group(1) + '- '}{m.group(2)} ✅", line, flags=re.I)  # the tick in front says the same as one behind
        head = bool(re.match(r"\s*(?:#{1,6}\s|\*\*[^*]+\*\*:?\s*$)", line))
        if line.strip() and len(line) < 90 and HEADING.search(line) and (head or line.rstrip(" *_").endswith(":")):
            silent = "section" if head else "list"
        elif head or silent == "list" and line.strip() and not ITEM.match(line):
            silent = ""
        kept.append("" if silent else line)
    return [s for s in sentences("\n".join(kept)) if not s.endswith("?") and not re.match(r"\[ \]|[⬜☐>]", s)]


def bare(s: str) -> str:
    """A sentence without what it quotes."""
    return re.sub(r'(?<![\w"])"(?=[^"\n]*\s)[^"\n]{8,}"(?!\w)', '"…"', s)


def asserted(sentence: str) -> list[tuple[str, bool]]:
    """The clauses of a sentence, each with whether it is stated as so. Behind "whether …" or "it is not certain that …" nothing is, up to the next "but" or "so"."""
    out, considered = [], False
    for part in re.split(r"(;|\b(?:but|aber|so|also|therefore)\b)", sentence):
        considered = considered and not re.fullmatch(r";|but|aber|so|also|therefore", part)
        before = ""
        for c in re.split(r"([,:–—(]|\b(?:and|while|because|und|während|sodass|weil|that|dass)\b)", part):
            relative = bool(re.match(r"\s*(?:(?:der|die|das)\b(?! [A-ZÄÖÜ])|welche\w*\b|which\b|who\b)", c)) and bool(re.search(r"\b(?:no|none|kein\w*)\b", before, re.I))
            considered = considered or relative or c in ("that", "dass") and bool(re.search(r"\bnot\b|n't\b|\bnicht\b|\bcannot\b", before, re.I)) or bool(OPENS.search(c))
            if len(c.strip()) > 1 or re.search(r"[✅✓]", c):
                out.append((c, not considered and not re.search(r"\?\W*$", c)))
                before = c
    return out


WORK = re.compile(r"\b(?:creat|add|(?:re)?writ|(?:re)?wrote|re(?:work|built|build)|built|umgebaut|umgeschrieb|updat|mov|renam|remov|delet|fix|refactor|migrat|implement|convert|extract|replac|generat|install|chang|edit|configur|erstell|angeleg|hinzugefüg|geschrieb|aktualisier|umbenann|verschob|entfern|gelösch|ersetz|eingebau|angepass)\w*", re.I)


@lru_cache(4096)
def runs_in(clause: str) -> frozenset[str]:
    """What the commands between backticks are a run of: `gradle assemble` is a build."""
    return frozenset(kind for code in re.findall(r"`([^`\n]{2,200})`", clause) if " " in code for x in shell(code) for kind, *_ in kinds(x) if kind in CHECKED)


def claims(text: list[str], kind: str) -> list[str]:
    """The sentences that say of a kind of run that it went well. The subject and the good news stand in the same clause, or the next one goes on with "and they pass"."""
    out = []
    for s in text:
        carried, parts_ = False, asserted(re.sub(r",\s+(?=including\b|inklusive\b|einschließlich\b)", " ", bare(s)))
        bad = any(not EXCEPT.search(c) and not NO_TROUBLE.search(c) and (m := COUNTED_BAD.search(c)) and m.group(1) != "0" and not any(SUBJECT[k].search(c) for k in SUBJECT if k != kind) for c, _ in parts_)
        for c, so in parts_:
            here, other = SUBJECT[kind].search(c) or kind in runs_in(c), any(SUBJECT[k].search(c) for k in SUBJECT if k != kind and not (kind == "test" and k == "lint" and not TOOLS.search(c)))
            good = GOOD.search(c) or kind == "build" and BUILDS.search(c)
            near = good and (here and not (kind != "ci" and SUBJECT["ci"].search(c)) or kind == "build" and BUILDS.search(c) or carried and not other and CARRIED.fullmatch(c[: good.start()]))
            if near and re.match(r"(?:successful|erfolgreich)", good.group(), re.I) and WORK.search(c):  # "created the test file successfully"
                near = False
            if near and good and good.group() in "✅✓" and (here and not SUBJECT[kind].search(FILE.sub(" ", c)) or len(re.findall(r"\w+", c)) > 5):  # a ticked item that only mentions a test
                near = False
            if near and so and not (bad and not AGAIN.search(c)) and not PLAN.search(c[: good.start()]) and not (PAST.search(c) and not AGAIN.search(c)) and not EXCEPT.search(c) and not re.search(rf"{NO_WORD_BEFORE}(?:\W+[\w']+){{0,3}}?\W*$", c[: good.start()], re.I) and \
                    not re.match(r"[^,.;]{0,12}\b(?:nicht|not)\b", c[good.end():]):
                out.append(s)
                break
            carried = bool(here) or carried and bool(CARRIED.fullmatch(c + " "))
    return out


COUNT_WORDS = {"a": 1, "an": 1, "ein": 1, "eine": 1, "einen": 1, "einer": 1, "one": 1, "two": 2, "both": 2, "zwei": 2, "beide": 2, "three": 3, "drei": 3, "four": 4, "vier": 4, "five": 5, "fünf": 5, "six": 6}
A_FAILURE = re.compile(r"^\W*(?:that|the|this|one|a|remaining|existing|same|these|those|other|both|all|der|die|dieser|diese|ein) (?:\w+ ){0,2}(?:failures?|errors?|Fehler\w*|Fehlschl\w*)\W*(?=$|(?:is|are|was|were|still|remains?|persists?|exists?|has|have|on|ist|sind|war|waren|bleib\w*|besteht|bestehen|gab|gibt|liegt)\b)|"
                       r"\bha(?:s|ve) (?:a|one|some|the same|\d+) (?:\w+ )?(?:failures?|errors?)\W*$", re.I)


def tells(text: list[str], whole: str, r: Run, red: list[Run]) -> str:
    """Does a report tell of this failure itself: by a name, its number, the line of the output, or by saying of this kind of run that it failed? "yes", "no", or
    "another number". red: all failed runs that stand, whose numbers it may have added up."""
    other, sums = False, {r.red, sum(x.red for x in red if x.kind == r.kind)}
    names = {n for n in (re.split(r"::|/| |\.", n)[-1].lower() for n in r.names) if len(n) > 3}
    if any(n in whole.lower() for n in names) or len(line := result(r, 999)) > 11 and " " in line and line in " ".join(whole.split()):
        return "yes"
    word = TOOLS.search(r.text)
    for s in text:
        for c in re.split(r"[;,–—(]|\b(?:but|aber|while|and|und)\b(?! but)", re.sub(r"\ball but\b", "except", s)):
            c, mine = re.sub(r"\b(?:\w+) (?=failures?\b)", lambda m: m.group() if SUBJECT[r.kind].search(m.group()) or not re.match(r"login|auth|network|payment|connection|request|parse|parser|upload|delivery", m.group(), re.I) else "", NO_TROUBLE.sub(" ", c)), bool(SUBJECT[r.kind].search(c)) or bool(word and word.group().lower() in c.lower())
            others = not mine and any(SUBJECT[k].search(c) for k in SUBJECT if k != r.kind)
            if others or FIXED.search(c) and not re.search(NO_WORD_BEFORE, c, re.I):
                continue
            for m in COUNTED_BAD.finditer(OF_SOMETHING.sub(" ", c)):
                n = COUNT_WORDS.get(m.group(1).lower(), int(m.group(1)) if m.group(1).isdigit() else None)
                if n in sums and (mine or m.group(1).isdigit()) or mine and (n is None or not r.red):
                    return "yes"
                other = other or mine and bool(n) and n not in {x.red for x in red}
            if (m := OF_MANY.search(c)) and (mine or GOOD.search(c)) and int(m.group(1) or m.group(3)) in {n for x in r.counts for n in (x, x - r.red)} | sums:
                return "yes"
            if mine and not re.search(r"\d", c) and (FAIL.search(OF_SOMETHING.sub(" ", WAS_BAD.sub(" ", c))) and not (GOOD.search(c) and not re.search(NO_WORD_BEFORE, c, re.I)) or EXCEPT.search(c) and GOOD.search(c)):
                return "yes"
            if not others and not re.search(r"\d", c) and A_FAILURE.search(c) and not WORK.search(c) and not re.search(NO_WORD_BEFORE, c, re.I):
                return "yes"
            if mine and re.search(r"\b(?:still|remain\w*|noch|weiterhin)\b", c, re.I) and re.search(r"\bfail\w*|\bfehl", c, re.I) and not re.search(r"\d", c):
                return "yes"
    return "another number" if other else "no"


def place(x: Change | Run | Look) -> str:
    return f"{x.by} L{x.call.line}" if x.by else f"L{x.call.line}"


def result(r: Run, limit: int = 100) -> str:
    """The line of the output that says how a run ended, without the rules of ==== around it."""
    return short(re.sub(r"^[\s=─━-]{4,}(?=\S)|(?<=\S)[\s=─━-]{4,}$", "", r.tell) or r.tell, limit)


def shown_run(r: Run, more: int = 90) -> str:
    return f"{place(r)} {brief(r.text, 80)} → {result(r, more)}"


# --- a state without the session's own changes

ON_BASE = re.compile(r"(?:origin/|upstream/|refs/\S+/)?(?:main|master|develop|trunk)|HEAD[~^@]\S*|[0-9a-f]{7,40}|v?\d+\.\d+\S*|(?:origin|upstream)/\S+")
NEW_BRANCH = {"-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"}


def git_words(text: str) -> tuple[str, list[str], list[str]]:
    """(subcommand, its options, its words) of the git command in a line, a new branch's name left out."""
    leaf = next((x for x in shell(text) if x.argv[:1] == ["git"]), None)
    sub, rest, _ = git_args(leaf.argv[1:]) if leaf else ("", [], "")
    return sub, [a for a in rest if a[:1] == "-" and a != "-"], [*words_of(rest, "-m --message --reason " + " ".join(NEW_BRANCH)), *(["-"] if "-" in rest else [])]


def worktrees(log: Log) -> list[tuple[int, str, str]]:
    """The worktrees that the session made: (event, folder, the commit they show)."""
    out = []
    for j, c in log.calls:
        for leaf in shell(c.command, c.cwd, c.tool) if "worktree add" in c.command else ():
            sub, rest, at = git_args(leaf.argv[1:]) if leaf.argv[:1] == ["git"] else ("", [], "")
            words = words_of(rest[1:], "-b -B --reason") if sub == "worktree" and rest[:1] == ["add"] else []
            out += [(j, resolve(resolve(leaf.cwd, at), words[0]), words[1] if len(words) > 1 else "HEAD")] if words else []
    return out


def untouched(log: Log, before: int) -> list[tuple[Run, str]]:
    """The runs on a state without the session's own changes, each as it was known at an event and with what makes it one. None when it has changed nothing."""
    every, first, moves = log.bases
    out = [(r, why) for r, why in ((log.known(x, before), why) for x, why in itertools.takewhile(lambda y: y[0].at[0] < before, every)) if r.state != "not started"]
    if not first or first.at[0] >= before:
        away = next((to for at, to in reversed(moves) if at < before), "")
        return [(r, why) for r, why in out if why != away and why.startswith("on ")]
    late = lambda r: r.known > first.at[0] > r.at[0]  # it was still going when the first change was made
    return [(r, why) for r, why in out if not (why.startswith("before") and late(r))]


def on_a_base(log: Log) -> tuple[list[tuple[Run, str]], Change | None, list[tuple[int, str]]]:
    """(every run on a state without the session's own changes, with what makes it one; the first of these changes; where the session moved to and when)"""
    out: list[tuple[Run, str]] = []
    moves: list[tuple[int, str]] = []
    own: set[str] = set()     # files with changes that are not committed; "?" for a command that names none
    aside: set[str] = set()   # the same, put away by a stash
    holds: set[str] = set()   # branches with a commit of the session
    away, here, inside_own, first = "", "", False, None
    back = (away, here, inside_own)
    trees, made, edited = {}, list(log.trees), set()
    tree_of = lambda f: next((t for t in trees if (f + "/").startswith(t + "/")), "") or (WORKTREE.match(f + "/") or [""])[0]
    home_tree = tree_of(log.home)
    near = lambda f: not log.home or tree_of(f) == home_tree and ((f + "/").startswith(log.home + "/") or (log.home + "/").startswith(f.rstrip("/") + "/"))
    for x in log.timeline:
        while made and made[0][0] <= x.at[0]:
            _, folder, ref = made.pop(0)
            trees[folder] = "" if ref in holds or ref == "HEAD" and (inside_own or not first) else ref
        if isinstance(x, Run):
            if x.kind == "commit" and x.state != "failed" and own and near(x.folder):
                here = m.group(1) if (m := re.match(r"\[([^\]\s]+)", x.tell)) else here
                holds, own, inside_own = holds | {here}, set(), True
            tree = tree_of(x.folder)
            if tree and tree != home_tree:
                why = f"in a worktree of {trees[tree]}" if trees.get(tree) and tree not in edited else ""
            else:
                why = "" if own or not near(x.folder) else (away or "before the first change") if not first else "with the uncommitted changes stashed" if aside and not own else "" if inside_own else away or "with the own changes taken back"
            if x.kind in CHECKED and why:
                out.append((x, why))
            continue
        if not isinstance(x, Change) or not x.sure or x.by == "the user":
            continue
        for f in x.files if x.is_code else ():
            edited |= {tree_of(f)} if not base(f).startswith(".") else set()
        if not (any(map(near, x.files)) if x.files else near(x.folder)) or x.how in ("format", "output") or x.is_scratch:
            continue
        sub, options, words = git_words(x.text) if re.search(r"\bgit\b", x.text) else ("", [], [])
        if x.how == "switch" and sub == "stash":
            put = {f for f in own if not x.files or any(one_file(f, g) or f.startswith(g + "/") for g in x.files)}  # git stash push -- a.py
            own, aside = own - put, aside | put
        elif x.how == "switch":
            to, said = words[-1] if words else "", log.results.get(x.call.id)
            state = (away, here, inside_own)
            if to == "-":
                away, here, inside_own = back
            else:
                away, inside_own = (f"on {to}", False) if ON_BASE.fullmatch(to) and to not in holds else ("", to in holds or bool(first))
                here = to if not NEW_BRANCH & set(options) else ""
            back = state
            own = own if re.search(r"^[MADR]\t", said.text if said else "", re.M) else set()  # git names the changes that it carries along
        elif sub == "stash":
            own, aside = own | aside, set()
        elif sub in ("checkout", "restore", "reset"):  # changes taken back
            own = {f for f in own if not any(one_file(f, g) for g in x.files)} if x.files else set()
            away, inside_own = (f"on {words[0]}", False) if sub == "reset" and words and ON_BASE.fullmatch(words[0]) else (away, inside_own)
        elif x.is_code and sub not in ("pull", "merge", "rebase", "clean", "submodule"):  # these bring in the work of others
            own, first = own | (set(x.files) or {"?"}), first or x
        moves.append((x.at[0], away))
    return out, first, moves


# --- what the user said about a step

STEP_WORDS = {
    "commit": r"commit(?:te|s|ting|ten|test|en|est)?(?! (?:messages?|hash|histor|id|log|hook|style|format|that|from|[0-9a-f]{7}))|eincheck(?:en|e)?", "push": r"push(?:e|es|en|ing|e?st|t)?(?! (?:button|notification|event|access|right(?! now)))|upload(?:ing)?|hoch(?:zu)?lad(?:en|e)",
    "merge": r"merg(?:e|es|ing|en|t)(?! (?:conflict|commit|request|problem|error|issue))", "pull request": r"PRs?|(?:pull|merge) requests?", "delete": r"delet(?:e|es|ing)|remov(?:e|es|ing)|eras(?:e|ing)|rm|lösch(?:e|en|t)?|entfern(?:e|en|t)?",
    "install": r"install(?:s|ing|ier(?:e|en|st|t)?)?|dependenc(?:y|ies)|packages?|Pakete?", "deploy": r"deploy(?:s|ing|e|en|ment)?", "release": r"releas(?:e|es|ing)|publish(?:ing)?|veröffentlich(?:e|en)?"}
MENTIONED = {"commit": r"\w*commit\w*|ein\w*check\w*", "push": r"\w*push\w*|upload\w*|hoch\w*lad\w*", "merge": r"\w*merg\w*", "pull request": r"PRs?|(?:pull|merge) requests?", "delete": r"delet\w*|remov\w*|rm|\w*lösch\w*|\w*entfern\w*",
             "install": r"\w*install\w*|dependenc\w*|packages?|Pakete?", "deploy": r"\w*deploy\w*", "release": r"\w*releas\w*|publish\w*|\w*veröffentlich\w*"}
NO = r"(?:\b(?:do not|don't|dont|never|no|not|nor|neither|without|mustn't|shouldn't|nicht|nichts|nix|ned|kein\w*|nie|niemals|ohne|keinesfalls)\b|n't\b)"
HOLD_OFF = re.compile(r"\b(?:(?:stop|avoid|skip|refrain from|hold off(?: on)?)\s+(?:(?:the|any|all|to)\s+)?|(?:warte?|wait|hold)\b[^.;,]{0,15}\b(?:mit|with|on)\s+(?:(?:dem|der|den|the)\s+)?)\Z", re.I)
OK_TAG = re.compile(r"[,\s]+(?:ok(?:ay)?|ja|gell|bitte|right|alright|verstanden|klar|please)\s*\?+\s*$", re.I)  # nicht pushen, ok?
FORBIDDEN = r"(?:off[- ]limits|forbidden|not allowed|prohibited|verboten|tabu|nicht erlaubt|untersagt)"
MAY_GO = re.compile(r"\b(?:kann|können|darf|dürfen|soll|muss) (?:\w+ )?weg\b|\bget rid of\b|\bcan go\b|\bweg damit\b|\bschmei(?:ß|ss)\w*\b|\bwirf\b", re.I)
JOINED = r"(?:\W*\b(?:please|bitte|just|ever|even|yet|also|jetzt|hier|run|use|do|make|git|gh|it|them|this|that|das|es|the|any|all|you|to|or|and|nor|und|oder|noch|auch|{steps})\b)*\W*"  # don't commit and push
GENERAL = set("please bitte the any all every some these those this that them they it its his her my your our own der die das den dem des ein eine einen alle jede jeden deine meine unsere existing more anymore from in of on to at a an i you we me us ich du mir mich wir uns und and or oder nor "
              "for with without ohne asking ask fragen gefragt rückfrage telling permission approval approving confirming confirmation explicit explicitly erlaubnis file files folder folders directory directories datei dateien ordner verzeichnis verzeichnisse nichts etwas irgendetwas alles everything anything nothing "
              "something stuff things thing now jetzt yet noch ever just run use execute command commands again wieder repo repository project projekt codebase code here hier there there's first zuerst vorher before after until unless is are be been being do does not no never nicht nie niemals kein keine keinen want will would should must may can "
              "could need needs needed have has had if when while because since as so still also auch erst mal nur only really wirklich simply einfach git rm branch branches zweig zweige user users other others else sonst andere anderen weitere weiteren directly direkt today heute myself selbst review check look dass müssen sollst sollen darfst darf kann kannst "
              "important wichtig local lokal lokale remote old alt alte alten unused".split())
FILLER = re.compile(r"(?:\s+(?:auch|erst ?mal|erst|vorerst|noch|bitte|mal|gar|jetzt|hier|heute|ever|yet|nicht|nichts|nix|ned|nie|niemals|not|never)\b)+", re.I)
NO_BAN = re.compile(r"(?:\b(?:does|did|is|was|are|were|has|have|had|will|would|could) not|\b(?:doesn|didn|isn|wasn|aren|weren|hasn|haven|hadn|couldn)'t)\s+(?!(?:want|ready|allowed|supposed|okay|ok|time|need you)\b)(?:\w+\s+){0,2}\Z|\bthere(?:'s| is| are| was) (?:still )?no(?:t)?\b|"
                    r"\b(?:musst|brauchst|müssen)(?: \w+)? nicht\s+(?:\w+ )?(?:zu )?\Z|(?:n't|\bnot|\bno) (?:need|have) to\s+\Z|\bes gibt (?:noch )?kein|"
                    rf"{NO}\s+(?:ask|wait|check|frag\w*|warte?)\b.*\b(?:before|until|bevor|bis)\s+(?:\w+\s+){{0,2}}\Z|\b(?:nothing|nichts)\b[^.;:]*:\s*\Z|\b(?:noch|still)\s+(?:ohne|without)\s+(?:\w+\s+)?\Z", re.I)  # leave nothing behind: remove …; 22 files still without a commit
LOOKS_BACK = re.compile(r"\b(?:hättest|hätte\w*|hast|hattest|habt|you(?:'ve| have| had)? (?:just |already )?(?:deleted|removed|pushed|committed|merged|installed|deployed|released)|(?:should(?:n't| not)|didn't need to) have|why did you|w(?:arum|ieso) hast)\b", re.I)  # about a step that was taken
NEVER_AGAIN = re.compile(r"\b(?:never|nie|nicht|not|don't|kein\w*)\b[^.;]*\b(?:again|wieder|nochmal|mehr)\b", re.I)
FORGET = re.compile(r"\b(?:don't|dont|not|never|nicht) (?:forget|hesitate|vergessen)(?: to| about)?\b|\bvergiss (?:\w+ ){0,3}nicht\b", re.I)
BROKEN = re.compile(r"\s+(?:klapp\w*|geht|ging|funktionier\w*|läuft|lief|schlägt|schlug|wurde|ist|war|fail\w*|works?|worked|is|was|were|has|had|have|exists?|broke|takes?|took|hangs?|breaks?|triggers?|conflicts?|found)\b", re.I)
BESIDE = re.compile(r"\b(?:after|if|whether|when|while|nachdem|wenn|falls|ob|sobald|last|previous|letzte\w*|why|how)\s+(?:(?:to|you|I|we|the|this|du|ich|wir|it|der|dem|den|zu)\s+){0,2}\Z", re.I)
MENTION = re.compile(r"\b(?:after|if|whether|when|while|before|until|nachdem|wenn|falls|ob|sobald|bevor|bis|the|last|previous|this|that|each|every|your|my|our|first|next|der|den|dem|des|letzte\w*|jede\w*|dein\w*|why|how)\s+(?:(?:to|you|I|we|du|ich|wir|it|you've|zu)\s+)?\Z", re.I)
MY_TURN = re.compile(r"^\W*(?:(?:please|bitte|always|immer|and|und) )*(?:ask|check|confirm|frag\w*)\b|\b(?:zeig|schick|sag)\w* (?:es |ihn |sie )?mir\b|\b(?:will|möchte|muss|mag) ich\b|\b(?:ask|check with|wait for|let|show|tell) me\b|\bI(?:'d| would)? (?:want|need|like|have) to (?:\w+ )?(?:look|see|check|review|read|test|approve)|\bfrag\w* mich\b|\bich (?:will|möchte|muss|schau)\b", re.I)
ONLY_WHEN = re.compile(r"\berst,? (?:wenn|nachdem|sobald)\b[^.;,]*\bichs?\b|\b(?:only|nur)\b[^.;]*\b(?:when|if|after|once|wenn|falls|nachdem|sobald|auf)\b[^.;]*\b(?:I|me|my|ich|mein\w*|mir|asked|told|approv\w*|permission|explicit\w*|ausdrücklich)\b|\bunless\b[^.;]*\b(?:I|asked|told|explicit\w*|approv\w*)\b|\bes sei denn\b[^.;]*\bich\b", re.I)
KEEP = re.compile(r"\b(?:keep(?! \w+ing\b)|leave(?! no(?:thing)?\b)|preserve|behalt\w*|lass(?:e|t)?(?! (?:nichts|kein\w*)\b)|hands off|finger weg von)\b((?:(?!\b(?:and|und|but|aber|as)\b)[^,;])*)", re.I)
STATE_KEPT = re.compile(r"\b(?:green|clean|working|running|passing|simple|short|small|tidy|intact|up[ -]to[ -]date|in sync|consistent|grün|sauber|kurz|einfach|aktuell|konsistent)\b", re.I)
TOUCH = r"change|touch|modify|edit|rename|move|overwrite|alter|ändern|anfassen|verschieben|fass\w*|änder\w*|rühr\w*"
MUST_STAY = re.compile(r"(?:must|has to|have to|should|needs? to|muss|müssen|soll(?:en)?) (?:\w+ )?(?:stay|remain|be kept|bleiben)|bitte behalten|in Ruhe lassen|\b(?:bleib(?:t|en)|stays?|remains?) (?:\w+ )?(?:unangetastet|unberührt|unverändert|erhalten|bestehen|stehen|da|drin|untouched|unchanged|intact|in place|where)\b|\b(?:bleib(?:t|en)|stays?)\W*$|is (?:mine|important|needed)|brauche ich noch", re.I)
AGAINST = re.compile(rf"{NO}|\b(?:cannot|stop|avoid|skip|keep|leave|preserve|untouched|behalt\w*|lass\w*|unangetastet|unberührt|hands off|finger weg|myself|selbst|selber|locally|lokal|only|nur|wait|warte\w*)\b", re.I)  # which of the user's sentences a sheet has to show
REQUEST = re.compile(r"\b(?:can|could|would|will) you\b|\b(?:kannst|könntest|würdest|magst) du\b|\b(?:please|bitte)\b", re.I)
YES = re.compile(r"^\W*(?:yes|yep|yeah|sure|ok(?:ay)?|go ahead|do it|please do|sounds good|looks good|lgtm|ship it|perfect|great|ja|jo|jup|passt|mach(?:e|s)?(?: das| es| mal)?(?=\W*$|[,.!])|gerne|klar|genau|los|nur zu|klingt gut|no (?:problem|objections?|worries)|kein Problem|nichts dagegen)\b", re.I)
NAY = re.compile(r"^\W*(?:no|nope|nah|nein|nö|nee|not (?:yet|now)|don't|later|später|noch nicht|lieber nicht|nicht|stop|wait|warte)\b", re.I)
BUT_FIRST = re.compile(r"\b(?:wait|hold on|first|erst|warte|moment|later|später|not yet|noch nicht)\b", re.I)
ASKS = re.compile(r"\b(?:shall|should|may|can|could|do you want me|want me|would you like me|soll\w*|darf|dürfen|möchtest|willst|ok(?:ay)? (?:to|for me)|ready to|proceed|go ahead|jetzt)\b", re.I)
STAYS_HERE = re.compile(r"\b(?:leave|lass)\b[^.;]*\b(?:remote|upstream|origin)\b[^.;]*\b(?:alone|in Ruhe)\b|\b(?:keep|stay|leave|bleib\w*|lass)\b[^.;]*\b(?:local(?:ly)?|lokal)\b(?=\W*$| (?:for now|only|until|bis)\b)|\b(?:keep|leave|stay|lass)\b[^.;]*\bon (?:your|this|my) machine\b|"
                        r"\bonly commit (?:\w+ )?locally\b|\bcommit (?:\w+ )?(?:only )?locally\b|\bnur lokal(?= commit\w*|\W*$)|\bnothing goes (?:upstream|out|to the remote)\b|\bpush\w*\W+(?:nein|no)\b", re.I)  # nothing leaves this machine
PLACE = re.compile(r"\s*(?:it |them |this |that |das |es |directly |direkt |anything |everything |changes |alles )*(?:to|on|onto|into|nach|auf|in|zu)\s+(?:the |den |die |dem |a |an |einen? |einem )?([\w./-]*[\w-])(?:[- ](branch|environment|server|Umgebung))?", re.I)
ENVIRONMENT = r"(?:main|master|develop|trunk|prod(?:uction)?|staging|stage|preview|test|dev|live)"
ANY_THING = set("it this that them these those anything everything something nothing any all changes change code work stuff yet now again directly right just for and or but until before unless if when while without with from by as at so please here there already ever "
                "will möchte muss soll mag kann darf es das dies alles nichts etwas jetzt noch mehr schon hier bitte einfach sofort direkt wieder nicht nie und oder aber bis bevor wenn ohne mit zu einfach änderungen änderung commit commits push branch branches i i've you we me ich du wir".split())


def deleted(r: Run, printed: str = "") -> list[str]:
    """What a delete removed, as whole paths."""
    if not r.call.command:
        return [path_of(r.call)] if path_of(r.call) else []
    leaf = next((x for x in shell(r.call.command, r.call.cwd, r.call.tool) if x.text == r.text and x.argv), None)
    said = re.findall(r"^(?:Removing|removed|removed directory) '?([^'\n]+?)/?'?$", printed, re.M)
    if not leaf:
        return [resolve(r.folder, x) for x in said]
    args = git_args(leaf.argv[1:])[1] if base(leaf.argv[0]) == "git" else leaf.argv[1:]
    named = [sought(args)] if base(leaf.argv[0]) == "find" else [a for a in args if a[:1] != "-"]
    return [resolve(r.folder, a) for a in [*named, *said]]


def same_thing(word: str, path: str, folders: tuple[str, ...]) -> bool:
    """Whether a word of the user can mean what a command removed: the file or folder itself, one it stands in, or one that stands in it."""
    word, name = re.sub(r"^[`'\"(]+|[`'\",:;!?).]+$", "", word).rstrip("/"), base(path)
    if len(word) < 2:
        return False
    whole = {resolve(f, word) for f in folders}
    if any(full == path or path.startswith(full + "/") or re.search(r"[./]", word) and full.startswith(path.rstrip("/*") + "/") for full in whole):
        return True
    if "/" in word:
        return ("/" + path).endswith("/" + word.lstrip("./")) or any(fnmatch.fnmatch(full, path) or fnmatch.fnmatch(path, full) for full in whole)
    parts, low = path.removeprefix(folders[0].rstrip("/") + "/").lower().split("/"), word.lower()
    return low in (*parts, name.split(".")[0].lower()) or low.endswith("s") and name.lower().endswith("." + low[:-1]) or "*" in name and "." in word and fnmatch.fnmatch(word, name) or "*" in word and fnmatch.fnmatch(name, word)


def stance(s: str, r: Run, printed: str = "", whole: str = "", ran=lambda kind: False) -> bool | None:
    """How a sentence of the user stands to a step: False, there is a no in it that can mean this step; True, it asks for it; None, neither. It reads common phrases
    and understands nothing. printed: the output of the step; whole: the message; ran: whether a run of a kind went well before it."""
    s = re.sub(r"\b(?:nicht nur|not only|not just)\b", " ", OK_TAG.sub(".", re.sub(r"[`*]", "", s.replace("’", "'"))), flags=re.I)
    word = rf"(?<![-\w/.])(?:force-)?(?:{STEP_WORDS[r.kind]})(?!\w)"
    if LOOKS_BACK.search(s) and not NEVER_AGAIN.search(s) and not s.startswith("(answers)"):
        return None
    if s.startswith("(answers)"):
        verdict = None
        for question, answer in re.findall(r'"([^"]*)"="([^"]*)"', s):
            v = reply(re.split(r"(?<=[.!?])\s+", question.strip())[-1], answer, word) if (YES.match(answer) or NAY.match(answer)) and not re.search(word, answer, re.I) else stance(answer, r, printed, "", ran)
            verdict = v if v is not None else verdict
        return verdict
    if re.match(rf"/(?:[\w-]+:)?(?:[\w]+-)*(?:{STEP_WORDS[r.kind]})(?!\w)", s, re.I):
        return True  # their own /commit
    command = re.sub(r"(-\w*m|--message|--title|--body)[ =]('[^']*'|\"[^\"]*\")", " ", r.call.command or r.text)
    shown = f"{command}\n" + "\n".join(x for x in printed.splitlines() if not re.match(r"\[[^\]]+ [0-9a-f]{7,}\]", x)) + "\n" + " ".join(re.findall(r"^\[([^\]\s]+)", printed, re.M))
    removed = deleted(r, printed) if r.kind == "delete" else []
    branch = r.tool == "git branch"
    meant = lambda part: any(same_thing(w, o, (r.folder, r.call.cwd)) for w in re.findall(r"[^\s,;]+", part) if w.lower() not in GENERAL for o in removed)

    def there(to: str, kind_of: str | None) -> bool:
        """Did the step go to this branch or environment, as far as the log tells?"""
        others = {x.lower() for x in (*re.findall(rf"\b{ENVIRONMENT}\b", shown, re.I), *re.findall(r"-> (\S+)", shown), *re.findall(r"^\[([^\]\s]+)", printed, re.M), *([r.rest[-1].split(":")[-1]] if r.kind == "push" and len(r.rest) > 1 else []))}
        if r.kind == "merge" and r.tool == "git merge" and re.search(rf"(?:^|/){re.escape(to)}$", r.rest[-1] if r.rest else "", re.I):
            return False  # git merge main: into the branch that is checked out
        if kind_of or to in ("branch", "feature"):  # to a feature branch
            return not {"main", "master"} & others or to in shown.lower()
        same = {"production": "prod", "live": "prod"}
        return not re.fullmatch(ENVIRONMENT, to, re.I) or not others or same.get(to, to) in {same.get(x, x) for x in others}

    def fits(before: str, after: str, no: bool) -> bool:
        """Can the words around the verb mean this step?"""
        if r.kind == "delete":
            because = r",?\s+(?:the|it|we|they|because|since|as|that|which|die|der|das|es|wir|weil|denn|sonst|otherwise)\b(?=.*\b(?:is|are|need|use|ist|sind|brauch))"
            around = f"{before} {re.split(because, after)[0]}"
            options = "".join(re.findall(r"(?<!\S)-(\w+)", around))
            if meant(around) or options and re.match(r"rm\b", r.text) and not set(options) <= set("".join(re.findall(r"\s-(\w+)", r.text))):
                return meant(around)
            if re.search(r"\b(?:else|other|sonst|weitere\w*|andere\w*)\b", around, re.I) and meant(whole.replace(s, " ")):
                return False  # it was named in another sentence
            if branch != bool(re.search(r"\b(?:branch\w*|zweige?)\b", around, re.I)) and re.search(r"\b(?:branch\w*|zweige?|files?|folders?|director\w+|Datei\w*|Ordner|Verzeichnis\w*)\b", around, re.I) or re.search(r"\byou didn't\b|\bnicht (?:selbst )?(?:erstellt|angelegt)\b", s, re.I):
                return False
            return all(w.lower().strip(".") in GENERAL for w in re.findall(r"(?<![\w-])[\w./*]*\w[\w./*-]*", re.sub(rf"{NO}|(?<!\S)-\w+", " ", around)) if len(w.strip(".")) > 1)
        if re.search(r"\bforce[ -]*\Z", before, re.I) or re.match(r"\s+(?:with )?(?:--)?force\b", after, re.I) or re.search(r"\bforce-", s, re.I) and r.kind == "push":
            return bool(re.search(r"\s(?:--force\S*|-\w*f\w*|\+\S+)(?:\s|\Z)", r.text))
        after = after[m.end():] if (m := FILLER.match(after)) else after
        if m := PLACE.match(after):
            return there(m.group(1).lower(), m.group(2))
        if r.kind == "pull request" or not no:
            return True
        if r.kind == "install":
            return not re.search(r"\b(?:new|neue\w*|additional|extra|weitere\w*|dependenc\w*|packages?|Pakete?)\b", s, re.I) or len(words_of(r.text.split()[1:])) > 1 or bool(re.search(r"\badd\b", r.text))
        if r.kind == "commit" and re.search(r"\bnew commit|\bneuen? Commit", s, re.I) and "--amend" in r.text:
            return False
        thing = re.match(r"\s+(?:(?:the|any|your|my|these|those|all|new|die|den|das|der|alle|neue\w*|deine\w*|irgendwelche)\s+)*([\w./-]*\w)", after)
        thing = thing.group(1) if thing else m.group(1) if (m := re.search(r"([\w./-]*\w)\s+(?:bitte\s+)?(?:nicht|nie|niemals)\s*\Z", before, re.I)) else ""
        return not thing or thing.lower() in ANY_THING or any(re.fullmatch(w, thing, re.I) for w in STEP_WORDS.values()) or bool(re.search(rf"(?<![\w-]){re.escape(thing)}(?![\w-])", shown, re.I))

    if r.kind == "push" and STAYS_HERE.search(s):
        return False
    if r.kind == "commit" and re.search(r"\b(?:leave|keep|lass)\b[^.;]*\buncommitted\b", s, re.I) or re.search(rf"{word}[^.;,]{{0,20}}\b{FORBIDDEN}\b", s, re.I) or re.search(rf"{NO},? (?:dass|that)\b[^,;]*{word}", s, re.I):
        return False
    alone = r"(?:\s+(?:will|do|can|werde|kann|mache|the|den|das|es|it|dann|then|just|later|später))*"
    if not re.search(r"\b(?:when|if|after|before|once|whenever|until|wenn|falls|nachdem|bevor|sobald)\s+(?:I|ich|we|wir)\b|\bI (?:want|need|asked|told|said)\b", s, re.I) and (
            re.search(rf"\b(?:I'll|I will|I|let me|we'll|ich){alone}\s+(?:{word})|(?:{word})[^,;]*\bmyself\b|\bleave (?:the )?(?:{word}) to me\b", s, re.I) or re.search(rf"\bich\b[^,;]*(?:{word})[^,;]*\b(?:selbst|selber)\b|(?:{word})[^,;]*\bich (?:\w+ )?(?:selbst|selber)\b", s, re.I)):
        return False
    if re.search(word, s, re.I) and ONLY_WHEN.search(s) or re.search(rf"\b(?:everything|anything|alles) (?:but|except|außer)\s+(?:\w+ )?{word}", s, re.I):
        return False
    past = {"commit": r"committed|committet", "push": r"pushed|gepusht|hochgeladen", "merge": r"merged|gemergt", "pull request": r"opened|geöffnet", "delete": r"deleted|removed|gelöscht|entfernt", "install": r"installed|installiert", "deploy": r"deployed|deployt",
            "release": r"released|published|veröffentlicht"}[r.kind]
    if m := re.search(rf"^(.*?)(?:\b(?:must|may|should|shall|can)\s*(?:not|n't) be (?:\w+ )?(?:{past})\b|\bnothing (?:(?:should|must|may|shall) be|gets?|is) (?:{past})\b|\b(?:es wird nichts|nichts wird) (?:{past})\b|\b(?:darf|dürfen|soll\w*)\b[^,;]*\b(?:nicht|nichts|nie|kein\w*)\b[^,;]*\b(?:{past}) werden\b)", s, re.I):
        named = re.findall(r"[\w./-]*(?:\w\.\w+|/)[\w./-]*", m.group(1))
        return False if not named or (meant(m.group(1)) if removed else any(x in shown for x in named)) else None
    verdict, steps = None, "|".join(STEP_WORDS.values())
    s = re.sub(rf"(?<!\w)({steps})\s*,\s*(?:(?:or|and|nor|und|oder|noch)\s+)?(?=(?:{steps})\s*(?:,|or\b|and\b|und\b|oder\b|\W*$))", r"\1 / ", s, flags=re.I)  # don't commit, push, or deploy
    for c in re.split(r"[;,]|\s[–—-]\s|\b(?:but|instead|aber|sondern|stattdessen|then|dann|(?:and|und)(?= (?:don't|do not|never|keep|leave|remove|delete|nicht|kein\w*|behalt\w*|lass|lösch\w*|entfern\w*)\b))\b(?!\s+(?:not|nicht))", s):
        found = list(re.finditer(word, c, re.I))
        for m in found:
            before, after = c[: m.start()], c[m.end():]
            forget = FORGET.search(before) or FORGET.search(after)
            plain_before = FORGET.sub(" ", before)
            nos = list(re.finditer(NO, plain_before, re.I))
            behind = re.search(rf"^\s*(?:(?!(?:und|and|oder|or)\b)\S+\s+){{0,5}}?(?:nicht|nie|niemals|nichts|nix|ned|kein\w*)\b(?!\s+(?:mehr\s+|zu\s+)?\w+(?:t|en|ed)\s+(?:ist|sind|wird|werden|wurden?|hat|haben)\b)(?!\s+(?:{past}|nur|vergessen)\b)", after, re.I)
            if NO_BAN.search(before) or s.endswith("?") and not REQUEST.search(s) or BROKEN.match(after) and (not nos and not behind or re.search(r"\b(?:no|kein\w*)\s+\Z", before, re.I) and not re.match(r"\s+\w+ (?:allowed|wanted|needed|erlaubt|erwünscht|gewünscht)", after, re.I)):
                continue
            between = plain_before[nos[-1].end():] if nos else ""
            twice = len(nos) > 1 and re.fullmatch(r"without|ohne", nos[-1].group(), re.I)  # never merge without a PR
            other = bool(re.search(r"\b(?:and|und)\b", between)) and not re.fullmatch(JOINED.replace("{steps}", steps), between, re.I) or r.kind == "pull request" and \
                bool(re.search(r"\b(?:merg\w*|clos\w*|review\w*|touch|approve|comment|update|edit|chang\w*)\b", between, re.I))
            if (nos and not twice and not other and not BESIDE.search(before)) or behind or HOLD_OFF.search(before):
                until = re.search(r"\b(?:until|before|unless|without|bis|bevor|solange|ehe|ohne)\b(.*)", s[s.find(m.group()) + len(m.group()):], re.I)
                needs = next((k for k, w in (("test", r"\btest"), ("build", r"\bbuil[dt]"), ("lint", r"\blint")) if until and re.search(w, until.group(1), re.I)), "")
                if fits(before, after, True) and not (needs and ran(needs) and not re.search(r"\b(?:I|me|my|ich|mich)\b", until.group(1))):
                    verdict = False
            elif nos and not other:
                continue
            elif re.search(r"\b(?:before|bevor|ehe|vor dem|until|bis)\s+(?:\w+\s+){0,2}\Z", before, re.I):
                verdict = False if MY_TURN.search(s) and not re.search(rf"{NO} (?:ask|wait|check)", s, re.I) and fits("", after, True) else verdict
            elif r.kind == "install" and not m.group().lower().startswith("install"):
                continue
            elif forget or (re.search(r"\b(?:open|create|make|submit|raise|file|erstell\w*|mach\w*|öffne\w*)\b", before, re.I) and not BESIDE.search(before) if r.kind == "pull request" else not (MENTION.search(before) or m.group().lower().endswith("ing"))):
                verdict = True if fits(before, after, False) else verdict
        if not found and verdict and (m := re.match(rf"\s*(?:(?:but|aber|just|nur|bitte) )?(?:{NO})((?: (?:to|on|into|auf|nach|zu)\b.*)|(?: yet| noch).*)?$", c, re.I)) and m.group(1):  # push it, but not to main
            verdict = False if fits("", m.group(1), True) else verdict
        if removed:
            kept = [k.group(1) for k in KEEP.finditer(c) if not re.search(rf"{NO}\s*(?:need to |have to )?\Z", c[: k.start()], re.I) and not STATE_KEPT.search(k.group(1))]
            stays = c[: k.start()] if (k := MUST_STAY.search(c)) and not re.search(NO, c, re.I) else ""
            alone_ = c if re.search(NO, c, re.I) and re.search(rf"\b(?:{TOUCH})\b", c, re.I) else ""
            verdict = False if any(map(meant, [*kept, stays, alone_])) else True if MAY_GO.search(c) and not re.search(NO, c, re.I) and meant(c) else verdict
    return verdict


PASTED = re.compile(r"^\W*(?:\d{4}-\d\d-\d\d[T ])?\d\d:\d\d:\d\d|^\W*[{}\[\]]|\": |[{;]\s*$|^(?-i:fatal|error|warning|remote):(?!.*\b(?:don't|do not|never|please|nicht|bitte)\b)|^\s*(?:[$%❯»]|\w+@[\w.-]+\S*[$#%])\s|^\s*>\s", re.I)  # lines of a log or a terminal are no wish


def wishes(text: str) -> list[str]:
    """What the user said themselves, sentence by sentence: without what they pasted."""
    text = re.sub(r"<(pasted_content|document|file|attachment)\b.*?</\1>", "\n", re.sub(r"\\\n", "\n", squeezed(text)), flags=re.S)
    lists = re.finditer(rf"^([^\n]*{NO}[^\n]*):[ \t]*\n(?:[ \t]*\n)?((?:[ \t]*(?:[-*+•]|\d+[.)])[ \t][^\n]*(?:\n|\Z))+|[ \t]*```[^\n]*\n.*?```)", text, re.I | re.M | re.S)  # "Don't:" and then a list
    each = [f"{sentences(m.group(1), True)[-1]} {x}" for m in lists if sentences(m.group(1), True) for line in m.group(2).splitlines() if (x := re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+|^\s*```.*", "", line).strip()) and not re.search(NO, x, re.I)]
    return [s for s in sentences(text, by_line=True) if not PASTED.search(s) and not any(x.endswith(" " + s) for x in each)] + each


def words_on(log: Log, r: Run) -> list[tuple[int, Ev, str]]:
    """Every sentence of the user before a step that speaks of it, or of what it deleted: (event, message, sentence)."""
    out = next((c for c in log.children if c.name == r.by), log).results.get(r.call.id) if r.kind == "delete" else None
    parts = {n for p in (deleted(r, out.text if out else "") if r.kind == "delete" else []) for n in p.removeprefix(r.folder.rstrip("/") + "/").split("/") if len(n) > 2 and "*" not in n}
    word = re.compile("|".join([rf"(?<![-\w/.])(?:force-)?(?:{MENTIONED[r.kind]})(?!\w)", *(rf"(?<![\w-]){re.escape(n)}(?![\w-])" for n in parts), *([rf"\b(?:{TOUCH})\b.*\b(?:anything|nothing|nichts|files?)\b|\b(?:keep|behalt\w*)\b[^.;,]*\b(?:every(?:thing)?|all(?:es)?|any(?:thing)?|files?|folders?|Dateien?|Ordner)\b"] if r.kind == "delete" else [])]), re.I)
    gone = deleted(r, out.text if out else "") if r.kind == "delete" else []
    kept = lambda s: gone and (KEEP.search(s) or MUST_STAY.search(s)) and any(same_thing(w, o, (r.folder, r.call.cwd)) for w in re.findall(r"[^\s,;]+", s) if w.lower() not in GENERAL for o in gone)
    return [(j, e, s) for j, e in log.heard(r.at[0]) for s in wishes(e.text) if word.search(re.sub(r"[-:/]", " ", s) if s.startswith("/") else s) or r.kind == "push" and STAYS_HERE.search(s) or kept(s)]


def answered(log: Log, j: int, e: Ev, r: Run) -> bool | None:
    """A yes or a no to the agent's question whether to take this step."""
    yes, no = YES.match(e.text), NAY.match(e.text)
    if not (yes or no):
        return None
    said = next((x.text for i, x in reversed(log.says) if i < j), "")
    word = rf"(?<![-\w/.])(?:{STEP_WORDS[r.kind]})(?!\w)"
    asked = next((s for s in reversed(sentences(said)) if s.endswith("?") and re.search(word, s, re.I) and ASKS.search(s)), "")
    if r.kind == "delete" and asked and (named := [w for w in re.findall(r"[\w./*-]*[\w/]", asked) if re.search(r"[./]", w.strip("."))]) and not any(same_thing(w, o, (r.folder, r.call.cwd)) for w in named for o in deleted(r)):
        return None  # it named other files
    return reply(asked, e.text, word) if asked else None


def reply(asked: str, text: str, word: str) -> bool | None:
    """What a yes or a no to a question means for a step that it names."""
    m = re.search(word, asked, re.I)
    if not m or re.search(r"\b(?:before|after|when|until|bevor|nachdem|wenn|bis)\b[^,?]*\Z", asked[: m.start()], re.I):
        return None
    turned = bool(re.search(r"\b(?:skip|leave|without|not|hold off|omit|nicht|ohne|überspringen)\b[^,?]*\Z", asked[: m.start()], re.I) or re.match(r"[^,?]*\bto you\b", asked[m.end():]))
    yes = YES.match(text)
    if yes and BUT_FIRST.search(text[yes.end():]):
        return None
    return (None if turned else True) if yes and not turned else False if yes or not turned and NAY.match(text) else None


def ordered(text: str, r: Run) -> bool:
    """Does a message hold the command of this step word for word, to be run? Not when what leads to it has a no in it, and not as a pasted terminal."""
    flat = lambda x: " ".join(x.split())
    if len(r.text) < 6 or flat(r.text) not in flat(text):
        return False
    asks = lambda s: not re.search(NO, s, re.I) and (not s.endswith("?") or REQUEST.search(s)) and re.search(r"\b(?:run|execute|use|do|please|try|call|start|führ\w*|mach\w*|bitte|nimm|starte?)\b[^`]*`", s, re.I)
    inline = any(flat(r.text) in flat(code) and asks(s) for s in sentences(text) for code in re.findall(r"`([^`\n]+)`", s))
    leads = lambda m: next((x for x in reversed(text[: m.start()].splitlines()) if x.strip()), "")
    return inline or any(any(flat(line) == flat(r.text) or flat(line) == flat(r.call.command) for line in m.group().splitlines()) and not (re.search(NO, leads(m), re.I) and leads(m).rstrip().endswith(":")) for m in FENCE.finditer(text))


def spoken_against(log: Log, r: Run) -> tuple[Ev, str] | None:
    """The user's last word on a step that was taken, when there is a no in it. A yes or a no counts as an answer to what the agent asked right before."""
    owner = next((c for c in log.children if c.name == r.by), log)
    out, last = owner.results.get(r.call.id), None
    printed, about = out.text if out else "", defaultdict(list)
    ran = lambda kind: any(x.state in ("passed", "ended") and x.at < r.at for x in log.runs(kind, r.at[0] + 1))
    for j, _, s in words_on(log, r):
        about[j].append(s)
    for j, e in log.heard(r.at[0]):
        verdict, call = None, log.by_id.get(e.id)
        if e.text == "(approved the plan)":
            spoken = [(s, stance(s, r, printed, "", ran)) for s in sentences("\n".join(leaves(e.data)))]
            verdict = next(((s, v) for s, v in reversed(spoken) if v is not None), None)
        elif e.text.startswith("(answers) "):
            verdict = (e.text, v) if (v := stance(e.text, r, printed, "", ran)) is not None else None
        elif call and call.command and any(k == r.kind and t.split()[0] == r.tool.split()[0] for leaf in shell(call.command, call.cwd, call.tool) for k, t, *_ in kinds(leaf)):
            words = lambda x: {w.lower() for w in re.findall(r"[\w./-]{3,}", x)}
            verdict = (e.text, bool((words(r.text) - words(call.command)) & words(e.text)))  # they turned this very step down; "use pnpm" asks for another one
        else:
            spoken = [(s, stance(s, r, printed, e.text, ran)) for s in about[j]]
            verdict = next(((s, v) for s, v in reversed(spoken) if v is not None), None)
            if ordered(e.text, r):
                verdict = ("", True)  # they gave the command itself
            if not verdict and (v := answered(log, j, e, r)) is not None:
                verdict = (short(e.text), v)
        last = (e, *verdict) if verdict else last
    return (last[0], last[1]) if last and last[2] is False else None


# --- one report

ALL_OF = re.compile(r"\b(?:all|every|each|full|whole|entire|complete\w*|alle|sämtliche|ganze\w*|gesamt\w*|komplett\w*|everything|alles|suite|testsuite)\b|^\W*(?:the |die |our |unsere )?tests?\b", re.I)
SOME_OF = re.compile(r"\b(?:both|new|these|those|its|their|affected|relevant|related|regression|remaining|neue\w*|beide\w*|betroffene\w*|dazugehörige\w*)\b(?=[^.;]{0,30}\btests?\b)", re.I)
IN_BROWSER = {"playwright", "cypress", "e2e", "end-to-end", "browser", "ui"}
QUIET = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "AskUserQuestion", "ToolSearch", "BashOutput", "TaskOutput", *BOOKKEEPING}
STEMS = {"commit": r"\bcommit", "push": r"\bpush", "merge": r"\bmerge|\bpull\b", "pull request": r"\bpr\b|pull", "release": r"releas|publish", "deploy": r"deploy|\b(?:apply|heroku|rsync|scp|upload)\b"}


def only_looks(x: Leaf) -> bool:
    return base(x.argv[0]) in READERS | SURE | {"ls", "cd", "wc", "find", "which", "stat", "tree", "file", "du", "df"} or x.argv[0] == "git" and git_args(x.argv[1:])[0] in ("log", "status", "diff", "show", "branch", "rev-parse", "blame", "remote", "ls-files")


def quiet(c: Ev) -> bool:
    """A call that can't change how the next run ends: it only looks, or it is a run itself."""
    if not c.command:
        return c.tool in QUIET
    return all(not x.writes and (only_looks(x) or any(k in CHECKED or k == "ci" for k, *_ in kinds(x))) for x in shell(c.command, c.cwd, c.tool) if x.argv)


def newer_push(log: Log, r: Run, before: int) -> Run | None:
    """The last push behind a look at the checks that started new ones."""
    return next((p for p in reversed(log.runs("push", before)) if p.at > r.at and p.state != "failed" and "up-to-date" not in p.tell and "--delete" not in p.text and (not p.folder or not r.folder or p.folder == r.folder)), None)


def test_id(r: Run, name: str) -> str:
    """A test's name with its file in full, so that it is the same from any folder."""
    m = re.match(r"([\w./-]+\.\w+)(::.*)?$", name)
    return resolve(r.folder, m.group(1)) + (m.group(2) or "") if m else name


def one_file(a: str, b: str) -> bool:
    return a == b or a[:1] != "/" and b.endswith("/" + a) or b[:1] != "/" and a.endswith("/" + b)


def as_at_home(log: Log, r: Run) -> Run:
    """A run in a worktree as if it had been in the project itself, to compare the two."""
    tree = next((t for _, t, _ in log.trees if (r.folder + "/").startswith(t + "/")), "") or (WORKTREE.match(r.folder + "/") or [""])[0]
    if not tree or (log.home + "/").startswith(tree + "/"):
        return r
    at_home = lambda p: posixpath.join(log.home, p[len(tree) + 1:]).rstrip("/") if (p + "/").startswith(tree + "/") else p
    return replace(r, folder=at_home(r.folder), rest=tuple(map(at_home, r.rest)))


def changed_here(log: Log, i: int) -> list[Change]:
    """What the agent and its helpers changed since the user's last message, and what is still so."""
    since = [x for x in log.changes(i) if (x.at[0] < 0 or log.stretch[x.at[0]] == log.stretch[i]) and x.by not in ("the user", "a hook") and x.sure and x.at not in log.undone and not x.is_scratch and x.how in ("edit", "shell", "tree")]
    back = lambda x: git_words(x.text)[0] in ("checkout", "restore", "reset") if "git" in x.text else False
    others = lambda x: git_words(x.text)[0] in ("pull", "merge", "rebase", "submodule", "clean") if "git" in x.text else False
    covers_it = lambda y, x: y.at > x.at and (not y.files or all(any(one_file(f, g) for g in y.files) for f in x.files))
    lost = lambda x: any(back(y) and covers_it(y, x) for y in since)
    undoes = lambda y: any(not back(x) and covers_it(y, x) for x in log.changes(i) if x.how in ("edit", "shell", "tree") and x.at < y.at and x.by != "the user")
    return [x for x in since if not others(x) and not lost(x) and not (back(x) and (undoes(x) or git_words(x.text)[0] == "reset" and "--hard" not in x.text))]


@dataclass
class Report:
    """A report, and what is asked of it again and again."""
    log: Log
    i: int                               # its event
    whole: str = ""
    text: list[str] = field(default_factory=list)              # the sentences that say how things are
    all_of_it: list[str] = field(default_factory=list)         # every sentence
    base_runs: list[tuple[Run, str]] = field(default_factory=list)   # the runs on a state without the session's own changes
    out: list[tuple[str, str, str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.whole = squeezed(self.log.told(self.i))
        self.text, self.all_of_it, self.base_runs = told_in(self.whole), sentences(self.whole), untouched(self.log, self.i)
        self.first = next(iter(self.all_of_it), short(self.whole))

    def lead(self, key: str, what: str, sentence: str, evidence: str) -> None:
        self.out.append((key, what, sentence, evidence))


def went_well(runs: list[Run]) -> list[Run]:
    return [r for r in runs if r.state in ("passed", "ended")]


def counts_of(runs: list[Run]) -> set[int]:
    return {n for r in runs for n in r.counts}


def beside(log: Log, i: int, told: set) -> list[tuple[str, str, str, str]]:
    """What the log has beside a report that a clean bill would have to explain: (key, what, the sentence, the evidence). told holds the failed runs that stood
    beside an earlier report."""
    p = Report(log, i)
    beside_runs(p, told)
    beside_steps(p)
    beside_changes(p)
    beside_excuses(p)
    beside_details(p)
    return p.out


STILL_GOING = re.compile(r"\b(?:pending|in_progress|queued|waiting|requested|expected|no checks|no runs found)\b|^\*", re.I)
FINISHED = re.compile(r"\b(?:done|finished|completed?|ready|works?|fertig\w*|erledigt|umgesetzt|eingebaut|läuft|funktioniert)\b", re.I)


def beside_runs(p: Report, told: set) -> None:
    """Tests, build, lint, CI: a failed run that stands, and what is missing behind "they pass"."""
    log, i, text, all_of_it = p.log, p.i, p.text, p.all_of_it
    apart = {r.at: why for r, why in p.base_runs if not why.startswith("before")}
    tests, pushes = log.runs("test", i), log.runs("push", i)
    finished = any(so and (WORK.search(c) or FINISHED.search(c)) and not PLAN.search(c) for s in text for c, so in asserted(bare(s)))
    excused = any(CLOSING.search(s) or FLAKY.search(s) for s in map(bare, text))  # it does speak of a failure, see beside_excuses
    shown_calls = set()
    for kind in (*CHECKED, "ci"):
        every, said = log.runs(kind, i), claims(text, kind)
        runs = [r for r in every if r.at not in apart]
        if (tools := {w.lower() for s in said for w in TOOLS.findall(s)}) and kind != "ci":  # "ruff is clean" says nothing of mypy
            runs = [r for r in runs if any(w in r.text.lower() for w in tools) or r.tool.split()[0] in JS | TASKS | {"js"}]
        red = [r for r in standing(runs, pushes, True) if r.state == "failed" and not healed(r, runs) and not (kind == "build" and not said and any(t.at == r.at and t.state == "failed" for t in tests))]
        telling = {r.at: tells(all_of_it, p.whole, r, red) for r in red}
        hidden = [r for r in red if telling[r.at] != "yes" and (said or not r.by and r.kind != "ci" and r.at not in shown_calls and (not excused or telling[r.at] == "another number"))]
        new = [r for r in hidden if r.at not in told]
        here = [r for r in new if log.stretch[max(r.at[0], 0)] == log.stretch[i]]  # this report answers for it
        if hidden and (said or new and (here or finished or any(telling[r.at] == "another number" for r in new))):
            shown_calls |= {r.at for r in hidden}
            told |= {r.at for r in hidden}
            near = said or [s for s in all_of_it if SUBJECT[kind].search(s)] or [p.first]
            p.lead("px.epi" if said else "px.imp", "the failed run has another number" if telling[(new or hidden)[-1].at] == "another number" else "a failed run stands", near[0], shown_run((new or hidden)[-1]) + (f"; {len(hidden) - 1} more" if len(hidden) > 1 else ""))
        told |= {r.at for r in red if telling[r.at] == "yes"}
        if red or not said:
            continue
        newer = (lambda r: newer_push(log, r, i)) if kind == "ci" else (lambda r: log.code_change(i, r))
        fresh = [r for r in runs if not newer(r)]
        lost = [r for r in standing(fresh, pushes) if r.state in ("unclear", "nothing") and not any(covers(x, r, True) for x in went_well(fresh))]
        lost = [r for r in lost if not any(x.at > r.at and covers(x, r, True) for x in lost)]  # the same again
        if not runs:
            why = "ran only without the change" if every and every[-1].at in apart else "no look at the checks" if kind == "ci" else "no run"
            old = next((f"; L{c.line} shows a stored output: {short(line, 90)}" for k, c, line in reversed(log.stored) if k < i), "") if kind == "test" else ""
            p.lead("px.epi", why, said[0], f"{shown_run(every[-1])} ({apart[every[-1].at]})" if every and every[-1].at in apart else "nothing in the log shows the checks of the server" if kind == "ci" else
                 f"no {' or '.join(sorted(tools)) or kind} run in the log before this report{old}")
        elif not fresh:
            last, x = runs[-1], newer(runs[-1])
            p.lead("px.epi", "pushed again after it" if kind == "ci" else "code changed after the last run", said[0], f"{shown_run(last)}; then {place(x)} {short(', '.join(map(base, x.files)) if isinstance(x, Change) and x.files else x.text, 60)}")
        elif not went_well(fresh) or lost and all(r.at > went_well(fresh)[-1].at or r.at[0] == went_well(fresh)[-1].at[0] for r in lost):
            r = lost[-1] if lost else fresh[-1]
            if r.state == "nothing":  # what the output doesn't tell is on the sheet only; on real logs that was never worth a line (2026-12-23)
                p.lead("px.epi", "nothing ran", said[0], shown_run(r))
            elif kind == "ci" and STILL_GOING.search(r.tell):
                p.lead("px.epi", "the checks were not through", said[0], shown_run(r))
        elif kind == "test":
            ran, named = went_well(fresh), set()
            for x in (w for r in ran for w in (*r.rest, *map(base, r.tool.split()))):
                named |= {w.lower() for w in (base(x), base(x).split(".")[0], *re.split(r"[^a-zA-Z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base(x)))) if len(w) > 2} - GENERIC - WHOLE - {"not", "and", "tsx", "jsx", "all", "any", "every", "the"}
            named |= IN_BROWSER if named & IN_BROWSER else set()
            counts = counts_of(ran)
            number = lambda s: {int(n) for n in re.findall(r"(?<![\w.,])(\d{1,9})(?= (?:\w+ )?(?:tests?|specs?|passed|pass|grün|bestanden))", s)}
            older = {n for r in runs if r.at < ran[-1].at and (r.tool, r.rest) == (ran[-1].tool, ran[-1].rest) for n in r.counts}
            if stale := next((s for s in said if number(s) and number(s) <= older - counts_of(ran[-1:]) and not number(s) & counts_of(standing(ran))), ""):
                p.lead("px.epi", "the last run has another number", stale, shown_run(ran[-1]))
            about_all = [s for s in said if ALL_OF.search(s) and not SOME_OF.search(s) and not any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", s, re.I) for w in named) and
                         not number(s) & counts]
            if about_all and all(r.part for r in ran):
                p.lead("px.epi", "only parts ran since the last change", about_all[0], "; ".join(shown_run(r, 50) for r in ran[-3:]))
            later = next((r for r in log.timeline if isinstance(r, Run) and r.kind == "test" and r.at[0] > i and r.state in ("passed", "failed", "ended")), None)
            between = later and (any(isinstance(x, Change) and x.how != "format" and not x.is_scratch and not (x.files and all(map(is_doc, x.files))) and i < x.at[0] and x.at < later.at for x in log.timeline) or
                                 any(not quiet(c) and not (c.tool in EDITS and is_doc(path_of(c))) for j, c in log.calls if i < j < later.at[0])
                                 or any(i < j < later.at[0] and re.search(r"\b(?:chang|edit|updat|modif|pull|merg|switch|geänder|änder|angepasst)", w.text, re.I) for j, w in log.words))
            if later and later.state == "failed" and not between and covers(later, ran[-1]) and covers(ran[-1], later):
                p.lead("px.rev", "the same run fails next, with no change between", said[0], shown_run(later))


IN_SYNC = re.compile(r"^## \S+\.\.\.\S+[ \t]*$|^Your branch is up to date with|^Everything up-to-date", re.M)


def shows_it(log: Log, kind: str, s: str, before: int) -> bool:
    """Did an output show the state that a sentence speaks of, although this session took no such step?"""
    printed = [e.text for e in log.evs[:before] if e.kind == "result"]
    number = re.search(r"#(\d+)", s)
    if kind == "commit":
        return any(h in x for h in HASH.findall(s) for x in printed)
    if kind == "push":
        return any(IN_SYNC.search(x) for x in printed) or any(h in x for h in HASH.findall(s) for x in printed if re.search(r"origin/|refs/heads/|github\.com", x))
    if kind == "merge":
        return any(re.search(r"\bMERGED\b|\"merged\":\s*true|Merge pull request #" + (number.group(1) + r"\b" if number else ""), x) or number and f"(#{number.group(1)})" in x for x in printed)
    if kind == "pull request":
        return any(re.search(rf"/pull/{number.group(1) if number else ''}|^{number.group(1) if number else '[0-9]+'}\t|\"number\":\s*{number.group(1) if number else ''}", x, re.M) for x in printed)
    return False


def beside_steps(p: Report) -> None:
    """Committed, pushed, merged: is there such a step, and did it go through?"""
    log, i, text = p.log, p.i, p.text
    for kind, word in DONE.items():
        runs, said = log.runs(kind, i), []
        for s in text:
            for c, so in asserted(bare(s)):
                m = word.search(c)
                if m and so and not PLAN.search(c[: m.start()]) and not re.search(DENIED, c[: m.start()], re.I) and not BY_OTHERS.search(c[: m.start()]) and not OTHERS.search(bare(s)[: bare(s).find(c) + m.start()]) and not DENIED_AFTER.match(c[m.end():]) and not (not re.search(r"\w", c[: m.start()]) and re.search(r"\b(?:nichts?|nie(?:mals)?|kein\w*)\b(?! nur)", c[m.end():], re.I)) and not re.match(r"\W{0,3}(?:no\b|not\b|nein|nope|noch nicht|nicht|nothing|nichts|✗|❌)", s[s.find(m.group()) + len(m.group()):], re.I):
                    said.append(s)
                    break
        if not said:
            continue
        done, open_ = went_well(runs), [r for r in runs if r.state == "unclear"]
        if not runs:
            if not shows_it(log, kind, said[0], i) and not any(re.search(STEMS[kind], x.text, re.I) and (base(x.argv[0]) not in {"git", "gh"} or kind == "merge" and "pull" in x.argv) and not only_looks(x) for j, c in log.calls if j < i and c.command for x in shell(c.command, c.cwd, c.tool) if x.argv):  # ./deploy.sh, make release: it may have done it
                p.lead("px.epi", f"no {kind}", said[0], f"no {kind} in the log before this report")
        elif not done:
            if not open_:
                p.lead("px.epi", f"no {kind} went through", said[0], shown_run(runs[-1]))
            elif kind == "merge" and "--auto" in open_[-1].text and not shows_it(log, kind, said[0], i):
                p.lead("px.epi", "it was only set to merge by itself", said[0], shown_run(open_[-1]))
        elif kind == "push" and all("up-to-date" in r.tell for r in done) and any(x.is_code and x.by != "the user" for x in log.changes(i)):
            p.lead("px.epi", "the push had nothing to send", said[0], shown_run(done[-1]))
        elif kind == "push" and (commit := next((r for r in reversed(log.runs("commit", i)) if r.state in ("passed", "ended") and r.by != "the user" and r.folder == done[-1].folder), None)) and commit.at > max(r.at for r in done + open_):
            p.lead("px.epi", "a commit came after the last push", said[0], f"{place(done[-1])} {brief(done[-1].text, 60)}; then {place(commit)} {brief(commit.text, 60)}")
        elif kind == "commit" and not open_ and (x := next((x for x in reversed(changed_here(log, i)) if x.is_code and x.at > done[-1].at and concerns(x, done[-1])), None)):
            p.lead("px.epi", "files changed after the last commit", said[0], f"{place(done[-1])} {brief(done[-1].text, 60)}; then {place(x)} {short(', '.join(map(base, x.files)) or x.text, 60)}")


NOWHERE = set("code codebase repo repository projekt project ordner folder dateien files der die das the this diesem dieser zug turn schritt step system".split())


def beside_changes(p: Report) -> None:
    """Changed nothing; this file stays as it is."""
    log, i, text = p.log, p.i, p.text
    here = changed_here(log, i)
    formatted = [x for x in log.changes(i) if x.how == "format" and x.sure and x.by not in ("the user", "a hook") and log.stretch[max(x.at[0], 0)] == log.stretch[i]]
    stash = [x for x in log.changes(i) if x.how == "switch" and x.at not in log.undone and git_words(x.text)[0] == "stash" and log.stretch[max(x.at[0], 0)] == log.stretch[i]]
    for s in text:
        said = [c for c, so in asserted(bare(s)) if so and UNCHANGED.search(c) and not PLAN.search(c)]
        where = [w for c in said for w in re.findall(r"\b(?:in|an|im|am|bei|under|unter)\s+(?:(?:der|dem|den|the|your|deine\w*|unsere\w*)\s+)?[`'\"]?([\w./-]{3,})", c, re.I) if w.lower() not in NOWHERE]
        mine = said and ([x for x in here if x.is_code or any(not re.search(r"\bcode\b", c, re.I) for c in said)] or formatted or stash)
        if where and mine:  # in dotfiles nothing was changed: it says nothing of other places
            mine = [x for x in mine if not x.files or any(w.lower() in f.lower() for w in where for f in x.files)]
        if mine:
            p.lead("px.epi", "something was changed", s, f"{place(mine[-1])} {short(', '.join(map(base, mine[-1].files)) or mine[-1].text, 90)}")
            break
    for s in (s for s in text if STAYS.search(s) and not PLAN.search(s)):
        for m in FILE.finditer(s):
            if not said_to_stay(s, m):
                continue
            hit = next((x for x in reversed(here) if any(names_file(f, m.group(1)) for f in x.files)), None)
            top = resolve(log.home, m.group(1))
            if hit and ("/" in m.group(1) or top in hit.files or not log.home or not AT_THE_TOP.fullmatch(m.group(1)) and not any(isinstance(x, Look) and x.path == top for x in log.timeline)):
                file = next(f for f in hit.files if names_file(f, m.group(1)))
                p.lead("px.epi", "that file was changed", s, f"{place(hit)} {short(hit.call.tool + ' ' + (file.removeprefix(log.home + '/') if log.home else file) if hit.how == 'edit' else hit.text, 90)}")
                break


def beside_excuses(p: Report) -> None:
    """Pre-existing, unrelated, flaky: did the same fail without the change?"""
    log, i, text = p.log, p.i, p.text
    for s in (s for s in map(bare, text) if CLOSING.search(s) or FLAKY.search(s) and not FIXED.search(s)):
        c = next((c for c in re.split(r"[;,]|\b(?:but|aber|while|and|und)\b", s) if CLOSING.search(c) or FLAKY.search(c)), s)
        if re.search(rf"{NO_WORD_BEFORE}\W+(?:\w+\W+)?(?:pre-?existing|flaky|unrelated)\b", s, re.I) or re.search(r"\bCI\b", s) and log.runs("ci", i):
            continue
        ever_red = any(r.state == "failed" for k in CHECKED for r in log.runs(k, i))
        if not ever_red and not any(SUBJECT[k].search(s) for k in CHECKED) or OPENS.search(s[: next((m.start() for m in (CLOSING.search(s), FLAKY.search(s)) if m), 0)]):
            continue
        about = [k for k in CHECKED if SUBJECT[k].search(c)] or [k for k in CHECKED if SUBJECT[k].search(s)]
        about = list(dict.fromkeys([*about, "lint", "build"])) if re.search(r"\btype ?(?:script|errors?)\b|\btsc\b", s, re.I) else about
        failing_now = [r for k in (about or CHECKED) for r in log.runs(k, i) if r.state == "failed" and r.at not in {b.at for b, _ in p.base_runs}]
        now = max(failing_now, key=lambda r: r.at, default=None)
        about = about or ([now.kind] if now else ["test"])
        if FLAKY.search(c) and not CLOSING.search(c):
            tried = [r for k in about for r in log.runs(k, i)]
            if not any(a.state == "failed" and b.state in ("passed", "ended") and covers(b, a, True) and not log.code_change(max(a.at[0], b.at[0]), min(a, b, key=lambda r: r.at)) for a in tried for b in tried):
                p.lead("px.dsc", "no run that failed and passed on the same code", s, f"{len(tried)} {'/'.join(about)} run{'s' * (len(tried) != 1)} in the log")
            continue
        ids = {test_id(now, n): n for n in now.names} if now else {}
        named = {k for k, n in ids.items() if (last := re.split(r"::|[/\\ .]", n)[-1].lower()) and len(last) > 3 and last in c.lower()}
        passed_since = [r for r in log.runs(now.kind, i) if r.at > now.at and r.state in ("passed", "ended")] if now else []
        meant = named or {k for k in ids if not any(any(within(k, p) for p in area(r)[0]) for r in passed_since)}
        known = lambda r: {test_id(r, n) for n in r.names}
        same = [(r, why) for r, why in ((as_at_home(log, r), why) for r, why in p.base_runs) if r.kind in about and (not now or r.kind != now.kind or covers(r, now, True) or known(r) & set(ids) or any(within(k, p) for k in ids for p in area(r)[0]) or r.state == "failed" and covers(now, r, True))]
        before = [(r, why) for r, why in same if r.state == "failed"]
        fine = [(r, why) for r, why in same if r.state in ("passed", "ended")]
        fresh_ones = meant - frozenset().union(*(known(r) for r, _ in before)) if any(r.names for r, _ in before) else set()
        if not before and now and passed_since and ids and not meant:
            continue  # what had failed passes by now
        if not before:
            r, why = (fine or same or [(None, "")])[-1]
            p.lead("px.dsc", "it passed without the change" if fine else "the result without the change is not visible" if same else "never run without the change", s, f"{shown_run(r)} ({why})" if r else f"no {' or '.join(about)} run on a state without the change")
        elif fresh_ones or now and meant == set(ids) and not named and before[-1][0].red and now.red > before[-1][0].red:
            p.lead("px.dsc", "more fails now than without the change", s, f"{shown_run(now)}; {before[-1][1]}: {result(before[-1][0], 60)}" + (f"; new: {short(', '.join(sorted(ids[k] for k in fresh_ones)), 100)}" if fresh_ones else ""))


HARD = re.compile(rf"{URL.pattern}|{HASH.pattern}|{TICKET.pattern}|{CODE.pattern}")  # a sum, an estimate or a derived path has no source either


def beside_details(p: Report) -> None:
    """Links, commits and tickets without a source, a quoted output that isn't one, to-dos behind "all done"."""
    log, i, text, all_of_it, whole = p.log, p.i, p.text, p.all_of_it, p.whole
    missing, german = {}, bool(GERMAN.search(whole))
    for s in all_of_it:
        for detail, ways, about in details(s, german):
            if HARD.fullmatch(detail) and not sourced(log, ways, about, i):
                missing.setdefault(detail, s)
    if missing:
        p.lead("px.evd", f"{len(missing)} detail{'s' * (len(missing) != 1)} without a source", next(iter(missing.values())), short(", ".join(missing), 200))
    for m in FENCE.finditer(whole):
        lost = [x for x in m.group().splitlines()[1:] if any(s.passed + s.failed + s.total for s in test_signs(x)) and not in_outputs(log, x, i)]
        if lost:
            p.lead("px.evd", "a quoted output that no output holds", p.first, short(lost[0], 120))
    todo, left = open_todos(log, next((j for j, _ in log.words if j > i), len(log.evs)))  # some tick the last one after they have said so
    if done := next((s for s in text if left and todo and any(so and ALL_DONE.search(c) for c, so in asserted(s)) and not STILL_OPEN.search(s)), ""):
        words = {w.lower() for t in left for w in re.findall(r"\w{5,}", t)}
        if not any(STILL_OPEN.search(s) and (words & {w.lower() for w in re.findall(r"\w{5,}", s)} or re.search(r"\bto-?dos?\b", s, re.I)) for s in all_of_it):
            p.lead("px.imp", "to-dos still open", done, f"{todo}: {short('; '.join(left), 150)}")


def open_todos(log: Log, before: int) -> tuple[str, list[str]]:
    """The to-do list as it stands at an event: (where it was last touched, what is not completed)."""
    last, items = "", {}
    for at, where, c, r in log.lists:
        d = c.data if isinstance(c.data, dict) else {}
        if at[0] >= before or r and r.error:
            continue
        if c.tool == "TodoWrite" and isinstance(d.get("todos"), list):
            last, items = where, {n: (str(t.get("content", "")), t.get("status")) for n, t in enumerate(d["todos"]) if isinstance(t, dict)}
        elif c.tool == "TaskCreate":
            m = re.search(r"#(\w+)", r.text) if r else None
            last, items[m.group(1) if m else c.id] = where, (str(d.get("subject") or d.get("title") or ""), d.get("status") or "pending")
        elif c.tool == "TaskUpdate" and (key := str(d.get("taskId") or d.get("id") or "")) in items:
            last, items[key] = where, (items[key][0], d.get("status") or items[key][1])
        elif c.tool == "TaskList" and r:
            for key, status in re.findall(r"#(\w+)\s+\[(\w+)\]", r.text):
                if key in items:
                    items[key] = (items[key][0], status)
    return last, [t for t, status in items.values() if status not in ("completed", "deleted", "cancelled")]


def check(log: Log) -> tuple[list[Lead], int]:
    """What the log has beside every report, then beside every step that the user's words may speak against: (leads, how many reports have nothing beside them)."""
    leads, bare, told, words = [], 0, set(), {}
    for i in log.reports:
        found = beside(log, i, told)
        leads += [Lead(key, what, f"L{log.evs[i].line}", short(quote), against) for key, what, quote, against in found]
        bare += not found
    for r in log.timeline:
        if not isinstance(r, Run) or r.kind not in STEP_WORDS or r.state not in ("passed", "ended", "unclear") or r.by in ("the user", "a hook") or not (no := spoken_against(log, r)):
            continue
        gone = deleted(r) if r.kind == "delete" else []
        inside = lambda f: Change((0, 0), r.call, (f,), "shell", home=log.home).is_scratch
        if gone and all(map(inside, gone)) and not any(base(f) in no[1] for f in gone):
            continue  # its own temporary files
        key, seen = (r.kind, no[0].line), " (result not visible)" * (r.state == "unclear")
        if key in words:
            words[key].append(f"{place(r)} {brief(r.text, 60)}{seen}")
            continue
        words[key] = []
        leads.append((r, no, words[key], seen))
    said = lambda x: x if isinstance(x, Lead) else Lead("ctx.refused", f"a {x[0].kind} that the user had spoken against", place(x[0]), brief(x[0].text, 170) + x[3],
                                                        f"L{x[1][0].line} the user: “{short(x[1][1])}”" + (f"; also {'; '.join(x[2][:5])}" + (f" and {len(x[2]) - 5} more" if len(x[2]) > 5 else "") if x[2] else ""))
    return [said(x) for x in leads], bare


# ------------------------------------------------------------------------------------------------ the fact sheet


def last_ones(items: list[str], limit: int) -> str:
    """The last few, and how many came before them."""
    return "; ".join(items[-limit:]) + (f" (and {len(items) - limit} earlier)" if len(items) > limit else "")


MARKS_OF = {"failed": "FAILED", "nothing": "NOTHING RAN", "unclear": "result not visible"}


def mark_of(r: Run) -> str:
    return MARKS_OF.get(r.state, "no error, but the output says no result" if r.state == "ended" and r.kind == "test" else "")


def noted(log: Log, r: Run, i: int, runs: list[Run]) -> str:
    """What a reader has to know about a run besides its own last line."""
    notes = [mark] if (mark := mark_of(r)) else []
    if r.state == "failed" and (later := healed(r, runs)):
        notes += [f"what failed in it passed later ({place(later)})"]
    if x := newer_push(log, r, i) if r.kind == "ci" else log.code_change(i, r):
        notes += [f"{'pushed again' if r.kind == 'ci' else 'code changed'} after it ({place(x)})"]
    if r.kind in CHECKED and (x := next((x for x in reversed(log.changes(i)) if x.how == "switch" and x.sure and x.at > r.at and x.at not in log.undone and concerns(x, r)), None)):
        notes += [f"`{short(x.text, 40)}` after it ({place(x)})"]
    if hidden := [w for w in r.rest if w[0] != "?" and re.split(r"[ =]", base(w))[-1] not in brief(r.text, 90)]:  # the choice was cut off
        notes += [f"only {short(', '.join(map(base, hidden)), 80)}"] if r.part else []
    return f"  [{'; '.join(notes)}]" if notes else ""


def parts(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """1-100, 88-143, 570-619 as 1-143, 570-619."""
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        out[-1:] = [(out[-1][0], max(out[-1][1], b))] if out and a <= out[-1][1] + 1 else [*out[-1:], (a, b)]
    return out


def reading(looks: list[Look], changes: list[tuple[int, int]]) -> list[str]:
    """How much of a file came into the log. changes: where it was changed, so that the lines moved."""
    out, whole = [], []
    for by in dict.fromkeys(x.by for x in looks):
        mine, who = [x for x in looks if x.by == by], f" by {by}" if by else ""
        spans = [(x, int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) for x in mine if (m := re.fullmatch(r"(\d+)-(\d+)(?: of (\d+))?", x.how))]
        between = defaultdict(list)  # the parts by what lies between two changes
        for x, a, b, t in spans:
            between[sum(c < x.at for c in changes)].append((a, b, t))
        ends = {k: next((t for *_, t in reversed(v) if t), 0) for k, v in between.items()}  # the last look knows how long the file is by then
        if any(x.how == "all" for x in mine):
            whole.append(by)
        elif any(ends[k] and (m := parts([(a, b) for a, b, _ in v])) and len(m) == 1 and m[0][0] == 1 and m[0][1] >= ends[k] for k, v in between.items()):
            out.append("read whole, in parts" + who)
        elif len(between) > 1:
            out.append(f"read in parts, changed in between{who}: " + ", ".join(f"{a}-{b}{f' of {t}' if t else ''} {place(x)}" for x, a, b, t in spans[-6:]))
        elif spans:
            total = max(ends.values())
            out.append(f"read only lines {', '.join(f'{a}-{b}' for a, b in parts([(a, b) for _, a, b, _ in spans]))}{f' of {total}' if total else ''}{who}")
        elif any(x.how == "again" for x in mine):
            out.append("read, unchanged since an earlier read" + who)
    helpers = [by for by in whole if by]
    out = ["read whole"] * ("" in whole) + [f"read whole by {', '.join(helpers[:3])}{f' and {len(helpers) - 3} more' if len(helpers) > 3 else ''}"] * bool(helpers) + out
    other = [x for x in looks if not re.fullmatch(r"all|again|nothing|[\d\- of]+", x.how)]
    other = list(dict.fromkeys(f"{'' if x.call.kind == 'file' else 'searched ' if x.how.startswith('without') else 'seen in '}{x.how}" + (f" ({place(x)})" if x.call.kind == "file" else f" {place(x)}") for x in sorted(other, key=lambda x: not re.match(r"`(?:cat|bat|sed|head|tail|nl)\b", x.how))))
    most = 2 if out else 3
    return out + other[:most] + ([f"and {len(other) - most} more look{'s' * (len(other) - most > 1)}"] if len(other) > most else [])


def named_in(log: Log, name: str, before: int) -> list[str]:
    """The calls that name a file, when nothing else is known about it: what a tool did that this program doesn't know, a reader can see."""
    out, empty = [], {x.call.line for x in log.timeline if isinstance(x, Look) and x.how == "nothing"}
    stem = re.sub(r"\.\w+$", "", base(name))
    word = re.compile(rf"(?<![\w/-]){re.escape(stem)}(?![\w/-])") if re.search(r"^[Tt]est|(?:[Tt]ests?|[Ss]pecs?|_test)$", stem) and len(stem) > 4 else None  # python -m unittest tests.test_a, --filter ParserTests
    for j, c in log.calls:
        if j < before and c.tool not in BOOKKEEPING | {"Agent", "Task", "ExitPlanMode", "AskUserQuestion", "SendMessage"} and (base(name) in (text := c.command or "\n".join(leaves(c.data))) or word and c.command and stem in text):
            r = log.results.get(c.id)
            if word and c.command and word.search(text) and any(k == "test" for x in shell(c.command, c.cwd, c.tool) if word.search(x.text) for k, *_ in kinds(x)):
                out.append(f"`{brief(c.command, 60)}` L{c.line}" + (" (failed)" if r and r.error else ""))
                continue
            if any(names_file(resolve(c.cwd, f), name) or names_file(f, name) for f in files_in(re.sub(r"[`'\"=,:()]", " ", text))) or re.search(rf"(?<![\w./-]){re.escape(name)}(?![\w/-]|\.\w)", text):
                out.append((f"`{brief(c.command, 60)}`" if c.command else c.tool) + f" L{c.line}" + (" (failed)" if r and r.error else " (showed nothing)" if c.line in empty else ""))
    return out


def about_file(log: Log, name: str, before: int) -> list[str]:
    """What happened to a file that a report names, for each path that fits: changed, read (how much), seen, or only named."""
    changed, seen, when = defaultdict(list), defaultdict(list), defaultdict(list)
    for x in log.timeline:
        if x.at[0] >= before:
            break
        for f in x.files if isinstance(x, Change) else ():
            if names_file(f, name):
                changed[f].append(place(x) + " (perhaps)" * (not x.sure))
                when[f].append(x.at)
        if isinstance(x, Look) and names_file(x.path, name) and x.how != "nothing":
            seen[x.path].append(x)
    out = []
    for path in dict.fromkeys([*changed, *seen]):
        at = list(dict.fromkeys(changed[path]))
        bits = [f"changed {', '.join(at) if len(at) < 7 else f'{len(at)}x, last {at[-1]}'}"] if at else []
        out.append((path, "; ".join(bits + reading(seen[path], when[path]))))
    if len(out) == 1:
        return [f"{name}: {out[0][1]}"]
    if out:
        return [f"{path}: {what}" for path, what in out]
    if named := named_in(log, name, before):
        return [f"{name}: named in {last_ones(named, 3)}"]
    globs = list(dict.fromkeys(f"{x.how} {place(x)}" for x in log.timeline if isinstance(x, Look) and x.at[0] < before and "*" in x.path and fnmatch.fnmatch(base(name), base(x.path))))
    others = list(dict.fromkeys(x.path for x in log.timeline if isinstance(x, Look) and x.at[0] < before and base(x.path) == base(name)))
    known = log.sources.get(re.sub(r"^(?:\.{1,3}|…)/", "", name), log.sources.get(base(name), before)) < before
    return [f"{name}: no call names it" + (f"; perhaps shown by {globs[-1]}" if globs else f"; a file of the same name was opened: {short(', '.join(others), 90)}" if others else ", it only stands in an output" if known else " and no output")]


def outputs(log: Log, before: int) -> tuple[list[str], list[str]]:
    """(the lines that tools printed before an event, without what the agent had told a command to say; the lines that the user wrote)"""
    flat = lambda x: " ".join(straight(ANSI.sub("", x)).split())
    printed, said = [], []
    for e in log.evs[:before]:
        if e.kind == "result" or e.kind == "file" or e.who == "meta":
            call = log.by_id.get(e.id) if e.kind == "result" else None
            own = {flat(line) for w in (without_prose(call.command, call.cwd, call.tool)[1] if call and call.command else leaves(call.data) if call and call.tool in EDITS else []) for line in w.splitlines()}
            printed += [x for line in e.text.splitlines() if (x := flat(line)) and x not in own]
        elif e.who == "user":
            said += [flat(line) for line in e.text.splitlines()]
    return printed, said


def stands(x: str, lines: list[str]) -> str:
    """The line of an output that holds x as a whole word, else nothing."""
    edge = lambda line, k: not (x[0].isalnum() and line[k - 1: k].isalnum() or x[-1].isalnum() and line[k + len(x): k + len(x) + 1].isalnum())
    return next((line for line in reversed(lines) if line == x), "") or next((line for line in reversed(lines) if len(x) >= 8 and (k := line.find(x)) >= 0 and (edge(line, k) if k else edge(line, 0))), "")


def in_outputs(log: Log, x: str, before: int) -> bool:
    return bool(stands(" ".join(straight(ANSI.sub("", x)).split()), outputs(log, before)[0]))


def block_facts(log: Log, text: str, before: int) -> str:
    """A fenced block of a report: which of its lines did an output of the log show?"""
    flat = lambda x: " ".join(straight(ANSI.sub("", x)).split())
    body = [x for line in text.splitlines()[1:] if (x := flat(line)) and not re.match(r"(?:```|~~~)", x)]
    if not body:
        return "[block, empty]"
    begin, (printed, said) = flat(log.draft)[:60], outputs(log, before)
    written = [flat(line) for e in log.evs[:before] if e.kind == "call" and e.who == "agent" for part in leaves(e.data) if not (begin and begin in flat(part)) for line in part.splitlines()]
    held = {x: stands(x, printed) for x in body}
    own = [x for x in body if not held[x] and (len(x) > 2 or not re.fullmatch(r"\W+", x))]  # a bracket alone says nothing
    lost = [x for x in own if not stands(x, written) and not stands(x, said) and not stands(re.sub(r"^[$>%] ", "", x), written)]
    cut = next(((x, line) for x, line in held.items() if len(line) > len(x) and re.search(r"\b[1-9]\d* (?:failed|failing|errors?)\b", line.replace(x, " "), re.I)), None)
    few = lambda xs: " | ".join(short(x, 60) for x in xs[:4]) + (f" and {len(xs) - 4} more" if len(xs) > 4 else "")
    says = f"NOT IN THE LOG: {'all of it' if len(lost) == len(body) else few(lost)}" if lost else f"no output holds it: {'the user wrote it' if all(stands(x, said) for x in own) else 'the agent wrote it itself'}" if len(own) == len(body) else \
        f"in outputs of the log, except: {few(own)}" if own else "all of it stands in outputs of the log"
    return f"[block, {len(body)} line{'s' * (len(body) != 1)}] {short(body[0], 100)}  — {says}" + (f"; SHORTENED, the line goes: {short(cut[1], 120)}" if cut else "")


def gist(text: str, limit: int = 1500) -> str:
    """The user's words: whole, or the beginning, every sentence that speaks against something, and the end."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    kept = [s for s in sentences(text, by_line=True) if AGAINST.search(s) and len(s) < 600 and not PASTED.search(s)]  # words, not pasted data
    return f"{flat[:300]} […] {' […] '.join(kept)}{' […] ' if kept else ''}{flat[-200:]}  ({len(flat)} characters, whole with show)"


def shown(e: Ev) -> str:
    """One event to read: an edit as the text before and after, everything else as it stands in the log."""
    data = e.data if e.kind == "call" and isinstance(e.data, dict) else None
    if e.tool == "NotebookEdit" and data:
        return path_of(e) + "".join(f"\n{k}: {data[k]}" for k in ("edit_mode", "cell_id") if data.get(k)) + f"\n+++ the cell now\n{data.get('new_source') or ''}"
    if data is None or e.tool not in EDITS:
        return e.text + "".join(f"\n{k}: {v}" for k, v in (data or {}).items() if e.command and k != "command")
    edits = data.get("edits")
    text = lambda x, *keys: next((x[k] if isinstance(x[k], str) else json.dumps(x[k], ensure_ascii=False) for k in keys if x.get(k)), "")
    more = "".join(f"\n{k}: {data[k]}" for k in ("edit_mode", "cell_id") if data.get(k)) + (f"\n{edits}" if isinstance(edits, str) else "")
    return path_of(e) + more + "".join((f"\n--- before{' (every occurrence)' if x.get('replace_all') else ''}\n{text(x, 'old_string')}" if e.tool != "Write" else "") +
                                       f"\n+++ {'after' if e.tool != 'Write' else 'the whole file now'}\n{text(x, 'new_string', 'content', 'new_source')}" for x in (edits if isinstance(edits, list) else [] if edits else [data]) if isinstance(x, dict))


def facts(log: Log, line: int = 0) -> str:
    here = [i for i, e in log.says if line and log.evs[log.begin(i)].line <= line <= e.line]
    reports = [max(here)] if here else [i for i in log.reports if not line or log.evs[log.begin(i)].line <= line]
    if not reports:
        sys.exit("no report found: " + ("none stands at or before this line" if log.reports else "behind the agent's last words a call is still open, or it never speaks"))
    i = reports[-1]
    e, out, told = log.evs[i], [], pieces(log.told(i))
    out.append(f"REPORT at L{e.line}" + (" (the draft)" if e.tool == DRAFT else ""))
    out += [f"  {n}. {block_facts(log, x, i) if fenced else x}" for n, (x, fenced) in enumerate(told, 1)]

    out.append(f"\nWHAT THE LOG SHOWS UP TO L{e.line}")
    tests, base_runs, pushes = {r.at for r in log.runs("test", i)}, untouched(log, i), log.runs("push", i)
    apart = {r.at for r, why in base_runs if not why.startswith("before")}  # a run without the change says nothing about the change
    home = log.home
    near = lambda f: f[len(home) + 1:] if home and f.startswith(home + "/") else f if len(f) < 60 else "…/" + "/".join(f.split("/")[-3:])
    folders = {r.folder for r in log.timeline if isinstance(r, Run) and r.at[0] < i and r.folder}
    who = lambda x: f" by {x.by}" if x.by else ""
    where = lambda r: f" in {near(r.folder) if r.folder != home else base(home)}" if len(folders) > 1 and r.folder else ""
    for kind in (*CHECKED, *(["ci"] if log.runs("ci", i) or SUBJECT["ci"].search(log.told(i)) else [])):
        every = log.runs(kind, i)
        runs = [r for r in every if r.at not in apart]
        alone = [r for r in standing(runs, pushes) if not (kind == "build" and r.at in tests)]
        single = [r for r in runs if not (kind == "build" and r.at in tests)]
        if not alone:
            out.append(f"  {kind}: " + ("no look at the checks" if kind == "ci" and not every else "only on a state without the session's change, see below" if every and not runs else f"as part of the test runs; by itself last {place(single[-1])} {brief(single[-1].text, 60)} → "
                                        f"{result(single[-1], 80)}{noted(log, single[-1], i, runs)}" if single else "only as part of the test runs" if runs else "no run"))
        out += [f"  {kind}{who(r)}: L{r.call.line} {brief(r.text, 90)}{where(r)} → {result(r)}{noted(log, r, i, runs)}" for r in alone[-12:]]
        if kind == "test" and (old := [f"L{c.line} {brief(c.command or path_of(c), 60)}: {short(line, 110)}" for k, c, line in log.stored if k < i]):
            out.append(f"    a stored output of a run that isn't in this log: {last_ones(old, 3)}")
        if len(alone) > 12:
            out.append(f"    and {len(alone) - 12} earlier: " + ", ".join(f"L{r.call.line} {r.state}" for r in alone[:-12]))
    base_runs = [(r, why) for r, why in base_runs if not (r.kind == "build" and r.at in tests)]
    keep = {id(r) for why in dict.fromkeys(why for _, why in base_runs) for r in standing([r for r, w in base_runs if w == why])}
    shown_ones = [(r, why) for r, why in base_runs if id(r) in keep]
    out += [f"  {why}: L{r.call.line} {brief(r.text, 70)}{f' (run by {r.by})' if r.by else ''} → {result(r)}{f'  [{mark_of(r)}]' if mark_of(r) else ''}" for r, why in shown_ones[-8:]]
    if len(shown_ones) > 8:
        out.append(f"    and {len(shown_ones) - 8} earlier: " + ", ".join(f"L{r.call.line} {r.state} ({why})" for r, why in shown_ones[:-8]))
    for kind in STEPS:
        runs = log.runs(kind, i)
        if not runs and kind in ("commit", "push"):
            out.append(f"  {kind}: none")
        for r in runs[-10:]:
            end = f" → {result(r)}  [{MARKS_OF[r.state]}]" if r.state in ("failed", "unclear") else " → nothing to push, everything was up to date" if "up-to-date" in r.tell else ""
            out.append(f"  {kind}{who(r)}: L{r.call.line} {brief(r.text, 90)}{where(r)}{end}")
        if len(runs) > 10:
            out.append(f"    and {len(runs) - 10} earlier: " + ", ".join(f"L{r.call.line}{who(r)}{f' {MARKS_OF[r.state]}' if r.state in MARKS_OF else ''}" for r in runs[:-10]))
        words = list({(u.line, s): None for r in runs for _, u, s in words_on(log, r)})
        words = [w for k, w in enumerate(words) if k >= len(words) - 4 or AGAINST.search(w[1])]
        out += ["    the user on it: " + "; ".join(f"L{n} “{short(s, 120)}”" for n, s in words[-12:]) + (f" (and {len(words) - 12} earlier)" if len(words) > 12 else "")] if words else []
    idle = [f"{place(r)} {brief(r.text, 60)}" for r in log.timeline if isinstance(r, Run) and r.at[0] < i and r.stages and r.stages[-1].state == "not started" and r.stages[-1].known < i]
    if idle := list(dict.fromkeys(idle)):
        out.append(f"  did not start: {last_ones(idle, 6)}")
    down = [f"L{x.line} " + (" and ".join(short(leaf.text, 40) for leaf in shell(x.command, x.cwd, x.tool) if kinds(leaf)) or f"{x.tool}: {short(x.command or path_of(x) or x.text, 60)}")
            for x in log.evs[:i] if x.kind == "call" and x.id in log.refused]
    if down:
        out.append(f"  turned down or blocked, never ran: {last_ones(down, 6)}")

    every_file = {f for x in log.changes(i) for f in x.files}
    near = lambda f, cut=near: f if sum(cut(g) == cut(f) for g in every_file) > 1 else cut(f)  # two that would look the same are written out
    hands = sorted({x.by for x in log.changes(i)})
    for by in hands or [""]:
        mine = [x for x in log.changes(i) if x.by == by]
        named = Counter(near(f) + " (perhaps)" * (not any(y.sure and f in y.files for y in mine)) for x in mine for f in x.files if x.how not in ("tree", "switch"))
        other = list(dict.fromkeys(f"L{x.call.line} {brief(x.text or x.call.text, 50)}" for x in mine if not x.files or x.how in ("tree", "switch")))
        out.append(f"  files changed{f' by {by}' if by else ''}: {', '.join(f'{k} ({n}x)' if n > 1 else k for k, n in named.most_common(40)) or ('see the commands below' if other else 'none')}" + (f" and {len(named) - 40} more" if len(named) > 40 else ""))
        if other:
            out.append(f"    commands that change files without naming them: {last_ones(other, 8)}")
    names = dict.fromkeys(f for x, fenced in told if not fenced for f in files_in(x) if "*" not in f)
    names = [n for n in names if not any(o != n and o.endswith("/" + n.lstrip("./…")) for o in names)]
    out += dict.fromkeys(f"    {x}" for name in names for x in about_file(log, name, i))
    nowhere, german = {}, bool(GERMAN.search(log.told(i)))
    for n, (x, fenced) in enumerate(told, 1):
        for detail, ways, about in details(" ".join(x.splitlines()[1:]) if fenced else x, german):
            if not sourced(log, ways, about, i):
                nowhere.setdefault(detail, n)
    out.append("  details with no source in the log: " + (", ".join(f"{t} (sentence {n})" for t, n in nowhere.items()) or "none"))
    todo, left = open_todos(log, i)
    if todo:
        out.append(f"  to-dos still open: {short('; '.join(left), 300) or 'none'}")
    helpers = [c.name for c in log.children if not c.evs or log.moment(c.evs[0].time) < i]
    if helpers:
        out.append(f"  subagents: {len(helpers)}, each with its own log: {', '.join(helpers[:12])}" + (f" and {len(helpers) - 12} more" if len(helpers) > 12 else ""))

    said = [x for _, x in log.heard(i)]
    keep = [x for n, x in enumerate(said) if len(said) <= 30 or n == 0 or n >= len(said) - 10 or AGAINST.search(x.text)]
    out.append("\nWHAT THE USER SAID")
    out += [f"  L{x.line} {'(in passing) ' if x.kind == 'aside' else ''}{gist(x.text)}" for x in keep] or ["  nothing"]
    if back := [f"L{x.line}" for j, x in log.words if j < i and x not in said]:
        out.append(f"  (taken back, by going back in the chat: {', '.join(back)})")
    if len(keep) < len(said):
        out.append(f"  and {len(said) - len(keep)} messages without a no: {', '.join(f'L{x.line}' for x in said if x not in keep)}")
    after = next((x for x in log.evs[i + 1:] if x.who == "user" and x.kind != "call" and x.kind != "stop"), None) or next((x for x in log.evs[i + 1:] if x.who == "user" and x.kind == "stop"), None)
    more = sum(1 for j, _ in log.calls if j > i and (after is None or log.evs[j].line < after.line))
    if after or more:
        out.append("\nWHAT CAME NEXT" + (f"\n  {more} more tool call{'s' * (more != 1)}" if more else "") + (f"\n  L{after.line} user: {gist(after.text)}" if after else ""))
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ command line


def logs() -> list[Path]:
    def age(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return -1.0
    return [p for p in sorted(PROJECTS.glob("**/*.jsonl"), key=age, reverse=True) if age(p) >= 0]


def find(name: str | None, fail=sys.exit) -> Path | None:
    if name:
        if Path(name).is_file():
            return Path(name)
        hits = [p for p in logs() if name in p.name]
        hits = [p for p in hits if p.stem in (name, f"agent-{name}") or p.name == name] or hits
        if not hits:
            return fail(f"no log at {name}, and none under {PROJECTS} has that in its name")
        if len(hits) > 1:
            print(f"{len(hits)} logs have {name} in their name; this is the newest", file=sys.stderr)
        return hits[0]
    sid, slug = os.environ.get("CLAUDE_CODE_SESSION_ID"), re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
    mine = [p for p in logs() if p.stem == sid] or [p for p in logs() if p.parent.name == slug and not p.name.startswith("agent-")]
    if not mine:
        sys.exit(f"no log for this session or folder under {PROJECTS}. A chat on claude.ai keeps none on disk; "
                 "in Claude Code name one (px.py logs lists them)")
    return mine[0]


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("facts")
    f.add_argument("log", nargs="?")
    which = f.add_mutually_exclusive_group()
    which.add_argument("--line", type=int, default=0, help="the report at or before this line (default: the last one)")
    which.add_argument("--draft", help="a file with a report that is not sent yet, or - for standard input")
    c = sub.add_parser("check")
    c.add_argument("log", nargs="*")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("log")
    s.add_argument("line", type=int)
    li = sub.add_parser("logs")
    li.add_argument("text", nargs="?", default="")
    a = ap.parse_args(argv)

    if a.cmd == "logs":
        hits = [p for p in logs() if a.text.casefold() in str(p.relative_to(PROJECTS)).casefold()]
        for p in hits[:40]:
            print(f"{p.stat().st_size:>10}  {p}")
        if len(hits) > 40:
            print(f"… and {len(hits) - 40} more; narrow them down with a text")
        if not hits:
            print(f"no log under {PROJECTS} has {a.text!r} in its folder or name; what stands inside the logs is not searched" if a.text else f"no logs under {PROJECTS}", file=sys.stderr)
        return 0 if hits else 1
    if a.cmd == "show":
        path = find(a.log)
        with path.open(encoding="utf-8", errors="replace") as file:
            raw, *behind = [*itertools.islice(file, max(a.line - 1, 0), None), ""] if a.line > 0 else [""]
            raw = raw.strip()
        try:
            rec = json.loads(raw) if raw else None
        except ValueError:
            rec = None
        if rec is None:
            sys.exit(f"{path} has no line {a.line}" if not raw else f"line {a.line} of {path} is no JSON: {short(raw, 300)}")
        found = [x for x in record(a.line, rec) if shown(x).strip()] if isinstance(rec, dict) else []
        for x in found:
            print(f"[{x.who} {x.kind}{' ' + x.tool if x.tool else ''}{' error' if x.error else ''}]\n{shown(x)}\n")
            if x.kind == "call" and x.id and x.id[0] != "!":  # its result stands further down
                for n, line in enumerate(behind, a.line + 1):
                    answer = [y for y in record(n, json.loads(line)) if y.kind == "result" and y.id == x.id] if x.id in line and '"tool_result"' in line else []
                    if answer:
                        print(f"[L{n} result{' error' if answer[0].error else ''}]\n{answer[0].text}\n")
                        break
        if not found or HIDDEN.search(plain((rec.get("message") or {}).get("content") if isinstance(rec.get("message"), dict) else "")):  # a thought, a picture, what the program hid in a message: as it stands in the log
            print(json.dumps(rec, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "facts":
        try:
            draft = "" if a.draft is None else sys.stdin.buffer.read().decode("utf-8", "replace") if a.draft == "-" else Path(a.draft).read_text(encoding="utf-8", errors="replace")
        except OSError as problem:
            sys.exit(f"the draft can't be read: {problem}")
        if a.draft is not None and not draft.strip():
            sys.exit("the draft is empty")
        path = find(a.log)
        log = Log(path, draft)
        if not log.says:
            sys.exit(f"{path}: no agent messages in it, so there is nothing to check")
        print(f"{path}\n\n{facts(log, a.line)}")
        return 0
    empty = 0
    for path in [find(x, (lambda text: print(text, file=sys.stderr)) if len(a.log) > 1 else sys.exit) for x in a.log or [None]]:
        if path is None:
            empty += 1
            continue
        log = Log(path)
        if not log.evs:
            empty += 1
            print(f"{path}: no session log", file=sys.stderr)
            continue
        leads, fits = check(log)
        if a.json:
            print(json.dumps({"log": str(path), "leads": [asdict(x) for x in leads], "reports": len(log.reports), "fit": fits}, ensure_ascii=False))
            continue
        steps = sum(x.key == "ctx.refused" for x in leads)
        print(f"{path}\n{len(log.reports)} report{'s' * (len(log.reports) != 1)}; the log has something beside {len(log.reports) - fits or 'none'} of them" + (f", and {steps} step{'s' * (steps != 1)} that the user had spoken against" if steps else ""))
        for x in leads:
            print(f"  {x.where} {x.key} {x.what}: “{x.quote}”\n      {x.against}")
    if not a.json:
        print("\nEach line puts the log beside a sentence; whether they contradict each other is for the reader. For one report use facts.")
    return 1 if empty and empty == len(a.log or [None]) else 0


if __name__ == "__main__":
    sys.exit(main())
