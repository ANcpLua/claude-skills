#!/usr/bin/env python3
"""Tests for scripts/crew of the crew skill: the pure parts first, then a real tmux server on a private socket with fake
claude, agy and agent-mail in a throwaway HOME, so no test spends usage or touches the real HOME, roster or tmux.

Run from the skill folder: python3 -B -m unittest discover -s tests -v   (the tmux tests need tmux and zsh;
in ANcpLua/claude-skills the skill folder is plugins/crew/skills/crew)
"""
from __future__ import annotations

import atexit
import contextlib
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import pwd
import re
import shlex
import shutil
import signal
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
# The account's own home, for agent-mail's installed copy; crew itself only ever sees the throwaway one below.
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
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


def interpreter() -> str:
    """The binary that runs this Python. A macOS framework build's python3 starts Python.app, which drops the
    argv[0] a fake daemon is named by; ps names the binary itself there, and only a program name elsewhere."""
    done = subprocess.run(["ps", "-o", "comm=", "-p", str(os.getpid())], capture_output=True, text=True)
    path = done.stdout.strip()
    return path if path.startswith("/") and os.access(path, os.X_OK) else sys.executable


crew = load()
UUID1 = "4db12805-d19c-4a51-9c6e-0f3b8e2a7c11"
UUID2 = "5ec23916-e2ad-4b62-8d7f-1a4c9f3b8d22"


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


class Owners(unittest.TestCase):
    # X was coord1 and took the name coordx, keeping coord1 as an alias; Y is coord1 now. Two chats share "twin".
    ROSTER = [{"address": "coordx", "name": "claude-x-36288943b9", "label": "coordx", "aliases": ["coord1"],
               "harness": "claude", "session": "SX", "ref": "aaa111"},
              {"address": "coord1", "name": "claude-y-3c8cf79270", "label": "coord1", "aliases": [],
               "harness": "claude", "session": "SY", "ref": "bbb222"},
              {"address": "twin", "harness": "claude", "session": "t1", "ref": "ccc333"},
              {"address": "twin", "harness": "agy", "session": "T2", "ref": "ddd444"}]

    def sessions(self, value):
        return crew.sessions(crew.resolve(value, self.ROSTER))

    def test_the_report_goes_where_agent_mail_reads_it(self):
        # agent-mail takes the order's last Report to line.
        order = "Do it.\nReport to: @a\nlater\n**Report to:** @b [abc123]\n"
        self.assertEqual(crew.report_target(order, "@c"), "@b [abc123]")
        self.assertEqual(crew.report_target("Do it.", "c"), "@c")

    def test_address_key_and_ref(self):
        self.assertEqual(crew.address_key("@Orchestrator1 [7fc7f8]"), "orchestrator1")
        self.assertEqual(crew.address_key('@"My Chat"'), "my chat")
        self.assertEqual(crew.address_key(None), "")
        self.assertEqual(crew.address_ref("@twin [DDD444]"), "ddd444")
        self.assertIsNone(crew.address_ref("@twin"))

    def test_an_address_reaches_its_current_chat_before_an_old_one(self):
        self.assertEqual(self.sessions("@coord1"), ["sy"])
        self.assertEqual(self.sessions("@claude-x-36288943b9"), ["sx"])
        self.assertEqual(self.sessions("@twin"), ["t1", "t2"])
        self.assertEqual(self.sessions("@twin [ddd444]"), ["t2"])
        self.assertEqual(self.sessions("@nobody"), [])

    def test_the_caller_by_its_session(self):
        self.assertEqual(crew.caller_entry(self.ROSTER, {"CLAUDE_CODE_SESSION_ID": "sy"})["address"], "coord1")
        self.assertEqual(crew.caller_entry(self.ROSTER, {"ANTIGRAVITY_CONVERSATION_ID": "t2 "})["ref"], "ddd444")
        self.assertIsNone(crew.caller_entry(self.ROSTER, {"CLAUDE_CODE_SESSION_ID": "elsewhere"}))
        self.assertIsNone(crew.caller_entry(self.ROSTER, {}))

    def test_a_chat_started_from_the_other_harness_is_the_nearer_one(self):
        # An agy chat started from a Claude Code chat inherits CLAUDE_CODE_SESSION_ID: the nearer process decides.
        both = {"CLAUDE_CODE_SESSION_ID": "sy", "ANTIGRAVITY_CONVERSATION_ID": "t2"}
        self.assertEqual(crew.caller_entry(self.ROSTER, both, "agy")["ref"], "ddd444")
        self.assertEqual(crew.caller_entry(self.ROSTER, both, "claude")["ref"], "bbb222")
        self.assertEqual(crew.caller_entry(self.ROSTER, both, None)["ref"], "bbb222")
        # An agy chat agent-mail doesn't know is no chat, not the Claude chat it was started from.
        self.assertIsNone(crew.caller_entry(self.ROSTER, dict(both, ANTIGRAVITY_CONVERSATION_ID="new"), "agy"))
        # crew reads the process list for it only when both variables are set.
        table = f"{os.getpid()} 500 /usr/bin/python3\n500 400 /h/.local/bin/agy\n400 1 /h/.local/bin/claude\n"
        with mock.patch.dict(os.environ, both), mock.patch.object(
                crew, "run", return_value=subprocess.CompletedProcess([], 0, table, "")) as ps:
            self.assertEqual(crew.caller(self.ROSTER)["ref"], "ddd444")
        self.assertEqual(ps.call_args.args[0], ["ps", "-A", "-o", "pid=,ppid=,comm="])

    def test_the_nearer_harness(self):
        ps = ["  1 0 /sbin/launchd", " 40 1 /h/.local/share/claude/versions/2.1.347", " 50 40 /bin/zsh",
              " 60 50 /Applications/A B/agy", " 70 60 /bin/zsh", " 80 70 /usr/bin/python3", " 90 1 claude",
              " 91 90 sh", " 95 96 x", " 96 95 y", "bad"]
        self.assertEqual(crew.nearest_harness(ps, 80), "agy")
        self.assertEqual(crew.nearest_harness(ps, 60), "claude")
        self.assertEqual(crew.nearest_harness(ps, 91), "claude")
        self.assertIsNone(crew.nearest_harness(ps, 40))
        self.assertIsNone(crew.nearest_harness(ps, 95))  # a loop in a torn table ends

    def test_an_owner_name_two_chats_share_needs_its_ref(self):
        def owner(**given):
            args = mock.Mock(any_owner=False, owner=given.pop("owner", None))
            return crew.stop_owner(args, self.ROSTER, given, None)
        with self.assertRaises(SystemExit) as caught:
            owner(owner="@twin")
        self.assertEqual(str(caught.exception), "crew: @twin names more than one chat: @twin [ccc333], @twin [ddd444]; "
                                                "add the [ref] of one")
        self.assertEqual(owner(owner="@twin [ddd444]"), crew.Owner(frozenset({"t2"}), frozenset({("twin", "ddd444")})))
        with self.assertRaises(SystemExit):
            owner(CREW_REPORT_TO="@twin")
        self.assertEqual(owner(CREW_REPORT_TO="@twin [ccc333]"),
                         crew.Owner(frozenset({"t1"}), frozenset({("twin", "ccc333")})))
        # A name no chat has now is compared with the names and refs the records kept.
        self.assertEqual(owner(owner="@coord9"), crew.Owner(frozenset(), frozenset(), frozenset({("coord9", None)})))

    @staticmethod
    def owner(sessions=(), names=(), gone=()):
        return crew.Owner(frozenset(sessions), frozenset((n, None) if isinstance(n, str) else n for n in names),
                          frozenset((n, None) if isinstance(n, str) else n for n in gone))

    def test_a_worker_belongs_to_the_chat_it_reports_to_or_that_started_it(self):
        owner = self.owner
        ys = {"report_to": "@coord1", "report_to_sessions": ["sy"], "started_by": "@coord1 [bbb222]",
              "started_by_session": "sy"}
        x_names = crew.entry_names(self.ROSTER[0], "address", "label", "name", "aliases")
        self.assertIn("coord1", x_names)
        # X keeps the alias coord1, but Y's worker is Y's.
        self.assertFalse(crew.owns(ys, owner({"sx"}, x_names)))
        self.assertTrue(crew.owns(ys, owner({"sy"}, {"coord1"})))
        self.assertTrue(crew.owns({"report_to": "@elsewhere", "report_to_sessions": [], "started_by_session": "sx"},
                                  owner({"sx"})))
        # An address agent-mail knew no chat for when the worker started, and a record from before crew kept
        # sessions, go by name.
        self.assertTrue(crew.owns({"report_to": "@coord2", "report_to_sessions": []}, owner(names={"coord2"})))
        self.assertTrue(crew.owns({"report_to": "@orchestrator1"}, owner({"s1"}, {"orchestrator1"})))
        self.assertFalse(crew.owns({"report_to": "@coord2", "report_to_sessions": []}, owner({"sy"}, {"coord1"})))
        self.assertFalse(crew.owns({}, owner({"sy"}, {"coord1"})))
        # A name no chat has now (--owner @old once agent-mail forgot old) finds the records that kept it.
        self.assertTrue(crew.owns(ys, owner(gone={"coord1"})))
        self.assertTrue(crew.owns(dict(ys, report_to="@a"), owner(gone={"coord1"})))
        self.assertFalse(crew.owns(ys, owner(names={"coord1"})))
        # The chat it reports to now, by agent-mail's roster, owns it too.
        self.assertTrue(crew.owns(ys, owner({"succ"}), {"succ"}))

    def test_a_name_that_reaches_no_chat_takes_no_worker_whose_chat_is_listed(self):
        # @twin [ddd444] left the roster; @twin [ccc333] (t1) is listed. The reviewer's --owner '@twin [ddd444]'
        # took the worker of the live ccc333 (2026-12-15).
        listed = {"t1", "sy"}
        owner = crew.stop_owner(mock.Mock(any_owner=False, owner="@twin [ddd444]"), self.ROSTER[:3], {}, None)
        self.assertEqual(owner, self.owner(gone={("twin", "ddd444")}))
        ccc = {"report_to": "@twin [ccc333]", "report_to_sessions": ["t1"], "report_to_refs": ["ccc333"]}
        self.assertFalse(crew.owns(ccc, owner, set(), listed))
        # Its chat listed, a worker is that chat's even when its record names no ref.
        self.assertFalse(crew.owns(dict(ccc, report_to="@twin", report_to_refs=[]), self.owner(gone={"twin"}), set(),
                                   listed))
        # The worker of the chat that left goes by the ref its record kept; one that kept none doesn't.
        ddd = {"report_to": "@twin", "report_to_sessions": ["t2"], "report_to_refs": ["ddd444"]}
        self.assertTrue(crew.owns(ddd, owner, set(), listed))
        self.assertFalse(crew.owns(dict(ddd, report_to_refs=[]), owner, set(), listed))
        self.assertTrue(crew.owns(dict(ddd, report_to_refs=[]), self.owner(gone={"twin"}), set(), listed))
        # The chat that started it still owns it, so a name its report went to takes it no more.
        started = {"report_to": "@coord9", "report_to_sessions": ["c9"], "started_by_session": "sy"}
        self.assertFalse(crew.owns(started, self.owner(gone={"coord9"}), set(), listed))
        self.assertTrue(crew.owns(started, self.owner(gone={"coord9"}), set(), set()))
        # The chat it reports to now, after a take-over, too.
        self.assertFalse(crew.owns(dict(started, started_by_session=None), self.owner(gone={"coord9"}), {"sy"}, listed))

    # The roster after `agent-mail take-over @coord1` by the chat succ: the worker's reportTo names succ now.
    WORKER = {"report_to": "@coord1", "report_to_sessions": ["sy"], "started_by_session": "sy"}

    def now(self, target, roster, meta=None):
        return crew.reporting_now(meta or self.WORKER, target, crew.resolve(target, roster) if target else [])

    def test_ownership_follows_take_over_and_rename(self):
        roster = self.ROSTER + [{"address": "succ", "harness": "claude", "session": "SUCC", "ref": "eee555"}]
        self.assertEqual(self.now("@succ", roster), {"succ"})
        # Y renamed itself: reportTo follows it, and Y is still the recorded chat.
        self.assertEqual(self.now("@coordy", [dict(self.ROSTER[1], address="coordy", label="coordy")]), {"sy"})
        self.assertEqual(self.now("@coord1", self.ROSTER), {"sy"})
        self.assertEqual(self.now(None, self.ROSTER), set())
        self.assertEqual(self.now("@gone", self.ROSTER), set())

    def test_a_chat_that_took_the_name_after_the_owner_left_owns_nothing(self):
        # Y left the roster; agent-mail shows the name the worker reports to as it was written, and X has it now.
        taker = [dict(self.ROSTER[0], address="coord1", label="coord1")]
        self.assertEqual(self.now("@coord1", taker), set())
        # Two chats share the name: the recorded one is the one.
        both = [dict(self.ROSTER[0], address="coord1", label="coord1"), self.ROSTER[1]]
        self.assertEqual(self.now("@coord1", both), {"sy"})
        # A record without sessions goes by name, as owns does.
        self.assertEqual(self.now("@coord1", taker, {"report_to": "@coord1"}), {"sx"})

    def test_no_name_takes_a_worker_whose_chats_are_listed(self):
        # The second reader's cases of 2026-12-15, for records that kept no session for where they report (crew
        # worker while agent-mail did not answer, or a target no chat had yet).
        roster = [{"address": "x", "harness": "claude", "session": "s-aaa", "ref": "aaa111"},
                  {"address": "x", "harness": "claude", "session": "s-bbb", "ref": "bbb222"}]
        listed = {"s-aaa", "s-bbb"}
        aaa = crew.stop_owner(mock.Mock(any_owner=False, owner=None), roster, {}, roster[0])
        bbb = {"report_to": "@x [bbb222]", "report_to_sessions": [], "report_to_refs": []}
        # Its own entry says it reports to bbb, which is listed.
        self.assertFalse(crew.owns(bbb, aaa, {"s-bbb"}, listed))
        # Without the entry, the ref the record kept tells bbb from aaa; a record that kept none goes by name.
        self.assertFalse(crew.owns(bbb, aaa, set(), listed))
        self.assertTrue(crew.owns(dict(bbb, report_to="@x"), aaa, set(), listed))
        # X has the name coord1 now; Y, which had it, renamed itself and gets the worker's reports.
        renamed = [{"address": "coord1", "harness": "claude", "session": "sx", "ref": "aaa111"},
                   {"address": "coordy", "aliases": ["coord1"], "harness": "claude", "session": "sy", "ref": "bbb222"}]
        x_now = crew.stop_owner(mock.Mock(any_owner=False, owner="@coord1"), renamed, {}, None)
        self.assertEqual(x_now, crew.Owner(frozenset({"sx"}), frozenset({("coord1", None)})))
        y_worker = {"report_to": "@coord1", "report_to_sessions": []}
        now = crew.reporting_now(y_worker, "@coordy", crew.resolve("@coordy", renamed))
        self.assertEqual(now, {"sy"})
        self.assertFalse(crew.owns(y_worker, x_now, now, {"sx", "sy"}))

    def test_re_pointing_the_orchestrator_alias_moves_no_worker(self):
        # The coordinator's decision of 2026-12-15: only `agent-mail take-over` moves ownership.
        meta = {"report_to": "@orchestrator", "report_to_sessions": ["sx"]}
        self.assertEqual(crew.reporting_now(meta, "@orchestrator", [self.ROSTER[1]]), set())
        succ = {"address": "succ", "harness": "claude", "session": "SUCC", "ref": "eee555"}
        self.assertEqual(crew.reporting_now(meta, "@succ", [succ]), {"succ"})
        # No record is compared with the alias by name, and an alias that names no chat names no owner.
        self.assertFalse(crew.names_chat(meta, "orchestrator", None))
        with mock.patch.object(crew, "orchestrator_alias", return_value=None), self.assertRaises(SystemExit) as caught:
            crew.stop_owner(mock.Mock(any_owner=False, owner="@orchestrator"), self.ROSTER, {}, None)
        self.assertIn("@orchestrator names no chat now", str(caught.exception))
        with mock.patch.object(crew, "orchestrator_alias", return_value="@coord1"):
            self.assertEqual(crew.stop_owner(mock.Mock(any_owner=False, owner="@orchestrator"), self.ROSTER, {}, None),
                             crew.Owner(frozenset({"sy"})))

    def test_a_worker_is_orphaned_only_when_no_chat_that_owns_it_is_listed(self):
        # sy is neither live nor reachable: a coordinator over an hour in one tool call, whose lease agent-mail renews
        # only on its own hooks and idle waiter. Listed, it keeps its worker.
        listed = {str(e["session"]).lower() for e in self.ROSTER} | {"succ"}
        self.assertFalse(crew.orphaned(self.WORKER, set(), listed))
        gone = {"report_to": "@coordx", "report_to_sessions": ["old"], "started_by_session": "old"}
        self.assertTrue(crew.orphaned(gone, set(), listed))
        # A successor that took over keeps it.
        self.assertFalse(crew.orphaned(gone, {"succ"}, listed))
        # A record that names no chat by session can't be told, whatever its name reaches now.
        self.assertIsNone(crew.orphaned({"report_to": "@coord2"}, set(), listed))
        self.assertIsNone(crew.orphaned({"name": "worker3"}, set(), listed))
        # Nor one whose report went to a name that was no chat when it started: the chat that started it is no
        # proof, as long as its own roster entry doesn't say where it reports now.
        late = {"report_to": "@late", "report_to_sessions": [], "started_by_session": "gone"}
        self.assertIsNone(crew.orphaned(late, set(), listed))
        self.assertFalse(crew.orphaned(late, {"succ"}, listed))
        self.assertTrue(crew.orphaned(late, {"old"}, listed))

    def test_a_chat_that_signed_out_counts_as_gone_though_still_listed(self):
        # agent-mail sets signedOut on SessionEnd and `agent-mail leave` and lists the chat for another day; a lease
        # that only lapsed leaves it null (dotfiles 6c48a69, 2026-12-15).
        others = [e for e in self.ROSTER if e["session"] != "SY"]
        ended = dict(self.ROSTER[1], live=False, reachable=False, signedOut="2026-12-15T15:14:53Z")
        lapsed = dict(self.ROSTER[1], live=False, reachable=False, signedOut=None)
        self.assertEqual(crew.present(others + [ended]), {"sx", "t1", "t2"})
        self.assertTrue(crew.orphaned(self.WORKER, set(), crew.present(others + [ended])))
        self.assertFalse(crew.orphaned(self.WORKER, set(), crew.present(others + [lapsed])))
        # A successor that took over counts while it has not signed out itself.
        succ = {"address": "succ", "harness": "claude", "session": "SUCC", "ref": "eee555", "signedOut": None}
        self.assertFalse(crew.orphaned(self.WORKER, {"succ"}, crew.present(others + [ended, succ])))
        succ_ended = dict(succ, signedOut="2026-12-15T15:20:00Z")
        self.assertTrue(crew.orphaned(self.WORKER, {"succ"}, crew.present(others + [ended, succ_ended])))
        # An agent-mail from before the field: every listed chat counts.
        self.assertFalse(crew.orphaned(self.WORKER, set(), crew.present(self.ROSTER)))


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
        self.assertIn("--no-server", argv)
        # agy takes the prompt as the value of -p; the window attaches it as -p=PROMPT.
        self.assertNotIn("-p", argv)
        self.assertEqual(argv[argv.index("--model") + 1], crew.DEFAULTS["neon_model"])
        self.assertEqual(argv[argv.index("--effort") + 1], crew.DEFAULTS["neon_effort"])
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertNotIn("--name", argv)

    def test_helium(self):
        argv = crew.agent_argv(False, None, None, "unused", "worker3", helium=True)
        self.assertEqual(argv[0], "agy")
        self.assertIn("--no-server", argv)
        self.assertIn("--dangerously-skip-permissions", argv)
        self.assertNotIn("-p", argv)
        self.assertEqual(argv[argv.index("--model") + 1], crew.DEFAULTS["helium_model"])
        self.assertEqual(argv[argv.index("--effort") + 1], crew.DEFAULTS["helium_effort"])
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        custom = crew.agent_argv(False, "gemini-helium", "high", "unused", "worker3", helium=True)
        self.assertEqual(custom[custom.index("--effort") + 1], "high")

    def test_values_that_would_split_a_tmux_command_are_refused(self):
        for bad in ("opus;", "a b", "-x"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                crew.agent_argv(False, bad, None, "s", "w")


class OpenNeons(unittest.TestCase):
    """The pure parts of `crew open`: names, the first prompt, the command lines."""

    def test_names(self):
        for good in ("px-tako", "tako", "a", "neon-7", "workers", "alles", "locals", "probantforCrew1", "Px_tako", "x" * 64):
            with self.subTest(good=good):
                self.assertEqual(crew.open_name(good), good)
        # A one-shot worker's, crew's start window, what agent-mail gives hosted, app and numbered chats, its fixed names.
        # tmux would take a number for a window's index, and the name is a file's too.
        for bad in ("worker3", "worker3b", "Worker3", crew.START, "cloud-07", "cloudOrchestrator-7", "app-x", "local-3",
                    "localOrchestrator-3", "localorchestrator-3", "human", "All", "orchestrator", "unbekannt", "3", "3px",
                    "neon-nami-0123456789",
                    "px tako", "px.tako", "../x", "täko", "\u212aarl", "x" * 65, ""):
            with self.subTest(bad=bad), self.assertRaises(crew.argparse.ArgumentTypeError):
                crew.open_name(bad)

    def test_case_and_the_at_sign_make_no_difference(self):
        self.assertEqual(crew.open_name("@px-tako"), "px-tako")
        self.assertEqual(crew.worker_name("@worker3"), "worker3")
        self.assertEqual(crew.spelled("PROBANTFORCREW1", {"probantforCrew1", "worker1"}), "probantforCrew1")
        self.assertEqual(crew.spelled("px-tako", {"probantforCrew1"}), "px-tako")
        self.assertIn("probantforCrew1 is a chat of crew's already", crew.taken_by("Probantforcrew1", {}, [], {"probantforCrew1"}))
        roster = [{"harness": "agy", "address": "localOrchestrator-574", "label": "probantforCrew1", "ref": "ab12"}]
        self.assertIn("`crew enter Probantforcrew1` goes in", crew.taken_by("Probantforcrew1", {}, roster, set()))
        # Nobody can enter a Claude Code chat or a run of `agy -p`, so nothing promises it.
        for other in ({"harness": "claude"}, {"oneshot": True}):
            self.assertNotIn("crew enter", crew.taken_by("Probantforcrew1", {}, [roster[0] | other], set()))

    def test_one_shot_workers_come_first_and_by_number(self):
        self.assertEqual(crew.in_order({"worker10", "px-tako", "worker2", "ada"}), ["worker2", "worker10", "ada", "px-tako"])

    def test_a_taken_name_says_whose_it_is(self):
        roster = [{"harness": "agy", "address": "localWorker-7", "aliases": ["px-tako"], "ref": "ab12"}]
        self.assertIn("agent-mail knows @localWorker-7 [ab12]", crew.taken_by("px-tako", {}, roster, set()))
        self.assertIn("`crew stop px-tako` ends the chat", crew.taken_by("px-tako", {"px-tako": {}}, [], set()))
        self.assertIn("`crew enter px-tako` goes in", crew.taken_by("px-tako", {}, [], {"px-tako"}))
        self.assertIsNone(crew.taken_by("px-kani", {"px-tako": {}}, roster, {"px-tako"}))

    def test_the_first_prompt_explains_all_to_a_chat_that_knows_nothing(self):
        text = crew.open_text("Count the files.\n", "px-tako", "Neon", Path("/w/x"), "coord1", "@coord1")
        for told in ("You are px-tako, a Neon chat (agy) on Alexander's Mac, just started with `crew open` by @coord1.",
                     "`agent-mail join --name px-tako`", "You work in /w/x.", "Alexander can come into this chat at any time",
                     "`agent-mail report '<text>'`, which goes to @coord1", "This chat stays open.",
                     "`agent-mail send '@coord1' '<question>'`", "The order:\n\nCount the files."):
            with self.subTest(told=told):
                self.assertIn(told, text)
        # The lines agent-mail and other tools read stand alone at the end, once each.
        self.assertTrue(text.endswith("\n\nWorker: px-tako\nReport to: @coord1\n"), text[-80:])
        self.assertEqual(crew.REPORT_LINE.findall(text), ["@coord1"])
        self.assertNotIn("{", text)

    def test_the_orders_own_report_line_names_the_target_everywhere(self):
        text = crew.open_text("Go.\nReport to: @boss", "px-tako", "Neon", Path("/w"), "@other", None)
        self.assertIn("which goes to @boss", text)
        self.assertNotIn("@other", text)
        self.assertIn("just started with `crew open`. You know nothing yet", text)
        self.assertEqual(crew.REPORT_LINE.findall(text), ["@boss"])

    def test_an_order_nobody_waits_for_is_answered_in_the_chat(self):
        text = crew.open_text("Count the files.\n", "px-tako", "Neon", Path("/w"), None, None)
        self.assertIn("When it is done, say here what you did", text)
        self.assertNotIn("agent-mail report", text)
        self.assertTrue(text.endswith("The order:\n\nCount the files.\n\nWorker: px-tako\n"), text[-80:])

    def test_without_an_order_nobody_waits_for_a_report(self):
        for order in ("", " \n"):
            text = crew.open_text(order, "px-tako", "Helium", Path("/w"), "@coord1", None)
            self.assertIn("There is no order yet.", text)
            self.assertIn("a Helium chat", text)
            self.assertEqual(crew.REPORT_LINE.findall(text), [])
            self.assertNotIn("The order:", text)
            self.assertTrue(text.endswith("\n\nWorker: px-tako\n"))

    def test_the_command_lines(self):
        argv = crew.open_argv(False, None, None, Path("/w/C#x"))
        self.assertEqual(argv[:2], ["agy", "--server"])
        self.assertEqual((argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]),
                         (crew.DEFAULTS["neon_model"], crew.DEFAULTS["neon_effort"]))
        self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), {"trustedWorkspaces": ["/w/C#x"]})
        for never in ("-p", "--no-server", "--output-format"):
            self.assertNotIn(never, argv)
        helium = crew.open_argv(True, None, "low", Path("/w"))
        self.assertEqual((helium[helium.index("--model") + 1], helium[helium.index("--effort") + 1]),
                         (crew.DEFAULTS["helium_model"], "low"))
        self.assertEqual(crew.enter_argv(UUID1, Path("/w")), ["agy", "--server", "--settings",
                                                              '{"trustedWorkspaces": ["/w"]}', "--conversation", UUID1])
        window = crew.window_argv(True, argv, Path("/s/l"), Path("/s/o"), Path("/w"), "CREW_WORKER=px-tako/t",
                                  WindowArgv.ENV, stays=True)
        zsh = window.index("/bin/zsh")
        self.assertEqual(window[zsh:zsh + 6], ["/bin/zsh", "-c", crew.RUN_OPEN, "crew-open", "/s/o", "/w"])


