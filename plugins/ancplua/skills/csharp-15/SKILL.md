---
name: csharp-15
description: "Use when writing, reviewing or fixing C# 15 code on .NET 11 (net11.0, SDK 11.0.100): union types, closed class hierarchies, runtime async, collection expression arguments with(...), extension indexers, labeled break/continue, the memory-safety preview with unsafe(expr) and requires-unsafe members, and [ExtendedLayout]. Also when a build fails with a CS9xxx diagnostic from one of these features, when choosing LangVersion or Features flags, when targeting net10.0 with LangVersion 15, or when a Roslyn analyzer or generator reads union, closed or memory-safety syntax. For designing a union, adding a case, matching, null handling or JSON serialization of unions and closed hierarchies, use csharp-union-types."
---

# C# 15 as Rider 2026.3 lists it (.NET 11 SDK)

This syntax postdates most training data, and preview-era blog posts disagree with
what shipped. Write it from this file and its references, not from memory. Every `csharp` block in them is
a complete file-based program checked on SDK 11.0.100 (macOS arm64, Rider 2026.3.0.1), or on 11.0.101 where it says so.
A block ending in `// Output:` built with zero warnings and printed exactly that. A
block ending in `// Errors:` failed to build with exactly those diagnostic IDs.

## Check the examples

Where `verify.py` lies beside this file and there is a shell (not in Gemini Web, where the outputs recorded
here are what you have), `python3 verify.py` checks every `// file:` block here and in `references/` (`python3 verify.py union.cs closed.cs`
for a subset); the Roslyn examples restore a NuGet package, so they need network access. To try new
syntax, write `x.cs` and run `dotnet run x.cs`; `#:property Name=Value` lines at the top replace
csproj properties.

## Settings per feature

`net11.0` defaults to C# 15. Don't add `LangVersion` for the stable features.

| Feature | Needs |
| --- | --- |
| Unions, closed, `with(...)`, extension indexers, labeled jumps | Nothing on `net11.0` |
| Runtime async | `<Features>runtime-async=on</Features>`. Off by default |
| Memory safety, step 1: relaxations (preview) | `LangVersion=preview`. Add `AllowUnsafeBlocks=true` once the code has an unsafe context (`unsafe(expr)`, an `unsafe` block or modifier), which otherwise fails with `CS0227` |
| Memory safety, step 2: enforcement (preview) | Step 1 plus `Features` += `updated-memory-safety-rules` |
| `[ExtendedLayout]` | Nothing. Runtime attribute in `System.Runtime.InteropServices` |

All flags together in a project (built and ran as written):

```xml
<PropertyGroup>
  <TargetFramework>net11.0</TargetFramework>
  <LangVersion>preview</LangVersion>
  <AllowUnsafeBlocks>true</AllowUnsafeBlocks>
  <Features>$(Features);runtime-async=on;updated-memory-safety-rules</Features>
</PropertyGroup>
```

## Read when

| File | Read when |
| --- | --- |
| [references/runtime-async.md](references/runtime-async.md) | Turning runtime async on, checking that it took effect, or opting one method out |
| [references/memory-safety.md](references/memory-safety.md) | `unsafe(expr)`, requires-unsafe members, `safe`/`unsafe` on fields and `extern` methods, or `CS9360`, `CS9362`, `CS9363`, `CS9389`, `CS9392` |
| [references/extended-layout.md](references/extended-layout.md) | `[ExtendedLayout]`, or a `TypeLoadException` from a type that has it |
| [references/roslyn.md](references/roslyn.md) | An analyzer, generator or its tests read union, closed or memory-safety syntax, or `RSEXPERIMENTAL006` and `CS9057` |

## Unions

A `union` holds exactly one of its case types, which need no common base. Each case
converts implicitly to the union. A switch expression over all cases is exhaustive, but
a default union holds null and throws `SwitchExpressionException` at run time unless a
`null` arm handles it. The compiler doesn't warn of that: `CS8655` comes for a `U?` or
after a null test, and `U u = default;` in front of the switch builds clean (SDK 11.0.101,
2026-12-23). Add a `null` arm whenever a default can reach the switch, and prefer it to `_` or
`var`, which would also swallow a case type added later. When adding a case, inspect
the consuming switches and any JSON classifier. Load **csharp-union-types** for its
checked examples of exhaustive matches, tagged JSON, result composition, Roslyn API
queries and polyfills.

