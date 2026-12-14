# TypeSpec 1.19 Compiler Internals, `nami-lint`, and Feature Flags

Verified **2026-12-14** against `@typespec/compiler@1.19.0` source and `ANcpLua/nami` (`71ed3d9`).

## `auto dec` vs. `extern dec` and `internal model`

- **`auto dec` mechanics (`auto-decorator.ts:15-124`):**
  - Target constraints (`Scalar`, `Model`, `ModelProperty`, `Union`, `TypeRef`) require `using TypeSpec.Reflection;`.
  - Stored payload is `{ paramName: value }` (`...rest` packed as an array; no-arg stored as `{}`). Renaming a `.tsp` parameter requires updating `DecoratorArguments` in `emitters/csharp/src/decorators.ts`.
  - Duplicate inline `@dec` warns (failing under `--warn-as-error`); repeated `@@dec(...)` augments overwrite silently (last-write-wins).
  - `getAutoDecoratorTargets(program, fqn)` returns a `Map<Type, unknown>`, not a `Set`.
  - `tspd gen-extern-signature` generates typed accessors.
- **Migrating `auto dec` to `extern dec` (`auto-decorator.ts:15-17` vs. `library.ts:78-80`):** `auto dec` keys state on `Symbol.for("dec:" + decoratorFqn)`, whereas `lib.createStateSymbol(name)` uses `Symbol.for(lib.name + "." + name)`. Keep existing `hasAutoDecorator`/`getAutoDecoratorValue` readers working by writing state with `setAutoDecorator`:

```ts
import { setAutoDecorator, type DecoratorContext, type Model } from "@typespec/compiler";

export function $tag(ctx: DecoratorContext, target: Model, options: { label: string }) {
  setAutoDecorator(ctx.program, "MyLib.tag", target, { options });
}
```

- **`internal model` (`checker.ts:4425-4467`, `5287-5289`):** Used for `OutputOptions`, `TableOptions`, and `ColumnOptions` (`emitters/csharp/lib/main.tsp:20-36`). Callers pass `#{ ... }` object values while cross-package type references fail with `invalid-ref` and LSP completions hide them. `SymbolFlags.Internal` does not filter models from `namespace.models` or `navigateProgram` and does not emit C# `internal`; option bags stay un-emitted because `Nami.Api.Schema.Emit.CSharp` is not mapped as an output namespace.

## `DocData.sourceTarget`, template augments, and HTTP accessors

- **`DocData.sourceTarget` (`confusable-identity-documented.ts`, `59a40ba`, `db0f41e`):** `getDocData`, `getReturnsDocData`, and `getErrorsDocData` return optional `sourceTarget`. External `@@doc(Target, "...")` sits outside the declaration AST, so reporting directly on `sourceTarget` bypasses `#suppress` written on `Target`. Guard with `writtenOn`:

```ts
function writtenOn(decl: { node?: unknown }, target: DiagnosticTarget): boolean {
  if (!decl.node) return false;
  for (let n = target as { parent?: unknown } | undefined; n && typeof n === "object"; n = n.parent as { parent?: unknown } | undefined) {
    if (n === decl.node) return true;
  }
  return false;
}
const target = docData?.sourceTarget && writtenOn(scalar, docData.sourceTarget) ? docData.sourceTarget : scalar;
```

- **Template parameter augments (`1.19.0`):** `@@doc(Bar.a::type, "...")` fails with `augment-decorator-target`. Target `Bar.a` (property) or the referenced type itself.
- **HTTP `[value, diagnostics]` tuple convention:** New accessors follow `[value, diagnostics]` and let one caller report diagnostics (mirroring `emitter.ts` discarding `getAllHttpServices` diagnostics because `@typespec/http` validates separately).

## Programmatic compilation and `tspconfig.yaml`

`features:` requires `kind: project` (`config-project-only-option`). Passing a `kind: project` config via `--config`/`configPath` fails (`config-project-not-as-cli-config`). Resolve options via `resolveCompilerOptions` with absolute paths before calling `compile`:

```ts
import { dirname, resolve } from "node:path";
import { NodeHost, compile, resolveCompilerOptions } from "@typespec/compiler";

const entrypoint = resolve("contracts/main.tsp");
const [options, configDiags] = await resolveCompilerOptions(NodeHost, {
  cwd: dirname(entrypoint),
  entrypoint,
});
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: true });
```

Package-scoped opt-in (`features.ts:54-63`): a library's `tspconfig.yaml` activates its `features:` on package imports (`import "./emitters/csharp"`), not direct `lib/main.tsp` file imports, and any diagnostic in `tspconfig.yaml` silently drops `features`.

## `nami-lint` 15-rule catalog and suppression gate

Enabled in `tspconfig.yaml`: `@typespec/http/all`, `@ancplua/typespec-nami-lint/all`, `@typespec/compiler/unused-using`, `@typespec/compiler/unused-template-parameter`.

| Ruleset | Rules (`emitters/nami-lint/src/rules/`) |
| --- | --- |
| `wire` (8) | `wire-name-snake-case` (fix: `nami-add-wire-name`), `http-param-snake-case`, `identity-binding`, `identity-edge-typed`, `confusable-identity-documented`, `wire-root-twin`, `duplicate-wire-name`, `duplicate-member-value` |
| `storage` (4) | `storage-column-order` (fix: `nami-renumber-column-orders`), `storage-index-redundant`, `storage-index-composite`, `storage-index-budget` (`STORAGE_INDEX_BUDGET = 4`) |
| `hygiene` (3) | `unreachable-declaration`, `duplicate-model-shape`, `suppression-reason` |

- Unreachable generated-type audit: `bun run tsp compile main.tsp --no-emit --linter-rule '@ancplua/typespec-nami-lint/unreachable-declaration={"generatedTypes":"report"}'`.
- Suppression contract (`scripts/check-suppressions.mjs`, built on `getSuppressions` + `collectLinterDisables`): write `#suppress "<rule>" "<ledger-id or reason>"` on the declaration. Fails on unused, undecidable, reasonless, or `suppression-reason` suppressions (`0` on `main` as of `2026-12-14`).

## Experimental `1.19.0` feature governance (`features.ts:9-32`)

Isolate enabled flags inside library `tspconfig.yaml` files rather than root config where practical.

| Flag | Status in `nami` | Verified behavior and decision rule (`2026-12-14`) |
| --- | --- | --- |
| `auto-decorators` | **Active** (`emitters/csharp`, `emitters/ts-types`) | Default for data-only decorators (`23/24` C# + `tsBrand`). Watch param-name coupling and `setAutoDecorator` on `extern` migration. |
| `type-info-provider` | **Active** (`agent-control`) | Exports `$provideTypeInfo = defineTypeInfoProvider(...)`; powers `mise agent -- type-info <Namespace.Model.property>` (answers `ModelProperty` under `Nami.Api.Contracts`; a `Model` name returns `undefined` and exits `2`). |
| `typeref` | **Candidate (`N114`)** | Proven on `1.19.0`: `typeref(SpanRow.traceId)` yields `TypeRefValue` targeting `ModelProperty`, rejects typos at compile time, and resolves self-referentially (`0` cycles). Target: replace string `TableOptions.indexes` / `uniqueIndexes`. Project `.name`/`.kind` before `JSON.stringify` (`TypeRefValue.target` is cyclic). |
| `union-extends` | **Hold** | Structural `checkTypeAssignable` upper bound (`checker.ts:8106-8212`), not variant inheritance. Accepts named `Model`/`Scalar`/`Enum`/`Union` (including union expressions), rejects `ModelExpression` (`alias Env = { ... }`, error `extend-union`). `nami` keeps alias spreads so no dummy base class is emitted. |
| `declaration-expressions` | **Hold (blocked on `N111`)** | Inline named models (`model.expression === true`) are skipped by `namespace.models` loops in `nami-lint`; keep off until whole-program rules migrate to `navigateProgram`. |
| `function-declarations` | **Hold for wire naming** | `extern fn` + `$functions` fits computed constants, not `@encodedName` casing (duplicates property names as unchecked strings, hurts grep, and `wire-name-snake-case` + `nami-add-wire-name` already handles casing without an experimental flag). |
