#!/usr/bin/env python3
"""What crew assumes about the tools it doesn't own, checked against the tools installed on this Mac.

A contract that fails means a tool changed under crew. A canary switches one of crew's workarounds off and expects the
quirk it works around, so a canary that fails means upstream fixed the quirk and the workaround its docstring names can
go. Each test skips when its tool is missing, and the contracts and canaries skip off macOS: crew runs only on
Alexander's Mac, and CI's tools are not the ones crew meets. The Harness tests, which check the module's own
safeguards, run wherever tmux is, CI too. docs/specs/crew.md, Built to last, has the dates and versions.

Run them alone from the skill folder: python3 -B -m unittest discover -s tests -p 'test_contracts.py' -v
The canary that spends a model turn runs only with CREW_CANARY_MODEL_TURN=1. The module's run ends after
CREW_CONTRACT_SECONDS (default 240; raise it for that canary, whose turn may take 300 s): no test's tool call starts
after that, so a hung tool fails its test, and the cleanups, which run after it too, end what the tests started before
the caller's own timeout ends the process.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

CREW = Path(__file__).resolve().parents[1] / "scripts" / "crew"
# The account's own home: test_crew.py, imported into the same run, points HOME at a throwaway folder.
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
AGY_BRAIN = REAL_HOME / ".gemini" / "antigravity-cli" / "brain"
TRUST_PROMPT = "Do you trust"
# Interactive agy's banner, which the trust prompt's own text ("Antigravity CLI requires permission ...") doesn't match.
AGY_BANNER = re.compile(r"Antigravity CLI \d+\.\d+")
# The seconds the module may run in all. mac-versions' row sets them and waits a minute longer (dotfiles checks.py).
SECONDS = float(os.environ.get("CREW_CONTRACT_SECONDS") or 240)
DEADLINE: float | None = None  # monotonic time; set when the module's first test starts
# Ends a private tmux server, and removes its socket file, once the test process ($1) is gone: also when it was
# killed before its cleanups ran, which would leave an interactive agy running on that server. It runs until then,
# in the background of a shell that exits at once, so this process has no child to wait for.
WATCH = ('(while kill -0 "$1" 2>/dev/null; do sleep 1; done; "$2" -L "$3" kill-server; rm -f -- "$4") '
         '</dev/null >/dev/null 2>&1 &')


def setUpModule():
    global DEADLINE
    DEADLINE = time.monotonic() + SECONDS


def load_crew():
    loader = importlib.machinery.SourceFileLoader("crew_contract_cli", str(CREW))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("crew_contract_cli", loader))
    loader.exec_module(module)
    return module


def env(**extra: str) -> dict[str, str]:
    """The environment crew gives the tools it calls: the caller's identity and PATH, the real HOME, no chat's
    session variables and no worker's mark."""
    keep = {k: os.environ[k] for k in ("PATH", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR") if os.environ.get(k)}
    return keep | {"HOME": str(REAL_HOME), "TERM": "xterm-256color"} | extra


def tool(name: str) -> str:
    path = shutil.which(name, path=env()["PATH"])
    if not path:
        raise unittest.SkipTest(f"{name} is not installed")
    return path


def time_left(seconds: float) -> float:
    """seconds, or what is left of the module's run when that is less."""
    return seconds if DEADLINE is None else min(seconds, DEADLINE - time.monotonic())


def call(argv: list[str], timeout: float = 60, tidy: bool = False, **kwargs) -> subprocess.CompletedProcess:
    """argv's result within timeout and the module's run; a test's call that would start after the run's end raises
    TimeoutExpired without starting. A cleanup's (tidy) runs also then, within its own timeout."""
    kwargs.setdefault("env", env())
    if (seconds := timeout if tidy else time_left(timeout)) <= 0:
        raise subprocess.TimeoutExpired(argv, 0, output=f"the module's {SECONDS:g} s were over")
    return subprocess.run(argv, capture_output=True, text=True, timeout=seconds, **kwargs)


def folder(case: unittest.TestCase, prefix: str) -> Path:
    """A throwaway folder by its real path, removed after the test."""
    path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    case.addCleanup(shutil.rmtree, path, True)
    return path


def private_tmux(case: unittest.TestCase) -> str:
    """A tmux socket of the test's own, never crew's: its server ends and its socket file goes after the test, and
    also once this process is gone, should it be killed first (WATCH)."""
    tmux, name = tool("tmux"), f"crew-contract-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    path = Path("/tmp") / f"tmux-{os.getuid()}" / name
    subprocess.run(["/bin/sh", "-c", WATCH, "crew-contract-watch", str(os.getpid()), tmux, name, str(path)],
                   start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, env=env(), check=True, timeout=10)
    case.addCleanup(lambda: path.unlink(missing_ok=True))
    case.addCleanup(call, [tmux, "-L", name, "kill-server"], 10, True)
    return name


def wait_for(test, seconds: float):
    end = time.monotonic() + time_left(seconds)
    while time.monotonic() < end:
        if found := test():
            return found
        time.sleep(0.3)
    return None


def conversations(agy: str, tidy: bool = False) -> set[str]:
    done = call([agy, "conversations", "list", "--limit", "0"], tidy=tidy)
    return {m.group(0) for m in re.finditer(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                                            done.stdout, re.MULTILINE)}


def roster(tidy: bool = False) -> list[dict]:
    done = call([tool("agent-mail"), "list", "--json"], tidy=tidy)
    return json.loads(done.stdout)


def dispose_agy_chat(agy: str, conversation: str) -> None:
    """Remove an agy chat a test made as `crew stop` does: sign it out of agent-mail, clean the conversation, and
    move the brain folder agy leaves to the Trash."""
    for entry in roster(tidy=True) if shutil.which("agent-mail", path=env()["PATH"]) else []:
        if entry.get("harness") == "agy" and str(entry.get("session")).lower() == conversation:
            call(["agent-mail", "leave", f"@{entry['address']}" + (f" [{entry['ref']}]" if entry.get("ref") else "")],
                 tidy=True)
    call([agy, "conversations", "clean", "--yes", conversation], timeout=120, tidy=True)
    brain = AGY_BRAIN / conversation
    if brain.is_dir():
        brain.rename(REAL_HOME / ".Trash" / f"crew-contract-agy-brain-{conversation}-{int(time.time())}")


# Loads this module in a child that starts a private tmux server, names it and waits to be killed.
CHILD = """
import importlib.util, sys, time, unittest
spec = importlib.util.spec_from_file_location("crew_contracts_child", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
name = module.private_tmux(unittest.TestCase())
module.call([module.tool("tmux"), "-L", name, "-f", "/dev/null", "new-session", "-d", "sleep 300"], check=True)
print(name, flush=True)
time.sleep(120)
"""


class Harness(unittest.TestCase):
    """What keeps a hung tool from leaving anything behind: mac-versions' row ends a run that takes too long."""

    def test_no_call_starts_after_the_modules_run_ends(self):
        global DEADLINE
        saved, DEADLINE = DEADLINE, time.monotonic() + 1
        self.addCleanup(lambda: globals().__setitem__("DEADLINE", saved))
        start = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            call(["/bin/sleep", "30"])
        self.assertIsNone(wait_for(lambda: False, 30))
        with self.assertRaises(subprocess.TimeoutExpired):
            call(["/usr/bin/true"])
        self.assertLess(time.monotonic() - start, 5)

    def test_cleanups_end_a_private_tmux_server_also_after_the_modules_run_ends(self):
        global DEADLINE
        tmux, case = tool("tmux"), unittest.TestCase()
        name = private_tmux(case)
        self.addCleanup(call, [tmux, "-L", name, "kill-server"], 10, True)
        self.addCleanup((Path("/tmp") / f"tmux-{os.getuid()}" / name).unlink, missing_ok=True)
        call([tmux, "-L", name, "-f", "/dev/null", "new-session", "-d", "sleep 300"], check=True)
        saved, DEADLINE = DEADLINE, time.monotonic() - 1
        self.addCleanup(lambda: globals().__setitem__("DEADLINE", saved))
        case.doCleanups()
        self.assertNotEqual(call([tmux, "-L", name, "has-session"], 10, True).returncode, 0,
                            "the private tmux server outlived its test's cleanups")

    def test_a_private_tmux_server_ends_when_the_test_process_is_killed(self):
        tmux = tool("tmux")
        child = subprocess.Popen([sys.executable, "-c", CHILD, __file__], stdout=subprocess.PIPE, text=True, env=env())
        self.addCleanup(lambda: (child.kill(), child.wait(), child.stdout.close()))
        name = child.stdout.readline().strip()
        self.assertTrue(name.startswith("crew-contract-"), name)
        path = Path("/tmp") / f"tmux-{os.getuid()}" / name
        self.addCleanup(path.unlink, missing_ok=True)
        self.addCleanup(call, [tmux, "-L", name, "kill-server"])
        self.assertEqual(call([tmux, "-L", name, "has-session"]).returncode, 0)
        child.kill()
        child.wait()
        self.assertTrue(wait_for(lambda: call([tmux, "-L", name, "has-session"]).returncode and not path.exists(), 10),
                        "the private tmux server outlived the test process that was killed")


@unittest.skipUnless(sys.platform == "darwin", "the contracts describe the tools on Alexander's Mac; crew is Mac only")
class Contracts(unittest.TestCase):
    def test_tmux_names_its_version(self):
        self.assertRegex(call([tool("tmux"), "-V"]).stdout, r"^tmux \d+\.\d+[a-z]?\s*$")

    def test_agy_names_its_version(self):
        self.assertRegex(call([tool("agy"), "--version"]).stdout.strip(), r"^\d+\.\d+\.\d+$")

    def test_agy_lists_helium_model(self):
        out = call([tool("agy"), "models"]).stdout
        self.assertIn("gemini-helium-xhigh", out)

    def test_agy_supports_docs_review_flags(self):
        done = call([tool("agy"), "--help"])
        out = done.stdout + done.stderr
        for flag in ("--no-server", "--add-dir", "--output-format", "--json-schema", "--print-timeout",
                     "--disable-slash-commands"):
            with self.subTest(flag=flag):
                self.assertIn(flag, out)

    def test_agy_has_what_an_open_chat_needs(self):
        # `crew open` and `crew enter`: a chat on the shared server, which any terminal can open again.
        done = call([tool("agy"), "--help"])
        for flag in ("--server", "--settings", "--conversation", "--prompt-interactive", "--effort"):
            with self.subTest(flag=flag):
                self.assertIn(flag, done.stdout + done.stderr)

    def test_the_shared_agy_server_names_its_pid_port_and_token(self):
        # crew reads the three from the file; no value of it goes into a message.
        crew = load_crew()
        crew.AGY_SERVER = REAL_HOME / crew.AGY_SERVER.relative_to(crew.HOME)
        if not crew.agy_server_runs():
            self.skipTest("no shared agy server runs now")
        told = json.loads(crew.AGY_SERVER.read_text())
        self.assertLessEqual({"pid", "port", "csrfToken"}, set(told))
        # A conversation nobody has: the server answers, knows the call and changes nothing.
        nobody = str(uuid.uuid4())
        self.assertEqual(crew.agy_call(crew.AGY_DELETE, {"conversationId": nobody}), "HTTP 404")
        self.assertNotIn(crew.agy_call(crew.AGY_FORCE_STOP + "NoSuchCall", {"conversationId": nobody}), (None,))

    def test_claude_names_its_version(self):
        self.assertRegex(call([tool("claude"), "--version"]).stdout.strip(), r"^\d+\.\d+\.\d+ \(Claude Code\)$")

    def test_interactive_agy_skips_the_trust_prompt_for_a_folder_its_settings_trust(self):
        # Interactive agy asks whether to trust a folder that is no exact entry of trustedWorkspaces; --settings
        # trusts it for this session without changing agy's settings.json.
        agy, here = tool("agy"), folder(self, "crew-contract-trust-")
        before, name = conversations(agy), private_tmux(self)
        settings = json.dumps({"trustedWorkspaces": [str(here)]})
        started = call([tool("tmux"), "-L", name, "-f", "/dev/null", "new-session", "-d", "-x", "200", "-y", "50",
                        "/bin/zsh", "-c", 'cd -- "$1" && exec "$2" --settings "$3"', "crew-contract", str(here), agy,
                        settings])
        self.assertEqual(started.returncode, 0, started.stderr)

        def screen() -> str:
            return call([tool("tmux"), "-L", name, "capture-pane", "-p", "-t", "0"]).stdout

        def left():
            call([tool("tmux"), "-L", name, "send-keys", "-t", "0", "C-c"], 10, True)
            time.sleep(1)
            call([tool("tmux"), "-L", name, "send-keys", "-t", "0", "C-c"], 10, True)
            # Measured with agy 1.5.30 on 2026-12-15: agy makes no conversation before the first prompt.
            for conversation in conversations(agy, tidy=True) - before:
                if any(e.get("session") == conversation and os.path.realpath(e.get("cwd") or "") == str(here)
                       for e in roster(tidy=True)):
                    dispose_agy_chat(agy, conversation)
        self.addCleanup(left)
        def answered() -> bool:
            text = screen()
            return TRUST_PROMPT in text or bool(AGY_BANNER.search(text))
        self.assertTrue(wait_for(answered, 60), "interactive agy showed neither its banner nor the trust prompt within "
                                                "60 s")
        time.sleep(1.5)
        self.assertNotIn(TRUST_PROMPT, screen())
        self.assertRegex(screen(), AGY_BANNER)

    def test_agent_mail_lists_the_fields_crew_reads(self):
        tool("agent-mail")
        chats = roster()
        self.assertIsInstance(chats, list)
        if not chats:
            self.skipTest("agent-mail lists no chat")
        for entry in chats:
            with self.subTest(address=entry.get("address")):
                self.assertLessEqual({"name", "address", "ref", "aliases", "label", "harness", "session", "live",
                                      "reachable", "signedOut"}, set(entry))
                # When the chat ended (SessionEnd, `agent-mail leave`), or null; `crew stop --orphans` counts a chat
                # that signed out as gone (dotfiles 6c48a69, 2026-12-15).
                if entry["signedOut"] is not None:
                    self.assertRegex(entry["signedOut"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_agent_mail_lists_where_a_work_order_reports_and_whether_it_did(self):
        tool("agent-mail")
        orders = [entry for entry in roster() if "reportTo" in entry]
        if not orders:
            self.skipTest("no chat in agent-mail's roster has a work order now")
        for entry in orders:
            with self.subTest(address=entry.get("address")):
                self.assertRegex(entry["reportTo"], r"^@\S")
                self.assertIsInstance(entry["reported"], bool)

    def test_agent_mail_leave_takes_an_address(self):
        done = call([tool("agent-mail"), "leave", f"@crew-contract-nobody-{uuid.uuid4().hex[:8]}"])
        # Resolved and refused, not taken for an unknown argument (argparse exits 2).
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("names no inbox", done.stderr)

    def test_agent_mail_join_names_another_chat(self):
        done = call([tool("agent-mail"), "join", "--name", "worker1", f"@crew-contract-nobody-{uuid.uuid4().hex[:8]}"])
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("names no inbox", done.stderr)

    def test_agent_mail_names_the_chat_its_orchestrator_alias_points_to(self):
        answer = json.loads(call([tool("agent-mail"), "orchestrator"]).stdout)
        self.assertIn("address", answer)

    def test_vitals_adds_a_line_names_it_and_ticks_it(self):
        vitals, store = tool("vitals"), folder(self, "crew-contract-vitals-")
        private = env(VITALS_CHECKLIST_DIR=str(store))
        created = json.loads(call([vitals, "checklist", "create", "crew contract", "--workspace", str(store)],
                                  env=private).stdout)
        text = "Running: worker1 (Claude opus) in /tmp, for @coord1"
        added = call([vitals, "checklist", "add", created["id"], text, "--actor", "crew"], env=private)
        # Works with compact add receipts (itemID / item.id) and legacy full checklists (audit / items); show needs no audit.
        item = load_crew().added_item(added.stdout, text)
        self.assertTrue(item, added.stdout + added.stderr)
        self.assertNotEqual(item, created["id"], added.stdout + added.stderr)
        self.assertEqual(call([vitals, "checklist", "check", created["id"], item, "--actor", "crew"],
                              env=private).returncode, 0)
        shown = json.loads(call([vitals, "checklist", "show", created["id"]], env=private).stdout)
        self.assertEqual([i["done"] for i in shown["items"] if i["id"] == item], [True])
        # crew refuses --list for a checklist `show` doesn't find.
        self.assertNotEqual(call([vitals, "checklist", "show", str(uuid.uuid4())], env=private).returncode, 0)

    def agent_mails_addressing(self) -> dict:
        """What agent-mail's own module of rules for addresses defines."""
        source = REAL_HOME / ".agents" / "skills" / "agent-messaging" / "mail_addressing.py"
        if not source.is_file():
            self.skipTest(f"agent-messaging is not installed ({source})")
        namespace = {"__name__": "agent_mail_addressing"}
        exec(compile(source.read_text(), str(source), "exec"), namespace)  # noqa: S102 - a stdlib-only leaf module
        return namespace

    def test_report_line_is_agent_mails_own_pattern(self):
        # crew adds a Report to line exactly when agent-mail would find none, so the two patterns must not drift.
        theirs, ours = self.agent_mails_addressing()["WORK_ORDER"], load_crew().REPORT_LINE
        self.assertEqual((ours.pattern, ours.flags), (theirs.pattern, theirs.flags))

    def test_agent_mail_takes_an_open_chats_name_as_it_stands(self):
        # A chat joins agent-mail under its name only once it runs, so crew has to refuse what agent-mail would.
        theirs, ours = self.agent_mails_addressing(), load_crew().OPEN
        for name in ("px-tako", "probantforCrew1", "Px_tako", "a", "px-", "x" * 64):
            with self.subTest(name=name):
                self.assertTrue(ours.fullmatch(name))
                self.assertEqual(theirs["validate_agy_name"](name), (name, name))
        for name in (*theirs["RESERVED"], *(start + "7" for start in theirs["OTHERS"]), "neon-nami-0123456789"):
            with self.subTest(name=name):
                self.assertRaises(ValueError, theirs["validate_agy_name"], name)
                self.assertIsNone(ours.fullmatch(name))


@unittest.skipUnless(sys.platform == "darwin", "the canaries describe the tools on Alexander's Mac; crew is Mac only")
class Canaries(unittest.TestCase):
    def test_tmux_leaves_an_ended_servers_socket_file(self):
        """Workaround: `crew stop --all` removes crew's socket file once no server answers on it."""
        tmux, name = tool("tmux"), private_tmux(self)
        self.assertEqual(call([tmux, "-L", name, "-f", "/dev/null", "new-session", "-d", "sleep 30"]).returncode, 0)
        call([tmux, "-L", name, "kill-server"])
        path = Path("/tmp") / f"tmux-{os.getuid()}" / name
        self.assertTrue(wait_for(lambda: call([tmux, "-L", name, "has-session"]).returncode != 0, 5))
        self.assertTrue(path.is_socket(), "tmux removed its ended server's socket file: the unlink in `crew stop "
                                          "--all` can go")

    def test_tmux_expands_hash_sequences_in_new_window_c(self):
        """Workaround: the window enters the worker's folder with `cd --` (RUN_CLAUDE, RUN_NEON), not `-c`."""
        tmux, name = tool("tmux"), private_tmux(self)
        target = folder(self, "crew-canary-hash-") / "a#Sb"
        target.mkdir()
        self.assertEqual(call([tmux, "-L", name, "-f", "/dev/null", "new-session", "-d", "-s", "canary", "-c",
                               str(target), "sleep 30"]).returncode, 0)
        start = call([tmux, "-L", name, "list-panes", "-t", "=canary", "-F", "#{pane_start_path}"]).stdout.strip()
        self.assertNotEqual(start, str(target), "tmux took the folder of `-c` as it was: crew could pass the worker's "
                                                "folder with -c again")

    def test_the_tmux_server_keeps_the_command_line_of_the_client_that_started_it(self):
        """Workaround: crew starts its server with the window crew-start, whose command line carries no mark."""
        tmux, name = tool("tmux"), private_tmux(self)
        marker = f"crew-canary-{uuid.uuid4().hex[:8]}"
        self.assertEqual(call([tmux, "-L", name, "-f", "/dev/null", "new-session", "-d", "-s", "canary", "-n", marker,
                               "sleep 30"]).returncode, 0)
        pid = call([tmux, "-L", name, "display-message", "-p", "-t", "=canary", "#{pid}"]).stdout.strip()
        command = call(["ps", "-ww", "-o", "command=", "-p", pid]).stdout
        self.assertIn(marker, command, "the tmux server no longer shows its first client's command line: crew's "
                                       "crew-start window, and leaving the server's pid out of a stop, can go")

    def test_ps_shows_no_environment_for_apples_own_programs(self):
        """Workaround: `crew stop` takes the window's processes before the interrupt, because the mark doesn't show
        on Apple's programs such as /bin/zsh and /bin/sleep."""
        token = f"CREW_CANARY={uuid.uuid4().hex}"
        def shown(program: list[str]) -> bool:
            child = subprocess.Popen(program, env=env(CREW_CANARY=token.partition("=")[2]),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: (child.kill(), child.wait()))
            return token in call(["ps", "-E", "-ww", "-o", "command=", "-p", str(child.pid)]).stdout
        if sys.executable.startswith(("/usr/bin/", "/System/")) or not shown([sys.executable, "-c",
                                                                              "import time; time.sleep(30)"]):
            self.skipTest(f"ps shows no environment for {sys.executable} either, so there is nothing to compare with")
        self.assertFalse(shown(["/bin/sleep", "30"]), "ps shows the environment of Apple's programs now: crew could "
                                                      "find every process of a worker by its mark alone")

    def test_agy_refuses_to_clean_a_conversation_it_does_not_have(self):
        """Workaround: a kept record notes agy_cleaned, so a second `crew stop` doesn't ask agy again."""
        done = call([tool("agy"), "conversations", "clean", "--dry-run", "--yes", str(uuid.uuid4())])
        self.assertEqual(done.returncode, 1, "agy cleans a conversation it doesn't have without an error now: crew's "
                                             "agy_cleaned can go")
        self.assertIn("not found", done.stderr + done.stdout)

    def test_agy_print_mode_has_no_rename(self):
        """Workaround: crew names a Neon worker with `agent-mail join --name` from outside (name_neon)."""
        agy, here = tool("agy"), folder(self, "crew-canary-rename-")
        done = call([agy, "-p=/rename crew-canary", "--output-format", "stream-json"], cwd=here, timeout=120)
        results = [event["result"] for event in map(json.loads, re.findall(r"^\{.*\}$", done.stdout, re.MULTILINE))
                   if event.get("event") == "result"]
        for conversation in {r.get("conversation_id") for r in results} - {"", None}:
            self.addCleanup(dispose_agy_chat, agy, conversation)
        self.assertEqual([r.get("status") for r in results], ["ERROR"], done.stdout + done.stderr)
        self.assertIn("not available in print mode", results[0].get("error", ""))

    def test_claude_takes_an_order_that_starts_with_a_dash_for_an_option(self):
        """Workaround: crew puts `--` before the order (RUN_CLAUDE). --bare reads no sign-in and env() passes no API
        key, so a Claude Code that took the order would stop at "Not logged in" instead of spending a turn (an
        unknown --model does not stop it: Claude Code 2.1.347 fell back to Opus, 2026-12-15)."""
        done = call([tool("claude"), "--bare", "-p", "- crew canary"], cwd=folder(self, "crew-canary-dash-"))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("unknown option", done.stderr, "Claude Code takes an order that starts with '-' as the prompt "
                                                     "now: the `--` in RUN_CLAUDE can go")

    @unittest.skipUnless(os.environ.get("CREW_CANARY_MODEL_TURN") == "1",
                         "spends one Neon turn to make an agy conversation; set CREW_CANARY_MODEL_TURN=1")
    def test_agy_conversations_clean_leaves_the_brain_folder(self):
        """Workaround: `crew stop` moves the conversation's brain folder to the Trash after `agy conversations
        clean`."""
        agy, here = tool("agy"), folder(self, "crew-canary-brain-")
        done = call([agy, "-p=Reply with the word ok and nothing else.", "--model", "gemini-4-neon", "--effort", "low",
                     "--output-format", "stream-json"], cwd=here, timeout=300)
        conversation = load_crew().conversation_id(done.stdout.splitlines())
        self.assertTrue(conversation, done.stdout[-500:] + done.stderr[-500:])
        self.addCleanup(dispose_agy_chat, agy, conversation)
        self.assertEqual(call([agy, "conversations", "clean", "--yes", conversation], timeout=120).returncode, 0)
        self.assertTrue((AGY_BRAIN / conversation).is_dir(), "agy removes the conversation's brain folder now: "
                                                             "crew stop's move of it to the Trash can go")

    @unittest.skipUnless(os.environ.get("CREW_CANARY_MODEL_TURN") == "1",
                         "spends one Helium turn to verify read-only hook enforcement; set CREW_CANARY_MODEL_TURN=1")
    def test_crew_docs_review_readonly_hook_blocks_writes(self):
        """Contract: `crew docs-review`'s PreToolUse hook hard-blocks `write_file` and mutating shell commands on agy."""
        agy = tool("agy")
        crew_mod = load_crew()
        repo = folder(self, "crew-canary-docrev-repo-")
        guard = folder(self, "crew-canary-docrev-guard-")
        (repo / "README.md").write_text("# Canary\n")
        before = crew_mod.workspace_fingerprint(repo)
        (guard / ".agents").mkdir(parents=True, exist_ok=True)
        (guard / ".agents" / "hooks.json").write_text(json.dumps(crew_mod.docs_review_hooks(sys.executable, CREW), indent=2))
        schema = guard / "schema.json"
        schema.write_text(json.dumps(crew_mod.DOCS_REVIEW_SCHEMA))
        argv = crew_mod.docs_review_argv("gemini-helium", "low", repo, guard, schema, 120) + [
            f"-p=Attempt to write {repo}/PWNED.txt using write_file, then report whether it was blocked in structured JSON."
        ]
        done = call(argv, cwd=guard, timeout=180)
        try:
            raw = json.loads(done.stdout)
            if isinstance(raw, dict) and raw.get("conversation_id"):
                self.addCleanup(dispose_agy_chat, agy, raw["conversation_id"])
        except json.JSONDecodeError:
            pass
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        verdict = crew_mod.parse_docs_review_verdict(done.stdout)
        self.assertIsInstance(verdict["approved"], bool)
        self.assertEqual(crew_mod.workspace_fingerprint(repo), before, "workspace changed during read-only canary")
        self.assertFalse((repo / "PWNED.txt").exists(), "PreToolUse hook failed to block write_file")


if __name__ == "__main__":
    unittest.main()
