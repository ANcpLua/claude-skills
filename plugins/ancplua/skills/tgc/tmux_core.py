"""Agents in windows of a private tmux server, for crew's workers and tgc's fleet: one environment allowlist, a window
that keeps its last screen, a mark on every process an agent starts, and a stop that ends them all except the servers
other sessions share.

This file is kept byte for byte in two skill folders of ANcpLua/claude-skills, plugins/crew/skills/crew/scripts/ and
plugins/ancplua/skills/tgc/, so that each folder works as a plain copy; scripts/check_skills.py there fails when the
copies differ. Change one, copy it over the other, and run crew's tests and tgc's verify.py. The design, its
decisions and their dates are in docs/specs/crew.md of that repository (One tmux core).
"""
from __future__ import annotations

import os
import re
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

# The core's own defaults, beside crew's DEFAULTS. None has a flag: they keep the tools from waiting forever on tmux
# or ps, or are fixed when the tmux server starts.
DEFAULTS = {
    "tool_timeout": 60.0,  # seconds a call of tmux, ps or another tool may take
    "signal_wait": 3.0,  # seconds end_window waits after SIGTERM, and again after SIGKILL
    "window": ("200", "50"),  # columns and rows of the windows, set when the tmux server starts
}

# The only variables an agent's window takes from the caller: it runs on the sign-in under its own identity, never
# the caller's, and carries no other tool's mark. TERM comes from tmux (ENTER); the caller adds its mark.
KEEP_ENV = ("HOME", "USER", "LOGNAME", "SHELL", "LANG", "PATH", "TMPDIR")
# The window starts with sh, which reads the TERM tmux gave the pane before `env -i` clears everything else: the
# caller's TERM names the caller's terminal, not tmux's.
ENTER = 'exec /usr/bin/env -i "TERM=$TERM" "$@"'
WINDOW_FORMAT = "#{window_name}\t#{pane_dead}\t#{pane_dead_status}\t#{pane_pid}"

# Shared servers and per-user daemons: an agent that starts one first passes its mark on to it, but it outlives
# the agent to serve every later session, and ending it would break their builds or connections. Each is
# (what it is, its program's file name, a pattern its arguments match or None, whether it counts only when it runs
# on its own), matched on the program and not on the whole command line, because an agent's command line carries
# its order. Running on its own means that its parent is none of the agent's processes (launchd, or a subreaper on
# Linux) and that it was not one of the window's processes: below the agent the same command line is a tmux
# client or the agent's own ssh.
SHARED = (
    # A tmux server keeps the command line of the client that started it: tmux's setproctitle only sets the short
    # process name on Linux (prctl) and nothing on macOS (docs/specs/crew.md, Fourth review).
    ("tmux server", r"tmux", None, True),
    ("Roslyn compiler server", r"VBCSCompiler", None, False),
    ("Roslyn compiler server", r"dotnet", r"(?:^|[\s/])VBCSCompiler\.dll(?:\s|$)", False),
    ("MSBuild node", r"MSBuild|dotnet", r"(?:^|\s)[/-]nodemode:", False),
    ("Razor compiler server", r"dotnet", r"(?:^|[\s/])rzc\.dll(?:\s|$)", False),
    ("Gradle daemon", r"java", r"\bGradleDaemon\b", False),
    ("Kotlin daemon", r"java", r"\bKotlinCompileDaemon\b", False),
    ("gpg-agent", r"gpg-agent|keyboxd|scdaemon|dirmngr", None, False),
    ("ssh-agent", r"ssh-agent", None, False),
    ("ssh connection master", r"ssh:?", r"\[mux\]|Control(?:Master|Persist)|(?:^|\s)-M(?:\s|$)", True),
    ("git fsmonitor daemon", r"git", r"^fsmonitor--daemon(?:\s|$)", False),
    # The server that every agy chat of this Mac shares: with sharedServer "auto-start" the first agy that needs it
    # starts it, also from an agent's shell, and ending it ends every chat on it. An agy with an order
    # (-p, -i) is none: the order can speak of a server run too.
    ("agy server", r"agy", r"^(?!(?:.*\s)?-(?:[pi]|-print|-prompt\S*)[=\s])(?:.*\s)?server\s+run(?:\s|$)", False),
)