```csharp
// file: union.cs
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

## Closed class hierarchies

`closed` on a class or record limits direct derivation to the declaring assembly, so
a switch expression over the direct children is exhaustive. A closed type is
implicitly abstract. Closure is not transitive: `Open` below is not closed, and
another assembly may derive from it. The switch is just as complete for a type
parameter constrained to the closed type (`T s where T : GateState`), so don't add a
catch-all there. The older Roslyn 5.9.0 package compiler still warns `CS8509` on
the generic form. Notes that ask for a catch-all came from that compiler.

```csharp
// file: closed.cs
Console.WriteLine(Explain(new Open(Percent: 25f)));
Console.WriteLine(Describe(new Pending(Percent: 50f)));
return;

string Explain(GateState s) => s switch
{
    Closed => "closed",
    Open(var percent) => $"{percent}% open",
};

static string Describe<T>(T s) where T : GateState => s switch
{
    Closed => "closed",
    Open(var percent) => $"{percent}% open",
};

public closed record GateState;
public record Closed : GateState;
public record Open(float Percent) : GateState;
public record Pending(float Percent) : Open(Percent);
// Output:
// 25% open
// 50% open
```

## Collection expression arguments

A `with(...)` element, written first, passes arguments to the collection's constructor
or `CollectionBuilder` `Create` method.

```csharp
// file: collection-args.cs
using System.Collections.Immutable;

IEnumerable<string> values = ["red", "blue", "green"];
List<string> names = [with(capacity: 100), .. values];
HashSet<string> set = [with(StringComparer.OrdinalIgnoreCase), "CSharp", "csharp", "dotnet"];
ImmutableHashSet<string> frozen = [with(StringComparer.OrdinalIgnoreCase), "a", "A"];
Dictionary<string, int> counts = [with(StringComparer.OrdinalIgnoreCase)];
counts["Key"] = 1;

Console.WriteLine($"{string.Join(",", names)} capacity={names.Capacity}");
Console.WriteLine($"{string.Join(",", set)} {frozen.Count} {counts["KEY"]}");
// Output:
// red,blue,green capacity=100
// CSharp,dotnet 1 1
```

A `Dictionary` takes `with(...)` only with no elements. A spread fails the same way as
an explicit `new("a", 1)` element, with or without `with(...)`. The feature
specification shows the spread form in its motivation, but SDK 11.0.100 rejects it.
Fill the dictionary after creating it, as above, or call its constructor.

```csharp
// file: dictionary-spread.cs
Dictionary<string, int> other = new() { ["a"] = 1 };
Dictionary<string, int> copy = [with(StringComparer.OrdinalIgnoreCase), .. other];
// Errors:
// CS9215
```

## Extension indexers

C# 14 `extension` blocks can now declare indexers, with `get` and `set`. The receiver
must be named, and an indexer cannot be `static`.

C# considers extension indexers when no applicable instance indexer accepts the
key. For example, an instance `this[object]` accepts an `int` key, so it wins
even when an extension declares `this[int]`. If the selected instance indexer
is read-only, assignment reports `CS0200` even if the extension has a setter.

Element access on `string` and on arrays never reaches an extension indexer. With
`extension(string s) { public int this[string sub] ... }`, `"abc"["b"]` fails with
`CS1503`, a two-argument key with `CS1501`, and `int[]` with a `string` key with
`CS0029`, although the accessor itself is valid (`E.get_Item("abc", "b")` returns 1).
The same extension works on your own classes, `List<T>`, `Dictionary<,>`,
`ImmutableArray<T>` and `ReadOnlySpan<char>`. For strings and arrays, write an
extension method instead.

```csharp
// file: extension-indexer.cs
var buffer = new Buffer(1, 2, 3, 4);
buffer[2] = 30;
Console.WriteLine(buffer[2]);
Console.WriteLine(buffer[1..3].Length);
Console.WriteLine(new KeyedBuffer(1, 2, 3, 4)[2]);
return;

public static class BufferExtensions
{
    extension(Buffer buffer)
    {
        public int this[int index]
        {
            get => buffer.Get(index);
            set => buffer.Set(index, value);
        }
    }
}

public class Buffer(params int[] values)
{
    public int[] this[Range range] => values[range];
    public int Get(int index) => values[index];
    public void Set(int index, int value) => values[index] = value;
}
public sealed class KeyedBuffer(params int[] values) : Buffer(values)
{
    public string this[object key] => "instance";
}
// Output:
// 30
// 2
// instance
```

```csharp
// file: extension-indexer-setter.cs
new Lookup()["first"] = 1;

public sealed class Lookup
{
    public int this[object key] => 0;
}