class WindowArgv(unittest.TestCase):
    ENV = {"HOME": "/h", "PATH": "/bin", "USER": "u", "CLAUDE_CODE_SESSION_ID": "caller", "TMUX": "/tmp/x,1,0",
           "ANTIGRAVITY_CONVERSATION_ID": "caller", "ANTHROPIC_API_KEY": "k", "LANG": "C.UTF-8",
           "TERM": "xterm-caller"}
    MARK = "CREW_WORKER=worker1/t0k"

    def pairs(self, argv):
        self.assertEqual(argv[:4], ["/bin/sh", "-c", crew.ENTER, "crew-env"])
        return dict(p.split("=", 1) for p in argv[4:argv.index("/bin/zsh")])

    def test_claude_gets_a_clean_environment_the_skip_variable_and_the_mark(self):
        argv = crew.window_argv(False, ["claude", "-p"], Path("/s/w.log"), Path("/s/w.order.txt"), Path("/w/C#x"),
                                self.MARK, self.ENV)
        env = self.pairs(argv)
        self.assertEqual(set(env) - set(crew.KEEP_ENV), set(crew.CLAUDE_ENV) | {"CREW_WORKER"})
        self.assertEqual((env["HOME"], env["CREW_WORKER"]), ("/h", "worker1/t0k"))
        # `claude -p` stopped worker14's background reviewer 10 minutes after its last turn (Claude Code 2.1.347).
        self.assertEqual(env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"], str(3 * 60 * 60 * 1000))
        self.assertGreater(int(env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"]), 60 * 60 * 1000)
        zsh = argv.index("/bin/zsh")
        # The folder is an argument for cd, so tmux never sees it as an option it expands.
        self.assertEqual(argv[zsh + 1:zsh + 7],
                         ["-c", crew.RUN_CLAUDE, "crew-worker", "/s/w.log", "/s/w.order.txt", "/w/C#x"])
        self.assertEqual(argv[-2:], ["claude", "-p"])

    def test_neon_gets_no_skip_variable_and_runs_under_a_process_of_crews(self):
        argv = crew.window_argv(True, ["agy"], Path("/s/w.log"), Path("/s/w.order.txt"), Path("/w"), self.MARK,
                                self.ENV, python="/py", crew=Path("/c/crew"))
        self.assertEqual(set(self.pairs(argv)) - set(crew.KEEP_ENV), {"CREW_WORKER"})
        zsh = argv.index("/bin/zsh")
        self.assertEqual(argv[zsh + 2:], [crew.RUN_TURNS, "crew-worker", "/py", "/c/crew", "_run", "worker1"])

    def test_the_pane_keeps_tmuxs_term_and_nothing_else(self):
        self.assertNotIn("TERM", self.pairs(crew.window_argv(False, ["claude"], Path("/l"), Path("/o"), Path("/w"),
                                                             self.MARK, self.ENV)))
        done = subprocess.run(["/bin/sh", "-c", crew.ENTER, "crew-env", "A=1", "/usr/bin/env"], capture_output=True,
                              text=True, env={"TERM": "tmux-256color", "LEAK": "x", "PATH": "/usr/bin:/bin"})
        self.assertEqual(done.stdout.splitlines(), ["TERM=tmux-256color", "A=1"])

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
        names = ["worker", "worker0", "worker1x", "coworker3", "@worker2", None, crew.START]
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
                 '{"event":"init","conversation_id":"%s","init":{}}\n' % UUID1.upper()]
        self.assertEqual(crew.conversation_id(lines), UUID1)
        self.assertIsNone(crew.conversation_id(["not json\n", '["init"]\n']))

    def test_only_a_uuid_becomes_a_path_or_an_argument(self):
        # The id becomes AGY_BRAIN/<id> and an argument of `agy conversations clean`.
        for bad in ("../../.ssh", "--all", "4DB12805-D19C", f"{UUID1}/..", f"{UUID1} --all", ""):
            with self.subTest(bad=bad):
                line = json.dumps({"event": "init", "conversation_id": bad}) + "\n"
                self.assertIsNone(crew.conversation_id([line]))
                self.assertIsNone(crew.session_of({"harness": "claude", "session": bad}))
        self.assertEqual(crew.session_of({"harness": "claude", "session": UUID1.upper()}), UUID1)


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

    def test_shared_servers_and_daemons(self):
        cases = {
            "tmux -L tgc -f /dev/null new-session -d": "tmux server",
            "/opt/homebrew/bin/tmux attach": "tmux server",
            "/usr/local/share/dotnet/sdk/11.0.101/Roslyn/bincore/VBCSCompiler -pipename:x": "Roslyn compiler server",
            "dotnet /sdk/Roslyn/bincore/VBCSCompiler.dll -pipename:x": "Roslyn compiler server",
            "/usr/local/share/dotnet/sdk/11.0.101/MSBuild /noautoresponse /nologo /nodemode:1": "MSBuild node",
            "dotnet /sdk/MSBuild.dll /nologo /nodemode:1 /nodeReuse:true": "MSBuild node",
            "dotnet exec /sdk/Sdks/Microsoft.NET.Sdk.Razor/tools/rzc.dll server -p x": "Razor compiler server",
            "/usr/bin/java -cp /g/lib/gradle-launcher.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon 9.2":
                "Gradle daemon",
            "java -cp k.jar org.jetbrains.kotlin.daemon.KotlinCompileDaemon --daemon-runFilesPath x": "Kotlin daemon",
            "gpg-agent --homedir /h/.gnupg --use-standard-socket --daemon": "gpg-agent",
            "/opt/homebrew/bin/gpg-agent --daemon": "gpg-agent",
            "ssh-agent -s": "ssh-agent",
            "ssh -o ControlMaster=auto -o ControlPersist=600 git@github.com": "ssh connection master",
            "ssh: /h/.ssh/cm-git@github.com:22 [mux]": "ssh connection master",
            "/opt/homebrew/opt/git/libexec/git-core/git fsmonitor--daemon run --detach": "git fsmonitor daemon",
            # sharedServer "auto-start": the first agy that needs it starts it, also from a worker's shell.
            "/h/.local/libexec/agy server run": "agy server",
            "agy --add-dir ../shared server run": "agy server",
        }
        for command, label in cases.items():
            with self.subTest(command=command):
                self.assertEqual(crew.shared_server(command, True), label)
        # Below the worker, a tmux client and the worker's own ssh are no servers; the rest are the same.
        for command, label in cases.items():
            with self.subTest(command=command, on_its_own=False):
                below = command.startswith(("tmux ", "/opt/homebrew/bin/tmux", "ssh ", "ssh:"))
                self.assertEqual(crew.shared_server(command, False), None if below else label)
        # An agent's command line carries its order, so a word in the order makes no server.
        for command in ("claude -p -- run tmux ls", "agy -p=fix the tmux test", "sleep 30", "",
                        "claude --name worker1 -p -- fix the VBCSCompiler crash and /nodemode: in gpg-agent",
                        "ssh git@github.com git-upload-pack x", "git log --grep fsmonitor--daemon",
                        "dotnet build -c Release", "java -jar app.jar", "agy server status", "agy --server -i=run it",
                        "agy -p=why does the server hang"):
            with self.subTest(command=command):
                self.assertIsNone(crew.shared_server(command, True))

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

    # 50 is crew's tmux server, whose command line on macOS kept the first client's, with worker1's mark; 51 is
    # worker1's window and 61 worker2's; 99 is crew stop itself.
    TABLE = [" 1 0 launchd", " 50 1 tmux -L crew new-session -n worker1 /usr/bin/env -i CREW_WORKER=worker1/t",
             " 51 50 /bin/zsh -c run", " 52 51 claude -p -- order", " 53 52 node x", " 61 50 /bin/zsh -c run",
             " 62 61 claude -p -- order", " 70 1 python3 orphan.py", " 80 1 gpg-agent --daemon",
             " 81 80 pinentry-mac", " 99 1 crew stop worker1"]

    def test_crews_tmux_server_is_no_workers_process(self):
        take, shared, doubt = crew.select_processes(self.TABLE, {50, 52, 70, 99}, set(), {99, 1}, 50)
        # Neither the server nor worker2's window, and no "shared server" note for crew's own.
        self.assertEqual((take, shared, doubt), ({52, 53, 70}, {}, set()))

    def test_a_daemon_the_worker_started_is_left_with_what_runs_below_it(self):
        take, shared, doubt = crew.select_processes(self.TABLE, {70, 80}, {51}, set(), 50)
        self.assertEqual((take, shared, doubt), ({51, 52, 53, 70}, {80: "gpg-agent"}, set()))

    def test_a_tmux_server_the_worker_started_leaves_the_rest_in_doubt(self):
        # 90 is a tmux server worker1 started, which passed its mark to a pane of another agent (91) and to what
        # that pane started in a session of its own (95); 70 is worker1's own orphan, which looks the same.
        table = self.TABLE + [" 90 1 tmux -L tgc new-session -d", " 91 90 /bin/zsh", " 95 1 python3 waiter.py"]
        take, shared, doubt = crew.select_processes(table, {52, 70, 90, 91, 95}, {51}, set(), 50)
        self.assertEqual((take, shared, doubt), ({51, 52, 53}, {90: "tmux server"}, {70, 95}))

    def test_a_tmux_client_is_no_server(self):
        # A `crew ls` or `tmux ls` in the window runs a tmux client (54); it switches on no doubt, so the worker's
        # orphan (70) goes. A client the stop made an orphan (55, in the window before the interrupt) is none either.
        table = self.TABLE + [" 54 52 tmux -L crew list-windows", " 55 1 tmux -L crew wait-for x"]
        take, shared, doubt = crew.select_processes(table, {52, 70}, {51, 55}, set(), 50)
        self.assertEqual((take, shared, doubt), ({51, 52, 53, 54, 55, 70}, {}, set()))
        # A tmux server runs on its own: under launchd, or under a subreaper (Linux) that is none of the worker's.
        for lines in ([" 90 1 tmux -L tgc new-session -d"], [" 30 1 systemd --user", " 90 30 tmux -L tgc new -d"]):
            with self.subTest(lines=lines):
                self.assertEqual(crew.select_processes(self.TABLE + lines, {52, 70, 90}, {51}, set(), 50),
                                 ({51, 52, 53}, {90: "tmux server"}, {70}))

    def test_a_process_started_between_the_reads_of_ps_is_taken(self):
        # 77 started after the first read of start times; the table and a second read name it.
        first, later = " 51 Mon Dec 14 10:00:01 2026\n", " 51 Mon Dec 14 10:00:01 2026\n 77 Mon Dec 14 10:00:09 2026\n"
        reads = []
        def ps(argv, **_):
            if argv[-1] == "pid=,lstart=":
                reads.append(argv)
                return subprocess.CompletedProcess(argv, 0, first if len(reads) == 1 else later, "")
            return subprocess.CompletedProcess(argv, 0, "  1 0 launchd\n 51 1 /bin/zsh\n 77 51 python3 x.py\n", "")
        with mock.patch.object(crew.tmux_core, "run", ps):
            take, _, _ = crew.worker_processes(None, [51], None)
        self.assertEqual(take, {51: "Mon Dec 14 10:00:01 2026", 77: "Mon Dec 14 10:00:09 2026"})
        self.assertEqual(len(reads), 2)

    def test_an_ssh_master_is_shared_once_it_runs_on_its_own(self):
        table = [" 1 0 launchd", " 51 1 /bin/zsh", " 52 51 ssh -o ControlMaster=auto host make",
                 " 60 1 ssh -o ControlMaster=auto -o ControlPersist=600 host"]
        self.assertEqual(crew.select_processes(table, {52, 60}, {51}, set(), None), ({51, 52}, {60: "ssh connection master"}, set()))

    def test_a_program_path_with_spaces(self):
        folder = Path(tempfile.mkdtemp(prefix="crew-jbr "))
        self.addCleanup(shutil.rmtree, folder, True)
        java = folder / "Android Studio.app" / "bin" / "java"
        java.parent.mkdir(parents=True)
        java.write_text("")
        self.assertEqual(crew.shared_server(f"{java} -Xmx2g -cp g.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon 9",
                                            False), "Gradle daemon")
        # Words before the first option that are no single file stay words.
        self.assertIsNone(crew.shared_server("node /x/cli.js /usr/bin/tmux -L x", True))


class Leftovers(unittest.TestCase):
    def test_dead_sockets_with_the_command_that_removes_each(self):
        found = crew.dead_sockets({Path("/tmp/tmux-501/b"): False, Path("/tmp/tmux-501/crew"): True,
                                   Path("/tmp/tmux-501/a b"): False})
        self.assertEqual([f["command"] for f in found], ["rm '/tmp/tmux-501/a b'", "rm /tmp/tmux-501/b"])
        self.assertEqual(found[1]["what"], "/tmp/tmux-501/b: no tmux server answers")

    def test_files_of_a_worker_without_a_window(self):
        files = {"worker10": ["worker10.json", "worker10.log"], "worker2": ["worker2.log"], "worker3": ["worker3.json"]}
        wins = {"worker3": {"dead": True}}
        found = crew.stale_files(files, wins)
        self.assertEqual([(f["what"], f["command"]) for f in found],
                         [("worker2: worker2.log and no window", "crew stop worker2"),
                          ("worker10: worker10.json, worker10.log and no window", "crew stop worker10")])

    def test_live_entries_of_workers_without_a_process(self):
        roster = [
            {"harness": "agy", "session": "c1", "address": "worker4", "ref": "c1c1c1", "live": True},  # window exited
            {"harness": "claude", "session": "s5", "address": "worker5", "ref": "a5", "live": True},  # still runs
            {"harness": "claude", "session": "s6", "address": "worker6", "live": True},  # its --session-id runs
            {"harness": "agy", "session": "c7", "address": "neon-x", "aliases": ["worker7"], "ref": "c7", "live": True},
            {"harness": "claude", "session": "s8", "address": "worker8", "live": False},
            {"harness": "claude", "session": "s9", "address": "coord1", "live": True},  # no worker of crew's
        ]
        workers = {("agy", "c1"): "worker4", ("claude", "s5"): "worker5"}
        found = crew.stale_entries(roster, workers, {"worker5"}, {"worker4"}, {"s6"})
        self.assertEqual([(f["what"], f["command"]) for f in found], [
            ("@worker4 [c1c1c1] (worker4) is marked live, but has no running window or process", "crew stop worker4"),
            ("@neon-x [c7] (worker7) is marked live, but has no running window or process",
             "agent-mail leave '@neon-x [c7]'")])

    def test_uuids_on_command_lines(self):
        lines = [f"claude --session-id {UUID1.upper()} --name worker1 -p -- x", "sleep 30", ""]
        self.assertEqual(crew.uuids_in(lines), {UUID1})


class VitalsLine(unittest.TestCase):
    def test_names_the_worker_its_model_folder_and_coordinator(self):
        self.assertEqual(crew.vitals_line("worker3", True, "gemini-4-neon", Path("/w/x"), "@coord1"),
                         "Running: worker3 (Neon gemini-4-neon) in /w/x, for @coord1; `crew ls` shows the report, "
                         "`crew stop worker3` ticks this line")
        self.assertEqual(crew.vitals_line("worker4", False, "gemini-helium", Path("/w/x"), "@coord1", helium=True),
                         "Running: worker4 (Helium gemini-helium) in /w/x, for @coord1; `crew ls` shows the report, "
                         "`crew stop worker4` ticks this line")

    def test_the_item_add_made(self):
        # vitals checklist add may return a compact receipt (itemID / item.id) or a legacy full checklist whose audit
        # names the item it added (vitals CLI, 2026-12-15), or items without audit.
        answer = json.dumps({"audit": [{"action": "added", "itemID": "old", "text": "t"},
                                       {"action": "checked", "itemID": "old", "text": "t"},
                                       {"action": "added", "itemID": "new", "text": "t"}]})
        self.assertEqual(crew.added_item(answer, "t"), "new")
        self.assertIsNone(crew.added_item(answer, "other"))
        self.assertIsNone(crew.added_item("not json", "t"))
        self.assertIsNone(crew.added_item("[]", "t"))
        compact = json.dumps({"id": UUID1, "revision": 2, "itemID": "compact-1", "done": False, "forHuman": False})
        self.assertEqual(crew.added_item(compact, "t"), "compact-1")
        nested = json.dumps({"id": UUID1, "revision": 2, "item": {"id": "nested-1"}})
        self.assertEqual(crew.added_item(nested, "t"), "nested-1")
        items_only = json.dumps({"id": UUID1, "items": [{"id": "i1", "text": "t"}, {"id": "i2", "text": "other"}]})
        self.assertEqual(crew.added_item(items_only, "t"), "i1")
        self.assertEqual(crew.added_item(items_only, "missing"), "i2")
        empty_audit = json.dumps({"id": UUID1, "audit": [], "items": [{"id": "i1", "text": "t"}]})
        self.assertEqual(crew.added_item(empty_audit, "t"), "i1")
        self.assertIsNone(crew.added_item("{}", "t"))
        self.assertIsNone(crew.added_item(json.dumps({"itemID": ""}), "t"))

    def test_a_checklist_id_is_a_uuid(self):
        self.assertEqual(crew.checklist_id(UUID1.upper()), UUID1)
        for bad in ("--all", "x", f"{UUID1} y"):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                crew.checklist_id(bad)


class NeonName(unittest.TestCase):
    def test_agent_mail_names_the_neon_chat_from_outside(self):
        entry = {"address": "neon-work-123", "ref": "c1c1c1"}
        self.assertEqual(crew.neon_join_argv("worker2", entry),
                         ["agent-mail", "join", "--name", "worker2", "@neon-work-123 [c1c1c1]"])


    def test_a_chat_that_agent_mail_does_not_list_has_no_name(self):
        with mock.patch.object(crew, "roster", return_value=[]):
            note = crew.name_neon("worker2", UUID1, 0)
        self.assertEqual(note, f"agent-mail did not list agy conversation {UUID1} within 0 s, so worker2 has no name in agent-mail")
        args = mock.Mock(cmd="n")
        with mock.patch.object(crew, "known_workers", return_value={"worker2": {"named": note}}):
            self.assertIn(f"\n  {note}.\n", crew.run_note(args, "worker2", "@coord1", Path("/w"), {}))

    def test_what_the_caller_hears_when_a_run_does_not_begin(self):
        running, log = {"worker2": {"dead": False}}, mock.Mock()
        with mock.patch.object(crew, "windows", return_value=running), mock.patch.object(crew, "known_workers", return_value={}):
            self.assertEqual(crew.wait_named("worker2", log, 0), "neither agy nor agent-mail has named the chat within 0 s")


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
        self.assertEqual(crew.screen_tail(["a", "b"], 0), [])


class Tools(unittest.TestCase):
    def test_crew_runs_on_the_tmux_core_of_its_own_folder(self):
        # tgc's skill folder carries a copy, which scripts/check_skills.py of the repository keeps equal to this one.
        self.assertEqual(Path(crew.tmux_core.__file__).resolve(), CREW.parent / "tmux_core.py")
        self.assertIs(crew.SERVER.tmux.__func__, crew.tmux_core.Server.tmux)
        self.assertEqual((crew.SERVER.name, crew.START), (crew.SOCKET, "crew-start"))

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
        (crew.STATE / "px-tako.json").write_text('{"name": "px-tako", "harness": "agy", "open": true}')
        for foreign in ("spawn.lock", "notes.md", "a copy.json", ".DS_Store"):
            (crew.STATE / foreign).write_text("{}")
        self.assertEqual(sorted(crew.known_workers()), ["px-tako", "worker3"])
        # Allocation errs on the safe side: any file of a name keeps that name taken.
        self.assertEqual(crew.state_names(), {"px-tako", "worker3", "worker4", "worker7"})

    def test_an_older_record_takes_its_owner_from_its_order(self):
        crew.STATE.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, crew.STATE, True)
        (crew.STATE / "worker5.order.txt").write_text("Do it.\nReport to: @orchestrator1\n\nWorker: worker5\n")
        meta = {"name": "worker5", "harness": "claude"}
        self.assertEqual(crew.recorded_owner("worker5", meta)["report_to"], "@orchestrator1")
        self.assertEqual(crew.recorded_owner("worker5", dict(meta, report_to="@a"))["report_to"], "@a")
        self.assertEqual(crew.recorded_owner("worker6", {"name": "worker6"}), {"name": "worker6"})
        self.assertEqual(crew.recorded_owner("worker5", {}), {})


class SocketAnswers(unittest.TestCase):
    def test_a_listening_socket_answers_and_a_stale_file_does_not(self):
        folder = Path(tempfile.mkdtemp(prefix="crew-sock-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "s"
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        server.listen(1)
        self.assertTrue(crew.socket_answers(path))
        server.close()  # the file stays, as tmux leaves it
        self.assertTrue(path.is_socket())
        self.assertFalse(crew.socket_answers(path))


class Parser(unittest.TestCase):
    def refused(self, argv):
        with self.subTest(argv=argv), self.assertRaises(SystemExit) as caught, mock.patch("sys.stderr", io.StringIO()):
            crew.main(argv)
        self.assertEqual(caught.exception.code, 2, argv)  # argparse's refusal, before crew looks for anything

    def test_stop_takes_a_worker_name_or_all(self):
        for argv in (["stop"], ["stop", "worker1", "--all"], ["stop", "_"], ["stop", crew.START],
                     ["stop", "worker1", "--owner", "@coord1"], ["stop", "worker1", "--any-owner"],
                     ["stop", "--all", "--owner", "@coord1", "--any-owner"], ["stop", "--all", "--orphans"],
                     ["stop", "worker1", "--orphans"], ["stop", "--orphans", "--owner", "@coord1"],
                     ["stop", "--orphans", "--any-owner"]):
            self.refused(argv)

    def test_open_and_enter_take_one_name(self):
        for argv in (["open"], ["open", "worker3"], ["open", "../x"], ["open", "px-tako", "--neon"], ["enter"],
                     ["enter", "@"], ["peek", "../x"], ["stop", "worker1", "--delete"], ["stop", "--all", "--delete"]):
            self.refused(argv)

    def test_a_vitals_list_is_named_by_its_id(self):
        self.refused(["worker", "--list", "--all"])
        self.refused(["worker", "--list", "../x"])

    def test_an_owner_may_carry_its_ref(self):
        self.assertEqual(crew.owner_address("@twin [ddd444]"), "@twin [ddd444]")
        self.assertEqual(crew.owner_address("coord1"), "coord1")
        for bad in ("two words", "@a; rm", ""):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                crew.owner_address(bad)

    def test_peek_takes_a_worker_name_and_one_line_or_more(self):
        # The name becomes a tmux target and a file name in the state folder.
        for argv in (["peek", "../../etc/hosts"], ["peek", "worker1/../x"], ["peek", "worker1", "--lines", "0"],
                     ["peek", "worker1", "--lines", "-3"], ["peek", "worker1", "--lines", "x"]):
            self.refused(argv)

    def test_neon_and_helium_are_mutually_exclusive(self):
        self.refused(["worker", "--neon", "--helium"])

    def test_docs_review_numeric_flags_require_positive_integers(self):
        for argv in (["docs-review", "--round", "0"], ["docs-review", "--max-rounds", "-1"],
                     ["docs-review", "--timeout", "0"]):
            self.refused(argv)


class Help(unittest.TestCase):
    """What somebody sees who types crew for the first time."""

    def crew(self, *args):
        done = subprocess.run([sys.executable, "-B", str(CREW), *args], capture_output=True, text=True, timeout=30)
        return done.returncode, done.stdout, done.stderr

    def test_the_help_is_six_lines_and_what_to_type(self):
        code, shown, _ = self.crew("--help")
        self.assertEqual(code, 0)
        self.assertEqual(shown, """\
crew: Neon and Helium (Gemini) do the work, and you get the report
Usage: crew <command> [<task>]

  nh "<task>"       Neon builds it, Helium checks it, until it holds.
  n "<task>"        Neon does it and reports.
  h ["<what>"]      What is wrong with what I have changed here? Helium reads, and changes nothing.
  (no command)      Who is working, and who still owes me a report?
  enter <name>      Go in and talk to them.
  stop <name>       End them. Nothing they built is lost.

A long task comes on stdin: crew nh < task.md
Details: crew help <command>   Everything else: crew help all
""")
        self.assertEqual(self.crew("help")[1], shown)
        self.assertEqual(self.crew("-h")[1], shown)

    def test_everything_else_stands_one_step_further(self):
        code, shown, _ = self.crew("help", "all")
        self.assertEqual(code, 0)
        self.assertEqual(re.findall(r"(?m)^  ([a-z-]+)(?= ).* {2}\S", shown),
                         ["nh", "n", "h", "enter", "stop", "worker", "open", "docs-review", "ls", "peek", "attach"])
        self.assertEqual(self.crew("help", "stop")[:2], self.crew("stop", "--help")[:2])
        self.assertIn("--foreign-ok", self.crew("help", "nh")[1])

    def wrong(self, *argv):
        code, shown, error = self.crew(*argv)
        self.assertEqual((code, shown), (2, ""))
        return error

    def test_a_wrong_call_learns_the_right_one(self):
        self.assertIn("crew: there is no command nn. Did you mean: crew n\n", self.wrong("nn"))
        self.assertIn("crew: there is no command wroker. Did you mean: crew worker\n", self.wrong("wroker"))
        self.assertIn("crew: there is no command nobody. crew --help shows them", self.wrong("help", "nobody"))
        self.assertIn('To have that built and checked: crew nh "fix the typo"', self.wrong("fix the typo"))
        self.assertIn('To have that built and checked: crew nh "fix the typo"', self.wrong("fix", "the", "typo"))
        self.assertIn("crew stop: whom? crew stop NAME, or crew stop --all for every worker of yours. crew shows the names",
                      self.wrong("stop"))
        self.assertIn("crew enter: whom? crew enter NAME. crew shows the names", self.wrong("enter"))


class TurnsAndBranches(unittest.TestCase):
    """The pure parts of `crew n` and `crew nh`."""

    def test_a_branch_has_the_first_words_of_the_task(self):
        self.assertEqual(crew.branch_name("Pr\u00fcfe die Breite!\nAnd more.", "worker1", []), "crew/prufe-die-breite")
        self.assertEqual(crew.branch_name("\u6771\u4eac", "worker1", []), "crew/worker1")
        self.assertEqual(crew.branch_name("Say more", "worker1", ["main", "crew/say-more", "crew/say-more-2"]), "crew/say-more-3")
        self.assertEqual(crew.branch_name("word " * 40, "worker1", []), "crew/word-word-word-word-word-word-word-word")

    def test_a_long_task_is_named_by_whole_words(self):
        self.assertEqual(crew.first_line("\n Name the demo \nand more"), "Name the demo")
        self.assertEqual(crew.first_line("word " * 40), "word " * 19 + "\u2026")

    def test_what_a_turn_ended_with(self):
        init = '{"event": "init", "conversation_id": "x"}'
        result = '{"event": "result", "result": {"status": "%s", "response": "Done.", "error": "%s"}}'
        self.assertEqual(crew.turn_answer([init, result % ("SUCCESS", "")]), ("Done.", None))
        self.assertEqual(crew.turn_answer([init, result % ("ERROR", "out of quota")]), ("Done.", "out of quota"))
        self.assertEqual(crew.turn_answer(["Error: sign in first\n"]), ("", "Error: sign in first"))
        self.assertEqual(crew.turn_answer([init]), ("", "agy ended without an answer"))

    def test_turn_answer_uses_last_result_and_flags_success_with_error(self):
        init = '{"event": "init", "conversation_id": "x"}'
        ok = '{"event": "result", "result": {"status": "SUCCESS", "response": "First.", "error": ""}}'
        later_err = '{"event": "result", "result": {"status": "ERROR", "response": "Stopped.", "error": "quota"}}'
        ok_with_err = '{"event": "result", "result": {"status": "SUCCESS", "response": "Done.", "error": "quota exceeded"}}'
        self.assertEqual(crew.turn_answer([init, ok, later_err]), ("Stopped.", "quota"))
        self.assertEqual(crew.turn_answer([init, ok_with_err]), ("Done.", "quota exceeded"))

    def test_neon_turn_reports_nonzero_exit_after_success_event(self):
        ok = '{"event": "result", "result": {"status": "SUCCESS", "response": "Done.", "error": ""}}\n'
        fake = mock.MagicMock()
        fake.__enter__.return_value = fake
        fake.stdout = [ok]
        fake.returncode = 137
        meta = {"model": "gemini-4-neon", "effort": "high", "dir": "/tmp"}
        with mock.patch.object(crew.subprocess, "Popen", return_value=fake), mock.patch.object(crew, "render"):
            _, turned = crew.neon_turn("worker1", meta, "hi", "11111111-1111-1111-1111-111111111111", io.StringIO())
        self.assertEqual(turned.broke, "agy exited 137")

    def test_a_window_that_crew_did_not_open_is_nobodys_neon(self):
        row = {"name": "worker4", "harness": "?", "model": None, "checked": False, "task": "(crew has no order of them)", "state": "running",
               "started": None, "now": None, "how": None, "report": "started outside crew", "place": ""}
        self.assertEqual(crew.who_text(row, 7, "coord1", crew.dt.datetime.now().astimezone()),
                         "worker4  Somebody: (crew has no order of them)\n         at work for 0 s; started outside crew")

    def test_how_long_ago(self):
        now = crew.dt.datetime.fromisoformat("2027-01-01T13:00:00+01:00")
        self.assertEqual(crew.ago("2027-01-01T12:59:18+01:00", now), "42 s")
        self.assertEqual(crew.ago("2027-01-01T11:48:00+00:00", now), "12 min")
        self.assertEqual(crew.ago("2027-01-01T10:55:00+01:00", now), "2 h 5 min")


class DocsReviewPure(unittest.TestCase):
    def test_is_doc_path(self):
        for yes in ("README.md", "docs/specs/crew.md", "docs/guide.mdx", "NOTES.txt", "doc.rst", "guide.adoc",
                    "README", "CHANGELOG", "docs/AGENTS", "CLAUDE", "GEMINI"):
            with self.subTest(path=yes):
                self.assertTrue(crew.is_doc_path(yes))
        for no in ("", "scripts/crew", "app.py", "Program.cs", "package.json", "src/main.ts", "Makefile"):
            with self.subTest(path=no):
                self.assertFalse(crew.is_doc_path(no))

    def decision(self, name, **args):
        return crew.readonly_tool_decision({"toolCall": {"name": name, "args": args}})["decision"]

    def test_a_reader_has_the_tools_that_read_and_no_other(self):
        self.assertEqual(set(map(self.decision, ("read_file", "finish", "update_steps"))), {"allow"})
        # The six in the middle are names that agy's tools once had.
        others = ("write_file", "edit_file", "view_file", "view_file_outline", "view_code_item", "find_by_name", "grep_search",
                  "list_dir", "call_mcp_tool", "invoke_subagent", "future_unknown_tool", "")
        self.assertEqual(set(map(self.decision, others)), {"deny"})
        self.assertEqual(crew.readonly_tool_decision({})["decision"], "deny")

    def test_a_shell_command_runs_in_the_sandbox_or_not_at_all(self):
        said = crew.readonly_tool_decision({"toolCall": {"name": "run_command", "args": {"CommandLine": "rg 'a b' ."}}})
        self.assertEqual(said["decision"], "allow")
        words = shlex.split(said["overwrite"]["CommandLine"])
        self.assertEqual(words[3:5] + words[-3:], ["/usr/bin/sandbox-exec", "-p", "/bin/zsh", "-fc", "rg 'a b' ."])
        # A command that agy names in another way would run as it is.
        self.assertEqual([self.decision("run_command", command="rg x"), self.decision("run_command", CommandLine=" "),
                          self.decision("run_command")], ["deny"] * 3)

    def test_docs_review_hooks_matches_all_tools(self):
        hooks = crew.docs_review_hooks("/usr/bin/python3", Path("/opt/crew"))
        pre = hooks["crew-readonly"]["PreToolUse"]
        self.assertEqual(len(pre), 1)
        self.assertEqual(pre[0]["matcher"], "*")
        self.assertIn("_readonly-hook", pre[0]["hooks"][0]["command"])

    def test_a_hook_that_cannot_answer_says_no(self):
        # agy lets a call through when a hook fails or is late (its docs/hooks.md, 1.6.7), and this Mac can be slow.
        (hook,) = crew.docs_review_hooks(sys.executable, Path("/gone/crew"))["crew-readonly"]["PreToolUse"][0]["hooks"]
        done = subprocess.run(["/bin/sh", "-c", hook["command"]], input="{}", capture_output=True, text=True)
        self.assertEqual((done.returncode, json.loads(done.stdout)["decision"]), (0, "deny"))
        self.assertGreaterEqual(hook["timeout"], 60)

    def test_parse_docs_review_verdict(self):
        ok_raw = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "duration_seconds": 4.2,
            "structured_output": {
                "approved": True,
                "summary": "All claims verified.",
                "findings": [{"severity": "minor", "file": "README.md", "issue": "nit", "fix": "optional"}],
            },
        })
        verdict = crew.parse_docs_review_verdict(ok_raw)
        self.assertTrue(verdict["approved"])
        self.assertEqual(verdict["conversation_id"], UUID1)

        # A major or blocker finding forces approved=False even if the model set approved=True.
        forced_raw = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "structured_output": {
                "approved": True,
                "summary": "Missed flag.",
                "findings": [{"severity": "major", "file": "SKILL.md", "issue": "wrong flag", "fix": "fix it"}],
            },
        })
        forced = crew.parse_docs_review_verdict(forced_raw)
        self.assertFalse(forced["approved"])
        self.assertTrue(forced["model_approved"])

        # Fallback to JSON inside `response`.
        fallback_raw = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "response": json.dumps({"approved": True, "summary": "ok", "findings": []}),
        })
        self.assertTrue(crew.parse_docs_review_verdict(fallback_raw)["approved"])

        for bad in ("not json", "[]", json.dumps({"status": "ERROR", "error": "boom"}),
                    json.dumps({"status": "SUCCESS", "structured_output": {"summary": "missing approved"}})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                crew.parse_docs_review_verdict(bad)

    def test_parse_reading_rejects_non_object_findings(self):
        raw = json.dumps({"status": "SUCCESS", "structured_output": {"summary": "ok", "findings": ["missing flag"]}})
        with self.assertRaises(ValueError):
            crew.parse_reading(raw)

    def test_parse_docs_review_verdict_normalizes_case_and_rejects_bad_findings(self):
        upper = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "structured_output": {
                "approved": True,
                "summary": "Upper.",
                "findings": [{"severity": "BLOCKER", "file": "README.md", "issue": "broken", "fix": "fix"}],
            },
        })
        verdict = crew.parse_docs_review_verdict(upper)
        self.assertFalse(verdict["approved"])
        self.assertEqual(verdict["findings"][0]["severity"], "blocker")

        unknown = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "structured_output": {
                "approved": True,
                "summary": "Unknown.",
                "findings": [{"severity": "critical", "file": "README.md", "issue": "bad", "fix": "fix"}],
            },
        })
        with self.assertRaises(ValueError):
            crew.parse_docs_review_verdict(unknown)

        non_dict = json.dumps({
            "status": "SUCCESS",
            "conversation_id": UUID1,
            "structured_output": {"approved": True, "summary": "Bad.", "findings": ["not an object"]},
        })
        with self.assertRaises(ValueError):
            crew.parse_docs_review_verdict(non_dict)

    def test_an_approval_counts_only_for_the_text_the_reviewer_read(self):
        outcome = crew.docs_review_outcome
        self.assertEqual(outcome(True, [], False), (0, "APPROVED"))
        self.assertEqual(outcome(True, ["README.md"], False)[0], 4)
        self.assertEqual(outcome(True, ["README.md"], True)[0], 4)  # nothing to escalate: the reviewer asked for nothing
        self.assertNotIn("APPROVED", outcome(True, ["README.md"], False)[1])
        for changed_since in ([], ["README.md"]):
            self.assertEqual(outcome(False, changed_since, False)[0], 1)
            self.assertEqual(outcome(False, changed_since, True)[0], 3)

    def test_a_crash_is_no_request_for_changes(self):
        out = io.StringIO()
        with mock.patch.object(crew, "review_docs", side_effect=KeyError("lost")), contextlib.redirect_stdout(out):
            self.assertEqual(crew.main(["docs-review", "--json"]), 2)
        self.assertIn("lost", json.loads(out.getvalue())["error"])

    def test_paths_in_the_snapshot_become_paths_of_the_repository(self):
        tree, repo = Path("/tmp/crew-docs-review-1-x/snapshot/nami"), Path("/src/nami")
        verdict = {"summary": f"`git -C {tree} log` agrees", "approved": True, "usage": None,
                   "findings": [{"file": f"{tree}/docs/a b.md", "issue": f"see {tree}/x.py:3 and docs/b.md"}]}
        self.assertEqual(crew.with_repository_paths(verdict, tree, repo), {
            "summary": "`git -C /src/nami log` agrees", "approved": True, "usage": None,
            "findings": [{"file": "docs/a b.md", "issue": "see x.py:3 and docs/b.md"}]})

    def test_the_prompt_sends_the_reviewer_to_the_snapshot(self):
        prompt = crew.docs_review_prompt(Path("/tmp/s/nami"), ["docs/a.md"], [".idea/", "artifacts/"], "+new", 1, 4)
        self.assertIn("- /tmp/s/nami/docs/a.md\n", prompt)
        self.assertIn("full codebase in /tmp/s/nami (", prompt)
        self.assertIn("read the copy, not the folder it was taken from", prompt)
        self.assertIn("Ignored, but there in the project: .idea/, artifacts/. Of any other path", prompt)
        # doc-reads of the dotfiles tells a review's transcript by how its prompt starts.
        self.assertTrue(prompt.startswith("You are performing a strict, read-only documentation review"))

    def test_readonly_hook_cli_emits_allow_or_deny_json(self):
        allow = subprocess.run([sys.executable, "-B", str(CREW), "_readonly-hook"],
                               input=json.dumps({"toolCall": {"name": "read_file", "args": {}}}),
                               capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(allow.stdout)["decision"], "allow")
        deny = subprocess.run([sys.executable, "-B", str(CREW), "_readonly-hook"],
                              input=json.dumps({"toolCall": {"name": "write_file", "args": {}}}),
                              capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(deny.stdout)["decision"], "deny")
        malformed = subprocess.run([sys.executable, "-B", str(CREW), "_readonly-hook"],
                                   input="{not-json", capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(malformed.stdout)["decision"], "deny")


