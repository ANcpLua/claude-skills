# Compiler and emitter behaviour that changes between releases

What follows is behaviour of `@typespec/compiler` and of the stock JSON Schema and OpenAPI emitters
that nami's emitters, lint rules and scripts rely on. A statement here is followed by the probe
that `scripts/verify.py` runs against the pinned release; "In nami" names the code that depends on
it. A probe that fails on a newer release marks a statement, and often a workaround in nami, that
needs another look. `check.mjs` blocks call the compiler API and are run with bun; they double as
usage examples.

## Contents

- [Configuration and feature flags](#configuration-and-feature-flags)
- [Calling the compiler from a script](#calling-the-compiler-from-a-script)
- [Decorators: extern, auto, internal option models](#decorators-extern-auto-internal-option-models)
- [Documentation and suppressions in a lint rule](#documentation-and-suppressions-in-a-lint-rule)
- [Walking the program](#walking-the-program)
- [JSON Schema and OpenAPI output](#json-schema-and-openapi-output)

## Configuration and feature flags

Experimental syntax is switched on per package with `features:` in `tspconfig.yaml`, and only a
config of `kind: project` may carry it. A library's own `tspconfig.yaml` enables a flag for the
library's `.tsp` files when the library is imported as a package folder, so a contract can use an
emitter's `auto dec` declarations without listing the flag itself. Imported by the path of its
`.tsp` file, the same library loses its flags. In nami: `contracts/main.tsp` imports
`contracts/emitters/csharp` and `contracts/emitters/ts-types` as folders for this reason.

<!-- probe: library-flags-by-package-import | files: main.tsp, mylib/package.json, mylib/tspconfig.yaml, mylib/lib/main.tsp | expect: ok -->
```typespec
import "./mylib";

namespace App;

@MyLib.brand("x")
scalar TraceId extends string;
```
```json
{ "name": "my-lib", "version": "1.0.0", "type": "module", "exports": { ".": { "typespec": "./lib/main.tsp" } } }
```
```yaml
kind: project
features:
  - auto-decorators
```
```typespec
using TypeSpec.Reflection;

namespace MyLib;

auto dec brand(target: Scalar, label: valueof string);
```

<!-- probe: library-flags-lost-by-file-import | files: main.tsp, mylib/package.json, mylib/tspconfig.yaml, mylib/lib/main.tsp | expect: error auto-decorator-disabled -->
```typespec
import "./mylib/lib/main.tsp";

namespace App;

@MyLib.brand("x")
scalar TraceId extends string;
```
```json
{ "name": "my-lib", "version": "1.0.0", "type": "module", "exports": { ".": { "typespec": "./lib/main.tsp" } } }
```
```yaml
kind: project
features:
  - auto-decorators
```
```typespec
using TypeSpec.Reflection;

namespace MyLib;

auto dec brand(target: Scalar, label: valueof string);
```

<!-- probe: features-need-kind-project | files: main.tsp, tspconfig.yaml | expect: error config-project-only-option -->
```typespec
namespace Demo;
model A {}
```
```yaml
features:
  - auto-decorators
```

The flags a release knows are in the installed package. This probe fails when a release adds one,
drops one or turns one into plain syntax, which is the moment to revisit
[experimental-syntax.md](experimental-syntax.md) and nami's own flag decisions in `docs/typespec.md`.

<!-- probe: feature-flags-of-this-release | files: check.mjs | expect: run -->
```js
import assert from "node:assert/strict";

const features = new URL("./node_modules/@typespec/compiler/dist/src/core/features.js", import.meta.url);
const { compilerFeatureNames } = await import(features.href);
assert.deepEqual([...compilerFeatureNames].sort(), [
  "auto-decorators",
  "declaration-expressions",
  "function-declarations",
  "type-info-provider",
  "typeref",
  "union-extends",
]);
```

## Calling the compiler from a script

`compile()` alone never reads `tspconfig.yaml`, so flags, emitters and linter rules are missing and
flagged syntax fails. `resolveCompilerOptions` loads the config found from `cwd`; pass its result on.
A `kind: project` file is found by location and refused when named, by `configPath` here or by
`--config` on the command line. In nami: `contracts/scripts/check-suppressions.mjs` and
`contracts/agent-control/src/query.ts` compile this way.

<!-- probe: compile-alone-reads-no-config | files: main.tsp, tspconfig.yaml, check.mjs | expect: run -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec brand(target: Scalar, label: valueof string);

@brand("x")
scalar A extends string;
```
```yaml
kind: project
features:
  - auto-decorators
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile, resolveCompilerOptions } from "@typespec/compiler";

const entrypoint = join(import.meta.dirname, "main.tsp");

const bare = await compile(NodeHost, entrypoint, { noEmit: true });
assert.ok(bare.diagnostics.some((d) => d.code === "auto-decorator-disabled"));

const [options, configDiagnostics] = await resolveCompilerOptions(NodeHost, { cwd: import.meta.dirname, entrypoint });
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: true });
assert.deepEqual([...configDiagnostics, ...program.diagnostics].map((d) => d.code), []);

const named = await resolveCompilerOptions(NodeHost, {
  cwd: import.meta.dirname,
  entrypoint,
  configPath: join(import.meta.dirname, "tspconfig.yaml"),
});
assert.deepEqual(named[1].map((d) => d.code), ["config-project-not-as-cli-config"]);
```

## Decorators: extern, auto, internal option models

`extern dec` declares a decorator whose behaviour is a JavaScript function. The module exports it
through `$decorators`, keyed by namespace. A `.mts` file is imported as it is, with no build step,
which suits a probe; nami's committed emitters are compiled `.ts` projects. Target types such as
`Model` and `Scalar` live in `TypeSpec.Reflection`.

<!-- probe: extern-dec-in-mts | files: main.tsp, lib.mts | expect: ok -->
```typespec
import "./lib.mts";

using TypeSpec.Reflection;

namespace Demo;

extern dec marked(target: Model, note: valueof string);

@marked("hello")
model A {}
```
```ts
import type { DecoratorContext, Model } from "@typespec/compiler";

const notes = new Map<Model, string>();

export function $marked(context: DecoratorContext, target: Model, note: string): void {
  notes.set(target, note);
}

export const $decorators = { Demo: { marked: $marked } };
```

<!-- probe: extern-dec-without-implementation | expect: error missing-implementation -->
```typespec
using TypeSpec.Reflection;
namespace Demo;
extern dec marked(target: Model);
```

<!-- probe: reflection-types-need-using | files: main.tsp, tspconfig.yaml | expect: error invalid-ref -->
```typespec
namespace Demo;
auto dec brand(target: Scalar, label: valueof string);
```
```yaml
kind: project
features:
  - auto-decorators
```

`auto dec` (flag `auto-decorators`) needs no JavaScript: the compiler stores the arguments. The
probe below pins what an emitter reads back:

- The stored value is a record keyed by parameter name; a rest parameter becomes an array and a
  decorator without parameters stores `{}`. Renaming a parameter in `.tsp` therefore changes the key
  the emitter reads. In nami: `contracts/emitters/csharp/src/decorators.ts` types those records.
- `getAutoDecoratorTargets` returns a map from target to value, not a set.
- A second `@@` augment replaces the whole record without a diagnostic; the same decorator written
  twice inline warns with `duplicate-decorator`.
- The record sits in the program's state map under `Symbol.for("dec:<namespace>.<name>")`. A
  decorator that later becomes `extern dec` keeps its readers working when its function stores the
  value with `setAutoDecorator`; a state key from `createStateSymbol` would be a different symbol.

<!-- probe: auto-dec-stored-values | files: main.tsp, tspconfig.yaml, check.mjs | expect: run -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec brand(target: Scalar, label: valueof string, ...tags: valueof string[]);
auto dec flagged(target: Scalar);

@brand("trace-id", "otel", "hex32")
@flagged
scalar TraceId extends string;

scalar Other extends string;

@@brand(Other, "first");
@@brand(Other, "second");
```
```yaml
kind: project
features:
  - auto-decorators
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile, createTypeSpecLibrary, getAutoDecoratorTargets, getAutoDecoratorValue, hasAutoDecorator, resolveCompilerOptions, setAutoDecorator } from "@typespec/compiler";

const entrypoint = join(import.meta.dirname, "main.tsp");
const [options] = await resolveCompilerOptions(NodeHost, { cwd: import.meta.dirname, entrypoint });
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: true });
assert.deepEqual(program.diagnostics.map((d) => d.code), []);

const scalars = program.getGlobalNamespaceType().namespaces.get("Demo").scalars;
const trace = scalars.get("TraceId");
const other = scalars.get("Other");

const targets = getAutoDecoratorTargets(program, "Demo.brand");
assert.deepEqual([...targets.keys()].map((target) => target.name), ["TraceId", "Other"]);
assert.deepEqual(targets.get(trace), { label: "trace-id", tags: ["otel", "hex32"] });
assert.deepEqual(targets.get(other), { label: "second", tags: [] });
assert.ok(hasAutoDecorator(program, "Demo.flagged", trace));
assert.deepEqual(getAutoDecoratorValue(program, "Demo.flagged", trace), {});
assert.equal(program.stateMap(Symbol.for("dec:Demo.brand")).get(trace), targets.get(trace));
const library = createTypeSpecLibrary({ name: "demo-lib", diagnostics: {} });
assert.notEqual(library.createStateSymbol("brand"), Symbol.for("dec:Demo.brand"));

setAutoDecorator(program, "Demo.brand", trace, { label: "rewritten" });
assert.deepEqual(getAutoDecoratorValue(program, "Demo.brand", trace), { label: "rewritten" });
```

<!-- probe: auto-dec-needs-its-flag | expect: error auto-decorator-disabled -->
```typespec
using TypeSpec.Reflection;
namespace Demo;
auto dec brand(target: Scalar, label: valueof string);
```

<!-- probe: auto-dec-twice-inline | files: main.tsp, tspconfig.yaml | expect: warning duplicate-decorator -->
```typespec
using TypeSpec.Reflection;

namespace Demo;

auto dec brand(target: Scalar, label: valueof string);

@brand("a")
@brand("b")
scalar A extends string;
```
```yaml
kind: project
features:
  - auto-decorators
```

`internal model` needs no flag. It types an option bag that callers fill with a `#{ ... }` value,
and code outside its package cannot name it. Inside the package it is an ordinary model:
`navigateProgram` and `namespace.models` still list it. In nami: the option models of
`contracts/emitters/csharp/lib/main.tsp`.

<!-- probe: internal-option-model | expect: ok -->
```typespec
namespace Demo;

internal model TableOptions { name: string; }

const spans: TableOptions = #{ name: "spans" };
```

<!-- probe: internal-model-across-packages | files: main.tsp, mylib/package.json, mylib/lib/main.tsp | expect: error invalid-ref -->
```typespec
import "./mylib";

namespace App;

model Uses { options: MyLib.Options; }
```
```json
{ "name": "my-lib", "version": "1.0.0", "type": "module", "exports": { ".": { "typespec": "./lib/main.tsp" } } }
```
```typespec
namespace MyLib;

internal model Options { name: string; }
```

## Documentation and suppressions in a lint rule

`getDocData` says where a doc text came from. A doc comment and `@doc` sit inside the declaration's
syntax node; an `@@doc(Target, ...)` augment sits outside it. A rule that reports on
`sourceTarget` therefore reports outside the declaration for an augment, and a `#suppress` written
on the declaration no longer covers it. Report on `sourceTarget` only when it lies inside the
declaration, else on the declaration. A scalar does not inherit the documentation of its base.
In nami: `contracts/emitters/nami-lint/src/rules/confusable-identity-documented.ts`.

<!-- probe: doc-source-target | files: main.tsp, check.mjs | expect: run -->
```typespec
namespace Demo;

/** Written as a doc comment. */
scalar Commented extends string;

@doc("Written with the decorator.")
scalar Decorated extends string;

scalar Augmented extends string;

@@doc(Augmented, "Written from outside.");

scalar Derived extends Commented;
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile, getDoc, getDocData } from "@typespec/compiler";

const program = await compile(NodeHost, join(import.meta.dirname, "main.tsp"), { noEmit: true });
const scalars = program.getGlobalNamespaceType().namespaces.get("Demo").scalars;

function writtenOn(declaration, target) {
  if (!declaration.node) return false;
  for (let node = target; node && typeof node === "object"; node = node.parent) {
    if (node === declaration.node) return true;
  }
  return false;
}

const inside = (name) => writtenOn(scalars.get(name), getDocData(program, scalars.get(name)).sourceTarget);
assert.equal(inside("Commented"), true);
assert.equal(inside("Decorated"), true);
assert.equal(inside("Augmented"), false);
assert.equal(getDoc(program, scalars.get("Derived")), undefined);
```

Augmenting through a template parameter is refused; augment the property or the concrete type:

<!-- probe: augment-template-parameter | expect: error augment-decorator-target -->
```typespec
namespace Demo;

model Ref { x: string; }
model Box<T> { a: T; }
model Bar is Box<Ref>;

@@doc(Bar.a::type, "refused");
```

## Walking the program

`navigateProgram` visits every type. `namespace.models` lists only declarations made at namespace
level, so a rule or emitter that loops over it misses a model declared inline, which the
`declaration-expressions` flag allows ([experimental-syntax.md](experimental-syntax.md)). In nami:
the lint library walks `namespace.models` (`contracts/emitters/nami-lint/src/contract.ts`), which
is one reason that flag is off there.

<!-- probe: inline-model-and-walkers | files: main.tsp, tspconfig.yaml, check.mjs | expect: run -->
```typespec
namespace Demo;

model Envelope {
  detail: model InlineDetail { code: int32; };
}
```
```yaml
kind: project
features:
  - declaration-expressions
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile, navigateProgram, resolveCompilerOptions } from "@typespec/compiler";

const entrypoint = join(import.meta.dirname, "main.tsp");
const [options] = await resolveCompilerOptions(NodeHost, { cwd: import.meta.dirname, entrypoint });
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: true });
assert.deepEqual(program.diagnostics.map((d) => d.code), []);

const demo = program.getGlobalNamespaceType().namespaces.get("Demo");
assert.deepEqual([...demo.models.keys()], ["Envelope"]);

const visited = new Map();
navigateProgram(program, { model: (model) => visited.set(model.name, model.expression) });
assert.equal(visited.get("InlineDetail"), true);
```

The built-in integers form a chain, `int32` extends `int64`. Code that asks "is this 64-bit?" by
looking for `int64` among the base scalars therefore answers yes for `int32` and `safeint`. Stop at
the first scalar for which `program.checker.isStdType` is true and compare its name. In nami:
`contracts/emitters/csharp/src/type-map.ts` and `contracts/emitters/csharp/src/exact-schema.ts`.

<!-- probe: integer-scalar-chain | files: main.tsp, check.mjs | expect: run -->
```typespec
namespace Demo;

scalar Count extends int32;
scalar Safe extends safeint;
```
```js
import assert from "node:assert/strict";
import { join } from "node:path";
import { NodeHost, compile } from "@typespec/compiler";

const program = await compile(NodeHost, join(import.meta.dirname, "main.tsp"), { noEmit: true });
const scalars = program.getGlobalNamespaceType().namespaces.get("Demo").scalars;

function chain(scalar) {
  const names = [];
  for (let current = scalar; current; current = current.baseScalar) names.push(current.name);
  return names;
}
function nearestBuiltin(scalar) {
  for (let current = scalar; current; current = current.baseScalar) {
    if (program.checker.isStdType(current)) return current.name;
  }
}

assert.deepEqual(chain(scalars.get("Count")), ["Count", "int32", "int64", "integer", "numeric"]);
assert.deepEqual(chain(scalars.get("Safe")), ["Safe", "safeint", "int64", "integer", "numeric"]);
assert.equal(nearestBuiltin(scalars.get("Count")), "int32");
```

## JSON Schema and OpenAPI output

Three facts about `@typespec/json-schema` shape nami's schema pipeline. The probe emits real files
and reads them.

1. `@encode(string)` turns a default into a string when the encoding is written on the property or
   on the scalar itself, also for a nullable property, where the default lands on the outer node.
   When the encoding is inherited from a base scalar, the default stays a JSON number beside a type
   of string. nami's C# emitter corrects that case (`contracts/emitters/csharp/src/exact-schema.ts`);
   the day `derived/default` below stops being a number, that correction can go.
2. `@encodedName` is ignored: the property keeps its TypeSpec name. `@typespec/openapi3` honours it,
   which is why nami builds its published tool schemas from the OpenAPI document.
3. `T | null` is a type array for a primitive and `anyOf` with a `$ref` for a model.

<!-- probe: json-schema-output | files: main.tsp, tspconfig.yaml | emit: @typespec/json-schema | expect: ok
     | json: @typespec/json-schema/Row.json#/properties/onProperty/default == "9007199254740993"
     | json: @typespec/json-schema/Row.json#/properties/onScalar/default == "42"
     | json: @typespec/json-schema/Row.json#/properties/nullable/default == "7"
     | json: @typespec/json-schema/Row.json#/properties/nullable/type == ["string", "null"]
     | json: @typespec/json-schema/Derived.json#/type == "string"
     | json: @typespec/json-schema/Row.json#/properties/derived/default == 5
     | json: @typespec/json-schema/Row.json#/properties/spanCount/type == "integer"
     | json: @typespec/json-schema/Row.json#/properties/span_count == absent
     | json: @typespec/json-schema/Row.json#/properties/plain/type == ["string", "null"]
     | json: @typespec/json-schema/Row.json#/properties/other/anyOf/1/type == "null" -->
```typespec
import "@typespec/json-schema";

using JsonSchema;

@jsonSchema
namespace Demo;

@encode(string)
scalar Nanos extends int64;

scalar Derived extends Nanos;

model Other { id: string; }

model Row {
  @encode(string) onProperty?: int64 = 9007199254740993;
  onScalar?: Nanos = 42;
  @encode(string) nullable?: int64 | null = 7;
  derived?: Derived = 5;
  @encodedName("application/json", "span_count") spanCount: int32;
  plain: string | null;
  other: Other | null;
}
```
```yaml
options:
  "@typespec/json-schema":
    file-type: json
```

<!-- probe: openapi-honours-encoded-name | files: main.tsp, tspconfig.yaml | emit: @typespec/openapi3 | expect: ok
     | json: @typespec/openapi3/openapi.json#/openapi == "3.2.0"
     | json: @typespec/openapi3/openapi.json#/components/schemas/Row/properties/span_count/type == "integer"
     | json: @typespec/openapi3/openapi.json#/components/schemas/Row/properties/spanCount == absent -->
```typespec
import "@typespec/http";
import "@typespec/openapi3";

using TypeSpec.Http;

@service
namespace Demo;

model Row {
  @encodedName("application/json", "span_count") spanCount: int32;
}

@route("/rows")
@get
op read(): Row;
```
```yaml
options:
  "@typespec/openapi3":
    file-type: json
    openapi-versions:
      - 3.2.0
```
