# Emitter Contracts, Schema Pipeline, and Hazards

Verified **2026-12-14** against `ANcpLua/nami` (`71ed3d9`).

## Pipeline stages (`bun run compile`)

1. **`tsc -b`** compiles all TypeScript projects under `contracts/` in project-reference order (`csharp` -> `ts-types`, `nami-lint` -> `agent-control`).
2. **`bun test`** runs `scripts/lib/` and `emitters/nami-lint/test/`.
3. **`scripts/check-suppressions.mjs`** compiles with the full ruleset (discarding writes) and fails on unused, undecidable, reasonless, or `suppression-reason` suppressions.
4. **`./emitters/csharp`** emits `internal/nami.contracts/Nami/`, project-local `Generated/*.g.cs` targets (`@@csharpOutput`), and `generated/exact-schema.json`.
5. **`./emitters/ts-types`** emits `src/nami.mcp/src/contracts/generated/` (`api.ts`, `json.ts`, `serialization.ts`, tool catalog, protocol limits).
6. **`@typespec/openapi3`** (`openapi-versions: ["3.2.0"]`, `seal-object-schemas: true`, `omit-unreachable-types: false`) emits `openapi/nami.openapi.json` (wire projection + `/health`).
7. **`@typespec/json-schema`** (`seal-object-schemas: true`, `file-name: "{name}.schema.{ext}"`) emits 12 per-type declaration files in `json-schema/raw/<Type>.schema.json`.
8. **`scripts/emit-schemas.mjs`** confirms all 12 `json-schema/raw/` declarations exist, normalizes `openapi/nami.openapi.json` into `json-schema/<tool>.{input,result}.json` and the C# validator bundle (`compactNullable`, recursive `$defs`, sealed `additionalProperties`, RFC 4648 base64 pattern, closed keyword allowlist), and merges exact 64-bit integer patterns/defaults from `generated/exact-schema.json`.
9. **`scripts/emit-contract-revision.mjs`** hashes the canonical wire schema (doc-only edits keep the revision unchanged; repeat runs stay byte-identical).

## Unions and polymorphism (C# 15 + TypeScript 7.1)

Verified in `emitters/csharp/src/emitter.ts`, `slots.ts`, `mixed-union.ts`, `attribute-projection.ts`, and `type-map.ts`:

| TypeSpec pattern | Emitted C# 15 | JSON / TS | Use for |
| --- | --- | --- | --- |
| `@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" }) union U { ... }` | `public readonly union U(...)` + zero-DOM streaming `Utf8JsonReader` `JsonConverter<U>` (exhaustive `Write` rejects empty `default`) | Flat discriminator (`kind` / `method`), TS union | Tagged wire unions (`SignalStatus`, `EngineCommand`, `MetricPointData`) |
| `alias Shared = { ... };` spread (`...Shared;`) | No base type emitted; each variant owns the fields | Flat fields on variants | Shared envelopes (`EngineEnvelope`, `SignalStatusFields`); C# 15 unions need no base class |
| `@slotValue union OtlpAttributeValue { ... }` (`@@csharpOutput`) | 24-byte `[Union] internal readonly partial struct : IUnion` + `[ExtendedLayout(ExtendedLayoutKind.CUnion)] ScalarSlot` + `ArgumentNullException.ThrowIfNull` on ref ctors | Internal ingestion value (exhaustive switches in `StoredRecordMapper.ToStored`) | Zero-boxing ingestion attribute slots |
| Named union of primitives + array + one `@discriminated` object (`AttributeValue`, `StoredAttributeValue`) | `public closed class` + nested `sealed class` leaves + exhaustive STJ writer | Native JSON primitive/array/tagged-object | Heterogeneous JSON values |
| Homogeneous literal union (`"traces" \| "metrics" \| "logs"`) | `string` (`bool`/`double` for boolean/number literals) | Literal union in TS | Closed literal sets without payloads |
| Untagged mixed union (`string \| float64 \| SomeModel`) | Silently emits `object` (`type-map.ts:80`) | `string \| number \| SomeModel` | Avoid; tag with `@discriminated` or supported mixed union |