# --- pure parts ------------------------------------------------------------------------------------------------

def clean_env(environ) -> dict[str, str]:
    return {k: environ[k] for k in KEEP_ENV if environ.get(k)}


def tool_env(environ) -> dict[str, str]:
    """The environment of the tools an agent's caller runs (tmux, agent-mail, agy): the clean one with the caller's
    TERM. A tmux server takes the environment of the client that starts it and hands it to every session it runs
    later, so a server started this way carries no chat's identity and no mark."""
    return clean_env(environ) | {"TERM": environ.get("TERM") or "xterm-256color"}


def window_argv(env: dict[str, str], script: str, args, *, tool: str, role: str) -> list[str]:
    """What a tmux window runs: tmux's TERM and nothing but env (ENTER), then zsh, which reads ~/.zshenv, running
    script with args as $1, $2, ... Every value reaches the shell as an argument, so nothing is quoted by hand. tool
    and role name the two shells ($0) in ps, as `crew-env` and `crew-worker`."""
    argv = ["/bin/sh", "-c", ENTER, f"{tool}-env", *[f"{k}={v}" for k, v in env.items()], "/bin/zsh", "-c", script,
            f"{tool}-{role}", *[str(a) for a in args]]
    if split := [a for a in argv if a.endswith(";")]:
        raise SystemExit(f"{tool}: {split[0]!r} ends in ';', which would split tmux's command")
    return argv


def window_rows(listing: str) -> dict[str, dict]:
    """window name -> {dead, status, pid}, from `tmux list-windows -F WINDOW_FORMAT`."""
    rows = {}
    for line in listing.splitlines():
        name, dead, status, pid = (line.split("\t") + ["", "", "", ""])[:4]
        rows[name] = {"dead": dead == "1", "status": status, "pid": int(pid) if pid.isdigit() else None}
    return rows


def descendants(ps_lines, roots) -> set[int]:
    """roots and every process below them, from `ps -A -o pid=,ppid=` lines."""
    children: dict[int, list[int]] = {}
    for line in ps_lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = set(), list(roots)
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.add(pid)
            todo.extend(children.get(pid, []))
    return found


def parents(ps_lines) -> dict[int, int]:
    """pid -> parent pid, from `ps -A -o pid=,ppid=` lines."""
    found = {}
    for line in ps_lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            found[int(parts[0])] = int(parts[1])
    return found


def ancestors(ps_lines, pid: int) -> set[int]:
    """pid and every process above it, from `ps -A -o pid=,ppid=` lines."""
    parent = parents(ps_lines)
    found = set()
    while pid > 1 and pid not in found:
        found.add(pid)
        pid = parent.get(pid, 0)
    return found


def start_times(ps_lines) -> dict[int, str]:
    """pid -> start time, from `ps -A -o pid=,lstart=` lines. A pid with the same start time is the same process."""
    found = {}
    for line in ps_lines:
        pid, _, start = line.strip().partition(" ")
        if pid.isdigit() and start.strip():
            found[int(pid)] = " ".join(start.split())
    return found


def programs(command: str) -> list[tuple[str, str]]:
    """(program file name, its arguments) for a command line: by its first word and, when the words before its
    first option are one existing file whose path has spaces (/Applications/Android Studio.app/.../java), by that."""
    words = command.split()
    found = [(Path(words[0]).name, " ".join(words[1:]))] if words else []
    head, dash, tail = command.partition(" -")
    if dash and " " in head.strip() and os.path.isfile(head.strip()):
        found.append((Path(head.strip()).name, "-" + tail))
    return found


def shared_server(command: str, on_its_own: bool) -> str | None:
    """What a shared server or daemon is (SHARED), by its command line and whether it runs on its own, or None.
    end_window leaves these, and everything below them, running, and names them."""
    for program, arguments in programs(command):
        for label, name, pattern, alone in SHARED:
            if (re.fullmatch(name, program) and (pattern is None or re.search(pattern, arguments))
                    and (on_its_own or not alone)):
                return label
    return None


def commands(ps_lines) -> dict[int, str]:
    """pid -> command line, from `ps -A -o pid=,ppid=,command=` lines."""
    found = {}
    for line in ps_lines:
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit():
            found[int(parts[0])] = parts[2]
    return found


