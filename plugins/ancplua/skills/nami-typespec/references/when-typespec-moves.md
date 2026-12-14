# When TypeSpec moves

Two jobs follow a new TypeSpec release: taking it in nami, and making this skill's statements true
for it. They share one tool, the probes, and one order: nami first.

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

1. For each failing probe, correct the statement and the probe together. Add a probe for each new
   behaviour nami starts to rely on.
2. Raise the versions in `scripts/package.json`, run `bun install` in `scripts/` for the lockfile,
   and change the version in `SKILL.md` under "What to trust".
3. `python3 scripts/verify.py --nami <nami checkout>` has to pass, then open a pull request.

Order: nami's upgrade merges first. The CI of `ANcpLua/claude-skills` compares this skill with
nami's default branch, so a pull request that raises the skill's pin stays red until nami pins the
same version.

One alarm starts this without anyone remembering: that CI job runs every Monday and whenever the
skill changes, and it fails when nami pins another TypeSpec version than the one this skill was
checked with, or when a nami path, task or script named here is gone.

Where the scripts are absent, as in a Gemini Web bundle, the statements stand for the version named
in `SKILL.md` and no other.