# An invented password, put together here so that no scanner stumbles over this file.
SECRET = "".join(("Hx7", "!kub", "Zaun", "42"))
# How a credential stands in a file: HERE is the value.
FORMS = tuple(map(lambda row: (row[0], row[1].replace("HERE", SECRET)), (
    ("app.config", '<add name="Db" connectionString="Server=srv;User Id=app;Password=HERE;Encrypt=True"/>'),
    ("app.config", '<add key="MailPassword" value="HERE"/>'),
    ("web.config", '<network host="mail" userName="app" password="HERE"/>'),
    ("Release.pubxml", "<Password>HERE</Password>"),
    ("appsettings.json", '{ "Smtp": { "Password": "HERE" } }'),
    ("appsettings.Test.json", '{ "ConnectionStrings": { "Db": "Server=srv;Password=HERE;" } }'),
    ("latest.json", '{ "client_secret": "HERE" }'),
    ("a.yml", "password: HERE"),
    ("a.yml", "  password: 'HERE' # old"),
    ("compose.yml", "      - DB_PASSWORD=HERE"),
    (".env", "DB_PASS=HERE"),
    (".env.local", 'export TOKEN="HERE"'),
    ("app.ini", "Kennwort = HERE"),
    ("Dockerfile", "ENV A=1 DB_PASSWORD=HERE B=2"),
    ("compose.yml", "      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-HERE}"),
    ("web.config", '<machineKey validationKey="q8ZrT2mVb5LxW9keJ3uf" decryptionKey="AutoGenerate"/>'),
    ("run.ps1", "$s = ConvertTo-SecureString 'HERE' -AsPlainText -Force"),
    ("make.sql", "CREATE USER app IDENTIFIED BY 'HERE';"),
    ("README.md", "Das Passwort ist HERE und gilt noch."),
    ("run.sh", "PGPASSWORD=HERE psql -h srv"),
    ("run.cmd", 'set "DB_PASSWORD=HERE"'),
    ("run.ps1", "$env:DB_PASSWORD = 'HERE'"),
    ("run.ps1", 'Connect-Server -User app -Password "HERE"'),
    ("make.sql", "CREATE LOGIN app WITH PASSWORD = N'HERE';"),
    ("A.cs", 'string password = "HERE";'),
    ("A.cs", 'public string Password { get; set; } = "HERE";'),
    ("A.cs", 'client.Credentials = new NetworkCredential("app", "HERE");'),
    ("A.cs", 'h["X-Api-Key"] = "HERE";'),
    ("a.vb", 'Dim password As String = "HERE"'),
    ("a.py", 'pw = os.getenv("DB_PASSWORD", "HERE")'),
    ("a.ts", 'const pw = process.env.DB_PASSWORD || "HERE";'),
    ("a.go", 'password := "HERE"'),
    ("README.md", "- **Passwort:** `HERE`"),
    ("README.md", "Authorization: Bearer HERE"),
    ("run.sh", 'curl -H "Authorization: Bearer HERE" https://srv/api'),
    ("a.http", "Authorization: Basic q8ZrT2mVb5LxW9keJ3uf=="),
    ("README.md", "curl -s -u app:HERE https://srv/api"),
    ("A.cs", 'var u = "https://app:HERE@git.example/r.git";'),
    ("tests/a.txt", "gh" + "p_" + "q8ZrT2mVb5LxW9keJ3ufq8ZrT2mVb5LxW9ke"),
    ("id_rsa", "-----BEGIN OPENSSH " + "PRIVATE KEY-----"),
)))
# What only looks like one: empty, a variable, a name, an example, an address, a flag, a version, invented test data.
LOOK_ALIKES = tuple(map(lambda row: (row[0], row[1].replace("HERE", SECRET)), (
    ("app.config", '<add key="MailPassword" value=""/>'),
    ("app.config", '<assemblyIdentity name="Newtonsoft.Json" publicKeyToken="30ad4fe6b2a6aeed"/>'),
    ("appsettings.json", '{ "Password": "${DB_PASSWORD}", "TokenUrl": "https://login.example/v2/token" }'),
    ("appsettings.json", '{ "ApiKey": "YOUR-API-KEY", "Secret": "vault:db/till#pw7" }'),
    ("a.yml", "token: ${{ secrets.DEPLOY_TOKEN_2 }}"),
    (".env", "DB_PASSWORD=$OTHER_PW"),
    ("Dockerfile", "ENV DB_PASSWORD=$DB_PASSWORD_1"),
    ("run.sh", "PGPASSWORD=$(cat /run/pw1) psql"),
    ("run.ps1", "Connect-Server -Password $Password1 -Token $env:TOKEN2"),
    ("a.sql", "SELECT * FROM t WHERE Token = @token1"),
    ("A.cs", "string password = request.Password2;"),
    ("A.cs", 'var c = $";Password={pw1};Encrypt=True";'),
    ("A.cs", 'var pw = config.GetPassword("Db2:Password");'),
    ("A.cs", 'string resetPasswordUrl = "/account/password2/new";'),
    ("Page.xaml", '<TextBox x:Name="PasswordBox1" Tag="input1" PasswordChar="*"/>'),
    ("a.py", 'password = os.environ["DB_PASSWORD2"]'),
    ("a.ts", 'test("password", () => login({ password: getPassword2() }));'),
    ("a.py", 'run_id = secrets.token_hex(16), text("model", "claude-opus-5-6")'),
    ("README.md", 'Set `Password = "YourPassword123"` and `--token <TOKEN1>`.'),
    ("README.md", "`dotnet pack -c Release -o artifacts/packages -p:Version=0.12.0`"),
    ("README.md", "**26 judged** pass; **74 of 92** without `Fp0123Ab`, and pass `ErrorLog=file2.sarif`."),
    ("README.md", "one of `agy -p` starts with `active=1` and its token in `cli-server.json`"),
    ("a.yml", "url: https://app:${TOKEN}@git.example"),
    ("tests/RackTests.cs", 'string password = "HERE";'),
    ("src/test/java/LoginTest.java", 'String password = "HERE";'),
    ("a.py", 'password = "HERE"  # gitleaks:allow'),
)))


class LeavesThisMac(unittest.TestCase):
    """What agy reads goes to Google: whose checkout it is, and what looks like a credential."""

    def test_the_owner_stands_before_the_repository_in_its_address(self):
        ours = ("https://github.com/ANcpLua/nami/", "git@github.com:ancplua/nami.git", "ssh://git@github.com:22/ANCPLUA/x",
                "https://someone:t0ken@forge.example/ANcpLua/x.git", "https://forge.example/git/ANcpLua/x")
        self.assertEqual(set(map(crew.owner_in, ours)), {"ancplua"})
        # Retired repositories move to an organization of their own.
        self.assertIn(crew.owner_in("https://github.com/ancplua-attic/skill-forge.git"), crew.OURS)
        others = ("https://github.com/someone/ancplua.git", "https://github.com/ancplua-evil/x", "git@ancplua.example:a/x",
                  "https://ancplua.example/someone/x", "https://github.com/ANcpLua", "")
        self.assertEqual(set(map(crew.owner_in, others)) & crew.OURS, set())

    def test_every_form_of_a_credential(self):
        self.assertEqual(list(itertools.filterfalse(lambda row: crew.credential(row[1], row[0]), FORMS)), [])

    def test_what_only_looks_like_a_credential(self):
        self.assertEqual(list(filter(lambda row: crew.credential(row[1], row[0]), LOOK_ALIKES)), [])


FAKE_CLAUDE = """
import json, os, subprocess, sys, time
home = os.environ["HOME"]
args = sys.argv[1:]
assert args[-2] == "--", args
sid, name, prompt = args[args.index("--session-id") + 1], args[args.index("--name") + 1], args[-1]
os.makedirs(f"{home}/calls", exist_ok=True)
json.dump({"args": args, "env": sorted(os.environ), "term": os.environ.get("TERM"), "cwd": os.getcwd(),
           "ceiling": os.environ.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS")},
          open(f"{home}/calls/claude-{name}.json", "w"))
open(f"{home}/calls/claude-{name}.pid", "w").write(str(os.getpid()))
entry = {"harness": "claude", "session": sid, "address": name, "ref": sid[:6], "live": True,
         "leaveFails": "NOLEAVE" in prompt}
if "Report to:" in prompt:
    # agent-mail takes the last Report to line, and the line ends the address (the Worker line may follow).
    entry.update(reportTo=prompt.rsplit("Report to: ", 1)[1].splitlines()[0].strip(), reported=True)
os.makedirs(f"{home}/roster", exist_ok=True)
json.dump(entry, open(f"{home}/roster/{sid}.json", "w"))
quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if "ORPHAN" in prompt:
    # A child in a session of its own, left behind when the worker exits.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True, **quiet)
    open(f"{home}/calls/orphan.pid", "w").write(str(child.pid))
if "SERVER" in prompt:
    # A tmux server the worker starts first carries its mark, and other sessions may use it.
    subprocess.run(["tmux", "-L", SOCKET + "-shared", "-f", "/dev/null", "new-session", "-d", "sleep 300"], check=True)
if "DAEMON" in prompt:
    # A daemon the worker starts first, as git starts gpg-agent for a signed commit: in a session of its own, with
    # the worker's mark, and serving every later session.
    daemon = subprocess.Popen(["gpg-agent", "-c", "import time; time.sleep(120)"], executable=DAEMON_PYTHON,
                              start_new_session=True, **quiet)
    open(f"{home}/calls/daemon.pid", "w").write(str(daemon.pid))
if "CLIENT" in prompt:
    # A tmux client that lasts, as a `crew ls` or `tmux ls` in the window does for a moment.
    client = subprocess.Popen(["tmux", "-L", SOCKET, "-f", "/dev/null", "wait-for", "crew-test-never"],
                              start_new_session=True, **quiet)
    open(f"{home}/calls/client.pid", "w").write(str(client.pid))
if "DETACHED" in prompt:
    # A process in a session of its own whose parent ended at once, as a tool that daemonizes leaves one.
    subprocess.run([sys.executable, "-c", DETACH, f"{home}/calls/detached.pid"], check=True, **quiet)
if "HYDRA" in prompt:
    # A process that starts a successor in a session of its own when it is asked to end, twice.
    open(f"{home}/calls/hydra.py", "w").write(HYDRA)
    subprocess.Popen([sys.executable, f"{home}/calls/hydra.py", f"{home}/calls/hydra.pids", "0"],
                     start_new_session=True, **quiet)
if "SLEEP" in prompt:
    time.sleep(60)
if "STOPALL" in prompt:
    done = subprocess.run([PYTHON, CREW, "stop", "--all", "--owner", "@coord1", "--grace", "2"], capture_output=True,
                          text=True, env=dict(os.environ, CREW_SOCKET=SOCKET))
    open(f"{home}/calls/stopall.txt", "w").write(done.stdout + done.stderr)
print("fake claude done")
"""

# Starts a sleeping process in a session of its own whose parent ends at once, and writes its pid to argv[1].
DETACH = ("import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], "
          "start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); "
          "open(sys.argv[1], 'w').write(str(p.pid))")

HYDRA = """
import os, signal, subprocess, sys, time
pids, generation = sys.argv[1], int(sys.argv[2])
def successor(*_):
    if generation < 2:
        # The successor starts with SIGTERM blocked and unblocks it once its handler is in place.
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.Popen([sys.executable, __file__, pids, str(generation + 1)], start_new_session=True, **quiet)
    sys.exit(0)
signal.signal(signal.SIGTERM, successor)
open(pids, "a").write(f"{os.getpid()}\\n")
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})
time.sleep(120)
"""

# The agy server all chats share, as far as crew talks to it: it writes pid, port and token into cli-server.json,
# refuses a call without the token, and notes each call. A file `deaf` in HOME makes it refuse them all. It ends with
# its test's HOME, because no test waits for it: one of 2026-12-27 still ran on the Mac a day later.
AGY_SERVER = """
import http.server, json, os
home = os.environ["HOME"]
class Calls(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        known = self.headers["x-antigravity-csrf-token"] == "t0ken" and not os.path.exists(f"{home}/deaf")
        if known:
            with open(f"{home}/calls/agy-server.txt", "a") as log:
                log.write(self.path.rsplit("/", 1)[1] + " " + json.dumps(sent) + "\\n")
        self.send_response(200 if known else 403)
        self.end_headers()
        self.wfile.write(b"{}")
    def log_message(self, *_): pass
server = http.server.HTTPServer(("127.0.0.1", 0), Calls)
folder = f"{home}/.gemini/antigravity-cli/daemon"
os.makedirs(folder, exist_ok=True)
json.dump(sorted(os.environ), open(f"{home}/calls/agy-server-env.json", "w"))
open(f"{home}/calls/agy-server.pid", "w").write(str(os.getpid()))
json.dump({"pid": os.getpid(), "port": server.server_port, "csrfToken": "t0ken"}, open(f"{folder}/new", "w"))
os.rename(f"{folder}/new", f"{folder}/cli-server.json")
server.timeout = 1
while os.path.isdir(home):
    server.handle_request()
"""

