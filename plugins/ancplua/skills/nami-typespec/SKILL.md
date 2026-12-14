---
name: nami-typespec
description: "Use when working on the TypeSpec contract of ANcpLua/nami: adding or changing a model, field, tool, storage row or enum under contracts/, editing emit-config.tsp, an emitter, a decorator or a nami-lint rule, reading a failure of bun run compile, mise run lint:tsp or contracts:verify, or raising the pinned TypeSpec version. Its TypeSpec syntax and compiler behaviour are probes compiled against the pinned release, so load it before writing .tsp there instead of recalling the language. For consuming the emitted C# unions use csharp-union-types; for .NET build warnings use debug-trace."
---

# nami-typespec

nami (`ANcpLua/nami`) is a debugging stack for applications: its own OpenTelemetry collector,
analysis on DuckDB and a handful of read-only MCP tools such as `traces_get`. Everything that
crosses a boundary in it is declared once, in TypeSpec, under `contracts/`: the types on the wire,
the rows in storage, the tools' inputs and results. C#, TypeScript, OpenAPI and JSON Schema are
generated from those files and kept in git. This skill is for changing that contract and its
tooling, also for a reader who has never written TypeSpec.

Words used below:

- **augment**: a statement `@@decorator(Target, ...)` that decorates a declaration from elsewhere.
  nami keeps every build-only augment in `contracts/emit-config.tsp`, so the models stay free of
  C# namespaces and file names.
- **wire root**: a type the contract's revision hash is computed from: each tool's input, result
  and error, and the targets of `@@wireRoot`.
- **projection**: a generated C# mapper from one model to another, declared by an augment, for
  example from an ingestion record to a storage row.
- **read model**: the model a tool returns, under `contracts/otel/`.

## Where a change goes

- **A wire field or type**: camelCase in `.tsp`, the wire name as a literal
  `@encodedName("application/json", "snake_case")` unless the name is one word. A 64-bit integer
  takes `@encode(string)` or the bounded `Common.JsonInteger`. A tagged union is a named union
  under `@discriminated` in which each variant carries the tag, a literal equal to the variant's
  name; fields the variants share come from a spread alias, not from a base model.
- **A field that is stored and read back**: an ingestion record, a storage row and a read model,
  plus hand-written C# that fills the record. Follow "A field from ingestion to a tool result" in
  [references/nami-contract.md](references/nami-contract.md); two of the ways to get it wrong
  compile cleanly.
- **A storage column**: `@duckDbColumn(#{ order: N, ... })` with the next free `order`. Any change
  to the sequence, names or types of a table's columns changes the storage schema hash, and nami
  refuses a database that holds rows under another hash.
- **An identity or a wire-name exception**: registered in
  `contracts/emitters/nami-lint/src/policy.ts`, not suppressed.
- **An emitter, a decorator, a lint rule or a script that calls the compiler**: read
  [references/compiler-and-emitters.md](references/compiler-and-emitters.md) first. A decorator is
  `auto dec` when it only stores its arguments and `extern dec` when JavaScript has to check them.

## The loop for every change

Run from `contracts/`; bun runs everything and Node is not needed. A fresh checkout needs
`bun install --frozen-lockfile` once.

1. Write TypeSpec from [references/typespec-language.md](references/typespec-language.md), not
   from TypeScript habits.
2. `bun run format`, then `bun run lint` after each edit: the formatter's layout, zero warnings,
   sound suppressions, and the emitters run without writing, so their errors show here.
3. `bun run compile` when it is clean: regenerates everything. Read the diff of the generated
   files; it is the review of what the change means for C# and TypeScript.
4. After touching a `tsconfig.json` or an import between the TypeScript projects, delete `dist/`
   and `*.tsbuildinfo` under `contracts/` and compile again, because CI starts without them.
5. From the repository root, `mise run contracts:verify`, then the gate CI runs,
   `./eng/build.sh Check --Configuration Release`.

When a step fails, "Which stage failed" in
[references/nami-contract.md](references/nami-contract.md) maps the message to its stage. An
error that reads `Emitter ... crashed! This is a bug` is nami's own emitter rejecting the contract;
the sentence after it says why.

## Tripwires in `.tsp`

- `{ a: "x" }` is a type and `#{ a: "x" }` a value; decorators take values (`expect-value`).
- `namespace X;` comes before every declaration in a file (`blockless-namespace-first`).
- `a?: T` and `a: T | null` are different contracts; there is no `undefined`.
- `model B is A` copies, `extends` inherits, `...A` spreads properties.
- A variant of a tagged union without its tag property compiles and cannot be told apart on the wire.
- Some constructs compile cleanly and still break the generated C#, among them `model Tags is
  string[];`, an inline anonymous model and a property named like its model. The list is "Valid
  TypeSpec the emitters cannot translate" in
  [references/nami-contract.md](references/nami-contract.md).
- A `#suppress` for a lint rule names the rule with its library and gives a reason.

## What to trust, and how far

- **TypeSpec.** The language gains and changes syntax in minor releases, and what a model remembers
  of it is older than the release nami pins. Statements here about the language, the compiler and
  the stock emitters therefore sit beside a probe: a code block that `scripts/verify.py` compiles.
  This skill was last checked with TypeSpec `1.19.0`. Compare that with `@typespec/compiler` in
  `contracts/package.json`. Equal: rely on the probes. nami newer, or a pull request raising it:
  read [references/when-typespec-moves.md](references/when-typespec-moves.md) first.
- **What the probes don't cover.** Compile it instead of recalling it: a folder outside the
  repository with a `main.tsp` and a link named `node_modules` to `contracts/node_modules`, then
  `bun --bun node_modules/@typespec/compiler/cmd/tsp.js compile main.tsp --no-emit`. The built-in
  types and decorators are `.tsp` files under `lib/` of the compiler package; its JavaScript API is
  typed under `dist/`.
- **nami.** File names, commands and rule names here were read from nami on the date given in
  [references/nami-contract.md](references/nami-contract.md). nami's files own them:
  `contracts/package.json` (scripts, versions), `mise.toml` (tasks), `contracts/tspconfig.yaml`
  (emitters, rulesets), `docs/typespec.md` (nami's decisions about TypeSpec features). Where one
  disagrees with this skill, it is right.
- **Generated files** (`internal/nami.contracts/Nami/`, `src/nami.mcp/src/contracts/generated/`,
  `contracts/json-schema/`, `contracts/openapi/`, `contracts/generated/`, every `*.g.cs`) are
  output. Change the `.tsp` or the emitter and regenerate.

## References

- [references/typespec-language.md](references/typespec-language.md): TypeSpec syntax as compiled
  examples, and the TypeScript and C# habits that fail. Read it before writing `.tsp`.
- [references/nami-contract.md](references/nami-contract.md): nami's pipeline, layout, commands,
  the path of a field through the layers, what a change touches, which stage a failure belongs to,
  lint rules and suppressions. Read it before changing the contract and when a command fails.
- [references/compiler-and-emitters.md](references/compiler-and-emitters.md): behaviour that
  changes between releases: configuration and feature flags, decorators, the compiler API in lint
  rules and scripts, JSON Schema and OpenAPI output, each with the place in nami that depends on it.
- [references/experimental-syntax.md](references/experimental-syntax.md): what each flagged
  syntax does (`typeref`, `union ... extends`, inline declarations, `extern fn`, type info
  provider). Read it when nami considers a flag, uses one, or a release changes the flags.
- [references/when-typespec-moves.md](references/when-typespec-moves.md): taking a new TypeSpec
  release in nami, by Renovate or the updater, and making this skill true for it.
