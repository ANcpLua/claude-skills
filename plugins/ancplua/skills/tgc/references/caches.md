# Caches, as measured on 2026-12-11

Step 3 of the tgc run ([SKILL.md](../SKILL.md)) clears caches by these rules; read them before clearing anything.

- `fleet.py caches` names each cache with its owner's command: `bun pm cache rm`, `uv cache prune`,
  `pip3 cache purge`, `brew cleanup`, `mise cache clear` (`mise cache prune` removes only old entries and freed 0
  files in an eval run that day). A cache whose tool is no longer installed (npm, pnpm, Yarn
  that day) goes to `~/.Trash`. Leave caches whose owner you can't find, `~/Downloads`, `~/Desktop`, Claude.app's
  `vm_bundles` (12 GB, Cowork's VM) and the Chrome profile.
- Clear NuGet's 14 GB only when Alexander names NuGet or a restore is broken: refilling it means a long restore for
  every repository. "Leer die Caches" does not name it (Alexander, 2026-12-11).
- Rider's `caches`, `index` and `resharper-host` (1.5 GB) go only while Rider is closed (`pgrep -f
  Rider.app/Contents` prints nothing); keep `LocalHistory`. A Claude Code session started in Rider's terminal ends when
  Rider quits, so such a session can't close Rider for this.
- The `clean-build-artifacts` helper protects every configuration built in the last 24 hours. After a restart that
  opened the IDE, it found nothing to remove in 9 of 14 checkouts; keep its age, that output is fresh anyway.
- Measure free space with `diskutil info /`, line "Container Free Space", before and after. It read 31.2 GB while
  `diskutil apfs list` said 13.9 GB "Not Allocated". Logical sizes overstate the gain on APFS: clearing 5.2 GB of
  download caches freed 3.4 GB, because installed packages share blocks with their cache. `~/.Trash` frees nothing
  until it is emptied, which stays with Alexander.