FAKE_AGY = """
import glob, json, os, re, signal, subprocess, sys, time, uuid
home = os.environ["HOME"]
args = sys.argv[1:]
os.makedirs(f"{home}/calls", exist_ok=True)
server_file = f"{home}/.gemini/antigravity-cli/daemon/cli-server.json"
if args == ["server", "start"]:
    if os.path.exists(f"{home}/signed-out"):
        print("Error: run agy login first", file=sys.stderr)
        sys.exit(1)
    # The server every chat shares: a process of its own, named `agy ... server run`.
    subprocess.Popen(["agy", "-c", AGY_SERVER, "server", "run"], executable=DAEMON_PYTHON, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(0)
if "--conversation" in args and not args[-1].startswith("-p="):
    json.dump({"args": args, "cwd": os.getcwd(), "term": os.environ.get("TERM")}, open(f"{home}/calls/enter.json", "w"))
    sys.exit(0)
if "-i" in args:
    # An open chat: agy keeps the terminal, the chat lives on the server, and its first turn joins agent-mail.
    assert args[-2] == "-i" and "--server" in args, args
    if not os.path.exists(server_file):
        print("Error: no shared server is running", file=sys.stderr)
        sys.exit(1)
    prompt, cid = args[-1], str(uuid.uuid4())
    json.dump({"args": args, "env": sorted(os.environ), "cwd": os.getcwd()}, open(f"{home}/calls/open-{cid}.json", "w"))
    # agent-mail numbers every chat; the name it joins under stands beside the number (2026-12-27).
    entry = {"harness": "agy", "session": cid, "ref": cid[:6], "live": True, "address": "localOrchestrator-9",
             "name": "neon-work-9", "aliases": [re.search("agent-mail join --name ([A-Za-z0-9_-]+)", prompt).group(1)]}
    if "Report to:" in prompt:
        entry.update(reportTo=prompt.rsplit("Report to: ", 1)[1].splitlines()[0].strip(), reported=False)
    def write(**more):
        entry.update(more)
        os.makedirs(f"{home}/roster", exist_ok=True)
        json.dump(entry, open(f"{home}/roster/{cid}.json", "w"))
    signal.signal(signal.SIGINT, lambda *_: write(live=False))  # Ctrl-c ends the turn, not the chat
    print("agy says: " + ("Do you trust this folder?" if "SLOW" in prompt else "at work"), flush=True)
    while "SLOW" in prompt and not os.path.exists(f"{home}/answered"):
        time.sleep(0.1)
    write()
    while True:
        time.sleep(1)
if args[:1] == ["conversations"]:
    log = f"{home}/calls/agy-clean.txt"
    if os.path.exists(log) and args[-1] in open(log).read():
        print(f'Error: conversation "{args[-1]}" not found', file=sys.stderr)  # agy 1.5.30, 2026-12-15
        sys.exit(1)
    open(log, "a").write(" ".join(args) + "\\n")
    sys.exit(0)
assert args[-1].startswith("-p="), args
if "--json-schema" in args:
    # Helium reads a copy: the next of verdicts.json, with what they were asked and what lay there.
    n, tree = 1 + len(glob.glob(f"{home}/calls/helium-*.json")), args[args.index("--add-dir") + 1]
    json.dump({"prompt": args[-1], "files": sorted(os.listdir(tree))}, open(f"{home}/calls/helium-{n}.json", "w"))
    print(json.dumps({"status": "SUCCESS", "conversation_id": str(uuid.uuid4()),
                      "structured_output": json.load(open(f"{home}/verdicts.json"))[n - 1]}))
    sys.exit(0)
if "NOINIT" in args[-1]:
    print("agy: the model is not available", file=sys.stderr)
    sys.exit(1)
cid = args[args.index("--conversation") + 1] if "--conversation" in args else str(uuid.uuid4())
json.dump({"args": args, "env": sorted(os.environ)}, open(f"{home}/calls/agy-{cid}.json", "w"))
os.makedirs(f"{home}/.gemini/antigravity-cli/brain/{cid}/scratch", exist_ok=True)
os.makedirs(f"{home}/roster", exist_ok=True)
model_val = args[args.index("--model") + 1] if "--model" in args else "fake"
prefix = "helium" if "helium" in model_val else "neon"
entry = {"harness": "agy", "session": cid, "address": f"{prefix}-work-123", "ref": cid[:6], "live": True,
         "leaveFails": "NOLEAVE" in args[-1]}
if "Report to:" in args[-1]:  # agent-mail makes an order of such a line alone
    entry.update(reportTo="@coord1", reported=True)
if not os.path.exists(f"{home}/roster/{cid}.json"):
    json.dump(entry, open(f"{home}/roster/{cid}.json", "w"))
def tell(*events):
    for event in events:
        print(json.dumps(event), flush=True)
tell({"event": "init", "conversation_id": cid, "init": {"model": model_val, "cwd": os.getcwd()}},
     {"event": "step_update", "step_update": "a format agy might change to"})
# The turn itself: the script of its number works in the folder, and what it prints is the answer.
turn = 1 + len(glob.glob(f"{home}/calls/neon-*.json"))
json.dump({"args": args, "cwd": os.getcwd(), "conversation": cid}, open(f"{home}/calls/neon-{turn}.json", "w"))
script = f"{home}/neon-{turn}.sh"
done = subprocess.run(["/bin/sh", "-e", script], capture_output=True, text=True) if os.path.exists(script) else None
answer = f"{prefix} says hello\\n" if done is None else done.stdout
tell({"event": "step_update", "step_update": {"state": "ACTIVE", "step_type": "agent_response", "text_delta": answer}},
     {"event": "result", "result": {"status": "ERROR" if done and done.returncode else "SUCCESS", "num_turns": 1,
                                    "duration_seconds": 1, "response": answer, "error": done.stderr if done else ""}})
"""

FAKE_VITALS = """
import json, os, sys
home = os.environ["HOME"]
args = sys.argv[1:]
os.makedirs(f"{home}/calls", exist_ok=True)
open(f"{home}/calls/vitals.txt", "a").write(json.dumps(args) + "\\n")
command, checklist = args[1], args[2]
if checklist != LIST:
    print(f"vitals checklist: no checklist {checklist}", file=sys.stderr)
    sys.exit(1)
if command == "add":
    print(json.dumps({"id": checklist, "items": [{"id": "item-1", "text": args[3], "done": False}],
                      "audit": [{"action": "added", "itemID": "item-1", "text": args[3]}]}))
elif command in ("check", "remove") and os.path.exists(f"{home}/vitals-locked"):
    print("vitals checklist: the list is locked", file=sys.stderr)
    sys.exit(1)
else:
    print(json.dumps({"id": checklist}))
"""

FAKE_AGENT_MAIL = """
import glob, json, os, sys
home = os.environ["HOME"]
roster = [json.load(open(p)) for p in sorted(glob.glob(f"{home}/roster/*.json"))]
if sys.argv[1:] == ["list", "--json"]:
    print(json.dumps(roster))
elif sys.argv[1:] == ["orchestrator"]:
    # The chat the dynamic alias @orchestrator names, which a test sets in the file.
    alias = f"{home}/orchestrator"
    print(json.dumps({"address": open(alias).read().strip() if os.path.exists(alias) else None}))
elif sys.argv[1:3] == ["join", "--name"] and len(sys.argv) == 5:
    # agent-mail join --name NAME @address [ref]: names another agy chat, keeping its address as an alias.
    os.makedirs(f"{home}/calls", exist_ok=True)
    open(f"{home}/calls/join.txt", "a").write(" ".join(sys.argv[2:]) + "\\n")
    address, _, ref = sys.argv[4].removeprefix("@").partition(" [")
    (path,) = [p for p in sorted(glob.glob(f"{home}/roster/*.json"))
               if json.load(open(p))["address"] == address and json.load(open(p))["ref"] == ref.rstrip("]")]
    entry = json.load(open(path))
    if entry["harness"] != "agy":
        print(f"agent-mail: @{address} is not an agy chat", file=sys.stderr)
        sys.exit(1)
    entry.update(address=sys.argv[3], label=sys.argv[3], aliases=entry.get("aliases", []) + [address])
    json.dump(entry, open(path, "w"))
    print("@" + sys.argv[3])
elif sys.argv[1] in ("report-to", "report"):
    # Both speak for the agy chat that the environment names, as a command in its own shell does.
    path = f"{home}/roster/{os.environ['ANTIGRAVITY_CONVERSATION_ID']}.json"
    entry = json.load(open(path))
    targets = [word for word in sys.argv[2:] if word.startswith("@")]
    if sys.argv[1] == "report":
        os.makedirs(f"{home}/calls", exist_ok=True)
        if os.path.exists(f"{home}/no-inbox"):  # a standing target owes nothing, so agent-mail says reported all the same
            print(json.dumps({"reported": True, "targets": [{"state": "refused", "reason": "that chat is gone"}]}))
            sys.exit(1)
        open(f"{home}/calls/reports.txt", "a").write(
            json.dumps({"from": entry["address"], "to": entry["reportTo"], "text": sys.argv[2]}) + "\\n")
        entry.update(reported=True)
    else:
        os.makedirs(f"{home}/calls", exist_ok=True)
        open(f"{home}/calls/report-to.txt", "a").write(" ".join(sys.argv[2:]) + "\\n")
        if targets:
            entry.pop("standing", None)
            entry.update(reportTo=targets[0], reported=False)
        if "--standing" in sys.argv:
            entry.update(reported=True, standing=True)
    json.dump(entry, open(path, "w"))
    print(json.dumps({key: entry.get(key) for key in ("reportTo", "reported", "standing")}))
elif sys.argv[1] == "leave" and len(sys.argv) == 3:
    os.makedirs(f"{home}/calls", exist_ok=True)
    open(f"{home}/calls/leave.txt", "a").write(sys.argv[2] + "\\n")
    address, _, ref = sys.argv[2].removeprefix("@").partition(" [")
    (entry,) = [e for e in roster if e["address"] == address and e["ref"] == ref.rstrip("]")]
    if entry.get("leaveFails"):
        print("agent-mail: the roster is locked", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"left": "@" + address, "name": address, "session": entry["session"]}))
else:
    sys.exit(2)
"""


class Waiting:
    """What a test that starts processes waits for."""
    def wait(self, test, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if test():
                return
            time.sleep(0.2)
        self.fail(f"timed out waiting for {what}")

    def gone(self, pid):
        """Whether pid ended within a few seconds (a killed child may wait a moment for its parent to reap it)."""
        end = time.monotonic() + 5
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.1)
        return False