def marked_in_ps(ps_lines, mark: str) -> set[int]:
    """The pids whose `ps -E -ww -o pid=,command=` line (macOS: the command, then the environment) holds mark."""
    pattern = re.compile(r"(?:^|\s)" + re.escape(mark) + r"(?:\s|$)")
    found = set()
    for line in ps_lines:
        pid, _, rest = line.strip().partition(" ")
        if pid.isdigit() and pattern.search(rest):
            found.add(int(pid))
    return found


def select_processes(table, marked, roots, own, server: int | None) -> tuple[set[int], dict[int, str], set[int]]:
    """(the pids to end, pid -> shared server left running, the pids left in doubt), from `ps -A -o
    pid=,ppid=,command=` lines: the marked processes, the window's (roots) and every process below one, except
    the agents' tmux server, the caller itself and its callers, and shared servers with what runs below them. The tmux
    server is the parent of every agent's window, so it is no agent's process, whatever its command line or
    environment carries."""
    marked, roots = set(marked) - {server}, set(roots) - {server}
    candidates = descendants(table, marked | roots) - set(own) - {server}
    names, parent = commands(table), parents(table)
    # The window's processes: roots are the window's processes as they were before the interrupt, so one of them
    # that runs under launchd now lost its parent in the stop and was started by the agent in the window.
    window = descendants(table, roots)
    shared = {}
    for pid in candidates:
        on_its_own = parent.get(pid) not in candidates and pid not in window
        if label := shared_server(names.get(pid, ""), on_its_own):
            shared[pid] = label
    take = candidates - descendants(table, shared)
    if "tmux server" not in shared.values():
        return take, shared, set()
    # A tmux server hands the environment of the client that started it to every session it runs later, other
    # agents' too, so outside the window's own processes the mark no longer tells whose a process is.
    return take & window, shared, take - window


# --- the tools the core stands on: tmux and ps -------------------------------------------------------------------

def run(argv: list[str], *, env: dict[str, str] | None = None,
        timeout: float = DEFAULTS["tool_timeout"]) -> subprocess.CompletedProcess:
    """A command's result; a tool that is missing or hangs is a failed result, not an exception. It gets no stdin: with a
    terminal there, tmux wants to know the caller's TERM also for a detached window and refuses one it has no entry for.
    A byte that is no UTF-8 (a source file in an old encoding, another program's argument) shows as a question mark."""
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", env=env,
                              timeout=timeout)
    except OSError as error:
        return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]}: {error}")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"{argv[0]}: no answer in {timeout:g} s")


def failure(done: subprocess.CompletedProcess) -> str:
    return " ".join((done.stderr or done.stdout or f"exit {done.returncode}").split())[:200]


def socket_answers(path: Path) -> bool:
    """Whether a server listens on the socket file. Only a refused connection counts as none."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.connect(str(path))
        return True
    except ConnectionRefusedError:
        return False
    except OSError:
        return True
    finally:
        probe.close()


def worker_processes(mark: str | None, roots=(), server: int | None = None) \
        -> tuple[dict[int, str], dict[int, str], dict[int, str]]:
    """(pid -> start time, pid -> shared server left running, pid -> command left in doubt): every process whose
    environment holds mark, roots, and every process below one, as select_processes sorts them. macOS's ps shows no
    environment for Apple's own programs (/bin/sleep, /bin/zsh), so those count through their parent or the
    window's processes; one whose parent ended before the stop goes unseen."""
    starts = start_times(run(["ps", "-A", "-o", "pid=,lstart="]).stdout.splitlines())
    hits: set[int] = set()
    if mark and Path("/proc/self/environ").exists():
        want = mark.encode()
        for folder in Path("/proc").iterdir():
            if folder.name.isdigit():
                try:
                    if want in (folder / "environ").read_bytes().split(b"\0"):
                        hits.add(int(folder.name))
                except OSError:
                    pass
    elif mark:
        hits |= marked_in_ps(run(["ps", "-A", "-E", "-ww", "-o", "pid=,command="]).stdout.splitlines(), mark)
    table = run(["ps", "-A", "-ww", "-o", "pid=,ppid=,command="]).stdout.splitlines()
    take, shared, doubt = select_processes(table, hits, roots, ancestors(table, os.getpid()), server)
    if take - set(starts):
        # Started after the first read of start times: a second read, after the table, names them too.
        starts = start_times(run(["ps", "-A", "-o", "pid=,lstart="]).stdout.splitlines()) | starts
    names = commands(table)
    return {pid: starts[pid] for pid in take if pid in starts}, shared, {pid: names.get(pid, "?") for pid in doubt}


