# The nami contract: layout, pipeline and what a change touches

Read from `ANcpLua/nami` at commit `71ed3d9` on 2026-12-14. nami changes more often than this file,
so each topic names the file in nami that owns it; where that file and this one disagree, the file
is right and this one needs a pull request. `scripts/verify.py --nami <checkout>` checks that every
path, mise task and package script named here still exists. Paths are from the repository root.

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
   └─ tsp compile main.tsp ─┬─ emitters/csharp   → internal/nami.contracts/Nami/ and *.g.cs in the consumers
                            ├─ emitters/ts-types → src/nami.mcp/src/contracts/generated/
                            ├─ @typespec/openapi3 → contracts/openapi/nami.openapi.json
                            └─ @typespec/json-schema → contracts/json-schema/raw/
   └─ scripts/emit-schemas.mjs           OpenAPI → the published tool schemas and the C# validator bundle
   └─ scripts/emit-contract-revision.mjs wire schemas → revision hash, manifest and tool contracts
```

`bun run compile` in `contracts/` runs these stages in order; the script line in
`contracts/package.json` is the owner:

| Stage | What it does | A failure looks like |
| --- | --- | --- |
| `tsc -b` | builds the emitters, the lint library and agent-control in project-reference order | `TS....` |
| `bun test` | unit tests of `contracts/scripts/lib/` and the lint rules | a failing test name |
| `contracts/scripts/check-suppressions.mjs` | compiles with the full ruleset and inspects every `#suppress` | exit 1 for a refused directive, exit 2 when the check itself could not run |
| `contracts/scripts/clean-generated.mjs` | deletes all generated output it owns | `Not an owned generated source`, `Generated marker missing` |
| `tsp compile main.tsp --warn-as-error` | the four emitters of `contracts/tspconfig.yaml` | a TypeSpec code, a lint rule code, `ANcpLua-EMIT-001`, `ANcpLua-TSTY-001`, or a thrown emitter error |
| `contracts/scripts/emit-schemas.mjs` | writes the tool schemas under `contracts/json-schema/` and the validator bundle | a sentence such as `numeric 64-bit values need explicit safe-integer bounds` |
| `contracts/scripts/emit-contract-revision.mjs` | writes the revision hash and the TypeScript manifest | — |

All generated output is committed, and the next compile overwrites a hand edit, so a change goes
into the `.tsp` or the emitter. Ignored build output (`dist/` and `*.tsbuildinfo` under `contracts/`)
hides a missing project reference: after a change to a
`tsconfig.json` or an import between the TypeScript projects, delete it and compile again, as CI does
on a clean checkout.

## Layout of the contract

| Where | What lives there |
| --- | --- |
| `contracts/main.tsp` | imports everything; the compile entry point |
| `contracts/emit-config.tsp` | every build-only augment: C# namespaces and output files, tools, wire roots, projections. Wire definitions stay free of them. |
| `contracts/common/` | shared scalars (identifiers, time, counts), `AttributeValue`, tool envelope and error |
| `contracts/otel/` | the read models: spans, traces, logs, resource |
| `contracts/models/` | tools and their `Projected*` results, the private engine protocol, metrics, ingestion records, storage rows, configuration |
| `contracts/api/routes.tsp` | the HTTP surface, which is one health route |
| `contracts/emitters/csharp/`, `contracts/emitters/ts-types/` | the two in-repo emitters; decorators are declared in each `lib/main.tsp` |
| `contracts/emitters/nami-lint/` | the lint library; names and exceptions in `contracts/emitters/nami-lint/src/policy.ts` |
| `contracts/agent-control/` | the type info provider and the code-fix planner behind `mise agent` |
| `contracts/scripts/` | the post-processing and checking scripts |
| `docs/typespec.md` | nami's own TypeSpec guide: status of each experimental flag in nami, what the current release changed for nami, the emitter hazards |
| `contracts/README.md` | package maintenance (the updater) and contract lint |

