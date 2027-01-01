# The nami contract: layout, pipeline and what a change touches

Read from `ANcpLua/nami` at commit `71ed3d9` on 2026-12-14, with the formatting check of `6edb8c8`
added the same day; the pipeline, the tool schemas and the storage tables again at `fed256f2` on
2027-01-01. nami changes more often than this file,
so each topic names the file in nami that owns it; where that file and this one disagree, the file
is right and this one needs a pull request. `scripts/verify.py --nami <checkout>` checks that every
path, mise task and package script named here still exists; it cannot check what a sentence says
about them. Paths are from the repository root.

## Contents

- [Pipeline](#pipeline)
- [Layout of the contract](#layout-of-the-contract)
- [Commands and what each proves](#commands-and-what-each-proves)
- [A field from ingestion to a tool result](#a-field-from-ingestion-to-a-tool-result)
- [What a change touches](#what-a-change-touches)
- [Which stage failed](#which-stage-failed)
- [Lint rules and suppressions](#lint-rules-and-suppressions)
- [What the C# emitter makes of unions and enums](#what-the-c-emitter-makes-of-unions-and-enums)
- [Valid TypeSpec the emitters cannot translate](#valid-typespec-the-emitters-cannot-translate)
- [The two hashes](#the-two-hashes)

## Pipeline

```text
contracts/*.tsp + contracts/emit-config.tsp
   └─ tsp compile main.tsp ─┬─ emitters/csharp   → internal/nami.contracts/Nami/, *.g.cs in the consumers, contracts/generated/
                            ├─ emitters/ts-types → src/nami.mcp/src/contracts/generated/
                            └─ @typespec/openapi3 → contracts/openapi/nami.openapi.json
   └─ scripts/emit-schemas.mjs           OpenAPI → the published tool schemas and the C# validator bundle
   └─ scripts/emit-contract-revision.mjs wire schemas → revision hash, manifest and tool contracts
```

`bun run compile` in `contracts/` runs these stages in order; the script line in
`contracts/package.json` is the owner:

| Stage | What it does |
| --- | --- |
| `bun run format:check` | fails on a `.tsp` file the formatter would change |
| `tsc -b` | builds the emitters and the lint library in project-reference order |
| `bun test` | unit tests of `contracts/scripts/lib/` and the lint rules; the rule tests load the built `dist/`, so they test the last build |
| `contracts/scripts/check-suppressions.mjs` | compiles with the full ruleset, runs every emitter against a host that discards the output, and judges every `#suppress` |
| `contracts/scripts/clean-generated.mjs` | deletes all generated output it owns |
| `tsp compile main.tsp --warn-as-error` | the three emitters of `contracts/tspconfig.yaml` |
| `contracts/scripts/emit-schemas.mjs` | writes the tool schemas under `contracts/json-schema/` and the validator bundle, both from the OpenAPI document; `@typespec/json-schema` and its `@jsonSchema` are gone since 2027-01-01 |
| `contracts/scripts/emit-contract-revision.mjs` | writes the revision hash and the TypeScript manifest |

All generated output is in git, and the next compile overwrites a hand edit, so a change goes into
the `.tsp` or the emitter.

## Layout of the contract

| Where | What lives there |
| --- | --- |
| `contracts/main.tsp` | imports everything; the compile entry point |
| `contracts/emit-config.tsp` | every build-only augment: C# namespaces and output files, tools, wire roots, projections. Wire definitions stay free of them. |
| `contracts/common/` | shared scalars (identifiers, time, counts), `AttributeValue`, tool envelope and error |
| `contracts/otel/` | the span with its resource and enums, which `traces_get` returns |
| `contracts/models/` | tools and what they return (`tools.tsp`, `sessions.tsp`), the private engine protocol, metrics, ingestion records, storage rows, configuration |
| `contracts/api/routes.tsp` | the HTTP surface, which is one health route |
| `contracts/emitters/csharp/`, `contracts/emitters/ts-types/` | the two in-repo emitters; decorators and their option models are declared in each `lib/main.tsp` |
| `contracts/emitters/nami-lint/` | the lint library; names and exceptions in `contracts/emitters/nami-lint/src/policy.ts` |
| `contracts/scripts/` | the post-processing and checking scripts |
| `contracts/generated/` | manifests the emitters write for the scripts; generated, in git |
| `docs/typespec.md` | nami's own TypeSpec guide: status of each experimental flag in nami, what the current release changed for nami, the emitter hazards, a recipe for a scratch compile |
| `contracts/README.md` | package maintenance (the updater) and contract lint |

## Commands and what each proves

A fresh checkout needs `bun install --frozen-lockfile` in `contracts/` once. `contracts/bunfig.toml`
makes bun run the Node launchers, so `tsp` needs no Node. Scripts under `eng/` take one
repository-wide lock; a second caller gets `VERIFICATION BUSY` and exit 2.

| Command | Proves |
| --- | --- |
| `bun run lint` in `contracts/` (`mise run lint:tsp`) | every `.tsp` is in the formatter's layout, the contract compiles with zero warnings and the suppressions are sound. It writes nothing, yet its suppression check runs the emitters, so an emitter error already shows here. |
| `bun run compile` in `contracts/` | everything in [Pipeline](#pipeline); rewrites the generated files |
| `mise run contracts:verify` | the generated files on disk are what the contract produces: it generates twice, compares, and restores the files it found. `./eng/build.sh Contracts` is the variant that keeps the new output. |
| `bun run test:lint` in `contracts/` | the lint rules' tests |
| `bun run lint:suppressions` in `contracts/` | lists every suppression with its state; `bun scripts/check-suppressions.mjs --fix` deletes the unused ones |
| read `contracts/json-schema/<tool>.input.json` or `<tool>.result.json` | what the contract computed for a property: wire name, type, bounds and whether it is required |
| `./eng/build.sh Check --Configuration Release` | the whole gate on this machine: contracts, the .NET build, warnings, the native publish and the tests. GitHub runs the same steps in parallel jobs for a pull request, so it is needed here only for what macOS alone shows |

`bun run format` puts every `.tsp` under `contracts/` into the layout `tsp format` gives it. Run it
before `bun run lint`: lint and compile fail on a file the formatter would change.

## A field from ingestion to a tool result

A new field on a stored span, from the outside in:

1. **Ingestion**: `SpanIngestionRecord` in `contracts/models/ingestion-records.tsp` (resource and
   scope fields: `contracts/models/ingestion-context.tsp`), and the hand-written C# that fills the
   record, `src/nami.collector.ingestion/OtlpConverter.cs`. A field with a default compiles and
   tests green without that line, and every row then stores the default.
2. **Storage row**: `SpanStorageRow` in `contracts/models/storage-rows.tsp`, written like its
   neighbours (`name?: T | null`) under `@duckDbColumn(#{ order: N, ... })` with the next free
   `order`. The options are the properties of `ColumnOptions` in
   `contracts/emitters/csharp/lib/main.tsp`.
3. **Read model**: `Span` in `contracts/otel/span.tsp`: camelCase, a snake_case
   `@encodedName("application/json", "...")` unless the name is one word, and the scalar its
   neighbours use.
4. **Tool results**: nothing. The `Projected*` models in `contracts/models/tools.tsp` spread
   `OptionalProperties` of their read model and follow it.

The projections between these models are declared in `contracts/emit-config.tsp`
(`@@modelProjection`). For each property of the target model the emitter looks for an input by name:
a computed model (the third argument), a projection model (the fourth), a `@@projectionSource`
augment, then the source property of the same name. A value whose type has no implicit C#
conversion (the scalar map is in `contracts/emitters/csharp/src/type-map.ts`) needs a property on a
computed model, which hand-written C# fills.

What is caught and what is not:

- A property on a target without an input throws `<Source> -> <Target> has no input for <property>`.
  So a storage column without its ingestion field fails, and so does a read-model field without its
  column. Adding the three in the order above keeps `bun run lint` green between the steps.
- The other direction is silent: a field that exists only on the ingestion record is dropped, and
  a column the read model lacks is stored and never returned.
- A new column changes the storage schema, see [What a change touches](#what-a-change-touches).
- A changed tool schema fails the end-to-end fixture
  `tests/Nami.EndToEndTests/Fixtures/tools-list.json`; the failing test writes a
  `tools-list.actual.json`, and after reading the difference that file replaces the fixture.

## What a change touches

Read the diff of the generated files after `bun run compile`; these are the effects it does not show.

| You change | Also moves |
| --- | --- |
| a wire type reachable from a `@@tool` or `@@wireRoot` | the published schemas, the OpenAPI document, the contract revision and the generated TypeScript for the MCP server; for a tool's schema also the fixture named above |
| the definition of a storage table: a column added, removed, retyped, renamed or moved in the sequence, a key, a default, an index | the generated insert code and the storage schema hash. A database that holds rows under another hash is refused at start (`NamiSchemaMismatchException`, "Use a new database"); nami has no migration. Closing a gap in the `order` numbers without changing the sequence changes no generated C#; the code fix `nami-renumber-column-orders` does exactly that. A `derived` table has a hash of its own and is dropped and created empty instead; since 2027-01-01 nami has no such table, and no code that rebuilds one. A `hosted` table is in neither hash and is refused on any difference, also when it is empty (read in the code on 2027-01-01). |
| `EngineCommand` or `contracts/models/engine.tsp` | the hand-written switches in `src/nami/Hosting/EngineProtocol.cs` (project commands in `HostedTurn.cs` beside it) and the Lean proofs under `eng/proofs/`, which cite `engine.tsp` by name or text. The proofs also hash members of files they model, `src/nami.mcp/src/engine.ts` among them: after an edit there the `proofs` job fails until `eng/proofs/anchor/cited.json` is brought along |
| a tool's input or result model | `src/nami/Tools/ToolDispatcher.cs`, `src/nami/Tools/ReadTools.cs`, the MCP server, and the tool description, which is the input model's doc text with one fixed sentence that `src/nami.mcp/src/server.ts` adds to each (so leave it out of the doc text). `ToolDescriptionTests` says what a description may not hold, such as another tool's name |
| a parameter name of an `auto dec` | the key the emitter reads the stored record by (see [compiler-and-emitters.md](compiler-and-emitters.md)) |
| a new decorator that makes a declaration an emitter root | `ROOT_DECORATORS` in `contracts/emitters/nami-lint/src/policy.ts`, or `unreachable-declaration` fires |
| `Version.props` | `manifest.ts` carries the product version, so `contracts:verify` reports generation required |

## Which stage failed

| The message | Stage and fix |
| --- | --- |
| `<n> need format` | a `.tsp` file is not in the formatter's layout; `bun run format` in `contracts/` |
| `TS2307` on CI, green locally | a `tsconfig.json` lacks a project reference that stale build output hid; add it, delete `dist/` and `*.tsbuildinfo` under `contracts/`, compile |
| `<feature>-disabled`, `config-project-only-option`, `invalid-ref`, `expect-value` and other bare codes | the TypeSpec compiler; the probes in [typespec-language.md](typespec-language.md) and [compiler-and-emitters.md](compiler-and-emitters.md) show each |
| `@ancplua/typespec-nami-lint/<rule>` | a lint rule; the rule's file under `contracts/emitters/nami-lint/src/rules/` holds its message and reason |
| `Emitter "@ancplua/typespec-emit-csharp" crashed! This is a bug.` | nami's own emitter threw. The sentence after it is the finding, not a compiler bug: the next four rows |
| `has no input for <property>`, `has unused row inputs` | a projection: a target property without a source, or a computed property nothing reads; see the walk-through above |
| `String encoding needs a converter for <type>` | `@encode(string)` on something other than a 64-bit integer |
| `Enum <name> mixes number and string JSON values` | an enum whose members would serialize two ways |
| `ANcpLua-EMIT-001` or `ANcpLua-TSTY-001: unmapped type` | an emitter met a type it has no mapping for |
| `numeric 64-bit values need explicit safe-integer bounds` | `contracts/scripts/emit-schemas.mjs`: a bare `int64` or `uint64` on a wire type; add `@encode(string)` or use `Common.JsonInteger` |
| `C# contract validator does not implement '<keyword>'` | the schema uses a keyword outside the allowlist of `contracts/scripts/emit-schemas.mjs`; express the constraint portably |
| `Wire schema missing for <name>` | `contracts/scripts/emit-schemas.mjs`: a tool's models are not named `<Operation>Input` and `<Operation>Result` in `Nami.Api.Contracts.Tools`; the script cuts five letters off the input model's name, so it reports `ChangesRecentQuestion` as `ChangesRecentQueInput` |
| `Not an owned generated source`, `Generated marker missing` | `contracts/scripts/clean-generated.mjs`: a `@@csharpOutput` file outside a `Generated` folder or without the generated header |
| `VERIFICATION BUSY` | another session holds the repository lock; wait and run again |

## Lint rules and suppressions

`contracts/tspconfig.yaml` enables the rulesets; `contracts/emitters/nami-lint/src/index.ts` defines
them. On 2026-12-14 the library had the rulesets `all`, `wire` and `storage`:

- `wire`: `wire-name-snake-case`, `http-param-snake-case`, `identity-binding`,
  `identity-edge-typed`, `confusable-identity-documented`, `wire-root-twin`, `duplicate-wire-name`,
  `duplicate-member-value`
- `storage`: `storage-column-order`, `storage-index-redundant`, `storage-index-composite`,
  `storage-index-budget`
- in `all` only: `unreachable-declaration`, `duplicate-model-shape`, `suppression-reason`

One ruleset alone: `bun run tsp compile main.tsp --no-emit --linter-ruleset @ancplua/typespec-nami-lint/storage`.

An identity is a scalar that names one kind of thing (`TraceId`, `SpanId`, `SessionId`, `UserId`);
the identity rules check that a property with such a name uses the scalar. A property that carries
an identity under another name is registered in `IDENTITIES` in `policy.ts`, and a wire name that
has to break snake_case in `WIRE_NAME_EXCEPTIONS`, instead of a suppression. Where a suppression is
right, it names the rule with its library and gives a reason:

```typespec
#suppress "@ancplua/typespec-nami-lint/unreachable-declaration" "kept for the next ingestion format"
```

The suppression check refuses a directive that is unused, that names a rule the config has switched
off, that has no reason, or that suppresses `suppression-reason` itself.

## What the C# emitter makes of unions and enums

Read from `contracts/emitters/csharp/src/` (`emitter.ts`, `mixed-union.ts`, `type-map.ts`) on
2026-12-14; the two mixed-union rows were also compiled through the emitter that day.

| TypeSpec | C# |
| --- | --- |
| named union under `@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })` | `public readonly union` with a streaming JSON converter; the form for tagged wire unions |
| `alias Fields = { ... };` spread into each variant | no base type; each variant owns the fields. nami shares fields between variants this way, since a C# union needs no base class. Variants that share nothing but the tag need no alias. |
| named union in the shape of `AttributeValue`: `null`, `string`, `boolean`, an array of itself and a tagged union | `public closed class` with sealed leaves |
| union of literals only (`"traces" \| "metrics"`) | `string`, `bool` or `double` |
| any other union that mixes primitives with a model, named or inline: a `float64` variant beside the tagged union, or a model without a tag | `object`, without a diagnostic; avoid |
| `@slotValue union` | a struct with overlapping storage, for ingestion values that should not box |

An enum member goes on the wire under its `@encodedName` for `application/json` when it has one,
else under its value or name. All members of one enum serialize the same way, as strings or as
numbers; a mix makes the emitter throw.

## Valid TypeSpec the emitters cannot translate

These compile without a TypeSpec diagnostic, as the probe shows, and still break or degrade nami's
generated code. `docs/typespec.md` owns the list with the reasons; the short form:

- a property whose PascalCase name equals its model's name (`model Status { status: string; }`)
  is `CS0542` in C#
- a property of type `never`, an inline anonymous model, a `model Tags is string[];`
- a bare 64-bit integer on a wire type, `@encode(string)` on anything but a 64-bit integer
- a model in a namespace without `@@csharpNamespace` is skipped silently and references to it dangle
- a backticked name that is not a C# identifier; keep camelCase and put the wire name in `@encodedName`
- a variant of a tagged union that lacks the tag property

<!-- probe: emitter-hazards-compile-clean | expect: ok -->
```typespec
namespace Demo;

model Status { status: string; }
model Gone { removed: never; }
model Inline { detail: { code: string; }; }
model Tags is string[];
model Other { id: string; }
model Odd { `content-type`: string; bare: int64; mixed: string | float64 | Other; }
```

## The two hashes

- **Contract revision** (`contracts/scripts/emit-contract-revision.mjs`): a SHA-256 over the
  normalized schemas of every wire root, which are the `@@wireRoot` targets and each tool's input,
  result and error. Documentation, examples, titles and key order do not move it; names, defaults,
  bounds, patterns and required lists do.
- **Storage schema hash**: computed from the generated table definitions with their indexes and
  sequences, so from everything they say about a column, and not from the `order` numbers themselves. See
  [What a change touches](#what-a-change-touches).

A `@pattern` on a wire scalar runs in JavaScript and in .NET, and some validators accept only
patterns without lookaround. The comment on `IsoDuration` in `contracts/common/types.tsp` and
`internal/nami.contracts/ContractPattern.cs` show the form nami uses and how the end anchor is
translated.
