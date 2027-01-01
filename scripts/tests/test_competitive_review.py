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

    def test_prompt_for_merge_commit_includes_patch_and_no_ansi(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "config", "color.ui", "always"], check=True, env=env)
            (repo / "a.txt").write_text("base\n")
            subprocess.run(["git", "-C", str(repo), "add", "a.txt"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "base"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-b", "feat"], check=True, env=env)
            (repo / "b.txt").write_text("hello from feature\n")
            subprocess.run(["git", "-C", str(repo), "add", "b.txt"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "feat"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "checkout", "-q", "main"], check=True, env=env)
            (repo / "c.txt").write_text("side\n")
            subprocess.run(["git", "-C", str(repo), "add", "c.txt"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "side"], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "feat", "-m", "merge feat"], check=True, env=env)
            merge_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], text=True, env=env).strip()
            prompt = run.prompt_for(str(repo), merge_sha)
            self.assertIn("+hello from feature", prompt)
            self.assertNotIn("\x1b[", prompt)


if __name__ == "__main__":
    unittest.main()
