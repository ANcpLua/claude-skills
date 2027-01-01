"""What a competitive-review reviewer may do on this Mac: the settings run.py writes for it."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("competitive_review", ROOT / "plugins/ancplua/skills/competitive-review/run.py")
run = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(run)


class SettingsTests(unittest.TestCase):
    def test_the_home_folder_and_every_way_out_are_closed_on_both_routes(self) -> None:
        for via in ("sign-in", "key"):
            with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory() as folder:
                rules = json.loads(Path(run.write_settings(scratch, folder, via)).read_text())["permissions"]
                self.assertEqual(rules["allow"], [f"read_file({os.path.realpath(folder)})"])
                self.assertEqual(rules["deny"], [
                    "write_file(*)", "command(*)", "mcp(*)", "read_url(*)", "execute_url(*)", "download_url(*)",
                    f"read_file({os.path.realpath(os.path.expanduser('~'))})"], via)

    def test_the_hooks_of_this_mac_are_switched_off(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            quiet = run.quiet_hooks(scratch)
            self.assertTrue((Path(quiet["INTEROCEPTION_CONFIG"]) / "off").exists())
            self.assertEqual(quiet["INTEROCEPTION_HOME"], quiet["INTEROCEPTION_CONFIG"])
            self.assertEqual(os.listdir(quiet["AGENT_MAIL_STATE"]), [])

    def test_who_reads_a_commit_unless_told_otherwise(self) -> None:
        for more, says in (([], "2 neon reviewer(s) each at low"), (["--model", "helium"], "2 helium reviewer(s) each at xhigh"),
                           (["--model", "helium", "--effort", "high"], "2 helium reviewer(s) each at high"),
                           (["--effort", "xhigh", "--reviewers", "1"], "1 neon reviewer(s) each at xhigh")):
            with self.subTest(more):
                done = subprocess.run([sys.executable, "-B", run.__file__, "--repo", str(ROOT), "--commit", "HEAD", "--dry-run", *more],
                                      capture_output=True, text=True, check=True)
                self.assertIn(says, done.stdout.splitlines()[0])

    def test_every_model_has_its_usual_level(self) -> None:
        self.assertEqual(set(run.USUAL_EFFORT), set(run.MODELS))

    def test_a_merge_brings_what_it_merged_and_no_colours(self) -> None:
        with tempfile.TemporaryDirectory() as repo:
            git = ("git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com")
            subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
            subprocess.run([*git, "config", "color.ui", "always"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "one"], check=True)
            subprocess.run([*git, "switch", "-q", "-c", "side"], check=True)
            Path(repo, "new.txt").write_text("from the side\n")
            subprocess.run([*git, "add", "."], check=True)
            subprocess.run([*git, "commit", "-q", "-m", "two"], check=True)
            subprocess.run([*git, "switch", "-q", "main"], check=True)
            subprocess.run([*git, "merge", "-q", "--no-ff", "-m", "merged", "side"], check=True)
            self.assertIn("\n+from the side\n", run.prompt_for(repo, "HEAD"))


if __name__ == "__main__":
    unittest.main()
