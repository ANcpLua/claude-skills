# When TypeSpec moves

Two jobs follow a new TypeSpec release: taking it in nami, and making this skill's statements true
for it. They share one tool, the probes, and one order: nami first.

A daily job in `ANcpLua/claude-skills` keeps one issue per release there, titled
`nami-typespec: TypeSpec <version>` and labelled `typespec-watch`. It holds the probe result for
that release and the steps below as a checklist, so start by reading it. It also quotes the release
notes of the packages nami installs and marks each entry that names something found in nami's
contract sources. A failing probe concerns nami by construction; a mark is a pointer for reading,
since an entry can matter without sharing a name, and whether nami adopts a new feature is decided
in nami.

## In nami

A release arrives as a Renovate pull request that raises the `@typespec` versions in
`contracts/package.json`, or through nami's updater (`mise run typespec:check`,
`mise run typespec:update`; `contracts/README.md` describes it, `contracts/typespec-packages.json`
is its policy). The updater does three things a Renovate pull request does not: it writes the exact
compiler version into the two workspace packages (`contracts/agent-control/package.json`,
`contracts/emitters/nami-lint/package.json`), it rewrites `contracts/typespec-api-reference.json`,
and it checks that the generated files stay the same, rolling everything back when they would not.
A release that changes generated output therefore cannot be applied by the updater alone.

When `bun run compile` fails on the new version, or its output changes:

1. Place the failure with "Which stage failed" in [nami-contract.md](nami-contract.md).
2. Run this skill's probes with the new release, from `plugins/ancplua/skills/nami-typespec` in a
   checkout of `ANcpLua/claude-skills`:
   `python3 scripts/verify.py --typespec <version> --nami <the nami branch>`.
   For a release npm already calls `latest`, the issue shows the same result without `--nami`.
   A probe that fails names a statement in the references that no longer holds; the "In nami" line
   beside it names the code that relied on it. `--only <text> --keep` reruns one probe and keeps
   its folder.
3. No probe fails and nami still does: the cause is behaviour this skill has no probe for. Read the
   release notes (the `typespec-stable@<version>` release of `microsoft/typespec` on GitHub;
   `docs/typespec.md` links the website's notes) and the installed package: the JavaScript API is
   typed under `contracts/node_modules/@typespec/compiler/dist`, the language's own declarations are
   `.tsp` files under `lib/` beside it. Add a probe for what you learn.
4. Fix nami on the upgrade branch: exact versions in `contracts/package.json` and the compiler
   version in the two workspace packages, `bun install`, then the loop of the skill. A changed
   generated file is a change of the contract to review and commit, not noise.
5. Once the regenerated files are on disk, `mise run typespec:update` can write
   `contracts/typespec-api-reference.json`, because its parity check then passes (read from
   `eng/scripts/update_typespec.py` on 2026-12-14, not run). `mise run typespec:check` says
   whether anything is left.
6. Bring nami's own guide along: `docs/typespec.md` records what each release changed for nami and
   the status of the experimental flags.

nami also pins `@typespec/versioning`, which has its own version line; this skill has no probe for it.

## In this skill

The daily job (`scripts/typespec_watch.py` in `ANcpLua/claude-skills`) compares the version this
skill was checked with, the one nami pins and npm's `latest`, and does one of three things:

- **npm has a newer release, nami has not taken it.** The issue is a preview: which probes the
  release changes. The run stays green, since nothing can be done to the skill before nami moves.
- **nami has moved and every probe passes on its version.** The job makes the three mechanical edits
  (the versions in `scripts/package.json`, the lockfile, the version in `SKILL.md`), verifies again and
  pushes the branch `typespec/<version>`. The issue links the pull request to open. Opening it by
  hand is deliberate: a pull request opened with the job's own token would not start the Verify
  workflow.
- **nami has moved and a probe fails.** The issue lists the failures, and the work is by hand:
  1. For each failing probe, correct the statement and the probe together. Add a probe for each
     new behaviour nami starts to rely on.
  2. Raise the versions in `scripts/package.json`, run `bun install` in `scripts/` for the lockfile,
     and change the version in `SKILL.md` under "What to trust".
  3. `python3 scripts/verify.py --nami <nami checkout>` has to pass, then open a pull request.

After the pull request merges, the copy in Gemini Web is replaced by hand (the Mac skill
`gemini-web-skill-sync`); that is the issue's last step, and whoever does it closes the issue.

Order: nami's upgrade merges first. The CI of `ANcpLua/claude-skills` compares this skill with
nami's default branch, so a pull request that raises the skill's pin stays red until nami pins the
same version. The same comparison runs every Monday and fails when nami pins another version than
the skill, or when a nami path, task or script named here is gone.

Where the scripts are absent, as in a Gemini Web bundle, the statements stand for the version named
in `SKILL.md` and no other.