public static class LookupExtensions
{
    extension(Lookup lookup)
    {
        public int this[string key] { get => 0; set { } }
    }
}
// Errors:
// CS0200
```

## Labeled break and continue

Put a label on a loop or `switch` statement, then use `break label;` or
`continue label;` from inside it. This replaces flag variables and `goto`.
`continue` needs a loop label. `break` needs a loop or `switch` label, not a plain
block.

```csharp
// file: labeled-jumps.cs
string[][] batches =
[
    ["save", "skip", "print"],
    ["export", "abortBatch", "delete"],
    ["upload", "end", "never"],
];
var processed = 0;

outer: foreach (var batch in batches)
{
    foreach (var command in batch)
    {
        switch (command)
        {
            case "skip":
                continue;
            case "abortBatch":
                continue outer;
            case "end":
                break outer;
        }

        Console.WriteLine($"Processing: {command}");
        processed++;
    }

    Console.WriteLine("Batch ended");
}

Console.WriteLine($"Processed {processed} commands");
// Output:
// Processing: save
// Processing: print
// Batch ended
// Processing: export
// Processing: upload
// Processed 4 commands
```

## Gotchas

- For switch **expressions**, exhaustiveness is a warning (`CS8509`); treat it as an
  error where completeness matters. Void switch statements get no check. Returning or
  `out`/local-assigning switch statements over a union or closed hierarchy enforce reachability over every case
  plus `null` (`CS0161`/`CS0177`/`CS0165` unless `case null:` is present; see
  csharp-union-types).
- On a language version below 15 (for example the `net10.0` default), `union` isn't a
  keyword. You get parse errors `CS0106`/`CS1001`, not a "feature unavailable" message.
  On `net10.0` with `LangVersion=15`, unions fail with `CS0518` (`IUnion`) and `CS0656`
  (`UnionAttribute`), and `closed` fails with `CS0656` (`IsClosedTypeAttribute`), unless
  you add the polyfills from csharp-union-types. With them, the compiler fills
  `IsClosedTypeAttribute.DerivedTypes` and still reports a missing case with `CS8509`.
  Labeled jumps, which are syntax only, work there.
- `<UseRuntimeAsync>` has no effect on SDK `11.0.100` or `11.0.101`, `true` or `false`; only the
  `runtime-async=on` feature turns runtime async on.
- With the updated memory-safety rules, .NET 11 marks `Marshal.Copy` and
  `Marshal.FreeHGlobal` requires-unsafe (`CS9362`), but not `Marshal.AllocHGlobal`. That is
  why Rider's own example wraps them in `unsafe` blocks.
- `&local` inside an async method warns `CS9123`. Top-level code that contains `await` is
  an async method, so keep pointer code out of it or in a separate method.
- `["a": 1]` dictionary elements are not C# 15 syntax (`CS1003`).
- File-based apps default to NativeAOT analysis, so reflection such as
  `Assembly.GetTypes()` warns `IL2026`. `verify.py` fails on that warning.

## Diagnostics

| ID | Cause |
| --- | --- |
| CS9382 | Deriving directly from a closed type in another assembly. Deriving from its open child is allowed |
| CS9381 / CS9384 | `closed` combined with `sealed`/`static`, or with `abstract` |
| CS9354 / CS9355 | `with(...)` not first, or used for an array type |
| CS9303 | Indexer in an extension block with an unnamed receiver, as in `extension(Box)` |
| CS9393 / CS9394 | Labeled `break`/`continue` whose label isn't on an enclosing loop or switch |
| CS9215 | Spread or `new(key, value)` element in a `Dictionary` collection expression |
| CS9362 | Calling a requires-unsafe member outside an unsafe context (step 2) |
| CS9363 | Calling a member with a pointer in its signature outside an unsafe context (step 1; in step 2 only for assemblies without the new rules) |
| CS9392 | Explicit- or extended-layout field marked neither `safe` nor `unsafe` (step 2) |
| CS9389 | `extern` method (such as `[DllImport]`) marked neither `safe` nor `unsafe` (step 2) |
| RSEXPERIMENTAL006 | Using an experimental memory-safety API from the Roslyn 5.12.0 packages |
| CS9360 | Dereferencing (`*p`, `p->m`, `p[i]`) or calling a function pointer outside an unsafe context, including the body of an `unsafe` member |
| CS8652 | `unsafe(expr)` without `LangVersion=preview` |
| CS0214 | Pointer declarations or `&x` outside `unsafe` without `LangVersion=preview` (the old rule) |
| CS9351 | `[StructLayout]` and `[ExtendedLayout]` on the same type |
| CS0592 | `[ExtendedLayout]` on a class. It is valid only on structs |
