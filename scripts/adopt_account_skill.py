#!/usr/bin/env python3
"""Move a skill that was created and saved on claude.ai into this repository.

Claude Code downloads the account's skills into ~/.claude/skills/synced/ (skill sync is on), so the
skill's files are already on this Mac. This script copies them into plugins/ancplua/skills/<name>
and prints the remaining steps. It never changes the account.

    python3 scripts/adopt_account_skill.py <name>
"""
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parents[1]
SKILLS = REPO / "plugins/ancplua/skills"
IGNORED = shutil.ignore_patterns(".in_use", ".DS_Store", "__pycache__")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    name = sys.argv[1]
    candidates = [path.parent for path in (HOME / ".claude/skills/synced").glob(f"*/{name}/SKILL.md")]
    if not candidates:
        print(f"{name} is not in ~/.claude/skills/synced. Download the account's skills first with\n"
              f"  CLAUDE_CODE_SYNC_SKILLS=1 claude -p ok\n"
              f"and check that the skill is turned on in Customize > Skills.")
        return 1
    target = SKILLS / name
    if target.exists():
        print(f"{target.relative_to(REPO)} already exists. Compare the two copies and merge by hand.")
        return 1
    shutil.copytree(candidates[0], target, ignore=IGNORED)

    subprocess.run([sys.executable, str(REPO / "scripts/check_skills.py")], check=False)
    print(f"""
Copied {name} into {target.relative_to(REPO)}.
Next:
  1. Rewrite its description trigger-first (editing-instructions) and add a case to scripts/trigger_test.py.
  2. Run scripts/check_skills.py and scripts/trigger_test.py, then open a pull request and merge it.
  3. Ask Alexander to remove {name} under Customize > Skills on claude.ai.
  4. Run scripts/check_sync.py after the next Claude Code start: it passes once only ancplua:{name} remains.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