class WithTmux(Waiting):
    """A private tmux server and a throwaway HOME with fake tools for each test, so one failure leaves the others to run."""
    LIST = "11111111-2222-4333-8444-555555555555"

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
                f"SOCKET = {self.socket!r}\nDAEMON_PYTHON = {interpreter()!r}\nHYDRA = {HYDRA!r}\nDETACH = {DETACH!r}\n"
                f"LIST = {self.LIST!r}\nAGY_SERVER = {AGY_SERVER!r}\n")
        for name, body in (("claude", FAKE_CLAUDE), ("agy", FAKE_AGY), ("agent-mail", FAKE_AGENT_MAIL),
                           ("vitals", FAKE_VITALS)):
            path = bin_dir / name
            path.write_text(head + textwrap.dedent(body))
            path.chmod(0o755)
        self.work = self.home / "work"
        self.work.mkdir()
        self.state = self.home / ".local/state/crew"
        tmux_dir = str(Path(shutil.which("tmux")).parent)
        # The caller's identity, terminal and tmux, which no worker may inherit.
        self.env = {"HOME": str(self.home), "PATH": f"{bin_dir}:{tmux_dir}:/usr/bin:/bin", "USER": "tester",
                    "LANG": "C.UTF-8", "TMPDIR": tempfile.gettempdir(), "CREW_SOCKET": self.socket,
                    "TERM": "xterm-caller", "CLAUDE_CODE_SESSION_ID": "the-caller", "ANTHROPIC_API_KEY": "leak"}
        # The calling chat is @coord1 in agent-mail, which every order of these tests reports to.
        (self.home / "roster").mkdir()
        (self.home / "roster" / "the-caller.json").write_text(json.dumps(
            {"harness": "claude", "session": "the-caller", "address": "coord1", "ref": "c0ffee", "live": True}))
        # A plain shell: no chat agent-mail knows.
        self.shell = {k: v for k, v in self.env.items() if k not in ("CLAUDE_CODE_SESSION_ID",
                                                                     "ANTIGRAVITY_CONVERSATION_ID")}

    def crew(self, *args, code=0, **how):
        done = self.crew_run(*args, **how)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout

    def crew_run(self, *args, stdin="", path=None, env=None, cwd=None):
        env = dict(env or self.env, **({"PATH": path} if path else {}))
        return subprocess.run([sys.executable, "-B", str(CREW), *args], input=stdin, capture_output=True, text=True,
                              env=env, cwd=cwd, timeout=90)

    def crew_in_process(self, *args, replace, code=0, env=None, stdin=""):
        """crew run in this process with some of its parts replaced (name -> a function of the original), so a test
        can switch a safeguard off or make a tool fail. A name is crew's own, its tmux core's (`tmux_core.NAME`, put
        back afterwards: every load of crew shares that module) or its tmux server's (`SERVER.tmux`)."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or self.env, clear=True), mock.patch("sys.stdin", io.StringIO(stdin)), \
                contextlib.ExitStack() as patches:
            module = load()
            for name, change in replace.items():
                owner, _, attribute = name.rpartition(".")
                target = getattr(module, owner) if owner else module
                patches.enter_context(mock.patch.object(target, attribute, change(getattr(target, attribute))))
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(module.main(list(args)), code, out.getvalue())
        return out.getvalue()

    def start(self, order, *flags):
        return self.crew("worker", "--dir", str(self.work), "--report-to", "@coord1", *flags, stdin=order).strip()

    def tmux(self, *args, socket_name=None):
        return subprocess.run(["tmux", "-L", socket_name or self.socket, *args], capture_output=True, text=True)

    def only(self, tool):
        """A PATH with the fakes and one real tool."""
        folder = self.home / f"only-{tool}"
        folder.mkdir(exist_ok=True)
        if not (folder / tool).exists():
            (folder / tool).symlink_to(shutil.which(tool))
        return f"{self.home / 'bin'}:{folder}"

    def ls(self):
        return {r["name"]: r for r in self.listing()["workers"]}

    def listing(self):
        return json.loads(self.crew("ls", "--json"))

    def calls(self, name):
        path = self.home / "calls" / name
        return path.read_text() if path.exists() else ""

    def pid(self, name):
        """The pid a fake wrote, and a cleanup that ends the process if a test fails before crew does."""
        self.wait(lambda: self.calls(name), name)
        pid = int(self.calls(name))
        self.addCleanup(subprocess.run, ["kill", "-9", str(pid)], capture_output=True)
        return pid

    def running(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def in_a_terminal(self, *args, cwd=None):
        """crew as Alexander runs it: stdin is a terminal, whose TERM tmux has no entry for."""
        ours, theirs = os.openpty()
        self.addCleanup(os.close, ours)
        try:
            return subprocess.run([sys.executable, "-B", str(CREW), *args], stdin=theirs, capture_output=True, text=True,
                                  env=self.shell, cwd=cwd, timeout=90)
        finally:
            os.close(theirs)


@unittest.skipUnless(shutil.which("tmux") and Path("/bin/zsh").exists(), "needs tmux and /bin/zsh")
class OnTmux(WithTmux, unittest.TestCase):
    """crew worker, open, ls, peek and stop, as a coordinator runs them."""

    def test_claude_and_neon_workers_take_their_orders_and_report(self):
        # Orders that start with '-' reach both agents as prompts, not as options.
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "coord1",
                                   stdin="- Read the notes.\n",
                                   env=dict(self.env, ANTIGRAVITY_CONVERSATION_ID="an-agy-chat")).strip(), "worker1")
        neon = self.crew_run("worker", "--neon", "--dir", str(self.work), stdin="--- say hello\nReport to: @coord1\n")
        self.assertEqual((neon.returncode, neon.stdout), (0, "worker2\n"), neon.stderr)
        self.wait(lambda: all(r["state"].startswith("exited") for r in self.ls().values()), "both workers to exit")
        # The Neon worker has its crew name in agent-mail, as the Claude worker has; its own address stays an alias.
        self.assertIn("crew: worker2 is @worker2 in agent-mail; @neon-work-123 stays an alias", neon.stderr)

        rows = self.ls()
        self.assertEqual((rows["worker1"]["state"], rows["worker1"]["report"], rows["worker1"]["address"]),
                         ("exited 0", "reported to @coord1", "@worker1"))
        self.assertEqual((rows["worker2"]["state"], rows["worker2"]["harness"], rows["worker2"]["report"],
                          rows["worker2"]["address"]), ("exited 0", "agy", "reported to @coord1", "@worker2"))

        claude = json.loads(self.calls("claude-worker1.json"))
        self.assertEqual(claude["cwd"], str(self.work))
        self.assertEqual(claude["args"][-1], "- Read the notes.\n\nWorker: worker1\nReport to: @coord1")
        meta = json.loads((self.state / "worker1.json").read_text())
        self.assertEqual(claude["args"][claude["args"].index("--session-id") + 1], meta["session"])
        for leaked in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "ANTHROPIC_API_KEY", "TMUX",
                       "CREW_SOCKET"):
            self.assertNotIn(leaked, claude["env"])
        self.assertIn("CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS", claude["env"])
        self.assertIn("CREW_WORKER", claude["env"])
        self.assertEqual(claude["ceiling"], str(crew.DEFAULTS["claude_bg_wait_ms"]))
        # The pane's TERM is the one tmux gives its panes, not the caller's.
        self.assertEqual(claude["term"], self.tmux("show-options", "-gv", "default-terminal").stdout.strip())
        self.assertNotEqual(claude["term"], "xterm-caller")
        (agy_call,) = (self.home / "calls").glob("agy-*.json")
        agy = json.loads(agy_call.read_text())
        self.assertEqual(agy["args"][-1], "-p=--- say hello\nReport to: @coord1\n\nWorker: worker2")
        cid = agy_call.stem.removeprefix("agy-")
        self.assertEqual(self.calls("join.txt"), f"--name worker2 @neon-work-123 [{cid[:6]}]\n")
        self.assertNotIn("CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS", agy["env"])
        screen = self.crew("peek", "worker2")
        self.assertIn("neon says hello", screen)
        self.assertIn('"step_update": "a format agy might change to"', screen)

    def test_the_tmux_server_carries_no_workers_mark(self):
        # macOS keeps the command line of the client that started the tmux server for the server's life.
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        server = self.tmux("display-message", "-p", "-t", "=crew", "#{pid}").stdout.strip()
        command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", server], capture_output=True, text=True).stdout
        self.assertTrue(command.strip(), f"ps shows no tmux server {server}")
        self.assertNotIn("CREW_WORKER", command)
        self.assertNotIn("worker1", command)
        self.assertEqual(self.tmux("list-windows", "-t", "=crew", "-F", "#{window_name}").stdout.split(), ["worker1"])
        self.crew("stop", "--all", "--grace", "2")

    def test_stopping_the_first_worker_leaves_the_second_running(self):
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.assertEqual(self.start("SLEEP\n"), "worker2")
        first, second = self.pid("claude-worker1.pid"), self.pid("claude-worker2.pid")
        # A server an older crew started carries the first worker's mark (the one crew ran in on 2026-12-15 did).
        # With that and the check for shared servers switched off, only leaving the server's pid out keeps
        # worker2's window from counting as worker1's.
        def marked_server(select):
            return lambda table, marked, roots, own, server: select(table, set(marked) | {server}, roots, own, server)
        out = self.crew_in_process("stop", "worker1", "--grace", "3", replace={
            "tmux_core.shared_server": lambda shared_server: lambda command, on_its_own: None,
            "tmux_core.select_processes": marked_server})
        self.assertIn("worker1: stopped", out)
        self.assertNotIn("shared with other sessions", out)
        self.assertTrue(self.gone(first))
        self.assertTrue(self.running(second))
        rows = self.ls()
        self.assertNotIn("worker1", rows)
        self.assertEqual(rows["worker2"]["state"], "running")
        self.crew("stop", "--all", "--grace", "2")

    def test_stop_ends_a_running_worker_and_refuses_without_its_tools(self):
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        claude = self.pid("claude-worker1.pid")
        self.assertEqual(self.ls()["worker1"]["state"], "running")
        # Without tmux or ps, stop refuses instead of taking a live server for an ended one.
        done = self.crew_run("stop", "--all", path=self.only("ps"))
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(self.socket_file.is_socket())
        done = self.crew_run("stop", "--all", path=self.only("tmux"))
        self.assertIn("ps gave no process list", done.stderr)
        self.assertEqual(self.ls()["worker1"]["state"], "running")
        # A running worker stops on the interrupt; its window, process and address go.
        out = self.crew("stop", "worker1", "--grace", "5")
        session = json.loads(self.calls("claude-worker1.json"))["args"]
        session = session[session.index("--session-id") + 1]
        self.assertIn(f"worker1: stopped; signed out of agent-mail (@worker1 [{session[:6]}])", out)
        self.assertNotIn("still run", out)
        self.assertNotIn("worker1", self.ls())
        self.assertTrue(self.gone(claude))

    def test_stop_ends_what_the_worker_left_and_leaves_its_daemons(self):
        self.assertEqual(self.start("ORPHAN DAEMON\n"), "worker1")
        orphan, daemon = self.pid("orphan.pid"), self.pid("daemon.pid")
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 0", "worker1 to exit")
        self.assertTrue(self.running(orphan))  # still runs after its worker exited
        out = self.crew("stop", "worker1", "--grace", "3")
        # A process the worker left in a session of its own goes with it; a daemon it started first stays for the
        # sessions that use it, and stop names it.
        self.assertIn(f"left running, shared with other sessions: gpg-agent {daemon}", out)
        self.assertTrue(self.gone(orphan))
        self.assertTrue(self.running(daemon))

    def test_a_tmux_server_the_worker_started_leaves_its_mark_in_doubt(self):
        shared = self.socket + "-shared"
        self.addCleanup(lambda: (Path("/tmp") / f"tmux-{os.getuid()}" / shared).unlink(missing_ok=True))
        self.addCleanup(subprocess.run, ["tmux", "-L", shared, "kill-server"], capture_output=True)
        self.assertEqual(self.start("SERVER ORPHAN\n"), "worker1")
        orphan = self.pid("orphan.pid")
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 0", "worker1 to exit")
        done = self.crew_run("stop", "worker1", "--grace", "2")
        # The server stays for the sessions that use it. It passes the mark to every session it runs, so the
        # worker's orphan can't be told from another agent's process: stop names it, leaves it and exits 1.
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("left running, shared with other sessions: tmux server ", done.stdout)
        self.assertIn(f"may be other sessions' (a tmux server started there passes the mark on): {orphan} ", done.stdout)
        self.assertTrue(self.running(orphan))
        self.assertEqual(self.tmux("has-session", socket_name=shared).returncode, 0)
        # The record stays, so a second stop still knows the worker and its mark.
        self.assertIn("files kept: `crew stop worker1` tries again, and `crew stop worker1 --forget`", done.stdout)
        self.assertEqual(self.ls()["worker1"]["state"], "no window")
        # Once the orphan, which is the worker's, is ended, the second stop finishes.
        os.kill(orphan, 9)
        self.assertTrue(self.gone(orphan))
        self.assertIn("worker1: stopped", self.crew("stop", "worker1", "--grace", "2"))
        self.assertNotIn("worker1", self.ls())

    def test_stop_all_takes_only_the_callers_workers(self):
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        # Started from a plain shell for another coordinator, as CREW_REPORT_TO says there.
        coord2 = dict(self.shell, CREW_REPORT_TO="@coord2")
        self.assertEqual(self.crew("worker", "--dir", str(self.work), stdin="SLEEP\n", env=coord2).strip(), "worker2")
        rows = self.ls()
        self.assertEqual((rows["worker1"]["report_to"], rows["worker1"]["started_by"]), ("@coord1", "@coord1 [c0ffee]"))
        self.assertEqual((rows["worker2"]["report_to"], rows["worker2"]["started_by"]), ("@coord2", None))
        self.pid("claude-worker1.pid")
        self.pid("claude-worker2.pid")
        # A shell that is no chat and names no coordinator stops nothing.
        done = self.crew_run("stop", "--all", env=self.shell)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("--owner @ADDR", done.stderr)
        self.assertEqual(sorted(self.ls()), ["worker1", "worker2"])
        # The chat @coord1 stops its own worker and leaves @coord2's.
        out = self.crew("stop", "--all", "--grace", "2")
        self.assertIn("worker1: stopped", out)
        self.assertIn("crew: left the workers of other coordinators: worker2 (@coord2)", out)
        self.assertEqual(sorted(self.ls()), ["worker2"])
        self.assertIn("worker2: stopped", self.crew("stop", "--all", "--grace", "2", env=coord2))
        self.assertEqual(self.ls(), {})

    def test_a_stop_that_leaves_something_behind_exits_1(self):
        self.assertEqual(self.start("NOLEAVE\n"), "worker1")
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 0", "worker1 to exit")
        done = self.crew_run("stop", "worker1", "--grace", "2")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("agent-mail leave @worker1 [", done.stdout)
        self.assertIn("failed: agent-mail: the roster is locked", done.stdout)
        self.assertIn("crew: worker1 not fully stopped", done.stderr)
        # The record stays for another stop; --forget lets it go and still says what stayed.
        self.assertTrue((self.state / "worker1.json").exists())
        self.assertIn("worker1", self.ls())
        done = self.crew_run("stop", "worker1", "--forget", "--grace", "2")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("failed: agent-mail: the roster is locked", done.stdout)
        self.assertNotIn("files kept", done.stdout)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])
        self.assertEqual(self.ls(), {})

    def test_a_tmux_client_in_the_window_leaves_no_doubt(self):
        # worker1 keeps crew's tmux server running, as other workers do while a `crew ls` runs in one's window.
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        # A tmux client in worker2's window, and a marked process under launchd that the window's tree doesn't reach.
        self.assertEqual(self.start("CLIENT DETACHED SLEEP\n"), "worker2")
        client, detached = self.pid("client.pid"), self.pid("detached.pid")
        self.pid("claude-worker2.pid")
        out = self.crew("stop", "worker2", "--grace", "2")
        self.assertNotIn("may be other sessions'", out)
        self.assertNotIn("shared with other sessions", out)
        self.assertTrue(self.gone(detached))
        self.assertTrue(self.gone(client))
        self.crew("stop", "--all", "--grace", "2")

    def test_a_process_started_during_the_last_round_fails_the_stop(self):
        self.addCleanup(lambda: [subprocess.run(["kill", "-9", pid], capture_output=True)
                                 for pid in self.calls("hydra.pids").split()])
        self.assertEqual(self.start("HYDRA SLEEP\n"), "worker1")
        self.wait(lambda: self.calls("hydra.pids"), "the first hydra")
        self.pid("claude-worker1.pid")
        done = self.crew_run("stop", "worker1", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        first, second, third = (int(pid) for pid in self.calls("hydra.pids").split())
        self.assertTrue(self.gone(first) and self.gone(second))
        self.assertTrue(self.running(third))
        self.assertIn(f"processes [{third}] still run", done.stdout)
        self.assertEqual(list(json.loads((self.state / "worker1.json").read_text())["left"]), [str(third)])
        # Its record stays, and the next stop ends the third, which starts no successor.
        self.assertIn("worker1: stopped", self.crew("stop", "worker1", "--grace", "1"))
        self.assertTrue(self.gone(third))

    def test_a_window_tmux_did_not_end_fails_the_stop(self):
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        def refuse(tmux):
            return lambda *args: (subprocess.CompletedProcess(args, 1, "", "tmux: refused")
                                  if args[0] == "kill-window" else tmux(*args))
        out = self.crew_in_process("stop", "worker1", "--grace", "2", replace={"SERVER.tmux": refuse}, code=1)
        self.assertIn("the window stayed: tmux kill-window failed: tmux: refused", out)
        self.assertIn("files kept", out)
        self.assertIn("worker1: stopped", self.crew("stop", "worker1", "--grace", "2"))
        self.assertNotIn("worker1", self.ls())

    def test_a_neon_log_without_its_conversation_fails_the_stop(self):
        self.assertEqual(self.start("NOINIT\n", "--neon"), "worker1")
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 1", "the Neon worker to exit")
        done = self.crew_run("stop", "worker1", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("no agy conversation in the log (no init line), so the agent-mail sign-out and "
                      "`agy conversations clean` were skipped", done.stdout)
        self.assertTrue((self.state / "worker1.json").exists())
        self.assertNotEqual(self.crew_run("stop", "worker1", "--forget", "--grace", "1").returncode, 0)
        self.assertEqual(self.ls(), {})
        self.assertEqual(self.calls("agy-clean.txt"), "")

    def test_a_second_stop_of_a_neon_worker_knows_its_conversation_is_gone(self):
        self.assertEqual(self.start("NOLEAVE\n", "--neon"), "worker1")
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 0", "the Neon worker to exit")
        (agy_call,) = (self.home / "calls").glob("agy-*.json")
        cid = agy_call.stem.removeprefix("agy-")
        done = self.crew_run("stop", "worker1", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"agy conversation {cid} deleted", done.stdout)
        # agent-mail answers again; the second stop signs out and doesn't ask agy for the conversation it deleted.
        entry = self.home / "roster" / f"{cid}.json"
        entry.write_text(json.dumps(dict(json.loads(entry.read_text()), leaveFails=False)))
        out = self.crew("stop", "worker1", "--grace", "1")
        self.assertIn(f"agy conversation {cid} deleted by an earlier stop", out)
        self.assertEqual(self.calls("agy-clean.txt"), f"conversations clean --yes {cid}\n")
        self.assertEqual(self.ls(), {})

    def test_a_second_stop_ends_what_the_first_left_also_without_a_mark(self):
        # A record from a launcher without marks, kept by a stop that left a process in a session of its own.
        subprocess.run([sys.executable, "-c", DETACH, str(self.home / "left.pid")], check=True, env=self.env)
        left = int((self.home / "left.pid").read_text())
        self.addCleanup(subprocess.run, ["kill", "-9", str(left)], capture_output=True)
        start = crew.start_times(subprocess.run(["ps", "-A", "-o", "pid=,lstart="], capture_output=True, text=True,
                                                env=self.env).stdout.splitlines())[left]
        self.state.mkdir(parents=True)
        (self.state / "worker1.json").write_text(json.dumps({"name": "worker1", "harness": "claude",
                                                             "left": {str(left): start}}))
        out = self.crew("stop", "worker1", "--grace", "1")
        self.assertIn("no process mark; followed the window's processes", out)
        self.assertTrue(self.gone(left))
        self.assertEqual(self.ls(), {})

    def test_a_report_target_two_chats_share_starts_no_worker(self):
        for ref, session in (("aaa111", "t1"), ("bbb222", "t2")):
            (self.home / "roster" / f"{session}.json").write_text(json.dumps(
                {"harness": "claude", "session": session, "address": "twin", "ref": ref, "live": True}))
        done = self.crew_run("worker", "--dir", str(self.work), "--report-to", "@twin", stdin="x\n")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("@twin names more than one chat: @twin [aaa111], @twin [bbb222]; add the [ref] of one",
                      done.stderr)
        self.assertEqual(self.ls(), {})
        self.assertEqual(self.crew("worker", "--dir", str(self.work), stdin="x\nReport to: @twin [bbb222]\n").strip(),
                         "worker1")
        self.assertEqual(json.loads((self.state / "worker1.json").read_text())["report_to_sessions"], ["t2"])
        self.crew("stop", "--all", "--any-owner", "--grace", "1")

    def test_one_running_worker_per_git_checkout(self):
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        (self.work / "sub").mkdir()
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        done = self.crew_run("worker", "--dir", str(self.work / "sub"), "--report-to", "@coord1", stdin="SLEEP\n")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(f"worker1 runs in the checkout {self.work}; give this worker a worktree", done.stderr)
        self.assertEqual(sorted(self.ls()), ["worker1"])
        # --shared starts it anyway, and the refused start took no number.
        self.assertEqual(self.start("SLEEP\n", "--shared"), "worker2")
        self.pid("claude-worker2.pid")
        self.assertEqual(json.loads((self.state / "worker2.json").read_text())["checkout"], str(self.work))
        self.crew("stop", "--all", "--grace", "2")

    def test_a_vitals_line_names_the_worker_and_stop_ticks_it(self):
        # Without --list crew doesn't touch Vitals.
        self.assertEqual(self.start("x\n"), "worker1")
        self.assertEqual(self.calls("vitals.txt"), "")
        # A checklist Vitals doesn't have starts no worker.
        done = self.crew_run("worker", "--dir", str(self.work), "--report-to", "@coord1", "--list",
                             "99999999-2222-4333-8444-555555555555", stdin="x\n")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("crew: Vitals has no checklist 99999999-2222-4333-8444-555555555555", done.stderr)
        self.assertEqual(sorted(self.ls()), ["worker1"])
        self.assertEqual(self.start("NOLEAVE\n", "--list", self.LIST), "worker2")
        line = (f"Running: worker2 (Claude opus) in {self.work}, for @coord1; `crew ls` shows the report, "
                f"`crew stop worker2` ticks this line")
        self.assertIn(["checklist", "add", self.LIST, line, "--actor", "crew"], self.vitals_calls())
        self.assertEqual(self.ls()["worker2"]["vitals"], {"list": self.LIST, "item": "item-1"})
        self.wait(lambda: self.ls()["worker2"]["state"] == "exited 0", "worker2 to exit")
        # A stop that leaves something behind leaves the line open, so the line says so too.
        done = self.crew_run("stop", "worker2", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("Vitals line left open, as something stayed", done.stdout)
        self.assertNotIn("check", [call[1] for call in self.vitals_calls()])
        session = json.loads((self.state / "worker2.json").read_text())["session"]
        entry = self.home / "roster" / f"{session}.json"
        entry.write_text(json.dumps(dict(json.loads(entry.read_text()), leaveFails=False)))
        # A tick Vitals refuses fails the stop and keeps the record; the next stop ticks it.
        (self.home / "vitals-locked").write_text("")
        done = self.crew_run("stop", "worker2", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("vitals checklist check failed: vitals checklist: the list is locked", done.stdout)
        (self.home / "vitals-locked").unlink()
        self.assertIn("ticked the Vitals line", self.crew("stop", "worker2", "--grace", "1"))
        checks = [call for call in self.vitals_calls() if call[1] == "check"]
        self.assertEqual(checks, [["checklist", "check", self.LIST, "item-1", "--actor", "crew"]] * 2)
        self.crew("stop", "--all", "--grace", "1")

    def vitals_calls(self):
        return [json.loads(line) for line in self.calls("vitals.txt").splitlines()]

    def test_a_stop_holds_the_spawn_lock(self):
        # So no worker starts under the name of one whose window, files and address are going.
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        probe = "import fcntl, sys; fcntl.lockf(open(sys.argv[1], 'r+'), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        held = []
        def probing(stop_one):
            def stop(*args, **kwargs):
                held.append(subprocess.run([sys.executable, "-c", probe, str(self.state / "spawn.lock")],
                                           capture_output=True).returncode != 0)
                return stop_one(*args, **kwargs)
            return stop
        self.crew_in_process("stop", "worker1", "--grace", "2", replace={"stop_one": probing})
        self.assertEqual(held, [True])
        # Once the stop is done, the lock is free again.
        self.assertEqual(subprocess.run([sys.executable, "-c", probe, str(self.state / "spawn.lock")]).returncode, 0)

    def test_stop_orphans_takes_only_the_workers_whose_coordinator_left_the_roster(self):
        # The calling chat @coord1 is idle: reachable through its waiter, not live. coord9 is neither, as a
        # coordinator over an hour in one tool call is: agent-mail renews a lease only on the chat's own hooks.
        caller = self.home / "roster" / "the-caller.json"
        caller.write_text(json.dumps(dict(json.loads(caller.read_text()), live=False, reachable=True)))
        coord9 = self.home / "roster" / "coord9.json"
        coord9.write_text(json.dumps({"harness": "claude", "session": "coord9-session", "address": "coord9",
                                      "ref": "999999", "live": False, "reachable": False}))
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord9", stdin="SLEEP\n",
                                   env=self.shell).strip(), "worker2")
        # A plain shell's CREW_REPORT_TO that no chat has: its record names no coordinator by session.
        self.assertEqual(self.crew("worker", "--dir", str(self.work), stdin="SLEEP\n",
                                   env=dict(self.shell, CREW_REPORT_TO="@coord5")).strip(), "worker3")
        first, second, third = (self.pid(f"claude-worker{n}.pid") for n in (1, 2, 3))
        # Without agent-mail's roster no coordinator can be told gone.
        for answer in (lambda: None, list):
            with self.assertRaises(SystemExit) as caught:
                self.crew_in_process("stop", "--orphans", replace={"roster": lambda roster: answer})
            self.assertEqual(str(caught.exception), "crew: " + crew.NO_ROSTER)
        out = self.crew("stop", "--orphans", "--grace", "2", env=self.shell)
        self.assertIn("crew: no workers whose coordinator is gone", out)
        self.assertIn("crew: left the workers whose coordinator agent-mail still lists: worker1 (@coord1), "
                      "worker2 (@coord9)", out)
        self.assertIn("crew: left the workers whose record doesn't say which chat is their coordinator, so none can be "
                      "told gone: worker3", out)
        # agent-mail dropped coord9 (24 hours after its lease ended): now it is provably gone.
        coord9.unlink()
        out = self.crew("stop", "--orphans", "--grace", "2", env=self.shell)
        self.assertIn("worker2: stopped", out)
        self.assertTrue(self.gone(second))
        self.assertTrue(self.running(first) and self.running(third))
        self.assertEqual(sorted(self.ls()), ["worker1", "worker3"])
        self.crew("stop", "--all", "--any-owner", "--grace", "2")

    def test_stop_orphans_takes_the_worker_of_a_coordinator_that_signed_out_while_still_listed(self):
        # agent-mail lists a chat that ended (SessionEnd, `agent-mail leave`) for another day with signedOut set, and
        # one whose lease only lapsed with signedOut null (dotfiles 6c48a69, 2026-12-15).
        coord8 = self.home / "roster" / "coord8.json"
        entry = {"harness": "claude", "session": "coord8-session", "address": "coord8", "ref": "888888",
                 "live": False, "reachable": False, "signedOut": None}
        coord8.write_text(json.dumps(entry))
        self.assertEqual(self.crew("worker", "--dir", str(self.work), "--report-to", "@coord8", stdin="SLEEP\n",
                                   env=self.shell).strip(), "worker1")
        first = self.pid("claude-worker1.pid")
        out = self.crew("stop", "--orphans", "--grace", "2", env=self.shell)
        self.assertIn("crew: left the workers whose coordinator agent-mail still lists: worker1 (@coord8)", out)
        self.assertTrue(self.running(first))
        coord8.write_text(json.dumps(dict(entry, signedOut="2026-12-15T15:14:53Z")))
        out = self.crew("stop", "--orphans", "--grace", "2", env=self.shell)
        self.assertIn("worker1: stopped", out)
        self.assertTrue(self.gone(first))
        self.assertNotIn("worker1", self.ls())

    def test_an_owner_that_reaches_no_chat_leaves_the_worker_of_a_listed_chat(self):
        # The reviewer's two cases of 2026-12-15: @twin [ddd444] left the roster, @twin [ccc333] is listed.
        (self.home / "roster" / "twin.json").write_text(json.dumps(
            {"harness": "claude", "session": "twin-one", "address": "twin", "ref": "ccc333", "live": True}))
        self.assertEqual(self.crew("worker", "--dir", str(self.work), stdin="SLEEP\nReport to: @twin [ccc333]\n",
                                   env=self.shell).strip(), "worker1")
        first = self.pid("claude-worker1.pid")
        out = self.crew("stop", "--all", "--owner", "@twin [ddd444]", "--grace", "2", env=self.shell)
        self.assertIn("crew: no workers of this coordinator", out)
        self.assertTrue(self.running(first))
        # Without agent-mail's roster, CREW_REPORT_TO names no chat that can be told from another: nothing stops.
        with self.assertRaises(SystemExit) as caught:
            self.crew_in_process("stop", "--all", "--grace", "2", replace={"roster": lambda roster: lambda: None},
                                 env=dict(self.shell, CREW_REPORT_TO="@twin [ccc333]"))
        self.assertEqual(str(caught.exception), "crew: " + crew.NO_ROSTER)
        # An empty roster lacks the chat running this too, so it tells no more.
        with self.assertRaises(SystemExit) as caught:
            self.crew_in_process("stop", "--all", "--owner", "@twin [ddd444]", replace={"roster": lambda roster: list},
                                 env=self.shell)
        self.assertEqual(str(caught.exception), "crew: " + crew.NO_ROSTER)
        self.assertTrue(self.running(first))
        # --any-owner asks no owner, so it needs no roster.
        out = self.crew_in_process("stop", "--all", "--any-owner", "--grace", "2",
                                   replace={"roster": lambda roster: lambda: None}, env=self.shell, code=1)
        self.assertIn("worker1: stopped", out)
        self.assertTrue(self.gone(first))

    def test_re_pointing_the_orchestrator_alias_hands_over_no_worker(self):
        alias = self.home / "orchestrator"
        alias.write_text("@coord1")
        self.assertEqual(self.crew("worker", "--dir", str(self.work), stdin="SLEEP\nReport to: @orchestrator\n")
                         .strip(), "worker1")
        first = self.pid("claude-worker1.pid")
        meta = json.loads((self.state / "worker1.json").read_text())
        self.assertEqual((meta["report_to"], meta["report_to_sessions"], meta.get("report_to_refs")),
                         ("@orchestrator", ["the-caller"], ["c0ffee"]))
        # The alias names another chat now: it gets the reports, and the workers stay the first chat's.
        (self.home / "roster" / "next.json").write_text(json.dumps(
            {"harness": "claude", "session": "next-chat", "address": "next", "ref": "9e4700", "live": True}))
        alias.write_text("@next")
        next_chat = dict(self.env, CLAUDE_CODE_SESSION_ID="next-chat")
        self.assertIn("crew: no workers of this coordinator", self.crew("stop", "--all", "--grace", "2", env=next_chat))
        self.assertIn("crew: no workers of this coordinator",
                      self.crew("stop", "--all", "--owner", "@orchestrator", "--grace", "2", env=self.shell))
        self.assertTrue(self.running(first))
        self.assertIn("worker1: stopped", self.crew("stop", "--all", "--grace", "2"))

    def test_a_failed_start_says_which_vitals_line_stayed(self):
        def refuse(tmux):
            return lambda *args: (subprocess.CompletedProcess(args, 1, "", "tmux: no room")
                                  if args[0] == "new-window" else tmux(*args))
        start = ("worker", "--dir", str(self.work), "--report-to", "@coord1", "--list", self.LIST)
        (self.home / "vitals-locked").write_text("")
        with self.assertRaises(SystemExit) as caught:
            self.crew_in_process(*start, replace={"SERVER.tmux": refuse}, stdin="x\n")
        self.assertEqual(str(caught.exception), f"crew: tmux could not start worker1: tmux: no room; the Vitals line "
                                                f"item-1 stays on {self.LIST}, as vitals checklist remove failed: "
                                                f"vitals checklist: the list is locked")
        # A remove that works leaves nothing to say.
        (self.home / "vitals-locked").unlink()
        with self.assertRaises(SystemExit) as caught:
            self.crew_in_process(*start, replace={"SERVER.tmux": refuse}, stdin="x\n")
        self.assertEqual(str(caught.exception), "crew: tmux could not start worker1: tmux: no room")
        self.assertEqual([call[1] for call in self.vitals_calls()], ["show", "add", "remove"] * 2)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])

    def test_after_a_take_over_the_successor_owns_the_workers(self):
        self.assertEqual(self.start("SLEEP\n"), "worker1")
        self.pid("claude-worker1.pid")
        entry = self.home / "roster" / f"{json.loads((self.state / 'worker1.json').read_text())['session']}.json"
        self.wait(entry.exists, "worker1's agent-mail entry")
        # succ ran `agent-mail take-over @coord1`, which moved the worker's reportTo to succ; coord1 ended.
        entry.write_text(json.dumps(dict(json.loads(entry.read_text()), reportTo="@succ")))
        (self.home / "roster" / "succ.json").write_text(json.dumps(
            {"harness": "claude", "session": "succ", "address": "succ", "ref": "5acc00", "live": True}))
        caller = self.home / "roster" / "the-caller.json"
        caller.write_text(json.dumps(dict(json.loads(caller.read_text()), live=False, reachable=False)))
        # A chat that took the name coord1 owns none of its workers.
        (self.home / "roster" / "taker.json").write_text(json.dumps(
            {"harness": "claude", "session": "taker", "address": "coord1", "ref": "7a7e00", "live": True}))
        taker = dict(self.env, CLAUDE_CODE_SESSION_ID="taker")
        self.assertIn("crew: no workers of this coordinator", self.crew("stop", "--all", "--grace", "2", env=taker))
        # The successor does, and it is no orphan.
        self.assertIn("crew: no workers whose coordinator is gone", self.crew("stop", "--orphans", env=self.shell))
        self.assertIn("worker1: stopped", self.crew("stop", "--all", "--grace", "2",
                                                    env=dict(self.env, CLAUDE_CODE_SESSION_ID="succ")))

    def test_ls_lists_what_is_left_behind_and_removes_nothing(self):
        folder = Path("/tmp") / f"tmux-{os.getuid()}"
        folder.mkdir(mode=0o700, exist_ok=True)
        dead = folder / f"{self.socket}-dead"
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.bind(str(dead))
        probe.close()
        self.addCleanup(dead.unlink, missing_ok=True)
        self.state.mkdir(parents=True)
        (self.state / "worker9.log").write_text("")
        (self.home / "roster" / "w7.json").write_text(json.dumps(
            {"harness": "claude", "session": "77777777-7777-4777-8777-777777777777", "address": "worker7",
             "ref": "777777", "live": True}))
        commands = {item["command"] for item in self.listing()["leftovers"]}
        self.assertLessEqual({f"rm {dead}", "crew stop worker9", "agent-mail leave '@worker7 [777777]'"}, commands)
        self.assertTrue(self.crew("ls").startswith("crew: no workers\ncrew: left behind, each with the command that "
                                                   "removes it:\n"))
        # Only listed: all of it is still there.
        self.assertTrue(dead.is_socket())
        self.assertTrue((self.state / "worker9.log").exists())
        # crew stop takes a worker of which only files are left.
        self.assertIn("worker9: stopped", self.crew("stop", "worker9", "--grace", "1"))
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])

    def test_stop_all_from_inside_a_worker_and_numbers_after_it(self):
        self.assertEqual(self.crew("worker", "--neon", "--dir", str(self.work),
                                   stdin="say hello\nReport to: @coord1\n").strip(), "worker1")
        self.wait(lambda: self.ls()["worker1"]["state"].startswith("exited"), "the Neon worker to exit")
        self.assertEqual(self.start("SLEEP\n"), "worker2")
        # A worker that runs crew stop --all itself stops the others and leaves its own window.
        self.assertEqual(self.start("STOPALL\n"), "worker3")
        self.wait(lambda: "worker3: left running" in self.calls("stopall.txt"), "worker3's stop --all", 60)
        self.assertEqual(sorted(self.ls()), ["worker3"])
        (agy_call,) = (self.home / "calls").glob("agy-*.json")
        cid = agy_call.stem.removeprefix("agy-")
        self.assertIn(f"worker1: stopped; signed out of agent-mail (@worker1 [{cid[:6]}]); "
                      f"agy conversation {cid} deleted", self.calls("stopall.txt"))

        self.assertIn("worker3: stopped", self.crew("stop", "--all", "--grace", "5"))
        self.assertEqual(self.calls("agy-clean.txt"), f"conversations clean --yes {cid}\n")
        self.assertFalse((self.home / f".gemini/antigravity-cli/brain/{cid}").exists())
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])
        self.assertTrue(any(p.name.startswith(f"crew-worker1-agy-brain-{cid}") for p in (self.home / ".Trash").iterdir()))
        self.assertNotEqual(self.tmux("has-session").returncode, 0)
        self.assertFalse(self.socket_file.exists())
        self.assertEqual(self.ls(), {})
        # Numbers count up within the day, also after every worker is gone.
        self.assertEqual(self.start("x\n"), "worker4")
        self.crew("stop", "--all", "--grace", "2")

    def open(self, order, *flags, name="px-tako", env=None):
        done = self.crew_run("open", name, "--dir", str(self.work), *flags, stdin=order, env=env)
        if self.calls("agy-server.pid"):
            self.pid("agy-server.pid")
        return done

    def test_an_open_neon_works_without_a_window_and_stays(self):
        # Nobody says where the report goes, so it goes to the chat that runs crew.
        done = self.open("Count the files.\n")
        self.assertEqual((done.returncode, done.stdout), (0, "px-tako\n"), done.stderr)
        # Whoever ran it learns how to reach the chat, how Alexander gets in and what ends it.
        for told in ("px-tako is @px-tako in agent-mail", "`crew enter px-tako` in a terminal", "`agy agentview`",
                     "agent-mail send '@px-tako' '<text>'", "Only this ends the chat: crew stop px-tako"):
            self.assertIn(told, done.stderr)
        (call,) = (self.home / "calls").glob("open-*.json")
        cid, call = call.stem.removeprefix("open-"), json.loads(call.read_text())
        self.assertEqual(call["cwd"], str(self.work))
        self.assertEqual(call["args"][-1], (self.state / "px-tako.order.txt").read_text().rstrip("\n"))
        self.assertIn("The order:\n\nCount the files.\n\nWorker: px-tako\nReport to: @coord1", call["args"][-1])
        self.assertIn("just started with `crew open` by @coord1.", call["args"][-1])
        for leaked in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "ANTHROPIC_API_KEY", "TMUX"):
            self.assertNotIn(leaked, call["env"])

        row = self.ls()["px-tako"]
        self.assertEqual((row["state"], row["open"], row["address"], row["report"], row["harness"]),
                         ("open, working", True, "@px-tako", "owes @coord1 a report", "agy"))
        self.assertIn("px-tako    agy     gemini-4-neon   open, working", self.crew("ls"))
        self.assertIn("agy says: at work", self.crew("peek", "px-tako"))
        # An agent has no terminal to enter with, so it learns what to tell Alexander.
        entered = self.crew_run("enter", "px-tako")
        self.assertEqual((entered.returncode, entered.stdout), (1, ""))
        self.assertIn("it is for Alexander to type: crew enter px-tako", entered.stderr)

        # A second chat can't have the name, and a one-shot worker still gets the first number.
        again = self.open("x", "--report-to", "coord1", "--shared")
        self.assertEqual((again.returncode, again.stdout), (1, ""))
        self.assertIn("px-tako is a chat of crew's already", again.stderr)
        self.assertEqual(self.start("Go."), "worker1")

        said = self.crew("stop", "px-tako")
        # The server ends its work, also a command it left in the background, which would wake it again. What was said
        # with Alexander stays.
        self.assertEqual(self.calls("agy-server.txt"), f'ForceStopCascadeTree {{"conversationId": "{cid}"}}\n')
        self.assertIn(f"what was said stays: `agy --conversation {cid}` opens it again", said)
        self.assertEqual(self.calls("agy-clean.txt"), "")
        self.assertEqual(self.calls("leave.txt"), f"@localOrchestrator-9 [{cid[:6]}]\n")
        self.assertNotIn("px-tako", self.ls())
        self.assertTrue(self.running(int(self.calls("agy-server.pid"))), "the server that all chats share ended")

    def test_alexander_opens_and_enters_from_a_terminal(self):
        # tmux refused the caller's TERM there, and agy asked about trust in the folder enter was typed in
        # (a run on the Mac, 2026-12-27).
        done = self.in_a_terminal("open", "px-tako", "--dir", str(self.work))
        self.pid("agy-server.pid")
        self.assertEqual((done.returncode, done.stdout), (0, "px-tako\n"), done.stderr)
        self.assertIn("There is no order yet", (self.state / "px-tako.order.txt").read_text())
        self.assertEqual(self.in_a_terminal("enter", "px-tako", cwd="/").returncode, 0)
        entered = json.loads(self.calls("enter.json"))
        self.assertEqual((entered["cwd"], entered["term"]), (str(self.work), "xterm-caller"))
        self.assertIn(json.dumps({"trustedWorkspaces": [str(self.work)]}), entered["args"])
        shutil.rmtree(self.work)  # a worktree that was removed meanwhile
        self.assertEqual(self.in_a_terminal("enter", "px-tako", cwd="/").returncode, 0)
        self.assertEqual(json.loads(self.calls("enter.json"))["cwd"], str(self.home))

    def test_a_name_stays_as_it_was_written(self):
        self.assertEqual(self.open("Go.", name="probantforCrew1").stdout, "probantforCrew1\n")
        self.assertEqual(self.ls()["probantforCrew1"]["address"], "@probantforCrew1")
        # agent-mail and the Mac's disk take no notice of case, so a second one can't have the name in another case.
        self.assertIn("probantforCrew1 is a chat of crew's already", self.open("Go.", "--shared", name="ProbantForCrew1").stderr)
        self.assertEqual(self.in_a_terminal("enter", "probantforcrew1").returncode, 0)
        self.assertIn("at work", self.crew("peek", "PROBANTFORCREW1"))
        self.assertIn("probantforCrew1: stopped", self.crew("stop", "@probantforcrew1"))
        self.assertEqual(self.ls(), {})
        self.assertFalse(self.socket_file.exists(), "tmux ended with its last window, and `crew ls` lists its socket file")

    def by_hand(self, name="by-hand", **more):
        """agent-mail's entry of a chat that Alexander started with `agy` and named with /rename (as seen 2026-12-28)."""
        entry = {"name": "neon-ancplua-task-engine-fbdfc10d51", "address": "localOrchestrator-574", "ref": "ab12cd34ef56",
                 "aliases": ["probantforCrew1"], "label": "probantforCrew1", "harness": "agy", "session": UUID2,
                 "live": False, "cwd": str(self.work), "reachable": True, "signedOut": None, **more}
        (self.home / "roster" / f"{name}.json").write_text(json.dumps(entry))

    def test_enter_leads_into_a_chat_that_crew_never_opened(self):
        self.by_hand()
        for name in ("probantforCrew1", "@probantforcrew1", "localOrchestrator-574", "neon-ancplua-task-engine-fbdfc10d51",
                     "probantforCrew1 [ab12cd34ef56]"):
            with self.subTest(name=name):
                done = self.in_a_terminal("enter", name, cwd="/")
                self.assertEqual(done.returncode, 0, done.stderr)
                entered = json.loads(self.calls("enter.json"))
                self.assertEqual((entered["args"][-2:], entered["cwd"]), (["--conversation", UUID2], str(self.work)))
                (self.home / "calls/enter.json").unlink()
        # crew ends only what it opened, and says what does.
        stopped = self.crew_run("stop", "probantforCrew1")
        self.assertEqual(stopped.returncode, 1)
        self.assertIn("crew didn't open, so crew doesn't end them either. In `agy agentview`, s stops the work", stopped.stderr)
        self.assertEqual(self.calls("leave.txt"), "")

    def test_enter_takes_a_chat_that_mail_does_not_reach_and_prefers_one_that_runs(self):
        # After a restart of the server, or an hour without a waiter, the conversation is still there.
        self.by_hand(reachable=False, signedOut="2026-12-28T13:00:00Z")
        self.assertEqual(self.in_a_terminal("enter", "probantforCrew1").returncode, 0)
        self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], UUID2)
        # Of two with one name, the one that runs; of two that run, the one whose [ref] is named.
        self.by_hand("second", session=UUID1, ref="ff00ff00ff00", address="localOrchestrator-600")
        self.assertEqual(self.in_a_terminal("enter", "probantforCrew1").returncode, 0)
        self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], UUID1)
        self.by_hand()
        both = self.in_a_terminal("enter", "probantforCrew1")
        self.assertEqual(both.returncode, 1)
        self.assertIn(f"2 chats have the name probantforCrew1; take one:\n  crew enter 'localOrchestrator-574 [ab12cd34ef56]'"
                      f"   in {self.work}\n  crew enter 'localOrchestrator-600 [ff00ff00ff00]'   in ", both.stderr)
        for name in ("localOrchestrator-574 [ab12cd34ef56]", "probantforCrew1 [ab12cd34ef56]", "localOrchestrator-574"):
            self.assertEqual(self.in_a_terminal("enter", name).returncode, 0)
            self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], UUID2)
            (self.home / "calls/enter.json").unlink()

    def test_enter_takes_a_title_with_spaces(self):
        self.by_hand(label="Probant f\u00fcr Crew 1", aliases=["Probant-fur-Crew-1"])  # as /rename and agent-mail leave it
        for name in ("Probant f\u00fcr Crew 1", "probant f\u00fcr crew 1", "@probant-fur-crew-1"):
            with self.subTest(name=name):
                done = self.in_a_terminal("enter", name)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], UUID2)
                (self.home / "calls/enter.json").unlink()

    def test_enter_says_why_it_leads_nowhere(self):
        for more, name, why in (({}, "px-kani", "agent-mail knows no chat called px-kani"),
                                ({"harness": "claude"}, "probantforCrew1", "is no agy chat, so only their own window"),
                                ({"oneshot": True, "reachable": False}, "probantforCrew1",
                                 f"which nobody can enter; afterwards `agy --conversation {UUID2}` opens the conversation"),
                                ({}, "worker1", "is a one-shot worker, so nobody can enter; `crew peek worker1`")):
            with self.subTest(why=why):
                self.by_hand(**more)
                refused = self.in_a_terminal("enter", name)
                self.assertEqual((refused.returncode, self.calls("enter.json")), (1, ""))
                self.assertIn(why, refused.stderr)
        for bad in ("", " ", "@", "px\ttako", "px\x1b[2Jtako"):  # a title goes into a message, so no control characters
            self.assertEqual(self.in_a_terminal("enter", bad).returncode, 2, bad)
        for entry in (self.home / "roster").iterdir():
            entry.unlink()
        self.assertIn("agent-mail gave no list of chats", self.in_a_terminal("enter", "probantforCrew1").stderr)

    def test_delete_takes_the_conversation_too(self):
        self.open("Go.")
        (cid,) = [p.stem.removeprefix("open-") for p in (self.home / "calls").glob("open-*.json")]
        (self.home / "roster" / f"{cid}.json").unlink()  # crew wrote down whose conversation it is when it opened it
        self.assertEqual(self.in_a_terminal("enter", "px-tako").returncode, 0)
        self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], cid)
        self.assertIn(f"conversation {cid} deleted", self.crew("stop", "px-tako", "--delete"))
        self.assertEqual([line.split()[0] for line in self.calls("agy-server.txt").splitlines()],
                         ["ForceStopCascadeTree", "DeleteConversation"])

    def test_a_stop_the_server_refuses_says_so_and_can_be_repeated(self):
        self.open("Go.")
        (self.home / "deaf").touch()
        done = self.crew_run("stop", "px-tako", "--grace", "1")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("the agy server did not stop the work (HTTP 403), so it may go on: open `agy agentview`, pick px-tako "
                      "and press s", done.stdout)
        self.assertNotIn("t0ken", done.stdout + done.stderr)
        (self.home / "deaf").unlink()
        self.assertIn("what was said stays", self.crew("stop", "px-tako"))
        self.assertIn("ForceStopCascadeTree", self.calls("agy-server.txt"))
        self.assertEqual(self.ls(), {})

    def test_an_order_without_a_coordinator_is_answered_in_the_chat(self):
        done = self.open("Count the files.\n", env=self.shell)  # a plain terminal: no chat agent-mail knows
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Alexander reads it here", (self.state / "px-tako.order.txt").read_text())
        self.assertEqual(self.ls()["px-tako"]["report"], "no work order seen")

    def test_the_shared_server_starts_once_and_without_a_chats_mark(self):
        self.open("")
        first = self.calls("agy-server.pid")
        self.assertNotIn("CREW_WORKER", json.loads(self.calls("agy-server-env.json")))
        self.open("", name="px-kani")
        self.assertEqual(self.calls("agy-server.pid"), first)
        # Without an order nothing is owed, also when the shell has a coordinator set.
        self.assertEqual({r["report"] for r in self.ls().values()}, {"no work order seen"})

    def test_without_the_shared_server_no_chat_opens(self):
        (self.home / "signed-out").touch()
        done = self.open("Go.", "--report-to", "coord1")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("the shared agy server doesn't run, and `agy server start` didn't bring it up: Error: run agy login "
                      "first", done.stderr)
        self.assertEqual(self.ls(), {})

    def test_a_chat_that_joins_late_is_found_by_its_name(self):
        wait = {"DEFAULTS": lambda old: dict(old, open_wait=1.0)}
        self.crew_in_process("open", "px-tako", "--dir", str(self.work), "--report-to", "@coord1", stdin="SLOW",
                             replace=wait, code=1)
        self.pid("agy-server.pid")
        self.assertIn("Do you trust this folder?", self.crew("peek", "px-tako"))
        refused = self.crew_run("enter", "px-tako")
        self.assertIn("has not joined agent-mail", refused.stderr)
        (self.home / "answered").touch()
        self.wait(lambda: self.ls()["px-tako"]["address"], "the late chat")
        (cid,) = [p.stem.removeprefix("open-") for p in (self.home / "calls").glob("open-*.json")]
        self.in_a_terminal("enter", "px-tako")
        self.assertEqual(json.loads(self.calls("enter.json"))["args"][-1], cid)
        self.crew("stop", "px-tako")
        self.assertEqual(self.calls("leave.txt"), f"@localOrchestrator-9 [{cid[:6]}]\n")
        self.assertIn(cid, self.calls("agy-server.txt"))

    def test_only_its_name_ends_an_open_chat(self):
        self.open("Go.", "--report-to", "coord1")
        self.start("SLEEP", "--shared")
        for sweep in (("--all",), ("--all", "--any-owner"), ("--orphans",)):
            said = self.crew("stop", *sweep, "--grace", "1")
            self.assertIn("left the open chats, as only `crew stop NAME` ends one: px-tako", said)
        self.assertEqual(list(self.ls()), ["px-tako"])
        self.crew("stop", "px-tako")
        self.assertEqual(self.ls(), {})

    def test_an_open_chat_leaves_the_days_count_of_workers_alone(self):
        self.assertEqual(self.start("Go."), "worker1")
        self.crew("stop", "worker1", "--grace", "1")
        for path in (self.home / "roster").glob("*.json"):  # agent-mail has forgotten worker1, the count has not
            if path.stem != "the-caller":
                path.unlink()
        self.open("Go.")
        self.assertEqual(self.start("Go.", "--shared"), "worker2")

    def test_an_open_chat_holds_its_checkout(self):
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        self.open("Go.", "--report-to", "coord1")
        refused = self.crew_run("worker", "--dir", str(self.work), "--report-to", "@coord1", stdin="Go.")
        self.assertIn(f"px-tako runs in the checkout {self.work}", refused.stderr)

    def test_helium_worker_uses_no_server_and_disposes_cleanly(self):
        res = self.crew_run("worker", "--helium", "--dir", str(self.work), stdin="audit docs\nReport to: @coord1\n")
        self.assertEqual((res.returncode, res.stdout), (0, "worker1\n"), res.stderr)
        self.wait(lambda: self.ls()["worker1"]["state"] == "exited 0", "the Helium worker to exit")
        self.assertIn("crew: worker1 is @worker1 in agent-mail; @helium-work-123 stays an alias", res.stderr)
        (agy_call,) = (self.home / "calls").glob("agy-*.json")
        agy = json.loads(agy_call.read_text())
        self.assertIn("--no-server", agy["args"])
        self.assertEqual(agy["args"][agy["args"].index("--model") + 1], crew.DEFAULTS["helium_model"])
        self.assertEqual(agy["args"][agy["args"].index("--effort") + 1], crew.DEFAULTS["helium_effort"])
        self.assertIn("helium says hello", self.crew("peek", "worker1"))
        cid = agy_call.stem.removeprefix("agy-")
        out = self.crew("stop", "worker1", "--grace", "2")
        self.assertIn(f"agy conversation {cid} deleted", out)
        self.assertEqual(self.calls("agy-clean.txt"), f"conversations clean --yes {cid}\n")
        self.assertFalse((self.home / f".gemini/antigravity-cli/brain/{cid}").exists())


