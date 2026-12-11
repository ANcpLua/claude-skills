---
name: csharp-union-types
description: "Use when designing, implementing or reviewing C# 15 unions (the union keyword or a [Union] type) and closed class hierarchies in .NET 11 code: adding a case, exhaustive switch matching, default and null handling, modeling a result with distinct success and failure payloads, System.Text.Json serialization with union classifiers or closed-type polymorphism, polyfills for older targets, and Roslyn APIs over unions. Not for union conventions built on attributes the compiler does not recognize; do not replace working inheritance or upgrade an older target framework just because unions exist."
---

# C# 15 unions for AI coding agents

Use unions for a finite set of alternatives whose types need not share inheritance. For the shape of good union code (case records, members on the union, exhaustive switch expressions and composition), start from [work-estimates.cs](examples/work-estimates.cs). Use a `closed` class or record when existing alternatives share behavior or polymorphic serialization. Preserve open inheritance when callers must extend it.

This is the main skill for unions. The csharp-15 skill keeps a compact overview and points here.

## Union basics

A `union` holds exactly one of its case types, which need no common base. Each case converts implicitly to the union, and a switch expression over all cases is exhaustive. A union adds no equality, cloning, deconstruction or `ToString` forwarding (default `ToString()` inherits `ValueType.ToString()` and prints the union's type name, not `Value`), and `record union` does not parse. A declared union is a struct, so a default union holds null.

```csharp
Outcome outcome = new Declined(Reason: "Requires proofreading");
Console.WriteLine(Explain(outcome));
Console.WriteLine(Explain(default));
return;

string Explain(Outcome o) => o switch
{
    Approved a => "Approved by " + a.SignedOffBy,
    Declined d => "Declined: " + d.Reason,
    Pending p => "Pending until " + p.Deadline,
    null => "no outcome",
};

public record Approved(string SignedOffBy);
public record Declined(string Reason);
public record Pending(DateTimeOffset Deadline);

public union Outcome(Approved, Declined, Pending);
// Output:
// Declined: Requires proofreading
// no outcome
```

Built with zero warnings and run on SDK 11.0.101; it is the same program as `union.cs` in the csharp-15 harness.

### Null and default

Microsoft Learn's rule: add a `null` arm whenever a default can reach the switch, and prefer it to `_` or `var`, which would also swallow a case type added later. What the arm returns is a domain decision: a value when "not set" is a valid state, `throw` when a default there is a bug. `ToString` maps it to text, because it must not throw (CA1065).

| Situation | Null handling | Microsoft Learn example |
| --- | --- | --- |
| No default can reach the switch | no `null` arm | `PatternMatching`, the What's new `pet switch`, `Shape`, `IntOrBool` |
| A default can reach it and "not set" is valid | `null => value` | `NullHandling` (`Pet pet = default`, `"no pet"`), `Pet.Name` (`null => ""`), tutorial `Render(Reading)` |
| `U?` input, nullable case type or unconstrained `T` case | `null` arm, else `CS8655` | `Describe(Pet?)`, `NullablePet(Cat?, Dog, Bird)`, tutorial `Result<T>(T, Exception)` (`"Failure: no value"`) |
| A default is a bug | `null => throw ...` | `Length.TotalMeters` throws through `_ =>`; a `null` arm does the same and keeps `CS8509` for a new case |
| A custom union whose default is a real case | no `null` arm | tutorial `Quantity` (its default is `0.0`) |

For a nullable union struct `U? value`, `value ?? fallback` selects the fallback only when the nullable wrapper is absent. It preserves a present `default(U)`, including a custom union whose default represents a real case. A compiler-generated union has empty contents in its default state. For that union, use `value is null` when both empty states should take the same branch, or check `value.HasValue` first when they mean different things.

A conditional expression can build that present empty union by accident (checked 2026-12-11 on SDK `11.0.101`). In `U? value = cond ? existing : null;`, when `U` has exactly one reference-type case, such as `union IntOrStr(int, string)`, `null` converts to `U` itself: `value.HasValue` is `true`, `value ?? fallback` ignores `fallback`, and the build reports no warning (`dotnet/roslyn 86225` adds the warning in a later compiler). With two or more reference-type cases the same line is `CS0037`. Type one branch as `U?`, as in `cond ? existing : (U?)null`, for every union shape.

The tracked null state of `Value` decides whether the compiler warns. It is "maybe null" for a nullable case type, an unconstrained type-parameter case, a `U?` input, or after a `u is null` test; a missing arm is then `CS8655`. With nonnullable case types a default union is not tracked, whether it is a `default` local, field, array element or argument: a switch without a `null` arm builds with no diagnostic, even with `CS8509`, `CS8655` and `CS8846` promoted to errors, and throws `SwitchExpressionException` at run time. Sources: [Union types, Union exhaustiveness](https://learn.microsoft.com/dotnet/csharp/language-reference/builtin-types/union#union-exhaustiveness) and the [unions tutorial](https://learn.microsoft.com/dotnet/csharp/whats-new/tutorials/unions).

## Agent execution

- Apply the latest user request and the consuming repository's instructions. Inspect existing edits before changing code; do not overwrite unrelated work or rewrite commit authorship.
- Read only the local reference sections needed for the task. Adapt the checked examples to the project's actual types, contracts and target framework.
- Make the smallest complete change. Verify changed behavior; do not rerun unchanged probes merely to repeat an explanation. Existing reports describe their recorded run, not later untested edits.
- Commit and push when authorized. Do not watch CI or wait for publication unless requested.
- Report the concrete improvement, relevant verification and delivery status briefly. Distinguish completed work from triggered CI or publication.

## Use the bundled knowledge

The skill is self-contained. For ordinary use, read only the needed local reference sections; do not fetch documentation, another repository or run all probes just to answer a covered question. The pinned compiler output and executed local examples supply the evidence. Run relevant checks when changing code or validating a version-specific claim.

## Establish the compiler and contract

1. Inspect the owning project, `global.json`, inherited build properties and installed SDK. Do not change framework or language version without an upgrade request.
2. On the verified SDK `11.0.101` (the .NET 11.0.1 release), C# 15 is the default language version for `net11.0`, so unions need no `LangVersion` setting; `15.0` also works. Earlier previews required `preview`; do not add it for unions, and leave an existing setting unless an upgrade is requested. C# 15 is supported only on .NET 11 and later; the bundled polyfills (`UnionAttribute.cs` and `IUnion.cs` for unions, `IsClosedTypeAttribute.cs` for `closed`) let older targets compile, which Microsoft does not support. Without `IsClosedTypeAttribute.cs`, `closed` on `net10.0` fails with `CS0656`.
   Distinguish the SDK compiler, the active language version and any separately referenced `Microsoft.CodeAnalysis.CSharp` package. An older Roslyn package or IDE language service can lack `LanguageVersion.CSharp15` even when the SDK builds C# 15 successfully. The NuGet packages `Microsoft.CodeAnalysis.Common` and `Microsoft.CodeAnalysis.CSharp` 5.9.0, for example, have neither `LanguageVersion.CSharp15` nor `ITypeSymbol.UnionCaseTypes`, and mark their union and closed-type APIs experimental; 5.12.0 has all of them. Read [Roslyn API versions](references/union-reference.md#roslyn-api-versions) before writing an analyzer or generator. Use `#error version` temporarily to identify the compiler/language used by a build; inspect package versions separately for in-process compilation.
3. Identify the authoritative model and serializer. For TypeSpec or another generator, edit that source and regenerate. Never edit generated C# by hand. Separate wire and persistence models only for an explicit compatibility or storage requirement.
4. Before changing serialization, record the discriminator, null representation, numeric encoding and canonical ordering. Preserve persisted bytes and hashes unless a migration is intended.

## Implementation rules

- Switch on the union itself, not its object-valued `Value`. Prefer a **switch expression** covering every case, with a `null` arm wherever a default can arrive (see [Null and default](#null-and-default)). A catch-all `_` or `var` masks future cases. An external JSON discriminator is an open input and still needs unknown-value rejection.
- Completeness diagnostics are warnings. Verify that `CS8509`, `CS8655` and `CS8846` fail the actual project build when completeness is required. A Roslyn test forcing warnings to errors does not establish production policy. None of them reports a missing `null` arm for an untracked default.
- Void switch **statements** get no completeness check at all; removing their `default:` arm can silently omit work, including serialization. Returning or `out`/local-assigning switch statements over a union do enforce reachability over every case **plus `null`** (`CS0161`/`CS0177`/`CS0165` without `case null:`, open `dotnet/roslyn 85265`). Where control flow requires one (such as a `Try...` method with an `out` parameter), add `case null:` — not `default:` or a trailing `throw`, both of which hide cases added later; on SDK `11.0.101`, `case null:` is Release-safe and turns a newly added case into a compile error.
- `default(U)` can contain null even when all cases are non-nullable. `U?` additionally has a nullable wrapper. Map null to a normal state only where "not set" is valid in the domain; an invalid default becomes `throw`, never a silent business state.
- Typed patterns match contents. Untyped property/positional patterns and `var` match the wrapper. `u is { }` is not a contents-presence check on a struct union; use `u is not null`. `u is U` and `u is IUnion` are not wrapper tests either: unless a case type can match them, both produce `CS8121` (test the wrapper through `(object)u is IUnion`). Once a struct union is boxed as `object`, patterns test the wrapper, not the contents: `(object)u is Case` is `false` and `switch ((object)u)` matches no case arm, with no warning.
- A declared union is a struct with object-backed storage and boxes value-type cases. Choose custom `[Union]` storage only for a concrete requirement. `HasValue`/`TryGetValue` enable non-boxing matching but do not eliminate allocations elsewhere. Measure performance claims.
- Put behavior that interprets every case on the union body. Project the cases once into a private normalized form (one exhaustive switch with a `null` arm) and let pair operations switch over that form; a `_` arm over `(this, other)` would hide new cases. Box shared constant cases once in a `static readonly` field; a `=> new Case(...)` property boxes on every read. [work-estimates.cs](examples/work-estimates.cs) is the reference model.
- Use `readonly union` for immutable wrappers. Record-class cases still allocate; changing those cases to record structs merely moves their allocation to boxing in generated object storage. Custom nullable scalar cases must preserve zero/false as present values and map null/default consistently across every access member.
- Avoid overlapping generic success/error cases unless their conversion and matching behavior is intentional. `Task<Case>` does not convert to `Task<Union>`; give generic factories the intended type explicitly. Generic method type inference also does not infer `T` through union case conversions: calling `Describe<T>(Result<T>)` with `new Success<int>(42)` fails with `CS0411` (open `dotnet/csharplang 10411`, checked 2026-12-11 on SDK `11.0.101`); pass `<int>` or a `Result<int>` argument.
- For generic results, prefer distinct cases such as `Result<T>(Success<T>, Failure)` when success and error payload types could coincide. The success payload remains typed as `T`; this does not change the generated union's object-backed storage.
- For functional composition, use immutable cases and pure callbacks with `Map` (transform success), `Bind` (compose fallible functions), and `Match` (consume either case). Preserve failure values and skip success callbacks after failure. Keep expected domain errors as `Failure`; do not catch arbitrary callback exceptions or silently normalize an invalid default. See [functional.cs](examples/functional.cs). These operators do not guarantee callback purity or allocation freedom.

## Closed hierarchies

Use `closed` when alternatives already share a base class or record, common state,
behavior, or polymorphic serialization. It restricts **direct** derivation to the
declaring assembly and is implicitly abstract; do not combine it with `abstract`,
`sealed`, or `static`.

Closure is not transitive. A normal, nonsealed child remains an extension point for
other assemblies. Mark intermediate nodes `closed` to extend exhaustive matching
through the hierarchy, and mark concrete leaves `sealed` when further derivation
is unwanted:

```csharp
public closed record GateState;
public closed record GateMoving(float Percent) : GateState;
public sealed record GateOpening(float Percent) : GateMoving(Percent);
public sealed record GateClosing(float Percent) : GateMoving(Percent);
```

Use a switch expression that covers the leaves, with explicit null handling when
null can arrive. Adding a new leaf should require updating affected matches; a
catch-all would hide it. See the compiled and executed
[closed-hierarchy example](examples/closed-hierarchies.cs) and the
[hierarchy reference](references/union-reference.md#closed-hierarchies-and-json).

## Serialization

System.Text.Json in .NET 11 writes a union as its active case value, with no wrapper and no discriminator, and a default union as `null`. Reading picks the case by JSON token kind, so two object cases are ambiguous: the source generator reports `SYSLIB1227` (a warning) and reading throws `JsonException`. Successful serialization is not proof of deserialization. Choose by contract:

| Contract | Use |
| --- | --- |
| Cases differ in JSON token kind (`int`, `string`, one object) | the default classifier |
| Object cases without a tag, told apart by root property names | `[JsonUnion(TypeClassifier = typeof(JsonUnionTypeStructuralClassifier))]` |
| Objects carry a tag, in a contract you don't control | a `JsonTypeClassifierFactory<T>` that reads the tag; adapt [json-tagged-union.cs](examples/json-tagged-union.cs) |
| You own the contract and want a tag | a `closed` hierarchy with `[JsonPolymorphic(InferClosedTypePolymorphism = true)]`, which writes the tag first. Reading requires `$type` first unless the options set `AllowOutOfOrderMetadataProperties = true`; a late or missing `$type` throws `NotSupportedException`, not `JsonException` |
| A `closed` hierarchy whose payloads carry a tag you don't control | `[JsonPolymorphic(InferClosedTypePolymorphism = true, TypeClassifier = typeof(...))]` with a `JsonTypeClassifierFactory<T>`: it finds the tag anywhere in the object and an unknown tag throws `JsonException`. `TypeClassifier` without `InferClosedTypePolymorphism` throws `InvalidOperationException` |
| A hand-written converter already exists | keep `[JsonConverter]`; the union keeps it and gets no `SYSLIB1227` |

- Under `JsonSerializerOptions.Web`, numbers also read from JSON strings, so `int` and `string` cases are ambiguous as well.
- The structural classifier compares root property names, never values. It picks the wrong case when a tag and the fields disagree, and a case that can never be chosen uniquely throws `NotSupportedException` at first use, not at build time. Do not use it for tagged payloads.
- A tag classifier maps known tag values to case types and returns `null` for anything else, which the serializer turns into `JsonException`. It is not called for JSON `null`: null selects the first nullable case, otherwise the default union.
- `[JsonPolymorphic]` is valid only on classes and interfaces; on a `union` it is error `CS0592`.
- Promote `SYSLIB1227` and `SYSLIB1228` (a union shape System.Text.Json cannot use, such as a member-provider union) to errors. A context that declares any `JsonSourceGenerationOptions.TypeClassifiers` silences `SYSLIB1227` for all of its unions, so also test reading every union.

Preserve schema-owned tags. Check every case, null/default, unknown and missing tags, and structurally similar payloads. Source-generated JSON working under JIT is not NativeAOT proof; publish and execute the relevant application for that claim. The [JSON reference](references/union-reference.md#systemtextjson-unions) records classifier precedence, evidence and limits; the [closed-hierarchy reference](references/union-reference.md#closed-hierarchies-and-json) covers concrete-case strictness, explicit null payloads and missing-tag exception behavior at application boundaries.

## Verification

Read [the reference](references/union-reference.md), [diagnostic catalog](references/diagnostics.md) and [verification guide](references/verification.md). The verifier compiles and executes the examples in `examples/`.

`scripts/verify.py` uses only the bundled probe source, works in a temporary copy, and checks compiler diagnostics and runtime output, including expected failures. No Git/submodule or source download is involved. It does not run web servers or establish EF, RDG, NativeAOT or application-wide correctness. After application edits, also run the repository's own build and relevant tests.

Compiler diagnostics and executed probes are the technical verification. A separate Roslyn analyzer is optional for project-specific policies, not required for this skill. Report the SDK, checks run and remaining limits; a successful compilation alone does not prove runtime behavior.
