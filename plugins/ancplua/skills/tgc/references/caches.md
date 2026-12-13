# Caches

Step 3 of the tgc run ([SKILL.md](../SKILL.md)) clears caches by these rules; read them before clearing anything.

- `fleet.py caches` measures current sizes and names each cache with its owner's command — `bun pm cache rm`,
  `uv cache prune`, `pip3 cache purge`, `brew cleanup`, `mise cache clear` — or `Trash` when the tool is not
  installed (check its output rather than assuming which tools are present; on 2026-12-11 npm, pnpm and Yarn were
  absent, and `mise cache prune` removed only old entries and freed 0 files). Leave caches whose owner you can't find,
  `~/Downloads`, `~/Desktop`, Claude.app's `vm_bundles` (Cowork's VM; 12 GB on 2026-12-11) and the Chrome profile.
- Clear NuGet caches (14 GB on 2026-12-11) only when Alexander names NuGet or a restore is broken: refilling them
  means a long restore for every repository. "Leer die Caches" does not name NuGet.
- Rider's `caches`, `index` and `resharper-host` (1.5 GB on 2026-12-11) go only while Rider is closed (`pgrep -f
  Rider.app/Contents` prints nothing); keep `LocalHistory`. A Claude Code session started in Rider's terminal ends when
  Rider quits, so such a session can't close Rider for this.
- The `clean-build-artifacts` helper protects every configuration built in the last 24 hours (on 2026-12-11, after a
  restart that opened the IDE, it found nothing to remove in 9 of 14 checkouts); keep its age, that output is fresh
  anyway.
- Measure free space with `diskutil info /`, line "Container Free Space", before and after. Measured 2026-12-11:
  `Container Free Space` read 31.2 GB while `diskutil apfs list` said 13.9 GB "Not Allocated", and clearing 5.2 GB of
  download caches freed 3.4 GB on APFS because installed packages share blocks with their cache. `~/.Trash` frees
  nothing until it is emptied, which stays with Alexander.
