"""What a competitive-review reviewer may do on this Mac: the settings run.py writes for it."""
import importlib.util
import json
import os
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

    def test_the_tokens_of_the_whole_run_are_told(self) -> None:
        step = {"event": "step_update", "usage": {"input_tokens": 2152, "output_tokens": 166}}
        usage = {"input_tokens": 16078, "output_tokens": 498, "thinking_tokens": 194, "cache_read_tokens": 22219}
        out = "\n".join(map(json.dumps, (step, {"event": "result", "result": {"status": "SUCCESS", "usage": usage}})))
        self.assertEqual(run.tokens(run.parse(out)["usage"]),
                         ", tokens: 16078 input, 22219 from the cache, 498 output with 194 of thinking")
        self.assertEqual(run.tokens(run.parse("no JSON at all")["usage"]), "")


if __name__ == "__main__":
    unittest.main()