@unittest.skipUnless(shutil.which("tmux") and shutil.which("git") and Path("/bin/zsh").exists(), "needs tmux, git and /bin/zsh")
class NeonAndHelium(WithTmux, unittest.TestCase):
    """crew n and crew nh: a task in, one report out, and the work on a branch of its own."""
    FOUND = {"file": "app.py", "line": "1", "issue": "The tour starts without a greeting.", "proof": "`python3 app.py` prints 2"}

    def setUp(self):
        super().setUp()
        (self.home / ".gitconfig").write_text("[user]\n\tname = t\n\temail = t@e\n[init]\n\tdefaultBranch = main\n")
        self.git("init", "-q")
        (self.work / "README.md").write_text("# Demo\n")
        (self.work / "app.py").write_text("print(1)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.work), *args], check=True, env=self.env, capture_output=True,
                              text=True).stdout

    def neon(self, *turns):
        """What Neon does in each turn: a shell script whose output is the answer."""
        list(map(lambda n, script: (self.home / f"neon-{n}.sh").write_text(script + "\n"), itertools.count(1), turns))

    def helium(self, *readings):
        """What Helium finds in each reading."""
        (self.home / "verdicts.json").write_text(json.dumps([{"summary": "Followed it.", "findings": found}
                                                             for found in readings]))

    def call(self, *args, **how):
        return self.crew_run(*args, cwd=how.pop("cwd", self.work), **how)

    def over(self, name="worker1"):
        """Waits until the run in the window of name is over, and gives the reports that went out."""
        self.wait(lambda: self.ls()[name]["state"].startswith("exited"), f"{name} to end")
        return [json.loads(line) for line in self.calls("reports.txt").splitlines()]

    def asked(self, who, n):
        return json.loads(self.calls(f"{who}-{n}.json"))

    def branches(self):
        return self.git("branch", "--format=%(refname:short)").split()

    def tree(self, name="worker1"):
        return self.state / f"{name}.tree"

    def test_neon_works_on_a_branch_of_their_own_and_the_report_comes_back(self):
        self.neon("echo '# The demo' > README.md; git commit -qam 'Name the demo'; echo 'Named it, and read it again.'")
        (self.work / "app.py").write_text("print('mine')\n")
        done = self.call("n", "Give the README", "a better title")
        self.assertEqual((done.returncode, done.stdout), (0, "worker1\n"), done.stderr)
        # The caller learns who works where, what of their own is not in there, and the next two commands.
        for told in ("Neon works on it as worker1", "branch crew/give-the-readme-a-better-title", "report comes to @coord1",
                     "1 file here is not committed, so Neon does not have it", "crew peek worker1", "crew stop worker1"):
            self.assertIn(told, done.stderr)
        (mail,) = self.over()
        self.assertEqual((mail["from"], mail["to"]), ("worker1", "@coord1"))
        self.assertTrue(mail["text"].startswith("worker1: done. The task was: Give the README a better title\n"), mail["text"])
        for told in ("Named it, and read it again.", "Branch crew/give-the-readme-a-better-title, 1 commit",
                     "README.md | 2 +-", "git merge crew/give-the-readme-a-better-title", "crew stop worker1"):
            self.assertIn(told, mail["text"])
        self.assertEqual(self.ls()["worker1"]["report"], "reported to @coord1")
        # agent-mail tells those above that somebody has started on the order when they have, and not once more at the end.
        # Standing, it owes nothing, so agent-mail doesn't make Neon report before Helium has read anything.
        self.assertEqual(self.calls("report-to.txt"), "@coord1\n--standing\n")
        # The checkout of the caller is as it was.
        self.assertEqual((self.work / "README.md").read_text(), "# Demo\n")
        self.assertEqual(self.git("status", "--porcelain"), " M app.py\n")
        self.assertEqual(self.git("log", "--format=%s", "crew/give-the-readme-a-better-title"), "Name the demo\ninit\n")
        self.assertEqual(self.asked("neon", 1)["cwd"], str(self.tree()))

    def test_neon_learns_all_they_need_and_that_crew_reports(self):
        self.call("n", "Give the README a better title\nReport to: @coord1")
        self.over()
        prompt = self.asked("neon", 1)["args"][-1].removeprefix("-p=")
        self.assertTrue(prompt.startswith("Give the README a better title\n"), prompt)
        for told in (str(self.tree()), "crew/give-the-readme-a-better-title", "send none yourself"):
            self.assertIn(told, prompt)
        # A line that agent-mail takes for an order would have Neon report half-way.
        self.assertIsNone(crew.REPORT_LINE.search(prompt))

    def test_a_worktree_without_work_goes_away_by_itself(self):
        self.neon("echo 'It prints 1.'")
        self.call("n", "What does app.py print?")
        (mail,) = self.over()
        self.assertIn("It prints 1.", mail["text"])
        self.assertIn("Nothing was changed", mail["text"])
        self.assertFalse(self.tree().exists())
        self.assertEqual(self.branches(), ["main"])
        self.crew("stop", "worker1")
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])

    def test_helium_reads_what_neon_built_until_nothing_is_left(self):
        self.neon("echo 'print(2)' > app.py; git commit -qam two; echo 'It prints 2 now.'",
                  "echo 'print(\"Hi\", 2)' > app.py; git commit -qam greet; echo '1. Fixed: it greets first.'")
        self.helium([self.FOUND], [])
        done = self.call("nh", "Print 2")
        self.assertEqual((done.returncode, done.stdout), (0, "worker1\n"), done.stderr)
        self.assertIn("Helium reads what they build, at most 3 times", done.stderr)
        (mail,) = self.over()
        # The findings went back into the same conversation, and Helium read all of the branch, with fresh eyes, twice.
        self.assertEqual(self.asked("neon", 2)["conversation"], self.asked("neon", 1)["conversation"])
        self.assertIn("1. app.py:1\n   The tour starts without a greeting.\n   How to see it: `python3 app.py` prints 2",
                      self.asked("neon", 2)["args"][-1])
        self.assertIn("-print(1)\n+print(2)", self.asked("helium", 1)["prompt"])
        self.assertNotIn("what its author answered", self.asked("helium", 1)["prompt"])
        self.assertIn('-print(1)\n+print("Hi", 2)', self.asked("helium", 2)["prompt"])
        self.assertIn("1. Fixed: it greets first.", self.asked("helium", 2)["prompt"])
        # One report: what was built, what was found, what became of it, and the branch.
        self.assertTrue(mail["text"].startswith("worker1: done, and Helium has nothing left to say after 2 readings. The task was: Print 2\n"),
                        mail["text"])
        told = ("It prints 2 now.", "The tour starts without a greeting.", "1. Fixed: it greets first.", "2 commits")
        self.assertEqual(sorted(told, key=mail["text"].index), list(told))
        self.assertNotIn("How to see it", mail["text"])  # it is mended
        self.assertIn("exited 0", self.ls()["worker1"]["state"])

    def test_files_are_named_by_their_path_in_the_project(self):
        # agy links them as file:///…, and the worktree is gone after `crew stop`.
        self.neon("echo 'print(2)' > app.py; git commit -qam two; echo \"[app.py](file://$PWD/app.py#L1) in $PWD/app.py\"", "echo Done.")
        self.helium([self.FOUND], [])
        self.call("nh", "Print 2")
        (mail,) = self.over()
        self.assertIn("[app.py](app.py#L1) in app.py\n", mail["text"])

    def test_three_rounds_and_what_is_open_then(self):
        self.neon(*["echo 'print(2)' >> app.py; git commit -qam more; echo '1. No: it greets elsewhere.'"] * 3)
        self.helium([self.FOUND], [self.FOUND], [self.FOUND, self.FOUND | {"issue": "And no goodbye."}])
        self.call("nh", "Print 2")
        (mail,) = self.over()
        self.assertTrue(mail["text"].startswith("worker1: done, and 2 findings of Helium are open after 3 readings. The task was: Print 2\n"),
                        mail["text"])
        self.assertIn("And no goodbye.", mail["text"])
        self.assertEqual(mail["text"].count("How to see it"), 2)  # for what is open, and not once more for each reading
        self.assertEqual(self.calls("neon-4.json"), "")
        self.assertEqual(self.ls()["worker1"]["state"], "exited 1")
        self.assertIn("         done, and 2 findings of Helium are open after 3 readings; reported to you; on crew/print-2\n", self.crew())

    def test_what_neon_did_not_commit_is_read_and_named(self):
        self.neon("echo 'print(2)' > app.py; echo 'print(3)' > new.py; echo Done.")
        self.helium([])
        self.call("nh", "Print 2")
        (mail,) = self.over()
        self.assertIn("+print(3)", self.asked("helium", 1)["prompt"])
        self.assertIn(f"Not committed, only in {self.tree()}: app.py, new.py", mail["text"])

    def test_a_question_to_neon_needs_no_reading(self):
        self.neon("echo 'It prints 1.'")
        self.call("nh", "What does app.py print?")
        (mail,) = self.over()
        self.assertTrue(mail["text"].startswith("worker1: done. The task was: What does"), mail["text"])
        self.assertEqual(self.calls("helium-1.json"), "")

    def test_a_credential_that_neon_wrote_does_not_reach_helium(self):
        self.neon(f"echo 'password = {SECRET}' > app.ini; git add app.ini; git commit -qm settings; echo Done.")
        self.call("nh", "Add settings")
        (mail,) = self.over()
        self.assertTrue(mail["text"].startswith("worker1: done, but Helium has not read it. The task was: Add settings\n"), mail["text"])
        self.assertIn("app.ini:1", mail["text"])
        self.assertNotIn(SECRET, mail["text"])

    def test_a_credential_that_is_not_pushed_keeps_neon_from_starting(self):
        (self.work / "app.ini").write_text(f"password = {SECRET}\n")
        self.git("add", ".")
        self.git("commit", "-qm", "settings")
        done = self.call("n", "Tidy up")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("app.ini:1", done.stderr)
        self.assertNotIn(SECRET, done.stderr)
        self.assertEqual((self.ls(), self.branches(), self.calls("neon-1.json")), ({}, ["main"], ""))
        # Also when no other branch has the commit that it would have begun from.
        self.git("checkout", "-q", "--detach")
        self.git("commit", "-q", "--allow-empty", "-m", "mine alone")
        self.assertEqual(self.call("n", "Tidy up").returncode, 1)
        self.assertNotIn("crew/tidy-up", self.git("branch"))

    def test_when_neon_fails_the_report_says_so(self):
        self.neon("echo 'print(2)' > app.py; git commit -qam two; echo 'out of quota until 15:00' >&2; exit 1")
        self.call("nh", "Print 2")
        (mail,) = self.over()
        self.assertTrue(mail["text"].startswith("worker1: stopped half-way. The task was: Print 2\n"), mail["text"])
        self.assertIn("out of quota until 15:00", mail["text"])
        self.assertIn("1 commit", mail["text"])
        self.assertEqual(self.calls("helium-1.json"), "")

    def test_a_start_that_fails_says_why_at_once(self):
        done = self.call("n", "NOINIT")
        self.assertEqual((done.returncode, done.stderr), (1, "crew: Neon did not begin: agy: the model is not available\n"
                                                             "  Look in:   crew peek worker1\n  Clear up:  crew stop worker1\n"))
        self.crew("stop", "worker1", "--forget", "--grace", "1", code=1)
        self.assertEqual((self.ls(), self.branches()), ({}, ["main"]))

    def test_the_report_goes_out_whatever_breaks(self):
        # Neon removes the worktree they stand in; and agy is gone when the findings go back.
        self.neon("git worktree remove --force $PWD; echo 'Cleaned up.'",
                  f"echo 'print(2)' > app.py; git commit -qam two; echo 'It prints 2 now.'; rm {self.home}/bin/agy")
        self.call("n", "Clean up")
        (first,) = self.over("worker1")
        self.assertIn("Cleaned up.", first["text"])
        self.assertIn("crew could not look at their work: ", first["text"])
        self.helium([self.FOUND])
        self.call("nh", "Print 2")
        second = self.over("worker2")[-1]
        self.assertTrue(second["text"].startswith("worker2: done, but Helium has not read it. The task was: Print 2\n"), second["text"])
        self.assertIn("No such file", second["text"])
        self.assertIn("1 commit", second["text"])

    def test_a_long_task_comes_on_stdin(self):
        self.call("n", stdin="Name the demo.\n\n- with `backticks`\n- and \"quotes\"\n")
        self.over()
        self.assertIn('\n\n- with `backticks`\n- and "quotes"\n', self.asked("neon", 1)["args"][-1])
        self.assertIn("crew/name-the-demo ", self.asked("neon", 1)["args"][-1])

    def test_without_a_task_it_shows_how_to_give_one(self):
        done = self.call("nh", stdin=" \n")
        self.assertEqual(done.returncode, 2)
        self.assertIn('crew nh "Rename user_id to account_id, tests included"', done.stderr)
        self.assertEqual(self.ls(), {})

    def test_two_at_once_from_one_checkout(self):
        self.neon("echo one >> README.md; git commit -qam one; echo Done.", "echo two >> README.md; git commit -qam two; echo Done.")
        self.call("n", "Say more")
        self.over("worker1")
        self.call("n", "Say more")
        self.over("worker2")
        self.assertEqual(self.branches(), ["crew/say-more", "crew/say-more-2", "main"])

    def test_the_report_goes_to_who_took_over_meanwhile(self):
        self.neon(f"until [ -e {self.home}/go ]; do sleep 0.1; done; echo Done.")
        self.call("n", "Wait")
        self.assertEqual(self.ls()["worker1"]["report"], "owes @coord1 a report")
        entry = self.home / "roster" / f"{self.asked('neon', 1)['conversation']}.json"
        entry.write_text(json.dumps(json.loads(entry.read_text()) | {"reportTo": "@succ"}))
        (self.home / "go").touch()
        self.assertEqual([mail["to"] for mail in self.over()], ["@succ"])
        # When the successor can't be reached, the order stays theirs.
        (self.home / "go").unlink()
        (self.home / "neon-2.sh").write_text((self.home / "neon-1.sh").read_text())
        (self.home / "no-inbox").touch()
        self.call("n", "Wait")
        entry = self.home / "roster" / f"{self.asked('neon', 2)['conversation']}.json"
        entry.write_text(json.dumps(json.loads(entry.read_text()) | {"reportTo": "@succ"}))
        (self.home / "go").touch()
        self.over("worker2")
        self.assertEqual(self.ls()["worker2"]["report"], "owes @succ a report")

    def test_a_report_without_a_reader_stays_in_the_window(self):
        self.neon("echo 'It prints 1.'", "echo 'It prints 1, still.'")
        self.assertIn("crew peek worker1", self.call("n", "What does it print?", env=self.shell).stderr)
        self.assertEqual(self.over(), [])
        self.assertIn("It prints 1.", self.crew("peek", "worker1"))
        (self.home / "no-inbox").touch()
        self.call("n", "What does it print?")
        self.over("worker2")
        self.assertEqual(self.ls()["worker2"]["state"], "exited 1")
        screen = self.crew("peek", "worker2")
        self.assertIn("It prints 1, still.", screen)
        self.assertIn("could not be delivered: that chat is gone", screen)

    def test_outside_git_neon_works_in_the_folder_and_nobody_can_check(self):
        plain = self.home / "plain"
        plain.mkdir()
        self.neon("echo one > one.txt; echo Done.")
        self.assertIn(f"in {plain} itself, as it is no Git repository", self.call("n", "Write one.txt", cwd=plain).stderr)
        self.over()
        self.assertTrue((plain / "one.txt").exists())
        refused = self.call("nh", "Write two.txt", cwd=plain)
        self.assertEqual(refused.returncode, 1)
        self.assertIn('no Git repository, so Helium could not see what Neon changed. Without Helium: crew n "', refused.stderr)

    def test_before_the_first_commit_there_is_nothing_to_branch_from(self):
        shutil.rmtree(self.work / ".git")
        self.git("init", "-q")
        refused = self.call("n", "Tidy up")
        self.assertEqual((refused.returncode, self.ls()), (1, {}))
        self.assertIn("has no commit yet, so there is nothing to branch off", refused.stderr)

    def test_stop_keeps_commits_that_no_other_branch_has(self):
        self.neon("echo more >> README.md; git commit -qam more; echo Done.")
        self.call("n", "Say more")
        self.over()
        said = self.crew("stop", "worker1", cwd=self.work)
        self.assertIn("branch crew/say-more stays, with 1 commit that no other branch has: `git merge crew/say-more` takes it, "
                      "`git branch -D crew/say-more` drops it", said)
        self.assertEqual((self.branches(), self.tree().exists()), (["crew/say-more", "main"], False))

    def test_stop_clears_up_after_a_merge(self):
        self.neon("echo more >> README.md; git commit -qam more; echo Done.")
        self.call("n", "Say more")
        self.over()
        self.git("merge", "-q", "crew/say-more")
        self.assertIn("nothing of crew/say-more is lost, so branch and worktree are gone", self.crew("stop", "worker1"))
        self.assertEqual((self.branches(), self.tree().exists()), (["main"], False))

    def test_stop_keeps_a_worktree_with_work_that_nobody_committed(self):
        self.neon("echo more >> README.md; echo Done.")
        self.call("n", "Say more")
        self.over()
        said = self.crew("stop", "worker1")
        self.assertIn(f"worktree {self.tree()} stays, as README.md is not committed; `git worktree remove --force {self.tree()}`"
                      f" drops it", said)
        self.assertTrue(self.tree().exists())
        # It stays in the list until somebody has looked after it.
        self.assertIn("crew stop worker1", {item["command"] for item in self.listing()["leftovers"]})
        self.git("-C", str(self.tree()), "checkout", "-q", "README.md")
        self.assertIn("branch and worktree are gone", self.crew("stop", "worker1"))
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock"])

    def test_what_neon_does_to_the_branches_costs_nobody_a_branch(self):
        # The caller stands on another branch, so Neon can switch to main in the worktree.
        self.git("checkout", "-qb", "topic")
        self.neon("git switch -q main; echo Done.", "git switch -qc theirs; echo more >> README.md; git commit -qam more; echo Done.",
                  "git switch -q --detach; echo more >> README.md; git commit -qam lost; echo Done.")
        self.call("n", "One")
        self.over("worker1")
        self.assertEqual(self.branches(), ["main", "topic"])
        self.call("n", "Two")
        self.assertIn("Branch theirs, 1 commit", self.over("worker2")[-1]["text"])
        self.assertIn("nothing of crew/two is lost", self.crew("stop", "worker2"))
        self.assertEqual(self.branches(), ["main", "theirs", "topic"])
        self.call("n", "Three")
        self.over("worker3")
        self.assertIn(f"the worktree {self.tree('worker3')} stays, as 1 commit in it is on no branch", self.crew("stop", "worker3"))
        self.assertTrue(self.tree("worker3").exists())
        # A commit on crew's branch counts also when Neon has left that branch again.
        (self.home / "neon-4.sh").write_text("echo more >> README.md; git commit -qam more; git switch -q --detach HEAD~1; echo Done.\n")
        self.call("n", "Four")
        self.assertIn("Branch crew/four, 1 commit", self.over("worker4")[-1]["text"])
        self.assertIn("the branch crew/four stays, with 1 commit", self.crew("stop", "worker4"))

    def test_a_branch_that_neon_renamed_stays(self):
        self.neon("git branch -m better; echo more >> README.md; git commit -qam more; echo Done.")
        self.call("n", "One")
        self.assertIn("Branch better, 1 commit", self.over()[-1]["text"])
        self.assertIn("the worktree is gone, and its branches stay", self.crew("stop", "worker1"))
        self.assertEqual((self.branches(), self.tree().exists()), (["better", "main"], False))

    def test_a_worktree_without_its_record_costs_nobody_a_branch_either(self):
        self.git("checkout", "-qb", "topic")
        self.neon("git switch -q main; echo more > new.md; echo Done.")
        self.call("n", "One")
        self.over()
        self.crew("stop", "worker1", "--forget")
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["spawn.lock", "worker1.tree"])
        (self.tree() / "new.md").unlink()
        self.assertIn("the worktree is gone, and its branches stay", self.crew("stop", "worker1"))
        self.assertEqual(self.branches(), ["crew/one", "main", "topic"])

    def test_a_branch_from_a_commit_that_no_branch_has_stays(self):
        self.git("checkout", "-q", "--detach")
        (self.work / "app.py").write_text("print('mine')\n")
        self.git("commit", "-qam", "mine alone")
        self.neon("echo 'It prints mine.'")
        self.call("n", "What does it print?")
        (mail,) = self.over()
        self.assertIn("the branch crew/what-does-it-print stays, with 1 commit that no other branch has", mail["text"])

    @unittest.skipUnless(os.getuid(), "root reads every file")
    def test_a_file_that_nobody_may_read_holds_up_no_report(self):
        (self.work / "mine.key").write_text("1")
        (self.work / "mine.key").chmod(0)
        self.neon("echo 1 > theirs.key; chmod 0 theirs.key; echo Done.")
        done = self.call("n", "Make a key")
        self.assertEqual(done.returncode, 0, done.stderr)
        (mail,) = self.over()
        self.assertIn(f"Not committed, only in {self.tree()}: theirs.key", mail["text"])
        self.assertIn("as theirs.key is not committed", self.crew("stop", "worker1"))

    def test_a_call_from_a_folder_below_sees_the_whole_checkout(self):
        (self.work / "src").mkdir()
        (self.work / "new.md").write_text("new\n")
        self.assertIn("1 file here is not committed", self.call("n", "Say more", cwd=self.work / "src").stderr)
        self.over()
        self.assertEqual(self.asked("neon", 1)["cwd"], str(self.tree()))

    def test_stop_ends_a_run_in_the_middle_and_nobody_reports(self):
        self.neon("sleep 60")
        self.call("nh", "Wait")
        self.wait(lambda: self.calls("neon-1.json"), "Neon's turn")
        self.assertIn("worker1: stopped", self.crew("stop", "worker1", "--grace", "3"))
        self.assertEqual((self.calls("reports.txt"), self.calls("helium-1.json"), self.ls()), ("", "", {}))
        self.assertEqual(self.branches(), ["main"])

    def test_one_can_go_in_once_the_run_is_over(self):
        self.neon(f"until [ -e {self.home}/go ]; do sleep 0.1; done; echo more >> README.md; git commit -qam more; echo Done.")
        self.call("n", "Say more")
        self.wait(lambda: self.calls("neon-1.json"), "Neon's turn")
        early = self.in_a_terminal("enter", "worker1")
        self.assertEqual(early.returncode, 1)
        self.assertIn("worker1 is in the middle of a run that nobody can enter; `crew peek worker1` shows the screen, and once it "
                      "is over `crew enter worker1` leads in", early.stderr)
        (self.home / "go").touch()
        self.over()
        self.assertEqual(self.in_a_terminal("enter", "worker1").returncode, 0)
        entered = json.loads(self.calls("enter.json"))
        self.assertEqual((entered["args"][-2:], entered["cwd"]),
                         (["--conversation", self.asked("neon", 1)["conversation"]], str(self.tree())))

    def test_crew_alone_says_who_works_and_who_owes_a_report(self):
        self.assertEqual(self.crew(), 'crew: nobody is working. To have something built and checked: crew nh "<task>"\n')
        self.neon(f"until [ -e {self.home}/go ]; do sleep 0.1; done; echo more >> README.md; git commit -qam more; echo Done.",
                  "echo 'It prints 1.'")
        self.helium([])
        self.call("nh", "Say more about the demo")
        self.wait(lambda: self.calls("neon-1.json"), "Neon's turn")
        self.call("n", "What does app.py print?", env=self.shell)
        self.wait(lambda: self.ls()["worker2"]["state"] == "exited 0", "worker2 to end")
        shown = self.crew()
        self.assertRegex(shown, r'(?m)^worker1  Neon and Helium: Say more about the demo\n'
                                r'         at work for \d+ s, Neon builds; owes you a report; on crew/say-more-about-the-demo$')
        self.assertRegex(shown, r'(?m)^worker2  Neon: What does app.py print\?\n         done; no chat waits for a report$')
        self.assertIn("\nLook in: crew peek worker1    End them: crew stop worker1\n", shown)
        (self.home / "go").touch()
        self.over()
        self.assertIn("done, and Helium has nothing left to say after 1 reading; reported to you; on crew/say-more-about-the-demo",
                      self.crew())
        self.assertIn("reported to @coord1", self.crew(env=self.shell))

    def test_crew_alone_names_workers_and_open_chats_of_old(self):
        self.start("You are SLEEP\n", "--shared")
        self.crew("open", "px-tako", "--dir", str(self.home), stdin="Count the files.\n")
        self.pid("agy-server.pid")
        (self.state / "worker9.log").write_text("")
        shown = self.crew()
        self.assertRegex(shown, r"(?m)^worker1  Claude: You are SLEEP\n         at work for \d+ s; (?:owes|reported to) you")
        self.assertRegex(shown, r"(?m)^px-tako  Neon: Count the files\.\n         at work for \d+ s; owes you a report; in ")
        self.assertIn("Left behind: 1 thing. crew ls names each with the command that removes it.", shown)
        self.crew("stop", "--all", "--grace", "1")

    def test_somebody_elses_checkout_goes_to_google_only_when_the_call_says_so(self):
        self.git("remote", "add", "mirror", "https://me:t0ken@github.com/Someone/app.git")
        def refused(*args):
            done = self.call(*args, stdin="Go.\nReport to: @coord1\n")
            self.assertIn("comes from https://github.com/Someone/app.git and not from ANcpLua", done.stderr)
            self.assertIn("--foreign-ok", done.stderr)
            self.assertNotIn("t0ken", done.stderr)
            return done.returncode
        self.assertEqual(refused("n", "Go."), 1)
        self.assertEqual(refused("nh", "Go."), 1)
        self.assertEqual(refused("h"), 2)
        self.assertEqual(refused("docs-review", "README.md"), 2)
        self.assertEqual(refused("open", "px-tako"), 1)
        self.assertEqual(refused("worker", "--neon"), 1)
        self.assertEqual(refused("worker", "--helium"), 1)
        self.assertEqual((self.ls(), list((self.home / "calls").glob("*"))), ({}, []))
        # Claude Code is not Gemini; and the call may say that the owner allows it.
        self.assertEqual(self.call("worker", stdin="Go.\nReport to: @coord1\n").stdout, "worker1\n")
        self.neon("echo more >> README.md; git commit -qam more; echo Done.")
        self.helium([])
        self.assertEqual(self.call("nh", "--foreign-ok", "Say more").stdout, "worker2\n")
        self.assertEqual(len(self.over("worker2")), 1)

    def test_a_clone_of_our_own_folder_is_ours(self):
        self.git("remote", "add", "origin", "https://github.com/ancplua/app")
        self.assertIsNone(crew.foreign(self.work))
        copy = self.home / "copy"
        self.git("clone", "-q", str(self.work), str(copy))
        self.assertIsNone(crew.foreign(copy))
        self.git("remote", "set-url", "origin", "https://forge.example/someone/app")
        self.assertEqual(crew.foreign(copy), "https://forge.example/someone/app")
        self.git("remote", "set-url", "origin", str(copy))  # two that name each other come from nowhere else
        self.assertIsNone(crew.foreign(copy))
        self.assertIsNone(crew.foreign(self.home))


