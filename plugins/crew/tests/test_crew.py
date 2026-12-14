#!/usr/bin/env python3
"""Tests for plugins/crew/scripts/crew: the pure parts first, then a real tmux server on a private socket with fake
claude, agy and agent-mail in a throwaway HOME, so no test spends usage or touches the real HOME, roster or tmux.

Run from the repository: python3 -B -m unittest discover -s plugins/crew/tests -v   (the tmux test needs tmux and zsh)
"""
from __future__ import annotations

import atexit
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

CREW = Path(__file__).resolve().parents[1] / "scripts" / "crew"
# crew reads HOME and its socket when it loads: the in-process tests never reach the real ones.
os.environ["HOME"] = tempfile.mkdtemp(prefix="crew-unit-")
atexit.register(shutil.rmtree, os.environ["HOME"], True)
os.environ["CREW_SOCKET"] = f"crew-unit-{os.getpid()}"


def load():
    loader = importlib.machinery.SourceFileLoader("crew_cli", str(CREW))
    spec = importlib.util.spec_from_loader("crew_cli", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


crew = load()


class OrderText(unittest.TestCase):
    def test_adds_worker_and_report_lines(self):
        text = crew.order_text("Fix the build.\n\n", "worker3", "coord1")
        self.assertEqual(text, "Fix the build.\n\nWorker: worker3\nReport to: @coord1\n")

    def test_keeps_the_orders_own_report_line(self):
        for line in ("Report to: @orchestrator1", "**Report to:** @orchestrator1", "> Bericht an: @orchestrator1",
                     "report-to: @orchestrator1"):
            with self.subTest(line=line):
                text = crew.order_text(f"Do it.\n{line}\n", "worker1", "@other")
                self.assertNotIn("@other", text)
                self.assertTrue(text.endswith("Worker: worker1\n"))

    def test_a_mention_is_no_report_line(self):
        text = crew.order_text("Ask @orchestrator1 about the report to them.", "worker1", "@coord1")
        self.assertTrue(text.endswith("Report to: @coord1\n"))

    def test_needs_a_target_and_an_order(self):
        with self.assertRaises(SystemExit):
            crew.order_text("Do it.", "worker1", None)
        with self.assertRaises(SystemExit):
            crew.order_text("  \n", "worker1", "@coord1")
        with self.assertRaises(SystemExit):
            crew.order_text("Do it.", "worker1", "two words")


class AgentArgv(unittest.TestCase):
    def test_claude(self):
        argv = crew.agent_argv(False, None, None, "sid-1", "worker2")
        self.assertEqual(argv[0], "claude")
        self.assertEqual(argv[-1], "-p")
        self.assertEqual(argv[argv.index("--model") + 1], crew.DEFAULTS["claude_model"])
        self.assertEqual(argv[argv.index("--session-id") + 1], "sid-1")
        self.assertEqual(argv[argv.index("--name") + 1], "worker2")
        self.assertIn("--dangerously-skip-permissions", argv)
        self.assertNotIn("--effort", argv)
        self.assertEqual(crew.agent_argv(False, "sonnet", "high", "s", "w")[-3:], ["--effort", "high", "-p"])

    def test_neon(self):
        argv = crew.agent_argv(True, None, None, "unused", "worker2")
        self.assertEqual(argv[0], "agy")
        # agy takes the prompt as the value of -p; the window attaches it as -p=PROMPT.
        self.assertNotIn("-p", argv)
        self.assertEqual(argv[argv.index("--model") + 1], crew.DEFAULTS["neon_model"])
        self.assertEqual(argv[argv.index("--effort") + 1], crew.DEFAULTS["neon_effort"])
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertNotIn("--name", argv)

    def test_values_that_would_split_a_tmux_command_are_refused(self):
        for bad in ("opus;", "a b", "-x"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                crew.agent_argv(False, bad, None, "s", "w")


class WindowArgv(unittest.TestCase):
    ENV = {"HOME": "/h", "PATH": "/bin", "USER": "u", "CLAUDE_CODE_SESSION_ID": "caller", "TMUX": "/tmp/x,1,0",
           "ANTIGRAVITY_CONVERSATION_ID": "caller", "ANTHROPIC_API_KEY": "k", "LANG": "C.UTF-8"}
    MARK = "CREW_WORKER=worker1/t0k"

    def pairs(self, argv):
        end = argv.index("/bin/zsh")
        return dict(p.split("=", 1) for p in argv[2:end])

    def test_claude_gets_a_clean_environment_the_skip_variable_and_the_mark(self):
        argv = crew.window_argv(False, ["claude", "-p"], Path("/s/w.log"), Path("/s/w.order.txt"), Path("/w/C#x"),
                                self.MARK, self.ENV)
        self.assertEqual(argv[:2], ["/usr/bin/env", "-i"])
        env = self.pairs(argv)
        self.assertEqual(set(env) - set(crew.KEEP_ENV), set(crew.CLAUDE_SKIP) | {"CREW_WORKER"})
        self.assertEqual((env["HOME"], env["CREW_WORKER"]), ("/h", "worker1/t0k"))
        zsh = argv.index("/bin/zsh")
        # The folder is an argument for cd, so tmux never sees it as an option it expands.
        self.assertEqual(argv[zsh + 1:zsh + 7],
                         ["-c", crew.RUN_CLAUDE, "crew-worker", "/s/w.log", "/s/w.order.txt", "/w/C#x"])
        self.assertEqual(argv[-2:], ["claude", "-p"])

    def test_neon_gets_no_skip_variable_and_a_renderer(self):
        argv = crew.window_argv(True, ["agy"], Path("/s/w.log"), Path("/s/w.order.txt"), Path("/w"), self.MARK,
                                self.ENV, python="/py", crew=Path("/c/crew"))
        self.assertEqual(set(self.pairs(argv)) - set(crew.KEEP_ENV), {"CREW_WORKER"})
        zsh = argv.index("/bin/zsh")
        self.assertEqual(argv[zsh + 2:zsh + 9],
                         [crew.RUN_NEON, "crew-worker", "/s/w.log", "/s/w.order.txt", "/w", "/py", "/c/crew"])

    def test_no_argument_ends_a_tmux_command(self):
        for neon in (False, True):
            argv = crew.window_argv(neon, crew.agent_argv(neon, None, None, "s", "worker1"), Path("/s/l"),
                                    Path("/s/o"), Path("/w"), self.MARK, self.ENV)
            self.assertFalse([a for a in argv if a.endswith(";")])
        with self.assertRaises(SystemExit):
            crew.window_argv(False, ["claude", "-p"], Path("/s/l"), Path("/s/o"), Path("/w/odd;"), self.MARK, self.ENV)


class NextNumber(unittest.TestCase):
    def test_counts_above_everything_taken(self):
        roster = [{"address": "worker4"}, {"address": "neon-x", "aliases": ["worker6"]}, {"label": "worker2"}]
        self.assertEqual(crew.next_number("2026-12-14", "", ["_", "worker1"], roster, set()), 7)
        self.assertEqual(crew.next_number("2026-12-14", "", [], [], {"worker9"}), 10)

    def test_the_counter_holds_for_its_day_only(self):
        self.assertEqual(crew.next_number("2026-12-14", "2026-12-14 5\n", [], [], set()), 6)
        self.assertEqual(crew.next_number("2026-12-15", "2026-12-14 5\n", [], [], set()), 1)

    def test_only_exact_names_count(self):
        names = ["worker", "worker0", "worker1x", "coworker3", "@worker2", None]
        self.assertEqual(crew.worker_numbers(names), {2})


class Roster(unittest.TestCase):
    ROSTER = [{"harness": "claude", "session": "AAA", "address": "worker1", "reportTo": "@c", "reported": True},
              {"harness": "agy", "session": "bbb", "address": "neon-x", "reportTo": "@c", "reported": False},
              {"harness": "claude", "session": "ccc", "address": "plain"}]

    def test_entry_by_harness_and_session(self):
        self.assertEqual(crew.roster_entry(self.ROSTER, "claude", "aaa")["address"], "worker1")
        self.assertIsNone(crew.roster_entry(self.ROSTER, "claude", "bbb"))
        self.assertIsNone(crew.roster_entry(self.ROSTER, "agy", None))

    def test_report_state(self):
        states = [crew.report_state(crew.roster_entry(self.ROSTER, h, s))
                  for h, s in (("claude", "aaa"), ("agy", "bbb"), ("claude", "ccc"), ("claude", "zzz"))]
        self.assertEqual(states, ["reported to @c", "owes @c a report", "no work order seen", "not in agent-mail yet"])

    def test_leave_target_names_the_inbox_without_doubt(self):
        self.assertEqual(crew.leave_target({"address": "worker2", "ref": "a01c5e"}), "@worker2 [a01c5e]")
        self.assertEqual(crew.leave_target({"address": "neon-x"}), "@neon-x")

    def test_conversation_id_from_stream_json(self):
        lines = ["warning: something\n", '{"event":"step_update"}\n',
                 '{"event":"init","conversation_id":"4DB12805-D19C","init":{}}\n']
        self.assertEqual(crew.conversation_id(lines), "4db12805-d19c")
        self.assertIsNone(crew.conversation_id(["not json\n", '["init"]\n']))


class Processes(unittest.TestCase):
    PS = ["  1 0", " 10 1", " 11 10", " 12 11", " 13 10", " 20 1", "garbage"]

    def test_descendants(self):
        self.assertEqual(crew.descendants(self.PS, [10]), {10, 11, 12, 13})
        self.assertEqual(crew.descendants(self.PS, [11, 20]), {11, 12, 20})
        self.assertEqual(crew.descendants(self.PS, [99]), {99})

    def test_ancestors(self):
        self.assertEqual(crew.ancestors(self.PS, 12), {12, 11, 10})

    def test_start_times(self):
        lines = ["  412 Mon Dec 14 23:01:42 2026", "9 Tue  Dec  1 01:02:03 2026", "x y", "77"]
        self.assertEqual(crew.start_times(lines), {412: "Mon Dec 14 23:01:42 2026", 9: "Tue Dec 1 01:02:03 2026"})

    def test_shared_servers(self):
        self.assertEqual(crew.shared_server("tmux -L tgc -f /dev/null new-session -d"), "tmux server")
        self.assertEqual(crew.shared_server("/opt/homebrew/bin/tmux attach"), "tmux server")
        self.assertEqual(crew.shared_server("dotnet /sdk/Roslyn/bincore/VBCSCompiler.dll -pipename:x"),
                         "Roslyn compiler server")
        self.assertEqual(crew.shared_server("dotnet /sdk/MSBuild.dll /nologo /nodemode:1 /nodeReuse:true"),
                         "MSBuild node")
        for command in ("claude -p -- run tmux ls", "agy -p=fix the tmux test", "sleep 30", ""):
            self.assertIsNone(crew.shared_server(command))

    def test_commands(self):
        self.assertEqual(crew.commands([" 5 1 tmux -L x", "7 5 /bin/zsh -c 'a b'", "bad"]),
                         {5: "tmux -L x", 7: "/bin/zsh -c 'a b'"})

    def test_marked_in_ps(self):
        mark = "CREW_WORKER=worker3/ab12"
        lines = [f" 31 /usr/bin/python3 x.py HOME=/h {mark} PATH=/bin",
                 f" 32 claude -p HOME=/h {mark}",
                 f" 33 grep {mark}x",
                 " 34 sleep 30",
                 f" 35 node HOME=/h CREW_WORKER=worker3/other"]
        self.assertEqual(crew.marked_in_ps(lines, mark), {31, 32})


class Render(unittest.TestCase):
    def test_stream_json_as_text(self):
        events = [
            {"event": "init", "conversation_id": "c1", "init": {"model": "m", "cwd": "/w"}},
            {"event": "step_update", "step_update": {"state": "DONE", "step_type": "user_input"}},
            {"event": "step_update", "step_update": {"state": "ACTIVE", "step_type": "agent_response", "text_delta": "Hi"}},
            {"event": "step_update", "step_update": {"state": "DONE", "step_type": "tool", "tool_name": "read_file",
                                                     "tool_info": {"parameters": {"Path": "/w/a.md"}, "output": "3 lines"}}},
            {"event": "result", "result": {"status": "SUCCESS", "num_turns": 1, "duration_seconds": 2.4}},
        ]
        out = io.StringIO()
        crew.render([json.dumps(e) + "\n" for e in events] + ["plain line\n"], out)
        self.assertEqual(out.getvalue(), "agy conversation c1, m, in /w\nHi\n· read_file /w/a.md -> 3 lines\n"
                                         "\n[SUCCESS, 1 turns, 2 s]\nplain line\n")

    def test_an_unexpected_event_is_shown_raw(self):
        odd = ['{"event":"step_update","step_update":"x"}\n', '{"event":"init","init":[]}\n',
               '{"event":"result","result":{"duration_seconds":null}}\n', '[1, 2]\n']
        out = io.StringIO()
        crew.render(odd, out)
        self.assertEqual(out.getvalue().splitlines(),
                         [odd[0].strip(), "agy conversation None, None, in None", "", "[None, None turns, 0 s]",
                          odd[3].strip()])


class ScreenTail(unittest.TestCase):
    def test_drops_the_empty_rows_above_tmuxs_dead_line(self):
        screen = ["out 1", "out 2", "", "", "", "Pane is dead (status 0, now)"]
        self.assertEqual(crew.screen_tail(screen, 40), ["out 1", "out 2", "Pane is dead (status 0, now)"])
        self.assertEqual(crew.screen_tail(["a", "", "b  ", "", ""], 2), ["", "b"])
        self.assertEqual(crew.screen_tail([], 5), [])


class Tools(unittest.TestCase):
    def test_a_missing_tool_is_a_failed_result(self):
        done = crew.run(["crew-no-such-tool-xyz", "list"])
        self.assertEqual(done.returncode, 127)
        self.assertIn("crew-no-such-tool-xyz", crew.failure(done))

    def test_only_worker_files_count(self):
        crew.STATE.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, crew.STATE, True)
        (crew.STATE / "worker7.meta.json").write_text("{}")
        (crew.STATE / "worker3.json").write_text('{"name": "worker3", "harness": "claude"}')
        (crew.STATE / "worker4.log").write_text("")
        self.assertEqual(list(crew.known_workers()), ["worker3"])
        # Allocation errs on the safe side: any file of a name keeps that name taken.
        self.assertEqual(crew.state_names(), {"worker3", "worker4", "worker7"})


class SocketAnswers(unittest.TestCase):
    def test_a_listening_socket_answers_and_a_stale_file_does_not(self):
        folder = Path(tempfile.mkdtemp(prefix="crew-sock-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "s"
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        server.listen(1)
        self.assertTrue(crew.socket_answers(path))
        server.close()  # the file stays, as tmux 3.8a leaves it
        self.assertTrue(path.is_socket())
        self.assertFalse(crew.socket_answers(path))


class Parser(unittest.TestCase):
    def test_stop_takes_a_worker_name_or_all(self):
        for argv in (["stop"], ["stop", "worker1", "--all"], ["stop", "_"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), \
                    mock.patch("sys.stderr", io.StringIO()):
                crew.main(argv)


FAKE_CLAUDE = """
import json, os, subprocess, sys, time
home = os.environ["HOME"]
args = sys.argv[1:]
assert args[-2] == "--", args
sid, name, prompt = args[args.index("--session-id") + 1], args[args.index("--name") + 1], args[-1]
os.makedirs(f"{home}/calls", exist_ok=True)
json.dump({"args": args, "env": sorted(os.environ), "cwd": os.getcwd()}, open(f"{home}/calls/claude-{name}.json", "w"))
entry = {"harness": "claude", "session": sid, "address": name, "ref": sid[:6], "live": True}
if "Report to:" in prompt:
    entry.update(reportTo=prompt.rsplit("Report to: ", 1)[1].strip(), reported=True)
os.makedirs(f"{home}/roster", exist_ok=True)
json.dump(entry, open(f"{home}/roster/{sid}.json", "w"))
if "SLEEP" in prompt:
    time.sleep(60)
if "ORPHAN" in prompt:
    # A child in a session of its own, left behind when the worker exits.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(f"{home}/calls/orphan.pid", "w").write(str(child.pid))
if "SERVER" in prompt:
    # A tmux server the worker starts first carries its mark, and other sessions may use it.
    subprocess.run(["tmux", "-L", SOCKET + "-shared", "-f", "/dev/null", "new-session", "-d", "sleep 300"], check=True)
if "STOPALL" in prompt:
    done = subprocess.run([PYTHON, CREW, "stop", "--all", "--grace", "2"], capture_output=True, text=True,
                          env=dict(os.environ, CREW_SOCKET=SOCKET))
    open(f"{home}/calls/stopall.txt", "w").write(done.stdout + done.stderr)
print("fake claude done")
"""

FAKE_AGY = """
import json, os, sys, uuid
home = os.environ["HOME"]
args = sys.argv[1:]
os.makedirs(f"{home}/calls", exist_ok=True)
if args[:1] == ["conversations"]:
    open(f"{home}/calls/agy-clean.txt", "a").write(" ".join(args) + "\\n")
    sys.exit(0)
assert args[-1].startswith("-p="), args
cid = str(uuid.uuid4())
json.dump({"args": args, "env": sorted(os.environ)}, open(f"{home}/calls/agy-{cid}.json", "w"))
os.makedirs(f"{home}/.gemini/antigravity-cli/brain/{cid}/scratch", exist_ok=True)
os.makedirs(f"{home}/roster", exist_ok=True)
json.dump({"harness": "agy", "session": cid, "address": "neon-work-123", "ref": cid[:6], "live": True,
           "reportTo": "@coord1", "reported": True}, open(f"{home}/roster/{cid}.json", "w"))
for event in ({"event": "init", "conversation_id": cid, "init": {"model": "fake", "cwd": os.getcwd()}},
              {"event": "step_update", "step_update": "a format agy might change to"},
              {"event": "step_update", "step_update": {"state": "ACTIVE", "step_type": "agent_response",
                                                       "text_delta": "neon says hello\\n"}},
              {"event": "result", "result": {"status": "SUCCESS", "num_turns": 1, "duration_seconds": 1}}):
    print(json.dumps(event), flush=True)
"""

FAKE_AGENT_MAIL = """
import glob, json, os, sys
home = os.environ["HOME"]
roster = [json.load(open(p)) for p in sorted(glob.glob(f"{home}/roster/*.json"))]
if sys.argv[1:] == ["list", "--json"]:
    print(json.dumps(roster))
elif sys.argv[1] == "leave" and len(sys.argv) == 3:
    os.makedirs(f"{home}/calls", exist_ok=True)
    open(f"{home}/calls/leave.txt", "a").write(sys.argv[2] + "\\n")
    address, _, ref = sys.argv[2].removeprefix("@").partition(" [")
    (entry,) = [e for e in roster if e["address"] == address and e["ref"] == ref.rstrip("]")]
    print(json.dumps({"left": "@" + address, "name": address, "session": entry["session"]}))
else:
    sys.exit(2)
"""


@unittest.skipUnless(shutil.which("tmux") and Path("/bin/zsh").exists(), "needs tmux and /bin/zsh")
class OnTmux(unittest.TestCase):
    """crew worker, ls, peek and stop on a private tmux server, as a coordinator runs them."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="crew-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.socket = f"crew-test-{os.getpid()}"
        self.socket_file = Path("/tmp") / f"tmux-{os.getuid()}" / self.socket
        self.addCleanup(self.socket_file.unlink, missing_ok=True)
        self.addCleanup(subprocess.run, ["tmux", "-L", self.socket, "kill-server"], capture_output=True)
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        head = (f"#!{sys.executable}\nPYTHON = {sys.executable!r}\nCREW = {str(CREW)!r}\n"
                f"SOCKET = {self.socket!r}\n")
        for name, body in (("claude", FAKE_CLAUDE), ("agy", FAKE_AGY), ("agent-mail", FAKE_AGENT_MAIL)):
            path = bin_dir / name
            path.write_text(head + textwrap.dedent(body))
            path.chmod(0o755)
        self.work = self.home / "work"
        self.work.mkdir()
        tmux_dir = str(Path(shutil.which("tmux")).parent)
        # The caller's identity and its tmux, which no worker may inherit.
        self.env = {"HOME": str(self.home), "PATH": f"{bin_dir}:{tmux_dir}:/usr/bin:/bin", "USER": "tester",
                    "LANG": "C.UTF-8", "TMPDIR": tempfile.gettempdir(), "CREW_SOCKET": self.socket,
                    "CLAUDE_CODE_SESSION_ID": "the-caller", "ANTIGRAVITY_CONVERSATION_ID": "the-caller",
                    "ANTHROPIC_API_KEY": "leak"}

    def crew(self, *args, stdin="", path=None):
        done = self.crew_run(*args, stdin=stdin, path=path)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def crew_run(self, *args, stdin="", path=None):
        env = self.env if path is None else dict(self.env, PATH=path)
        return subprocess.run([sys.executable, "-B", str(CREW), *args], input=stdin, capture_output=True, text=True,
                              env=env, timeout=90)

    def only(self, tool):
        """A PATH with the fakes and one real tool."""
        folder = self.home / f"only-{tool}"
        folder.mkdir(exist_ok=True)
        if not (folder / tool).exists():
            (folder / tool).symlink_to(shutil.which(tool))
        return f"{self.home / 'bin'}:{folder}"

    def ls(self):
        return {r["name"]: r for r in json.loads(self.crew("ls", "--json"))}

    def wait(self, test, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if test():
                return
            time.sleep(0.2)
        self.fail(f"timed out waiting for {what}")

    def calls(self, name):
        path = self.home / "calls" / name
        return path.read_text() if path.exists() else ""

    def test_a_coordinators_round(self):
        state = self.home / ".local/state/crew"
        # Orders that start with '-' reach both agents as prompts, not as options.
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "coord1",
                                   stdin="- Read the notes.\n").strip(), "worker1")
        self.assertEqual(self.crew("worker", "--neon", "--dir", str(self.work),
                                   stdin="--- say hello\nReport to: @coord1\n").strip(), "worker2")
        self.wait(lambda: all(r["state"].startswith("exited") for r in self.ls().values()), "both workers to exit")

        rows = self.ls()
        self.assertEqual((rows["worker1"]["state"], rows["worker1"]["report"], rows["worker1"]["address"]),
                         ("exited 0", "reported to @coord1", "@worker1"))
        self.assertEqual((rows["worker2"]["state"], rows["worker2"]["harness"], rows["worker2"]["report"],
                          rows["worker2"]["address"]), ("exited 0", "agy", "reported to @coord1", "@neon-work-123"))

        claude = json.loads(self.calls("claude-worker1.json"))
        self.assertEqual(claude["cwd"], str(self.work))
        self.assertEqual(claude["args"][-1], "- Read the notes.\n\nWorker: worker1\nReport to: @coord1")
        meta = json.loads((state / "worker1.json").read_text())
        self.assertEqual(claude["args"][claude["args"].index("--session-id") + 1], meta["session"])
        for leaked in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "ANTHROPIC_API_KEY", "TMUX",
                       "CREW_SOCKET"):
            self.assertNotIn(leaked, claude["env"])
        self.assertIn("CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS", claude["env"])
        self.assertIn("CREW_WORKER", claude["env"])
        (agy_call,) = (self.home / "calls").glob("agy-*.json")
        agy = json.loads(agy_call.read_text())
        self.assertEqual(agy["args"][-1], "-p=--- say hello\nReport to: @coord1\n\nWorker: worker2")
        self.assertNotIn("CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS", agy["env"])
        screen = self.crew("peek", "worker2")
        self.assertIn("neon says hello", screen)
        self.assertIn('"step_update": "a format agy might change to"', screen)

        # A running worker stops on the interrupt; its window, process and address go.
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="SLEEP\n").strip(),
                         "worker3")
        self.wait(lambda: (self.home / "calls/claude-worker3.json").exists(), "worker3 to start")
        self.assertEqual(self.ls()["worker3"]["state"], "running")
        # Without tmux or ps, stop refuses instead of taking a live server for an ended one.
        done = self.crew_run("stop", "--all", path=self.only("ps"))
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(self.socket_file.is_socket())
        done = self.crew_run("stop", "--all", path=self.only("tmux"))
        self.assertIn("ps gave no process list", done.stderr)
        self.assertEqual(self.ls()["worker3"]["state"], "running")
        out = self.crew("stop", "worker3", "--grace", "5")
        session3 = json.loads(self.calls("claude-worker3.json"))["args"]
        session3 = session3[session3.index("--session-id") + 1]
        self.assertIn(f"worker3: stopped; signed out of agent-mail (@worker3 [{session3[:6]}])", out)
        self.assertNotIn("still run", out)
        self.assertNotIn("worker3", self.ls())

        # A process the worker left behind in a session of its own goes with it.
        self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="ORPHAN\n")
        self.wait(lambda: (self.home / "calls/orphan.pid").exists() and self.ls()["worker4"]["state"] == "exited 0",
                  "worker4 to leave its orphan")
        orphan = int(self.calls("orphan.pid"))
        self.addCleanup(lambda: subprocess.run(["kill", str(orphan)], capture_output=True))
        os.kill(orphan, 0)  # still runs after its worker exited
        self.assertIn("worker4: stopped", self.crew("stop", "worker4", "--grace", "5"))
        with self.assertRaises(ProcessLookupError):
            os.kill(orphan, 0)

        # A tmux server the worker started first carries its mark; stop leaves it to the sessions that use it.
        shared = self.socket + "-shared"
        self.addCleanup(lambda: (Path("/tmp") / f"tmux-{os.getuid()}" / shared).unlink(missing_ok=True))
        self.addCleanup(subprocess.run, ["tmux", "-L", shared, "kill-server"], capture_output=True)
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="SERVER\n")
                         .strip(), "worker5")
        self.wait(lambda: self.ls()["worker5"]["state"] == "exited 0", "worker5 to start its server")
        out = self.crew("stop", "worker5", "--grace", "3")
        self.assertIn("left running, shared with other sessions: tmux server", out)
        self.assertEqual(subprocess.run(["tmux", "-L", shared, "has-session"], capture_output=True).returncode, 0)

        # A worker that runs crew stop --all itself stops the others and leaves its own window.
        self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="SLEEP\n")
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="STOPALL\n")
                         .strip(), "worker7")
        self.wait(lambda: "worker7: left running" in self.calls("stopall.txt"), "worker7's stop --all", 60)
        self.assertEqual(sorted(self.ls()), ["worker7"])
        cid = agy_call.stem.removeprefix("agy-")
        self.assertIn(f"worker2: stopped; signed out of agent-mail (@neon-work-123 [{cid[:6]}]); "
                      f"agy conversation {cid} deleted", self.calls("stopall.txt"))

        self.assertIn("worker7: stopped", self.crew("stop", "--all", "--grace", "5"))
        self.assertEqual(self.calls("agy-clean.txt"), f"conversations clean --yes {cid}\n")
        self.assertFalse((self.home / f".gemini/antigravity-cli/brain/{cid}").exists())
        self.assertEqual(sorted(p.name for p in state.iterdir()), ["spawn.lock"])
        self.assertTrue(any(p.name.startswith(f"crew-worker2-agy-brain-{cid}") for p in (self.home / ".Trash").iterdir()))
        self.assertNotEqual(subprocess.run(["tmux", "-L", self.socket, "has-session"], capture_output=True).returncode, 0)
        self.assertFalse(self.socket_file.exists())
        self.assertEqual(self.crew("ls"), "crew: no workers\n")
        # Numbers count up within the day, also after every worker is gone.
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="x\n").strip(),
                         "worker8")
        self.crew("stop", "--all", "--grace", "2")


if __name__ == "__main__":
    unittest.main()