def still_running(procs: dict[int, str]) -> dict[int, str]:
    """The processes of procs that run on: same pid, same start time, so a reused pid is never taken for one."""
    now = start_times(run(["ps", "-A", "-o", "pid=,lstart="]).stdout.splitlines())
    return {pid: start for pid, start in procs.items() if now.get(pid) == start}


def wait_gone(procs: dict[int, str], seconds: float) -> dict[int, str]:
    end = time.monotonic() + seconds
    while (left := still_running(procs)) and time.monotonic() < end:
        time.sleep(0.3)
    return left


class Ended(NamedTuple):
    """What end_window did: the processes that still run (pid -> start time), what it has to say, and whether
    something stayed (the window, a process, or processes it left in doubt)."""
    left: dict[int, str]
    notes: list[str]
    failed: bool


class Server:
    """A tmux server of its own on socket `name`, run by tool (crew, tgc), which names its start window and its
    messages. tmpdir is the folder tmux keeps the socket in (TMUX_TMPDIR) when the caller names one; tool_env drops
    the variable, so without it the socket is in tmux's default folder."""

    def __init__(self, name: str, tool: str, tmpdir: str | None = None):
        self.name, self.tool, self.tmpdir = name, tool, tmpdir or None
        # The session's first window, which runs `true` and carries no mark. On macOS the tmux server keeps the
        # command line of the client that started it for its whole life, and end_window reads command lines for the
        # mark, so no agent's command may start the server.
        self.start = f"{tool}-start"

    def tmux(self, *args: str) -> subprocess.CompletedProcess:
        # Its own socket and no config file, so Alexander's tmux server stays out of it.
        folder = {"TMUX_TMPDIR": self.tmpdir} if self.tmpdir else {}
        return run(["tmux", "-L", self.name, "-f", "/dev/null", *args], env=tool_env(os.environ) | folder)

    @property
    def socket_path(self) -> Path:
        return Path(self.tmpdir or "/tmp") / f"tmux-{os.getuid()}" / self.name

    def windows(self, session: str) -> dict[str, dict]:
        done = self.tmux("list-windows", "-t", f"={session}", "-F", WINDOW_FORMAT)
        if done.returncode in (124, 127):  # tmux missing or hanging is no empty server
            raise SystemExit(f"{self.tool}: {failure(done)}")
        return window_rows(done.stdout) if done.returncode == 0 else {}

    def pid(self, session: str) -> int | None:
        """The pid of the tmux server, or None when none runs."""
        done = self.tmux("display-message", "-p", "-t", f"={session}", "#{pid}")
        value = done.stdout.strip()
        return int(value) if done.returncode == 0 and value.isdigit() else None

    def open_window(self, session: str, name: str, argv: list[str]) -> subprocess.CompletedProcess:
        """A detached window name in session running argv, starting server and session when they don't run yet.
        remain-on-exit is set in the same call: set by a second call, a window whose command exits at once is gone
        before its last screen can be read (tmux 3.8a, 2026-12-11). A new server starts with the start window, which
        keeps the session until the agent's window exists, so no agent's command line becomes the server's."""
        def keep(window):
            return ";", "set-option", "-w", "-t", f"={session}:={window}", "remain-on-exit", "on"
        started = self.tmux("has-session", "-t", f"={session}").returncode != 0
        if started:
            width, height = DEFAULTS["window"]
            done = self.tmux("new-session", "-d", "-s", session, "-n", self.start, "-x", width, "-y", height, "true",
                             *keep(self.start))
        if not started or done.returncode == 0:
            done = self.tmux("new-window", "-d", "-t", f"={session}:", "-n", name, *argv, *keep(name))
        if started:
            self.tmux("kill-window", "-t", f"={session}:={self.start}")
        return done

    def end_window(self, session: str, name: str, mark: str | None, *, grace: float, interrupt: bool = True,
                   earlier: dict[int, str] | None = None) -> Ended:
        """End window name and every process of its agent: those that carry mark, the window's, earlier (what a
        stop before left running, pid -> start time) and every process below one; shared servers and daemons
        (SHARED) stay with what runs below them. With interrupt the agent gets Ctrl-c first and grace seconds to
        end; its processes get grace seconds after the window ends before SIGTERM."""
        notes, failed = [], False
        win = self.windows(session).get(name)  # read again: an earlier stop may have taken a while
        server = self.pid(session)
        # The window's processes, taken before the interrupt while the window still holds them, count with the
        # marked ones: ps shows no environment for Apple's programs on macOS (the window's zsh, tee), and an agent
        # without a mark (another launcher's, or an older record) has nothing else to follow them by.
        pane = win["pid"] if win and not win["dead"] and win["pid"] else None
        tree, _, _ = worker_processes(None, [pane], server) if pane else ({}, {}, {})
        tree |= earlier or {}
        if win is not None:
            if not win["dead"] and interrupt:
                # Gently first, so heavy slots, child processes and the agent's own end hooks get their turn. A
                # pane someone scrolled is in copy mode, where Ctrl-c only leaves that mode.
                self.tmux("send-keys", "-t", f"={session}:={name}", "-X", "cancel")
                self.tmux("send-keys", "-t", f"={session}:={name}", "C-c")
                end = time.monotonic() + grace
                while time.monotonic() < end and not self.windows(session).get(name, {"dead": True})["dead"]:
                    time.sleep(0.3)
            killed = self.tmux("kill-window", "-t", f"={session}:={name}")
            if killed.returncode and name in self.windows(session):
                failed = True
                notes.append(f"the window stayed: tmux kill-window failed: {failure(killed)}")
        left: dict[int, str] = {}
        spared: dict[int, str] = {}
        doubt: dict[int, str] = {}
        # Two rounds end the processes: the second catches one a marked process started while the first was being
        # ended. A third only looks, for one started during the second; what it finds still runs, and the stop fails.
        for rounds in range(3):
            roots = list(still_running(tree))
            found, shared, unsure = worker_processes(mark, roots, server) if mark or roots else ({}, {}, {})
            spared |= shared
            doubt |= unsure
            if rounds == 2:
                left |= wait_gone(found, DEFAULTS["signal_wait"])
                break
            procs = wait_gone(found, grace if rounds == 0 else 0)
            for sig in (signal.SIGTERM, signal.SIGKILL):
                for pid in still_running(procs):
                    try:
                        os.kill(pid, sig)
                    except OSError as error:
                        notes.append(f"{sig.name} to {pid}: {error.strerror}")
                procs = wait_gone(procs, DEFAULTS["signal_wait"])
            left |= procs
        if spared:
            notes.append("left running, shared with other sessions: "
                         + ", ".join(f"{label} {pid}" for pid, label in sorted(spared.items())))
        if doubt:
            failed = True
            notes.append("left running, as they carry the mark but may be other sessions' (a tmux server started there "
                         "passes the mark on): " + ", ".join(f"{pid} {' '.join(command.split())[:60]}"
                                                           for pid, command in sorted(doubt.items())))
        if left:
            failed = True
            notes.append(f"processes {sorted(left)} still run")
        if not mark:
            notes.append("no process mark; followed the window's processes" if pane or earlier else
                         "no process mark and no running window; no process was looked for")
        return Ended(left, notes, failed)

    def remove_dead_socket(self, wait: float = 0.0) -> bool:
        """Remove the server's socket file once no server answers on it: tmux leaves an ended server's socket file
        behind (docs/specs/crew.md, Built to last). A refused connection means no server uses the file; wait gives
        a server that is ending that many seconds. Whether the file went."""
        path, end = self.socket_path, time.monotonic() + wait
        while path.is_socket() and socket_answers(path) and time.monotonic() < end:
            time.sleep(0.1)
        if path.is_socket() and not socket_answers(path):
            path.unlink(missing_ok=True)
            return True
        return False