FAKE_DOCS_REVIEW_AGY = """
import json, os, pathlib, subprocess, sys, time, uuid
home = pathlib.Path(os.environ["HOME"])
args = sys.argv[1:]
(home / "calls").mkdir(exist_ok=True)
if args[:1] == ["conversations"]:
    with open(home / "calls" / "agy-clean.txt", "a") as f:
        f.write(" ".join(args) + "\\n")
    sys.exit(0)
cid = str(uuid.uuid4())
guard = pathlib.Path.cwd()
hooks_text = (guard / ".agents" / "hooks.json").read_text() if (guard / ".agents" / "hooks.json").is_file() else ""
repo = pathlib.Path(args[args.index("--add-dir") + 1])
if (home / "author.sh").is_file():
    subprocess.run(["sh", "-e", str(home / "author.sh")], check=True, stdout=subprocess.DEVNULL)
seen = {str(p.relative_to(repo)): p.read_text(errors="replace") for p in sorted(repo.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(repo).parts}
(home / "calls" / f"review-{cid}.json").write_text(json.dumps({
    "args": args, "cwd": str(guard), "hooks_present": bool(hooks_text), "hooks": hooks_text,
    "pid": os.getpid(), "folder": str(repo), "seen": seen,
}))
(home / ".gemini" / "antigravity-cli" / "brain" / cid).mkdir(parents=True, exist_ok=True)
(home / "roster").mkdir(exist_ok=True)
(home / "roster" / f"{cid}.json").write_text(json.dumps({
    "harness": "agy", "session": cid, "address": "helium-guard-123", "ref": cid[:6], "live": True,
}))
mode = (home / "mode.txt").read_text().strip() if (home / "mode.txt").exists() else "approve"
if mode == "mutate":
    (repo / "MUTATED.txt").write_text("oops\\n")
    verdict = {"approved": True, "summary": "mutated", "findings": []}
elif mode == "reject":
    verdict = {
        "approved": False,
        "summary": "Found stale flag.",
        "findings": [{"severity": "major", "file": f"{repo}/README.md", "line": "1",
                      "issue": f"stale, see {repo}/app.py", "fix": f"run it in {repo}"}],
    }
elif mode == "hang":
    time.sleep(60)
elif (home / "verdict.json").is_file():
    verdict = json.loads((home / "verdict.json").read_text().replace("{repo}", str(repo)))
elif mode == "error":
    print(json.dumps({"status": "ERROR", "conversation_id": cid, "error": "quota"}))
    sys.exit(1)
else:
    verdict = {"approved": True, "summary": "Verified against codebase.", "findings": []}
print(json.dumps({
    "status": "SUCCESS",
    "conversation_id": cid,
    "duration_seconds": 1.5,
    "structured_output": verdict,
}))
"""


def dates_and_contents(folder):
    """Every entry below folder with its date, and a file's content: a lock taken and dropped again shows in the date of
    its folder. Git's objects count without their dates, which Git renews when a clone that borrows one would write it."""
    return {str(p.relative_to(folder)): (None if "objects" in p.parts else p.lstat().st_mtime_ns,
                                         p.read_bytes() if p.is_file() else None)
            for p in [folder, *folder.rglob("*")]}


@unittest.skipUnless(shutil.which("git"), "needs git")
class Snapshot(unittest.TestCase):
    """crew.take_snapshot: what `crew docs-review` lets its reviewer read."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="crew-snapshot-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.repo, self.tree = self.home / "project", self.home / "snapshot" / "project"

    def git(self, folder, *args):
        identity = ("-c", "user.name=t", "-c", "user.email=t@e", "-c", "protocol.file.allow=always")
        done = subprocess.run(["git", "-C", str(folder), *identity, *args], capture_output=True, text=True,
                              env={"HOME": str(self.home), "PATH": os.environ["PATH"]})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write(self, folder, files):
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text)

    def commit(self, repo, files, message="one", init=("-b", "main")):
        """A commit with files (path -> text) in repo, which is made when it isn't there."""
        if not repo.exists():
            subprocess.run(["git", "init", "-q", *init, str(repo)], check=True)
        self.write(repo, files)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", message)

    def files(self, folder):
        """Path -> (mode, text or link) of every file below folder outside Git's own."""
        return {str(p.relative_to(folder)): (p.lstat().st_mode, os.readlink(p) if p.is_symlink() else p.read_text())
                for p in folder.rglob("*") if (p.is_symlink() or p.is_file()) and ".git" not in p.parts}

    def snapshot(self, repo, *more):
        """A snapshot of repo, in which Git says what it says in repo, and which left repo alone."""
        tree = self.home / "snapshot" / repo.name
        before = dates_and_contents(repo)
        crew.take_snapshot(repo, tree)
        self.assertEqual(dates_and_contents(repo), before)
        for command in ("status --porcelain=v1 --branch -uall", "diff", "diff --cached", "ls-files --stage",
                        "log --all --format=%H%d", "for-each-ref", *more):
            with self.subTest(repo=repo.name, command=command):
                self.assertEqual(self.git(tree, *command.split()), self.git(repo, *command.split()))
        return tree

    def in_the_middle_of_work(self, repo):
        """Every kind of uncommitted change at once: staged, not staged, both, new, renamed, deleted, ignored."""
        self.write(repo, {"changed.md": "2\n", "staged.md": "2\n", "both.md": "2\n", "added.md": "1\n",
                          "docs/\u00fcber uns.md": "2\n", "new/deep/untracked.md": "1\n", "build/out.txt": "1\n"})
        self.git(repo, "mv", "old.md", "renamed.md")
        self.git(repo, "add", "staged.md", "both.md", "added.md")
        self.write(repo, {"both.md": "3\n"})
        (repo / "deleted.md").unlink()
        (repo / "run.sh").chmod(0o755)

    def test_the_reviewer_sees_what_git_and_the_folder_show_the_author(self):
        self.commit(self.repo, {"changed.md": "1\n", "staged.md": "1\n", "both.md": "1\n", "old.md": "a longer text\n",
                                "deleted.md": "1\n", "docs/\u00fcber uns.md": "1\n", "run.sh": "true\n",
                                ".gitignore": "build/\n"})
        (self.repo / "link.md").symlink_to("changed.md")
        self.commit(self.repo, {"later.md": "1\n"}, "two")
        self.git(self.repo, "tag", "v1", "HEAD~1")
        # origin/main is not main here.
        self.git(self.repo, "remote", "add", "origin", "https://example.invalid/project")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD~1")
        self.git(self.repo, "branch", "-q", "--set-upstream-to", "origin/main")
        # A linked worktree has a HEAD and an index of its own; a shallow clone ends where its parent is missing.
        self.git(self.repo, "worktree", "add", "-q", "-b", "side", "../linked")
        self.git(self.repo, "worktree", "add", "-q", "--detach", "../detached")
        self.git(self.home, "clone", "-q", "--depth", "1", f"file://{self.repo}", "shallow")
        self.git(self.home / "shallow", "worktree", "add", "-q", "-b", "side", "../shallow-linked")
        for name in ("project", "linked", "detached", "shallow", "shallow-linked"):
            repo = self.home / name
            self.in_the_middle_of_work(repo)
            tree = self.snapshot(repo, *(() if "shallow" in name else ("diff origin/main...HEAD", "show v1")))
            self.assertEqual(self.files(tree), {k: v for k, v in self.files(repo).items() if k != "build/out.txt"})

    def test_settings_decide_what_counts_as_a_change(self):
        # Without these settings Git would call files changed that nobody touched.
        def line_ends(repo):
            (repo / "README.md").unlink()
            self.git(repo, "checkout", "-q", "README.md")
            self.assertEqual((repo / "README.md").read_bytes(), b"1\r\n")

        def mode(repo):
            (repo / "README.md").chmod(0o755)

        def attributes(repo):
            self.write(repo, {".git/info/attributes": "*.md eol=crlf\n"})
            line_ends(repo)

        def ignored(repo):
            self.write(repo, {".git/info/exclude": "private/\n", "private/notes.md": "1\n"})

        for name, settings, change in (
            ("autocrlf", ["config core.autocrlf true"], line_ends),
            ("worktree-config", ["config extensions.worktreeConfig true", "config --worktree core.autocrlf true"], line_ends),
            ("filemode", ["config core.fileMode false"], mode),
            ("attributes", [], attributes),
            ("exclude", [], ignored),
            ("split-index", ["update-index --split-index"], lambda repo: None),
            ("sparse", ["sparse-checkout set --cone --sparse-index docs"], lambda repo: None),
        ):
            repo = self.home / name
            self.commit(repo, {"README.md": "1\n", "docs/guide.md": "1\n", "src/app.py": "1\n"})
            for command in settings:
                self.git(repo, *command.split())
            change(repo)
            self.assertEqual(self.git(repo, "status", "--porcelain"), "", name)
            self.snapshot(repo)

    def test_the_settings_are_those_of_the_start(self):
        # The author pushes the branch while the review runs, which writes its upstream into the settings.
        self.commit(self.repo, {"README.md": "1\n"})
        self.git(self.repo, "remote", "add", "origin", "https://example.invalid/project")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        crew.take_snapshot(self.repo, self.tree)
        before = crew.workspace_fingerprint(self.tree)
        self.git(self.repo, "branch", "-q", "--set-upstream-to", "origin/main")
        self.assertEqual(crew.workspace_fingerprint(self.tree), before)

    def test_a_repository_of_another_object_format(self):
        self.commit(self.repo, {"README.md": "1\n"}, init=("-b", "main", "--object-format=sha256"))
        self.snapshot(self.repo)

    def test_repositories_inside_the_repository_come_along(self):
        self.commit(self.home / "library", {"lib.md": "1\n"})
        self.commit(self.repo, {"README.md": "1\n"})
        self.git(self.repo, "submodule", "--quiet", "add", str(self.home / "library"), "modules/library")
        self.git(self.repo, "commit", "-qm", "submodule")
        self.write(self.repo, {"modules/library/lib.md": "2\n"})
        self.commit(self.repo / "checkout", {"nested.md": "1\n"})
        tree = self.snapshot(self.repo)
        self.assertEqual(self.files(tree), self.files(self.repo))
        for name, text in (("modules/library/lib.md", "+2"), ("checkout/nested.md", "+1")):
            self.assertIn(f"+++ b/{name}\n{text}", crew.docs_diff(tree, [name], None))
        # Where a submodule was never fetched, its folder is empty and nothing is missing.
        self.git(self.repo, "submodule", "--quiet", "deinit", "--force", "--all")
        shutil.rmtree(tree)
        self.snapshot(self.repo)

    def test_somebody_elses_repository_inside_ours_stays_behind(self):
        self.commit(self.repo, {"README.md": "1\n"})
        self.commit(self.repo / "theirs", {"secret.md": "1\n"})
        self.git(self.repo / "theirs", "remote", "add", "origin", "https://github.com/someone/theirs")
        crew.take_snapshot(self.repo, self.tree)
        self.assertEqual(sorted(self.files(self.tree)), ["README.md"])
        shutil.rmtree(self.tree)
        crew.take_snapshot(self.repo, self.tree, foreign_ok=True)
        self.assertEqual(sorted(self.files(self.tree)), ["README.md", "theirs/secret.md"])

    def test_a_folder_that_became_a_file_or_a_link(self):
        self.write(self.home / "outside", {"a.md": "outside\n"})
        for name, link in (("file", None), ("inside", "other"), ("relative", "../outside"), ("absolute", self.home / "outside")):
            repo = self.home / name
            self.commit(repo, {"docs/a.md": "1\n", "other/a.md": "2\n"})
            shutil.rmtree(repo / "docs")
            (repo / "docs").symlink_to(link) if link else (repo / "docs").write_text("a file now\n")
            tree = self.snapshot(repo)
            self.assertEqual(crew.changed_doc_files(repo, tree, None), [], name)  # to Git, docs/a.md is deleted
        self.assertEqual((self.home / "outside" / "a.md").read_text(), "outside\n")

    def test_documents_that_stay_behind_are_brought(self):
        # What is no file in the snapshot: a document Git ignores, and links to one and out of the repository.
        self.commit(self.repo, {".gitignore": "notes/\n"})
        self.write(self.home, {"shared.md": "shared\n"})
        self.write(self.repo, {"notes/plan.md": "plan\n", "notes/other.md": "other\n", "AGENTS.md": "agents\n"})
        for name, target in {"CLAUDE.md": "../shared.md", "README.md": "notes/plan.md", "BROKEN.md": "nowhere.md",
                             "GEMINI.md": "AGENTS.md", "SECURITY.md": self.home / "shared.md"}.items():
            (self.repo / name).symlink_to(target)
        crew.take_snapshot(self.repo, self.tree)
        names = ["AGENTS.md", "CLAUDE.md", "GEMINI.md", "README.md", "SECURITY.md"]
        self.assertEqual(crew.changed_doc_files(self.repo, self.tree, None), names)
        crew.bring_documents(self.repo, self.tree, [*names, "notes/plan.md"])
        self.assertEqual({k: v[1] for k, v in self.files(self.tree).items()},
                         {".gitignore": "notes/\n", "AGENTS.md": "agents\n", "CLAUDE.md": "shared\n",
                          "README.md": "plan\n", "notes/plan.md": "plan\n", "SECURITY.md": "shared\n",
                          "GEMINI.md": "AGENTS.md", "BROKEN.md": "nowhere.md"})
        self.assertEqual((self.home / "shared.md").read_text(), "shared\n")
        with self.assertRaises(FileNotFoundError):
            crew.bring_documents(self.repo, self.tree, ["GONE.md"])

    @unittest.skipUnless(os.getuid(), "root reads every file")
    def test_only_a_document_that_cannot_be_read_stops_a_snapshot(self):
        self.commit(self.repo, {"README.md": "1\n", "secret.key": "1\n"})
        (self.repo / "secret.key").chmod(0)
        crew.take_snapshot(self.repo, self.tree)
        self.assertEqual(sorted(self.files(self.tree)), ["README.md"])
        self.write(self.repo, {"NEW.md": "1\n"})
        (self.repo / "NEW.md").chmod(0)
        shutil.rmtree(self.tree)
        with self.assertRaisesRegex(PermissionError, "NEW.md"):
            crew.take_snapshot(self.repo, self.tree)

    def test_what_is_no_file_any_more_is_left_out(self):
        self.commit(self.repo, {"README.md": "1\n", "pipe": "1\n"})
        (self.repo / "pipe").unlink()
        os.mkfifo(self.repo / "pipe")
        crew.take_snapshot(self.repo, self.tree)
        self.assertEqual(sorted(self.files(self.tree)), ["README.md"])

    def test_a_repository_without_a_commit(self):
        self.repo.mkdir()
        self.git(self.repo, "init", "-q")
        self.write(self.repo, {"README.md": "1\n"})
        crew.take_snapshot(self.repo, self.tree)
        self.assertEqual(crew.changed_doc_files(self.repo, self.tree, None), ["README.md"])
        self.assertIn("+1", crew.docs_diff(self.tree, ["README.md"], None))

    def test_docs_diff_ignores_git_color_config(self):
        self.commit(self.repo, {"README.md": "1\n"})
        self.git(self.repo, "config", "color.ui", "always")
        self.write(self.repo, {"README.md": "2\n"})
        crew.take_snapshot(self.repo, self.tree)
        diff = crew.docs_diff(self.tree, ["README.md"], None)
        self.assertNotIn("\x1b[", diff)
        self.assertIn("+2", diff)

    def test_a_folder_outside_git(self):
        self.write(self.repo, {"README.md": "1\n", "src/app.py": "1\n"})
        (self.repo / "link.md").symlink_to("README.md")
        crew.take_snapshot(self.repo, self.tree)
        self.assertEqual(self.files(self.tree), self.files(self.repo))

    def test_a_worktree_in_a_folder_outside_git_gets_a_git_of_its_own(self):
        # Its .git file leads into the repository, whose index a `git status` in a plain copy would write.
        self.commit(self.repo / "main", {"README.md": "1\n"})
        self.git(self.repo / "main", "worktree", "add", "-q", "../linked")
        crew.take_snapshot(self.repo, self.tree)
        before = dates_and_contents(self.repo)
        self.assertEqual(self.git(self.tree / "linked", "status", "--porcelain"), "")
        self.assertEqual(dates_and_contents(self.repo), before)

    def test_a_temporary_folder_inside_the_folder(self):
        self.tree = self.repo / "tmp" / "crew-docs-review-1-abc" / "snapshot" / "project"
        for init in (False, True):
            with self.subTest(git=init):
                self.write(self.repo, {"README.md": "1\n"})
                if init:
                    self.git(self.repo, "init", "-q")
                crew.take_snapshot(self.repo, self.tree)
                self.assertEqual(sorted(self.files(self.tree)), ["README.md"])
                shutil.rmtree(self.repo)

    def test_a_snapshot_has_a_limit(self):
        self.commit(self.repo, {"README.md": "x" * 400})
        for name in ("a", "b"):
            self.commit(self.repo / name, {"README.md": "x" * 400})
        self.assertEqual(crew.take_snapshot(self.repo, self.tree, room=1200), 0)
        shutil.rmtree(self.tree)
        with self.assertRaisesRegex(RuntimeError, "smaller --dir"):
            crew.take_snapshot(self.repo, self.tree, room=1199)

    def test_what_a_reviewer_writes_shows(self):
        self.commit(self.repo, {"README.md": "1\n", ".gitignore": "build/\n"})
        for script, shows in (("touch README.md; git status; git diff; git log", False),
                              # What a hook of another tool does before each command: it notes the state in .git.
                              ("git update-ref --create-reflog -m 'ls -la' NOTE_A HEAD", False),
                              ("echo 2 > README.md", True), ("mkdir build; echo 1 > build/ignored.txt", True),
                              ("mkdir empty", True), ("chmod +x README.md", True), ("ln -s README.md link", True),
                              ("rm README.md", True), ("git rm -q --cached README.md", True),
                              ("git -c user.name=t -c user.email=t@e commit -q --allow-empty -m more", True)):
            with self.subTest(script=script):
                crew.take_snapshot(self.repo, self.tree)
                before = crew.workspace_fingerprint(self.tree)
                subprocess.run(["sh", "-ec", script], cwd=self.tree, check=True, stdout=subprocess.DEVNULL)
                self.assertEqual(crew.workspace_fingerprint(self.tree) != before, shows)
            shutil.rmtree(self.tree)


