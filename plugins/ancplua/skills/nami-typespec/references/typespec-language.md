# TypeSpec syntax for readers of C# and TypeScript

TypeSpec looks like TypeScript and is not. This file shows the forms the nami contract uses and the
habits that fail. Every block under a `probe` comment is compiled by `scripts/verify.py` against the
pinned release: `expect: ok` means no diagnostic at all, `expect: error <code>` shows a mistake and
the diagnostic it earns. So the syntax here is measured, and a release that changes it fails the probe.

## Contents

- [A file from top to bottom](#a-file-from-top-to-bottom)
- [Types and values](#types-and-values)
- [Models: extends, is, spread, templates](#models-extends-is-spread-templates)
- [Optional, nullable, default](#optional-nullable-default)
- [Scalars, constraints, encodings](#scalars-constraints-encodings)
- [Enums and unions](#enums-and-unions)
- [Decorators and doc comments](#decorators-and-doc-comments)
- [Directives: suppress and deprecated](#directives-suppress-and-deprecated)
- [Operations and interfaces](#operations-and-interfaces)
- [Habits that fail](#habits-that-fail)

## A file from top to bottom

Order: `import`, then `using`, then one `namespace Name;` without braces, then declarations. A
doc comment `/** ... */` or a decorator belongs to the declaration or member below it. `scalar`, `alias`,
`const`, `using`, `import` and augments end with `;`; `model`, `enum`, `union` and `interface` have a
body in braces and no `;` after it. Members are separated by `;` in models and `,` in enums and unions.

<!-- probe: file-skeleton | expect: ok -->
```typespec
namespace Demo.Contracts;

/** A trace identifier: 32 lowercase hex characters. */
@pattern("^[0-9a-f]{32}$")
scalar TraceId extends string;

/** One span as it travels on the wire. */
model Span {
  /** The trace this span belongs to. */
  traceId: TraceId;

  @doc("The same kind of documentation, written with the decorator.")
  name: string;
}
```

The built-in types are declared in TypeSpec itself, in the compiler package under `lib/`
(`lib/intrinsics.tsp`, `lib/std/`); read there when a name is in doubt.

<!-- probe: built-in-scalars | expect: ok -->
```typespec
namespace Demo;

model BuiltIns {
  a: int8; b: int16; c: int32; d: int64; e: uint8; f: uint16; g: uint32; h: uint64; i: safeint;
  j: float32; k: float64; l: decimal; m: numeric; n: integer;
  o: string; p: boolean; q: bytes; r: url;
  s: plainDate; t: plainTime; u: utcDateTime; v: offsetDateTime; w: duration;
  x: unknown; y: string[]; z: Record<int32>;
}
```

A namespace without braces covers the rest of the file, so it comes before every declaration:

<!-- probe: namespace-after-declaration | expect: error blockless-namespace-first -->
```typespec
model Early {}
namespace Demo;
```

## Types and values

A type describes data; a value is data. `{ name: string }` is a model type and `string[]` an array
type. `#{ name: "spans" }` is an object value and `#["a", "b"]` an array value. Decorator arguments
declared `valueof T` and every `const` take values.

<!-- probe: types-and-values | expect: ok -->
```typespec
namespace Demo;

model TableOptions {
  name: string;
  indexes?: string[];
}

const spans: TableOptions = #{ name: "spans", indexes: #["trace_id"] };
const limit: int32 = 100;
alias Inline = { name: string; };
```

Writing the type form where a value belongs is the commonest first error:

<!-- probe: type-where-value-belongs | expect: error expect-value -->
```typespec
namespace Demo;
model TableOptions { name: string; }
const spans: TableOptions = { name: "spans" };
```

## Models: extends, is, spread, templates

- `model B extends A` is inheritance: emitters see `A` as the base type.
- `model B is A` copies A's properties and decorators into a new, unrelated model. It is also how a
  template instance gets a name: `model SpanPage is Page<Span>;`.
- `...A` inside a body copies A's properties only. A is often an `alias` of an anonymous model, which
  shares fields without creating a type an emitter would turn into a base class.

<!-- probe: model-forms | expect: ok -->
```typespec
namespace Demo;

model Base { id: string; }
model Child extends Base { name: string; }
model Copy is Base { extra: int32; }

alias Envelope = { requestId: string; };
model Reply { ...Envelope; ...Base; ok: boolean; }

model Page<T> { items: T[]; next?: string; }
model BasePage is Page<Base>;
```

## Optional, nullable, default

`a?: T` may be left out; `b: T | null` is always present and may be null; `c?: T | null` is both. A
default needs no `?` to compile, yet a wire contract reads best when a defaulted property is optional.

<!-- probe: optional-nullable-default | expect: ok -->
```typespec
namespace Demo;

model Settings {
  omitted?: string;
  nullable: string | null;
  both?: string | null;
  limit?: int32 = 5;
}
```

## Scalars, constraints, encodings

A `scalar` gives a primitive a name, and constraints written on it travel with it. `@encode(string)`
says a number goes on the wire as a string, which a 64-bit integer needs because JSON readers in
JavaScript lose precision above 2^53 - 1.

<!-- probe: scalars-and-encodings | expect: ok -->
```typespec
namespace Demo;

@minValue(0)
@encode(string)
scalar Nanos extends int64;

@maxLength(64)
scalar Name extends string;

model Timing {
  elapsed: Nanos;
  @encode(string) offset?: int64 = 9007199254740993;
}
```

## Enums and unions

An `enum` is a closed set of names, each with an optional string or number value. A `union` lists
alternatives: unnamed variants for literals, named variants (`name: Type`) for types. A tagged union
is a named union under `@discriminated`; with `envelope: "none"` each variant carries the tag itself,
as a property whose literal value equals the variant's name.

<!-- probe: enums-and-unions | expect: ok -->
```typespec
namespace Demo;

enum Signal { traces, metrics, logs }
enum Level { info: "INFO", warn: "WARN" }
union Kind { "a", "b" }

model Circle { kind: "circle"; radius: float64; }
model Square { kind: "square"; side: float64; }

@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })
union Shape { circle: Circle, square: Square }

model Holder { signal: Signal; literal: "traces" | "metrics"; shape: Shape; }
```

A tag that differs from the variant name is an error. A variant without the tag property compiles
without a diagnostic and cannot be told apart on the wire, so check each variant by eye.

<!-- probe: union-tag-differs-from-variant-name | expect: error invalid-discriminated-union-variant -->
```typespec
namespace Demo;

model Circle { kind: "round"; radius: float64; }

@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })
union Shape { circle: Circle }
```

<!-- probe: union-variant-without-tag-compiles | expect: ok -->
```typespec
namespace Demo;

model Circle { radius: float64; }
model Square { kind: "square"; side: float64; }

@discriminated(#{ envelope: "none", discriminatorPropertyName: "kind" })
union Shape { circle: Circle, square: Square }
```

## Decorators and doc comments

`@name(args)` decorates the declaration below it. `@@name(Target, args);` is an augment: a statement
that decorates a declaration from elsewhere, also from another file. A member is addressed as
`Model.property`. A doc comment and `@doc("...")` are two spellings of the same documentation.

<!-- probe: decorators-and-augments | expect: ok -->
```typespec
namespace Demo;

model Span { traceId: string; }

@@doc(Span, "One span.");
@@doc(Span.traceId, "The trace this span belongs to.");
@@maxLength(Span.traceId, 32);
```

## Directives: suppress and deprecated

A directive starts with `#` and sits directly above the declaration or member it applies to.
`#suppress "<code>" "<reason>"` silences one diagnostic there. A compiler diagnostic has a bare code
(`deprecated`); a linter rule is named with its library, `"<library>/<rule>"`.

<!-- probe: suppress-on-the-member | expect: ok -->
```typespec
namespace Demo;

#deprecated "use NewId"
scalar OldId extends string;

model Record {
  #suppress "deprecated" "kept until the next contract revision"
  id: OldId;
}
```

Without the directive the same file warns, which fails a compile run with `--warn-as-error`:

<!-- probe: deprecated-without-suppress | expect: warning deprecated -->
```typespec
namespace Demo;

#deprecated "use NewId"
scalar OldId extends string;

model Record { id: OldId; }
```

## Operations and interfaces

`op` declares an operation; an `interface` groups operations and holds no properties. HTTP meaning
comes from `@typespec/http`, which a file imports and opens with `using`.

<!-- probe: http-operation | expect: ok -->
```typespec
import "@typespec/http";

using TypeSpec.Http;

namespace Demo;

model Span { id: string; }

@error
model NotFound { @statusCode _: 404; message: string; }

@route("/spans")
interface Spans {
  @get read(@path id: string): Span | NotFound;
}
```

## Habits that fail

| Habit | What TypeSpec wants |
| --- | --- |
| `type Foo = { a: string };` | `alias Foo = { a: string; };` or a `model`; `type` is not a keyword |
| `a: string \| undefined` | `a?: string`; there is no `undefined` |
| `'text'` | `"text"`; only double quotes |
| `interface Thing { a: string; }` | `model Thing { a: string; }`; an interface holds operations |
| `{ name: "x" }` as a decorator or `const` argument | `#{ name: "x" }`, see [Types and values](#types-and-values) |
| a property named like a keyword or with a dash | backticks: `` `namespace`: string; `` |

<!-- probe: habit-type-keyword | expect: error token-expected -->
```typespec
namespace Demo;
type Foo = { a: string };
```

<!-- probe: habit-undefined | expect: error invalid-ref -->
```typespec
namespace Demo;
model Settings { a: string | undefined; }
```

<!-- probe: habit-single-quotes | expect: error invalid-character, token-expected -->
```typespec
namespace Demo;
model Settings { a: 'x'; }
```

<!-- probe: habit-interface-with-properties | expect: error token-expected -->
```typespec
namespace Demo;
interface Thing { a: string; }
```

<!-- probe: backtick-identifiers | expect: ok -->
```typespec
namespace Demo;
model Headers { `content-type`: string; `namespace`: string; }
```