## `@encode(string)` 1.19.0 default matrix

Verified `2026-12-14` (`ce3b277`, `db0f41e`, `b824add`):

| `@encode(string)` placement | TypeSpec `1.19.0` output | `nami` handling (`exact-schema.ts` + `emit-schemas.mjs`) |
| --- | --- | --- |
| Property (`bigId?: int64 = 9007199254740993`) or own scalar (`DurationNs`) | Exact string `"9007199254740993"` | Unchanged |
| Nullable property (`int64 \| null = 7`) | String `"7"` on outer union node | `applyExact` strips `default` on inner variants and writes `node.default` on the outer union node only (`db0f41e`) |
| Inherited from base scalar (`scalar Derived extends DurationNs; x?: Derived = 5`) | **JSON number `5`** beside `"type": "string"` | `exact-schema.ts` reads `resolved.defaultValue`, walks base scalars, and supplies `"5"` |

Safe stdlib check when walking `scalar.baseScalar` (avoids misclassifying `int32`/`safeint` as `int64`):

```ts
function nearestBuiltinScalar(program: Program, scalar: Scalar): string | undefined {
  for (let cur: Scalar | undefined = scalar; cur; cur = cur.baseScalar) {
    if (program.checker.isStdType(cur)) return cur.name;
  }
  return undefined;
}
```

## JSON Schema 2020-12 nullables and versioning

- `plain: string | null` emits `{ "type": ["string", "null"] }` (`@typespec/json-schema@1.19.0`); `$ref | null` keeps `anyOf: [{ "$ref": ... }, { "type": "null" }]`.
- `nami` publishes one unversioned contract plus a content-derived revision hash. `@versioned` alone does not project `@typespec/json-schema` or custom emitters; multi-version snapshots require `getVersioningMutators` (`unsafe_mutateSubgraphWithNamespace` from `@typespec/compiler/experimental`) across every emitter.

## Nine valid-TypeSpec hazards in `nami`'s emitters

All nine compile with zero TypeSpec diagnostics while producing broken or degraded C#/TS output (`docs/typespec.md`, verified `2026-12-14`):

| Valid TypeSpec construct | Failure in `nami` output | Safe pattern |
| --- | --- | --- |
| `model ProbeStatus { status: string; }` | C# `CS0542` (property PascalCases to model name) | Rename property (keep wire key via `@encodedName`) |
| `removed: never;` | C# emits invalid `public required void Removed` | Omit the property or model via union variants |
| `detail: { code: string; };` (inline anonymous model) | Empty C# type name; broken TS `"detail": ;` | Extract a named `model` |
| `union U { a: string, b: float64, c: M }` as property type | C# silently falls back to `object` (no diagnostic) | Use `@discriminated` or supported mixed union |
| Model without `namespace` or `@@csharpNamespace` | Declaration omitted while references dangle | Declare under a mapped namespace or add `@@csharpNamespace` in `emit-config.tsp` |
| `@encode(string)` on date, `bytes`, or 32-bit int | C# emitter throws `String encoding needs a converter for ...` | Restrict `@encode(string)` to `int64`/`uint64` (and fix `exact-schema.ts:kind()` if extending) |
| Bare `int64`/`uint64` on a wire DTO | JS precision loss above `2^53 - 1`; rejected by `emit-schemas.mjs` | Add `@encode(string)` or use `Common.JsonInteger` |
| `model Tags is string[];` | C# emits empty `class Tags {}` beside `IReadOnlyList<string>` | Use `string[]` directly or `alias` |
| Backticked non-C# names (`` `content-type` ``, `$schema`, `` `2fa` ``) | Invalid C# identifiers | Use camelCase identifiers + `@encodedName("application/json", ...)` |
