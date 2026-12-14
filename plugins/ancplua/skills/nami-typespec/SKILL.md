---
name: nami-typespec
description: "Use when authoring, changing, linting, compiling, debugging, or upgrading TypeSpec 1.19+ contracts, emitters, decorators, or lint rules in ANcpLua/nami (contracts/, .tsp, tspconfig.yaml, emit-config.tsp, emitters/csharp, emitters/ts-types, emitters/nami-lint, agent-control, emit-schemas.mjs, exact-schema.ts, mise run lint:tsp, contracts:verify, typespec:check, typespec:update, mise agent -- type-info or codefixes). Covers wire snake_case @encodedName, 64-bit @encode(string), @discriminated C# 15 unions, @slotValue CUnion structs, DuckDB 2.0 storage rows, TS 7.1 tsc -b project references, auto dec, internal model, DocData.sourceTarget, 9 emitter hazards, and TypeSpec 1.19 experimental flags (typeref, union-extends, declaration-expressions). For consuming emitted C# 15 unions or closed classes use csharp-15 and csharp-union-types; for .NET build or warning diagnosis use debug-trace; for editing agent docs or skills use editing-instructions."
---

# nami-typespec

Verified **2026-12-14** against `ANcpLua/nami` (`71ed3d9`): `@typespec/{compiler,http,json-schema,openapi,openapi3}` `1.19.0`, `@typespec/versioning` `0.89.0`, TypeScript `7.1.0-beta` (`ES2026`/`NodeNext`, `tsc -b`), Bun `1.4.5`, `.NET SDK 11.0.101` (`global.json` `rollForward: patch`), `DuckDB.NET.Data.Full 2.0.1`, and `ANcpLua/typespec@playground/neon` (`afa440114`).

Model training predates TypeSpec `1.13`. Verify unfamiliar compiler APIs against `contracts/node_modules/@typespec/compiler/dist/**/*.d.ts` or `contracts/typespec-api-reference.json` instead of recalling them.

Paths below are relative to `contracts/` unless prefixed with `internal/`, `src/`, `docs/`, or `eng/`.

## Runtime and validation loop

`node` is absent from `PATH` in local Mac agent shells (checked 2026-12-14). Run contract scripts with `bun`; outside `contracts/` (such as scratch probes), invoke `bun --bun node_modules/@typespec/compiler/cmd/tsp.js ...`.

| Goal | Command |
| --- | --- |
| Fast lint gate (`--no-emit --warn-as-error` + suppressions) | `cd contracts && bun run lint` (or `mise run lint:tsp`) |
| Full build, tests, suppressions, codegen, and schema regen | `cd contracts && bun run compile` |
| CI contract parity gate | `mise run contracts:verify` |
| Lint unit tests / format `.tsp` | `cd contracts && bun run test:lint` / `bun run format` |
| Focused ruleset (`wire` or `storage`) | `cd contracts && bun run tsp compile main.tsp --no-emit --linter-ruleset @ancplua/typespec-nami-lint/storage` |
| List or prune unused `#suppress` directives | `cd contracts && bun run lint:suppressions` / `bun scripts/check-suppressions.mjs --fix` |
| Query computed property wire metadata (`$provideTypeInfo`) | `mise agent -- prepare` (once), then `mise agent -- type-info Nami.Api.Contracts.Common.ToolReadInput.maxBytes` |
| Inspect / plan lint code fixes | `mise agent -- codefixes` / `mise agent -- tsp-plan <ENTRY> <CODE> <FIX_ID>` |
| Check or apply pinned `@typespec/*` upgrades | `mise run typespec:check` / `mise run typespec:update` (`eng/typespec.sh`) |

Run this verification loop after contract or emitter edits:

1. Edit `.tsp` sources, `emit-config.tsp`, or emitter/lint `.ts` sources (regenerate `internal/nami.contracts/`, `src/nami.mcp/src/contracts/generated/`, `json-schema/`, and `openapi/` via `bun run compile` rather than hand-editing them).
2. Run `cd contracts && bun run compile` (zero warnings; `0` suppressions on `main` as of `2026-12-14`).
3. After editing any `tsconfig.json` or cross-emitter import, remove all `dist/` and `*.tsbuildinfo` folders under `contracts/` and re-run `bun run compile` to verify clean-checkout `tsc -b` project-reference ordering.
4. Run `mise run contracts:verify` (or `heavy ./eng/build.sh Check --Configuration Release` when C# emitter output or TypeSpec pins changed).

## Workflows

### 1. Add or edit wire contracts and MCP tools

- Keep wire models (`common/`, `models/`, `otel/`, `api/`) language-independent; put build-only augments (`@@csharpNamespace`, `@@csharpOutput`, `@@tool`, `@@wireRoot`, `@@*Projection`) in `emit-config.tsp`.
- Write `camelCase` identifiers in `.tsp` and literal `snake_case` `@encodedName("application/json", "...")` under `Nami.Api.Contracts` (prefer literal wire keys over experimental `extern fn` casing, which duplicates the property name as an unchecked string and reduces greppability). Register true semantic overrides in `emitters/nami-lint/src/policy.ts` (`WIRE_NAME_EXCEPTIONS`) instead of suppressing `wire-name-snake-case`.
- Reuse `Nami.Api.Contracts.Common` identity scalars (`TraceId`, `SpanId`, `SessionId`, `UserId`) for reserved names and register new edge properties in `policy.ts` (`IDENTITIES.edges`). Confusable scalars outside `Common` (such as `RunnerSessionId`) state their relation to the shared identity in their own doc comment (`confusable-identity-documented`).
- Pair 64-bit wire integers (`int64`/`uint64`) with `@encode(string)` (`UnixNanos`, `DurationNs`) or use `Common.JsonInteger` (`+/- 2^53 - 1`); `emit-schemas.mjs` rejects unbounded numeric 64-bit integers.
- Model tagged wire unions with an alias-spread envelope (`...SignalStatusFields;`) and `@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })` rather than `union ... extends`, so C# 15 emits `public readonly union` without an extra nominal base class.

### 2. Add or edit DuckDB 2.0 storage rows

- Declare tables in `models/storage-rows.tsp` with `@duckDbTable` and `@duckDbColumn(#{ order: N, ... })`, keeping `order` contiguous `0..n-1`. Avoid renumbering existing tables outside a schema migration (`DuckDbInsertGenerator` derives column sequence and schema hashes from property order).
- DuckDB 2.0 (`DuckDB.NET.Data.Full 2.0.1`, checked 2026-12-14) maintains free per-row-group min/max zone maps and restricts ART index scans to single columns without expressions. Declare at most `STORAGE_INDEX_BUDGET = 4` single-column point-lookup ART indexes per table (currently `spans.trace_id`, `logs.trace_id`, `read_snapshots.expires_unix_nano`).
- Verify with the `storage` ruleset first, then `bun run compile`.

### 3. Modify emitters, decorators, or `nami-lint` rules

- Default to `auto dec` for metadata-only decorators (`23/24` C# decorators + `tsBrand`), keeping `extern dec` when JS validates arguments (`catalogValue`). Use `internal model` for `#{ ... }` decorator option bags (`OutputOptions`, `TableOptions`, `ColumnOptions`).
- Keep compiled `.ts` libraries built via `tsc -b` (`ES2026`/`NodeNext`, `Map.prototype.getOrInsertComputed`) for committed emitters and linters; reserve zero-build `.mts` modules for scratch probes.
- Write new whole-program `nami-lint` rules with `navigateProgram` (not `namespace.models`, which skips inline declaration expressions).
- When reporting a diagnostic on `docData.sourceTarget`, guard it with `writtenOn(decl, sourceTarget)` (checking `if (!decl.node) return false;`) so external `@@doc` augments do not bypass `#suppress` on the declaration.
- In `nami-lint` suppression tests, assert `diagnostics.filter((d) => d.severity === "error")` is `[]` so a compile error cannot mask a missing lint warning.

### 4. Upgrade `@typespec/*` pins

1. Check releases: `mise run typespec:check` (policy in `typespec-packages.json`; supports `--tag next` and `--offline`).
2. Apply pins: `mise run typespec:update` (refreshes `typespec-api-reference.json`, verifies entry points and contract parity, and rolls back automatically on failure).
3. Re-test the two dated `1.19.0` workarounds (derived-scalar `@encode(string)` numeric defaults and `@typespec/json-schema` ignoring `@encodedName`) in `~/RiderProjects/typespec` (`bun run verify`), migrate explicitly if behavior changed, and finish with `heavy ./eng/build.sh Check --Configuration Release`.

## Gotchas

- **Clean `tsc -b` project-reference ordering (`f778109`, 2026-12-14):** `emitters/ts-types` imports `../../csharp/dist/outputs.js` and `semantics.js` and needs `{ "path": "../csharp" }` in `references` (just as `agent-control` references `../emitters/nami-lint`). Stale local `dist/` hides missing references until CI fails on a clean checkout with `TS2307`.
- **Valid TypeSpec that silently breaks `nami`'s emitters (checked 2026-12-14):** Property PascalCasing to its enclosing model (`CS0542`), `never` properties (C# `void`), inline anonymous models (`detail: { code: string; }`), untagged mixed primitive+model unions (silent C# `object`), `model Tags is string[];`, unmapped namespaces, and backticked non-C# identifiers compile with zero TypeSpec diagnostics. Avoid them.
- **Derived-scalar and nullable `@encode(string)` defaults (`ce3b277`, `db0f41e`, measured 2026-12-14):** TypeSpec `1.19.0` emits a JSON number `5` beside `"type": "string"` when `@encode(string)` is inherited from a base scalar (`scalar Derived extends DurationNs; x?: Derived = 5`). Keep `exact-schema.ts` (reading `resolved.defaultValue`) and `emit-schemas.mjs` (rewriting nullable defaults on the outer union node only, stripping inner duplicates) until fixed upstream.
- **Stdlib integer hierarchy trap (`intrinsics.tsp:31-71`):** `int8 -> int16 -> int32 -> int64 -> integer`, `uint8 -> uint16 -> uint32 -> uint64 -> integer`, and `safeint -> int64`. When checking for 64-bit scalars, stop at the nearest built-in `TypeSpec` scalar (`program.checker.isStdType(cur)`). `exact-schema.ts`'s `kind()` walks past `int32`/`safeint` today (masked because C# throws on encoded 32-bit ints) - fix it before adding any encoded 32-bit or `safeint` scalar.
- **`@typespec/json-schema@1.19.0` ignores `@encodedName` (measured 2026-12-14):** `json-schema/raw/<Type>.schema.json` (12 per-type files via `file-name: "{name}.schema.{ext}"`) confirms tool declaration presence; published MCP wire schemas (`json-schema/<tool>.{input,result}.json`) normalize `openapi/nami.openapi.json` (`3.2.0`).
- **`auto dec` to `extern dec` state-key mismatch (`auto-decorator.ts:15-17` vs `library.ts:78-80`):** `auto dec` stores state under `Symbol.for("dec:" + decoratorFqn)`, whereas `lib.createStateSymbol(name)` uses `Symbol.for(lib.name + "." + name)`. Call `setAutoDecorator(...)` inside `$decorator` so `hasAutoDecorator`/`getAutoDecoratorValue` readers keep working.
- **Programmatic `compile()` skips `tspconfig.yaml`:** Resolve options via `resolveCompilerOptions(NodeHost, { cwd, entrypoint })` before calling `compile()`, leaving `--config`/`configPath` unset for `kind: project` files. Library `features:` apply on package imports (`import "./emitters/csharp"`), not direct `lib/main.tsp` file paths, and any config diagnostic silently drops `features`.

## Reference files (load on demand)

- Read [references/emitter-contracts-and-hazards.md](references/emitter-contracts-and-hazards.md) when modeling C# 15 unions, `@slotValue` CUnion structs, or `closed class` bags, debugging OpenAPI 3.2 vs. JSON Schema 2020-12 normalization, or checking the full 9-item silent emitter-hazard matrix.
- Read [references/compiler-119-internals.md](references/compiler-119-internals.md) when writing decorators (`auto dec`, `internal model`), adding `nami-lint` rules (`DocData.sourceTarget`, 15-rule catalog, suppression gate), calling `compile()` programmatically, or evaluating the 6 experimental `1.19.0` feature flags (`typeref`, `union-extends`, `declaration-expressions`, `function-declarations`, `type-info-provider`).
- Read [references/diagnostics-and-probes.md](references/diagnostics-and-probes.md) when diagnosing a specific TypeSpec, linter, or emitter error code or running a sub-100 ms scratch probe under Bun or `ANcpLua/typespec@playground/neon`.