## Commands and what each proves

`contracts/bunfig.toml` makes bun run the Node launchers, so `tsp` needs no Node. Scripts under
`eng/` take one repository-wide lock; a second caller gets `VERIFICATION BUSY` and exit 2.

| Command | Proves |
| --- | --- |
| `bun run lint` in `contracts/` (`mise run lint:tsp`) | the contract compiles without emitting, zero warnings, suppressions are sound |
| `bun run compile` in `contracts/` | everything in [Pipeline](#pipeline); rewrites the generated files |
| `mise run contracts:verify` | the committed generated files are what the contract produces: it generates twice, compares, and restores the old files. Exit 0 current, 1 generation required, 3 not deterministic, 2 failed or stale. `./eng/build.sh Contracts` is the variant that keeps the new output. |
| `bun run test:lint`, `bun run format` in `contracts/` | the lint rules' tests; formatting of every `.tsp` |
| `bun run lint:suppressions` in `contracts/` | lists every suppression with its state; `bun scripts/check-suppressions.mjs --fix` deletes the unused ones |
| `mise agent -- prepare`, then `mise agent -- type-info <Namespace.Model.property>` | what the contract computes for one property, such as its wire name; answers for model properties under `Nami.Api.Contracts` only |
| `mise agent -- codefixes`, `mise agent -- tsp-plan <entry> <code> <fix>` | lists and plans lint code fixes. On 2026-12-14 the planner accepted one pair only: `@ancplua/typespec-nami-lint/wire-name-snake-case` with `nami-add-wire-name` (`contracts/agent-control/src/query.ts`). |
| `./eng/build.sh Check --Configuration Release` | the full repository gate; run it when emitter output or a TypeSpec pin changed |

## A field from ingestion to a tool result

Adding a field to a stored span touches three models; the generated mappers fail loudly when one
is forgotten.

1. **Ingestion**: `SpanIngestionRecord` in `contracts/models/ingestion-records.tsp` (resource and
   scope fields: `contracts/models/ingestion-context.tsp`).
2. **Storage row**: `SpanStorageRow` in `contracts/models/storage-rows.tsp`, with
   `@duckDbColumn(#{ order: N, ... })` using the next free `order`. Its value is looked up by name:
   a computed value in `contracts/models/storage-runtime.tsp`, a `@@projectionSource` augment, then
   the ingestion property of the same name. No source: the emit throws `has no input for <property>`.
3. **Read model**: `Span` in `contracts/otel/span.tsp`, camelCase with a snake_case
   `@encodedName("application/json", "...")`. `@@modelProjection` in `contracts/emit-config.tsp`
   assigns same-named properties; another name needs `@@projectionSource`, a type without an
   implicit C# conversion needs a property on the `*ApiValues` model in
   `contracts/models/tool-runtime.tsp` that hand-written C# fills.
4. **Tool results**: nothing. The `Projected*` models in `contracts/models/tools.tsp` spread
   `OptionalProperties` of their read model and follow it.

## What a change touches

| You change | Also moves |
| --- | --- |
| a wire type reachable from a `@@tool` or `@@wireRoot` | the published schemas, the contract revision hash, `manifest.ts` and `tool-contracts.ts` for the MCP server |
| `order`, type or name of a storage column | the generated insert code and the storage schema hash. A database that holds rows under another hash is refused at start (`NamiSchemaMismatchException`); nami has no migration, so renumbering is not a cleanup. |
| `EngineCommand` or `contracts/models/engine.tsp` | hand-written switches in `src/nami/Hosting/EngineProtocol.cs` and `src/nami.mcp/src/engine.ts`, and the Lean proofs under `eng/proofs/`, which cite `engine.tsp` by text and line |
| a tool's input or result model | `src/nami/Tools/ToolDispatcher.cs`, `src/nami/Tools/ReadTools.cs`, the MCP server, and the tool description, which is the input model's doc text |
| a parameter name of an `auto dec` | the key the emitter reads the stored record by (see [compiler-and-emitters.md](compiler-and-emitters.md)) |
| a new decorator that makes a declaration an emitter root | `ROOT_DECORATORS` in `contracts/emitters/nami-lint/src/policy.ts`, or `unreachable-declaration` fires |
| `Version.props` | `manifest.ts` carries the product version, so `contracts:verify` reports generation required |

## Which stage failed

| The message | Stage and fix |
| --- | --- |
| `TS2307` on CI, green locally | a `tsconfig.json` lacks a project reference that stale `dist/` hid; add it, delete `dist/` and `*.tsbuildinfo`, compile |
| `<feature>-disabled`, `config-project-only-option`, `invalid-ref`, `expect-value` and other bare codes | the TypeSpec compiler; the probes in [typespec-language.md](typespec-language.md) and [compiler-and-emitters.md](compiler-and-emitters.md) show each |
| `@ancplua/typespec-nami-lint/<rule>` | a lint rule; the rule's file under `contracts/emitters/nami-lint/src/rules/` holds its message and reason |
| `ANcpLua-EMIT-001` or `ANcpLua-TSTY-001: unmapped type` | an emitter met a type it has no mapping for |
| `String encoding needs a converter for <type>` | `@encode(string)` on something other than a 64-bit integer; thrown by the C# emitter |
| `Enum <name> mixes number and string JSON values` | an enum whose members would serialize two ways; thrown by the C# emitter |
| `numeric 64-bit values need explicit safe-integer bounds` | a bare `int64` or `uint64` on a wire type; add `@encode(string)` or use `Common.JsonInteger` |
| `C# contract validator does not implement '<keyword>'` | the schema uses a keyword outside the allowlist of `contracts/scripts/emit-schemas.mjs`; express the constraint portably |
| `JSON-Schema emitter did not export <name>.schema.json` | a tool's models are not named `<Operation>Input` and `<Operation>Result` in `Nami.Api.Contracts.Tools` with `@jsonSchema` |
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

A wire name that has to break snake_case is registered in `WIRE_NAME_EXCEPTIONS` in `policy.ts`, and
a property that carries an identity under another name in `IDENTITIES`, instead of a suppression.
Where a suppression is right, it names the rule with its library and gives a reason:

```typespec
#suppress "@ancplua/typespec-nami-lint/unreachable-declaration" "kept for the next ingestion format"
```

The suppression check refuses a directive that is unused, that names a rule the config has switched
off, that has no reason, or that suppresses `suppression-reason` itself.

## What the C# emitter makes of unions and enums

Read from `contracts/emitters/csharp/src/` (`emitter.ts`, `mixed-union.ts`, `type-map.ts`) on
2026-12-14, not compiled for this file.

| TypeSpec | C# |
| --- | --- |
| named union under `@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })` | `public readonly union` with a streaming JSON converter; the form for tagged wire unions |
| `alias Fields = { ... };` spread into each variant | no base type; each variant owns the fields. nami shares envelope fields this way, since a C# union needs no base class. |
| named union of primitives, an array and exactly one tagged object | `public closed class` with sealed leaves (`AttributeValue`) |
| union of literals only (`"traces" \| "metrics"`) | `string`, `bool` or `double` |
| inline union mixing primitives and a model (`x: string \| float64 \| Other`) | `object`, without a diagnostic; avoid |
| `@slotValue union` | a struct with overlapping storage for ingestion values that must not box |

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
- **Storage schema hash**: derived from the generated table definitions, so from the `order` and
  type of every storage column. See [What a change touches](#what-a-change-touches).

A `@pattern` on a wire scalar runs in JavaScript and in .NET, and some validators accept only
patterns without lookaround. The comment on `IsoDuration` in `contracts/common/types.tsp` and
`internal/nami.contracts/ContractPattern.cs` show the form nami uses and how the end anchor is
translated.