class WithReader(Waiting):
    """A repository with one commit, and a fake agy that reads it."""
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="crew-docrev-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        for name, body in (("agy", FAKE_DOCS_REVIEW_AGY), ("agent-mail", FAKE_AGENT_MAIL)):
            p = bin_dir / name
            p.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body))
            p.chmod(0o755)
        self.repo = self.home / "repo"
        self.repo.mkdir()
        git_env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, env=git_env)
        (self.repo / "README.md").write_text("# Demo\n\nInitial.\n")
        (self.repo / "app.py").write_text("print('hi')\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True, env=git_env)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "init"], check=True, env=git_env)
        self.git_env = git_env
        git_dir = str(Path(shutil.which("git")).parent)
        self.tmp = self.home / "tmp"
        self.tmp.mkdir()
        self.env = {"HOME": str(self.home), "PATH": f"{bin_dir}:{git_dir}:/usr/bin:/bin", "USER": "tester",
                    "LANG": "C.UTF-8", "TMPDIR": str(self.tmp)}

    def run_review(self, *args):
        return subprocess.run([sys.executable, "-B", str(CREW), "docs-review", "--dir", str(self.repo), *args],
                              capture_output=True, text=True, env=self.env, timeout=60)

    def author(self, script):
        """What the author does in the repository while the review runs, after its snapshot and before its verdict."""
        (self.home / "author.sh").write_text(f"cd {shlex.quote(str(self.repo))}\n{script}\n")

    def reviews(self):
        """What the fake agy saw in each review, the latest last."""
        calls = sorted((self.home / "calls").glob("review-*.json"), key=lambda p: p.stat().st_mtime_ns)
        return [json.loads(p.read_text()) for p in calls]


@unittest.skipUnless(shutil.which("git"), "needs git")
class DocsReviewIntegration(WithReader, unittest.TestCase):
    def test_skips_when_no_doc_files_changed(self):
        (self.repo / "app.py").write_text("print('changed')\n")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        data = json.loads(done.stdout)
        self.assertTrue(data["approved"] and data["skipped"])
        self.assertFalse((self.home / "calls").exists())

    def test_approved_review_uses_guard_hooks_and_cleans_up(self):
        (self.repo / "README.md").write_text("# Demo\n\nUpdated docs.\n")
        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "exclude").write_text("build/\n")
        (self.repo / "build").mkdir()
        (self.repo / "build" / "out.txt").write_text("1\n")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        data = json.loads(done.stdout)
        self.assertTrue(data["approved"])
        self.assertFalse(data["skipped"] or data["escalated"])
        self.assertEqual(data["files"], ["README.md"])
        cid = data["conversation_id"]
        call_data = json.loads((self.home / "calls" / f"review-{cid}.json").read_text())
        self.assertTrue(call_data["hooks_present"])
        self.assertIn("_readonly-hook", call_data["hooks"])
        self.assertIn("--no-server", call_data["args"])
        self.assertIn("--disable-slash-commands", call_data["args"])
        self.assertIn("--json-schema", call_data["args"])
        self.assertIn("Ignored, but there in the project: build/. ", call_data["args"][-1])
        # Disposable guard folder, conversation, brain folder, and agent-mail entry are all cleaned up.
        self.assertFalse(Path(call_data["cwd"]).exists())
        self.assertEqual((self.home / "calls" / "agy-clean.txt").read_text(), f"conversations clean --yes {cid}\n")
        self.assertIn(f"@helium-guard-123 [{cid[:6]}]", (self.home / "calls" / "leave.txt").read_text())
        self.assertFalse((self.home / f".gemini/antigravity-cli/brain/{cid}").exists())

    def test_changes_requested_then_escalated_at_max_rounds(self):
        (self.home / "mode.txt").write_text("reject")
        (self.repo / "README.md").write_text("# Demo\n\nStale flag.\n")
        r1 = self.run_review("--round", "1", "--max-rounds", "2", "--json")
        self.assertEqual(r1.returncode, 1, r1.stderr)
        d1 = json.loads(r1.stdout)
        self.assertFalse(d1["approved"] or d1["escalated"])
        r2 = self.run_review("--round", "2", "--max-rounds", "2", "--json")
        self.assertEqual(r2.returncode, 3, r2.stderr)
        d2 = json.loads(r2.stdout)
        self.assertFalse(d2["approved"])
        self.assertTrue(d2["escalated"])

    def test_workspace_mutation_refuses_verdict_with_exit_2(self):
        (self.home / "mode.txt").write_text("mutate")
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 2, done.stderr)
        data = json.loads(done.stdout)
        self.assertFalse(data["approved"])
        self.assertTrue(data["mutated"])
        self.assertFalse((self.repo / "MUTATED.txt").exists())

    def test_the_author_goes_on_working_while_the_review_runs(self):
        (self.repo / "README.md").write_text("# Demo\n\nReviewed.\n")
        self.author("echo 'print(2)' > app.py; echo new > other.md; touch README.md\n"
                    "git add -A; git -c user.name=t -c user.email=t@e commit -qm 'all of it'")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        data = json.loads(done.stdout)
        self.assertTrue(data["approved"])
        self.assertEqual((data["files"], data["changed_since"]), (["README.md"], []))
        # The reviewer read the tree of the start, not the author's next one.
        self.assertEqual(self.reviews()[-1]["seen"], {"README.md": "# Demo\n\nReviewed.\n", "app.py": "print('hi')\n"})

    def test_an_approval_does_not_cover_a_document_that_changed_since(self):
        for change in ("echo more >> README.md", "rm README.md"):
            with self.subTest(change=change):
                (self.repo / "README.md").write_text("# Demo\n\nReviewed.\n")
                (self.repo / "GUIDE.md").write_text("# Guide\n")
                self.author(change)
                done = self.run_review("--json")
                self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
                data = json.loads(done.stdout)
                self.assertFalse(data["approved"])
                self.assertEqual((data["files"], data["changed_since"]), (["GUIDE.md", "README.md"], ["README.md"]))
        (self.repo / "README.md").write_text("# Demo\n\nReviewed.\n")
        text = self.run_review()
        self.assertEqual(text.returncode, 4, text.stdout + text.stderr)
        self.assertNotIn("[APPROVED]", text.stdout)
        self.assertRegex(text.stdout, r"(?m)^Changed since the review began.*: README\.md$")

    def test_a_document_behind_a_link_out_of_the_repository(self):
        (self.home / "shared.md").write_text("# Shared\n")
        (self.repo / "CLAUDE.md").symlink_to("../shared.md")
        self.author("echo more >> ../shared.md")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual((data["files"], data["changed_since"]), (["CLAUDE.md"], ["CLAUDE.md"]))
        self.assertEqual(self.reviews()[-1]["seen"]["CLAUDE.md"], "# Shared\n")

    def test_findings_stand_also_when_their_document_changed_since(self):
        (self.home / "mode.txt").write_text("reject")
        (self.repo / "README.md").write_text("# Demo\n\nStale flag.\n")
        self.author("echo fixed > README.md")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual((len(data["findings"]), data["changed_since"]), (1, ["README.md"]))

    def test_findings_name_paths_of_the_repository(self):
        (self.home / "mode.txt").write_text("reject")
        (self.repo / "README.md").write_text("# Demo\n\nStale flag.\n")
        finding = json.loads(self.run_review("--json").stdout)["findings"][0]
        self.assertEqual((finding["file"], finding["issue"], finding["fix"]),
                         ("README.md", "stale, see app.py", f"run it in {self.repo}"))
        self.assertIn("1. [major] README.md:1 \u2014 stale, see app.py", self.run_review().stdout)

    def test_a_review_writes_nothing_into_the_repository(self):
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        # A file with a new date and the old text makes `git status` write the index, under its lock.
        os.utime(self.repo / "app.py", (1, 1))
        before = dates_and_contents(self.repo)
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(dates_and_contents(self.repo), before)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_a_killed_review_leaves_the_repository_alone(self):
        (self.home / "mode.txt").write_text("hang")
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        before = dates_and_contents(self.repo)
        for n, (end, left) in enumerate(((signal.SIGTERM, 0), (signal.SIGKILL, 1)), 1):
            with self.subTest(signal=end.name):
                review = subprocess.Popen([sys.executable, "-B", str(CREW), "docs-review", "--dir", str(self.repo)],
                                          env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.wait(lambda: len(self.reviews()) == n, "the review to reach agy")
                agy = self.reviews()[-1]["pid"]
                self.addCleanup(subprocess.run, ["kill", "-9", str(agy)], capture_output=True)
                review.send_signal(end)
                review.wait(10)
                self.assertEqual(dates_and_contents(self.repo), before)
                self.assertEqual(len(list(self.tmp.iterdir())), left)
                if end == signal.SIGTERM:  # its agy would otherwise run on for minutes, unread
                    self.assertTrue(self.gone(agy))
        # The next review removes what the killed one could not.
        (self.home / "mode.txt").write_text("approve")
        self.assertEqual(self.run_review().returncode, 0)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_error_exit_still_cleans_up_conversation(self):
        (self.home / "mode.txt").write_text("error")
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 2, done.stderr)
        clean = (self.home / "calls" / "agy-clean.txt").read_text()
        self.assertIn("conversations clean --yes ", clean)

    def test_explicit_paths_and_prior_findings(self):
        (self.repo / "README.md").write_text("# Demo\n\nCommitted change.\n")
        subprocess.run(["git", "-C", str(self.repo), "commit", "-am", "doc"], check=True, env=self.git_env)
        (self.repo / "README.md").write_text("# Demo\n\nCommitted + working tree change.\n")
        prior = self.home / "prior.txt"
        prior.write_text("Fix stale flag in README.md\n")
        done = self.run_review("--base", "HEAD~1", "--prior-findings", str(prior), "--json", "README.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        cid = json.loads(done.stdout)["conversation_id"]
        call_data = json.loads((self.home / "calls" / f"review-{cid}.json").read_text())
        prompt = call_data["args"][-1]
        self.assertIn("Fix stale flag in README.md", prompt)
        self.assertIn("Committed + working tree change.", prompt)

    def test_a_review_leaves_the_folder_of_another_running_one(self):
        ended = subprocess.Popen(["true"])
        ended.wait()
        for pid in (os.getpid(), ended.pid):
            (self.tmp / f"crew-docs-review-{pid}-abc").mkdir()
        self.assertEqual(self.run_review().returncode, 0)
        self.assertEqual([p.name for p in self.tmp.iterdir()], [f"crew-docs-review-{os.getpid()}-abc"])

    def test_a_folder_outside_git(self):
        shutil.rmtree(self.repo / ".git")
        self.author("echo new > app.py")
        self.assertEqual(self.run_review("README.md").returncode, 0)
        self.assertEqual(self.reviews()[-1]["seen"], {"README.md": "# Demo\n\nInitial.\n", "app.py": "print('hi')\n"})
        self.author("echo new > README.md")
        self.assertEqual(self.run_review("README.md").returncode, 4)
        self.assertEqual(self.run_review().returncode, 2)  # which documents changed, only Git could tell

    def test_a_tree_that_cannot_be_read_is_an_error_and_no_approval(self):
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        (self.repo / ".git" / "index").write_text("no index")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("index", json.loads(done.stdout)["error"])

    def test_preflight_errors_exit_2_without_colliding_with_changes_requested(self):
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        for extra in (
            ("--base", "no-such-ref-xyz", "--json"),
            ("--prior-findings", str(self.home / "missing-prior.txt"), "--json"),
            ("--model", "two words", "--json"),
            ("--json", "no-such-file.md"),
        ):
            with self.subTest(extra=extra):
                done = self.run_review(*extra)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                data = json.loads(done.stdout)
                self.assertFalse(data["approved"])
                self.assertIn("error", data)
        bad_dir = subprocess.run(
            [sys.executable, "-B", str(CREW), "docs-review", "--dir", str(self.home / "no-such-dir"), "--json"],
            capture_output=True, text=True, env=self.env, timeout=30,
        )
        self.assertEqual(bad_dir.returncode, 2, bad_dir.stdout + bad_dir.stderr)
        self.assertIn("error", json.loads(bad_dir.stdout))


@unittest.skipUnless(shutil.which("git"), "needs git")
class HeliumReads(WithReader, unittest.TestCase):
    """crew h: what is wrong with what has changed here?"""
    FINDINGS = [{"file": "{repo}/app.py", "line": "1", "issue": "The tour starts without a greeting.",
                 "proof": "`python3 {repo}/app.py` prints changed"},
                {"file": "README.md", "line": "", "issue": "It promises a flag that app.py doesn't have.",
                 "proof": "`python3 app.py --loud` ends with exit 2"}]

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, env=self.git_env, capture_output=True,
                              text=True).stdout

    def h(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-B", str(CREW), "h", *args], capture_output=True, text=True,
                              env=self.env, timeout=60, cwd=cwd or self.repo)

    def finds(self, *findings, summary="Ran app.py before and after."):
        (self.home / "verdict.json").write_text(json.dumps({"summary": summary, "findings": findings}))

    def push(self):
        """All that is committed goes to a remote of ours."""
        subprocess.run(["git", "init", "-q", "--bare", str(self.home / "remote")], check=True, env=self.git_env)
        self.git("remote", "add", "origin", str(self.home / "remote"))
        self.git("push", "-q", "origin", "HEAD:main")

    def asked(self):
        """What the reader was asked last."""
        return self.reviews()[-1]["args"][-1]

    def test_it_reads_code_and_documents_that_are_not_committed(self):
        self.finds()
        (self.repo / "app.py").write_text("print('changed')\n")
        (self.repo / "new.py").write_text("print('new')\n")
        (self.repo / "README.md").write_text("# Demo\n\nChanged.\n")
        done = self.h(cwd=self.repo)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "crew h: nothing to fix in README.md, app.py, new.py (not committed yet).\n"
                                      "Ran app.py before and after.\n")
        self.assertIn("-print('hi')\n+print('changed')", self.asked())
        self.assertIn("+++ b/new.py\n@@ -0,0 +1,1 @@\n+print('new')", self.asked())
        self.assertIn("+Changed.", self.asked())
        # They read a copy, with the hook that refuses every write, and their conversation goes afterwards.
        reading = self.reviews()[-1]
        self.assertEqual(reading["seen"]["new.py"], "print('new')\n")
        self.assertIn("_readonly-hook", reading["hooks"])
        self.assertIn("conversations clean --yes ", (self.home / "calls" / "agy-clean.txt").read_text())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_a_finding_says_where_what_and_how_to_see_it(self):
        self.finds(*self.FINDINGS)
        (self.repo / "app.py").write_text("print('changed')\n")
        done = self.h()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(done.stdout, """crew h: 2 things to fix in app.py (not committed yet).

1. app.py:1
   The tour starts without a greeting.
   How to see it: `python3 app.py` prints changed

2. README.md
   It promises a flag that app.py doesn't have.
   How to see it: `python3 app.py --loud` ends with exit 2

Check each, fix what is right, and then once more: crew h
""")

    def test_a_commit_follows_only_when_there_is_nothing_to_fix(self):
        (self.repo / "app.py").write_text("print('changed')\n")
        line = f"{shlex.quote(sys.executable)} -B {shlex.quote(str(CREW))} h && git commit -qam changed"
        def commits():
            subprocess.run(["/bin/sh", "-c", line], cwd=self.repo, env=self.env | self.git_env | {"PATH": self.env["PATH"]},
                           capture_output=True, timeout=60)
            return self.git("log", "--format=%s").split()
        self.finds(*self.FINDINGS)
        self.assertEqual(commits(), ["init"])
        self.finds()
        self.assertEqual(commits(), ["changed", "init"])

    def test_with_nothing_uncommitted_it_reads_the_commits_that_are_not_pushed(self):
        self.finds()
        self.push()
        (self.repo / "app.py").write_text("print('one')\n")
        self.git("commit", "-qam", "one")
        (self.repo / "new.py").write_text("print('two')\n")
        self.git("add", "new.py")
        self.git("commit", "-qm", "two")
        done = self.h()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("nothing to fix in app.py, new.py (committed, not pushed yet).", done.stdout)
        self.assertIn("-print('hi')\n+print('one')", self.asked())
        self.assertNotIn("Initial.", self.asked())

    def test_when_all_is_pushed_there_is_nothing_to_read(self):
        self.push()
        done = self.h()
        self.assertEqual((done.returncode, self.reviews()), (0, []), done.stderr)
        self.assertIn("crew h: nothing to read: all is committed and pushed. Pushed commits it reads with: crew h --base HEAD~1",
                      done.stdout)
        (self.repo / "app.py").write_text("print('one')\n")
        self.git("commit", "-qam", "one")
        self.git("push", "-q", "origin", "HEAD:main")
        self.finds()
        self.assertIn("nothing to fix in app.py (since HEAD~1).", self.h("--base", "HEAD~1").stdout)
        self.assertIn("+print('one')", self.asked())

    def test_what_to_look_for_reaches_the_reader(self):
        self.finds()
        (self.repo / "app.py").write_text("print('changed')\n")
        self.h("does it still", "greet?")
        self.assertIn("does it still greet?", self.asked())

    def test_a_file_that_is_gone_is_read_too(self):
        self.finds()
        (self.repo / "app.py").unlink()
        done = self.h()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("nothing to fix in app.py (not committed yet).", done.stdout)
        self.assertIn("deleted file mode", self.asked())

    def test_text_in_another_encoding_and_a_picture(self):
        self.finds()
        (self.repo / "app.py").write_bytes("print('gr\u00fc\u00df')\n".encode("cp1252"))
        (self.repo / "logo.png").write_bytes(b"\x89PNG\0\1\2")
        done = self.h()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("app.py, logo.png", done.stdout)
        self.assertIn("Binary file logo.png is new", self.asked())

    def test_before_the_first_commit_all_is_new(self):
        shutil.rmtree(self.repo / ".git")
        self.git("init", "-q")
        self.finds()
        done = self.h()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("+print('hi')", self.asked())

    def no_verdict(self, *args, **kwargs):
        """The reason that crew h gives when it could not check, which is exit 2."""
        done = self.h(*args, **kwargs)
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        return done.stderr

    def test_without_a_verdict_it_says_why(self):
        (self.repo / "app.py").write_text("print('changed')\n")
        (self.home / "mode.txt").write_text("error")
        self.assertIn("crew h: not read: agy exited 1: ", self.no_verdict())
        (self.home / "mode.txt").write_text("mutate")
        self.assertIn("the reviewer wrote into the snapshot", self.no_verdict())
        (self.home / "mode.txt").unlink()
        self.finds()
        self.author("echo more >> app.py")
        self.assertIn("app.py has changed while it was read, so nobody has read what stands there now. Once more: crew h",
                      self.no_verdict())
        self.assertIn("no-such-ref", self.no_verdict("--base", "no-such-ref"))
        self.assertIn(f"{self.home} is no Git repository, so nobody can tell what has changed. A single document it reads "
                      f"with: crew docs-review FILE", self.no_verdict(cwd=self.home))

    def test_a_file_that_comes_back_meanwhile_has_changed(self):
        self.finds()
        (self.repo / "app.py").unlink()
        self.author("echo back > app.py")
        self.assertIn("app.py has changed while it was read", self.no_verdict())

    def test_findings_stand_also_when_the_file_has_changed_since(self):
        self.finds(*self.FINDINGS)
        (self.repo / "app.py").write_text("print('changed')\n")
        self.author("echo more >> app.py")
        done = self.h()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("app.py has changed since", done.stdout)

    def test_a_credential_stops_it_with_file_and_line_and_without_the_value(self):
        (self.repo / "app.py").write_text("print('changed')\n")
        (self.repo / "app.ini").write_text(f"user = app\npassword = {SECRET}\n")
        self.git("add", "app.ini")
        self.git("commit", "-qm", "settings")
        (self.repo / "notes.txt").write_text(f"\n\nPasswort: {SECRET}\n")
        said = self.no_verdict()
        # Also what is committed and not pushed: the copy holds it.
        self.assertIn("app.ini:2, notes.txt:3", said)
        self.assertIn("gitleaks:allow", said)
        self.assertNotIn(SECRET, said)
        self.assertEqual(self.reviews(), [])

    def test_a_repository_inside_the_repository_is_looked_through_too(self):
        (self.repo / "app.py").write_text("print('changed')\n")
        subprocess.run(["git", "init", "-q", str(self.repo / "inner")], check=True, env=self.git_env)
        (self.repo / "inner" / "app.ini").write_text(f"password = {SECRET}\n")
        self.assertIn("inner/app.ini:1", self.no_verdict())
        self.assertEqual(self.reviews(), [])

    def test_a_merge_makes_nothing_new_of_what_was_pushed_before(self):
        # A feature with what looks like a credential and a longer main are pushed, and a merge of both is not.
        self.finds()
        self.push()
        self.git("checkout", "-qb", "feature")
        (self.repo / "app.ini").write_text(f"password = {SECRET}\n")
        self.git("add", "app.ini")
        self.git("commit", "-qm", "settings")
        self.git("push", "-q", "origin", "HEAD:feature")
        self.git("checkout", "-q", "-")
        self.git("commit", "-q", "--allow-empty", "-m", "one")
        self.git("commit", "-q", "--allow-empty", "-m", "two")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("merge", "-q", "--no-edit", "feature")
        done = self.h()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_what_ancplua_has_pushed_has_left_this_mac_already(self):
        self.finds()
        (self.repo / "app.ini").write_text(f"password = {SECRET}\n")
        self.git("add", "app.ini")
        self.git("commit", "-qm", "settings")
        self.push()
        (self.repo / "app.py").write_text("print('changed')\n")
        self.assertEqual(self.h().returncode, 0)
        # In somebody else's repository pushed means nothing: there every line counts.
        self.git("remote", "set-url", "origin", "https://github.com/someone/app.git")
        self.assertIn("app.ini:1", self.no_verdict("--foreign-ok"))

    def test_a_document_goes_through_the_same_look_for_credentials(self):
        (self.repo / "README.md").write_text(f"# Demo\n\nPasswort: {SECRET}\n")
        done = self.run_review("--json")
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("README.md:3", json.loads(done.stdout)["error"])
        self.assertNotIn(SECRET, done.stdout)
        # A document that Git ignores goes along when somebody names it, and so does what stands in it.
        self.git("checkout", "-q", "README.md")
        (self.repo / ".gitignore").write_text("notes/\n")
        (self.repo / "notes").mkdir()
        (self.repo / "notes" / "plan.md").write_text(f"Passwort: {SECRET}\n")
        named = self.run_review("--json", "notes/plan.md")
        self.assertEqual((named.returncode, self.reviews()), (2, []), named.stdout)
        self.assertIn("notes/plan.md:1", json.loads(named.stdout)["error"])

    def test_a_document_of_somebody_elses_repository_inside_ours_needs_the_word_too(self):
        theirs = self.repo / "theirs"
        subprocess.run(["git", "init", "-q", str(theirs)], check=True, env=self.git_env)
        self.git("-C", str(theirs), "remote", "add", "origin", "https://github.com/someone/theirs")
        (theirs / "GUIDE.md").write_text("# Theirs\n")
        (self.repo / "CLAUDE.md").symlink_to("theirs/GUIDE.md")
        named, linked = self.run_review("--json", "theirs/GUIDE.md"), self.run_review("--json")
        self.assertEqual((named.returncode, linked.returncode, self.reviews()), (2, 2, []), named.stdout + linked.stdout)
        self.assertIn("github.com/someone/theirs", json.loads(named.stdout)["error"])
        self.assertEqual(self.run_review("--foreign-ok", "theirs/GUIDE.md").returncode, 0)


if __name__ == "__main__":
    unittest.main()
