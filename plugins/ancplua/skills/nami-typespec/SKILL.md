---
name: nami-typespec
description: "Use when working on the TypeSpec contract of ANcpLua/nami: adding or changing a model, field, tool, storage row or enum under contracts/, editing emit-config.tsp, an emitter, a decorator or a nami-lint rule, reading a failure of bun run compile, mise run lint:tsp or contracts:verify, or raising the pinned TypeSpec version. Its TypeSpec syntax and compiler behaviour are probes compiled against the pinned release, so load it before writing .tsp there instead of recalling the language. For consuming the emitted C# unions use csharp-union-types; for .NET build warnings use debug-trace."
---

# nami-typespec

nami's wire types, storage rows and tool schemas are written once, in TypeSpec, under `contracts/`
in `ANcpLua/nami`. C#, TypeScript, OpenAPI and JSON Schema are generated from them and committed.
This skill is for changing that contract and its tooling, also for a reader who has never written
TypeSpec.

## What to trust, and how far

- **TypeSpec.** The language gains and changes syntax in minor releases, and what a model remembers
  of it is older than the release nami pins. Every statement here about the language, the compiler
  and the stock emitters therefore sits beside a probe: a code block that `scripts/verify.py`
  compiles. This skill was last checked with TypeSpec `1.19.0`. Compare that with
  `@typespec/compiler` in `contracts/package.json`. Equal: rely on the probes. nami newer: follow
  [When TypeSpec moves](#when-typespec-moves) first. For anything the probes don't cover, read the
  installed typings under `contracts/node_modules/@typespec/compiler/dist` or compile a small file,
  and don't answer from memory.
- **nami.** File names, commands and rule names here were read from nami on the date given in
  [references/nami-contract.md](references/nami-contract.md). nami's files own them:
  `contracts/package.json` (scripts, versions), `mise.toml` (tasks), `contracts/tspconfig.yaml`
  (emitters, rulesets), `docs/typespec.md` (nami's decisions about TypeSpec features). Where one
  disagrees with this skill, it is right.
- **Generated files** (`internal/nami.contracts/Nami/`, `src/nami.mcp/src/contracts/generated/`,
  `contracts/json-schema/`, `contracts/openapi/`, every `*.g.cs`) are output. Change the `.tsp` or
  the emitter and regenerate.

## The loop for every change

Run from `contracts/` unless a command says otherwise; bun runs everything, Node is not needed.

1. Write TypeSpec from [references/typespec-language.md](references/typespec-language.md), not
   from TypeScript habits. Wire models stay free of build detail: C# namespaces, output files,
   tools and projections are augments in `contracts/emit-config.tsp`.
2. `bun run lint` after each edit: compile without emitting, zero warnings, suppressions sound.
3. `bun run compile` when it is clean: regenerates everything. Read the diff of the generated
   files; it is the review of what the change means for C# and TypeScript.
4. After touching a `tsconfig.json` or an import between the TypeScript projects, delete `dist/`
   and `*.tsbuildinfo` under `contracts/` and compile again, because CI starts without them.
5. `mise run contracts:verify` from the repository root, and `./eng/build.sh Check --Configuration
   Release` when emitter output or a TypeSpec version changed.

When a step fails, [references/nami-contract.md](references/nami-contract.md) maps the message to
its stage.

## Where a change goes

- **A wire field or type**: camelCase in `.tsp`, the wire name as a literal
  `@encodedName("application/json", "snake_case")`. A 64-bit integer takes `@encode(string)` or the
  bounded `Common.JsonInteger`. A tagged union is a named union under `@discriminated` whose
  variants share fields through a spread alias, not a base model.
- **A field that is stored and read back**: three models and their projections; the reference
  walks through it under "A field from ingestion to a tool result".
- **A storage column**: `@duckDbColumn(#{ order: N })` with the next free `order`. Existing orders
  feed the storage schema hash, and nami refuses a database written under another hash.
- **An identity or a wire-name exception**: registered in
  `contracts/emitters/nami-lint/src/policy.ts`, not suppressed.
- **A decorator**: `auto dec` when it only stores its arguments, `extern dec` when JavaScript has to
  check them; option bags are `internal model`s filled with `#{ ... }` values.
- **A lint rule**: walk with `navigateProgram`, report on the declaration unless the documentation
  was written inside it, and have its test assert that the compile produced no error.

## Tripwires

- `{ a: "x" }` is a type and `#{ a: "x" }` a value; decorators take values (`expect-value`).
- `namespace X;` comes before every declaration in a file (`blockless-namespace-first`).
- `a?: T` and `a: T | null` are different contracts; there is no `undefined`.
- `model B is A` copies, `extends` inherits, `...A` spreads properties; `model Tags is string[];`
  compiles and gives C# an empty class.
- A flag in `features:` needs `kind: project`, and `compile()` called from a script reads no
  `tspconfig.yaml` unless the options come from `resolveCompilerOptions`.
- `auto dec` stores a record keyed by parameter name: renaming a parameter in `.tsp` breaks the
  emitter's lookup without a diagnostic.
- `int32` extends `int64` in the standard library; code that looks for `int64` among the base
  scalars also matches `int32`.
- `@typespec/json-schema` ignores `@encodedName`, and an `@encode(string)` default inherited from a
  base scalar comes out as a number. nami works around both; the probes say when it can stop.
- Constructs that compile cleanly and still break the generated C# are listed under "Valid TypeSpec
  the emitters cannot translate" in the reference.
- A `#suppress` for a lint rule names the rule with its library and gives a reason.

## When TypeSpec moves

A new release reaches nami through `mise run typespec:check` and `mise run typespec:update`
(`contracts/README.md` describes both). The updater installs, verifies and rolls back on any failure,
so a release that changes generated output has to be taken by hand.

Before relying on this skill for the new version, from a checkout of `ANcpLua/claude-skills` in
`plugins/ancplua/skills/nami-typespec`:

1. `python3 scripts/verify.py --typespec <version> --nami <nami checkout>` compiles every probe
   with that release and compares the names used here with nami.
2. A probe that fails marks the statement beside it. Read what changed in the release notes
   (`typespec-stable@<version>` under Releases of `microsoft/typespec` on GitHub), correct statement
   and probe together, and look at the place in nami that the statement names: a workaround there
   may have become unnecessary, or a new diagnostic may now fail nami's zero-warning compile.
3. Add a probe for each new behaviour nami starts to rely on.
4. Raise the versions in `scripts/package.json`, run `bun install` there for the lockfile, change
   the version in "What to trust" above, run `python3 scripts/verify.py`, and open a pull request.

Two alarms start this without anyone remembering: the weekly CI run of `ANcpLua/claude-skills`
fails when npm has a newer compiler than the pin, and the skill's verifier fails when nami pins
another version than the one checked. Where the scripts are absent, as in a Gemini Web bundle, the
statements stand for the version named above and no other.

## References

- [references/typespec-language.md](references/typespec-language.md): TypeSpec syntax as compiled
  examples, and the TypeScript and C# habits that fail. Read it before writing `.tsp`.
- [references/compiler-and-emitters.md](references/compiler-and-emitters.md): behaviour that
  changes between releases: configuration and feature flags, decorators, the compiler API in lint
  rules and scripts, JSON Schema and OpenAPI output. Read it before touching an emitter, a
  decorator, a lint rule or a script that calls the compiler, and when upgrading.
- [references/experimental-syntax.md](references/experimental-syntax.md): what each flagged
  syntax does (`typeref`, `union ... extends`, inline declarations, `extern fn`, type info
  provider). Read it when nami considers a flag, uses one, or a release changes the flags.
- [references/nami-contract.md](references/nami-contract.md): nami's pipeline, layout, commands,
  the path of a field through the layers, what a change touches, which stage a failure belongs to,
  lint rules and suppressions. Read it before changing the contract and when a command fails.
