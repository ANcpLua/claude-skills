# Experimental TypeSpec syntax behind feature flags

Syntax that a release ships behind a flag: it can change or disappear in the next one, and it can
graduate into the plain language. Each row needs its flag under `features:` in a `tspconfig.yaml` of
`kind: project` (see [compiler-and-emitters.md](compiler-and-emitters.md)). The probes pin what each
does on the checked release; `feature-flags-of-this-release` there fails when the list of flags
changes. Whether nami uses a flag is nami's decision, recorded with its reason in `docs/typespec.md`.

## Contents

- [The flags](#the-flags)
- [typeref: a checked reference instead of a string](#typeref-a-checked-reference-instead-of-a-string)
- [union extends: an upper bound](#union-extends-an-upper-bound)
- [Declarations in expression position](#declarations-in-expression-position)
- [extern fn: a value computed at compile time](#extern-fn-a-value-computed-at-compile-time)
- [Type info provider](#type-info-provider)

## The flags


| Flag | Syntax | Behaviour pinned by a probe |
| --- | --- | --- |
| `auto-decorators` | `auto dec name(...)` | stored arguments without JavaScript; see [compiler-and-emitters.md](compiler-and-emitters.md) |
| `typeref` | `typeref(Model.property)` as a `valueof TypeRef` | checked reference to a type or member; a typo is `invalid-ref` |
| `union-extends` | `union U extends Base { ... }` | every variant has to be assignable to `Base`; variants are not inherited |
| `declaration-expressions` | `detail: model Name { ... };` | a named declaration in expression position; invisible to `namespace.models` |
| `function-declarations` | `extern fn name(...)` with `$functions` | a function evaluated at compile time; without the flag it warns as experimental |
| `type-info-provider` | `$provideTypeInfo` export in a library | extra text for hover and tools through `program.getTypeInfo` |

## typeref: a checked reference instead of a string

`typeref` replaces a name written as a string with a reference the compiler checks. Two traps: a
string argument is accepted and refers to the string literal type, not to a declaration of that
name, and the value's `target` is a live type with cycles, so project the names you need before
`JSON.stringify`.

<!-- probe: typeref-checked-reference | files: main.tsp, tspconfig.yaml | expect: ok -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec indexColumns(target: Model, ...columns: valueof TypeRef[]);

@indexColumns(typeref(Row.traceId))
model Row { traceId: string; startedAtNs: int64; }

@@indexColumns(Row, typeref(Row.traceId), typeref(Row.startedAtNs));
```
```yaml
kind: project
features:
  - auto-decorators
  - typeref
```

<!-- probe: typeref-typo | files: main.tsp, tspconfig.yaml | expect: error invalid-ref -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec indexColumns(target: Model, ...columns: valueof TypeRef[]);

model Row { traceId: string; }

@@indexColumns(Row, typeref(Row.trace_id));
```
```yaml
kind: project
features:
  - auto-decorators
  - typeref
```

<!-- probe: typeref-of-a-string-is-accepted | files: main.tsp, tspconfig.yaml | expect: ok -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec indexColumns(target: Model, ...columns: valueof TypeRef[]);

model Row { traceId: string; }

@@indexColumns(Row, typeref("Row"));
```
```yaml
kind: project
features:
  - auto-decorators
  - typeref
```

## union extends: an upper bound

`union ... extends` is an upper bound, not inheritance: the compiler checks each variant against the
base and copies nothing. The base has to be a named type.

<!-- probe: union-extends-bound | files: main.tsp, tspconfig.yaml | expect: ok -->
```typespec
namespace Demo;

model Envelope { tag: string; }
model Ok extends Envelope { tag: "ok"; rows: int32; }
model Missing extends Envelope { tag: "missing"; }

union Result extends Envelope { ok: Ok, missing: Missing }
```
```yaml
kind: project
features:
  - union-extends
```

<!-- probe: union-extends-rejects-a-stranger | files: main.tsp, tspconfig.yaml | expect: error unassignable -->
```typespec
namespace Demo;

model Envelope { tag: string; }
model Ok extends Envelope { tag: "ok"; }
model Rogue { oops: int32; }

union Result extends Envelope { ok: Ok, rogue: Rogue }
```
```yaml
kind: project
features:
  - union-extends
```

<!-- probe: union-extends-needs-a-named-base | files: main.tsp, tspconfig.yaml | expect: error extend-union -->
```typespec
namespace Demo;

alias Envelope = { tag: string; };
model Ok { tag: "ok"; }

union Result extends Envelope { ok: Ok }
```
```yaml
kind: project
features:
  - union-extends
```

<!-- probe: union-extends-needs-its-flag | expect: error union-extends-disabled -->
```typespec
namespace Demo;

model Envelope { tag: string; }
model Ok extends Envelope { tag: "ok"; }

union Result extends Envelope { ok: Ok }
```

## Declarations in expression position

A named declaration may stand where a type is expected. It is a type like any other, yet it is not
listed in its namespace, so code that loops over `namespace.models` never sees it; the probe
`inline-model-and-walkers` in [compiler-and-emitters.md](compiler-and-emitters.md) shows that.

<!-- probe: declaration-expression-needs-its-flag | expect: error declaration-expression-disabled -->
```typespec
namespace Demo;
model Envelope { detail: model InlineDetail { code: int32; }; }
```

## extern fn: a value computed at compile time

The function is JavaScript exported through `$functions`, keyed by namespace like `$decorators`.

<!-- probe: extern-fn-computes-a-value | files: main.tsp, lib.mts, tspconfig.yaml | expect: ok -->
```typespec
import "./lib.mts";

namespace Demo;

extern fn snakeKey(name: valueof string): valueof string;

const key = snakeKey("maxBatchBytes");

model Limits {
  @encodedName("application/json", key) maxBatchBytes?: int32;
}
```
```ts
export const $functions = {
  Demo: {
    snakeKey(context: unknown, name: string): string {
      return name.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase();
    },
  },
};
```
```yaml
kind: project
features:
  - function-declarations
```

<!-- probe: extern-fn-without-its-flag | files: main.tsp, lib.mts | expect: warning experimental-feature -->
```typespec
import "./lib.mts";

namespace Demo;

extern fn snakeKey(name: valueof string): valueof string;

const key = snakeKey("maxBatchBytes");
```
```ts
export const $functions = {
  Demo: {
    snakeKey(context: unknown, name: string): string {
      return name.toLowerCase();
    },
  },
};
```

## Type info provider

A type info provider answers on demand and takes no part in the compile. It returns text for the
kinds of type it knows and `undefined` for the rest, so a caller has to expect both.

<!-- probe: type-info-provider | files: main.tsp, lib.mts, tspconfig.yaml, check.mjs | expect: run -->
```typespec
import "./lib.mts";

namespace Demo;

model Row {
  @encodedName("application/json", "span_count") spanCount: int32;
}
```
```ts
import { defineTypeInfoProvider, resolveEncodedName } from "@typespec/compiler";

export const $provideTypeInfo = defineTypeInfoProvider(({ program, target }) => {
  if (target.kind !== "ModelProperty") return undefined;
  return { content: `JSON key: ${resolveEncodedName(program, target, "application/json")}` };
});
```
```yaml
kind: project
features:
  - type-info-provider
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile, resolveCompilerOptions } from "@typespec/compiler";

const entrypoint = join(import.meta.dirname, "main.tsp");
const [options] = await resolveCompilerOptions(NodeHost, { cwd: import.meta.dirname, entrypoint });
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: true });
assert.deepEqual(program.diagnostics.map((d) => d.code), []);

const row = program.getGlobalNamespaceType().namespaces.get("Demo").models.get("Row");
assert.deepEqual(await program.getTypeInfo(row.properties.get("spanCount")), { content: "JSON key: span_count" });
assert.equal(await program.getTypeInfo(row), undefined);
```
